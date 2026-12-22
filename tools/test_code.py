#!/usr/bin/env python3
"""Test van de codeer-kant van de Teksteditor: talen herkennen, kleurtjes, slim inspringen, haakjes, commentaar,
regels verplaatsen, de verkenner (een map links), de minikaart en het palet (Ctrl+Shift+P en Ctrl+E).

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_code.py
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-code-test-"))
THUIS = TMP / "thuis"
(THUIS / ".config").mkdir(parents=True)
(THUIS / "Documenten").mkdir()
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), LC_ALL="nl_NL.UTF-8", LANGUAGE="nl",
                  XDG_RUNTIME_DIR=str(TMP), BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"),
                  BUGOS_MEERDERE="1")
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_code as bc  # noqa: E402

# ------------------------------------------------------------------------------------------------ talen
py, js, sql = bc.TALEN["python"], bc.TALEN["javascript"], bc.TALEN["sql"]
klopt(bc.taal_van("app.py") is py, "app.py is Python")
klopt(bc.taal_van("INDEX.JS") is js, "hoofdletters in de naam maken niet uit")
klopt(bc.taal_van("start", "#!/bin/bash").sleutel == "shell", "zonder extensie: de eerste regel (#!) telt")
klopt(bc.taal_van("brief.txt").sleutel == "tekst" and not bc.taal_van("brief.txt").is_code,
      "een .txt is gewone tekst (geen kleurtjes)")
klopt(bc.taal_van(None).sleutel == "tekst", "een naamloos blad is gewone tekst")
klopt(len(bc.TALEN) >= 20, f"genoeg talen ({len(bc.TALEN)})")
# The name of plain text is shown in the status bar and the language menu: in English in an English UI.
_en = subprocess.run([sys.executable, "-c", "import bugos_code as bc; print(bc.TALEN['tekst'].naam)"],
                     capture_output=True, text=True, cwd=str(ROOT / "system_files/usr/lib/bugos/python"),
                     env={**os.environ, "LC_ALL": "en_US.UTF-8", "LANGUAGE": "en"}).stdout.strip()
klopt(_en == "Plain text" and bc.TALEN["tekst"].naam == "Platte tekst",
      f"plain text is named in the UI language (English: {_en!r}, Dutch: {bc.TALEN['tekst'].naam!r})")

# ------------------------------------------------------------------------------------------------ kleurtjes
stukjes, staat = bc.kleur_regel('x = "hoi"  # c', 0, py)
klopt(stukjes == [(4, 5, "str"), (11, 3, "com")] and staat == 0, "Python: tekst en commentaar")
stukjes, staat = bc.kleur_regel("def kat(x):", 0, py)
klopt(("kw" in [s for _b, _l, s in stukjes]) and ("fn" in [s for _b, _l, s in stukjes]), "def en de naam erna")
_s, staat = bc.kleur_regel('a = """begin', 0, py)
stukjes, staat2 = bc.kleur_regel('eind""" + 1', staat, py)
klopt(staat != 0 and stukjes[0] == (0, 7, "str") and staat2 == 0, "een tekst over meer regels (\"\"\")")
_s, staat = bc.kleur_regel("/* lang", 0, js)
klopt(staat != 0 and bc.kleur_regel("nog */ x", staat, js)[1] == 0, "JavaScript: commentaar over meer regels")
klopt([s for _b, _l, s in bc.kleur_regel("select * from t", 0, sql)[0]] == ["kw", "kw"],
      "SQL: woorden zonder op hoofdletters te letten")
klopt(bc.kleur_regel("gewoon wat tekst", 0, bc.TALEN["tekst"])[0] == [], "gewone tekst: geen kleurtjes")

# ------------------------------------------------------------------------------------------------ inspringen
klopt(bc.nieuwe_inspringing("    if x:", py) == "        ", "na ':' in Python: verder inspringen")
klopt(bc.nieuwe_inspringing("    return 1", py) == "    ", "anders: even ver als de regel erboven")
klopt(bc.nieuwe_inspringing("  f() {", js, "  ") == "    ", "na '{': een stap verder (met de stap van het bestand)")
klopt(bc.stap_van("a\n  b\n    c\n  d\n") == "  ", "stap van het bestand: 2 spaties")
klopt(bc.stap_van("a\n\tb\n") == "\t", "stap van het bestand: tabs")
klopt(bc.stap_van("") == "    ", "leeg bestand: 4 spaties")

# ------------------------------------------------------------------------------------------------ commentaar en haakjes
klopt(bc.wissel_commentaar(["  a", "  b"], py) == ["  # a", "  # b"], "Ctrl+/: commentaar erbij")
klopt(bc.wissel_commentaar(["  # a", "  # b"], py) == ["  a", "  b"], "Ctrl+/ nog eens: commentaar weg")
klopt(bc.wissel_commentaar(["a"], bc.TALEN["html"]) == ["<!-- a -->"], "HTML: <!-- -->")
klopt(bc.wissel_commentaar(["x"], bc.TALEN["tekst"]) == ["x"], "gewone tekst: niets")
klopt(bc.zoek_paar("f(a[1])", 1) == 6 and bc.zoek_paar("f(a[1])", 6) == 1, "het haakje dat erbij hoort")
klopt(bc.zoek_paar("f(a", 1) is None, "geen paar: niets")
klopt(bc.mag_sluiten("(", "", "") and not bc.mag_sluiten("(", "", "x"), "( sluit zichzelf, niet vóór een woord")
klopt(not bc.mag_sluiten('"', "a", "") and bc.mag_sluiten('"', " ", ""), "\" niet direct na een letter")

# ------------------------------------------------------------------------------------------------ zoeken op letters
klopt(bc.overeenkomst("opsl", "Opslaan") == 0, "palet: het begin van een woord past het best")
klopt(bc.overeenkomst("bo", "Bestand: Opslaan") is not None, "palet: losse letters op volgorde passen ook")
klopt(bc.overeenkomst("zz", "Opslaan") is None, "palet: wat er niet in zit past niet")
klopt(bc.overeenkomst("opsl", "Opslaan") < bc.overeenkomst("bo", "Bestand: Opslaan"),
      "palet: beter passend komt eerst")

# ------------------------------------------------------------------------------------------------ het venster
lader = importlib.machinery.SourceFileLoader("teksteditor", str(ROOT / "system_files/usr/bin/bugos-teksteditor"))
spec = importlib.util.spec_from_loader("teksteditor", lader)
ed = importlib.util.module_from_spec(spec)
lader.exec_module(ed)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFontMetricsF, QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = ed.maak_app("bugos-teksteditor", "bugos-teksteditor.desktop", ["test"])
ed.Teksteditor._fout = lambda self, kop, tekst: None
ed.start = lambda *a: None

project = TMP / "project"
(project / "src").mkdir(parents=True)
(project / ".git").mkdir()
(project / ".git" / "config").write_text("geheim")
(project / "node_modules").mkdir()
(project / "node_modules" / "x.js").write_text("")
(project / "src" / "rekenen.py").write_text("def optellen(a, b):\n    return a + b\n")
(project / "README.md").write_text("# Hoi\n")
(project / "notities.txt").write_text("boodschappen\n")

w = ed.Teksteditor([str(project / "src" / "rekenen.py")])
w.resize(1000, 700)
w.show()
QTest.qWait(80)
b = w.blad()
klopt(b.taal is py and b.kleurder is not None, "een .py-bestand: Python, met kleurtjes")
# Measure the letters themselves: Qt's fixedPitch() flag is False for the variable JetBrains Mono that BugOS ships
# (loaded as an application font), although every letter is equally wide.
_fm = QFontMetricsF(b.font())
klopt(len({round(_fm.horizontalAdvance(c), 2) for c in "iWm.0_"}) == 1, "code staat in letters met vaste breedte")
klopt(w.taal_knop.text() == py.naam, f"de statusbalk zegt de taal ({w.taal_knop.text()})")
klopt(b.kaart_aan() and b.minikaart.isVisible(), "de minikaart staat rechts")
klopt(b.document().isModified() is False, "na openen: niets veranderd")
klopt(not w.verkenner.isVisible() and not w.a_zijbalk.isChecked(), "nog geen map: de verkenner blijft weg")

# Slim typen.
c = b.textCursor()
c.movePosition(QTextCursor.MoveOperation.End)
b.setTextCursor(c)
QTest.keyClicks(b, "def kat(")
klopt(b.textCursor().block().text() == "def kat()", "'(' zet ')' erachter")
QTest.keyClicks(b, "x)")
klopt(b.textCursor().block().text() == "def kat(x)", "')' typen over de ')' die er al stond")
QTest.keyClicks(b, ":")
QTest.keyClick(b, Qt.Key.Key_Return)
klopt(b.textCursor().block().text() == "    ", "Enter na ':' springt in")
QTest.keyClicks(b, "lijst = [")
QTest.keyClick(b, Qt.Key.Key_Return)
regels = b.toPlainText().split("\n")
klopt(regels[-3:] == ["    lijst = [", "        ", "    ]"], f"Enter tussen [ en ]: eigen regel ({regels[-3:]})")
QTest.keyClick(b, Qt.Key.Key_Backspace)
klopt(b.textCursor().block().text() == "    ", "Backspace in de inspringing: een hele stap terug")
b.selectAll()
b.insertPlainText("a\nb\nc")
c = b.textCursor()
c.movePosition(QTextCursor.MoveOperation.Start)
b.setTextCursor(c)

# De regel-opdrachten met sneltoetsen.
QTest.keyClick(w, Qt.Key.Key_Slash, Qt.KeyboardModifier.ControlModifier)
klopt(b.toPlainText() == "# a\nb\nc", f"Ctrl+/: commentaar ({b.toPlainText()!r})")
QTest.keyClick(w, Qt.Key.Key_Slash, Qt.KeyboardModifier.ControlModifier)
klopt(b.toPlainText() == "a\nb\nc", "Ctrl+/ nog eens: weer weg")
QTest.keyClick(w, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
klopt(b.toPlainText() == "a\na\nb\nc", "Ctrl+D: regel dupliceren")
QTest.keyClick(w, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
QTest.keyClick(w, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
klopt(b.toPlainText() == "a\nb\nc\na", f"Alt+↓: regel omlaag ({b.toPlainText()!r})")
QTest.keyClick(w, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
klopt(b.toPlainText() == "a\nb\na\nc", "Alt+↑: regel omhoog")
QTest.keyClick(w, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
klopt(b.toPlainText() == "a\nb\nc", "Ctrl+Shift+K: regel weg")
b.undo()
klopt(b.toPlainText() == "a\nb\na\nc", "en Ongedaan maken zet hem terug (in één stap)")

# B462: Ctrl+], Ctrl+[ and Shift+Tab: the cursor, or what you selected in the line, stays with its letters.
_ctrl, _shift = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
_deeper, _back, _shift_tab = (Qt.Key.Key_BracketRight, _ctrl), (Qt.Key.Key_BracketLeft, _ctrl), (Qt.Key.Key_Backtab, _shift)


def _shifted(text: str, keys: tuple) -> str:
    """The text after these keys. '|' is the cursor, '[' and ']' are around what is selected."""
    places = sorted(text.index(x) for x in "|[]" if x in text)
    b.setPlainText(re.sub(r"[|\[\]]", "", text))
    c = b.textCursor()
    c.setPosition(places[0])
    c.setPosition(places[-1] - (len(places) - 1), QTextCursor.MoveMode.KeepAnchor)
    b.setTextCursor(c)
    QTest.keyClick(b, *keys)
    c, out = b.textCursor(), b.toPlainText()
    if c.hasSelection():
        return out[:c.selectionStart()] + "[" + out[c.selectionStart():c.selectionEnd()] + "]" + out[c.selectionEnd():]
    return out[:c.position()] + "|" + out[c.position():]


for _text, _keys, _want in (("hello| world\nnext", _deeper, "    hello| world\nnext"), ("|hello\nnext", _deeper, "    |hello\nnext"),
                            ("    hello| world\nnext", _back, "hello| world\nnext"),
                            ("    hello| world\nnext", _shift_tab, "hello| world\nnext"), ("  |  hello\nnext", _shift_tab, "|hello\nnext"),
                            ("    say [hello] to\nnext", _shift_tab, "say [hello] to\nnext"), ("say [hello] to\nnext", _deeper, "    say [hello] to\nnext"),
                            ("[one\n]two", _deeper, "[    one\n]two"), ("    [one\n]two", _back, "[one\n]two"),
                            ("[one\ntwo]\nthree", _deeper, "[    one\n    two]\nthree")):
    _got = _shifted(_text, _keys)
    klopt(_got == _want, f"{_text!r}: {_got!r}")
klopt(_shifted("hel|lo\nnext", _shift_tab) == "hel|lo\nnext" and not b.document().isModified() and not b.document().isUndoAvailable(),
      "nothing to take away: nothing changes, and the file is not marked as changed")
b.setPlainText("a\nb\na\nc")

# Haakjes-paar en zoeken lichten samen op.
b.setPlainText("print(som(1, 2))")
c = b.textCursor()
c.setPosition(5)
b.setTextCursor(c)
QTest.qWait(10)
klopt(len(b.kaders.get("paar", [])) == 2, "naast een haakje: het paar licht op")
w.zoek_open(False)
w.zoekbalk.veld.setText("som")
w.zoek_bijwerken(verplaats=False)
klopt("zoek" in b.kaders and len(b.extraSelections()) >= 1, "zoeken: de plekken lichten op")
w.zoek_dicht()
klopt("zoek" not in b.kaders, "zoeken dicht: weg")

# Taal kiezen in de statusbalk.
w.zet_taal(bc.TALEN["json"])
klopt(b.taal.sleutel == "json" and w.taal_knop.text() == bc.TALEN["json"].naam, "andere taal gekozen")
w.zet_taal(bc.TALEN["tekst"])
klopt(b.kleurder is None and not b.kaart_aan(), "gewone tekst: geen kleurtjes en geen minikaart")
w.zet_taal(py)

# B447: a very long line (a data file is often one line) has no colours, because every letter would colour all of it again. The
# lines after it have theirs, also inside a comment that began before it.
(project / "data.js").write_text("let a = 1\n/* begin\n" + '"b": 2, ' * 2600 + '\nend */ let c = "3"\n' + '"b": 2, ' * 2400 + "\n")
_data = w.open_bestand(project / "data.js")
QApplication.processEvents()
_colours = [[(r.start, r.length) for r in _data.document().findBlockByNumber(i).layout().formats()] for i in range(5)]
klopt(_colours[0] and not _colours[2] and _colours[3][:1] == [(0, 6)] and len(_colours[3]) > 1 and len(_colours[4]) > 1000,
      f"a line of 20,800 characters has no colours, the others do ({[len(c) for c in _colours]})")
w.sluit_tab(w.tabs.currentIndex())

# Minikaart uit en aan.
w.a_kaart.setChecked(False)
klopt(not b.kaart_aan() and ed.lees_instellingen()["minikaart"] is False, "minikaart uit, en onthouden")
w.a_kaart.setChecked(True)

# Opslaan als .py maakt van een naamloos blad Python.
nieuw = w.nieuw()
nieuw.insertPlainText("x = 1\n")
klopt(nieuw.taal.sleutel == "tekst", "een nieuw blad is gewone tekst")
w._schrijf(nieuw, project / "nieuw.py")
klopt(nieuw.taal is py and nieuw.kleurder is not None, "opgeslagen als nieuw.py: nu Python, met kleurtjes")
klopt(not nieuw.document().isModified(), "en het blad telt als bewaard")

# De verkenner.
import bugos_kiezer  # noqa: E402  (the app asks the BugOS file chooser; here it answers itself)
bugos_kiezer.kies_map = lambda *a, **k: str(project)
w.map_openen()
klopt(w.verkenner.isVisible() and w.verkenner.map == project, "Map openen: de verkenner laat de map zien")
klopt(ed.lees_instellingen()["map"] == str(project), "de map wordt onthouden")
w.verkenner.open_bestand.emit(str(project / "README.md"))
klopt(w.blad().pad == project / "README.md" and w.blad().taal.sleutel == "markdown",
      "klik in de verkenner: het bestand gaat open")
QTest.keyClick(w, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
klopt(not w.verkenner.isVisible() and ed.lees_instellingen()["zijbalk"] is False, "Ctrl+B: verkenner weg")
QTest.keyClick(w, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
klopt(w.verkenner.isVisible(), "Ctrl+B nog eens: terug")

# Het palet: alle opdrachten.
QTest.keyClick(w, Qt.Key.Key_P, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
klopt(w.palet.isVisible() and w.palet.lijst.count() > 20, f"Ctrl+Shift+P: het palet ({w.palet.lijst.count()})")
QTest.keyClicks(w.palet.veld, "dupliceren")
eerste = w.palet.lijst.item(0).data(Qt.ItemDataRole.UserRole + 1)[0] if w.palet.lijst.count() else ""
klopt("dupliceren" in eerste, f"typen filtert ({eerste})")
blad = w.blad()
voor = blad.toPlainText()
QTest.keyClick(w.palet.veld, Qt.Key.Key_Return)
klopt(not w.palet.isVisible() and blad.toPlainText().count("# Hoi") == voor.count("# Hoi") + 1,
      "Enter: de opdracht gebeurt")
klopt(QApplication.focusWidget() is blad, "en je typt weer verder in het blad")
w.toon_opdrachten()
QTest.keyClick(w.palet.veld, Qt.Key.Key_Escape)
klopt(not w.palet.isVisible(), "Esc: palet dicht")

# Ctrl+E: snel een bestand.
namen = [k[0] for k in w.snel_bestanden()]
klopt("rekenen.py" in namen and "notities.txt" in namen, "Ctrl+E kent de bestanden in de map")
klopt("config" not in namen and "x.js" not in namen, "maar niet .git en node_modules")
klopt(namen.count("README.md") == 1, "een open bestand staat er één keer in")
QTest.keyClick(w, Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
QTest.keyClicks(w.palet.veld, "notit")
QTest.keyClick(w.palet.veld, Qt.Key.Key_Return)
klopt(w.blad().pad == project / "notities.txt", "Ctrl+E, 'notit', Enter: notities.txt is open")

# Licht en donker wisselen breekt niets.
w.thema_veranderd()
klopt(True, "thema wisselen gaat goed")

for bl in w.bladen():
    bl.document().setModified(False)
w.close()

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
# Skip Qt's teardown: tearing down the widgets at interpreter exit can segfault (exit code 139 in CI)
# after every check has passed.
sys.stdout.flush()
os._exit(1 if fouten else 0)
