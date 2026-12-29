#!/usr/bin/env python3
"""Collect the English texts of the BugOS apps for translators (docs/TRANSLATING.md).

Usage:  python3 tools/collect-translations.py [language]
  without a language -> makes template.json again
  with one, like de  -> adds the new texts to de.json; what is translated stays

In the code every text is there twice: t("Nederlands", "English"). This finds the English ones and puts them in a JSON file,
{ "English text": "" }, where a translator fills in the empty places. A text that comes from a table, a class or an argument is
found too (texts_by_name.py); a call of t() of which the text cannot be found is named.
"""

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRONNEN = ROOT / "system_files" / "usr"
sys.path[:0] = [str(ROOT / "tools"), str(BRONNEN / "lib" / "bugos" / "python")]
from bugos_base import other_parts  # noqa: E402
from texts_by_name import Programs, Unknown  # noqa: E402

DOEL = BRONNEN / "share" / "bugos" / "translations"  # hier zoeken de apps (bugos_base.VERTALINGEN)


# Calls of t() that get their texts from a file: which function, and the files (in usr/share). No file: there is nothing for a
# translator, only names of programs, or texts that stand in the code too (settings-index.json is made from the pages).
FROM_FILES = {
    "bugos_download_apps.DownloadApp.display": (),
    "bugos_overstap_toepassen.suggesties": ("bugos/overstap-apps.json",),
    "bugos_settings_search.text_of": (),
    "bugos_start_search.what_it_is": (),
    "bugos_store_aliases.Alias.name": (),
    "bugos_store_aliases.Target.text": ("bugos/windows-apps.json", "bugos/windows-names.json"),
    "bugos_ui.app_identity": ("applications/bugos-*.desktop",),
}
# Texts with a part that changes, by the kind of program: t(..., f"...") and t "..." "... $n". They cannot be looked up (yet).
OVERGESLAGEN = {"Python": 0, "bash": 0}


def uit_python(*paden: Path, unclear: list[str] | None = None) -> set[str]:
    """The texts of these programs. unclear gets the calls of which the text cannot be found."""
    programs, teksten = Programs(), set()
    for pad in paden:
        try:
            boom = ast.parse(pad.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        # With a t() of its own (bugos-start-data) a program does not read the dictionaries.
        if pad.stem == "bugos_base" or not any(isinstance(x, ast.FunctionDef) and x.name == "t" for x in boom.body):
            programs.add(pad, boom)
    for call in programs.called_as("t"):
        pad, function = programs.place(call)
        files = FROM_FILES.get(f"{pad.stem}.{function}")
        try:
            found, changing = programs.english(call) if files is None else ({*uit_bestand(*files)}, 0)
        except Unknown as e:
            if unclear is not None:
                unclear.append(f"{pad.name}:{call.lineno} {ast.unparse(call)}: {e}")
            continue
        teksten |= found
        OVERGESLAGEN["Python"] += changing
    return teksten


def uit_bestand(*names: str) -> set[str]:
    """The texts of files that are no program: "en" in a JSON file, Name in a .desktop file."""
    teksten = set()
    for pad in (p for name in names for p in (BRONNEN / "share").glob(name)):
        tekst = pad.read_text(encoding="utf-8")
        if pad.suffix == ".json":
            json.loads(tekst, object_hook=lambda part: teksten.add(part.get("en")))
        else:
            teksten.update(re.findall("^Name=(.+)", tekst, re.M)[:1])
    return teksten - {None, ""}


BASH_T = re.compile(r'(?<![\w$.-])t\s+(?:\\\s*)?"((?:[^"\\$]|\\.)*)"\s+(?:\\\s*)?"((?:[^"\\$]|\\.)*)"')
BASH_CALL = re.compile(r'(?<![\w$.-])t\s+(?:\\\s*)?"')


def uit_bash(pad: Path) -> set[str]:
    tekst = re.sub(r"^\s*#.*", "", pad.read_text(encoding="utf-8", errors="ignore"), flags=re.M)
    gevonden = [*BASH_T.finditer(tekst)]
    OVERGESLAGEN["bash"] += len(BASH_CALL.findall(tekst)) - len(gevonden)
    # As bash passes it on: "Say \"hello\"" asks for Say "hello". A \n stays as it is, also in the dictionary.
    return {re.sub(r'\\([$`"\\])', r"\1", m.group(2)) for m in gevonden}


def all_texts() -> tuple[set[str], list[str]]:
    """The English texts of BugOS, and the calls of t() of which the text cannot be found."""
    OVERGESLAGEN.update(Python=0, bash=0)
    python, teksten, unclear = [], set(), []
    for pad in sorted(BRONNEN.rglob("*")):
        if not pad.is_file():
            continue
        kop = pad.read_bytes()[:40]
        if pad.suffix == ".py" or kop.startswith(b"#!/usr/bin/python3"):
            python.append(pad)
        elif pad.suffix == ".sh" or kop.startswith(b"#!/usr/bin/bash"):
            teksten |= uit_bash(pad)
    return teksten | uit_python(*python, unclear=unclear), unclear


def main() -> int:
    if len(sys.argv) > 2 or sys.argv[1:] and not re.fullmatch("[a-z]{2,3}", sys.argv[1]):
        print(__doc__.strip())
        return 0 if sys.argv[1:] in (["-h"], ["--help"]) else 2
    teksten, unclear = all_texts()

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
    wrong = other_parts(oud)
    if wrong:
        print("BugOS does not use these translations: the parts in {} are not the same as in the text:"
              + "".join(f"\n  {k}\n  {oud[k]}" for k in wrong))
    if unclear:
        print("Not in the list, because it is not clear which texts these show. Write the texts in the call, or in a table that it "
              "names; for texts from a file, see FROM_FILES in this script:" + "".join(f"\n  {x}" for x in unclear))
    if any(OVERGESLAGEN.values()):
        print(f"Skipped, because a part of the text changes: {OVERGESLAGEN['Python']} in Python and {OVERGESLAGEN['bash']} in "
              "bash; see docs/TRANSLATING.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
