"""Store search by Windows and macOS app names: 'Word' finds LibreOffice and OnlyOffice, 'Notepad' the BugOS Text
editor, 'WinRAR' Archives. The Store shows each hit with an 'Instead of Word' chip (bugos-store: search_aliases).

Two data files, read together so nothing is written down twice:
  * windows-apps.json, 'alternatieven' (the 'Did you use this on Windows?' list of the Windows programs page, read
    with bugos_wine_apps.lees): a Windows name such as 'Microsoft Office (Word, Excel, PowerPoint)' or
    '7-Zip / WinRAR / WinZip' and the Flathub app that does the same, with its own line of text;
  * windows-names.json: what that list does not say: more names (macOS, Dutch, other spellings), a second app, and
    BugOS's own apps (bugos-teksteditor, bugos-uitpakken ...), which open directly.

A name that is in both gets the apps of both: BugOS's own apps first (nothing to install), then windows-apps.json,
then windows-names.json. No Qt here: tools/test_store_aliases.py tests it on its own.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from bugos_base import t, zoeksleutel


def _default_path() -> Path:
    """windows-names.json next to the other BugOS data (/usr/share/bugos); from the repo, the repo's copy."""
    try:
        own = Path(__file__).resolve().parents[3] / "share" / "bugos" / "windows-names.json"
        if own.is_file():
            return own
    except (OSError, IndexError):
        pass
    return Path("/usr/share/bugos/windows-names.json")


NAMES_FILE = _default_path()   # tests replace it

# A BugOS app (its desktop id in /usr/share/applications), as opposed to a Flathub id.
BUILTIN = re.compile(r"^bugos-[a-z0-9-]+$")
# Vendor words in front of a name: 'Adobe Premiere' is also found as 'Premiere'.
VENDORS = ("microsoft ", "adobe ", "apple ", "windows ")
MIN_PREFIX = 3   # shorter searches only find a name they spell out completely ('7z', 'PS')
MAX_ALIASES = 4


@dataclass
class Target:
    app_id: str
    nl: str = ""
    en: str = ""
    name: str = ""    # the app's name when the Store's lists do not know it yet (windows-apps.json 'naam')

    @property
    def builtin(self) -> bool:
        return BUILTIN.match(self.app_id) is not None

    def text(self) -> str:
        return t(self.nl, self.en) if (self.nl or self.en) else ""


@dataclass
class Alias:
    key: str                                  # the name without vendor, as a search key ('premiere')
    name_nl: str
    name_en: str
    terms: dict[str, str] = field(default_factory=dict)   # search key -> the spelling it came from
    targets: list[Target] = field(default_factory=list)

    def name(self) -> str:
        return t(self.name_nl or self.name_en, self.name_en)

    def add_target(self, target: Target) -> None:
        if all(x.app_id.lower() != target.app_id.lower() for x in self.targets):
            self.targets.append(target)

    def add_term(self, spelling: str) -> None:
        spelling = " ".join(spelling.split())
        if not spelling:
            return
        self.terms.setdefault(zoeksleutel(spelling), spelling)
        short = _without_vendor(spelling)
        if short != spelling:
            self.terms.setdefault(zoeksleutel(short), short)


@dataclass
class Match:
    alias: Alias
    shown: str           # the name for the chip: 'Instead of {shown}'
    exact: bool

    def chip(self) -> str:
        return t("In plaats van {}", "Instead of {}").format(self.shown)


def _without_vendor(name: str) -> str:
    low = name.lower()
    for v in VENDORS:
        if low.startswith(v) and len(name) > len(v):
            return name[len(v):]
    return name


def _key(name: str) -> str:
    return zoeksleutel(_without_vendor(" ".join(name.split())))


def split_windows_name(name: str) -> list[str]:
    """The names in one 'windows' field of windows-apps.json: 'Microsoft Office (Word, Excel, PowerPoint)' ->
    ['Microsoft Office', 'Word', 'Excel', 'PowerPoint']; '7-Zip / WinRAR / WinZip' -> three names; 'Camera
    (Windows-app)' -> ['Camera'] (a bracket without commas says what it is, it is not a name)."""
    out: list[str] = []
    for part in name.split(" / "):
        part = part.strip()
        m = re.match(r"^(.*?)\s*\((.*)\)\s*$", part)
        if m:
            out.append(m.group(1).strip())
            if "," in m.group(2):
                out += [x.strip() for x in m.group(2).split(",")]
        else:
            out.append(part)
    return [x for x in out if x]


def _read_names(path: Path) -> list[dict]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = data.get("names") if isinstance(data, dict) else None
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not row["name"].strip():
            continue
        apps = row.get("apps", [])
        search = row.get("search", [])
        if not isinstance(apps, list) or not all(isinstance(a, str) for a in apps):
            continue
        if not isinstance(search, list) or not all(isinstance(s, str) for s in search):
            continue
        out.append(row)
    return out


def load(names_path: Path | None = None, alternatives: list[dict] | None = None) -> list[Alias]:
    """Every alias, merged from windows-apps.json ('alternatives'; default: bugos_wine_apps.lees()) and
    windows-names.json. A broken or missing file gives fewer aliases, never an error."""
    if alternatives is None:
        try:
            import bugos_wine_apps
            alternatives = bugos_wine_apps.lees()["alternatieven"]
        except (OSError, ValueError, KeyError, ImportError):
            alternatives = []
    by_key: dict[str, Alias] = {}
    order: list[str] = []

    def alias_for(name_nl: str, name_en: str) -> Alias:
        key = _key(name_en)
        if key not in by_key:
            by_key[key] = Alias(key, name_nl if name_nl != name_en else "", name_en)
            order.append(key)
        a = by_key[key]
        a.add_term(name_en)
        if name_nl:
            a.add_term(name_nl)
        return a

    for alt in alternatives:
        nl_names = split_windows_name(alt.get("windows", ""))
        en_names = split_windows_name(alt.get("windows_en") or alt.get("windows", ""))
        if len(en_names) != len(nl_names):
            en_names = nl_names
        for nl_name, en_name in zip(nl_names, en_names):
            alias_for(nl_name, en_name).add_target(Target(alt["id"], alt.get("nl", ""), alt.get("en", ""),
                                                          alt.get("naam", "")))

    for row in _read_names(names_path or NAMES_FILE):
        a = alias_for(row.get("name_nl") or "", row["name"])
        if row.get("name_nl"):
            a.name_nl = row["name_nl"]
        a.name_en = row["name"]
        for s in row.get("search", []):
            a.add_term(s)
        for i, app_id in enumerate(row["apps"]):
            note = (row.get("nl", ""), row.get("en", "")) if i == 0 else ("", "")
            a.add_target(Target(app_id, *note))

    aliases = [by_key[k] for k in order if by_key[k].targets]
    for a in aliases:
        # BugOS's own apps first (they open at once), otherwise the order of the files (stable sort).
        a.targets.sort(key=lambda x: 0 if x.builtin else 1)
    return aliases


_cache: list[Alias] | None = None


def aliases() -> list[Alias]:
    """load(), once per process (the Store asks on every key press)."""
    global _cache
    if _cache is None:
        _cache = load()
    return _cache


def _shown(alias: Alias, spelling: str, exact_name: bool) -> str:
    """What the chip names: the alias's own name when you typed it (or an internal spelling such as 'winword'),
    otherwise the name you typed ('Finder', 'Safari', 'PowerShell')."""
    if exact_name or spelling == spelling.lower():
        return alias.name()
    return spelling


def find(query: str, pool: list[Alias] | None = None) -> list[Match]:
    """The aliases a search means: a name that starts with what you typed (from 3 letters on), or exactly it. Exact
    names first, then in file order; at most MAX_ALIASES."""
    q = " ".join(zoeksleutel(query).split())
    if not q:
        return []
    hits: list[tuple[int, int, Match]] = []
    for i, a in enumerate(aliases() if pool is None else pool):
        best: tuple[int, str] | None = None
        for key, spelling in a.terms.items():
            if key == q:
                rank = 0
            elif len(q) >= MIN_PREFIX and key.startswith(q):
                rank = 1
            else:
                continue
            if best is None or rank < best[0]:
                best = (rank, spelling)
        if best is None:
            continue
        own = zoeksleutel(best[1]) in (zoeksleutel(a.name_en), zoeksleutel(a.name_nl or a.name_en),
                                       _key(a.name_en))
        hits.append((best[0], i, Match(a, _shown(a, best[1], own), best[0] == 0)))
    hits.sort(key=lambda h: (h[0], h[1]))
    return [h[2] for h in hits[:MAX_ALIASES]]
