#!/usr/bin/env python3
"""Test van de Teksteditor (bugos-teksteditor): coderingen, regeleinden, veilig bewaren, tabbladen, zoeken en
vervangen, wijzigingen van buiten en de vraag bij sluiten.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_teksteditor.py
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import stat
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-teksteditor-test-"))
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


import bugos_teksteditor as te  # noqa: E402

# ------------------------------------------------------------------------------------------------ herkennen
klopt(te.herken("café\n".encode()) == ("utf-8", "café\n"), "UTF-8 gewoon")
klopt(te.herken(b"\xef\xbb\xbfhoi") == ("utf-8-bom", "hoi"), "UTF-8 met BOM (de BOM zit niet in de tekst)")
klopt(te.herken("hé".encode("utf-16-le")) == ("utf-16-le", "hé") and te.herken(b"\xff\xfe" + "hé".encode("utf-16-le"))
      == ("utf-16-le", "hé"), "UTF-16 LE ('Unicode' van Kladblok), met en zonder BOM")
klopt(te.herken(b"\xfe\xff" + "hoi".encode("utf-16-be")) == ("utf-16-be", "hoi")
      and te.herken("hallo".encode("utf-16-be")) == ("utf-16-be", "hallo"), "UTF-16 BE, met en zonder BOM")
klopt(te.herken(b"caf\xe9 \x80 10") == ("windows-1252", "café € 10"), "het oude Windows (ANSI): é en het euroteken")
for naam, data in (("nullen", b"PK\x03\x04\x00\x00abc"), ("stuurtekens", bytes(range(1, 32)) * 4 + b"\xff")):
    try:
        te.herken(data)
        klopt(False, f"geen tekst ({naam}) wordt geweigerd")
    except te.GeenTekst:
        klopt(True, f"geen tekst ({naam}) wordt geweigerd")
klopt(te.herken(b"") == ("utf-8", ""), "een leeg bestand: UTF-8")

klopt(te.regeleinde_van("a\r\nb\r\nc\n") == "\r\n" and te.regeleinde_van("a\nb") == "\n"
      and te.regeleinde_van("a\rb\rc") == "\r" and te.regeleinde_van("geen regels") == "\n",
      "regeleinde_van: wat het meest voorkomt; geen regels: Unix")
klopt(te.naar_lf("a\r\nb\rc\n") == "a\nb\nc\n", "naar_lf: alles wordt \\n")
klopt(te.als_bytes("a\nb", "utf-8-bom", "\r\n") == b"\xef\xbb\xbfa\r\nb"
      and te.als_bytes("é", "windows-1252", "\n") == b"\xe9"
      and te.als_bytes("a", "utf-16-le", "\n") == b"\xff\xfea\x00", "als_bytes: BOM, regeleinden en codering")
klopt(not te.kan_coderen("hoi 😀", "windows-1252") and te.kan_coderen("hoi 😀", "utf-8")
      and te.kan_coderen("€", "windows-1252"), "kan_coderen: een emoji past niet in Windows-1252")

# ------------------------------------------------------------------------------------------------ bewaren
map_ = TMP / "werk"
map_.mkdir()
for codering in te.CODERINGEN:
    for einde in te.REGELEINDEN:
        p = map_ / f"rond-{codering}-{ord(einde[-1])}.txt"
        te.bewaar(p, "Één regel\nnog één\n\tmet tab €\n", codering, einde)
        g = te.lees(p)
        if (g.tekst, g.codering, g.regeleinde) != ("Één regel\nnog één\n\tmet tab €\n", codering, einde):
            klopt(False, f"heen en terug: {codering} {einde!r} gaf {g}")
            break
    else:
        continue
    break
else:
    klopt(True, "heen en terug: elke codering met elk regeleinde komt precies zo terug")

p = map_ / "geheim.txt"
p.write_text("oud")
os.chmod(p, 0o600)
te.bewaar(p, "nieuw")
klopt(p.read_text() == "nieuw" and stat.S_IMODE(p.stat().st_mode) == 0o600, "bewaren houdt de rechten (0600)")
oude_umask = os.umask(0o022)
nieuw = te.bewaar(map_ / "nieuw.txt", "x")
os.umask(oude_umask)
klopt(stat.S_IMODE(nieuw.stat().st_mode) == 0o644, "een nieuw bestand: gewone rechten (0644), niet 0600")
doel = map_ / "echt.txt"
doel.write_text("a")
link = map_ / "snelkoppeling.txt"
link.symlink_to(doel)
uit = te.bewaar(link, "b")
klopt(link.is_symlink() and doel.read_text() == "b" and uit == doel.resolve(),
      "een snelkoppeling blijft een snelkoppeling; het bestand waar hij naar wijst krijgt de tekst")
klopt(not [q for q in map_.iterdir() if q.name.endswith(".bugos-bezig")], "geen tijdelijke bestanden achtergelaten")
try:
    te.bewaar(map_ / "emoji.txt", "😀", "windows-1252")
    klopt(False, "een emoji in Windows-1252: fout, en er komt geen half bestand")
except UnicodeEncodeError:
    klopt(not (map_ / "emoji.txt").exists(), "een emoji in Windows-1252: fout, en er komt geen half bestand")
if os.geteuid() != 0:
    ro = map_ / "alleen-lezen"
    ro.mkdir()
    (ro / "a.txt").write_text("a")
    os.chmod(ro / "a.txt", 0o444)
    os.chmod(ro, 0o555)
    try:
        te.bewaar(ro / "a.txt", "b")
        klopt(False, "geen rechten: PermissionError, en het oude bestand is nog heel")
    except PermissionError as e:
        klopt((ro / "a.txt").read_text() == "a" and "Opslaan als" in te.fout_uitleg(e),
              "geen rechten: PermissionError, en het oude bestand is nog heel")
    os.chmod(ro, 0o755)

groot = map_ / "groot.log"
groot.write_bytes(b"x" * 2048)
_oud = te.MAX_GROOTTE
te.MAX_GROOTTE = 1024
try:
    te.lees(groot)
    klopt(False, "te groot: TeGroot")
except te.TeGroot as e:
    klopt("64 MB" in te.fout_uitleg(e), "te groot: TeGroot, met uitleg")
te.MAX_GROOTTE = _oud

klopt(te.zoek_alles("Kat kat KAT", "kat") == [0, 4, 8] and te.zoek_alles("Kat kat", "kat", True) == [4]
      and te.zoek_alles("Straße STRASSE", "straße") == [0], "zoek_alles: met en zonder hoofdletters, ook met ß")
klopt(te.vervang_alles("a-a-a", "a", "bb") == ("bb-bb-bb", 3) and te.vervang_alles("x", "y", "z") == ("x", 0),
      "vervang_alles")
klopt(te.standaard_naam("\n  Boodschappen: melk/eieren?\nrest") == "Boodschappen melkeieren.txt"
      and te.standaard_naam("") == "Naamloos.txt", "standaard_naam: de eerste woorden, zonder rare tekens")

# Step 3b: the search engine (Aa, ab, .*), replacing with groups, and compare.
pat = te.zoek_patroon("kat")
klopt(te.treffers(pat, "Kat kat kater") == [(0, 3), (4, 7), (8, 11)], "find: case-insensitive by default")
klopt(te.treffers(te.zoek_patroon("kat", hoofdletters=True), "Kat kat") == [(4, 7)], "find: Aa matches case")
klopt(te.treffers(te.zoek_patroon("kat", heel_woord=True), "kat kater de kat. akat") == [(0, 3), (13, 16)],
      "find: ab matches whole words only")
klopt(te.treffers(te.zoek_patroon("a.c"), "abc a.c") == [(4, 7)], "find: without .* a dot is just a dot")
klopt(te.treffers(te.zoek_patroon(r"\d+", patroon=True), "a 12 b 345") == [(2, 4), (7, 10)], "find: .* is a pattern")
klopt(te.treffers(te.zoek_patroon("x*", patroon=True), "abc") == [], "find: empty matches do not count")
klopt(te.zoek_patroon("") is None and te.treffers(None, "abc") == [], "find: nothing to find")
try:
    te.zoek_patroon("(", patroon=True)
    klopt(False, "find: an invalid pattern raises re.error")
except te.re.error:
    klopt(True, "find: an invalid pattern raises re.error")
klopt(te.zoek_patroon("(", patroon=False) is not None, "find: '(' without .* is fine")
pat = te.zoek_patroon(r"(\w+)@(\w+)", patroon=True)
klopt(te.vervang_in_tekst(pat, "jan@huis piet@werk", r"\2:\1", True) == ("huis:jan werk:piet", 2),
      "replace: groups of a pattern")
klopt(te.vervang_in_tekst(te.zoek_patroon("a.b"), "a.b axb", r"\1", False) == (r"\1 axb", 1),
      "replace: without .* the replacement is literal")
klopt(te.vervanging(pat, "x jan@huis", (2, 10), r"\2", True) == "huis", "replace one: the groups of that match")
naar_qt = te.utf16_plek("😀 kat")
klopt(naar_qt(0) == 0 and naar_qt(1) == 2 and naar_qt(2) == 3, "utf16_plek: an emoji counts twice for Qt")
oud = ["Vergadering dinsdag", "Nieuwe titelbalk laten zien.", "Tabbladen kleiner maken.", "Iconen: later."]
nieuw_ = ["Vergadering dinsdag", "Nieuwe titelbalk laten zien en testen.", "Tabbladen kleiner maken.",
          "Iconen opnieuw tekenen.", "Bestanden: zoekbalk."]
vv = te.verschillen(oud, nieuw_)
klopt([(v.soort, v.links, v.rechts) for v in vv] == [("replace", (1, 2), (1, 2)), ("replace", (3, 4), (3, 5))],
      f"compare: two changes by line ({vv})")
links_w, rechts_w = te.woord_verschillen("Nieuwe titelbalk laten zien.", "Nieuwe titelbalk laten zien en testen.")
klopt(["Nieuwe titelbalk laten zien en testen."[a:b] for a, b in rechts_w] == ["en testen"],
      f"compare: the changed words, without the spaces around them ({links_w}, {rechts_w})")
klopt(te.neem_over(oud, nieuw_, vv[0])[1] == "Nieuwe titelbalk laten zien."
      and len(te.neem_over(oud, nieuw_, vv[1])) == 4, "compare: taking a change over from the left")
klopt(te.verschillen(["a"], ["a"]) == [] and te.verschillen([], ["a"])[0].soort == "insert",
      "compare: the same text has no changes; only on the right is an insert")

# ------------------------------------------------------------------------------------------------ het programma
lader = importlib.machinery.SourceFileLoader("teksteditor", str(ROOT / "system_files/usr/bin/bugos-teksteditor"))
spec = importlib.util.spec_from_loader("teksteditor", lader)
ed = importlib.util.module_from_spec(spec)
lader.exec_module(ed)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QDialog, QMenuBar, QTabBar  # noqa: E402

app = ed.maak_app("bugos-teksteditor", "bugos-teksteditor.desktop", ["test"])
meldingen: list[str] = []
gestart: list[tuple] = []
ed.Teksteditor._fout = lambda self, kop, tekst: meldingen.append(kop)
ed.start = lambda *a: gestart.append(a)

docs = THUIS / "Documenten"
(docs / "windows.txt").write_bytes(b"regel een\r\nregel twee\r\n")
(docs / "lijst.txt").write_text("appel\npeer\nAppel\nkers appel\n")
(docs / "foto.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

w = ed.Teksteditor([str(docs / "windows.txt"), str(docs / "lijst.txt")])
w.show()
QTest.qWait(50)
klopt(w.tabs.count() == 2 and [b.naam() for b in w.bladen()] == ["windows.txt", "lijst.txt"],
      "twee bestanden bij het starten: twee tabbladen (geen leeg 'Naamloos' erbij)")
klopt(w.windowTitle() == "lijst.txt - Teksteditor", f"de venstertitel ({w.windowTitle()})")
w.tabs.setCurrentIndex(0)
b1 = w.blad()
klopt(b1.regeleinde == "\r\n" and w.einde_knop.text() == "CRLF" and w.codering_knop.text() == "UTF-8",
      "onderin: Windows-regeleinden en UTF-8")
klopt(w.plek.text() == "Regel 1, kolom 1" and w.tekens.text() == "21 tekens", f"onderin: {w.plek.text()}, {w.tekens.text()}")

w.open_paden([str(docs / "windows.txt")])
klopt(w.tabs.count() == 2, "hetzelfde bestand nog eens openen: geen tweede tabblad")
w.open_paden([str(docs / "foto.png")], melden=True)
klopt(w.tabs.count() == 2 and meldingen and "foto.png" in meldingen[-1], "een foto openen: een melding, geen tabblad")

# Typen en bewaren: de Windows-regeleinden blijven.
c = b1.textCursor()
c.movePosition(c.MoveOperation.End)
b1.setTextCursor(c)
QTest.keyClicks(b1, "drie harde spatie")
klopt(b1.document().isModified() and w.windowTitle().startswith("• windows.txt")
      and w.tab_heeft_stip(0),
      "na typen: een stip in de titel en op het tabblad")
QTest.keyClick(w, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
klopt((docs / "windows.txt").read_bytes() == "regel een\r\nregel twee\r\ndrie harde spatie".encode(),
      "Ctrl+S: bewaard met Windows-regeleinden, en de harde spatie bleef een harde spatie")
klopt(not b1.document().isModified() and not w.windowTitle().startswith("•")
      and not w.tab_heeft_stip(0) and w.bewaard.isVisible()
      and "Opgeslagen" in w.bewaard.text(), "na bewaren: geen stip meer, en even 'Opgeslagen'")
klopt(w.a_ongedaan.isEnabled() and not w.a_opnieuw.isEnabled(), "na typen: 'Ongedaan maken' kan, 'Opnieuw' nog niet")
klopt(w.tabs.tabButton(0, QTabBar.ButtonPosition.RightSide) is not None
      and w.tabs.tabButton(1, QTabBar.ButtonPosition.RightSide) is None, "the × only on the current tab")
klopt(not w.findChildren(QMenuBar) and w.k_menu.isVisible(), "no menu bar: one ≡ button")
klopt(w.inst["modus"] == "auto" and not w.uitgebreid(b1) and b1.eenvoudig and not b1.kantlijn.isVisible()
      and b1.viewportMargins().left() == 0 and not w.verkenner.isVisible() and not w.k_vergelijk.isVisible()
      and not w.taal_knop.isVisible() and not w.einde_knop.isVisible() and w.zoom_knop.isVisible(),
      "simple mode for a .txt: no line numbers, no explorer, no compare button, a short status line")
w.zet_modus("uitgebreid")
klopt(w.uitgebreid(b1) and not b1.eenvoudig and w.k_vergelijk.isVisible() and w.taal_knop.isVisible()
      and w.stap_knop.text() == "Spaties: 4" and ed.lees_instellingen()["modus"] == "uitgebreid"
      and w.a_modus["uitgebreid"].isChecked(), "≡ > View > Extended: the code helpers too, and it is remembered")
klopt(b1.kantlijn.isVisible() and b1.kantlijn_breedte() > 0 and b1.viewportMargins().left() == b1.kantlijn_breedte(),
      "regelnummers links")
w.a_nummers.setChecked(False)
klopt(not b1.kantlijn.isVisible() and b1.viewportMargins().left() == 0 and not w.inst["regelnummers"],
      "Beeld > Regelnummers uit")
w.a_nummers.setChecked(True)
klopt(b1.kantlijn.isVisible() and not b1.document().isModified(), "en weer aan (het blad blijft 'opgeslagen')")
w.zet_modus("eenvoudig")
klopt(not b1.kantlijn.isVisible() and b1.eenvoudig and not w.k_vergelijk.isVisible(), "≡ > View > Simple")
w.zet_modus("auto")

# Zoeken en vervangen.
w.tabs.setCurrentIndex(1)
b2 = w.blad()
QTest.keyClick(w, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
klopt(w.zoekbalk.isVisible() and not w.zoekbalk.vervang_rij.isVisible(), "Ctrl+F: de zoekbalk, zonder vervangen")
klopt(w.zoekbalk.parent() is w.midden and w.zoekbalk.geometry().right() < w.midden.width()
      and w.zoekbalk.y() < 40, f"het zoekvak zweeft rechtsboven ({w.zoekbalk.geometry()})")
w.zoekbalk.veld.setText("appel")
klopt(w.zoekbalk.teller.text() == "1 van 3" and b2.textCursor().selectedText() == "appel",
      f"typen in het zoekveld: meteen de eerste ({w.zoekbalk.teller.text()})")
QTest.keyClick(w, Qt.Key.Key_F3)
QTest.keyClick(w, Qt.Key.Key_F3)
klopt(w.zoekbalk.teller.text() == "3 van 3", f"F3: de volgende ({w.zoekbalk.teller.text()})")
QTest.keyClick(w, Qt.Key.Key_F3)
klopt(w.zoekbalk.teller.text() == "1 van 3", "aan het eind: weer vanaf het begin")
w.zoekbalk.hoofdletters.setChecked(True)
klopt(w.zoekbalk.teller.text().endswith("van 2") or w.zoekbalk.teller.text() == "2 gevonden",
      f"met hoofdletters: 2 ({w.zoekbalk.teller.text()})")
w.zoekbalk.hoofdletters.setChecked(False)
w.zoekbalk.veld.setText("banaan")
klopt(w.zoekbalk.teller.text() == "Niet gevonden", "niets gevonden: dat staat er")
QTest.keyClick(w, Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)
klopt(w.zoekbalk.vervang_rij.isVisible(), "Ctrl+H: ook vervangen")
w.zoekbalk.veld.setText("appel")
w.zoekbalk.door.setText("pruim")
klopt(w.vervang_alles() == 3 and b2.tekst() == "pruim\npeer\npruim\nkers pruim\n", "alles vervangen: 3 keer")
b2.undo()
klopt(b2.tekst() == "appel\npeer\nAppel\nkers appel\n", "één keer Ctrl+Z zet alles terug")
b2.moveCursor(b2.textCursor().MoveOperation.Start)
w.zoek()
w.vervang_een()
klopt(b2.tekst().startswith("pruim\npeer\nAppel") and b2.textCursor().selectedText() == "Appel",
      "vervangen: deze ene, en dan door naar de volgende")
w.zoekbalk.veld.setText("appel")
klopt(w.zoekbalk.teller.text().endswith("van 2"), f"before whole words: 2 ({w.zoekbalk.teller.text()})")
b2.setPlainText("kat kater\nde kat")
w.zoekbalk.veld.setText("kat")
klopt(w.zoekbalk.teller.text().endswith("van 3"), f"find kat: 3 ({w.zoekbalk.teller.text()})")
w.zoekbalk.heel_woord.setChecked(True)
klopt(w.zoekbalk.teller.text().endswith("van 2"), f"ab: whole words only, 2 ({w.zoekbalk.teller.text()})")
w.zoekbalk.heel_woord.setChecked(False)
w.zoekbalk.patroon.setChecked(True)
w.zoekbalk.veld.setText("k(at")
klopt(w.zoekbalk.teller.text() == "Ongeldig patroon" and bool(w.zoekbalk.teller.toolTip()),
      "an invalid pattern: said so, with the reason as tooltip")
w.zoekbalk.veld.setText(r"k(\w)t")
w.zoekbalk.door.setText(r"h\1nd")
klopt(w.vervang_alles() == 3 and b2.tekst() == "hand hander\nde hand", f"replace all with groups ({b2.tekst()!r})")
w.zoekbalk.patroon.setChecked(False)
b2.setPlainText("😀 kat 😀 kat")
w.zoekbalk.veld.setText("kat")
w.zoek(vanaf=0)
klopt(b2.textCursor().selectedText() == "kat" and w.zoekbalk.teller.text() == "1 van 2",
      f"find after an emoji: the right place, UTF-16 ({w.zoekbalk.teller.text()})")
w.zoek()
klopt(b2.textCursor().selectedText() == "kat" and w.zoekbalk.teller.text() == "2 van 2", "and the next one")
klopt(not w.zoekbalk.in_map.isVisible(), "'In folder…' only with a folder open")
b2.setPlainText("appel\npeer\nAppel\nkers appel\n")
QTest.keyClick(w, Qt.Key.Key_Escape)
klopt(not w.zoekbalk.isVisible() and not b2.extraSelections() and not w.k_zoek.isChecked(),
      "Esc: de zoekbalk weg, het oplichten ook")
w.k_zoek.click()
klopt(w.zoekbalk.isVisible() and w.k_zoek.isChecked(), "the magnifier opens the find panel")
w.k_zoek.click()
klopt(not w.zoekbalk.isVisible(), "and closes it again")

# Zoom en de instellingen.
w.zet_zoom(900)
klopt(w.inst["zoom"] == 500 and w.zoom_knop.text() == "500 %", "zoom: hooguit 500 %")
w.zet_zoom(-5)
klopt(w.inst["zoom"] == 10, "zoom: minstens 10 %")
w.zet_zoom(100)
w.a_terugloop.setChecked(False)
klopt(b2.lineWrapMode() == b2.LineWrapMode.NoWrap and ed.lees_instellingen()["terugloop"] is False,
      "lange regels afbreken uit: geldt meteen en wordt onthouden")
w.a_terugloop.setChecked(True)
ed.INSTELLINGEN.write_text('{"zoom": true, "terugloop": "ja", "statusbalk": false}')
klopt(ed.lees_instellingen() == {"terugloop": True, "vaste_breedte": False, "zoom": 100, "statusbalk": False,
                                 "regelnummers": True, "minikaart": True, "zijbalk": True, "map": "",
                                 "modus": "auto"},
      "rare instellingen: de gewone waarden")
ed.INSTELLINGEN.write_text('{"zoom": 9000}')
klopt(ed.lees_instellingen()["zoom"] == 500, "een te grote zoom in het bestand: 500 %")

# Codering: een emoji in Windows-1252.
w.nieuw()
b3 = w.blad()
klopt(w.tabs.count() == 3 and b3.naam() == "Naamloos", "Ctrl+N: een nieuw, naamloos tabblad")
b3.setPlainText("Hoi 😀")
w.zet_codering("windows-1252")
klopt(w.codering_knop.text() == "Windows-1252 (ANSI)", "de codering kiezen: onderin te zien")
vragen: list[str] = []
ed.vraag_ja = lambda _o, kop, *_r: vragen.append(kop) or True
klopt(w._schrijf(b3, docs / "emoji.txt") and vragen == ["Als UTF-8 opslaan?"]
      and (docs / "emoji.txt").read_text(encoding="utf-8") == "Hoi 😀" and b3.codering == "utf-8"
      and b3.naam() == "emoji.txt", "een emoji in Windows-1252: eerst de vraag, dan als UTF-8")

# Een nieuw bestand bij het starten (bestaat nog niet): een leeg blad met die naam; bewaren maakt het.
w.open_paden([str(docs / "nieuw.md")])
klopt(w.blad().naam() == "nieuw.md" and not (docs / "nieuw.md").exists(), "een bestand dat er nog niet is: leeg blad")
w.blad().insertPlainText("# Kop\n")
klopt(w.opslaan() and (docs / "nieuw.md").read_text() == "# Kop\n", "opslaan maakt het bestand")
w.open_paden([str(TMP / "bestaat" / "niet" / "x.txt")], melden=True)
klopt(w.blad().naam() == "nieuw.md", "een map die er niet is: geen tabblad")

# Van buiten veranderd.
w.tabs.setCurrentIndex(0)
(docs / "windows.txt").write_bytes(b"door een ander\r\n")
os.utime(docs / "windows.txt", ns=(1, 1))
w._bekijk_buiten(str(docs / "windows.txt"))
klopt(b1.tekst() == "door een ander\n" and not w.banner_rand.isVisible(),
      "van buiten veranderd, zelf niets veranderd: stil opnieuw geladen")
b1.insertPlainText("mijn werk ")
(docs / "windows.txt").write_bytes(b"weer anders\r\n")
w._bekijk_buiten(str(docs / "windows.txt"))
klopt(b1.buiten_veranderd and w.banner_rand.isVisible() and "mijn werk" in b1.tekst(),
      "van buiten veranderd terwijl jij ook bezig bent: een balk met de keus, jouw werk blijft")
w.negeer_buiten()
klopt(not w.banner_rand.isVisible() and "mijn werk" in b1.tekst(), "'Mijn versie houden'")
(docs / "windows.txt").write_bytes(b"nog eens\r\n")
w._bekijk_buiten(str(docs / "windows.txt"))
w.herlaad_buiten()
klopt(b1.tekst() == "nog eens\n" and not b1.document().isModified() and not w.banner_rand.isVisible(),
      "'Opnieuw laden'")
w.opslaan(b1)
w._bekijk_buiten(str(docs / "windows.txt"))
klopt(not w.banner_rand.isVisible(), "je eigen opslag telt niet als 'van buiten'")

# Een tweede keer starten: in hetzelfde venster.
(docs / "tweede.txt").write_text("2")
voor = w.tabs.count()
w.tweede_start([str(docs / "tweede.txt")])
klopt(w.tabs.count() == voor + 1 and w.blad().naam() == "tweede.txt", "tweede start: een nieuw tabblad")
w.tweede_start([])
klopt(w.tabs.count() == voor + 2 and w.blad().naam() == "Naamloos", "tweede start zonder bestand: een leeg blad")

# Sluiten: eerst de vraag.
antwoord = [QDialog.DialogCode.Rejected]
ed.BewaarVraag.exec = lambda self: antwoord[0]
w.blad().insertPlainText("niet bewaard")
aantal = w.tabs.count()
QTest.keyClick(w, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
klopt(w.tabs.count() == aantal, "Ctrl+W met wijzigingen, en dan Annuleren: het tabblad blijft")
antwoord[0] = ed.BewaarVraag.NIET
QTest.keyClick(w, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
klopt(w.tabs.count() == aantal - 1, "'Niet opslaan': het tabblad gaat dicht")
b2.moveCursor(b2.textCursor().MoveOperation.Start)
b2.insertPlainText("x")
antwoord[0] = QDialog.DialogCode.Rejected
w.close()
klopt(w.isVisible(), "het venster sluiten met wijzigingen, en Annuleren: het blijft open")
antwoord[0] = QDialog.DialogCode.Accepted
w.close()
klopt(not w.isVisible() and (docs / "lijst.txt").read_text() == "xappel\npeer\nAppel\nkers appel\n",
      f"het venster sluiten en Opslaan: bewaard en dicht ({(docs / 'lijst.txt').read_text()!r})")

# Print: the BugOS Print window (here a stand-in that picks Save as PDF), then the text as a PDF.
import bugos_print as bp  # noqa: E402
import bugos_print_dialog as bpd  # noqa: E402
from PySide6.QtPdf import QPdfDocument  # noqa: E402

asked: list[dict] = []


class StandInPrintWindow:
    def __init__(self, request, parent=None):
        asked.append(request)

    def exec(self) -> bool:
        return True

    def choice(self) -> bp.Choice:
        return bp.Choice(result="pdf", pdf_path=str(docs / "printed.pdf"), pages="ranges", ranges="2")


bpd.PrintDialog = StandInPrintWindow
w3 = ed.Teksteditor([])
w3.show()
w3.blad().setPlainText("\n".join(f"line {i}" for i in range(1, 151)))
w3.zet_zoom(300)
w3.afdrukken()
printed = QPdfDocument()
printed.load(str(docs / "printed.pdf"))
klopt(asked and asked[-1]["page_count"] >= 2 and printed.pageCount() == 1
      and "line 1\r" not in printed.getAllText(0).text() and "printed.pdf" in w3.bewaard.text(),
      f"print: the BugOS window ({asked[-1] if asked else None}), page 2 saved as a PDF, zoom does not count")
w3.zet_zoom(100)
w3.blad().document().setModified(False)
w3.close()

# Replace in a folder: first the preview, then the writes (open tabs are changed in the tab).
proj = TMP / "project"
(proj / "sub").mkdir(parents=True)
(proj / "a.txt").write_text("kat en kat\n")
(proj / "sub" / "b.py").write_bytes(b"kat = 1\r\n")
(proj / "c.txt").write_text("hond\n")
(proj / "open.txt").write_text("een kat\n")
w4 = ed.Teksteditor([str(proj / "open.txt")])
w4.show()
w4.zet_map(proj)
klopt(w4.verkenner.isVisible() and w4.uitgebreid() and w4.verkenner.kop.text() == "PROJECT",
      f"a folder open: extended, the explorer with the folder's name on top ({w4.verkenner.kop.text()})")
w4.zoek_open(True)
klopt(w4.zoekbalk.in_map.isVisible(), "with a folder open: 'In folder…'")
w4.zoekbalk.veld.setText("kat")
w4.zoekbalk.door.setText("poes")
vragen.clear()
weiger = [True]
ed.vraag_ja = lambda _o, kop, tekst, *_r: vragen.append((kop, tekst)) or not weiger[0]
klopt(w4.vervang_in_map() == 0 and (proj / "a.txt").read_text() == "kat en kat\n" and vragen
      and "4" in vragen[-1][0] and "a.txt  (2)" in vragen[-1][1] and "sub/b.py  (1)" in vragen[-1][1]
      and "c.txt" not in vragen[-1][1], f"in folder: first a preview of files and counts, 'no' changes nothing {vragen}")
weiger[0] = False
klopt(w4.vervang_in_map() == 4 and (proj / "a.txt").read_text() == "poes en poes\n"
      and (proj / "sub" / "b.py").read_bytes() == b"poes = 1\r\n" and (proj / "c.txt").read_text() == "hond\n"
      and w4.blad().tekst() == "een poes\n" and (proj / "open.txt").read_text() == "een kat\n",
      "in folder: replaced on disk (line endings kept) and in the open tab (not saved yet)")
klopt("4" in w4.zoekbalk.teller.text() and "3" in w4.zoekbalk.teller.text(), f"in folder: {w4.zoekbalk.teller.text()}")
w4.blad().undo()
klopt(w4.blad().tekst() == "een kat\n", "in folder: Ctrl+Z works in the open tab")
w4.zoek_dicht()

# Compare two files side by side.
(proj / "nieuw.txt").write_text("Vergadering dinsdag\nNieuwe titelbalk laten zien en testen.\n"
                                "Tabbladen kleiner maken.\nIconen opnieuw tekenen.\nBestanden: zoekbalk.\n")
(proj / "oud.txt").write_text("Vergadering dinsdag\nNieuwe titelbalk laten zien.\nTabbladen kleiner maken.\n"
                              "Iconen: later.\n")
w4.open_paden([str(proj / "nieuw.txt")])
klopt(w4.vergelijk(proj / "oud.txt") and w4.inhoud.currentWidget() is w4.vergelijker and not w4.tabs.isVisible()
      and w4.verschil_label.text() == "2 verschillen" and "oud.txt" in w4.vergelijk_naam.text()
      and w4.k_klaar.isVisible() and not w4.k_zoek.isVisible(),
      f"compare: the two files side by side, '{w4.verschil_label.text()}'")
w4.vergelijker.volgende()
klopt(w4.vergelijker.huidig == 0, "compare: down goes to the first change")
w4.vergelijker.neem_over(0)
klopt(w4.blad().tekst().split("\n")[1] == "Nieuwe titelbalk laten zien." and w4.verschil_label.text() == "1 verschil"
      and w4.blad().document().isModified(), "compare: the arrow takes the change over into the tab")
w4.blad().undo()
klopt(w4.verschil_label.text() == "2 verschillen", "compare: Ctrl+Z in the tab shows the change again")
w4.activateWindow()
QTest.qWaitForWindowActive(w4)
QTest.keyClick(w4, Qt.Key.Key_Escape)
klopt(w4.inhoud.currentWidget() is w4.splitser and w4.tabs.isVisible() and not w4.k_klaar.isVisible(),
      "compare: Esc goes back to the file")
klopt(not w4.vergelijk(proj / "bestaat-niet.txt") and w4.inhoud.currentWidget() is w4.splitser,
      "compare with a file that is not there: a message, nothing changes")
for b in w4.bladen():
    b.document().setModified(False)
w4.close()

# Het laatste tabblad sluiten sluit het venster (zoals Kladblok).
w2 = ed.Teksteditor([])
w2.show()
klopt(w2.tabs.count() == 1, "zonder bestand: één leeg blad")
w2.sluit_tab(0)
klopt(not w2.isVisible(), "het laatste tabblad sluiten: het venster gaat dicht")

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
# Skip Qt's teardown: tearing down the widgets at interpreter exit can segfault (exit code 139 in CI)
# after every check has passed.
sys.stdout.flush()
os._exit(1 if fouten else 0)
