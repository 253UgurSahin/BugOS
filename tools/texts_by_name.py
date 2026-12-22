"""Where does a text come from that reaches t() through a name?

Most calls have their two texts in them: t("Nederlands", "English"). Others get them from a table, a class or an argument:
t(*NO_NETWORK), t(nl, en) in a loop over a table, t(self.title_nl, self.title_en). This follows such a name back to the texts, for
collect-translations.py. The programs are only read, never run. It takes everything that a name can be, so rather a text too
many than one too few, and it raises Unknown when it cannot see that: then nothing is forgotten in silence. What it does not
see is a text that comes in from outside: page.title_en = ..., or a function that adds a row to the table it was given."""

from __future__ import annotations

import ast
from collections import defaultdict
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
SCOPES = (*FUNCTIONS, ast.ClassDef, ast.Module)
IN_BRACKETS = (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)   # [x for x in ...]
ROWS = (ast.Tuple, ast.List, ast.Set)
SAME = ("dict", "list", "reversed", "set", "sorted", "str", "tuple")        # what goes in comes out, in another form
CHANGE = ("format", "join", "replace", "strip")                             # makes a new text
LIBRARY = ast.Pass()                                                        # stands for a function that is not BugOS's own


class Unknown(Exception):
    """This cannot be read from the code."""


class Foreign(Unknown):
    """This comes from a library."""


def name_of(x: ast.AST | None) -> str:
    return x.id if isinstance(x, ast.Name) else x.attr if isinstance(x, ast.Attribute) else getattr(x, "name", "")


def key_of(x: ast.AST) -> str:
    """'nl' for a name, '.nl' for something of an object: self.nl."""
    return "." * isinstance(x, ast.Attribute) + name_of(x)


def names_in(target: ast.AST) -> set[str]:
    """What gets a value in 'nl, self.en = ...'."""
    return {key_of(x) for x in ast.walk(target) if isinstance(x, (ast.Name, ast.Attribute)) and isinstance(x.ctx, ast.Store)}


def itself(x: ast.AST, key: ast.AST) -> bool:
    """NAMES.get(code, code) or .get(code, (code, code)): what is not in the table is shown as it is, that is no text."""
    return all(ast.dump(y) == ast.dump(key) for y in (x.elts if isinstance(x, ast.Tuple) else [x]))


class Programs:
    """All programs together: a table can stand in another file than the t() that shows it."""

    def __init__(self) -> None:
        self.modules: dict[str, ast.Module] = {}
        self.files: dict[ast.AST, Path] = {}
        self.up: dict[ast.AST, ast.AST] = {}                                # what a piece of code is a part of
        self.calls: dict[str, list[ast.Call]] = defaultdict(list)           # by the name of what is called
        self.passed: dict[str, list[ast.AST]] = defaultdict(list)           # f in run(f): somebody else calls it
        self.made: dict[str, list[ast.AST]] = defaultdict(list)             # the functions and classes with this name
        self.made_from: dict[str, list[ast.ClassDef]] = defaultdict(list)   # the classes that are made from this one
        self.also: dict[str, set[str]] = defaultdict(set)                   # from ... import name as also
        self.shared: dict[ast.AST, list[ast.Global]] = defaultdict(list)    # global name: a function gives it a value
        self._given: dict[ast.AST, dict[str, list[tuple[ast.AST, Callable]]]] = {}
        self._called: dict[ast.AST, list[ast.AST]] = {}
        self._busy: set[ast.AST] = set()

    def add(self, file: Path, tree: ast.Module) -> None:
        self.modules[file.stem], self.files[tree] = tree, file
        todo: list[ast.AST] = [tree]
        for x in todo:
            for field in x._fields:
                part = getattr(x, field, None)
                for y in part if isinstance(part, list) else [part]:
                    if isinstance(y, ast.AST) and not isinstance(y, ast.expr_context):
                        self.up[y] = x
                        todo.append(y)
            if isinstance(x, ast.Call):
                self.calls[name_of(x.func)].append(x)
            elif isinstance(x, (ast.FunctionDef, ast.ClassDef)):
                self.made[x.name].append(x)
                for b in getattr(x, "bases", ()):
                    self.made_from[name_of(b)].append(x)
            elif isinstance(x, (ast.Name, ast.Attribute)) and getattr(self.up[x], "func", None) is not x:
                self.passed[name_of(x)].append(x)
            elif isinstance(x, ast.ImportFrom):
                for a in x.names:
                    self.also[a.name].add(a.asname or a.name)
            elif isinstance(x, ast.Global):
                self.shared[tree].append(x)

    def around(self, x: ast.AST) -> Iterator[ast.AST]:
        while (x := self.up.get(x)) is not None:
            yield x

    def place(self, x: ast.AST) -> tuple[Path, str]:
        """The file, and the function in it: 'Target.text'."""
        path = [x, *self.around(x)]
        return self.files[path[-1]], ".".join(y.name for y in path[::-1] if isinstance(y, (ast.FunctionDef, ast.ClassDef)))

    # ------------------------------------------------------------------- names
    def given(self, scope: ast.AST) -> dict[str, list[tuple[ast.AST, Callable]]]:
        """What gets a value in this function, class or file itself: where, and how to find that value."""
        if scope in self._given:
            return self._given[scope]
        found = self._given[scope] = defaultdict(list)
        more = defaultdict(list)   # what a table gets after it was made
        todo = [*ast.iter_child_nodes(scope)]
        for x in todo:
            if isinstance(x, (ast.FunctionDef, ast.ClassDef)):
                found[x.name].append((x, partial(list, [x])))
            elif not isinstance(x, ast.Lambda):
                todo += ast.iter_child_nodes(x)
            pairs = []
            if isinstance(x, (ast.Import, ast.ImportFrom)):
                for a in x.names:
                    source = getattr(x, "module", None) or a.name
                    found[a.asname or a.name].append((x, partial(self.imported, source, a.name if source != a.name else "")))
            elif isinstance(x, ast.Assign):
                pairs = [(target, x.value) for target in x.targets]
            elif isinstance(x, (ast.AnnAssign, ast.NamedExpr)) and x.value:
                pairs = [(x.target, x.value)]
            elif isinstance(x, ast.For):
                pairs = [(x.target, x.iter)]
            elif isinstance(x, ast.AugAssign):
                more[key_of(x.target)].append((x, partial(self.values, x.value)))
            elif isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.args:
                table, last = key_of(x.func.value), x.args[-1]
                if x.func.attr in ("add", "append", "insert"):
                    more[table].append((x, partial(list, [ast.List([last])])))
                elif x.func.attr in ("extend", "update"):
                    more[table].append((x, partial(self.values, last)))
                elif x.func.attr == "setdefault":
                    more[table].append((x, partial(list, [ast.Dict([x.args[0]], [last])])))
            for target, value in pairs:
                for name in names_in(target):
                    found[name].append((x, partial(self.pick, target, value, isinstance(x, ast.For), name)))
                if isinstance(target, ast.Subscript):
                    more[key_of(target.value)].append((x, partial(list, [ast.Dict([target.slice], [value])])))
        for name in more:
            if name in found or name.startswith("."):
                found[name] += more[name]
        for x in self.shared.get(scope, []):
            inside = self.given(next(f for f in self.around(x) if isinstance(f, FUNCTIONS)))
            for name in x.names:
                found[name] += inside.get(name, [])
        return found

    def imported(self, module: str, name: str) -> list[ast.AST]:
        if module not in self.modules:
            raise Foreign(f"{name or 'it'} comes from {module}")
        return self.named(self.modules[module].body[0], name) if name else [self.modules[module]]

    def named(self, x: ast.AST, name: str) -> list[ast.AST]:
        """What a name is for the code at x: from the nearest loop, function or file that gives it a value."""
        path = {x}
        for up in self.around(x):
            if isinstance(up, IN_BRACKETS):
                for g in up.generators:
                    if g.iter in path:   # this loop does not know its own names yet
                        break
                    if name in names_in(g.target):
                        return self.pick(g.target, g.iter, True, name)
            elif isinstance(up, ast.For) and up.iter not in path and name in names_in(up.target):
                scope = next(s for s in self.around(up) if isinstance(s, SCOPES))
                return [v for at, find in self.given(scope)[name] if at is up or up in self.around(at) for v in find()]
            elif isinstance(up, ast.ClassDef) and name in ("self", "cls"):
                return [up]
            elif isinstance(up, (*FUNCTIONS, ast.Module)):
                found = [v for _at, find in self.given(up).get(name, []) for v in find()]
                args = [] if isinstance(up, ast.Module) or name in ("self", "cls") else \
                    [a for a in (*up.args.posonlyargs, *up.args.args, *up.args.kwonlyargs) if a.arg == name]
                if args and args[0].annotation and not found:
                    found = [k for k in self.called(args[0].annotation) if isinstance(k, ast.ClassDef)]
                    if found:
                        return found
                if args:
                    return found + self.argument(up, name)
                if name in self.given(up):
                    return found
                for _at, find in self.given(up).get("*", []):   # from ... import *
                    try:
                        return find.func(find.args[0], name)
                    except Unknown:
                        pass
            path.add(up)
        raise Unknown(f"no {name}")

    def pick(self, target: ast.AST, value: ast.AST, row: bool, name: str) -> list[ast.AST]:
        """What this name gets in 'target = value', or (row) in 'for target in value'."""
        found = []
        for v in self.rows(value) if row else [value]:
            if not isinstance(target, (ast.Tuple, ast.List)):
                found += self.values(v)
                continue
            for w in self.values(v):
                if not isinstance(w, ROWS) or len(w.elts) != len(target.elts):
                    raise Unknown(f"{name} in {ast.unparse(target)}")
                for part, piece in zip(target.elts, w.elts):
                    if name in names_in(part):
                        found += self.pick(part, piece, False, name)
        return found

    # --------------------------------------------------------- functions and classes
    def called(self, x: ast.AST) -> list[ast.AST]:
        """The functions or classes that this can be. [] is: no idea."""
        if x not in self._called:
            try:
                self._called[x] = [v for v in self.values(x) if isinstance(v, (*FUNCTIONS, ast.ClassDef))]
            except Foreign:
                self._called[x] = [LIBRARY]
            except Unknown:
                same = self.made.get(name_of(x), [])
                self._called[x] = same if len(same) == 1 else []
        return self._called[x]

    def called_as(self, *names: str) -> list[ast.Call]:
        """The calls of something with this name, also when an import gives it another one."""
        return [c for name in names for also in {name} | self.also.get(name, set()) for c in self.calls.get(also, [])]

    def calls_of(self, f: ast.AST) -> list[ast.Call]:
        """Every call of this function or class. Unknown when somebody else calls it, or it is not clear what a call calls."""
        a_class = isinstance(f, ast.ClassDef)
        calls = {c: self.called(c.func) for c in self.called_as(name_of(f), *["cls"] * a_class)}
        if not all(calls.values()) or not a_class and any(f in self.called(x) for x in self.passed.get(name_of(f), [])):
            raise Unknown(f"who calls {name_of(f) or 'the lambda'}")
        return [c for c, fs in calls.items() if f in fs]

    def below(self, kind: ast.ClassDef) -> list[ast.ClassDef]:
        """The classes that are made from this one."""
        found = [kind]
        for k in found:
            found += [y for y in self.made_from.get(k.name, []) if y not in found and any(k in self.called(b) for b in y.bases)]
        return found[1:]

    def new_ones(self, kind: ast.ClassDef) -> list[ast.Call]:
        """The calls that reach __init__ of this class: of itself, of a class below it, and super().__init__(...)."""
        calls = self.calls_of(kind)
        for k in self.below(kind):
            own = next((f for f in k.body if name_of(f) == "__init__"), None)
            calls += self.calls_of(k) if not own else \
                [c for c in ast.walk(own) if isinstance(c, ast.Call) and name_of(c.func) == "__init__"
                 and name_of(getattr(c.func.value, "func", None)) == "super"]
        return calls

    def argument(self, f: ast.AST, name: str) -> list[ast.AST]:
        """What the calls of a function give it under this name."""
        owner = self.up.get(f)
        method = isinstance(owner, ast.ClassDef)
        plain = [a.arg for a in (*f.args.posonlyargs, *f.args.args)]
        without = dict(zip(plain[::-1], f.args.defaults[::-1]))
        without.update({a.arg: d for a, d in zip(f.args.kwonlyargs, f.args.kw_defaults) if d is not None})
        calls = [] if isinstance(f, ast.Lambda) and name in without else \
            self.new_ones(owner) if method and name_of(f) == "__init__" else self.calls_of(f)
        return self.from_calls(calls, plain[method:], without, name)

    def from_calls(self, calls: list[ast.Call], order: list[str], without: dict[str, ast.AST], name: str) -> list[ast.AST]:
        found, missing = [], not calls
        for c in calls:
            args = []
            for a in c.args:
                rows = self.values(a.value) if isinstance(a, ast.Starred) else []
                if isinstance(a, ast.Starred) and not (len(rows) == 1 and isinstance(rows[0], ROWS)):
                    raise Unknown(f"{name} in {ast.unparse(c)}")
                args += rows[0].elts if rows else [a]
            by_name = {k.arg: k.value for k in c.keywords}
            if name in by_name:
                found += self.values(by_name[name])
            elif name in order and order.index(name) < len(args):
                found += self.values(args[order.index(name)])
            else:
                missing = True
        if missing and name not in without:
            raise Unknown(f"nothing gives {name}")
        return found + (self.values(without[name]) if missing else [])

    def attribute(self, kind: ast.ClassDef, name: str, one: ast.Call | None = None) -> list[ast.AST]:
        """self.name in a class, or in one object of it: a field, or what the class and its functions give it. The classes that
        it is made from and that are made from it count too: a page of Settings has its title in its own class."""
        family = [kind]
        for k in family:
            family += [y for b in k.bases for y in self.called(b) if isinstance(y, ast.ClassDef) and y not in family]
        found, seen = [], False
        for k in family + self.below(kind):
            fields = {name_of(x.target): x.value for x in k.body if isinstance(x, ast.AnnAssign)}
            if name in fields and "__init__" not in map(name_of, k.body):
                if self.below(k):
                    raise Unknown(f"{name} of {k.name}, which has classes below it")
                without = {field: value for field, value in fields.items() if value is not None}
                found += self.from_calls([one] if one else self.calls_of(k), [*fields], without, name)
                seen = True
                continue
            for scope, key in [(k, name), *((f, "." + name) for f in k.body if isinstance(f, FUNCTIONS))]:
                for _at, find in self.given(scope).get(key, []):
                    found += find()
                    seen = True
        if not seen:
            raise Unknown(f"no {name} in {kind.name}")
        return found

    # ------------------------------------------------------------------ values
    def values(self, x: ast.AST) -> list[ast.AST]:
        """What a piece of code can be: a text, a table, a function, a class, an object (the call that makes it) or a file."""
        if x in self._busy:   # a function that calls itself with its own argument
            return []
        self._busy.add(x)
        try:
            return self._values(x)
        finally:
            self._busy.discard(x)

    def _values(self, x: ast.AST) -> list[ast.AST]:
        if isinstance(x, (ast.Constant, ast.JoinedStr, ast.Dict, ast.Lambda, *ROWS, *IN_BRACKETS)):
            return [x]
        if isinstance(x, ast.IfExp):
            return self.values(x.body) + self.values(x.orelse)
        if isinstance(x, ast.BoolOp):
            return [v for y in x.values for v in self.values(y)]
        if isinstance(x, ast.NamedExpr):
            return self.values(x.value)
        if isinstance(x, ast.Name):
            return self.named(x, x.id)
        if isinstance(x, ast.Subscript):
            return self.at(x.value, x.slice)
        if isinstance(x, ast.BinOp) and isinstance(x.op, ast.Add):   # two tables, or a new text
            left = self.values(x.left)
            return left + self.values(x.right) if all(isinstance(v, (*ROWS, *IN_BRACKETS)) for v in left) else [x]
        if isinstance(x, ast.Attribute):
            return [w for v in self.values(x.value) for w in self.part(v, x)]
        if isinstance(x, ast.Call):
            what = name_of(x.func)
            if isinstance(x.func, ast.Attribute) and what == "get" and x.args:
                return self.at(x.func.value, x.args[0]) + [v for y in x.args[1:] if not itself(y, x.args[0]) for v in self.values(y)]
            if what == "next" and x.args:
                return [v for y in (*self.rows(x.args[0]), *x.args[1:]) for v in self.values(y)]
            if what in SAME and isinstance(x.func, ast.Name) and x.args:
                return self.values(x.args[0])
            if what == "enumerate":
                return [ast.List([ast.Tuple([ast.Constant(0), y]) for y in self.rows(x.args[0])])]
            if what in ("items", "keys", "values") and isinstance(x.func, ast.Attribute):
                pairs = [pair for v in self.values(x.func.value) for pair in self.pairs(v)]
                return [ast.List([ast.Tuple([k, v]) if what == "items" else v if what == "values" else k for k, v in pairs])]
            if what in CHANGE:
                return [x]
            made = self.called(x.func)
            if any(isinstance(f, ast.ClassDef) for f in made):
                return [x]
            backs = [y.value for f in made for y in ast.walk(f) if isinstance(y, ast.Return) and y.value]
            if backs:
                return [v for y in backs for v in self.values(y)]
        raise Unknown(ast.unparse(x))

    def part(self, v: ast.AST, x: ast.Attribute) -> list[ast.AST]:
        """The .name of a file, a class or an object."""
        if isinstance(v, ast.Module):
            return self.named(v.body[0], x.attr)
        kinds = [v] if isinstance(v, ast.ClassDef) else self.called(v.func) if isinstance(v, ast.Call) else []
        if not kinds or not isinstance(kinds[0], ast.ClassDef):
            raise Unknown(ast.unparse(x))
        return self.attribute(kinds[0], x.attr, v if isinstance(v, ast.Call) else None)

    def at(self, table: ast.AST, key: ast.AST) -> list[ast.AST]:
        """table[key]: what the key names, or everything in the table when the key is not a plain number or text."""
        plain, parts = isinstance(key, ast.Constant), []
        for v in self.values(table):
            if isinstance(v, (ast.Dict, ast.DictComp)):
                parts += [w for k, w in self.pairs(v) if not (plain and isinstance(k, ast.Constant) and k.value != key.value)]
            elif isinstance(v, (ast.Tuple, ast.List)) and plain and isinstance(key.value, int):
                parts += v.elts[key.value:][:1]
            elif isinstance(v, (*ROWS, *IN_BRACKETS)):
                parts += self.rows(v)
            elif not (isinstance(v, ast.Constant) and v.value is None):   # None: 'x = next(..., None)', it is not used then
                raise Unknown(ast.unparse(table))
        return [w for part in parts for w in self.values(part)]

    def pairs(self, table: ast.AST) -> list[tuple[ast.AST, ast.AST]]:
        """The keys and values of {...}."""
        if isinstance(table, ast.DictComp):
            return [(table.key, table.value)]
        if not isinstance(table, ast.Dict):
            raise Unknown(ast.unparse(table))
        found = []
        for k, v in zip(table.keys, table.values):
            found += [(k, v)] if k else [pair for more in self.values(v) for pair in self.pairs(more)]   # {**more}
        return found

    def rows(self, x: ast.AST) -> list[ast.AST]:
        """What a loop gets from this, one by one."""
        found = []
        for v in self.values(x):
            if isinstance(v, (ast.Dict, ast.DictComp)):
                found += [k for k, _v in self.pairs(v)]
            elif isinstance(v, ROWS):
                found += [z for y in v.elts for z in (self.rows(y.value) if isinstance(y, ast.Starred) else [y])]
            elif isinstance(v, IN_BRACKETS):
                found.append(v.elt)
            else:
                raise Unknown(ast.unparse(x))
        return found

    # ------------------------------------------------------------------- texts
    def english(self, call: ast.Call) -> tuple[set[str], int]:
        """The English texts of a call of t(), and how many it has with a part that changes."""
        if len(call.args) == 1 and isinstance(call.args[0], ast.Starred):
            found = self.at(call.args[0].value, ast.Constant(1))
        elif len(call.args) == 2:
            found = self.values(call.args[1])
        else:
            raise Unknown("not two texts")
        texts = {v.value for v in found if isinstance(v, ast.Constant) and isinstance(v.value, str) and v.value}
        changing = [v for v in found if not isinstance(v, ast.Constant)]
        if not texts and not changing or not all(isinstance(v, (ast.JoinedStr, ast.BinOp, ast.Call)) for v in changing):
            raise Unknown("no text")
        return texts, len(changing)
