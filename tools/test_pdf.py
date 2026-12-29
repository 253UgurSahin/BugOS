#!/usr/bin/env python3
"""Test van de PDF-lezer (bugos-pdf): bladeren, zoomen, zoeken, tekst kopiëren, links, een wachtwoord, verder lezen
waar je was, formulieren, afdrukken.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_pdf.py
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import zlib
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-pdf-test-"))
(TMP / "thuis" / ".config").mkdir(parents=True)
os.environ.update(HOME=str(TMP / "thuis"), XDG_CONFIG_HOME=str(TMP / "thuis" / ".config"), LC_ALL="nl_NL.UTF-8",
                  LANGUAGE="nl", XDG_RUNTIME_DIR=str(TMP), BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"),
                  BUGOS_MEERDERE="1", XDG_DATA_DIRS=str(TMP / "data"))
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))
sys.path.insert(0, str(ROOT / "tools"))

from pdf_maker import maak_pdf  # noqa: E402
from screen_reader import list_labels  # noqa: E402

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_base  # noqa: E402
import bugos_pdf as pd  # noqa: E402

D = TMP / "docs"
D.mkdir()
TEKST = [[f"Pagina {i + 1}", "Hier staat een appel.", "Nog een regel tekst met wat meer woorden erin."]
         + ["Lorem ipsum dolor sit amet."] * 20 for i in range(5)]
A = D / "boek.pdf"
maak_pdf(A, TEKST, titel="Proefboek", hoofdstukken=[("Begin", 0), ("Midden", 2), ("Eind", 4)], link_naar=3,
         web_link="https://example.org/hulp", ingepakt=True)
W = D / "geheim.pdf"
maak_pdf(W, TEKST[:2], titel="Geheim", wachtwoord="kaas")
F = D / "formulier.pdf"
maak_pdf(F, TEKST[:1], formulier=True)
L = D / "liggend.pdf"
maak_pdf(L, TEKST[:1], liggend=True)
GEEN = D / "geen.pdf"
GEEN.write_text("Dit is gewoon tekst.\n")
KAPOT = D / "kapot.pdf"
KAPOT.write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Type /Cat")

# ------------------------------------------------------------------------------------------------ de logica
klopt(pd.is_pdf(A) and not pd.is_pdf(GEEN) and not pd.is_pdf(D / "weg.pdf") and pd.pdf_versie(A) == "1.4",
      "is het een PDF, en welke versie")
klopt(pd.heeft_formulier(F) and not pd.heeft_formulier(A) and not pd.heeft_formulier(W), "een formulier herkennen")
LEEG_FORM = D / "leeg-formulier.pdf"
LEEG_FORM.write_bytes(b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog /AcroForm << /Fields [] >> >>\nendobj\n")
INGEPAKT = D / "ingepakt.pdf"
_stroom = zlib.compress(b"1 0 2 60 << /Type /Catalog /AcroForm 2 0 R >> << /Fields [5 0 R] /DA (/Helv 0 Tf) >>")
INGEPAKT.write_bytes(b"%PDF-1.7\n3 0 obj\n<< /Type /ObjStm /N 2 /First 8 /Filter /FlateDecode /Length "
                     + str(len(_stroom)).encode() + b" >>\nstream\n" + _stroom + b"\nendstream\nendobj\n")
XFA = D / "xfa.pdf"
XFA.write_bytes(b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog /AcroForm << /XFA 5 0 R >> >>\nendobj\n")
klopt(not pd.heeft_formulier(LEEG_FORM) and pd.heeft_formulier(INGEPAKT) and pd.heeft_formulier(XFA),
      "formulier: een lege telt niet; ook ingepakt (PDF 1.5+) en XFA")
klopt(pd.papier_naam(595, 842) == "A4, staand" and pd.papier_naam(842, 595.3) == "A4, liggend"
      and pd.papier_naam(612, 792) == "Letter, staand" and pd.papier_naam(500, 500) == "17,6 × 17,6 cm",
      "papierformaat")
_labels = ["i", "ii", "iii", "iv", "1", "2"]
klopt(pd.pagina_uit_invoer("3", 12) == 2 and pd.pagina_uit_invoer("99", 12) == 11 and pd.pagina_uit_invoer("0", 12) == 0
      and pd.pagina_uit_invoer("abc", 12) is None and pd.pagina_uit_invoer("", 12) is None
      and pd.pagina_uit_invoer("3 / 12", 12) == 2 and pd.pagina_uit_invoer("IV", 6, _labels) == 3
      and pd.pagina_uit_invoer("2", 6, _labels) == 5 and pd.pagina_uit_invoer("3", 0) is None,
      "paginanummer typen (ook 'iv' als het boek zo telt)")
klopt(pd.pagina_tekst(0, 5) == "1" and pd.pagina_tekst(3, 6, "iv") == "iv" and pd.pagina_tekst(4, 6, "5") == "5",
      "paginanummer tonen")
klopt(pd.zoom_stap(1.0, True) == 1.1 and pd.zoom_stap(1.0, False) == 0.9 and pd.zoom_stap(0.87, True) == 0.9
      and pd.zoom_stap(5.0, True) == 5.0 and pd.zoom_stap(0.25, False) == 0.25 and pd.zoom_tekst(1.25) == "125 %",
      "zoomstappen")
_regels = [(73, 80, 9, 13, 10), (83, 83, 7, 10, 11), (200, 90, 2, 3, 12),            # regel 1: 'H', 'i', '.'
           (73, 100, 9, 8, 14), (90, 101, 7, 7, 15)]                                     # regel 2
klopt(pd.dichtstbij_teken(_regels, 400, 85) == 12 and pd.dichtstbij_teken(_regels, 10, 85) == 10
      and pd.dichtstbij_teken(_regels, 93, 104) == 15 and pd.dichtstbij_teken(_regels, 80, 300) == 14
      and pd.dichtstbij_teken([], 1, 1) == -1,
      "de letter bij de muis: voorbij het eind van de regel is de laatste (ook een punt), in de kantlijn de eerste")
klopt(pd.woord_rond("Hier staat een appel.", 17) == (15, 21) and pd.woord_rond("a b", 1) == (1, 1),
      "dubbelklik: het hele woord")
klopt(pd.schone_tekst("a\r\nb­c  \r\n\r\n") == "a\nbc", "tekst om te kopiëren: gewone regels")
_pl = pd.Plekken(TMP / "plekken.json")
_pl.onthoud(A, 3, "breedte", tijd=10)
_pl.onthoud(F, 0, 1.25, tijd=20)
_pl.bewaar()
_pl2 = pd.Plekken(TMP / "plekken.json")
klopt(_pl2.plek(A) == {"pagina": 3, "zoom": "breedte", "tijd": 10} and _pl2.plek(str(F))["zoom"] == 1.25
      and _pl2.recent() == [F, A], "onthouden waar je was, en de laatst geopende eerst")
# B299: Settings > Privacy and security > Clear recent files and Remember the files you opened, with a window open.
KDEGLOBALS = TMP / "thuis/.config/kdeglobals"
KDEGLOBALS.parent.mkdir(parents=True, exist_ok=True)
_c = pd.Plekken(TMP / "cleared.json")
_c.onthoud(A, 3, "breedte", tijd=10)
_c.bewaar()
(TMP / "cleared.json").write_text("{}")
_c.onthoud(F, 0, 1.25, tijd=20)
_c.bewaar()
klopt(_c.recent() == [F] and pd.Plekken(TMP / "cleared.json").recent() == [F],
      f"B299 cleared in Settings: an open window does not bring the old names back ({_c.recent()})")
KDEGLOBALS.write_text("[RecentDocuments]\nUseRecent=false\n")
_off = pd.Plekken(TMP / "cleared.json").recent()
_c.onthoud(A, 3, "breedte", tijd=30)
_c.bewaar()
klopt(_off == [] and _c.recent() == [] and (TMP / "cleared.json").read_text() == "{}",
      f"B299 remembering is off: no list, and nothing in the file ({_off}, {_c.recent()})")
KDEGLOBALS.unlink()
(TMP / "rommel.json").write_text('{"x": {"pagina": -3}, "y": {"pagina": 2, "zoom": 99}, "z": 5}')
klopt(pd.Plekken(TMP / "rommel.json").data == {"y": {"pagina": 2, "zoom": "breedte", "tijd": 0}}
      and pd.Plekken(TMP / "bestaat-niet.json").data == {}, "rommel in het bestand: overslaan")
for i in range(pd.MAX_PLEKKEN + 5):
    _pl.onthoud(D / f"x{i}.pdf", 1, "breedte", tijd=100 + i)
klopt(len(_pl.data) == pd.MAX_PLEKKEN and _pl.plek(A) is None and _pl.plek(D / f"x{pd.MAX_PLEKKEN + 4}.pdf"),
      f"niet meer dan {pd.MAX_PLEKKEN} bestanden onthouden (de oudste vallen eraf)")

# ------------------------------------------------------------------------------------------------ het programma
lader = importlib.machinery.SourceFileLoader("pdflezer", str(ROOT / "system_files/usr/bin/bugos-pdf"))
spec = importlib.util.spec_from_loader("pdflezer", lader)
rk = importlib.util.module_from_spec(spec)
lader.exec_module(rk)

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QMarginsF, QModelIndex, QPoint, QPointF, QRect, QSize, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QAction, QColor, QMouseEvent, QPageSize, QWheelEvent  # noqa: E402
from PySide6.QtPdf import QPdfDocument  # noqa: E402
from PySide6.QtPdfWidgets import QPdfView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QTabBar, QWidget  # noqa: E402

gestart: list[tuple] = []
rk.start = lambda *cmd: gestart.append(cmd) or True
geopende_urls: list[str] = []


class NepDesktop:
    @staticmethod
    def openUrl(url):  # noqa: N802
        geopende_urls.append(url.toString())
        return True


rk.QDesktopServices = NepDesktop
antwoorden: list[str | None] = []
vragen: list[str] = []


def nep_vraag_tekst(_ouder, _titel, vraag, *_a, **_k):
    vragen.append(vraag)
    return antwoorden.pop(0) if antwoorden else None


rk.vraag_tekst = nep_vraag_tekst

app = rk.maak_app("bugos-pdf", "bugos-pdf.desktop", ["test"])


def wacht(voorwaarde, ms: int = 3000) -> bool:
    eind = time.monotonic() + ms / 1000
    while time.monotonic() < eind:
        if voorwaarde():
            return True
        QTest.qWait(20)
    return voorwaarde()


def muis(widget, soort, pos: QPointF, knop=Qt.MouseButton.LeftButton, mods=Qt.KeyboardModifier.NoModifier) -> None:
    knoppen = knop if soort in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove,
                                QEvent.Type.MouseButtonDblClick) else Qt.MouseButton.NoButton
    if soort == QEvent.Type.MouseMove and knop == Qt.MouseButton.NoButton:
        knoppen = Qt.MouseButton.NoButton
    e = QMouseEvent(soort, pos, widget.mapToGlobal(pos), knop if soort != QEvent.Type.MouseMove else
                    Qt.MouseButton.NoButton, knoppen, mods)
    QApplication.sendEvent(widget, e)


w = rk.PdfLezer([])
w.resize(1100, 800)
w.show()
QTest.qWait(80)
klopt(w.stapel.currentWidget() is w.leeg and w.windowTitle() == "PDF-lezer" and not w.k_zoek.isEnabled()
      and w.recent_kop.isHidden(), "zonder PDF: 'PDF openen', de knoppen uit, nog niets onlangs geopend")

# Openen.
klopt(w.open_pad(str(A)) and w.tabs.count() == 1 and w.windowTitle() == "boek.pdf", "een PDF openen")
b = w.blad()
QTest.qWait(150)
# One title bar (design step 9): ≡, the tab (28 high, 8 px after ≡, its × on it), '+', Find and Print right against
# the window buttons; no old top row.
_bar = w.titlebar


def _x(k) -> int:
    return k.mapTo(w, QPoint(0, 0)).x()


_knoppen = _bar.window_buttons.buttons()
_tabx = w.tabs.tabButton(0, QTabBar.ButtonPosition.RightSide)
klopt(_bar.mapTo(w, QPoint(0, 0)) == QPoint(0, 0) and _bar.height() == 39 and _bar.tabs is w.tabs
      and _x(w.k_menu) == 8 and _x(w.tabs) == 48 and w.tabs.height() == 28 and w.plus.height() == 28
      and _x(w.plus) == 48 + w.tabs.tabRect(0).right() + 1 + 2
      and _tabx is not None and _tabx.isVisible() and w.k_zoek.isVisible() and w.k_print.isVisible()
      and _x(w.k_print) == _x(w.k_zoek) + 36 and _x(_knoppen[0]) == _x(w.k_print) + 36
      and not [x for x in w.findChildren(QWidget) if x.objectName() == "boven"],
      f"one title bar: ≡ at 8, the tab at 48 (28 high, its ×), '+' 2 px after it, Find and Print against the window "
      f"buttons ({_x(w.k_menu)}, {_x(w.tabs)}, {_x(w.plus)}, {_x(w.k_zoek)}, {_x(w.k_print)}, {_x(_knoppen[0])})")
# Step 9 in detail: the ≡ rests in tekst; the printer gets a thinner line than 1.6 so its gaps stay open at 100 and
# 150 %; the window buttons touch (no gap in this artboard); the open tab's × is a small, soft cross.
_xs = [_x(k) for k in _knoppen]
klopt(w.k_menu.rest_ink == "tekst" and w.k_print.line == rk.DETAIL_LINE == 1.2 and w.k_zoek.line is None
      and _xs[1] - _xs[0] == 44 and _xs[2] - _xs[1] == 44
      and abs(_tabx.glyph_px * 12 / 24 + _tabx.line - 8) < 0.01 and w.tabs.X_GLYPH == 8,
      f"step 9: ≡ in tekst, a 1.2 px printer, window buttons touching ({_xs}), an 8 px × on the tab")
w._vul_app_menu()
klopt(w.k_bewerk in w.app_menu.actions() and w.k_zijbalk in w.app_menu.actions() and w.k_zijbalk.isChecked(),
      "Fill in and sign, and Contents and pages, are in the ≡ menu (checked while on)")
klopt(w.aantal.text() == "/ 5" and w.pagina_veld.text() == "1" and not w.k_vorige.isEnabled() and w.k_volgende.isEnabled(),
      f"bovenin: pagina 1 van 5 ({w.pagina_veld.text()} {w.aantal.text()})")
klopt(b.zijbalk.isVisible() and b.zij_stapel.currentWidget() is b.inhoud and b.inhoud_model.rowCount(QModelIndex()) == 3,
      "links de inhoud van het boek (3 hoofdstukken)")
klopt(b.beeld.zoomMode() == QPdfView.ZoomMode.FitToWidth and w.k_zoom.text().endswith("%"),
      f"begint op passende breedte ({w.k_zoom.text()})")
# The zoom in the bar is the one you see, also when the window (and with it the page) changes size (B058).
klopt(w.k_zoom.text() == pd.zoom_tekst(b.beeld.echte_zoom()),
      f"fit width: the bar shows the real zoom ({w.k_zoom.text()}, the page is at {pd.zoom_tekst(b.beeld.echte_zoom())})")
_maat, _voor = w.size(), w.k_zoom.text()
w.resize(_maat.width() + 260, _maat.height())
klopt(wacht(lambda: w.k_zoom.text() != _voor) and w.k_zoom.text() == pd.zoom_tekst(b.beeld.echte_zoom()),
      f"fit width: a wider window, and the zoom in the bar follows ({_voor} -> {w.k_zoom.text()}, "
      f"the page is at {pd.zoom_tekst(b.beeld.echte_zoom())})")
w.resize(_maat)
wacht(lambda: w.size() == _maat and w.k_zoom.text() == _voor)

# Waar de pagina's staan (nodig voor tekst kiezen en links): klopt het met wat je ziet?
plaat = b.beeld.viewport().grab().toImage()
v = b.beeld.vak(0)
binnen = QColor(plaat.pixelColor(v.left() + 3, v.top() + 3))
buiten = QColor(plaat.pixelColor(max(0, v.left() - 4), v.top() + 3))
boven = QColor(plaat.pixelColor(v.left() + 30, max(0, v.top() - 4)))
klopt(binnen == QColor("white") and buiten != QColor("white") and boven != QColor("white"),
      f"de plek van de pagina klopt met het scherm ({v}, {binnen.name()} {buiten.name()} {boven.name()})")
_ruimte = b.beeld.viewport().width() - 2 * rk.Beeld.MARGE
klopt(abs(v.width() - _ruimte) <= 1, "passende breedte: de pagina is zo breed als het venster")

# Bladeren.
w.pagina_veld.setFocus()
w.pagina_veld.setText("3")
QTest.keyClick(w.pagina_veld, Qt.Key.Key_Return)
klopt(wacht(lambda: b.pagina() == 2) and w.pagina_veld.text() == "3" and w.k_vorige.isEnabled(),
      f"paginanummer typen + Enter ({b.pagina()})")
plaat = b.beeld.viewport().grab().toImage()
v = b.beeld.vak(2)
klopt(abs(v.top() - rk.Beeld.MARGE) <= 2 or (v.top() <= 2 and v.bottom() > 100),
      f"die pagina staat bovenaan ({v.top()})")
QTest.keyClick(w, Qt.Key.Key_End)
klopt(wacht(lambda: b.pagina() == 4), "End: de laatste pagina")
QTest.keyClick(w, Qt.Key.Key_Home)
klopt(wacht(lambda: b.pagina() == 0), "Home: de eerste pagina")
w.pagina_veld.setText("zomaar")
w._pagina_getypt()
klopt("1 tot en met 5" in w.banner.tekst.text() and b.pagina() == 0, "onzin typen: een uitleg, en blijven waar je was")
b._inhoud_gekozen(b.inhoud_model.index(2, 0))
klopt(wacht(lambda: b.pagina() == 4), "klik op 'Eind' in de inhoud")
b.toon_zijbalk_deel("paginas")
klopt(wacht(lambda: 0 in b._duimen or 4 in b._duimen) and b.paginas.count() == 5, "pagina's: kleine plaatjes")
b.paginas.setCurrentRow(1)
klopt(wacht(lambda: b.pagina() == 1), "klik op een plaatje: naar die pagina")

# Zoomen.
w.zet_zoom(1.0)
QTest.qWait(100)
klopt(b.beeld.zoomMode() == QPdfView.ZoomMode.Custom and abs(b.beeld.echte_zoom() - 1.0) < 0.01
      and w.k_zoom.text() == "100 %", f"100 % ({w.k_zoom.text()})")
QTest.keyClick(w, Qt.Key.Key_Plus, Qt.KeyboardModifier.ControlModifier)
klopt(abs(b.beeld.zoomFactor() - 1.1) < 0.001 and w.k_zoom.text() == "110 %", "Ctrl++: een stap groter")
_pos = QPointF(b.beeld.viewport().rect().center())
QApplication.sendEvent(b.beeld.viewport(), QWheelEvent(_pos, b.beeld.viewport().mapToGlobal(_pos), QPoint(), QPoint(0, -120),
                                                       Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier,
                                                       Qt.ScrollPhase.NoScrollPhase, False))
klopt(abs(b.beeld.zoomFactor() - 1.0) < 0.001, f"Ctrl + muiswiel: kleiner ({b.beeld.zoomFactor()})")
klopt(wacht(lambda: b.pagina() == 1), "zoomen: je blijft op dezelfde pagina")
QTest.keyClick(w, Qt.Key.Key_9, Qt.KeyboardModifier.ControlModifier)
QTest.qWait(100)
v = b.beeld.vak(b.pagina())
klopt(b.beeld.zoomMode() == QPdfView.ZoomMode.FitInView and v.height() <= b.beeld.viewport().height(),
      "Ctrl+9: de hele pagina past")
b.beeld.setFocus()
QTest.keyClick(b.beeld, Qt.Key.Key_Right)
klopt(wacht(lambda: b.pagina() == 2), "hele pagina: pijl naar rechts is de volgende pagina")
QTest.keyClick(b.beeld, Qt.Key.Key_Left)
klopt(wacht(lambda: b.pagina() == 1), "en naar links de vorige")
QTest.keyClick(w, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
QTest.qWait(50)
QTest.keyClick(w, Qt.Key.Key_Home)
klopt(wacht(lambda: b.pagina() == 0) and b.beeld.zoomMode() == QPdfView.ZoomMode.FitToWidth, "Ctrl+0: passende breedte")
QTest.qWait(100)


def scherm_punt(pagina: int, x_pt: float, y_pt: float) -> QPointF:
    v = b.beeld.vak(pagina)
    s = v.width() / b.doc.pagePointSize(pagina).width()
    return QPointF(v.left() + x_pt * s, v.top() + y_pt * s)


# Tekst kiezen met de muis (regel 2: 'Hier staat een appel.', bovenkant ongeveer 80 pt).
vp = b.beeld.viewport()
muis(vp, QEvent.Type.MouseButtonPress, scherm_punt(0, 70, 86))
muis(vp, QEvent.Type.MouseMove, scherm_punt(0, 160, 86))
muis(vp, QEvent.Type.MouseMove, scherm_punt(0, 260, 86))
muis(vp, QEvent.Type.MouseButtonRelease, scherm_punt(0, 260, 86))
klopt(b.beeld.gekozen_tekst() == "Hier staat een appel.", f"slepen kiest tekst, tot voorbij het eind van de regel ({b.beeld.gekozen_tekst()!r})")
muis(vp, QEvent.Type.MouseButtonPress, scherm_punt(0, 205, 104))
muis(vp, QEvent.Type.MouseMove, scherm_punt(0, 60, 84))
muis(vp, QEvent.Type.MouseButtonRelease, scherm_punt(0, 60, 84))
klopt(b.beeld.gekozen_tekst().startswith("Hier staat een appel.\nNog een regel tekst m"),
      f"achteruit slepen, over twee regels ({b.beeld.gekozen_tekst()!r})")
_t0 = time.monotonic()
b.beeld._tekens.clear()
b.beeld.kies(1, QPointF(10, 10), QPointF(590, 830))
klopt(time.monotonic() - _t0 < 0.5 and b.beeld.gekozen_tekst().startswith("Pagina 2") and "Lorem" in b.beeld.gekozen_tekst(),
      f"een hele pagina kiezen is snel ({time.monotonic() - _t0:.3f} s)")
muis(vp, QEvent.Type.MouseButtonPress, scherm_punt(0, 70, 86))
muis(vp, QEvent.Type.MouseMove, scherm_punt(0, 260, 86))
muis(vp, QEvent.Type.MouseButtonRelease, scherm_punt(0, 260, 86))
plaat = vp.grab().toImage()
_p = scherm_punt(0, 120, 86).toPoint()
klopt(QColor(plaat.pixelColor(_p)) != QColor("white"), "de gekozen tekst is gekleurd")
QApplication.clipboard().clear()
QTest.keyClick(w, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
klopt(QApplication.clipboard().text().startswith("Hier staat een appel"), "Ctrl+C: gekopieerd")
muis(vp, QEvent.Type.MouseButtonPress, scherm_punt(0, 300, 400))
muis(vp, QEvent.Type.MouseButtonRelease, scherm_punt(0, 300, 400))
klopt(b.beeld.gekozen is None, "een klik ergens anders: niets meer gekozen")
muis(vp, QEvent.Type.MouseButtonDblClick, scherm_punt(0, 150, 86))
klopt(b.beeld.gekozen_tekst() in ("appel.", "een", "staat"), f"dubbelklik: een woord ({b.beeld.gekozen_tekst()!r})")
QTest.keyClick(w, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
klopt(b.beeld.gekozen_tekst().startswith("Pagina 1\nHier staat") and "Lorem" in b.beeld.gekozen_tekst(),
      "Ctrl+A: alle tekst van de pagina")
QTest.keyClick(w, Qt.Key.Key_Escape)
klopt(b.beeld.gekozen is None, "Esc: niets meer gekozen")
w.kopieer_pagina()
klopt(QApplication.clipboard().text().startswith("Pagina 1\n") and "gekopieerd" in w.banner.tekst.text(),
      "'Tekst van deze pagina kopiëren'")

# Links (pagina 1: 'ga naar pagina 4' van 222 tot 242 pt, en een website van 262 tot 282 pt).
muis(vp, QEvent.Type.MouseMove, scherm_punt(0, 150, 232), Qt.MouseButton.NoButton)
klopt(vp.cursor().shape() == Qt.CursorShape.PointingHandCursor, "boven een link: een handje")
muis(vp, QEvent.Type.MouseButtonPress, scherm_punt(0, 150, 232))
muis(vp, QEvent.Type.MouseButtonRelease, scherm_punt(0, 150, 232))
klopt(wacht(lambda: b.pagina() == 3), "klik op een link in het boek: naar pagina 4")
QTest.keyClick(w, Qt.Key.Key_Home)
wacht(lambda: b.pagina() == 0)
QTest.qWait(50)
muis(vp, QEvent.Type.MouseButtonPress, scherm_punt(0, 150, 272))
muis(vp, QEvent.Type.MouseButtonRelease, scherm_punt(0, 150, 272))
klopt(geopende_urls == ["https://example.org/hulp"], f"klik op een weblink: de browser ({geopende_urls})")

# Zoeken.
QTest.keyClick(w, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
klopt(w.zoekbalk.isVisible() and w.zoekbalk.veld.hasFocus(), "Ctrl+F: zoeken")
QTest.keyClicks(w.zoekbalk.veld, "appel")
klopt(wacht(lambda: w.zoekbalk.teller.text() == "1 van 5"), f"gevonden: 1 van 5 ({w.zoekbalk.teller.text()})")
klopt(b.beeld.currentSearchResultIndex() == 0 and b.pagina() == 0, "de eerste staat op pagina 1")
QTest.keyClick(w.zoekbalk.veld, Qt.Key.Key_Return)
klopt(wacht(lambda: b.pagina() == 1) and w.zoekbalk.teller.text() == "2 van 5", "Enter: de volgende (pagina 2)")
QTest.keyClick(w, Qt.Key.Key_F3, Qt.KeyboardModifier.ShiftModifier)
klopt(wacht(lambda: b.pagina() == 0) and w.zoekbalk.teller.text() == "1 van 5", "Shift+F3: de vorige")
QTest.keyClick(w, Qt.Key.Key_F3, Qt.KeyboardModifier.ShiftModifier)
klopt(wacht(lambda: b.pagina() == 4) and w.zoekbalk.teller.text() == "5 van 5", "van de eerste terug: de laatste")
w.zoekbalk.veld.setText("banaan")
klopt(wacht(lambda: w.zoekbalk.teller.text() == "Niet gevonden"), "niet gevonden")
QTest.keyClick(w, Qt.Key.Key_Escape)
klopt(not w.zoekbalk.isVisible() and b.zoek_model.searchString() == "", "Esc: zoeken dicht")
b.beeld.ga_naar(3)
wacht(lambda: b.pagina() == 3)
w.zoek_open()
w.zoekbalk.veld.setText("appel")
klopt(wacht(lambda: w.zoekbalk.teller.text() == "4 van 5") and b.pagina() == 3,
      f"zoeken begint bij de pagina waar je bent ({w.zoekbalk.teller.text()})")
w.zoek_dicht()

# Een PDF met een wachtwoord.
antwoorden[:] = ["fout", "kaas"]
vragen.clear()
klopt(w.open_pad(str(W)) and w.tabs.count() == 2 and len(vragen) == 2 and "klopt niet" in vragen[1],
      f"met een wachtwoord: gevraagd, en nog eens als het niet klopt ({vragen})")
klopt(w.blad().doc.pageCount() == 2 and w.blad().wachtwoord == "kaas", "en dan open")
w.sluit_blad(w.blad())
antwoorden[:] = [None]
klopt(not w.open_pad(str(W)) and w.tabs.count() == 1 and "wachtwoord" in w.banner.tekst.text(),
      "Annuleren: niet open, met uitleg")
klopt(w.open_pad(str(A)) and w.tabs.count() == 1, "dezelfde PDF nog eens: geen tweede tabblad")

# Wat niet gaat.
klopt(not w.open_pad(str(GEEN)) and "geen PDF-bestand" in w.banner.tekst.text() and w.tabs.count() == 1,
      "geen PDF: een duidelijke melding")
klopt(not w.open_pad(str(KAPOT)) and "kapot" in w.banner.tekst.text(), f"een kapotte PDF ({w.banner.tekst.text()})")
klopt(not w.open_pad(str(D / "weg.pdf")) and "er niet" in w.banner.tekst.text(), "een bestand dat er niet is")

# A form: fill it in and sign it, here in the PDF reader (no Okular needed).
import bugos_pdf_edit as pe  # noqa: E402

klopt(pe.available(), "pypdf is there (the part that fills in forms)")

# The logic (bugos_pdf_edit): turned pages, what may go in a field, the signature, saving.
from pypdf import PdfReader  # noqa: E402
from PySide6.QtPdf import QPdfLinkModel  # noqa: E402

for _draai in (0, 90, 180, 270):
    maak_pdf(TMP / "draai.pdf", [["x"], ["y"]], link_naar=1, rotate=_draai)
    _doc = QPdfDocument()
    _doc.load(str(TMP / "draai.pdf"))
    _lm = QPdfLinkModel()
    _lm.setDocument(_doc)
    _lm.setPage(0)
    _q = _lm.data(_lm.index(0, 0), QPdfLinkModel.Role.Rectangle.value).normalized()
    _box = pe.PageBox.of(PdfReader(str(TMP / "draai.pdf")).pages[0])
    _mijn = _box.rect_to_view([72, 600, 300, 620])
    klopt(all(abs(a - b) < 0.6 for a, b in zip(_mijn, (_q.x(), _q.y(), _q.width(), _q.height())))
          and _box.view_size == (_doc.pagePointSize(0).width(), _doc.pagePointSize(0).height()),
          f"a page turned {_draai}°: positions match what Qt shows ({tuple(round(v) for v in _mijn)})")
    _doc.close()

_f = pe.Field("x", "text", "X", "", max_len=3)
_m = pe.Field("y", "text", "Y", "", multiline=True)
_r = pe.Field("r", "radio", "R", "", widgets=[pe.Widget(0, (0, 0, 1, 1), "A"), pe.Widget(0, (0, 0, 1, 1), "B")])
_c = pe.Field("c", "choice", "C", "", options=[("nl", "Nederland")])
klopt(pe.clean_value(_f, "abcdef") == "abc" and pe.clean_value(_f, "a\nb") == "a b"
      and pe.clean_value(_m, "a\nb") == "a\nb" and pe.clean_value(_r, "B") == "B" and pe.clean_value(_r, "Z") == ""
      and pe.clean_value(_c, "nl") == "nl" and pe.clean_value(_c, "xx") == "" and _c.shown("nl") == "Nederland",
      "what may go in a field: not too long, one line, only known choices")
_s, _ratio = pe.normalize_strokes([[(10, 10), (110, 60)], [(60, 20)]])
klopt(_s == [[(0.0, 0.0), (1.0, 1.0)], [(0.5, 0.2)]] and _ratio == 2.0 and pe.normalize_strokes([]) == ([], 0.0),
      "a drawing becomes lines in a 0..1 box of its own shape")
_mk = pe.Mark(0, "signature", 0, 0, 90, 30)
pe.resize(_mk, 180, 10)
_mt = pe.Mark(0, "text", 0, 0, 50, 10, text="x", size=10)
pe.resize(_mt, 100, 20)
klopt((_mk.w, _mk.h) == (180, 60) and _mt.size == 20.0, "resizing keeps the shape; a text grows its letters")
klopt(pe.edited_name("/a/contract.pdf", True) == "contract (ondertekend).pdf"
      and pe.edited_name("/a/form.PDF") == "form (ingevuld).PDF", "the name of the new PDF")
klopt(len(pe.edited_name("/a/" + "n" * 251 + ".pdf", True)) == 255
      and pe.edited_name("/a/" + "n" * 251 + ".pdf", True).endswith("n (ondertekend).pdf"),
      "B391: the name of the new PDF fits (255 bytes) when the old one has a long name")
_st = pe.SignatureStore(TMP / "sig" / "h.json")
klopt(_st.load() is None and _st.save([[(0, 0), (1, 1)]], 2.5) and _st.load() == ([[(0.0, 0.0), (1.0, 1.0)]], 2.5)
      and (_st.path.stat().st_mode & 0o777) == 0o600, "the signature file: kept, only for you")
_st.path.write_text('{"strokes": "rommel", "ratio": -1}')
klopt(_st.load() is None, "a broken signature file: as if there is none")
_st.forget()
klopt(not _st.path.exists(), "forget the signature")

# Saving: a PDF with a password keeps it; a broken file or a folder you cannot write to gives a clear message.
_uit = TMP / "geheim-getekend.pdf"
pe.save(W, _uit, marks=[pe.Mark(0, "tick", 100, 100, 14, 14)], password="kaas")
_rd = PdfReader(str(_uit))
klopt(_rd.is_encrypted and _rd.decrypt("kaas") != 0 and len(_rd.pages) == 2,
      "a PDF with a password: the new one has the same password")
try:
    pe.save(KAPOT, TMP / "x.pdf", marks=[pe.Mark(0, "tick", 1, 1, 9, 9)])
    _fout = ""
except pe.SaveError as _e:
    _fout = str(_e)
klopt("kapot" in _fout, f"a broken PDF: a clear message ({_fout})")
_dicht = TMP / "dicht"
_dicht.mkdir()
_dicht.chmod(0o500)
try:
    pe.save(A, _dicht / "x.pdf", marks=[pe.Mark(0, "tick", 1, 1, 9, 9)])
    _fout = ""
except pe.SaveError as _e:
    _fout = str(_e)
_dicht.chmod(0o700)
klopt("kon niet bewaard" in _fout or os.geteuid() == 0, f"a folder you may not write in: a clear message ({_fout})")
klopt(not list(TMP.glob("**/.bugos-pdf-*")), "no half-written files left behind")
maak_pdf(TMP / "draaiform.pdf", [["x"]], rotate=90, fields=[{"kind": "text", "name": "n", "rect": (100, 700, 300, 720)}])
_vf = pe.read_fields(TMP / "draaiform.pdf")
pe.save(TMP / "draaiform.pdf", TMP / "draaiform-vast.pdf", values={"n": "Turned text"}, fields=_vf, flatten=True)
_dv = QPdfDocument()
_dv.load(str(TMP / "draaiform-vast.pdf"))
klopt(_vf[0].widgets[0].rotate == 90 and "Turned text" in _dv.getAllText(0).text()
      and pe.read_fields(TMP / "draaiform-vast.pdf") == [], "a turned page: the answer is put on the page too")
_dv.close()
klopt(w.open_pad(str(F)) and w.tabs.count() == 2, "een formulier openen")
bf = w.blad()
klopt(bf.formulier and bf.melding_rand.isVisible() and "Klik op een vak" in bf.melding.tekst.text()
      and bf.melding_knop.text() == "Invullen" and [f.name for f in bf.velden] == ["naam"],
      f"a form: 'Click a box to fill it in' ({bf.melding.tekst.text()!r})")
klopt(not b.melding_rand.isVisible() or "formulier" not in b.melding.tekst.text(), "het boek zelf is geen formulier")

FV = D / "aanvraag.pdf"
VELDEN = [
    {"kind": "text", "name": "name", "rect": (150, 700, 400, 720), "label": "Your name"},
    {"kind": "text", "name": "notes", "rect": (150, 600, 400, 680), "multiline": True},
    {"kind": "text", "name": "address.street", "rect": (150, 570, 400, 590), "value": "Old street 1"},
    {"kind": "check", "name": "agree", "rect": (150, 540, 164, 554), "label": "I agree"},
    {"kind": "choice", "name": "country", "rect": (150, 510, 300, 530), "options": ["Nederland", "België"],
     "value": "Nederland"},
    {"kind": "radio", "name": "size", "options": [("S", (150, 480, 164, 494)), ("M", (180, 480, 194, 494))]},
    {"kind": "signature", "name": "sig", "rect": (150, 400, 350, 450)},
    {"kind": "text", "name": "code", "rect": (72, 700, 200, 720), "page": 1, "max_len": 4},
]
maak_pdf(FV, TEKST[:2], fields=VELDEN)


def punt_op(blad, pagina: int, x_pt: float, y_pt: float) -> QPointF:
    v = blad.beeld.vak(pagina)
    s = v.width() / blad.doc.pagePointSize(pagina).width()
    return QPointF(v.left() + x_pt * s, v.top() + y_pt * s)


def klik(blad, pagina: int, x_pt: float, y_pt: float) -> None:
    vp_ = blad.beeld.viewport()
    muis(vp_, QEvent.Type.MouseButtonPress, punt_op(blad, pagina, x_pt, y_pt))
    muis(vp_, QEvent.Type.MouseButtonRelease, punt_op(blad, pagina, x_pt, y_pt))


def sleep(blad, pagina: int, van: tuple, naar: tuple) -> None:
    vp_ = blad.beeld.viewport()
    muis(vp_, QEvent.Type.MouseButtonPress, punt_op(blad, pagina, *van))
    muis(vp_, QEvent.Type.MouseMove, punt_op(blad, pagina, (van[0] + naar[0]) / 2, (van[1] + naar[1]) / 2))
    muis(vp_, QEvent.Type.MouseMove, punt_op(blad, pagina, *naar))
    muis(vp_, QEvent.Type.MouseButtonRelease, punt_op(blad, pagina, *naar))


klopt(w.open_pad(str(FV)), "a form with all kinds of fields")
bv = w.blad()
bv.zet_zoom_stand("breedte")
QTest.qWait(50)
soorten = {f.name: f.kind for f in bv.velden}
klopt(soorten == {"name": "text", "notes": "text", "address.street": "text", "agree": "check", "country": "choice",
                  "size": "radio", "sig": "signature", "code": "text"}, f"every kind of field found ({soorten})")
plaat = bv.beeld.viewport().grab().toImage()
_c = QColor(plaat.pixelColor(punt_op(bv, 0, 300, 132).toPoint()))
klopt(_c.blue() > _c.red() + 10, f"the fields show light blue on the page (Qt does not draw them itself) ({_c.name()})")
klopt(not w.bewerkbalk.isVisible() and not w.k_bewerk.isChecked(), "not filling in yet: no extra bar")

bv.melding_knop.click()
klopt(bv.bewerken and w.bewerkbalk.isVisible() and w.k_bewerk.isChecked() and not bv.melding_rand.isVisible()
      and bv.zijbalk.isVisible() and bv.zij_stapel.currentWidget() is bv.paginas and bv.formkant.isVisible()
      and bv.paneel.isVisible(),
      "'Fill in': the bar for filling in, the form in the panel on the right, the pages on the left")
klopt("Klik op een vak" in w.bewerkbalk.hint.text() and not bv.formkant.k_opslaan.isEnabled(),
      "the bar says what to do; nothing to save yet")
_open = {f.name for f in bv.open_velden()}
klopt(_open == {"name", "notes", "size", "sig", "code"} and bv.formkant.uitleg.text() == "Nog 5 velden."
      and abs(bv.formkant.voortgang.deel - 2 / 7) < 0.01 and not bv.paneel.stippen["name"].klaar
      and bv.paneel.stippen["address.street"].klaar,
      f"the panel says what is still to do ({sorted(_open)}, {bv.formkant.uitleg.text()!r})")


def panel_says(blad) -> tuple[str, str]:
    """What the panel says above the fields, in Dutch and in English."""
    says = []
    for taal in ("nl", "en"):
        bugos_base.TAAL = taal
        blad.formkant.bij()
        says.append(blad.formkant.uitleg.text())
    bugos_base.TAAL = "nl"
    blad.formkant.bij()
    return tuple(says)


klopt(panel_says(bv) == ("Nog 5 velden.", "5 fields left."), f"B606: the panel counts the fields ({panel_says(bv)})")
klopt(bv._open_paginas == {f.page for f in bv.velden if f.name in _open}, "the pages with something open are known")
eds = bv.paneel.editors
klopt(isinstance(eds["name"], rk.QLineEdit) and isinstance(eds["notes"], rk.QPlainTextEdit)
      and isinstance(eds["agree"], rk.QCheckBox) and isinstance(eds["country"], rk.QComboBox)
      and isinstance(eds["size"], rk.QComboBox) and eds["address.street"].text() == "Old street 1"
      and eds["code"].maxLength() == 4 and eds["country"].currentText() == "Nederland",
      "the side bar: a place to type or choose for each field, with what is already filled in")

klik(bv, 0, 300, 132)
klopt(wacht(lambda: eds["name"].hasFocus()) and bv.veld_focus == "name",
      "click the name field on the page: the cursor goes to it in the side bar")
QTest.keyClicks(eds["name"], "Ada Lovelace")
klopt(bv.waarden.get("name") == "Ada Lovelace" and bv.formkant.k_opslaan.isEnabled() and bv.paneel.stippen["name"].klaar
      and bv.formkant.uitleg.text() == "Nog 4 velden." and w.tabs.is_unsaved(w.tabs.currentIndex()),
      "type: it is filled in, one thing less to do, a red dot on the tab")
QTest.keyClicks(eds["code"], "123456")
klopt(bv.waarden.get("code") == "1234", "a field for 4 characters takes no more")
eds["notes"].setPlainText("Line one\nLine two")
eds["country"].setCurrentIndex(eds["country"].findData("België"))
klopt(bv.waarden.get("notes") == "Line one\nLine two" and bv.waarden.get("country") == "België",
      "more lines, and a choice from a list")
klik(bv, 0, 157, 295)
klopt(bv.waarden.get("agree") is True and eds["agree"].isChecked(), "click the check box on the page: ticked")
klik(bv, 0, 187, 355)
klopt(bv.waarden.get("size") == "M" and eds["size"].currentData() == "M", "click a round button: that choice")
klik(bv, 0, 157, 355)
klopt(bv.waarden.get("size") == "S", "the other round button")
klopt(panel_says(bv) == ("Nog 1 veld.", "1 field left."), f"B606: and has words for one ({panel_says(bv)})")
QTest.keyClick(w, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
klopt(bv.waarden.get("size") == "M" and eds["size"].currentData() == "M", "Ctrl+Z: one step back")
klik(bv, 0, 157, 295)
klik(bv, 0, 157, 295)
klopt(bv.waarden.get("agree") is True, "the box off and on again")
w.bewerkbalk.k_ongedaan.click()
klopt("agree" not in bv.waarden and not eds["agree"].isChecked(), "undo: each click is its own step")
klik(bv, 0, 157, 295)
plaat = bv.beeld.viewport().grab().toImage()
_c = QColor(plaat.pixelColor(punt_op(bv, 0, 157, 296).toPoint()))
klopt(_c.lightness() < 120, f"the tick shows on the page ({_c.name()})")

# The signature: draw it once.
hd = rk.HandtekeningDialoog(w)
vlak = hd.vlak
hd.show()
QTest.qWait(30)
klopt(not hd.k_ok.isEnabled() and hd.onthoud.isChecked(), "signature: 'Use' only once something is drawn")
for _x, _y in ((20, 100), (80, 40), (140, 110), (200, 50), (260, 90)):
    muis(vlak, QEvent.Type.MouseMove if _x > 20 else QEvent.Type.MouseButtonPress, QPointF(_x, _y))
muis(vlak, QEvent.Type.MouseButtonRelease, QPointF(260, 90))
klopt(hd.k_ok.isEnabled() and len(vlak.strokes) == 1 and len(vlak.strokes[0]) == 5, "drawn with the mouse")
_strokes, _ratio = hd.handtekening()
klopt(abs(_ratio - 240 / 70) < 0.01 and _strokes[0][0] == (0.0, 0.8571) and max(x for x, _ in _strokes[0]) == 1.0,
      f"the drawing is kept as lines in a box of its own shape ({_ratio:.2f})")
hd.k_wis.click()
klopt(not vlak.strokes and not hd.k_ok.isEnabled(), "'Start over'")
hd.close()
w.activateWindow()
QTest.qWaitForWindowActive(w)


class NepHandtekening:
    """Draw a signature without a person: the dialog says 'Use' with a zigzag."""
    getoond = 0

    def __init__(self, *_a, **_k):
        self.onthoud = rk.QCheckBox()
        self.onthoud.setChecked(True)

    def exec(self):
        NepHandtekening.getoond += 1
        return rk.QDialog.DialogCode.Accepted

    @staticmethod
    def handtekening():
        return [[(0.0, 1.0), (0.3, 0.0), (0.6, 1.0), (1.0, 0.2)]], 3.0


rk.HandtekeningDialoog = NepHandtekening
klopt(w.handtekening is None and not rk.HANDTEKENING.exists(), "no signature kept yet")
w.bewerkbalk.knoppen["signature"].click()
klopt(NepHandtekening.getoond == 1 and bv.gereedschap == "signature" and w.bewerkbalk.knoppen["signature"].isChecked()
      and "handtekening" in w.bewerkbalk.hint.text() and w.bewerkbalk.k_ander.isVisible(),
      "'Signature': first draw it, then the bar says to click where it goes")
klopt(rk.HANDTEKENING.exists() and (rk.HANDTEKENING.stat().st_mode & 0o777) == 0o600,
      "the signature is kept, only readable by you")
klopt(bv.cursor_bij((0, QPointF(450, 600))) == Qt.CursorShape.CrossCursor, "a cross to show where it goes")
klik(bv, 0, 450, 600)
sig = bv.marks[-1] if bv.marks else None
klopt(sig is not None and sig.kind == "signature" and abs(sig.x + sig.w / 2 - 450) < 0.5
      and abs(sig.h - 42) < 0.5 and bv.gereedschap is None and bv.gekozen_mark is sig,
      "click: the signature is there, chosen, and the tool is put away")
_oud = (sig.x, sig.y)
sleep(bv, 0, (450, 600), (430, 650))
klopt(abs(sig.x - (_oud[0] - 20)) < 0.5 and abs(sig.y - (_oud[1] + 50)) < 0.5, "drag it somewhere else")
QTest.keyClick(w, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
sig = bv.marks[-1]
klopt(abs(sig.x - _oud[0]) < 0.5 and abs(sig.y - _oud[1]) < 0.5, "undo: back where it was")
bv.gekozen_mark = sig
_w0 = sig.w
sleep(bv, 0, (sig.x + sig.w, sig.y + sig.h), (sig.x + sig.w * 1.5, sig.y + sig.h))
klopt(abs(sig.w - _w0 * 1.5) < 1 and abs(sig.w / sig.h - 3.0) < 0.01, "drag the corner: bigger, same shape")
klik(bv, 0, 250, 417)
klopt(len([m for m in bv.marks if m.kind == "signature"]) == 2 and abs(bv.marks[-1].y + bv.marks[-1].h / 2 - 417) < 1,
      "click the signature field: your signature fits in it")
QTest.keyClick(bv.beeld, Qt.Key.Key_Delete)
klopt(len([m for m in bv.marks if m.kind == "signature"]) == 1, "Delete: the chosen one is gone")

# Text, a note, ticks, highlighting.
antwoorden[:] = ["Paid on 7 December"]
w.bewerkbalk.knoppen["text"].click()
klik(bv, 0, 420, 760)
tm = bv.marks[-1]
klopt(tm.kind == "text" and tm.text == "Paid on 7 December" and tm.w > 60 and bv.gereedschap is None,
      f"text: typed, and placed where you clicked ({tm.w:.0f}×{tm.h:.0f})")
antwoorden[:] = ["Paid on 8 December"]
muis(bv.beeld.viewport(), QEvent.Type.MouseButtonDblClick, punt_op(bv, 0, tm.x + 5, tm.y + 5))
klopt(tm.text == "Paid on 8 December", "double-click the text: change it")
antwoorden[:] = ["Please check the address once more before Friday."]
w.kies_gereedschap("note")
klik(bv, 0, 380, 120)
nm = bv.marks[-1]
klopt(nm.kind == "note" and nm.w == pe.NOTE_WIDTH and nm.h > 30, "a note: a yellow card that fits its text")
antwoorden[:] = [None]
n_voor = len(bv.marks)
w.kies_gereedschap("text")
klik(bv, 0, 420, 700)
klopt(len(bv.marks) == n_voor, "text: 'Cancel' adds nothing")
w.kies_gereedschap("tick")
klik(bv, 0, 480, 300)
klik(bv, 0, 480, 330)
klopt([m.kind for m in bv.marks[-2:]] == ["tick", "tick"] and bv.gereedschap == "tick",
      "ticks: the tool stays, for a row of them")
QTest.keyClick(w, Qt.Key.Key_Escape)
klopt(bv.gereedschap is None and bv.bewerken, "Esc: the tool is put away (still filling in)")
w.kies_gereedschap("highlight")
sleep(bv, 0, (70, 86), (180, 86))
klopt(bv.marks[-1].kind == "highlight" and bv.beeld.gekozen is None and bv.marks[-1].w > 60,
      "highlight: drag over a line of text")
klopt(len(bv.stappen) > 5 and w.bewerkbalk.k_ongedaan.isEnabled(), "every step can be undone")

# Save: a new PDF next to the original.
gevraagd: list[str] = []


class NepOpslaan:
    plat = False
    signed: list[bool] = []

    def __init__(self, _ouder, vast, signed=False):
        gevraagd.append(f"vast={vast}")
        NepOpslaan.signed.append(signed)

    def exec(self):
        return rk.QDialog.DialogCode.Accepted

    def plat(self):  # noqa: F811
        return NepOpslaan.keuze


NepOpslaan.keuze = False
EchtOpslaan = rk.OpslaanDialoog
rk.OpslaanDialoog = NepOpslaan
bewaar_als: list[str] = []


class NepBewaarDialoog:
    """Stands in for the BugOS file chooser (bugos_kiezer.bewaar_als and kies_bestanden)."""
    antwoord = ""

    @staticmethod
    def bewaar_als(_ouder, _titel, voorstel, _filter="", **_k):
        bewaar_als.append(voorstel)
        return NepBewaarDialoog.antwoord or voorstel

    @staticmethod
    def kies_bestanden(*_a, **_k):
        return []


import bugos_kiezer  # noqa: E402

bugos_kiezer.bewaar_als = NepBewaarDialoog.bewaar_als
bugos_kiezer.kies_bestanden = NepBewaarDialoog.kies_bestanden
n_tabs = w.tabs.count()
bv.formkant.k_opslaan.click()
UIT = D / "aanvraag (ondertekend).pdf"
klopt(gevraagd == ["vast=True"] and bewaar_als == [str(UIT)],
      f"save: keep it fillable or flatten (flatten chosen, it is signed); the name says 'signed' ({bewaar_als})")
klopt(UIT.exists() and w.tabs.count() == n_tabs + 1 and w.blad().pad == UIT and not bv.bewerken and not bv.veranderd
      and "Bewaard als" in w.banner.tekst.text(), "saved: the new PDF opens in a tab; the original is untouched")
bu = w.blad()
terug = {f.name: f.value for f in bu.velden}
klopt(terug["name"] == "Ada Lovelace" and terug["agree"] is True and terug["size"] == "M"
      and terug["country"] == "België" and terug["notes"] == "Line one\nLine two" and terug["code"] == "1234"
      and terug["address.street"] == "Old street 1", f"the answers are in the new PDF ({terug})")
klopt({f.name: f.value for f in pe.read_fields(FV)}["name"] == "", "the original form is still empty")
_tekst = bu.doc.getAllText(0).text()
klopt("Paid on 8 December" in _tekst and "Please check the address" in _tekst,
      "the text and the note are part of the page (you can even select and find them)")
_beeld = bu.doc.render(0, bu.doc.pagePointSize(0).toSize())
_inkt = [QColor(_beeld.pixelColor(x, y)) for x in range(int(sig.x), int(sig.x + sig.w)) for y in range(int(sig.y),
                                                                                                         int(sig.y + sig.h))]
klopt(any(c.blue() > c.red() + 20 and c.lightness() < 120 for c in _inkt), "the signature is on the page, in dark ink")

# Flatten: the answers become part of the page.
w.start_bewerken(bu)
klopt(bu.bewerken and bu.paneel.editors["name"].text() == "Ada Lovelace", "the saved PDF can be filled in again")
QTest.keyClicks(bu.paneel.editors["name"], " Byron")
NepOpslaan.keuze = True
VAST = D / "vast.pdf"
NepBewaarDialoog.antwoord = str(D / "vast")
klopt(w.bewaar_bewerkingen(bu) and VAST.exists(), "save as 'vast': .pdf is added to the name")
bvast = w.blad()
klopt(bvast.pad == VAST and not bvast.formulier and bvast.velden == [] and "Ada Lovelace Byron" in bvast.doc.getAllText(0).text(),
      "flattened: no form any more, the answers are text on the page")
klopt(not bvast.melding_rand.isVisible() or "formulier" not in bvast.melding.tekst.text(), "and no 'this is a form'")

# Save over the original itself.
w.tabs.setCurrentIndex(w.bladen().index(bu))
w.start_bewerken(bu)
bu.paneel.editors["code"].selectAll()
QTest.keyClicks(bu.paneel.editors["code"], "5678")
NepOpslaan.keuze = False
NepBewaarDialoog.antwoord = str(UIT)
w.banner.zet("", "info")
klopt(w.bewaar_bewerkingen(bu) and w.blad() is bu and not bu.bewerken
      and {f.name: f.value for f in bu.velden}["code"] == "5678", "save over the same file: reloaded with the answers")
QTest.qWait(900)
klopt("opnieuw geladen" not in w.banner.tekst.text(), "without 'changed outside and reloaded'")

# Stop with unsaved changes: asked first.
gevraagd_ja: list[str] = []
rk.vraag_ja = lambda _o, titel, *_a, **_k: gevraagd_ja.append(titel) or ja_antwoord
w.start_bewerken(bu)
QTest.keyClicks(bu.paneel.editors["name"], "!")
ja_antwoord = False
w.k_bewerk.trigger()
klopt(gevraagd_ja == ["Wijzigingen weggooien?"] and bu.bewerken and bu.veranderd, "stop: asked first; 'Back' keeps it")
ja_antwoord = True
w.k_bewerk.trigger()
klopt(not bu.bewerken and not bu.veranderd and not w.bewerkbalk.isVisible(), "'Discard': back to reading")
w.start_bewerken(bu)
w.stop_bewerken(bu)
klopt(len(gevraagd_ja) == 2, "nothing changed: no question")

# The signature is remembered (next time no drawing).
w3 = rk.PdfLezer([str(FV)])
klopt(w3.handtekening is not None and w3.handtekening[1] == 3.0, "next time: the signature is still there")
w3.close()
w3.deleteLater()
for _b in [x for x in w.bladen() if x not in (b, bf)]:
    w.sluit_blad(_b)
w.tabs.setCurrentIndex(w.bladen().index(bf))

# Tabbladen.
QTest.keyClick(w, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
klopt(w.blad() is b and w.windowTitle().startswith("boek.pdf"), "Ctrl+Tab: het volgende tabblad")
w.tweede_start([str(F)])
klopt(w.blad() is bf, "nog eens geopend (dubbelklik in Bestanden): naar dat tabblad")
w.tweede_start([str(L)])
klopt(w.tabs.count() == 3 and w.blad().pad == L, "een nieuwe PDF erbij: een nieuw tabblad")

# Eigenschappen.
w.tabs.setCurrentIndex(0)
w.eigenschappen()
_teksten = [x.text() for x in w._eigenschappen.findChildren(QLabel)]
klopt("Proefboek" in _teksten and "A4, staand" in _teksten and "5" in _teksten and "1.4" in _teksten,
      f"eigenschappen: titel, papier, pagina's, versie ({_teksten[:12]})")
w._eigenschappen.close()
w.activateWindow()   # (zonder echt scherm wordt het venster niet vanzelf weer actief)
QTest.qWait(30)

# Afdrukken (naar een PDF-bestand, zonder printer).
from PySide6.QtPrintSupport import QPrinter  # noqa: E402

pr = QPrinter(QPrinter.PrinterMode.HighResolution)
pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
pr.setOutputFileName(str(TMP / "afdruk.pdf"))
pr.setResolution(150)
klopt(w.druk_af(b, pr), "afdrukken")
_af = QPdfDocument()
_af.load(str(TMP / "afdruk.pdf"))
klopt(_af.pageCount() == 5, f"alle 5 pagina's afgedrukt ({_af.pageCount()})")
pr.setPrintRange(QPrinter.PrintRange.PageRange)
pr.setFromTo(2, 3)
klopt(w.welke_paginas(b, pr) == [1, 2], "alleen pagina 2 tot en met 3")
pr.setPrintRange(QPrinter.PrintRange.CurrentPage)
klopt(w.welke_paginas(b, pr) == [b.pagina()], "alleen deze pagina")
klopt(w.druk_af(b, pr, [0, 4, 9], klaar=False), "print given pages (from the BugOS Print window)")
_af.load(str(TMP / "afdruk.pdf"))
klopt(_af.pageCount() == 2, f"only pages 1 and 5; a page that does not exist is skipped ({_af.pageCount()})")

# The BugOS Print window (here a stand-in that picks this page, saved as a PDF).
import bugos_print as bp  # noqa: E402
import bugos_print_dialog as bpd  # noqa: E402

_gevraagd: list[dict] = []


class _StandIn:
    def __init__(self, request, parent=None):
        _gevraagd.append(request)

    def exec(self) -> bool:
        return True

    def choice(self) -> bp.Choice:
        return bp.Choice(result="pdf", pdf_path=str(TMP / "bewaard.pdf"), pages="current")


bpd.PrintDialog = _StandIn
w.afdrukken()
_af.load(str(TMP / "bewaard.pdf"))
klopt(_gevraagd and _gevraagd[-1]["page_count"] == 5 and _gevraagd[-1]["current"]
      and _gevraagd[-1]["current_page"] == b.pagina() and _af.pageCount() == 1,
      f"print: the BugOS window with 5 pages and 'this page'; saved as a PDF ({_gevraagd[-1] if _gevraagd else None})")

# De zijbalk uit (onthouden).
w.zet_zijbalk(False)
klopt(not b.zijbalk.isVisible() and not rk.lees_instellingen()["zijbalk"] and not w.k_zijbalk.isChecked(),
      "de zijbalk uit (onthouden)")
w.zet_zijbalk(True)
b.beeld.ga_naar(3)
wacht(lambda: b.pagina() == 3)
QTest.qWait(50)
_voor = b.beeld.vak(3).top()
w.zet_zijbalk(False)
QTest.qWait(50)
klopt(b.pagina() == 3 and abs(b.beeld.vak(3).top() - _voor) <= 3,
      f"zijbalk uit: de pagina's worden breder, maar je blijft waar je was ({b.pagina()}, {_voor} -> {b.beeld.vak(3).top()})")
w.resize(900, 700)
QTest.qWait(50)
klopt(b.pagina() == 3, "het venster kleiner: ook")
w.resize(1100, 800)
w.zet_zijbalk(True)
QTest.qWait(50)

# Volledig scherm.
QTest.keyClick(w, Qt.Key.Key_F11)
klopt(wacht(lambda: w.isFullScreen()) and not w.balk.isVisible() and not b.zijbalk.isVisible(),
      "F11: alleen de pagina's")
QTest.keyClick(w, Qt.Key.Key_Escape)
klopt(wacht(lambda: not w.isFullScreen()) and w.balk.isVisible() and b.zijbalk.isVisible(), "Esc: weer terug")

# Van buiten veranderd (opnieuw gedownload): opnieuw laden, op dezelfde pagina.
b.beeld.ga_naar(2)
wacht(lambda: b.pagina() == 2)
maak_pdf(A, TEKST + TEKST[:2], titel="Proefboek 2", hoofdstukken=[("Begin", 0)])
klopt(wacht(lambda: b.doc.pageCount() == 7, 5000) and "opnieuw geladen" in w.banner.tekst.text(),
      f"van buiten veranderd: opnieuw geladen ({b.doc.pageCount()})")
klopt(wacht(lambda: b.pagina() == 2) and w.aantal.text() == "/ 7", f"op dezelfde pagina ({b.pagina()}, {w.aantal.text()})")

# Verder lezen waar je was.
w.zet_zoom(1.25)
b.beeld.ga_naar(5)
wacht(lambda: b.pagina() == 5)
w.close()
w2 = rk.PdfLezer([str(A)])
w2.resize(1100, 800)
w2.show()
b2 = w2.blad()
klopt(wacht(lambda: b2.pagina() == 5) and abs(b2.beeld.zoomFactor() - 1.25) < 0.001,
      f"opnieuw open: dezelfde pagina en zoom ({b2.pagina()}, {b2.beeld.zoomFactor()})")
klopt(b2.melding_rand.isVisible() and "pagina 6" in b2.melding.tekst.text() and b2.melding_knop.text() == "Naar het begin",
      "met 'Verder waar je was: pagina 6'")
b2.melding_knop.click()
klopt(wacht(lambda: b2.pagina() == 0) and not b2.melding_rand.isVisible(), "'Naar het begin'")

# Sluiten: terug naar het begin, met de PDF's van laatst.
QTest.keyClick(w2, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
klopt(w2.tabs.count() == 0 and w2.stapel.currentWidget() is w2.leeg and not w2.recent_kop.isHidden()
      and w2.recent_lijst.count() >= 2, "laatste tabblad dicht: 'PDF openen', en onlangs geopend")
_knop = w2.recent_lijst.itemAt(0).widget()
klopt(_knop.text() in ("boek.pdf", "liggend.pdf", "formulier.pdf"), f"de nieuwste bovenaan ({_knop.text()})")
_knop.click()
klopt(w2.tabs.count() == 1, "klik: weer open")
rk.PLEKKEN.write_text("{}")                 # Clear recent files in Settings (B299)
w2.blad().zet_melding("")
KDEGLOBALS.write_text("[RecentDocuments]\nUseRecent=false\n")
QTest.keyClick(w2, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
klopt(w2.stapel.currentWidget() is w2.leeg and w2.recent_kop.isHidden() and w2.recent_lijst.count() == 0,
      f"B299 remembering is off: the first screen lists no files ({w2.recent_lijst.count()})")
KDEGLOBALS.unlink()
# B393: an & in a name is an & on a button too, and in the label of a box of a form (Qt takes a single one as 'the next letter
# is the Alt key', there because the label belongs to the box).
RD = D / "R&D.pdf"
maak_pdf(RD, [["x"]], fields=[{"kind": "text", "name": "who", "rect": (150, 700, 400, 720), "label": "Name & address"}])
klopt(w2.open_pad(str(RD)), "B393: a form called 'R&D.pdf'")
w2.blad().melding_knop.click()
_names_393 = [QAction(x.text()).iconText() for x in w2.blad().paneel.findChildren(QLabel) if x.buddy() is not None]
klopt(_names_393 == ["Name & address"], f"B393: the panel shows the name of a box with its & ({_names_393})")
QTest.keyClick(w2, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
w2._vul_recent()
_recent_393 = [QAction(w2.recent_lijst.itemAt(i).widget().text()).iconText() for i in range(w2.recent_lijst.count())]
klopt("R&D.pdf" in _recent_393, f"B393: the recent files on the start page show it with its & ({_recent_393})")
w2.close()

# ------------------------------------------------------------------------------------------------ filling in, and the file on the disk
# B484, B535: what you fill in stays yours, whatever happens to the file in the meantime.
wf = rk.PdfLezer([])
wf.resize(1100, 800)
wf.show()
NepOpslaan.keuze = False
LONG = [[f"Pagina {i + 1}"] + [f"Regel {i * j} van de voorwaarden." for j in range(2500)] for i in range(6)]
TAX = D / "belasting.pdf"


def fill_in(path: Path, name: str, pages=None):
    """Open a form, start filling it in, and type a name."""
    if pages is not None:
        maak_pdf(path, pages, fields=VELDEN)
    wf.open_pad(str(path))
    blad = wf.blad()
    wf.start_bewerken(blad)
    blad.paneel.editors["name"].setFocus()
    QTest.keyClicks(blad.paneel.editors["name"], name)
    return blad


def answers(path: Path) -> dict:
    return {f.name: f.value for f in pe.read_fields(path)}


bt = fill_in(TAX, "Ada", LONG)
bt._voeg_toe(pe.Mark(0, "text", 100, 300, 200, 20, text="Akkoord"))
wf.banner.zet("", "info")
os.utime(TAX)
QTest.qWait(900)
klopt(bt.waarden == {"name": "Ada"} and len(bt.marks) == 1 and bt.stappen and bt.bewerken
      and bt.paneel.editors["name"].text() == "Ada" and not bt.melding_rand.isVisible() and not wf.banner.tekst.text(),
      f"B484: another program only touches the file: what you filled in stays, and no message ({bt.waarden}, "
      f"{len(bt.marks)}, {wf.banner.tekst.text()!r})")
bt.beeld.ga_naar(3)
wacht(lambda: bt.pagina() == 3)
_zoom, _page = bt.beeld.zoomFactor(), bt.pagina()
maak_pdf(TAX, [["Iets anders"]] * 3)          # written over in place, as cp does
klopt(wacht(lambda: bt.melding_rand.isVisible()) and bt.waarden == {"name": "Ada"} and len(bt.marks) == 1
      and "veranderd" in bt.melding.tekst.text() and bt.melding_knop.text() == "Opnieuw laden",
      f"B484: other contents while you fill in: your answers stay, and the PDF says so with 'Reload' ({bt.waarden}, "
      f"{bt.melding.tekst.text()!r}, {bt.melding_knop.text()!r})")
QTest.qWait(100)
klopt(bt.doc.pageCount() == 6 and "Pagina 5" in bt.doc.getAllText(4).text()
      and (bt.beeld.zoomFactor(), bt.pagina()) == (_zoom, _page) and _page == 3,
      f"B484: the pages stay those of the PDF that you are filling in ({bt.doc.pageCount()}, "
      f"{bt.doc.getAllText(4).text()[:12]!r}, page {bt.pagina()})")
NepBewaarDialoog.antwoord = str(D / "belasting-klaar.pdf")
klopt(wf.bewaar_bewerkingen(bt) and answers(D / "belasting-klaar.pdf").get("name") == "Ada"
      and len(PdfReader(str(D / "belasting-klaar.pdf")).pages) == 6,
      f"B484: saving gives the PDF that you filled in, with the answers ({wf.banner.tekst.text()!r})")
klopt(wacht(lambda: bt.doc.pageCount() == 3) and not bt.melding_rand.isVisible() and not bt.veranderd,
      f"B484: once your answers are saved, the first PDF shows what is on the disk now ({bt.doc.pageCount()})")

bt = fill_in(D / "belasting2.pdf", "Ada", LONG)
maak_pdf(D / "belasting2.pdf", TEKST[:3], fields=VELDEN)
wacht(lambda: bt.melding_rand.isVisible())
gevraagd_ja.clear()
ja_antwoord = False
bt.melding_knop.click()
klopt(gevraagd_ja == ["Wijzigingen weggooien?"] and bt.waarden == {"name": "Ada"} and bt.doc.pageCount() == 6,
      f"B484: 'Reload' asks before it throws your answers away ({gevraagd_ja}, {bt.waarden})")
ja_antwoord = True
bt.melding_knop.click()
klopt(bt.waarden == {} and bt.doc.pageCount() == 3 and not bt.melding_rand.isVisible() and bt.bewerken,
      f"B484: 'Discard': the PDF as it is now, still ready to fill in ({bt.waarden}, {bt.doc.pageCount()})")

bt = fill_in(D / "belasting3.pdf", "Ada", LONG)
bt.beeld.ga_naar(3)
(D / "belasting3.pdf").write_bytes(b"%PDF-1.4\nhalf a file")
wacht(lambda: bt.melding_rand.isVisible())
bt.melding_knop.click()
klopt("kapot" in wf.banner.tekst.text() and bt.waarden == {"name": "Ada"} and bt.melding_rand.isVisible()
      and "Pagina 5" in bt.doc.getAllText(4).text() and wacht(lambda: bt.pagina() == 3),
      f"B484: 'Reload' finds a file that cannot be opened: the pages and your answers are still there ({bt.waarden}, "
      f"{bt.doc.pageCount()}, {wf.banner.tekst.text()!r})")

wf.open_pad(str(L))
wf.zoek_open()
wf.zoekbalk.veld.setText("Lorem")
wacht(lambda: "van" in wf.zoekbalk.teller.text())
_found = wf.zoekbalk.teller.text()
wf.banner.zet("", "info")
L.chmod(0o600)
QTest.qWait(900)
klopt("van" in _found and wf.zoekbalk.teller.text() == _found and wf.blad().zoek_model.searchString() == "Lorem"
      and not wf.banner.tekst.text(),
      f"B484: only the rights of the file changed: nothing is loaded again ({_found}, {wf.zoekbalk.teller.text()}, "
      f"{wf.banner.tekst.text()!r})")
wf.zoek_dicht()

bt = fill_in(D / "tab1.pdf", "Ada", TEKST[:2])
bo = fill_in(D / "tab2.pdf", "Grace", TEKST[:3])
NepBewaarDialoog.antwoord = str(D / "tab1.pdf")
wf.bewaar_bewerkingen(bo)
klopt(bt.waarden == {"name": "Ada"} and bt.melding_rand.isVisible() and bt.melding_knop.text() == "Opnieuw laden"
      and answers(D / "tab1.pdf").get("name") == "Grace",
      f"B484: saving another tab over a PDF that you are filling in: those answers stay too ({bt.waarden})")

for _memory in (True, False):                 # False: a big PDF, that is not read into the memory
    _kept = pe.Source.IN_MEMORY
    pe.Source.IN_MEMORY = _kept if _memory else 100
    _from = D / f"verplaatst{_memory}.pdf"
    maak_pdf(_from, TEKST[:2], fields=VELDEN)
    wf.open_pad(str(_from))
    if not _memory:
        _from.rename(D / "eerder.pdf")        # already moved before you start filling in
    bt = wf.blad()
    wf.start_bewerken(bt)
    bt.zet_waarde(bt.velden[0], "Ada")
    if _memory:
        _from.rename(D / "weg.pdf")
        (D / "weg.pdf").unlink()
    QTest.qWait(700)
    _held = bt.bron.in_memory()
    _to = D / f"bewaard{_memory}.pdf"
    NepBewaarDialoog.antwoord = str(_to)
    klopt(wf.bewaar_bewerkingen(bt) and _to.exists() and answers(_to).get("name") == "Ada"
          and _held is _memory and not bt.bron.in_memory(),
          f"B535: the file is moved or gone while you fill it in: the answers can still be saved ({'small' if _memory else 'big'}, "
          f"{wf.banner.tekst.text()!r})")
    pe.Source.IN_MEMORY = _kept
for _b in list(wf.bladen()):
    _b.wis_bewerkingen()
    wf.sluit_blad(_b)

# B485: what somebody else put on the pages (a stamp, pen strokes, a highlight, a note) is there too: on the screen, in the list of
# pages and on paper. (Qt's view leaves it out.)
SHARED = D / "contract.pdf"
RED, BLUE, GREEN = (0.9, 0.05, 0.1), (0.05, 0.1, 0.9), (0.1, 0.8, 0.2)
maak_pdf(SHARED, [["Contract"], ["Bijlage"], ["Handtekening"]], fields=[VELDEN[0]], notes=[
    {"kind": "Stamp", "rect": (100, 500, 300, 600), "rgb": RED, "text": "Akkoord"},
    {"kind": "Ink", "rect": (100, 300, 300, 400), "rgb": BLUE},
    {"kind": "Text", "rect": (400, 300, 440, 340), "rgb": GREEN, "text": "Graag <b>vóór</b> vrijdag\nterugsturen"},
    {"kind": "Highlight", "page": 2, "rect": (100, 500, 300, 600), "rgb": RED}])


def is_colour(c: QColor, rgb: tuple) -> bool:
    return all(abs(a - b * 255) < 30 for a, b in zip((c.red(), c.green(), c.blue()), rgb))


def on_screen(blad, pagina: int, x: float, y: float) -> QColor:
    return QColor(blad.beeld.viewport().grab().toImage().pixelColor(punt_op(blad, pagina, x, y).toPoint()))


klopt(wf.open_pad(str(SHARED)), "B485: a PDF with things from others on it")
bs = wf.blad()
wf.zet_zoom("pagina")
klopt(wacht(lambda: is_colour(on_screen(bs, 0, 200, 292), RED)) and is_colour(on_screen(bs, 0, 200, 492), BLUE),
      f"B485: the stamp and the pen strokes are on the page ({on_screen(bs, 0, 200, 292).name()}, "
      f"{on_screen(bs, 0, 200, 492).name()})")
_c = on_screen(bs, 0, 300, 132)
klopt(_c.blue() > _c.red() + 10 and _c.lightness() > 200, f"B485: the box to fill in is as it was ({_c.name()})")
for _step in range(3):
    wf.zoom_stap(True)
klopt(wacht(lambda: is_colour(on_screen(bs, 0, 200, 292), RED)), "B485: and after a few zoom steps")
wf.zet_zoom("pagina")
QTest.qWait(100)
bs.beeld.ga_naar(2)
wacht(lambda: bs.pagina() == 2)
klopt(wacht(lambda: is_colour(on_screen(bs, 2, 200, 292), RED)), "B485: the highlight on page 3")
bs.beeld.ga_naar(0)
wacht(lambda: bs.pagina() == 0)
wacht(lambda: 0 in bs._duim_basis)
_small, _where = bs._duim_basis[0]
_s = _where.width() / 595 * _small.devicePixelRatio()
_c = QColor(_small.toImage().pixelColor(round(_where.left() * _small.devicePixelRatio() + 200 * _s),
                                        round(_where.top() * _small.devicePixelRatio() + 292 * _s)))
klopt(is_colour(_c, RED), f"B485: the stamp is in the small picture of the page ({_c.name()})")
pr = QPrinter(QPrinter.PrinterMode.HighResolution)
pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
pr.setOutputFileName(str(TMP / "contract-print.pdf"))
klopt(wf.druk_af(bs, pr, [0]), "B485: print it")
_af.load(str(TMP / "contract-print.pdf"))
_paper = _af.render(0, _af.pagePointSize(0).toSize())
_c = [QColor(_paper.pixelColor(round(200 / 595 * _paper.width()), round(y / 842 * _paper.height()))) for y in (292, 492)]
klopt(is_colour(_c[0], RED) and is_colour(_c[1], BLUE), f"B485: they are on the paper ({[x.name() for x in _c]})")
muis(bs.beeld.viewport(), QEvent.Type.MouseMove, punt_op(bs, 0, 420, 520), Qt.MouseButton.NoButton)
_tip = bs.beeld.viewport().toolTip()
klopt("Graag &lt;b&gt;vóór&lt;/b&gt; vrijdag<br>terugsturen" in _tip,
      f"B485: point at a note: what it says, and never as markup ({_tip!r})")
muis(bs.beeld.viewport(), QEvent.Type.MouseMove, punt_op(bs, 0, 420, 600), Qt.MouseButton.NoButton)
klopt(bs.beeld.viewport().toolTip() == "", "B485: and next to it nothing")

# A PDF without such things is drawn once per page, as before: it does not get slower.
wf.open_pad(str(D / "tab1.pdf"))
_times: list[bool] = []
_drawer = wf.blad().beeld.findChild(rk.QPdfPageRenderer)
_drawer.pageRendered.connect(lambda _p, _s, _i, o, _n: _times.append(bool(o.renderFlags())))
wf.zet_zoom(0.9)
wacht(lambda: bool(_times))
QTest.qWait(300)
klopt(_times and not any(_times), f"B485: a PDF without them is not drawn a second time ({_times})")
for _b in list(wf.bladen()):
    wf.sluit_blad(_b)

# B486: a PDF that is digitally signed. What the signature looks like is on the page, nobody is asked to sign there again, and saving
# says that the signature does not hold for the new PDF.
SIGNED = {"kind": "signature", "name": "seller", "rect": (100, 300, 300, 400), "signed": (BLUE, RED)}
S1, S2 = D / "getekend.pdf", D / "getekend2.pdf"
maak_pdf(S1, TEKST[:1], fields=[SIGNED])
maak_pdf(S2, TEKST[:1], fields=[SIGNED, VELDEN[0], VELDEN[6]])


def halves(img, x0: float, x1: float, y: float, w_pt: float = 595, h_pt: float = 842) -> tuple[bool, bool]:
    """Is it blue at x0 and red at x1 (in page points)?"""
    c = [QColor(img.pixelColor(round(x / w_pt * img.width()), round(y / h_pt * img.height()))) for x in (x0, x1)]
    return is_colour(c[0], BLUE), is_colour(c[1], RED)


_f1, _f2 = pe.read_fields(S1), pe.read_fields(S2)
klopt([(f.name, f.signed) for f in _f1] == [("seller", True)]
      and {f.name: f.signed for f in _f2} == {"seller": True, "name": False, "sig": False},
      f"B486: a signature field with a signature in it is known as signed ({[(f.name, f.signed) for f in _f2]})")
_empty = TMP / "null.pdf"
maak_pdf(_empty, [["x"]], fields=[dict(VELDEN[6], extra="/V null"), dict(VELDEN[0], extra="/V null")])
klopt([(f.name, f.signed, f.value) for f in pe.read_fields(_empty)] == [("name", False, ""), ("sig", False, "")],
      f"B486: a value of 'null' is an empty box, and no signature ({[(f.name, f.signed, f.value) for f in pe.read_fields(_empty)]})")
wf.open_pad(str(S1))
bs = wf.blad()
wf.zet_zoom("pagina")
klopt(wacht(lambda: is_colour(on_screen(bs, 0, 150, 492), BLUE)) and is_colour(on_screen(bs, 0, 250, 492), RED),
      f"B486: the signature is on the page ({on_screen(bs, 0, 150, 492).name()}, {on_screen(bs, 0, 250, 492).name()})")
klopt(not bs.formulier and bs.velden == [] and not bs.melding_rand.isVisible(),
      f"B486: only signed, nothing to fill in: it is not called a form ({bs.melding.tekst.text()!r})")
_small, _where = bs._duim_basis[0] if wacht(lambda: 0 in bs._duim_basis) else (None, None)
_img = _small.copy(round(_where.left() * _small.devicePixelRatio()), round(_where.top() * _small.devicePixelRatio()),
                   round(_where.width() * _small.devicePixelRatio()),
                   round(_where.height() * _small.devicePixelRatio())).toImage()
klopt(halves(_img, 150, 250, 492) == (True, True), "B486: and in the small picture of the page")
pr = QPrinter(QPrinter.PrinterMode.HighResolution)
pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
pr.setOutputFileName(str(TMP / "signed-print.pdf"))
wf.druk_af(bs, pr, [0])
_af.load(str(TMP / "signed-print.pdf"))
klopt(halves(_af.render(0, _af.pagePointSize(0).toSize()), 150, 250, 492) == (True, True), "B486: and on paper")
wf.start_bewerken(bs)
klik(bs, 0, 200, 492)
klopt(not bs.marks and bs.open_velden() == [], f"B486: clicking it does not put your signature over it ({bs.marks})")
bs._voeg_toe(pe.Mark(0, "note", 320, 100, 170, 40, text="Ontvangen"))
_asked: list[str] = []
rk.vraag_ja = lambda _o, titel, uitleg="", *_a, **_k: _asked.append(uitleg) or ja_antwoord
NepBewaarDialoog.antwoord = str(D / "getekend-kopie.pdf")
ja_antwoord = False
klopt(not wf.bewaar_bewerkingen(bs) and not (D / "getekend-kopie.pdf").exists() and len(_asked) == 1
      and "niet meer geldig" in _asked[0] and bs.veranderd,
      f"B486: saving says that the digital signature will not be valid any more; 'Cancel' saves nothing ({_asked})")
ja_antwoord = True
klopt(wf.bewaar_bewerkingen(bs) and (D / "getekend-kopie.pdf").exists(), "B486: or save it all the same")
wf.open_pad(str(S2))
bs = wf.blad()
wf.start_bewerken(bs)
klopt({f.name for f in bs.open_velden()} == {"name", "sig"} and set(bs.paneel.editors) == {"name", "sig"}
      and bs.formkant.uitleg.text() == "Nog 2 velden.",
      f"B486: with other fields: the signed one is not something to do ({sorted(bs.paneel.editors)}, "
      f"{bs.formkant.uitleg.text()!r})")
bs.zet_waarde(bs.velden[0], "Ada")
_asked.clear()
NepOpslaan.signed.clear()
NepOpslaan.keuze = True
NepBewaarDialoog.antwoord = str(D / "getekend2-vast.pdf")
klopt(wf.bewaar_bewerkingen(bs) and NepOpslaan.signed == [True] and not _asked,
      f"B486: with a form, the question how to save it says so ({NepOpslaan.signed})")
NepOpslaan.keuze = False
_af.load(str(D / "getekend2-vast.pdf"))
klopt(halves(_af.render(0, _af.pagePointSize(0).toSize()), 150, 250, 492) == (True, True),
      "B486: 'Flatten': what the signature looks like stays on the page")
for _signed in (True, False):
    _dialog = EchtOpslaan(wf, False, signed=_signed)
    _says = [x.text() for x in _dialog.findChildren(QLabel) if "geldig" in x.text()]
    klopt(len(_says) == int(_signed), f"B486: the question how to save it, signed or not ({_says})")
    _dialog.close()
for _turn in (90, 180, 270):
    maak_pdf(TMP / "turned-signed.pdf", [["x"]], rotate=_turn, fields=[SIGNED])
    _box = pe.PageBox.of(PdfReader(str(TMP / "turned-signed.pdf")).pages[0])
    pe.save(TMP / "turned-signed.pdf", TMP / "turned-flat.pdf", fields=pe.read_fields(TMP / "turned-signed.pdf"), flatten=True)
    _af.load(str(TMP / "turned-flat.pdf"))
    _img = _af.render(0, _af.pagePointSize(0).toSize())
    _c = []
    for _rect in ([100, 300, 200, 400], [200, 300, 300, 400]):
        _x, _y, _w, _h = _box.rect_to_view(_rect)
        _c.append(QColor(_img.pixelColor(round(_x + _w / 2), round(_y + _h / 2))))
    klopt(is_colour(_c[0], BLUE) and is_colour(_c[1], RED),
          f"B486: on a page turned {_turn}° the signature turns with it ({[x.name() for x in _c]})")
for _b in list(wf.bladen()):
    wf.sluit_blad(_b)

# B487: a form that is protected against changes (it opens without a password), with its objects packed and locked, as banks and the
# tax office publish them.
OPEN_FORM, LOCKED = D / "open.pdf", D / "beschermd.pdf"
maak_pdf(OPEN_FORM, [["Aanvraag"]], fields=[dict(VELDEN[0], value="WWWWWWWW")], packed=True)
maak_pdf(LOCKED, [["Aanvraag"]], fields=[dict(VELDEN[0], value="WWWWWWWW")], packed=True, owner="geheim")
maak_pdf(D / "beschermd-tekst.pdf", TEKST[:1], packed=True, owner="geheim")
maak_pdf(D / "beschermd-xfa.pdf", TEKST[:1], packed=True, owner="geheim", xfa=True)
maak_pdf(D / "open-xfa.pdf", TEKST[:1], packed=True, xfa=True)


def dark(blad, pagina: int, x0: float, y0: float, x1: float, y1: float) -> int:
    """How many dark points there are in a part of the page on the screen."""
    img = blad.beeld.viewport().grab().toImage()
    a, b_ = punt_op(blad, pagina, x0, y0).toPoint(), punt_op(blad, pagina, x1, y1).toPoint()
    return sum(img.pixelColor(x, y).lightness() < 110 for x in range(a.x(), b_.x()) for y in range(a.y(), b_.y()))


for _path in (OPEN_FORM, LOCKED):
    wf.open_pad(str(_path))
    bs = wf.blad()
    QTest.qWait(100)
    klopt(bs.formulier and [(f.name, f.value) for f in bs.velden] == [("name", "WWWWWWWW")]
          and "formulier" in bs.melding.tekst.text() and dark(bs, 0, 151, 123, 240, 141) > 100,
          f"B487: {_path.name}: it is a form, with what is filled in already ({[(f.name, f.value) for f in bs.velden]}, "
          f"{dark(bs, 0, 151, 123, 240, 141)} dark points)")
wf.start_bewerken(bs)
bs.zet_waarde(bs.velden[0], "Ada")
NepBewaarDialoog.antwoord = str(D / "beschermd-klaar.pdf")
klopt(wf.bewaar_bewerkingen(bs) and answers(D / "beschermd-klaar.pdf") == {"name": "Ada"},
      f"B487: fill it in and save it ({wf.banner.tekst.text()!r})")
wf.open_pad(str(D / "beschermd-tekst.pdf"))
klopt(not wf.blad().formulier and not wf.blad().melding_rand.isVisible(), "B487: protected, but no form: no message")
_says = []
for _name in ("open-xfa.pdf", "beschermd-xfa.pdf"):
    wf.open_pad(str(D / _name))
    _says.append(wf.blad().melding.tekst.text())
klopt("XFA" in _says[0] and _says[1] == _says[0], f"B487: a form of the XFA kind is recognised when it is protected too ({_says})")
for _b in list(wf.bladen()):
    wf.sluit_blad(_b)

# B488, B489, B490, B492, B493, B526: the answers in the saved form ("Keep it fillable"): each in its own field, and drawn as you see
# it here, because other programs show the drawing that is in the file.
FORM2, FILLED = TMP / "form2.pdf", TMP / "form2-filled.pdf"


def box_looks(path, name: str) -> list[tuple[str, str, object]]:
    """What the boxes of a field look like in other programs: its state, the letters, and a picture (4 points to a point)."""
    found = []
    for page in PdfReader(str(path)).pages:
        for ref in page.get("/Annots") or []:
            a = ref.get_object()
            if a.get("/Subtype") == "/Widget" and pe._full_name(pe._field_of(a)) == name:
                doc, data = QPdfDocument(), QBuffer()
                data.setData(pe._look_of(a, 0))
                data.open(QIODevice.OpenModeFlag.ReadOnly)
                doc.load(data)
                there = doc.pageCount() == 1
                found.append((str(a.get("/AS", "")), doc.getAllText(0).text() if there else "",
                              doc.render(0, doc.pagePointSize(0).toSize() * 4) if there else None))
    return found


def drawn(img, x0: float = 0, y0: float = 0, x1: float = 1, y1: float = 1) -> int:
    """How many dark points there are in a part of a picture (0 to 1), away from the line around it."""
    if img is None:
        return -1
    w_, h_ = img.width(), img.height()
    return sum(QColor(img.pixelColor(x, y)).lightness() < 110 and img.pixelColor(x, y).alpha() > 200
               for x in range(max(8, round(x0 * w_)), min(w_ - 8, round(x1 * w_)))
               for y in range(max(8, round(y0 * h_)), min(h_ - 8, round(y1 * h_))))


def rows_of_text(img) -> int:
    """How many lines of text there are in a picture: rows with dark points, with empty rows between them."""
    dark_rows = [any(QColor(img.pixelColor(x, y)).lightness() < 110 for x in range(8, img.width() - 8))
                 for y in range(6, img.height() - 6)]
    return sum(now and not before for before, now in zip([False, *dark_rows], dark_rows, strict=False))


def text_box(name: str, y: int, **more) -> dict:
    return {"kind": "text", "name": name, "rect": (150, y, 400, y + 20), **more}


# B488: the kind of the fields is set on the group they are in.
maak_pdf(FORM2, [["x"]], fields=[text_box("address.street", 700, inherit=True), text_box("address.city", 670, inherit=True)])
pe.save(FORM2, FILLED, values={"address.street": "Kerkstraat 1", "address.city": "Utrecht"}, fields=pe.read_fields(FORM2))
klopt(answers(FILLED) == {"address.street": "Kerkstraat 1", "address.city": "Utrecht"}
      and [x[1] for x in box_looks(FILLED, "address.city")] == ["Utrecht"],
      f"B488: fields that get their kind from their group are saved too ({answers(FILLED)}, {box_looks(FILLED, 'address.city')})")

# B489: three fields whose names end in the same word.
maak_pdf(FORM2, [["x"]], fields=[text_box("name", 700), text_box("partner.name", 670), text_box("employer.name", 640, value="ACME")])
pe.save(FORM2, FILLED, values={"name": "Ada"}, fields=pe.read_fields(FORM2))
klopt(answers(FILLED) == {"name": "Ada", "partner.name": "", "employer.name": "ACME"},
      f"B489: only the field that you filled in changes ({answers(FILLED)})")
maak_pdf(FORM2, [["x"]], fields=[text_box("name", 700, value="Old"), text_box("name", 670, value="Old")])
pe.save(FORM2, FILLED, values={"name": "Ada"}, fields=pe.read_fields(FORM2))
_all = [a.get_object().get("/V") for a in PdfReader(str(FILLED)).pages[0]["/Annots"]]
klopt(_all == ["Ada", "Ada"] and [x[1] for x in box_looks(FILLED, "name")] == ["Ada", "Ada"],
      f"B489: one question on two places gets one answer ({_all})")

# B490: a question with two tick boxes, Yes and No, that have one name.
MARRIED = {"kind": "radio", "ticks": True, "name": "married", "label": "Getrouwd?",
           "options": [("Yes", (150, 480, 170, 500)), ("No", (200, 480, 220, 500))]}
maak_pdf(D / "getrouwd.pdf", [["x"]], fields=[MARRIED, VELDEN[0]])
wf.open_pad(str(D / "getrouwd.pdf"))
wf.zet_zoom("pagina")
QTest.qWait(150)
bs = wf.blad()


def ticked() -> tuple[bool, bool]:
    """Is there a tick on the screen in the box Yes, and in the box No?"""
    return dark(bs, 0, 153, 345, 167, 359) > 5, dark(bs, 0, 203, 345, 217, 359) > 5


klopt(ticked() == (False, False), f"B490: two empty boxes ({ticked()})")
klik(bs, 0, 210, 352)
_ed = bs.paneel.editors["married"]
klopt(bs.waarden == {"married": "No"} and ticked() == (False, True) and isinstance(_ed, rk.QComboBox)
      and _ed.currentText() == "No", f"B490: click 'No': only that box is ticked ({bs.waarden}, {ticked()})")
_married = {}
for _flat in (False, True):
    pe.save(bs.bron, FILLED, values=bs.waarden, fields=bs.velden, flatten=_flat)
    _af.load(str(FILLED))
    _img = _af.render(0, _af.pagePointSize(0).toSize() * 2)
    _married[_flat] = (answers(FILLED).get("married"), [x[0] for x in box_looks(FILLED, "married")],
                       [sum(QColor(_img.pixelColor(x, y)).lightness() < 110 for x in range(x0 * 2 + 8, x0 * 2 + 32)
                            for y in range(692, 716)) > 5 for x0 in (150, 200)])
klopt(_married[False][:2] == ("No", ["/Off", "/No"]), f"B490: 'No' is the answer in the saved form ({_married[False]})")
klopt(_married[True][2] == [False, True], f"B490: and 'Flatten' puts one tick on the page ({_married[True]})")
klik(bs, 0, 160, 352)
klopt(bs.waarden == {"married": "Yes"} and ticked() == (True, False), f"B490: click 'Yes': the other one goes off ({bs.waarden})")
klik(bs, 0, 160, 352)
klopt(bs.waarden == {} and ticked() == (False, False) and _ed.currentText() == "",
      f"B490: click it again: no tick, as with every tick box ({bs.waarden})")
maak_pdf(FORM2, [["x"]], fields=[dict(MARRIED, value="No"), dict(MARRIED, name="both", options=[
    ("Yes", (150, 400, 170, 420)), ("Yes", (200, 400, 220, 420))])])
_f = {f.name: f for f in pe.read_fields(FORM2)}
klopt(_f["married"].value == "No" and _f["both"].kind == "check" and _f["both"].value is False,
      f"B490: what was ticked already; and two boxes with one value stay one tick box ({_f['married'].value!r}, {_f['both'].kind})")
pe.save(FORM2, FILLED, values={"both": True, "married": ""}, fields=list(_f.values()))
klopt([x[0] for x in box_looks(FILLED, "both")] == ["/Yes", "/Yes"] and answers(FILLED) == {"married": "", "both": True}
      and [x[0] for x in box_looks(FILLED, "married")] == ["/Off", "/Off"], f"B490: also when saved ({answers(FILLED)})")

# B492: letters that the font of the form does not have.
maak_pdf(FORM2, [["x"]], fields=[text_box("name", 700), text_box("born", 670), text_box("code", 640, comb=True, max_len=5)])
NAMES = {"name": "Uğur Şahin", "born": "Łódź, Ζωή, Đặng", "code": "ŞĞİ"}
pe.save(FORM2, FILLED, values=NAMES, fields=pe.read_fields(FORM2))
_seen = {n: "".join(box_looks(FILLED, n)[0][1].split()) for n in NAMES}
klopt(answers(FILLED) == NAMES and _seen == {n: "".join(v.split()) for n, v in NAMES.items()},
      f"B492: other programs show every letter ({_seen})")

# B493: Adobe forms: the answers are in the file a second time (XFA), and Adobe Reader got the right to save this file.
maak_pdf(FORM2, [["x"]], fields=[text_box("name", 700)], xfa=True, rights=True)
pe.save(FORM2, FILLED, values={"name": "Ada"}, fields=pe.read_fields(FORM2))
_root = PdfReader(str(FILLED)).trailer["/Root"]
klopt("/XFA" not in _root["/AcroForm"] and answers(FILLED) == {"name": "Ada"},
      "B493: the second form with the old answers is gone, so Adobe programs show the new ones")
klopt("/Perms" not in _root, "B493: and so are the rights that only hold for the original file (Adobe Reader would complain)")
pe.save(FORM2, FILLED, marks=[pe.Mark(0, "note", 60, 60, 170, 40, text="x")], fields=pe.read_fields(FORM2))
klopt("/XFA" in PdfReader(str(FILLED)).trailer["/Root"]["/AcroForm"], "B493: only a note on the page: the form stays as it was")

# B526: a tick box (and a round button) without a drawing of its own.
maak_pdf(FORM2, [["x"]], need_looks=True, fields=[
    text_box("name", 700), text_box("filled", 670, value="Before"),
    {"kind": "check", "name": "agree", "look": False, "rect": (150, 640, 170, 660)},
    {"kind": "check", "name": "later", "look": False, "rect": (150, 610, 170, 630)},
    {"kind": "choice", "name": "old", "options": ["A", "B"], "value": "C", "rect": (150, 580, 300, 600)},
    {"kind": "radio", "name": "size", "look": False, "options": [("", (150, 550, 170, 570)), ("", (180, 550, 200, 570))]}])
_ok = ""
try:
    pe.save(FORM2, FILLED, values={"name": "Ada", "agree": True, "size": "2"}, fields=pe.read_fields(FORM2))
except pe.SaveError as _e:
    _ok = str(_e)
klopt(not _ok and answers(FILLED) == {"name": "Ada", "filled": "Before", "agree": True, "later": False, "old": "C", "size": "2"},
      f"B526: a tick box without a drawing of its own does not stop you from saving ({_ok or answers(FILLED)})")
_agree, _later = box_looks(FILLED, "agree"), box_looks(FILLED, "later")
klopt([x[0] for x in _agree + _later] == ["/Yes", "/Off"] and drawn(_agree[0][2]) > 50 and drawn(_later[0][2]) == 0
      and QColor(_later[0][2].pixelColor(1, 40)).lightness() < 80,
      f"B526: it gets one: a box with a tick, and one without ({[(x[0], drawn(x[2])) for x in _agree + _later]})")
_size = box_looks(FILLED, "size")
klopt([x[0] for x in _size] == ["/Off", "/2"] and drawn(_size[0][2], 0.3, 0.3, 0.7, 0.7) == 0 and drawn(_size[1][2], 0.3, 0.3, 0.7, 0.7) > 50,
      f"B526: round buttons without a drawing: a number for a name, and you can choose one ({[x[0] for x in _size]})")
klopt([x[1] for n in ("filled", "old") for x in box_looks(FILLED, n)] == ["Before", "C"]
      and not getattr(PdfReader(str(FILLED)).trailer["/Root"]["/AcroForm"].get("/NeedAppearances"), "value", False),
      "B526: the form left the drawing to every reader: now all boxes have one, also those that you did not touch")

# What a box looks like: its line, its background, the colour of the letters, turned with a page that lies on its side.
maak_pdf(FORM2, [["x"]], fields=[
    text_box("plain", 700, mk="", da="/Helv 0 Tf 0 0 1 rg"), text_box("red", 670, mk="/BC [1 0 0] /BG [1 1 0]"),
    dict(text_box("tall", 0, mk="/R 90"), rect=(100, 300, 120, 600)),
    {"kind": "text", "name": "long", "rect": (150, 560, 400, 590), "multiline": True, "da": "/Helv 0 Tf 0 g"},
    {"kind": "choice", "name": "list", "rect": (150, 460, 400, 540), "options": ["Een", "Twee", "Drie"], "combo": False}])
LINES = "\n".join(["Eerste regel", "tweede", "derde regel", "vierde", "laatste"])
pe.save(FORM2, FILLED, values={"plain": "Blue", "red": "x", "tall": "Rechtop", "long": LINES, "list": "Twee"},
        fields=pe.read_fields(FORM2))
_img = box_looks(FILLED, "plain")[0][2]
klopt(any(is_colour(QColor(_img.pixelColor(x, y)), (0, 0, 1)) for x in range(0, 200) for y in range(_img.height()))
      and _img.pixelColor(900, 1).alpha() == 0, "B492: a box without a line, with letters in the colour of the form")
_img = box_looks(FILLED, "red")[0][2]
klopt(is_colour(QColor(_img.pixelColor(500, 1)), (1, 0, 0)) and is_colour(QColor(_img.pixelColor(500, 40)), (1, 1, 0)),
      f"B492: the line and the background of the form ({_img.pixelColor(500, 1).name()}, {_img.pixelColor(500, 40).name()})")
_img = box_looks(FILLED, "tall")[0][2]
klopt(drawn(_img, 0, 0.85, 1, 1) > 50 and drawn(_img, 0, 0, 1, 0.5) == 0,
      "B492: a box that says that it is turned: the text runs from the bottom to the top")
_long = box_looks(FILLED, "long")[0]
klopt(_long[1].split() == LINES.split() and rows_of_text(_long[2]) == 5,
      f"B492: more lines than fit: smaller letters, nothing is cut off ({_long[1]!r}, {rows_of_text(_long[2])} lines to see)")
_list = box_looks(FILLED, "list")[0]
_marked = [c for y in range(8, 312) if (c := QColor(_list[2].pixelColor(900, y))).blue() > c.red() + 40]
klopt(_list[1].split() == ["Een", "Twee", "Drie"] and rows_of_text(_list[2]) == 3 and 30 < len(_marked) < 90,
      f"B492: a list shows all its lines, with the chosen one marked ({_list[1]!r}, {rows_of_text(_list[2])}, {len(_marked)})")
maak_pdf(FORM2, [["x"]], need_looks=True, fields=[text_box("name", 700), {
    "kind": "choice", "name": "list", "rect": (150, 460, 400, 540), "options": ["Een", "Twee", "Drie"], "combo": False,
    "value": ["Een", "Drie"]}])
pe.save(FORM2, FILLED, values={"name": "x"}, fields=pe.read_fields(FORM2))
_list = box_looks(FILLED, "list")[0]
_marked = [c for y in range(8, 312) if (c := QColor(_list[2].pixelColor(900, y))).blue() > c.red() + 40]
klopt(60 < len(_marked) < 180, f"B492: a list in which two lines are chosen: both are marked ({len(_marked)} rows of points)")

# B491: the same sheet three times: the pages share what is on them.
for _same in ("stream", "list"):
    maak_pdf(FORM2, [["Overeenkomst"]] * 3, same=_same)
    pe.save(FORM2, FILLED, marks=[pe.Mark(1, "text", 200, 400, 200, 30, text="Getekend")])
    _af.load(str(FILLED))
    _says = [_af.getAllText(i).text().split() for i in range(3)]
    klopt(_says == [["Overeenkomst"], ["Overeenkomst", "Getekend"], ["Overeenkomst"]],
          f"B491: pages that share their contents (one {_same}): only the page that you signed is signed ({_says})")

# B494: fields that the maker of the form switched off: hidden, or not to be seen on the screen.
maak_pdf(D / "verborgen.pdf", [["x"]], need_looks=True, fields=[
    text_box("name", 700, value="Ada"), text_box("score", 670, value="AFWIJZEN", flags=2), text_box("code", 640, flags=36),
    text_box("twice", 610, value="Oud"), text_box("twice", 580, value="Oud", flags=2)])
wf.open_pad(str(D / "verborgen.pdf"))
bs = wf.blad()
wf.start_bewerken(bs)
klopt([f.name for f in bs.velden] == ["name", "twice"] and set(bs.paneel.editors) == {"name", "twice"}
      and [len(f.widgets) for f in bs.velden] == [1, 1] and "Alles is ingevuld" in bs.formkant.uitleg.text(),
      f"B494: hidden fields are not offered and not something to do ({[f.name for f in bs.velden]}, {bs.formkant.uitleg.text()!r})")
pe.save(bs.bron, FILLED, values={"name": "Eva"}, fields=bs.velden, flatten=True)
_af.load(str(FILLED))
klopt(_af.getAllText(0).text().split() == ["x", "Eva", "Oud"], f"B494: 'Flatten' does not put them on the page ({_af.getAllText(0).text()!r})")
pe.save(bs.bron, FILLED, values={"twice": "Nieuw"}, fields=bs.velden)
_all = {(str(a.get_object()["/T"]), int(a.get_object()["/F"])): str(a.get_object().get("/V", "")) for a in PdfReader(str(FILLED)).pages[0]["/Annots"]}
klopt(_all == {("name", 4): "Ada", ("score", 2): "AFWIJZEN", ("code", 36): "", ("twice", 4): "Nieuw", ("twice", 2): "Nieuw"}
      and [x[1] for x in box_looks(FILLED, "twice")] == ["Nieuw", "Nieuw"],
      f"B494: they stay in the saved form, hidden, and a hidden box of a field that you filled in gets the answer too ({_all})")
maak_pdf(D / "onzichtbaar.pdf", [["x"]], fields=[dict(SIGNED, flags=6), VELDEN[0]])
wf.open_pad(str(D / "onzichtbaar.pdf"))
bs = wf.blad()
klopt([f.name for f in bs.velden] == ["name"] and [(f.signed, f.widgets) for f in bs.signatures] == [(True, [])],
      "B494: a digital signature that is not to be seen is not shown, but still counts when you save")

# B495: a crop box that sticks out of the page counts only as far as the page goes.
for _crop, _turn in (((-50, -50, 645, 892), 0), ((-50, 100, 400, 900), 90)):
    maak_pdf(FORM2, [["x"]], crop=_crop, rotate=_turn, fields=[text_box("name", 500, value="Ada")])
    _af.load(str(FORM2))
    _size = _af.pagePointSize(0)
    _sees = pe.PageBox.of(PdfReader(str(FORM2)).pages[0]).view_size
    klopt(abs(_sees[0] - _size.width()) < 1 and abs(_sees[1] - _size.height()) < 1,
          f"B495: crop box {_crop}: the page is as big as Qt shows it ({_sees}, {_size.width():.0f} x {_size.height():.0f})")
    pe.save(FORM2, FILLED, marks=[pe.Mark(0, "highlight", 100, 150, 60, 40)])
    _af.load(str(FILLED))
    _img = _af.render(0, _af.pagePointSize(0).toSize())
    _yellow = [(x, y) for x in range(_img.width()) for y in range(_img.height())
               if (c := QColor(_img.pixelColor(x, y))).alpha() > 60 and c.blue() < 200 and c.red() > 200]
    _at = (min(x for x, _y in _yellow), min(y for _x, y in _yellow)) if _yellow else None
    klopt(_at is not None and abs(_at[0] - 100) <= 2 and abs(_at[1] - 150) <= 2,
          f"B495: and what you put on it stays where you put it ({_at})")

# B522: who can read the saved PDF, and saving over a link.
SHARED2, ELSEWHERE = TMP / "gedeeld", TMP / "ergens-anders"
SHARED2.mkdir()
ELSEWHERE.mkdir()
_mask = os.umask(0o002)
maak_pdf(ELSEWHERE / "echt.pdf", [["x"]])
(ELSEWHERE / "echt.pdf").chmod(0o640)
(SHARED2 / "link.pdf").symlink_to(ELSEWHERE / "echt.pdf")
_before = (ELSEWHERE / "echt.pdf").read_bytes()
_tick = [pe.Mark(0, "tick", 100, 100, 12, 12)]
pe.save(ELSEWHERE / "echt.pdf", SHARED2 / "nieuw.pdf", marks=_tick)
pe.save(SHARED2 / "link.pdf", SHARED2 / "link.pdf", marks=_tick)
os.umask(_mask)
klopt((SHARED2 / "nieuw.pdf").stat().st_mode & 0o777 == 0o664,
      f"B522: a new PDF gets the same rights as every new file ({(SHARED2 / 'nieuw.pdf').stat().st_mode & 0o777:o})")
klopt((SHARED2 / "link.pdf").is_symlink() and (ELSEWHERE / "echt.pdf").read_bytes() != _before
      and (ELSEWHERE / "echt.pdf").stat().st_mode & 0o777 == 0o640 and len(list(SHARED2.iterdir()) + list(ELSEWHERE.iterdir())) == 3,
      "B522: saving over a link: the link stays, the PDF that it points to is saved, with the rights that it had")

# B496: a book of many pages: the page list and the mouse do not get slower or bigger with every page.
BOOK = 300
maak_pdf(D / "handboek.pdf", [[f"Pagina {i + 1}"] for i in range(BOOK)], fields=[dict(VELDEN[0], page=7)])


class CountingDoc:
    """The document, counting how often the size of a page is asked for."""
    asked = 0

    def __init__(self, doc):
        self._doc = doc

    def pagePointSize(self, page):  # noqa: N802
        CountingDoc.asked += 1
        return self._doc.pagePointSize(page)

    def __getattr__(self, name):
        return getattr(self._doc, name)


wf.open_pad(str(D / "handboek.pdf"))
bs = wf.blad()
wacht(lambda: 0 in bs._duim_basis)
QTest.qWait(200)
_icons = {bs.paginas.item(i).icon().cacheKey() for i in range(BOOK)}
klopt(len(_icons) < 30, f"B496: pages that were not drawn yet share one empty picture ({len(_icons)} pictures for {BOOK} pages)")
_empty = [bs.paginas.item(i).icon().pixmap(bs.paginas.iconSize(), 1.0).toImage() for i in (BOOK - 1, 7)]
klopt(_empty[0] != _empty[1] and is_colour(QColor(_empty[0].pixelColor(_empty[0].width() // 2, _empty[0].height() // 2)), (1, 1, 1)),
      "B496: an empty page is still white, with a red dot when something has to be filled in")
bs.beeld.document = lambda doc=CountingDoc(bs.doc): doc
bs.beeld.vakken()
CountingDoc.asked = 0
for _x in range(5):
    muis(bs.beeld.viewport(), QEvent.Type.MouseMove, QPointF(300 + _x, 300), knop=Qt.MouseButton.NoButton)
klopt(CountingDoc.asked < 50, f"B496: moving the mouse does not measure every page ({CountingDoc.asked} for 5 moves)")
CountingDoc.asked = 0
bs.beeld.viewport().repaint()
klopt(CountingDoc.asked < 20, f"B496: drawing the page neither ({CountingDoc.asked})")
del bs.beeld.document
_was = bs.beeld.vakken()[BOOK - 1]
wf.zet_zoom(2.0)
_now = bs.beeld.vakken()[BOOK - 1]
klopt(_now.width() > _was.width() and _now.top() > _was.top(), "B496: another zoom: the pages are measured again")
wf.resize(wf.width() - 100, wf.height())
wf.zet_zoom("breedte")
QTest.qWait(50)
_wide = bs.beeld.vakken()[0].width()
wf.resize(wf.width() + 100, wf.height())
QTest.qWait(50)
klopt(bs.beeld.vakken()[0].width() > _wide, "B496: and another width too")
bs.paginas.scrollToTop()
_bar = bs.paginas.verticalScrollBar()
for _step in range(1, 26):
    _bar.setValue(_bar.maximum() * _step // 25)
    _end = time.monotonic() + 2
    while bs._zichtbare_duimen() and time.monotonic() < _end:
        QApplication.processEvents()
        bs._maak_een_duim()
klopt(len(bs._duim_basis) <= 60 and len(bs._duimen) == len(bs._duim_basis) and BOOK - 1 in bs._duim_basis
      and len({bs.paginas.item(i).icon().cacheKey() for i in range(BOOK)}) <= 65,
      f"B496: after going through the whole list, only the pictures nearby are kept ({len(bs._duim_basis)} of {BOOK})")

# B497: the next result can be lower on the same page, or off to the side when you zoomed in.
maak_pdf(D / "zoeken.pdf", [[f"Regel {i}" + (" naald" if i in (1, 34) else "") for i in range(38)], ["x"]])
wf.open_pad(str(D / "zoeken.pdf"))
bs = wf.blad()
wf.resize(1100, 640)
wf.zet_zoom("breedte")
QTest.qWait(150)


def result_in_view() -> bool:
    hit = bs.zoek_model.resultAtIndex(bs.beeld.currentSearchResultIndex())
    r = hit.rectangles()[0]
    room = bs.beeld.viewport().rect().adjusted(0, 0, 0, -48)       # (the page and zoom controls float at the bottom)
    return (room.contains(punt_op(bs, hit.page(), r.left(), r.top()).toPoint())
            and room.contains(punt_op(bs, hit.page(), r.right(), r.bottom()).toPoint()))


wf.zoek_open()
wf.zoekbalk.veld.setText("naald")
wacht(lambda: bs.zoek_model.rowCount(QModelIndex()) == 2 and bs.beeld.currentSearchResultIndex() == 0)
_seen = [result_in_view()]
for _step in range(3):
    wf.zoek()
    QTest.qWait(30)
    _seen.append(result_in_view())
klopt(_seen == [True] * 4, f"B497: every result comes into view, also lower on the same page ({_seen})")
wf.zet_zoom(5.0)
QTest.qWait(100)
bs.beeld.horizontalScrollBar().setValue(bs.beeld.horizontalScrollBar().maximum())
wf.zoek()
QTest.qWait(30)
_seen = [result_in_view()]
wf.zoek()
QTest.qWait(30)
klopt([*_seen, result_in_view()] == [True, True], "B497: and also when you zoomed in and it is off to the side")
wf.zoek_dicht()

# B498: Ctrl with two fingers on a touchpad: many small movements, together one step of the wheel.
wf.zet_zoom(1.0)
QTest.qWait(50)


def swipe(*parts: int) -> int:
    """Ctrl and these movements of the wheel: the zoom afterwards, in percent."""
    vp_, at = bs.beeld.viewport(), QPointF(300, 300)
    for part in parts:
        QApplication.sendEvent(vp_, QWheelEvent(at, vp_.mapToGlobal(at), QPoint(0, part // 6), QPoint(0, part), Qt.MouseButton.NoButton,
                                                Qt.KeyboardModifier.ControlModifier, Qt.ScrollPhase.ScrollUpdate, False))
    return round(bs.beeld.echte_zoom() * 100)


_steps = [swipe(*[12] * 9), swipe(12), swipe(*[-12] * 10), swipe(120), swipe(-120), swipe(60, -60, -50)]
klopt(_steps[0] == 100 and _steps[1] > 100 and _steps[2] == 100 and _steps[3] == _steps[1] and _steps[4:] == [100, 100],
      f"B498: small movements add up to one step, as one notch of a wheel; the other way starts again ({_steps})")

# B523: between two pages the window lives on: you close the tab, and the printing goes on with what was in it.
maak_pdf(D / "lang.pdf", [[f"Pagina {i + 1}"] for i in range(4)],
         fields=[{"kind": "text", "name": "naam", "rect": (100, 400, 300, 430), "page": 3, "da": "0 0 1 rg /Helv 24 Tf"}])
wf.open_pad(str(D / "lang.pdf"))
bs = wf.blad()
wf.start_bewerken(bs)
bs.zet_waarde(bs.velden[0], "HHHHHH")
ja_antwoord = True
pr = QPrinter(QPrinter.PrinterMode.HighResolution)
pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
pr.setOutputFileName(str(TMP / "lang.pdf"))
pr.setResolution(100)
QTimer.singleShot(0, lambda: wf.sluit_blad(bs))
try:
    _printed = wf.druk_af(bs, pr)
except RuntimeError as e:
    _printed = str(e)[:60]
_af.load(str(TMP / "lang.pdf"))
_image = _af.render(3, QSize(595, 842)) if _af.pageCount() == 4 else None
klopt(bs not in wf.bladen() and _printed is True and _af.pageCount() == 4, "B523: the tab is closed while it prints: every page"
      f" is printed ({_printed}, {_af.pageCount()} pages)")
klopt(_image is not None and any(is_colour(_image.pixelColor(x, 842 - 415), BLUE) for x in range(100, 220))
      and wf.banner.tekst.text() == "Naar de printer gestuurd.", "B523: with the answers that you had filled in; and the window says so")

# B524: scrolling through the form past a list.
maak_pdf(D / "landen.pdf", [["x"]], fields=[
    {"kind": "choice", "name": "land", "rect": (100, 700, 300, 720), "options": ["Belgie", "Frankrijk", "Nederland", "Spanje"], "value": "Nederland"},
    *(text_box(f"t{i}", 20 + 24 * i) for i in range(24))])
wf.open_pad(str(D / "landen.pdf"))
bs = wf.blad()
wf.start_bewerken(bs)
QTest.qWait(50)
_list, _panel = bs.paneel.editors["land"], bs.paneel.verticalScrollBar()
_places = []
for _focus in (False, True):
    bs.paneel.ensureWidgetVisible(_list)
    _panel.setValue(0)
    (_list if _focus else bs.beeld).setFocus()
    # (Through the window, as the mouse does it: Qt does not pass on an event that a program sends itself.)
    QTest.wheelEvent(wf.windowHandle(), QPointF(_list.mapTo(wf, _list.rect().center())), QPoint(0, -120))
    QTest.qWait(20)
    _places.append(_panel.value())
klopt(_list.currentText() == "Nederland" and not bs.veranderd and min(_places) > 0,
      f"B524: the wheel over a list scrolls the form and does not choose another answer ({_list.currentText()}, {_places})")
klopt(list_labels(_list) == ["land"], f"B689: a screen reader hears once what a list in a form is for ({list_labels(_list)})")
for _b in list(wf.bladen()):
    wf.sluit_blad(_b)
for _b in list(wf.bladen()):
    wf.sluit_blad(_b)

# B533: a page is drawn for the size that it gets on the paper, not for its own: a map of 2 x 3 m took 4 GB.
class PaperDoc:
    """The document that goes to the printer, noting how big each page is drawn."""
    drawn: list[QSize] = []

    def __init__(self, doc):
        self._doc = doc

    def render(self, page, size, *more):
        PaperDoc.drawn.append(size)
        return self._doc.render(page, size, *more)

    def __getattr__(self, name):
        return getattr(self._doc, name)


maak_pdf(D / "tekening.pdf", [["Tekening"]], size=(2384, 3370))
maak_pdf(D / "kaartje.pdf", [["Kaartje"]], size=(298, 421))
pr = QPrinter(QPrinter.PrinterMode.HighResolution)
pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
pr.setOutputFileName(str(TMP / "papier.pdf"))
pr.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
pr.setPageMargins(QMarginsF(0, 0, 0, 0))
pr.setResolution(600)
for _name in ("tekening.pdf", "kaartje.pdf"):
    wf.open_pad(str(D / _name))
    bs = wf.blad()
    bs.second_document = lambda blad=bs: PaperDoc(type(blad).second_document(blad))
    wf.druk_af(bs, pr)
    del bs.second_document
klopt(len(PaperDoc.drawn) == 2 and all(abs(x.width() - 2480) < 12 and abs(x.height() - 3508) < 12 for x in PaperDoc.drawn),
      f"B533: a drawing on A0 and a small card are both drawn for the A4 that they are printed on, at 300 dpi ({PaperDoc.drawn})")
_af.load(str(TMP / "papier.pdf"))
_image = _af.render(0, QSize(595, 842))
klopt(any(QColor(_image.pixelColor(x, y)).lightness() < 100 for x in range(0, 595, 2) for y in range(0, 842, 2)),
      "B533: and the page is on the paper")

# B532: half of a small screen, while you fill in: the page and zoom controls stay over the pages.
maak_pdf(D / "smal.pdf", [["x"]] * 3, fields=[text_box("naam", 700)])
wf.open_pad(str(D / "smal.pdf"))
bs = wf.blad()
wf.resize(683, 600)
wf.start_bewerken(bs)
bs.zet_waarde(bs.velden[0], "Anna")


def in_window(widget) -> QRect:
    return QRect(widget.mapTo(wf, QPoint(0, 0)), widget.size())


def bar_fits() -> bool:
    return in_window(bs.beeld.viewport()).contains(wf.balk.geometry())


wacht(bar_fits)
klopt(bar_fits() and not wf.balk.geometry().intersects(in_window(bs.formkant.k_opslaan)) and wf.pagina_veld.isVisible()
      and wf.k_zoom.isVisible(), "B532: in a narrow window the page and zoom controls do not cover 'Save as a new PDF'"
      f" (pages {in_window(bs.beeld.viewport()).getRect()}, controls {wf.balk.geometry().getRect()})")
wf.resize(1100, 640)
wacht(lambda: wf.k_vorige.isVisible() and bar_fits())
klopt(bar_fits() and all(k.isVisible() for k in (wf.k_vorige, wf.k_volgende, wf.k_uit, wf.k_in)),
      "B532: in a wide window everything is there again")
# B741: those controls stay where they are and as high as they were when the theme changes: in the dark theme they have an edge.
import bugos_ui  # noqa: E402

_dark741, _bars741 = bugos_ui.DONKER, []
for _dark in (False, True, False, _dark741):
    bugos_ui.zet_thema(_dark, app, contrast="")
    QTest.qWait(50)
    wf.plaats_balk()
    _bars741.append(wf.balk.geometry().getRect())
klopt(len(set(_bars741)) == 1 and wf.balk.height() == 36, f"B741: the page and zoom controls do not jump when the theme changes ({_bars741})")

# B744: the area next to the pages has the colour of the theme, also after KDE put its own style in the app while the theme changed
# (BugOS puts Fusion back then, and Qt gives every part the palette again that it had before).
_next744 = {}
for _dark in (not _dark741, _dark741):
    bugos_ui.zet_thema(_dark, app, contrast="")
    QTest.qWait(50)
    _now744 = wf.bladen()[0].beeld.viewport().grab().toImage().pixelColor(3, 3).name()
    app.setStyle("Windows")
    bugos_ui.zet_thema(_dark, app, contrast="")
    QTest.qWait(50)
    _next744["dark" if _dark else "light"] = (_now744, wf.bladen()[0].beeld.viewport().grab().toImage().pixelColor(3, 3).name())
klopt(all(x == y for x, y in _next744.values()) and QColor(_next744["dark"][1]).lightness() < 60 < 200 < QColor(_next744["light"][1]).lightness(),
      f"B744: the area next to the pages follows the theme, also when KDE changes the style of the app ({_next744})")

# B521: without a PDF the bar at the top says which app it is, where the tabs are otherwise.
klopt(not wf.titlebar.title.isVisible() and wf.tabs.isVisible(), "B521: with a PDF: the tabs")
for _b in list(wf.bladen()):
    wf.sluit_blad(_b)
QTest.qWait(30)
_name = wf.titlebar.title
klopt(_name.isVisible() and _name.text() == "PDF-lezer" and _name.shown_text() == "PDF-lezer" and not wf.tabs.isVisible()
      and in_window(_name).left() == in_window(wf.k_menu).right() + 1 + 8 and 0 <= in_window(wf.plus).left() - in_window(_name).right() < 20,
      f"B521: without a PDF: the name of the app, then '+' ({in_window(wf.k_menu).getRect()}, {in_window(_name).getRect()}, "
      f"{in_window(wf.plus).getRect()})")

# B609: the bar for filling in, in a narrow window: the explanation gives way first, then the names of the buttons (Dutch has longer ones).
def bar_faults(bar) -> list[str]:
    """What is wrong in the bar: words that do not fit, things on top of each other, an icon that does not say what it is."""
    wrong = []
    parts = [x for x in (*bar.knoppen.values(), bar.k_ongedaan, bar.hint, bar.k_ander, bar.k_stop) if x.isVisible()]
    for x in parts:
        name = x.text() or x.accessibleName()
        if x is bar.hint:
            if x.height() < x.heightForWidth(x.width()):
                wrong.append("the explanation is cut off")
        elif x.width() < x.sizeHint().width():
            wrong.append(f"{name!r} is cut off")
        elif not x.text() and not (x.accessibleName() and x.accessibleName() == x.toolTip()):
            wrong.append(f"an icon without a name ({name!r}, {x.toolTip()!r})")
    ends = [0] + [x.geometry().right() + 1 for x in parts]
    if any(x.x() < end for x, end in zip(parts, ends)) or ends[-1] > bar.width():
        wrong.append(f"on top of each other ({[x.geometry().getRect() for x in parts]})")
    return wrong


_narrow = []
for _taal in ("nl", "en"):
    bugos_base.TAAL = _taal
    wn = rk.PdfLezer([])
    _narrow.append(wn)
    wn.show()
    wn.open_pad(str(FV))
    bn = wn.blad()
    wn.start_bewerken(bn)
    _bar, _bad, _moved, _looks = wn.bewerkbalk, {}, [], []
    for _width in range(1200, 519, -40):
        wn.resize(_width, 700)
        _places = set()
        for _tool in (None, "note", "signature"):
            bn.gereedschap = _tool
            wn._balk_bij()
            QApplication.processEvents()
            if bar_faults(_bar):
                _bad[f"{_width} px, {_tool}"] = bar_faults(_bar)
            _places.add((_bar.height(), *(k.geometry().getRect() for k in _bar.knoppen.values())))
            if _tool is None:
                _looks.append((_width, bool(_bar.knoppen["text"].text()), _bar.hint.isVisible()))
        if len(_places) > 1:
            _moved.append(_width)
    klopt(not _bad and wn.width() == 520, f"B609: {_taal}: nothing in the bar is cut off or on top of something else ({_bad})")
    klopt(not _moved, f"B609: {_taal}: choosing a tool does not move the tools or the page under the bar ({_moved})")
    _steps = [x for i, x in enumerate(_looks) if not i or x[1:] != _looks[i - 1][1:]]
    klopt([x[1:] for x in _steps[:2]] == [(True, True), (True, False)] and _steps[2:] and not any(x[1] for x in _steps[2:]),
          f"B609: {_taal}: first the explanation gives way, then the names (pixels, names, explanation: {_steps})")
    bn.gereedschap = None
bugos_base.TAAL = "nl"

# B723: a network drive that is off. The window never came with a PDF of it, not even with one that you had opened some other time; and when the
# drive went off while you were reading, closing the window never ended.
import bugos_files_silent as silent  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402

NAS = TMP / "nas"
NAS.mkdir()
ONE, TWO, FORM = (NAS / n for n in ("one.pdf", "two.pdf", "form.pdf"))
maak_pdf(ONE, TEKST)
maak_pdf(TWO, TEKST[:4])
FORM.write_bytes(F.read_bytes())
drive = SilentDrive(NAS, TMP / "proc723")
drive.start()
drive.mount()


def until(ready, seconds: float = 5) -> bool:
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)   # (the threads go on: QTest.qWait keeps them waiting)
    return bool(ready())


def says(window) -> str:
    return "" if window.banner_rand.isHidden() else window.banner.tekst.text()


def silent_words(name: str) -> str:
    return f"'{name}' staat op een schijf die niet reageert."


def pages(blad) -> str:
    """What is on its pages, drawn or not yet: 'Pagina 1 Pagina 2'."""
    return " ".join(blad.doc.getAllText(i).text().split(" ")[1][:1] for i in range(blad.doc.pageCount()))


rk.PLEKKEN.write_text(json.dumps({str(ONE): {"pagina": 3, "zoom": "breedte", "tijd": 9e9}, str(TWO): {"pagina": 2, "zoom": "breedte", "tijd": 8e9}}))
silent.SLEEPS, _sleeps, pe.WRITING, _writing = 0.8, silent.SLEEPS, 0.4, pe.WRITING
_began = time.monotonic()
wd = rk.PdfLezer([])
wd.resize(1000, 700)
wd.show()
_took, _names = time.monotonic() - _began, wd.recent_lijst.count()
klopt(_took < 2 and not _names and not drive.questions, f"B723: the window comes, with a recent PDF on a drive that does not answer ({_took:.1f} s, {_names}, "
      f"asked {drive.questions})")
drive.on.set()
klopt(until(lambda: wd.recent_lijst.count() == 2), "B723: and that PDF is in the list as soon as its drive answers")
drive.on.clear()
_began = time.monotonic()
wd.open_pad(str(ONE))
_took, _first = time.monotonic() - _began, says(wd)
klopt(_took < 0.5 and _first == "Wachten op de schijf…" and until(lambda: says(wd) == silent_words("one.pdf")) and wd.cannot_stop(),
      f"B723: a PDF on such a drive: the window goes on, and then says that the drive does not respond ({_took:.1f} s, {_first!r}, {says(wd)!r})")
drive.on.set()
klopt(until(lambda: wd.blad() is not None and wd.blad().pagina() == 3) and says(wd) == "" and not wd.cannot_stop(),
      f"B723: it opens when the drive answers, on the page where you were ({says(wd)!r})")
bd = wd.blad()

# You go on with another one while its drive is slow: it comes in a tab behind yours, and is on its own page when you go there.
drive.on.clear()
wd.open_pad(str(TWO))
wd.open_pad(str(A))
_here = wd.blad()
drive.on.set()
klopt(until(lambda: wd.tabs.count() == 3) and wd.blad() is _here and _here.pad == A, "B723: a PDF of a slow drive does not take the place of the one that you went on with")
wd.tabs.setCurrentIndex(2)
klopt(until(lambda: wd.blad().pagina() == 2) and wd.blad().pad == TWO, f"B723: and it is on the page where you were when you go there ({wd.blad().pagina()})")
wd.sluit_blad(wd.blad())
wd.sluit_blad(_here)

# Its drive goes off while you read it. (And the file is somewhere else, so nothing finds it without being noticed.)
drive.on.clear()
drive.questions.clear()
os.rename(ONE, NAS / "away.pdf")
_all, _paper = pages(bd), bd.second_document().pageCount()
klopt(_all == "1 2 3 4 5" and _paper == 5, f"B723: its drive goes off: all pages are still there, also to print ({_all}, {_paper})")
os.rename(NAS / "away.pdf", ONE)
QApplication.sendEvent(wd, QEvent(QEvent.Type.ActivationChange))
drive.on.set()
until(lambda: False, 0.3)
klopt(not drive.questions and pages(bd) == "1 2 3 4 5" and says(wd) == "", f"B723: coming back to the window asks such a drive nothing itself ({drive.questions}, {says(wd)!r})")

# Another computer writes a new version.
maak_pdf(ONE, TEKST[:4])
os.utime(ONE, (5, 5))
wd.activateWindow()
QApplication.sendEvent(wd, QEvent(QEvent.Type.ActivationChange))
klopt(until(lambda: bd.doc.pageCount() == 4) and until(lambda: bd.pagina() == 3) and "opnieuw geladen" in says(wd),
      f"B723: another computer writes a new version: it is there when you come back to the window, on the same page ({bd.doc.pageCount()}, {bd.pagina()}, {says(wd)!r})")
wd.open_pad(str(FORM))
until(lambda: wd.blad().pad == FORM)
bf = wd.blad()
wd.start_bewerken(bf)
_field = next(f for f in bf.velden if f.kind == "text")
bf.zet_waarde(_field, "van mij")
maak_pdf(FORM, TEKST[:2], formulier=True)
QApplication.sendEvent(wd, QEvent(QEvent.Type.ActivationChange))
_told = until(lambda: bf.outdated)
_reads = []
_fetch, wd.fetch = wd.fetch, lambda *a: _reads.append(a[0]) or _fetch(*a)
QApplication.sendEvent(wd, QEvent(QEvent.Type.ActivationChange))
until(lambda: False, 0.2)
klopt(_told and bf.waarde(_field) == "van mij" and bf.doc.pageCount() == 1 and not _reads,
      f"B723: with answers in it you choose yourself, and that new version is read once ({_told}, {bf.waarde(_field)}, {bf.doc.pageCount()}, {_reads})")

# Saving on it.
drive.on.clear()
_began = time.monotonic()
try:
    pe.save(bf.bron, NAS / "saved.pdf", values=bf.waarden, fields=bf.velden)
    _said = "saved"
except pe.SaveError as e:
    _said = str(e)
klopt(_said == "'saved.pdf' kon niet bewaard worden: de schijf reageert niet." and time.monotonic() - _began < 3 and not drive.questions,
      f"B723: saving on a drive that does not answer says so ({_said!r}, asked {drive.questions})")
drive.on.set()
rk.vraag_ja, _vraag_ja = (lambda *_a, **_k: True), rk.vraag_ja
bf._melding_knop_geklikt()   # "Reload"
klopt(until(lambda: bf.doc.pageCount() == 2) and not bf.outdated, "B723: Reload shows the new version")
until(lambda: (NAS / "saved.pdf").exists())

# Closing.
drive.on.clear()
drive.questions.clear()
_began = time.monotonic()
wd.close()
_took = time.monotonic() - _began
klopt(_took < 1 and not drive.questions and pd.Plekken(rk.PLEKKEN).data[str(ONE)]["pagina"] == 3, f"B723: closing does not wait for the drive ({_took:.1f} s, asked {drive.questions})")
drive.on.set()

# What cannot be read says why, and a copy that breaks off halfway does not stay.
(NAS / "folder.pdf").mkdir()
drive.error = 5   # EIO
_said = []
for _name in ("two.pdf", "folder.pdf", "nothing.pdf"):
    wd.open_pad(str(NAS / _name))
    until(lambda: not wd._fetches)
    _said.append(says(wd))
    drive.error = 0
klopt(_said == [silent_words("two.pdf"), "'folder.pdf' is er niet (meer).", "'nothing.pdf' is er niet (meer)."], f"B723: what cannot be read says why ({_said})")
_halfway = []


class _Breaks(io.BytesIO):
    def read(self, n=-1):
        _halfway.append(n)
        if len(_halfway) > 2:
            raise OSError(5, "Input/output error")
        return super().read(min(n, 9))


_src = pe.Source(A)
try:
    _src._copied(_Breaks(A.read_bytes()), lambda _p: None)
    _broke = "no"
except OSError as e:
    _broke = e.errno
klopt(_broke == 5, f"B723: a drive that goes away halfway is no PDF that is not complete ({_broke})")
_src.close()
drive.stop()
silent.SLEEPS, pe.WRITING, rk.vraag_ja = _sleeps, _writing, _vraag_ja

# Put everything away before Python does it, the tabs first. A window that is deleted with a PDF in it closes that PDF when its
# tab is half gone already, and the signal for the page number then stops the program (exit code 134, on Fedora).
for _w in (w, w2, wf, wd, *_narrow):
    for _b in list(_w.bladen()):
        _w.sluit_blad(_b)
    _w.close()
    _w.deleteLater()
QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
for _d in (_af, _dv, _doc):
    _d.close()

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
