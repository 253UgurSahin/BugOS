#!/usr/bin/env python3
"""Test van Speciale tekens (bugos-tekens): de groepen, de namen, zoeken (Nederlands, Engels, code), Recent, en het
venster (klikken = kopiëren, pijltjes, zoeken, meer tekens tegelijk, de emoji van Windows+punt).

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_tekens.py
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import re
import sys
import tempfile
import unicodedata
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-tekens-test-"))
os.environ.pop("LC_ALL", None)
os.environ.update(HOME=str(TMP), XDG_CONFIG_HOME=str(TMP / ".config"), LANG="nl_NL.UTF-8", LC_CTYPE="C.UTF-8",
                  LANGUAGE="nl", XDG_RUNTIME_DIR=str(TMP), BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"),
                  BUGOS_MEERDERE="1", BUGOS_THEMA="licht")
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_accessible  # noqa: E402
import bugos_tekens as bt  # noqa: E402
import bugos_ui  # noqa: E402

# ------------------------------------------------------------------ 1. groepen
for g in bt.GROEPEN:
    tekens = g.tekens
    klopt(len(tekens) >= 20 and len(set(tekens)) == len(tekens),
          f"groep {g.sleutel}: {len(tekens)} tekens, elk één keer")
    zonder_naam = [c for c in tekens if bt.naam(c) in ("", "?")]
    klopt(not zonder_naam, f"groep {g.sleutel}: elk teken heeft een naam {zonder_naam[:5]}")
    klopt(g.icoon in bugos_ui.LIJN, f"groep {g.sleutel}: lijnicoon '{g.icoon}' bestaat")
geen = [c for g in bt.GROEPEN for c in g.tekens
        if len(c) == 1 and unicodedata.category(c)[0] in "MCZ"]
klopt(not geen, f"geen onzichtbare of combinerende tekens in de groepen {geen[:5]}")
klopt(not any(0x1F3FB <= ord(c[0]) <= 0x1F3FF for g in bt.GROEPEN for c in g.tekens),
      "geen losse huidskleur-vlakjes")
klopt("❤️" in bt.GROEP["hartjes"].tekens and "❤" not in bt.GROEP["hartjes"].tekens,
      "emoji onder U+1F000 krijgen VS16 (gekleurd hartje, geen zwart letterteken)")
klopt(bt.vlag("NL") == "🇳🇱" and "🇳🇱" in bt.GROEP["vlaggen"].tekens and "🏳️‍🌈" in bt.GROEP["vlaggen"].tekens,
      "vlaggen: Nederland en de regenboogvlag")
klopt(all(g.emoji == (g.sleutel in ("smileys", "mensen", "hartjes", "natuur", "eten", "activiteiten", "reizen",
                                      "voorwerpen", "vlaggen")) for g in bt.GROEPEN), "de emoji-groepen staan apart")
alle = bt.alle_tekens()
kaal = [c.replace(bt.VS16, "") for c in alle]
klopt(len(kaal) == len(set(kaal)) and "✅️" in alle and "✅" not in alle,
      "alle tekens: elk één keer, de emoji-vorm gaat voor (✅)")

# ------------------------------------------------------------------ 2. namen
klopt(bt.naam("€") == "Euroteken" and bt.naam("°") == "Graden" and bt.naam("ĳ").startswith("ij"),
      "Nederlandse namen voor bekende tekens")
klopt(bt.naam("é") == "Kleine e met accent aigu (´)" and bt.naam("Ç") == "Hoofdletter C met cedille"
      and bt.naam("ü") == "Kleine u met trema (¨)", f"letters met een accent heten Nederlands ({bt.naam('é')!r})")
klopt(bt.naam("🇧🇪") == "Vlag: België" and bt.naam("🏳️‍🌈") == "Regenboogvlag" and bt.naam("❤️") == "Rood hartje",
      "vlaggen en emoji met meer tekens")
klopt(bt.naam("⨌") == "Quadruple integral operator",
      f"onbekend: de Unicode-naam met een hoofdletter ({bt.naam('⨌')!r})")
klopt(bt.naam("€", english=True) == "Euro sign" and bt.naam("é", english=True) == "Latin small letter e with acute"
      and bt.naam("🇧🇪", english=True) == "Flag: Belgium", f"English names on an English screen ({bt.naam('🇧🇪', True)!r})")
klopt(bt.code("€") == "U+20AC" and bt.code("🇳🇱") == "U+1F1F3 U+1F1F1" and bt.html_code("€") == "&#8364;",
      "code en HTML-code")

# ------------------------------------------------------------------ 3. zoeken
z = bt.zoek
klopt(z("euro")[:1] == ["€"], f"'euro' vindt eerst € ({''.join(z('euro')[:5])})")
klopt("↑" in z("pijl omhoog") and "↓" not in z("pijl omhoog"), "'pijl omhoog' vindt ↑, niet ↓")
klopt({"é", "è", "ê", "ë"} <= set(z("e met accent")) and "a" not in "".join(z("e met accent")),
      "'e met accent' vindt é è ê ë (geen a's)")
klopt({"é", "á", "ó"} <= set(z("accent aigu")) and "è" not in z("accent aigu"), "'accent aigu' (Nederlands)")
klopt(set(z("trema")) >= {"ë", "ï", "ö", "ü"}, "'trema' vindt ë ï ö ü")
klopt("×" not in z("kat") and "🐱" in z("kat"), "'kat' vindt een kat, niet 'multiplication' (×)")
klopt(z("ij") == ["ĳ", "Ĳ"], f"'ij' vindt alleen ĳ en Ĳ, niet alles met 'gelijk' ({''.join(z('ij')[:8])})")
klopt("❤️" in z("hartje") and "♥" in z("hartje"), "'hartje' vindt ♥ en ❤️")
klopt(z("U+20AC") == ["€"] and z("u+20ac") == ["€"] and z("20ac") == ["€"] and z("0x20AC") == ["€"],
      "op code: U+20AC, 20ac, 0x20AC")
klopt(z("€") == ["€"] and z("→") == ["→"] and z("€ →") == ["€", "→"], "het teken zelf (geplakt)")
klopt(z("🇧🇪") and z("belgie") == ["🇧🇪"] and z("België") == ["🇧🇪"], "'belgie' en 'België' vinden de vlag")
# B456: in English the flags had no name.
_flags = {"germany": "DE", "Netherlands": "NL", "holland": "NL", "united states": "US", "usa": "US", "uk": "GB", "Curaçao": "CW", "curacao": "CW",
          "turkey": "TR", "Türkiye": "TR", "south korea": "KR", "flag belgium": "BE", "european union": "EU"}
_found = {word: z(word) for word in _flags}
klopt(all([c for c in _found[word] if bt.country(c)][:1] == [bt.vlag(land)] for word, land in _flags.items())
      and _found["germany"] == [bt.vlag("DE")], f"the flag of a country by its English name ({_found})")
klopt(set(bt.GROEP["vlaggen"].tekens) <= set(z("flag")) and set(bt.VLAGGEN) == set(bt.LANDEN) == set(bt.COUNTRIES)
      and not any(re.fullmatch(r"Flag: [A-Z]{2}", bt.naam(bt.vlag(land), english=True)) for land in bt.VLAGGEN),
      "'flag' finds all of them, and each one has a name in both languages")
klopt(z("") == [] and z("   ") == [] and z("zzqqxx") == [] and isinstance(z("cafe"), list), "leeg of niets: []")
klopt("👍" in z("duim omhoog") and "👎" not in z("duim omhoog"), "'duim omhoog' vindt 👍")
klopt("°" in z("graden") and "℃" in z("graden"), "'graden' vindt ° en ℃")
klopt("€" in z("EURO SIGN") and "π" in z("pi"), "ook in het Engels ('EURO SIGN') en 'pi'")
klopt(len(z("e")) <= bt.MAX_TREFFERS, "nooit meer dan MAX_TREFFERS")
import time  # noqa: E402
_t = time.monotonic()
for woord in ("pijl", "a", "smiley", "kruis", "letter"):
    z(woord)
klopt(time.monotonic() - _t < 3.0, f"zoeken is vlot ({time.monotonic() - _t:.2f} s voor vijf zoekwoorden)")

# ------------------------------------------------------------------ 4. recent
r = []
for c in "abcab":
    r = bt.voeg_recent(r, c)
klopt(r == ["b", "a", "c"], f"recent: laatste vooraan, elk één keer ({r})")
r = []
for i in range(bt.MAX_RECENT + 10):
    r = bt.voeg_recent(r, chr(0x41 + i))
klopt(len(r) == bt.MAX_RECENT, "recent: hooguit MAX_RECENT")
bt.bewaar_recent(["€", "🇳🇱", "é"])
klopt(bt.lees_recent() == ["€", "🇳🇱", "é"], "recent bewaard en teruggelezen")
cfg = TMP / ".config/bugos/tekens.json"
klopt(json.loads(cfg.read_text(encoding="utf-8")) == {"recent": ["€", "🇳🇱", "é"]}, "in ~/.config/bugos/tekens.json")
cfg.write_text("{kapot", encoding="utf-8")
klopt(bt.lees_recent() == [], "een kapot bestand: gewoon leeg")
cfg.write_text(json.dumps({"recent": ["€", 5, "x" * 40, ""]}), encoding="utf-8")
klopt(bt.lees_recent() == ["€"], "rare waarden worden overgeslagen")
cfg.unlink()

# ------------------------------------------------------------------ 5. het venster
from PySide6.QtCore import QEvent, QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QAccessible  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

_lader = importlib.machinery.SourceFileLoader("bugos_tekens_app", str(ROOT / "system_files/usr/bin/bugos-tekens"))
_spec = importlib.util.spec_from_loader("bugos_tekens_app", _lader)
app_mod = importlib.util.module_from_spec(_spec)
_lader.exec_module(app_mod)
app = app_mod.maak_app("bugos-tekens", "bugos-tekens.desktop", ["bugos-tekens"])
w = app_mod.Tekens()
w.resize(1000, 680)
w.show()
QTest.qWaitForWindowExposed(w)

# The window's own title bar, 44 px as a tool's (design step 12): the search pill from 12 px up to 10 px before close
# (the only window button), 30 px high and round; no hairline, no other row above the text tabs.
from PySide6.QtCore import QPoint  # noqa: E402

_bar = w.titlebar
_pil = w.zoekveld.mapTo(w, QPoint(0, 0))
_knoppen = _bar.window_buttons.buttons()
_sluit = _knoppen[-1].mapTo(w, QPoint(0, 0)) if _knoppen else QPoint(-1, -1)
klopt(_bar.mapTo(w, QPoint(0, 0)) == QPoint(0, 0) and _bar.width() == w.width() and _bar.height() == 44
      and not _bar.line, "title bar: on top, full width, 44 px (a tool's bar), no hairline")
klopt(w.zoekveld is _bar.search or w.zoekveld.parentWidget() is _bar.left_zone, "title bar: the search field is in it")
klopt((_pil.x(), _pil.y(), w.zoekveld.height()) == (12, 7, 30) and _pil.x() + w.zoekveld.width() + 10 == _sluit.x(),
      f"title bar: the search pill 30 px high from x=12 up to 10 px before close ({_pil.toTuple()}, "
      f"{w.zoekveld.width()}, close at {_sluit.x()})")
klopt([k.objectName() for k in _knoppen] == ["titlebar_close"] and _sluit.x() + 32 == w.width() - 6
      and _sluit.y() == 9, f"title bar: only close, 32x26, flush right and centred in the 44 px ({_sluit.toTuple()})")
klopt(w.tabs.mapTo(w, QPoint(0, 0)).y() >= 44, "the text tabs sit under the bar, as content")
# With focus the pill stays the plain vlak pill (canvas step 12: no accent ring, the caret shows the focus), and the
# text does not move.
from PySide6.QtGui import QColor  # noqa: E402

_x_rust = w.zoekveld.cursorRect().x()
w.zoekveld.setFocus()
app.processEvents()
_img = w.zoekveld.grab().toImage()
_rand = [_img.pixelColor(round(_img.width() / 2), y) for y in range(0, round(2 * _img.devicePixelRatio()))]
_vlak, _accent = QColor(app_mod.K["vlak"]), QColor(app_mod.K["accent"])


def _dicht(a: QColor, b: QColor, d: int = 10) -> bool:
    return max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue())) <= d


klopt(w.zoekveld.hasFocus() and all(_dicht(c, _vlak) and not _dicht(c, _accent, 40) for c in _rand)
      and w.zoekveld.cursorRect().x() == _x_rust,
      f"title bar: with focus the pill has no accent ring and the text stays put ({[c.name() for c in _rand]}, "
      f"caret x {_x_rust} -> {w.zoekveld.cursorRect().x()})")
klopt(w.groep == "veel" and w.titel.text() == "Veelgebruikt" and w.rooster.tekens[0] == "€",
      "zonder Recent opent hij bij Veelgebruikt")
klopt(w.naam.text() == "Euroteken" and "U+20AC" in w.code.text(), "onderin: naam en code van het gekozen teken")
ro = w.rooster
klopt(all(ro.index_bij(ro.rect_van(i).center()) == i for i in range(min(60, len(ro.tekens)))),
      "elk vakje hoort bij zijn teken (klik = dat teken)")
QApplication.clipboard().clear()
QTest.mouseClick(ro.viewport(), Qt.MouseButton.LeftButton, pos=ro.rect_van(1).center())
klopt(QApplication.clipboard().text() == "£" and w.teken == "£", "één klik = gekopieerd (£)")
klopt(w.melding.isVisible() and "gekopieerd" in w.melding.tekst.text() and "Ctrl+V" in w.melding.tekst.text(),
      "en dat zegt hij, met hoe je plakt")
klopt(bt.lees_recent() == ["£"] and w.recent == ["£"], "het staat bij Recent (ook op schijf)")
QTest.mouseClick(ro.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(ro.viewport().width() - 3,
                                                                    ro.viewport().height() - 3))
klopt(w.teken == "£", "klik naast de tekens: er gebeurt niets")
ro.setFocus()
QTest.keyClick(ro, Qt.Key.Key_Right)
klopt(w.teken == "$", "pijltje rechts: volgend teken")
QTest.keyClick(ro, Qt.Key.Key_Down)
klopt(ro.huidig == 2 + ro.kolommen(), "pijltje omlaag: een rij verder")
# B468: a screen reader hears the character that you are at. Each one is a thing of its own: when only the name of the grid
# changes, Orca says nothing if the new name looks like the old one (left and right quotation mark).
_told: list[tuple[str, int, QRect]] = []


def _listen(e) -> None:
    node = e.accessibleInterface()
    _told.append((node.text(QAccessible.Text.Name), QAccessible.uniqueId(node), node.rect()))


_send, bugos_accessible.send = bugos_accessible.send, _listen
QTest.keyClick(ro, Qt.Key.Key_Home)
klopt(not _told, "without a screen reader nothing is told")
QAccessible.setActive(True)
ro.kies(ro.tekens.index("‘") - 1)
_told.clear()
QTest.keyClick(ro, Qt.Key.Key_Right)
QTest.keyClick(ro, Qt.Key.Key_Right)
klopt([n for n, _i, _r in _told] == [bt.naam("‘"), bt.naam("’")] and w.naam.text() == bt.naam("’") and _told[0][1] != _told[1][1],
      f"each arrow key tells a screen reader the character that you are at ({[n for n, _i, _r in _told]})")
klopt(_told[-1:] and _told[-1][2] == QRect(ro.mapToGlobal(ro.rect_van(ro.huidig).topLeft()), ro.rect_van(ro.huidig).size()),
      "and where it is, for a magnifier that follows the keyboard")
_told.clear()
w.open_bij("valuta")
_money = _told[-1:]
w.open_bij("veel")
klopt([n for n, _i, _r in _money + _told[-1:]] == [bt.naam(bt.GROEP["valuta"].tekens[0]), "Euroteken"] and _money[0][1] != _told[-1][1]
      and ro.accessibleName() == "Veelgebruikt", f"another group: other characters, under the name of the group ({ro.accessibleName()})")
w.zoekveld.setFocus()
_told.clear()
ro.setFocus()
QTest.qWait(20)
klopt([n for n, _i, _r in _told[-1:]] == ["Euroteken"], "and when the keyboard comes to the grid")
_other = app_mod.Rooster()
_other.zet(["a", "b"])
_id = QAccessible.uniqueId(QAccessible.queryAccessibleInterface(_other).child(1))
klopt(QAccessible.accessibleInterface(_id).isValid(), "a second grid has its own characters")
_other.deleteLater()
QApplication.sendPostedEvents(_other, QEvent.Type.DeferredDelete.value)
klopt(QAccessible.accessibleInterface(_id) is None, "and they go with it")
QAccessible.setActive(False)
bugos_accessible.send = _send
ro.kies(2 + ro.kolommen())
QTest.keyClick(ro, Qt.Key.Key_End)
klopt(ro.huidig == len(ro.tekens) - 1, "End: het laatste teken")
QTest.keyClick(ro, Qt.Key.Key_Home)
QTest.keyClick(ro, Qt.Key.Key_Return)
klopt(QApplication.clipboard().text() == "€" and w.recent[:2] == ["€", "£"], "Enter kopieert ook")
QTest.keyClick(ro, Qt.Key.Key_Right)
QTest.keyClick(ro, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
klopt(QApplication.clipboard().text() == "£", "Ctrl+C kopieert het gekozen teken")

# Groepen.
w.groepen.kies("pijlen")
klopt(w.groep == "pijlen" and ro.tekens == bt.GROEP["pijlen"].tekens and "Pijlen" in w.titel.text(),
      "choosing a group: its characters")
w.groepen.kies("smileys")
klopt(ro.emoji and ro.vak() > bugos_ui.px(48), "emoji krijgen grotere vakjes")
w.tabs.knoppen[1].click()
klopt(w.groep == "pijlen" and w.tabs.nr == 1, "the Special characters tab opens at the last group of that tab")
w.tabs.knoppen[2].click()
klopt(w.groep == "smileys" and w.tabs.nr == 2 and "Smileys" in w.titel.text(), "the Emoji tab: the emoji")
klopt(all(app_mod.tab_van(g.sleutel) == (2 if g.emoji else 1) for g in bt.GROEPEN),
      "every emoji group sits under the Emoji tab, the other groups under Special characters")
w.groepen.kies("recent")
klopt(ro.tekens == w.recent and w.aantal.text() == "2 tekens", "Recent: wat je kopieerde")

# Zoeken.
QTest.keyClicks(w.zoekveld, "hartje")
w.zoekklok.timeout.emit()
klopt("♥" in ro.tekens and w.titel.text().startswith("Zoeken") and w.groepen.currentRow() == -1,
      "search: characters from every group, no tab chosen")
QTest.keyClick(w.zoekveld, Qt.Key.Key_Down)
klopt(ro.hasFocus(), "pijltje omlaag in het zoekveld: naar de tekens")
w.zoekveld.setFocus()
QTest.keyClick(w.zoekveld, Qt.Key.Key_Escape)
klopt(w.zoekveld.text() == "" and w.groep == "recent" and w.groepen.sleutel(w.groepen.currentRow()) == "recent"
      and ro.tekens == w.recent, "Esc: zoeken weg, terug naar de groep van daarnet")
w.zoekveld.setText("zzqqxx")
w.zoekklok.timeout.emit()
klopt(ro.tekens == [] and "Niets gevonden" in ro.leeg_tekst and not w.k_kopieer.isEnabled()
      and w.aantal.text() == "" and ro.accessibleName() == ro.leeg_tekst, "niets gevonden: dat zegt hij, en Kopiëren kan niet")
w.zoekveld.setText("€")
w.zoekklok.timeout.emit()
klopt(ro.tekens == ["€"], "een geplakt teken zoeken")
w.zoekveld.clear()
w.zoekklok.timeout.emit()
w.groepen.kies("pijlen")
w.zoekveld.setText("pi")
w.zoekklok.timeout.emit()
w.groepen.kies("valuta")   # een groep kiezen stopt het zoeken
klopt(w.zoekveld.text() == "" and ro.tekens == bt.GROEP["valuta"].tekens and w.groep == "valuta",
      "een groep kiezen tijdens zoeken: zoeken weg")

# Meer tekens tegelijk.
w.groepen.kies("veel")
w.erbij("€")
w.erbij("→")
w.erbij("🇳🇱")
klopt(w.verzamel.text() == "€→🇳🇱" and w.k_alles.isEnabled(), "Erbij zetten: tekens op een rij")
w.kopieer_alles()
klopt(QApplication.clipboard().text() == "€→🇳🇱" and w.recent[:3] == ["€", "→", "🇳🇱"],
      "Alles kopiëren: de hele rij, en elk teken bij Recent")
klopt(w.verzamel_tekens("🇳🇱❤️🏳️‍🌈ab") == ["🇳🇱", "❤️", "🏳️‍🌈", "a", "b"], "een vlag of 🏳️‍🌈 blijft één teken")
w.verzamel.clear()
klopt(not w.k_alles.isEnabled(), "lege rij: Alles kopiëren kan niet")

# Windows+punt: de emoji.
w.tweede_start(["--emoji"])
klopt(w.groep == "smileys" and ro.emoji, "Windows+punt bij een open venster: naar de emoji")
bt.bewaar_recent([])
w2 = app_mod.Tekens(emoji=True)
klopt(w2.groep == "smileys", "bugos-tekens --emoji opent bij de smileys")
bt.bewaar_recent(["€"])
w3 = app_mod.Tekens()
klopt(w3.groep == "recent", "met iets in Recent opent hij daar")
bugos_ui.zet_thema(True, app)
w.grab()
klopt(True, "donker thema: tekent zonder fouten")
for x in (w2, w3):
    x.deleteLater()
w.close()

# ------------------------------------------------------------------ 6. in BugOS
DESKTOP = (ROOT / "system_files/usr/share/applications/bugos-tekens.desktop").read_text(encoding="utf-8")
klopt("Name[nl]=Speciale tekens" in DESKTOP and "Exec=bugos-tekens\n" in DESKTOP
      and "Exec=bugos-tekens --emoji" in DESKTOP and "X-KDE-Shortcuts=Meta+." in DESKTOP,
      "in het startmenu als Speciale tekens; Windows+punt opent de emoji")
klopt(os.access(ROOT / "system_files/usr/bin/bugos-tekens", os.X_OK), "bugos-tekens is uitvoerbaar")
STIJL = (ROOT / "build_files/style.sh").read_text(encoding="utf-8")
klopt("verberg org.kde.kcharselect.desktop" in STIJL and "hernoem org.kde.kcharselect" not in STIJL,
      "KCharSelect blijft als reserve, verborgen")
klopt("bugos-terminal bugos-tekens; do" in STIJL and "org.kde.plasma.emojier.desktop" in STIJL
      and "kde_sneltoetsen_uit /usr/share/applications /usr/share/kglobalaccel" in STIJL,
      "Windows+punt: die van KDE's emojikiezer eraf, die van BugOS erop")
klopt((ROOT / "system_files/usr/share/icons/BugOS/apps/scalable/bugos-tekens.svg").exists(), "een eigen pictogram")

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
