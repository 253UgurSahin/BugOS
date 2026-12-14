"""Code in de BugOS Teksteditor: welke taal een bestand is, de kleurtjes, en de slimme toetsen. Zonder venster, dus
te testen.

Jip-en-Janneke:
  - Aan de naam (en de eerste regel, zoals '#!/bin/bash') ziet de Teksteditor welke taal het is: Python, JavaScript,
    HTML, CSS, JSON, een script, Markdown ... Gewone tekst blijft gewone tekst, zonder kleurtjes.
  - Per regel zegt kleur_regel() welke stukjes een woord van de taal zijn, tekst tussen aanhalingstekens, een getal of
    commentaar. Wat over meer regels gaat (een blok commentaar, een docstring) onthoudt hij met een 'staat'.
  - De slimme toetsen: na Enter even ver inspringen (en verder na ':' of '{'), commentaar aan en uit met Ctrl+/,
    en welk haakje bij welk hoort.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePath

from bugos_base import t

# De soorten stukjes, met hun kleur (licht, donker) en of ze schuin of vet zijn.
KLEUREN = {
    "kw": ("#CF222E", "#FF7B72", ""),        # een woord van de taal (if, def, return)
    "str": ("#0A3069", "#A5D6FF", ""),       # tekst tussen aanhalingstekens
    "com": ("#6E7781", "#8B949E", "i"),      # commentaar
    "num": ("#0550AE", "#79C0FF", ""),       # getallen (en kleuren als #ff0000)
    "fn": ("#8250DF", "#D2A8FF", ""),        # een functie die je aanroept of maakt
    "type": ("#953800", "#FFA657", ""),      # namen van soorten (class Kat, int, String)
    "dec": ("#953800", "#FFA657", ""),       # @decorator
    "tag": ("#116329", "#7EE787", ""),       # <div> in HTML
    "attr": ("#0550AE", "#79C0FF", ""),      # class= in HTML, color: in CSS
    "key": ("#116329", "#7EE787", ""),       # sleutels in JSON, YAML en ini
    "var": ("#953800", "#FFA657", ""),       # $NAAM in een script
    "kop": ("#0550AE", "#79C0FF", "b"),      # # Kop in Markdown, [stuk] in ini
    "vet": ("#24292F", "#E6EDF3", "b"),      # **vet** in Markdown
    "link": ("#0969DA", "#58A6FF", ""),      # [tekst](adres) in Markdown
}

# Staten voor wat over meer regels doorloopt.
GEWOON, BLOK, DRIE_DUBBEL, DRIE_ENKEL, HTML_COM, HEK = 0, 1, 2, 3, 4, 5


@dataclass
class Taal:
    sleutel: str
    naam: str
    extensies: tuple[str, ...] = ()
    namen: tuple[str, ...] = ()              # hele bestandsnamen (Makefile, Dockerfile)
    commentaar: str = ""                     # voor Ctrl+/
    blok: tuple[str, str] | None = None      # commentaar over meer regels: (begin, eind)
    inspring_na: str = ""                    # na deze tekens aan het eind van een regel: verder inspringen
    regels: list[tuple[str, str]] = field(default_factory=list)   # (soort, regex), in volgorde van voorrang
    hoofdletters: bool = True                # False: woorden zonder op hoofdletters te letten (SQL)
    _re: re.Pattern | None = None

    @property
    def is_code(self) -> bool:
        return self.sleutel != "tekst"

    def patroon(self) -> re.Pattern:
        if self._re is None:
            delen = [f"(?P<g{i}>{r})" for i, (_s, r) in enumerate(self.regels)]
            vlag = re.MULTILINE | (0 if self.hoofdletters else re.IGNORECASE)
            self._re = re.compile("|".join(delen) if delen else r"(?!x)x", vlag)
        return self._re


def _woorden(*woorden: str) -> str:
    return r"\b(?:" + "|".join(sorted({w for ws in woorden for w in ws.split()}, key=len, reverse=True)) + r")\b"


_STR2 = r'"(?:[^"\\\n]|\\.)*"?'
_STR1 = r"'(?:[^'\\\n]|\\.)*'?"
_NUM = r"\b(?:0[xX][\da-fA-F_]+|0[bB][01_]+|0[oO][0-7_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)[jJlLuUfF]?\b"
_FN = r"\b[A-Za-z_]\w*(?=\s*\()"
_TYPE = r"\b[A-Z][A-Za-z0-9_]*[a-z][A-Za-z0-9_]*\b"

_JS_KW = """break case catch class const continue debugger default delete do else export extends finally for from
    function if import in instanceof let new of return static super switch this throw try typeof var void while with
    yield async await true false null undefined NaN Infinity interface type enum implements private public protected
    readonly abstract declare namespace as"""
_C_KW = """auto break case char const continue default do double else enum extern float for goto if inline int long
    register return short signed sizeof static struct switch typedef union unsigned void volatile while bool true false
    nullptr NULL class public private protected virtual override template typename namespace using new delete this
    throw try catch const_cast static_cast include define ifdef ifndef endif pragma"""
_JAVA_KW = """abstract assert boolean break byte case catch char class const continue default do double else enum extends
    final finally float for if implements import instanceof int interface long native new package private protected
    public return short static super switch synchronized this throw throws transient try void volatile while true false
    null var record sealed permits yield string bool object base namespace using readonly async await override virtual
    out ref in is as fun val when object companion data internal lateinit"""
_GO_KW = """break case chan const continue default defer else fallthrough for func go goto if import interface map package
    range return select struct switch type var true false nil iota string int int64 float64 bool error byte rune"""
_RUST_KW = """as async await break const continue crate dyn else enum extern false fn for if impl in let loop match mod
    move mut pub ref return self Self static struct super trait true type unsafe use where while i32 i64 u8 u32 u64
    usize f32 f64 bool str String Vec Option Some None Result Ok Err Box"""
_PY_KW = """and as assert async await break class continue def del elif else except finally for from global if import in
    is lambda nonlocal not or pass raise return try while with yield match case None True False self cls"""
_PY_BUILTIN = """print len range int str float list dict set tuple bool open isinstance issubclass super type enumerate zip
    map filter sorted reversed min max sum any all abs round input repr hash id iter next getattr setattr hasattr
    object bytes bytearray format vars dir Exception ValueError TypeError KeyError IndexError OSError RuntimeError
    StopIteration NotImplementedError AttributeError ImportError FileNotFoundError PermissionError"""
_SH_KW = """if then else elif fi for in do done case esac while until function return local export readonly declare
    unset shift exit break continue source echo printf read cd test set trap eval exec true false"""
_SQL_KW = """select from where and or not insert into values update set delete create table drop alter add column index
    primary key foreign references join left right inner outer full on as order by group having limit offset distinct
    union all null is in like between exists case when then else end default unique view begin commit rollback
    integer int text varchar char boolean date timestamp real float count sum avg min max"""
_PHP_KW = """abstract and array as break callable case catch class clone const continue declare default do echo else
    elseif empty enddeclare endfor endforeach endif endswitch endwhile extends final finally fn for foreach function
    global if implements include include_once instanceof insteadof interface isset list match namespace new or print
    private protected public readonly require require_once return static switch throw trait try unset use var while
    yield true false null"""


def _c_familie(sleutel: str, naam: str, ext: tuple[str, ...], kw: str, extra: list[tuple[str, str]] | None = None,
               templates: bool = False) -> Taal:
    regels = [("com", r"//.*"), ("blok", r"/\*")]
    regels += [("str", r"`[^`\n]*`?")] if templates else []
    regels += [("str", _STR2), ("str", _STR1)] + (extra or [])
    regels += [("kw", _woorden(kw)), ("num", _NUM), ("fn", _FN), ("type", _TYPE)]
    return Taal(sleutel, naam, ext, commentaar="//", blok=("/*", "*/"), inspring_na="{[(", regels=regels)


TALEN: dict[str, Taal] = {}


def _voeg(t: Taal) -> None:
    TALEN[t.sleutel] = t


_voeg(Taal("tekst", t("Platte tekst", "Plain text"), (".txt", ".text", ".log")))
_voeg(Taal("python", "Python", (".py", ".pyw", ".pyi"), commentaar="#", inspring_na=":([{",
           regels=[("drie", r"[rRbBuUfF]{0,2}(?:\"\"\"|''')"), ("com", r"#.*"),
                   ("str", r"[rRbBuUfF]{0,2}" + _STR2), ("str", r"[rRbBuUfF]{0,2}" + _STR1),
                   ("dec", r"^\s*@[\w.]+"), ("def", r"(?<=\bdef\s)\w+|(?<=\bclass\s)\w+"),
                   ("kw", _woorden(_PY_KW)), ("type", _woorden(_PY_BUILTIN)), ("num", _NUM), ("fn", _FN),
                   ("type", _TYPE)]))
_voeg(_c_familie("javascript", "JavaScript", (".js", ".mjs", ".cjs", ".jsx"), _JS_KW, templates=True))
_voeg(_c_familie("typescript", "TypeScript", (".ts", ".tsx", ".mts"), _JS_KW + " string number boolean any never "
                 "unknown void object", templates=True))
_voeg(_c_familie("c", "C / C++", (".c", ".h", ".cpp", ".hpp", ".cc", ".cxx", ".hh", ".ino"), _C_KW,
                 extra=[("dec", r"^\s*#\s*\w+")]))
_voeg(_c_familie("java", "Java", (".java",), _JAVA_KW, extra=[("dec", r"@\w+")]))
_voeg(_c_familie("csharp", "C#", (".cs",), _JAVA_KW, extra=[("dec", r"^\s*\[\w+.*\]\s*$")]))
_voeg(_c_familie("kotlin", "Kotlin", (".kt", ".kts"), _JAVA_KW, extra=[("dec", r"@\w+")]))
_voeg(_c_familie("go", "Go", (".go",), _GO_KW, templates=True))
_voeg(_c_familie("rust", "Rust", (".rs",), _RUST_KW, extra=[("dec", r"#!?\[[^\]]*\]"), ("fn", r"\b\w+!")]))
_voeg(_c_familie("php", "PHP", (".php",), _PHP_KW, extra=[("var", r"\$\w+"), ("com", r"#.*")]))
_voeg(Taal("json", "JSON", (".json", ".jsonc", ".geojson", ".webmanifest"), commentaar="//", inspring_na="{[",
           regels=[("com", r"//.*"), ("key", r'"(?:[^"\\\n]|\\.)*"(?=\s*:)'), ("str", _STR2),
                   ("kw", r"\b(?:true|false|null)\b"), ("num", r"-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b")]))
_voeg(Taal("html", "HTML", (".html", ".htm", ".xhtml", ".xml", ".svg", ".vue", ".ui", ".qml.ui"),
           blok=("<!--", "-->"), inspring_na=">",
           regels=[("htmlcom", r"<!--"), ("tag", r"</?[\w:.-]+|/?>|<!\w+"), ("attr", r"\b[\w:.-]+(?=\s*=)"),
                   ("str", _STR2), ("str", _STR1), ("num", r"&\w+;|&#\d+;")]))
_voeg(Taal("css", "CSS", (".css", ".scss", ".less", ".qss"), blok=("/*", "*/"), inspring_na="{",
           regels=[("blok", r"/\*"), ("com", r"//.*"), ("str", _STR2), ("str", _STR1), ("kw", r"@[\w-]+"),
                   ("attr", r"[\w-]+(?=\s*:(?!:))"), ("num", r"#[0-9a-fA-F]{3,8}\b"),
                   ("num", r"-?\b\d+(?:\.\d+)?(?:px|em|rem|%|vh|vw|s|ms|pt|deg|fr)?\b"), ("fn", r"[\w-]+(?=\()"),
                   ("tag", r"[.#][\w-]+"), ("kw", r"!important")]))
_voeg(Taal("shell", t("Shell-script", "Shell script"), (".sh", ".bash", ".zsh", ".ksh", ".bashrc", ".profile", ".env"),
           namen=("Makefile", "makefile", "GNUmakefile", "Dockerfile", "Containerfile", ".bashrc", ".bash_profile",
                  ".profile", ".zshrc", "PKGBUILD"),
           commentaar="#", inspring_na="{(",
           regels=[("com", r"(?<![\w$])#.*"), ("str", _STR2), ("str", _STR1), ("var", r"\$\{[^}\n]*\}?|\$[\w@#?$!*-]"),
                   ("kw", _woorden(_SH_KW, "FROM RUN COPY ADD CMD ENTRYPOINT ENV ARG WORKDIR EXPOSE LABEL USER")),
                   ("fn", r"^\s*[\w-]+(?=\s*\(\)\s*\{?)"), ("num", r"\b\d+\b")]))
_voeg(Taal("powershell", "PowerShell / batch", (".ps1", ".psm1", ".bat", ".cmd"), commentaar="#", inspring_na="{(",
           hoofdletters=False,
           regels=[("com", r"(?:#|\brem\b|::).*"), ("str", _STR2), ("str", _STR1), ("var", r"\$[\w:]+|%[\w]+%"),
                   ("kw", _woorden("if else elseif foreach for while do switch function param return begin process "
                                   "end try catch finally throw echo set goto call exit off on")),
                   ("fn", r"\b[A-Z][a-z]+-[A-Z]\w+"), ("num", r"\b\d+\b")]))
_voeg(Taal("markdown", "Markdown", (".md", ".markdown", ".mdown"), blok=("<!--", "-->"),
           regels=[("hek", r"^\s*(?:```|~~~)"), ("htmlcom", r"<!--"), ("kop", r"^#{1,6}\s.*"), ("com", r"^\s*>.*"),
                   ("str", r"`[^`\n]+`"), ("vet", r"\*\*[^*\n]+\*\*|__[^_\n]+__"),
                   ("link", r"!?\[[^\]\n]*\]\([^)\n]*\)|<https?://[^>\s]+>"), ("kw", r"^\s*(?:[-*+]|\d+[.)])(?=\s)")]))
_voeg(Taal("yaml", "YAML", (".yaml", ".yml"), commentaar="#", inspring_na=":",
           regels=[("com", r"(?<!\S)#.*"), ("key", r"^\s*(?:-\s+)?[\w./-]+(?=\s*:(?:\s|$))"), ("str", _STR2),
                   ("str", _STR1), ("kw", r"\b(?:true|false|null|yes|no|on|off)\b|^---|^\.\.\."),
                   ("var", r"[&*][\w-]+"), ("num", r"(?<![\w.])-?\d+(?:\.\d+)?\b")]))
_voeg(Taal("ini", t("Instellingen (ini, toml, conf)", "Settings (ini, toml, conf)"),
           (".ini", ".cfg", ".conf", ".toml", ".desktop", ".service",
            ".properties", ".editorconfig", ".gitconfig", ".rc"),
           namen=(".gitignore", ".gitattributes", ".npmrc", "kdeglobals"), commentaar="#",
           regels=[("com", r"^\s*[#;].*"), ("kop", r"^\s*\[[^\]\n]*\]"), ("key", r"^\s*[\w.\-/@]+(?=\s*=)"),
                   ("str", _STR2), ("str", _STR1), ("kw", r"\b(?:true|false|yes|no|on|off)\b"),
                   ("num", r"(?<![\w.])-?\d+(?:\.\d+)?\b")]))
_voeg(Taal("sql", "SQL", (".sql",), commentaar="--", blok=("/*", "*/"), inspring_na="(", hoofdletters=False,
           regels=[("com", r"--.*"), ("blok", r"/\*"), ("str", _STR1), ("str", _STR2), ("kw", _woorden(_SQL_KW)),
                   ("num", _NUM), ("fn", _FN)]))
_voeg(Taal("subtitels", t("Ondertitels (srt)", "Subtitles (srt)"), (".srt", ".vtt"),
           regels=[("num", r"^\d+$"), ("com", r"^\d\d:\d\d:\d\d[,.]\d+\s*-->.*$"), ("tag", r"</?\w+>")]))
_voeg(Taal("csv", "CSV", (".csv", ".tsv"), regels=[("str", _STR2), ("com", r"[,;\t]"),
                                                   ("num", r"(?<![\w.])-?\d+(?:[.,]\d+)?\b")]))

_SHEBANG = {"python": "python", "bash": "shell", "sh": "shell", "zsh": "shell", "node": "javascript",
            "env python": "python", "php": "php", "pwsh": "powershell"}


def taal_van(naam: str | PurePath | None, eerste_regel: str = "") -> Taal:
    """Welke taal bij dit bestand hoort: aan de naam, de extensie, of '#!/usr/bin/python3' bovenaan."""
    if naam:
        p = PurePath(naam)
        for t in TALEN.values():
            if p.name in t.namen:
                return t
        laag = p.name.lower()
        for t in TALEN.values():
            if any(laag.endswith(e) for e in t.extensies):
                return t
    if eerste_regel.startswith("#!"):
        regel = eerste_regel[2:].strip()
        for sleutel, taal in _SHEBANG.items():
            woorden = regel.replace("/", " ").split()
            if any(w == sleutel or w.startswith(sleutel) for w in woorden[-2:]) or sleutel in regel:
                return TALEN[taal]
    if eerste_regel.lstrip().lower().startswith(("<!doctype html", "<html", "<?xml")):
        return TALEN["html"]
    return TALEN["tekst"]


# ===================================================================================================== kleurtjes

_EINDE = {BLOK: "*/", DRIE_DUBBEL: '"""', DRIE_ENKEL: "'''", HTML_COM: "-->"}


def kleur_regel(regel: str, staat: int, taal: Taal) -> tuple[list[tuple[int, int, str]], int]:
    """De gekleurde stukjes van één regel: [(begin, lengte, soort)], en de staat aan het eind van de regel."""
    stukjes: list[tuple[int, int, str]] = []
    pos = 0
    n = len(regel)
    if not taal.regels:
        return stukjes, GEWOON
    if staat == HEK:
        # In een blok code in Markdown: alles als code, tot het hek dicht gaat.
        if re.match(r"^\s*(?:```|~~~)", regel):
            stukjes.append((0, n, "str"))
            return stukjes, GEWOON
        stukjes.append((0, n, "str"))
        return stukjes, HEK
    if staat in _EINDE:
        eind = regel.find(_EINDE[staat])
        soort = "str" if staat in (DRIE_DUBBEL, DRIE_ENKEL) else "com"
        if eind < 0:
            stukjes.append((0, n, soort))
            return stukjes, staat
        pos = eind + len(_EINDE[staat])
        stukjes.append((0, pos, soort))
    patroon = taal.patroon()
    while pos < n:
        m = patroon.search(regel, pos)
        if m is None:
            break
        soort = taal.regels[int(m.lastgroup[1:])][0]
        begin, eind = m.start(), m.end()
        if eind == begin:
            pos = begin + 1
            continue
        if soort in ("blok", "htmlcom", "drie"):
            sluit = {"blok": "*/", "htmlcom": "-->"}.get(soort) or m.group().lstrip("rRbBuUfF")
            nieuw = {"blok": BLOK, "htmlcom": HTML_COM}.get(soort) or (DRIE_DUBBEL if sluit == '"""' else DRIE_ENKEL)
            zoek = regel.find(sluit, eind)
            kleur = "str" if soort == "drie" else "com"
            if zoek < 0:
                stukjes.append((begin, n - begin, kleur))
                return stukjes, nieuw
            eind = zoek + len(sluit)
            stukjes.append((begin, eind - begin, kleur))
        elif soort == "hek":
            stukjes.append((begin, n - begin, "str"))
            return stukjes, HEK
        elif soort == "def":
            stukjes.append((begin, eind - begin, "fn"))
        else:
            stukjes.append((begin, eind - begin, soort))
        pos = eind
    return stukjes, GEWOON


# ===================================================================================================== slimme toetsen

PAREN = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'", "`": "`"}
SLUITERS = {")": "(", "]": "[", "}": "{"}


def inspringing(regel: str) -> str:
    return regel[:len(regel) - len(regel.lstrip(" \t"))]


def stap_van(tekst: str) -> str:
    """Hoe dit bestand inspringt: met tabs of met spaties (en hoeveel). Gewoon: 4 spaties."""
    tabs = spaties = 0
    breedtes: dict[int, int] = {}
    vorige = 0
    for regel in tekst.splitlines()[:2000]:
        if not regel.strip():
            continue
        if regel.startswith("\t"):
            tabs += 1
            continue
        nu = len(regel) - len(regel.lstrip(" "))
        if nu:
            spaties += 1
        verschil = abs(nu - vorige)
        if verschil in (2, 4, 8):
            breedtes[verschil] = breedtes.get(verschil, 0) + 1
        vorige = nu
    if tabs > spaties:
        return "\t"
    if breedtes:
        return " " * max(breedtes, key=lambda b: (breedtes[b], b == 4))
    return "    "


def nieuwe_inspringing(voor_cursor: str, taal: Taal, stap: str = "    ") -> str:
    """Hoe ver de nieuwe regel na Enter inspringt: even ver als deze, en een stap verder na ':' of '{'."""
    basis = inspringing(voor_cursor)
    kaal = voor_cursor.rstrip()
    if taal.commentaar and kaal.lstrip().startswith(taal.commentaar):
        return basis
    if kaal and taal.inspring_na and kaal[-1] in taal.inspring_na:
        if taal.sleutel == "html" and (kaal.endswith("/>") or re.search(r"</[\w:.-]+>$", kaal)
                                       or not re.search(r"<[\w:.-]+[^<]*>$", kaal)):
            return basis
        return basis + stap
    return basis


def wissel_commentaar(regels: list[str], taal: Taal) -> list[str]:
    """Ctrl+/: staan alle (niet-lege) regels in commentaar, dan eruit; anders er allemaal in."""
    if taal.commentaar:
        teken = taal.commentaar
        gevuld = [r for r in regels if r.strip()]
        if not gevuld:
            return regels
        if all(r.lstrip().startswith(teken) for r in gevuld):
            uit = []
            for r in regels:
                i = r.find(teken)
                if i < 0 or r[:i].strip():
                    uit.append(r)
                    continue
                rest = r[i + len(teken):]
                uit.append(r[:i] + (rest[1:] if rest.startswith(" ") else rest))
            return uit
        minste = min(len(inspringing(r)) for r in gevuld)
        return [r[:minste] + teken + " " + r[minste:] if r.strip() else r for r in regels]
    if taal.blok:
        begin, eind = taal.blok
        tekst = "\n".join(regels)
        kaal = tekst.strip()
        if kaal.startswith(begin) and kaal.endswith(eind):
            i, j = tekst.find(begin), tekst.rfind(eind)
            binnen = tekst[i + len(begin):j]
            binnen = binnen[1:] if binnen.startswith(" ") else binnen
            binnen = binnen[:-1] if binnen.endswith(" ") else binnen
            return (tekst[:i] + binnen + tekst[j + len(eind):]).split("\n")
        basis = inspringing(regels[0]) if regels else ""
        tekst_zonder = tekst[len(basis):]
        return (basis + begin + " " + tekst_zonder + " " + eind).split("\n")
    return regels


def zoek_paar(tekst: str, pos: int, max_afstand: int = 200_000) -> int | None:
    """Het haakje dat hoort bij het haakje op 'pos' (of None). Gewoon tellen, zonder op tekst of commentaar te letten."""
    if not 0 <= pos < len(tekst):
        return None
    c = tekst[pos]
    if c in "([{":
        sluit, stap = PAREN[c], 1
    elif c in ")]}":
        sluit, stap = SLUITERS[c], -1
    else:
        return None
    diepte = 0
    i = pos
    grens = max(0, pos - max_afstand), min(len(tekst), pos + max_afstand)
    while grens[0] <= i < grens[1]:
        if tekst[i] == c:
            diepte += 1
        elif tekst[i] == sluit:
            diepte -= 1
            if diepte == 0:
                return i
        i += stap
    return None


def mag_sluiten(teken: str, voor: str, na: str) -> bool:
    """Mag bij dit teken meteen het sluitteken erbij? Alleen als erna niets 'plakt' (een woord); en een ' na een
    letter is een apostrof (don't), geen tekst."""
    if na and (na.isalnum() or na == "_" or (na in "\"'`" and teken in "\"'`")):
        return False
    if teken in "\"'`":
        if voor and (voor.isalnum() or voor == "_"):
            return False
    return True


def overeenkomst(zoek: str, doel: str) -> int | None:
    """Voor de opdrachtenzoeker: past 'zoek' op 'doel' (de letters in volgorde)? Een score (lager is beter), of None."""
    zoek, doel = zoek.lower().strip(), doel.lower()
    if not zoek:
        return 0
    i = doel.find(zoek)
    if i >= 0:
        return i if i == 0 or not doel[i - 1].isalnum() else 10 + i
    pos, gaten = 0, 0
    for c in zoek:
        if c == " ":
            continue
        j = doel.find(c, pos)
        if j < 0:
            return None
        gaten += j - pos
        pos = j + 1
    return 100 + gaten
