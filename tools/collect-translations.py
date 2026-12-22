#!/usr/bin/env python3
"""Collect the English texts of the BugOS apps for translators (docs/TRANSLATING.md).

Usage:  python3 tools/collect-translations.py [language]
  without a language -> makes template.json again
  with one, like de  -> adds the new texts to de.json; what is translated stays

In the code every text is there twice: t("Nederlands", "English"). This finds the English ones and puts them in a JSON file,
{ "English text": "" }, where a translator fills in the empty places.
"""

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRONNEN = ROOT / "system_files" / "usr"
DOEL = BRONNEN / "share" / "bugos" / "translations"  # hier zoeken de apps (bugos_base.VERTALINGEN)


# Texts with a part that changes, by the kind of program: t(..., f"...") and t "..." "... $n". They cannot be looked up (yet).
OVERGESLAGEN = {"Python": 0, "bash": 0}


def uit_python(pad: Path) -> set[str]:
    teksten = set()
    try:
        boom = ast.parse(pad.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return teksten
    for knoop in ast.walk(boom):
        if isinstance(knoop, ast.Call) and isinstance(knoop.func, ast.Name) and knoop.func.id == "t" \
                and len(knoop.args) == 2:
            if isinstance(knoop.args[1], ast.Constant) and isinstance(knoop.args[1].value, str):
                teksten.add(knoop.args[1].value)
            elif isinstance(knoop.args[1], ast.JoinedStr):
                OVERGESLAGEN["Python"] += 1
    return teksten


BASH_T = re.compile(r'(?<![\w$.-])t\s+(?:\\\s*)?"((?:[^"\\$]|\\.)*)"\s+(?:\\\s*)?"((?:[^"\\$]|\\.)*)"')
BASH_CALL = re.compile(r'(?<![\w$.-])t\s+(?:\\\s*)?"')


def uit_bash(pad: Path) -> set[str]:
    tekst = re.sub(r"^\s*#.*", "", pad.read_text(encoding="utf-8", errors="ignore"), flags=re.M)
    gevonden = [*BASH_T.finditer(tekst)]
    OVERGESLAGEN["bash"] += len(BASH_CALL.findall(tekst)) - len(gevonden)
    # As bash passes it on: "Say \"hello\"" asks for Say "hello". A \n stays as it is, also in the dictionary.
    return {re.sub(r'\\([$`"\\])', r"\1", m.group(2)) for m in gevonden}


def main() -> int:
    if len(sys.argv) > 2 or sys.argv[1:] and not re.fullmatch("[a-z]{2,3}", sys.argv[1]):
        print(__doc__.strip())
        return 0 if sys.argv[1:] in (["-h"], ["--help"]) else 2
    teksten: set[str] = set()
    OVERGESLAGEN.update(Python=0, bash=0)
    for pad in BRONNEN.rglob("*"):
        if not pad.is_file():
            continue
        kop = pad.read_bytes()[:40]
        if pad.suffix == ".py" or kop.startswith(b"#!/usr/bin/python3"):
            teksten |= uit_python(pad)
        elif pad.suffix == ".sh" or kop.startswith(b"#!/usr/bin/bash"):
            teksten |= uit_bash(pad)

    naam = (sys.argv[1] if len(sys.argv) > 1 else "template") + ".json"
    bestand = DOEL / naam
    oud = {}
    if bestand.exists():
        oud = json.loads(bestand.read_text(encoding="utf-8"))
    nieuw = {k: oud.get(k, "") for k in sorted(teksten)}
    klaar = sum(1 for v in nieuw.values() if v)
    # Work of a volunteer: it stays, for when the text comes back or a new one looks like it.
    gone = {k: v for k, v in oud.items() if v and k not in nieuw}
    DOEL.mkdir(parents=True, exist_ok=True)
    bestand.write_text(json.dumps(nieuw | gone, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{bestand.relative_to(ROOT)}: {len(nieuw)} texts, {klaar} translated")
    if gone:
        print(f"Not used now: {len(gone)} translated text{'s' * (len(gone) > 1)} that BugOS no longer has. They stay at the end of "
              "the file:" + "".join(f"\n  {k}" for k in gone))
    if any(OVERGESLAGEN.values()):
        print(f"Skipped, because a part of the text changes: {OVERGESLAGEN['Python']} in Python and {OVERGESLAGEN['bash']} in "
              "bash; see docs/TRANSLATING.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
