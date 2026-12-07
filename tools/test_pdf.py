#!/usr/bin/env python3
"""Test van de PDF-lezer (bugos-pdf): bladeren, zoomen, zoeken, tekst kopiëren, links, een wachtwoord, verder lezen
waar je was, formulieren, afdrukken.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_pdf.py
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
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

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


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

from PySide6.QtCore import QEvent, QModelIndex, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QMouseEvent, QWheelEvent  # noqa: E402
from PySide6.QtPdf import QPdfDocument  # noqa: E402
from PySide6.QtPdfWidgets import QPdfView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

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
klopt(w.open_pad(str(A)) and w.tabs.count() == 1 and w.windowTitle() == "boek.pdf – PDF-lezer", "een PDF openen")
b = w.blad()
QTest.qWait(150)
klopt(w.aantal.text() == "van 5" and w.pagina_veld.text() == "1" and not w.k_vorige.isEnabled() and w.k_volgende.isEnabled(),
      f"bovenin: pagina 1 van 5 ({w.pagina_veld.text()} {w.aantal.text()})")
klopt(b.zijbalk.isVisible() and b.zij_stapel.currentWidget() is b.inhoud and b.inhoud_model.rowCount(QModelIndex()) == 3,
      "links de inhoud van het boek (3 hoofdstukken)")
klopt(b.beeld.zoomMode() == QPdfView.ZoomMode.FitToWidth and w.k_zoom.text().endswith("%"),
      f"begint op passende breedte ({w.k_zoom.text()})")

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

# Een formulier: de weg naar Okular.
klopt(w.open_pad(str(F)) and w.tabs.count() == 2, "een formulier openen")
bf = w.blad()
klopt(bf.formulier and bf.melding_rand.isVisible() and "formulier" in bf.melding.tekst.text()
      and bf.melding_knop.text() == "Naar de Winkel", "een formulier: 'Invullen kan met Okular, uit de Winkel'")
gestart.clear()
bf.melding_knop.click()
klopt(gestart == [("bugos-store", "appstream://org.kde.okular")], f"en die knop opent de Winkel bij Okular ({gestart})")
(TMP / "data" / "applications").mkdir(parents=True)
(TMP / "data" / "applications" / "org.kde.okular.desktop").write_text("[Desktop Entry]\nName=Okular\n")
w.sluit_blad(bf)
w.open_pad(str(F))
bf = w.blad()
gestart.clear()
bf.melding_knop.click()
klopt(bf.melding_knop.text() == "Openen in Okular" and gestart and gestart[0][:2] == ("gio", "launch")
      and gestart[0][-1] == str(F), "is Okular er al: 'Openen in Okular'")
klopt(not b.melding_rand.isVisible() or "formulier" not in b.melding.tekst.text(), "het boek zelf is geen formulier")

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
klopt(wacht(lambda: b.pagina() == 2) and w.aantal.text() == "van 7", f"op dezelfde pagina ({b.pagina()}, {w.aantal.text()})")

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
w2.close()

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
