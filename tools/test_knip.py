#!/usr/bin/env python3
"""Test van het Knipprogramma (bugos-knip): knippen, tekenen, bewaren, klembord. Zonder Spectacle: een nep-foto.

Also the Lightshot-style flow: the selection stays with a toolbar, drawing on the frozen screen (in photo pixels),
Done copies, saves and shows a 'Screenshot' notification (a fake one) instead of opening the editor, a click on it
opens the editor, bugos-knip --bewerk PATH, and how long the process stays. With dbus-daemon, the D-Bus notifier
is also checked against a fake notification service on a private session bus.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_knip.py   (met BUGOS_KNIP_FOTO=<map>: ook foto's)
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-knip-test-"))
(TMP / "thuis" / ".config").mkdir(parents=True)
(TMP / "thuis" / "Afbeeldingen").mkdir()
(TMP / "thuis" / ".config" / "user-dirs.dirs").write_text('XDG_PICTURES_DIR="$HOME/Afbeeldingen"\n')
os.environ.update(HOME=str(TMP / "thuis"), XDG_CONFIG_HOME=str(TMP / "thuis" / ".config"), LC_ALL="nl_NL.UTF-8",
                  LANGUAGE="nl", XDG_RUNTIME_DIR=str(TMP), BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"))
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))
FOTO = os.environ.get("BUGOS_KNIP_FOTO", "")
# A private session bus, so this test never puts a card on your real desktop; without dbus-daemon no bus at all.
BUS_PID = 0
os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={TMP}/no-bus"
if shutil.which("dbus-daemon"):
    try:
        _uit = subprocess.run(["dbus-daemon", "--session", "--fork", "--print-address=1", "--print-pid=1"],
                              capture_output=True, text=True, timeout=10).stdout.split()
        os.environ["DBUS_SESSION_BUS_ADDRESS"], BUS_PID = _uit[0], int(_uit[1])
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        BUS_PID = 0

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_knip as kn  # noqa: E402

# ------------------------------------------------------------------------------------------------ de logica
klopt(kn.factor(2560, 1600, 1280, 800) == (2.0, 2.0) and kn.factor(10, 10, 0, 0) == (1.0, 1.0),
      "factor: bij 200 % gaan er twee beeldpunten in één")
klopt(kn.naar_beeld(10, 20, 100, 50, 0, 0, 2.0, 2.0, 2560, 1600) == (20, 40, 200, 100)
      and kn.naar_beeld(-50, -50, 100, 100, 0, 0, 1.0, 1.0, 800, 600) == (0, 0, 50, 50)
      and kn.naar_beeld(1300, 0, 100, 100, 1280, 0, 1.0, 1.0, 400, 400) == (20, 0, 100, 100),
      "naar_beeld: schaal, binnen de foto gehouden, en een tweede scherm rechts")
klopt(not kn.genoeg(2, 50) and kn.genoeg(10, 10), "een klik (een paar beeldpunten) is geen knipsel")
_m = kn.map_schermafbeeldingen()
klopt(_m == TMP / "thuis" / "Afbeeldingen" / "Schermafbeeldingen", f"de map: Afbeeldingen > Schermafbeeldingen ({_m})")
_m.mkdir(parents=True)
_nu = datetime(2026, 11, 27, 17, 5, 12)
_p1 = kn.nieuwe_naam(_m, _nu)
_p1.write_bytes(b"x")
_p2 = kn.nieuwe_naam(_m, _nu)
klopt(_p1.name == "Schermafbeelding 2026-11-27 170512.png" and _p2.name == "Schermafbeelding 2026-11-27 170512 (2).png",
      f"de naam: datum en tijd; bestaat hij al, dan (2) ({_p1.name}, {_p2.name})")
_p1.unlink()
os.environ["BUGOS_KNIP_BRON"] = str(TMP / "bestaat-niet.png")
klopt(not kn.vang_alles(TMP / "x.png"), "vang_alles: lukt het niet, dan False (en dan opent Spectacle zelf)")

# ------------------------------------------------------------------------------------------------ het programma
lader = importlib.machinery.SourceFileLoader("knip", str(ROOT / "system_files/usr/bin/bugos-knip"))
spec = importlib.util.spec_from_loader("knip", lader)
knip = importlib.util.module_from_spec(spec)
lader.exec_module(knip)

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFrame, QPushButton  # noqa: E402

app = knip.maak_app("bugos-knip", "bugos-knip", ["test"])
scherm = QGuiApplication.primaryScreen()
g = scherm.geometry()


def wacht(ms: int) -> None:
    QTest.qWait(ms)


def nep_foto(factor: float = 2.0) -> QImage:
    """Een 'bureaublad' op 200 %: een kleurverloop met een rood vlak op (100, 100)-(200, 150) (in schermpunten)."""
    b, h = int(g.width() * factor), int(g.height() * factor)
    img = QImage(b, h, QImage.Format.Format_RGB32)
    img.fill(QColor("#F6F5F5"))
    p = QPainter(img)
    p.fillRect(int(100 * factor), int(100 * factor), int(100 * factor), int(50 * factor), QColor("#DE2F3E"))
    p.end()
    return img


uitkomst: list = []


def vang(beeld, actie="done", pad=None) -> None:
    uitkomst.append((beeld, actie, pad))


def sleep_(laag, van: tuple[int, int], naar: tuple[int, int], stappen: int = 4) -> None:
    """Drag with the left button on a Laag from van to naar (screen pixels of that Laag)."""
    QTest.mousePress(laag, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(*van))
    for i in range(1, stappen + 1):
        QTest.mouseMove(laag, QPoint(van[0] + (naar[0] - van[0]) * i // stappen, van[1] + (naar[1] - van[1]) * i // stappen))
        wacht(5)
    QTest.mouseRelease(laag, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(*naar))
    wacht(20)


kp = knip.Knipper(nep_foto(), vang)
kp.toon()
wacht(100)
laag = kp.lagen[0]
klopt(len(kp.lagen) == len(QGuiApplication.screens()) and laag.balk is not None and laag.isVisible(),
      "bevroren scherm: een laag per scherm, met de balk op het hoofdscherm")
klopt(laag.balk.knoppen["rechthoek"].isChecked() and "Sleep" in laag.balk.uitleg.text(),
      "de balk: 'Rechthoek' is gekozen, met uitleg eronder (sleep, Esc)")
if FOTO:
    Path(FOTO).mkdir(parents=True, exist_ok=True)
QTest.mousePress(laag, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(100, 100))
for x, y in ((150, 120), (200, 150)):
    QTest.mouseMove(laag, QPoint(x, y))
    wacht(10)
if FOTO:
    laag.grab().save(f"{FOTO}/knip-slepen.png")
QTest.mouseRelease(laag, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(200, 150))
wacht(50)
_bar = laag.werkbalk
klopt(not uitkomst and kp.lagen and laag.isVisible() and kp.sel == QRectF(100, 100, 100, 50) and kp.sel_laag is laag,
      f"after letting go the frozen screen stays, with the selection ({kp.sel}); nothing is copied or saved yet")
klopt(_bar is not None and _bar.isVisible() and not QRectF(_bar.geometry()).intersects(kp.sel)
      and _bar.geometry().top() >= 150 and QRectF(laag.rect()).contains(QRectF(_bar.geometry())),
      f"the toolbar appears under the selection, on screen, not over it "
      f"({_bar.geometry() if _bar else None})")
klopt(not laag.balk.isVisible() and not laag.balk.uitleg.isVisible(), "the mode bar at the top steps aside meanwhile")
_tools = list(_bar.gereedschap) if _bar else []
klopt(_tools == ["pen", "markeer", "rechthoek", "ellips", "pijl"] and len(_bar.kleur_knoppen) == 4
      and kp.gereedschap is None and not _bar.knop_ongedaan.isEnabled(),
      f"the toolbar: pen, highlighter, rectangle, circle, arrow, four colours; no tool chosen yet ({_tools})")
_tips = [k.toolTip() for k in list(_bar.gereedschap.values()) + [_bar.knop_ongedaan, _bar.knop_opslaan,
                                                                 _bar.knop_stop, _bar.knop_kopieer]]
klopt(all("(" in tip and ")" in tip for tip in _tips), f"every toolbar button names its key in its tooltip ({_tips})")
_r = kp.resultaat()
klopt((_r.width(), _r.height()) == (200, 100) and QColor(_r.pixel(100, 50)).name() == "#de2f3e",
      f"the snip of (100,100)-(200,150) at 200 %: 200x100 photo pixels, exactly the red block "
      f"({(_r.width(), _r.height())})")
# Before anything is drawn: move it (drag inside) and resize it (a handle).
sleep_(laag, (150, 125), (170, 135))
klopt(kp.sel == QRectF(120, 110, 100, 50), f"dragging inside the selection (no tool) moves it ({kp.sel})")
sleep_(laag, (220, 160), (240, 170))
klopt(kp.sel == QRectF(120, 110, 120, 60), f"dragging the bottom-right handle resizes it ({kp.sel})")
sleep_(laag, (120, 110), (100, 100))
klopt(kp.sel == QRectF(100, 100, 140, 70), f"... and the top-left one too ({kp.sel})")
QTest.keyClick(laag, Qt.Key.Key_Return)
wacht(30)
klopt(len(uitkomst) == 1 and uitkomst[0][1] == "done" and uitkomst[0][0].size().toTuple() == (280, 140)
      and not kp.lagen, f"Enter: done, with the snip; the frozen screen is gone ({uitkomst[:1]})")

# A new drag outside replaces the selection (nothing drawn yet); a click outside keeps it.
uitkomst.clear()
kp = knip.Knipper(nep_foto(), vang)
kp.toon()
wacht(50)
laag = kp.lagen[0]
sleep_(laag, (50, 50), (150, 120))
QTest.mouseClick(laag, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(300, 300))
wacht(20)
klopt(not uitkomst and kp.sel == QRectF(50, 50, 100, 70), "a click outside the selection keeps it")
sleep_(laag, (200, 200), (260, 240))
klopt(kp.sel == QRectF(200, 200, 60, 40) and laag.werkbalk.isVisible(), f"dragging outside chooses anew ({kp.sel})")
QTest.mouseClick(laag, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(10, 10))
wacht(20)
klopt(kp.sel is None and not laag.werkbalk.isVisible() and laag.balk.isVisible() and kp.lagen,
      "right-click before drawing: choose again (the mode bar is back)")
QTest.mouseClick(kp.lagen[0], Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(50, 50))
wacht(30)
klopt(not uitkomst and kp.lagen and kp.sel is None, "een klik zonder slepen knipt niets (het scherm blijft bevroren)")
kp.balk().knoppen["scherm"].click()
klopt(kp.modus == "scherm" and "Klik op een scherm" in kp.balk().uitleg.text(), "'Een scherm': de uitleg zegt 'klik op een scherm'")
QTest.mouseClick(kp.lagen[0], Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(300, 300))
wacht(30)
_wb = kp.lagen[0].werkbalk
klopt(not uitkomst and kp.sel == QRectF(kp.lagen[0].rect()) and _wb is not None and _wb.isVisible()
      and QRectF(kp.lagen[0].rect()).contains(QRectF(_wb.geometry())),
      "'One screen': a click selects that whole screen, with the toolbar inside it (there is no room outside)")
kp.klaar_knop()
klopt(len(uitkomst) == 1 and uitkomst[0][0].size().toTuple() == (g.width() * 2, g.height() * 2),
      "'Een scherm': ... and Copy gives that whole screen")

uitkomst.clear()
kp = knip.Knipper(nep_foto(), vang)
kp.toon()
wacht(50)
kp.balk().knoppen["alles"].click()
klopt(len(uitkomst) == 1 and uitkomst[0][1] == "done" and uitkomst[0][0].size().toTuple() == (g.width() * 2, g.height() * 2)
      and not kp.lagen, "'Everything' finishes at once (no drawing stage)")

uitkomst.clear()
kp = knip.Knipper(nep_foto(), vang)
kp.toon()
wacht(50)
QTest.keyClick(kp.lagen[0], Qt.Key.Key_Escape)
wacht(30)
klopt(uitkomst == [(None, "done", None)] and not kp.lagen, "Esc stopt: geen knipsel, het bevroren scherm is weg")

# ------------------------------------------------------------------------------------------- the toolbar's place
_pos = kn.toolbar_position
klopt(_pos((100, 100, 300, 200), (200, 40), (1280, 720), gap=10, margin=8) == (200, 310),
      "toolbar_position: under the selection, right-aligned with it")
klopt(_pos((900, 600, 300, 100), (200, 40), (1280, 720), gap=10, margin=8) == (1000, 550),
      "toolbar_position: near the bottom it flips above the selection")
klopt(_pos((1100, 650, 150, 60), (400, 40), (1280, 720), gap=10, margin=8) == (850, 600),
      "toolbar_position: in the bottom-right corner it flips above and shifts left to stay on screen")
klopt(_pos((0, 10, 1000, 700), (200, 40), (1280, 720), gap=10, margin=8) == (1010, 670),
      "toolbar_position: no room above or under: beside the selection")
klopt(_pos((0, 0, 1280, 720), (200, 40), (1280, 720), gap=10, margin=8) == (1070, 670),
      "toolbar_position: the whole screen: inside its bottom-right corner")
klopt(_pos((10, 10, 40, 30), (500, 40), (1280, 720), gap=10, margin=8) == (8, 50),
      "toolbar_position: a bar wider than a selection at the left edge stays on screen")
uitkomst.clear()
kp = knip.Knipper(nep_foto(), vang)
kp.toon()
wacht(50)
laag = kp.lagen[0]
sleep_(laag, (g.width() - 120, g.height() - 70), (g.width() - 20, g.height() - 10))
_wb = laag.werkbalk
klopt(_wb.isVisible() and QRectF(laag.rect()).contains(QRectF(_wb.geometry()))
      and not QRectF(_wb.geometry()).intersects(kp.sel) and _wb.geometry().bottom() < kp.sel.top(),
      f"on the frozen screen near the bottom-right corner the toolbar flips above the selection and stays on "
      f"screen ({_wb.geometry()}, {kp.sel})")
if FOTO:
    laag.grab().save(f"{FOTO}/knip-werkbalk-hoek.png")
kp.stop()

# ------------------------------------------------------------------------------------- drawing on the frozen screen
uitkomst.clear()
kp = knip.Knipper(nep_foto(), vang)      # 200 %: the photo has twice the pixels of the screen
kp.toon()
wacht(50)
laag = kp.lagen[0]
sleep_(laag, (100, 100), (300, 250))      # photo (200,200)-(600,500): a snip of 400x300
QTest.keyClick(laag, Qt.Key.Key_C)        # C: the circle
klopt(kp.gereedschap == "ellips" and laag.werkbalk.gereedschap["ellips"].isChecked(), "C chooses the circle")
laag.werkbalk.kleur_knoppen[1].click()    # black
sleep_(laag, (120, 120), (220, 200))      # photo (240,240)-(440,400): in the snip (40,40)-(240,200)
_ell = kp.lijnen[-1] if kp.lijnen else {}
klopt(_ell.get("soort") == "ellips" and _ell.get("kleur") == knip.PEN_KLEUREN[1]
      and [p_.toTuple() for p_ in _ell.get("punten", [])] == [(240.0, 240.0), (440.0, 400.0)]
      and _ell.get("dikte") == 8.0,
      f"dragging inside with the circle draws a black ellipse, stored in photo pixels, 8 px thick at 200 % "
      f"({_ell.get('punten')}, {_ell.get('dikte')})")
klopt(kp.handle_at(QPointF(300, 250)) is None and kp.cursor_at(laag, QPointF(10, 10)) == Qt.CursorShape.ArrowCursor,
      "once something is drawn, the selection can no longer be resized")
laag.werkbalk.gereedschap["pijl"].click()
sleep_(laag, (150, 230), (280, 230))      # photo (300,460)-(560,460): in the snip (100,260)-(360,260)
laag.werkbalk.gereedschap["pen"].click()
sleep_(laag, (250, 180), (350, 180))      # a pen line that goes outside the selection: clipped
_r = kp.resultaat()
_zwart, _rood = knip.PEN_KLEUREN[1].lower(), knip.PEN_KLEUREN[0].lower()
klopt(_r.size().toTuple() == (400, 300) and QColor(_r.pixel(41, 120)).name() == _zwart
      and QColor(_r.pixel(140, 120)).name() != _zwart and QColor(_r.pixel(140, 41)).name() == _zwart,
      "the result: the ellipse merged in at photo pixels (its left and top edge black, its middle not)")
klopt(QColor(_r.pixel(200, 260)).name() == _rood and QColor(_r.pixel(350, 256)).name() == _rood
      and QColor(_r.pixel(200, 250)).name() != _rood,
      "the result: the red arrow along y=260, with a head at its end")
if FOTO:
    laag.grab().save(f"{FOTO}/knip-tekenen.png")
_scherm = laag.grab().toImage()
_buiten = QColor(_scherm.pixel(int(330 * _scherm.devicePixelRatio()), int(180 * _scherm.devicePixelRatio())))
klopt(len(kp.lijnen) == 3 and not (_buiten.red() > 150 and _buiten.green() < 80),
      f"drawing is clipped to the selection on the frozen screen ({_buiten.name()})")
QTest.keyClick(laag, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
klopt(len(kp.lijnen) == 2 and laag.werkbalk.knop_opnieuw.isEnabled(), "Ctrl+Z takes the last stroke away")
QTest.keyClick(laag, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
klopt(len(kp.lijnen) == 3, "Ctrl+Y puts it back")
_n = len(kp.lijnen)
QTest.mouseDClick(laag, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(200, 160))
wacht(30)
klopt(len(uitkomst) == 1 and uitkomst[0][1] == "done" and len(kp.lijnen) == _n,
      "a double-click inside finishes (without leaving a dot from its first click)")

# Save as… (Ctrl+S): the frozen screen steps aside for the file chooser; cancelled, it is back as it was.
import types  # noqa: E402

_gekozen = [""]
_kiezer_vragen: list = []
sys.modules["bugos_kiezer"] = types.SimpleNamespace(
    bewaar_als=lambda *a, **k: _kiezer_vragen.append(a) or _gekozen[0])
uitkomst.clear()
kp = knip.Knipper(nep_foto(), vang)
kp.toon()
wacht(50)
laag = kp.lagen[0]
sleep_(laag, (100, 100), (200, 150))
QTest.keyClick(laag, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
wacht(30)
klopt(len(_kiezer_vragen) == 1 and not uitkomst and laag.isVisible() and kp.sel == QRectF(100, 100, 100, 50)
      and Path(_kiezer_vragen[0][2]).parent == _m,
      "Save as… cancelled: the frozen screen is back with the selection (the chooser started in Screenshots)")
_gekozen[0] = str(TMP / "mijn knipsel")
kp.opslaan_als()
wacht(30)
klopt(len(uitkomst) == 1 and uitkomst[0][1] == "saved" and uitkomst[0][2] == TMP / "mijn knipsel.png"
      and QImage(str(TMP / "mijn knipsel.png")).size().toTuple() == (200, 100) and not kp.lagen,
      f"Save as…: written where you chose (.png added), then done ({uitkomst[:1]})")
del sys.modules["bugos_kiezer"]

# ------------------------------------------------------------------------------------------------ het tekenvel
bw = knip.Bewerker()
knipsel = nep_foto(1.0).copy(0, 0, 400, 300)
bw.zet_knipsel(knipsel, 1.0)
bw.resize(900, 640)
bw.show()
wacht(100)
_bewaard = sorted(_m.glob("Schermafbeelding *.png"))
klopt(len(_bewaard) == 1 and QImage(str(_bewaard[0])).size() == knipsel.size(),
      f"meteen bewaard in Afbeeldingen > Schermafbeeldingen ({[p.name for p in _bewaard]})")
klopt(QApplication.clipboard().image().size() == knipsel.size() and "Gekopieerd en bewaard" in bw.melding.text(),
      "meteen op het klembord, en dat staat eronder")
doek = bw.doek
v = doek.vak()
klopt(v.width() == 400 and v.height() == 300, f"een klein knipsel staat op ware grootte (niet uitgerekt) ({v.width():.0f}x{v.height():.0f})")

# The tool bar is the window's own 44 px title bar (design step 12): New on the left, the tools in the middle,
# Save as… and only close on the right, no hairline, no separate tool row.
from bugos_ui import TitleBar  # noqa: E402

_bar = bw.titlebar
_pil = bw.findChild(QFrame, "nieuwpil")
_pen = bw.gereedschap["pen"]
klopt(isinstance(_bar, TitleBar) and _bar.height() == 44 and not _bar.line and _bar.mapTo(bw, QPoint(0, 0)) == QPoint(0, 0),
      f"the bar is a 44 px TitleBar at the top without a hairline ({_bar.height()})")
klopt(bw.findChild(QFrame, "werkbalk") is None, "no separate tool row any more")
_pp = _pil.mapTo(bw, QPoint(0, 0))
klopt((_pp.x(), _pp.y(), _pil.height()) == (10, 7, 30), f"New sits 10 px from the left, 30 high, centred ({_pp.x()},{_pp.y()},{_pil.height()})")
_tools = [_pen.mapTo(bw, QPoint(0, 0)).x(), bw.knop_opnieuw.mapTo(bw, QPoint(0, 0)).x() + bw.knop_opnieuw.width()]
_opslaan_x = [k for k in _bar.right_zone.findChildren(QPushButton)
              if k.property("rol") == "opslaanals"][0].mapTo(bw, QPoint(0, 0)).x()
_vrij = (_pp.x() + _pil.width(), _opslaan_x)
klopt(abs((_tools[0] + _tools[1]) / 2 - sum(_vrij) / 2) <= 1,
      f"the tools, colours, undo and redo are centred between New and Save as… (the canvas' flex-grow middle) "
      f"({_tools}, room {_vrij})")
klopt(_pen.size().toTuple() == (34, 30) and bw.knop_ongedaan.size().toTuple() == (30, 30),
      f"tool cells 34x30, undo and redo 30x30 ({_pen.size().toTuple()}, {bw.knop_ongedaan.size().toTuple()})")
klopt(_bar.window_buttons.buttons() == [_bar.window_buttons.close_], "only a close button")
_wk = _bar.window_buttons.mapTo(bw, QPoint(0, 0))
klopt(_wk.x() + _bar.window_buttons.width() == bw.width() - 6 and _wk.y() == 9,
      f"close sits flush right, 6 px in, and centred in the bar ({_wk.x()},{_wk.y()})")
_opslaan = [k for k in _bar.right_zone.findChildren(QPushButton) if k.property("rol") == "opslaanals"]
klopt(len(_opslaan) == 1 and _opslaan[0].mapTo(bw, QPoint(0, 0)).x() + _opslaan[0].width() <= _wk.x(),
      "Save as… sits in the bar, just before close")
klopt(doek.mapTo(bw, QPoint(0, 0)).y() == 44, f"the snip starts right under the bar ({doek.mapTo(bw, QPoint(0, 0)).y()})")


def _bar_parts() -> list[tuple[str, QRect]]:
    """Every control of the bar as (name, rectangle in the window): New, the tools, the colour dots, undo, redo,
    Save as… and close."""
    delen = [("new", _pil)] + [(n, k) for n, k in bw.gereedschap.items()]
    delen += [(f"dot {i}", k) for i, k in enumerate(bw.kleur_knoppen)]
    delen += [("undo", bw.knop_ongedaan), ("redo", bw.knop_opnieuw), ("save as", _opslaan[0]),
              ("close", _bar.window_buttons.close_)]
    return [(n, QRect(k.mapTo(bw, QPoint(0, 0)), k.size())) for n, k in delen]


# The window is never narrower than the bar: before the bar took the tools, the window's layout kept it wide enough;
# now the bar's minimum does. At the minimum width nothing overlaps and every control keeps its size.
klopt(bw.minimumSizeHint().width() >= _bar.sizeHint().width() and bw.minimumWidth() >= _bar.sizeHint().width(),
      f"the window's minimum width is at least the bar's natural width ({bw.minimumSizeHint().width()}, "
      f"{bw.minimumWidth()}, bar {_bar.sizeHint().width()})")
_breed = bw.size()
bw.resize(320, 400)
wacht(50)
_delen = _bar_parts()
_overlap = [(a, b) for i, (a, ra) in enumerate(_delen) for b, rb in _delen[i + 1:] if ra.intersects(rb)]
klopt(bw.width() == bw.minimumWidth() and not _overlap
      and all(k.size().toTuple() == (24, 24) for k in bw.kleur_knoppen)
      and _pen.size().toTuple() == (34, 30) and bw.knop_ongedaan.size().toTuple() == (30, 30)
      and _delen[-1][1].right() + 1 == bw.width() - 6,
      f"at its minimum width ({bw.width()} px) no tool, dot or button overlaps another and none shrinks ({_overlap})")
bw.resize(_breed)
wacht(50)


def punt(bx: float, by: float) -> QPoint:
    """Een plek in het knipsel (beeldpunten) als plek in het doek."""
    return QPoint(int(v.x() + bx * v.width() / knipsel.width()), int(v.y() + by * v.height() / knipsel.height()))


QTest.mousePress(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(20, 250))
for x in range(30, 300, 15):
    QTest.mouseMove(doek, punt(x, 250))
QTest.mouseRelease(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(300, 250))
wacht(600)
_na = QImage(str(_bewaard[0]))
klopt(len(doek.lijnen) == 1 and QColor(_na.pixel(150, 250)).name() == knip.PEN_KLEUREN[0].lower()
      and QColor(QApplication.clipboard().image().pixel(150, 250)).name() == knip.PEN_KLEUREN[0].lower(),
      "met de pen tekenen: het bewaarde bestand en het klembord zijn vanzelf bijgewerkt")
klopt(bw.knop_ongedaan.isEnabled() and not bw.knop_opnieuw.isEnabled(), "ongedaan maken kan, opnieuw nog niet")
QTest.keyClick(bw, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
wacht(50)
klopt(not doek.lijnen and bw.knop_opnieuw.isEnabled(), "Ctrl+Z haalt de lijn weg")
QTest.keyClick(bw, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
wacht(50)
klopt(len(doek.lijnen) == 1, "Ctrl+Y zet hem terug")
bw.kies_gereedschap("markeer")
klopt(bw.gereedschap["markeer"].isChecked() and any(k.isChecked() and k.property("kleur") == knip.PEN_KLEUREN[3]
                                                     for k in bw.kleur_knoppen),
      "markeerstift: geel, en die kleur is gekozen")
QTest.mousePress(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(30, 60))
QTest.mouseMove(doek, punt(200, 60))
QTest.mouseRelease(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(200, 60))
klopt(len(doek.lijnen) == 2 and doek.lijnen[1]["dikte"] >= doek.lijnen[0]["dikte"] * 4, "de markeerstift is breed")
if FOTO:
    bw.grab().save(f"{FOTO}/knip-bewerker.png")
bw.kies_gereedschap("gum")
QTest.mouseClick(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(150, 250))
klopt(len(doek.lijnen) == 1 and doek.lijnen[0]["soort"] == "markeer", "de gum haalt de lijn weg waar je op klikt")
klopt(all(not k.isEnabled() for k in bw.kleur_knoppen), "met de gum zijn de kleuren uit")
bw.kies_gereedschap("rechthoek")
klopt(bw.gereedschap["rechthoek"].isChecked() and all(k.isEnabled() for k in bw.kleur_knoppen),
      "rectangle: a tool of its own, with the colours")
QTest.mousePress(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(40, 120))
for x, y in ((80, 150), (120, 170), (160, 200)):
    QTest.mouseMove(doek, punt(x, y))
QTest.mouseRelease(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(160, 200))
_rh = doek.samengevoegd()
klopt(len(doek.lijnen) == 2 and doek.lijnen[1]["soort"] == "rechthoek" and len(doek.lijnen[1]["punten"]) == 2
      and QColor(_rh.pixel(40, 160)).name() == knip.PEN_KLEUREN[0].lower()
      and QColor(_rh.pixel(100, 160)).name() != knip.PEN_KLEUREN[0].lower(),
      "rectangle: dragging draws an open red rectangle from corner to corner")
bw.kies_gereedschap("gum")
QTest.mouseClick(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(100, 160))
klopt(len(doek.lijnen) == 2, "the eraser inside a rectangle does nothing")
QTest.mouseClick(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(160, 160))
klopt(len(doek.lijnen) == 1 and doek.lijnen[0]["soort"] == "markeer", "the eraser on its side removes the rectangle")

# The editor has the same drawing tools as the frozen screen: the circle and the arrow too.
bw.kies_gereedschap("ellips")
QTest.mousePress(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(200, 100))
QTest.mouseMove(doek, punt(300, 200))
QTest.mouseRelease(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(300, 200))
bw.kies_gereedschap("pijl")
QTest.mousePress(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(20, 280))
QTest.mouseMove(doek, punt(180, 280))
QTest.mouseRelease(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(180, 280))
_rh = doek.samengevoegd()
klopt([n for n in bw.gereedschap] == ["pen", "markeer", "rechthoek", "ellips", "pijl", "gum"]
      and [ln["soort"] for ln in doek.lijnen[-2:]] == ["ellips", "pijl"]
      and QColor(_rh.pixel(200, 150)).name() == knip.PEN_KLEUREN[0].lower()
      and QColor(_rh.pixel(250, 150)).name() != knip.PEN_KLEUREN[0].lower()
      and QColor(_rh.pixel(100, 280)).name() == knip.PEN_KLEUREN[0].lower(),
      "the editor: circle and arrow as well (the same tools as the frozen screen), drawn into the snip")
bw.kies_gereedschap("gum")
QTest.mouseClick(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(250, 150))
_voor = len(doek.lijnen)
QTest.mouseClick(doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, punt(200, 150))
klopt(_voor == 3 and len(doek.lijnen) == 2 and all(ln["soort"] != "ellips" for ln in doek.lijnen),
      "the eraser: inside a circle nothing, on its outline the circle goes")
bw.kies_gereedschap("pen")
if FOTO:
    bw.kies_gereedschap("ellips")
    bw.grab().save(f"{FOTO}/knip-bewerker-gereedschap.png")
wacht(600)    # its last change is saved and copied after 0.4 s
bw.close()

# ------------------------------------------------------------------------------------------- the whole flow
from PySide6.QtCore import QObject, Signal  # noqa: E402


class NepMelder(QObject):
    """A fake notification service: records the cards, gives them a number (or 0: no service)."""

    action_invoked = Signal(int, str)
    closed = Signal(int, int)

    def __init__(self, nummer: int = 41):
        super().__init__()
        self.nummer = nummer
        self.kaarten: list[tuple] = []
        self.dicht: list[int] = []

    def notify(self, app_name, title, body, hints, actions):
        self.kaarten.append((app_name, title, body, dict(hints), list(actions)))
        return self.nummer

    def close(self, note_id):
        self.dicht.append(note_id)


_gestopt: list[bool] = []
app.quit = lambda: _gestopt.append(True)
_bron = TMP / "bureaublad.png"
nep_foto(2.0).save(str(_bron))
os.environ["BUGOS_KNIP_BRON"] = str(_bron)
_melder = NepMelder()
knip.ACTIEF["notices"] = knip.Notices(_melder)


def bewerkers() -> list:
    return [w for w in QApplication.topLevelWidgets() if isinstance(w, knip.Bewerker) and w.isVisible()]


def nieuwe_knip() -> knip.Knipper:
    knip.knippen(None)
    wacht(50)
    return knip.ACTIEF["knipper"]


# Esc after choosing a part: nothing saved, nothing copied, no notification.
QApplication.clipboard().setText("iets anders")
_bestanden = set(_m.glob("*.png"))
kp = nieuwe_knip()
sleep_(kp.lagen[0], (100, 100), (200, 150))
QTest.keyClick(kp.lagen[0], Qt.Key.Key_Escape)
wacht(30)
klopt(set(_m.glob("*.png")) == _bestanden and QApplication.clipboard().text() == "iets anders"
      and not _melder.kaarten and not bewerkers() and "knipper" not in knip.ACTIEF,
      "Esc after choosing a part: nothing saved, nothing copied, no notification, no editor")

# Done: clipboard, a new file in Screenshots, the notification; no editor.
_gestopt.clear()
kp = nieuwe_knip()
sleep_(kp.lagen[0], (100, 100), (200, 150))
kp.kies_gereedschap("ellips")
sleep_(kp.lagen[0], (110, 110), (190, 140))
QTest.keyClick(kp.lagen[0], Qt.Key.Key_Return)
wacht(50)
_nieuw = sorted(set(_m.glob("*.png")) - _bestanden)
_bestand = _nieuw[0] if _nieuw else None
klopt(len(_nieuw) == 1 and QImage(str(_bestand)).size().toTuple() == (200, 100)
      and QApplication.clipboard().image().size().toTuple() == (200, 100),
      f"Done: on the clipboard and in a new file in Screenshots, with the circle in it ({[p_.name for p_ in _nieuw]}, "
      f"{QImage(str(_bestand)).size().toTuple() if _bestand else None}, {QApplication.clipboard().image().size().toTuple()})")
klopt(not bewerkers() and not kp.lagen, "Done opens NO editor (and the frozen screen is gone)")
_kaart = _melder.kaarten[0] if _melder.kaarten else ("", "", "", {}, [])
klopt(len(_melder.kaarten) == 1 and _kaart[1] == "Schermafbeelding" and "Klik om te bewerken" in _kaart[2]
      and _kaart[3].get("image-path") == str(_bestand) and _kaart[3].get("desktop-entry") == "bugos-knip"
      and _kaart[4][0::2] == ["default", "edit", "folder"] and _kaart[4][3] == "Bewerken" and _kaart[4][5] == "Map openen",
      f"... and a 'Screenshot' notification: thumbnail, click = edit, buttons Edit and Open folder ({_kaart})")
_levensduur = knip.lifetime()
klopt(not _gestopt and _levensduur.cap.isActive() and knip.ACTIEF["notices"].pending == {41: _bestand},
      f"the process stays while its notification can be clicked (at most an hour) "
      f"({_gestopt}, {_levensduur.cap.isActive()}, {knip.ACTIEF['notices'].pending})")
# A card that expired stays in the notification centre of the BugOS shell, where a click still reaches us.
_melder.closed.emit(41, 1)
klopt(41 in knip.ACTIEF["notices"].pending, "an expired notification (reason 1) can still be clicked: it stays pending")
_melder.action_invoked.emit(99, "default")
klopt(not bewerkers(), "a click on another program's card does nothing here")
_melder.action_invoked.emit(41, "default")
wacht(50)
_bw = bewerkers()
klopt(len(_bw) == 1 and _bw[0].pad == _bestand and _bw[0].doek.beeld.size().toTuple() == (200, 100)
      and not knip.ACTIEF["notices"].pending,
      f"clicking the notification opens the editor on that file ({_bw[0].pad if _bw else None})")
_bw = _bw[0] if _bw else knip.Bewerker()
_doek, _v = _bw.doek, _bw.doek.vak()
QTest.mousePress(_doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(_v.x() + 10), int(_v.y() + 90)))
QTest.mouseMove(_doek, QPoint(int(_v.x() + 90), int(_v.y() + 90)))
QTest.mouseRelease(_doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(_v.x() + 90), int(_v.y() + 90)))
wacht(600)
_scale = 200 / _v.width()
klopt(sorted(set(_m.glob("*.png")) - _bestanden) == [_bestand]
      and QColor(QImage(str(_bestand)).pixel(int(50 * _scale), int(90 * _scale))).name() == knip.PEN_KLEUREN[0].lower(),
      "drawing in that editor saves into the same file (and copies it again)")
_bw.close()
wacht(20)

# 'Edit' on the toolbar: the editor right away (for those who want it), no notification.
_melder.kaarten.clear()
kp = nieuwe_knip()
sleep_(kp.lagen[0], (100, 100), (200, 150))
kp.lagen[0].werkbalk.knop_bewerk.click()
wacht(50)
klopt(len(bewerkers()) == 1 and bewerkers()[0].doek.beeld.size().toTuple() == (200, 100) and not _melder.kaarten,
      "'Edit' on the toolbar opens the full editor with the snip (and no notification)")
_bw = bewerkers()[0]

# 'New' in an open editor: the new snip goes into that editor, as before (no notification).
_bw.nieuw_knipsel = lambda sec: knip.knippen(_bw)
_bw.hide()
knip.knippen(_bw)
wacht(50)
kp = knip.ACTIEF["knipper"]
sleep_(kp.lagen[0], (50, 50), (150, 80))
QTest.keyClick(kp.lagen[0], Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
wacht(50)
klopt(_bw.isVisible() and _bw.doek.beeld.size().toTuple() == (200, 60) and not _melder.kaarten,
      "'New' from the editor: the new snip (Ctrl+C) loads into that editor, no notification")
_bw.close()

# No notification service: no crash, no editor; the snip is still copied and saved.
knip.ACTIEF["notices"] = knip.Notices(NepMelder(0))
_aantal = len(list(_m.glob("*.png")))
kp = nieuwe_knip()
sleep_(kp.lagen[0], (100, 100), (200, 150))
kp.klaar_knop()
wacht(30)
klopt(len(list(_m.glob("*.png"))) == _aantal + 1 and not bewerkers() and not knip.ACTIEF["notices"].pending,
      "without a notification service: copied and saved all the same, no editor, nothing pending")
_zonder_bus = knip.DesktopNotifier()
klopt(_zonder_bus.notify("x", "y", "z", {}, ["default", "Edit"]) == 0,
      "DesktopNotifier without a (reachable) notification service: notify gives 0, no crash")

# bugos-knip --bewerk PATH opens the editor on that picture.
_bw = knip.bewerk(_bestand)
klopt(_bw is not None and _bw.isVisible() and _bw.pad == _bestand and _bw in knip.BEWERKERS,
      "bewerk(PATH) (bugos-knip --bewerk PATH) opens the editor on that file")
klopt(knip.bewerk(_bestand) is _bw, "... and a second time brings that same editor to the front")
_bw.close()
klopt(knip.bewerk(TMP / "bestaat-niet.png") is None, "bewerk() of a file that is not a picture: no editor")

_r = subprocess.run([sys.executable, str(ROOT / "system_files/usr/bin/bugos-knip"), "--bewerk", str(TMP / "weg.png")],
                    capture_output=True, text=True, timeout=60, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
klopt(_r.returncode == 0 and "cannot open" in _r.stderr,
      f"bugos-knip --bewerk with a missing file says so and stops ({_r.returncode}, {_r.stderr.strip()[-80:]})")

# ------------------------------------------------------------------------------------------- how long it stays


class NepKlembord:
    def __init__(self, van_ons: bool):
        self.van_ons = van_ons

    def ownsClipboard(self) -> bool:  # noqa: N802
        return self.van_ons


_melder = NepMelder(7)
knip.ACTIEF["notices"] = knip.Notices(_melder)
_lt = knip.Lifetime(app)
knip.ACTIEF["lifetime"] = _lt
_lt.clipboard = NepKlembord(False)
_gestopt.clear()
_lt.check()
klopt(_gestopt == [True], "lifetime: no window, not the clipboard, no notification: it stops at once")
_gestopt.clear()
_lt.clipboard = NepKlembord(True)
_lt.check()
klopt(not _gestopt and _lt.cap.isActive() and _lt.cap.interval() == 60 * 60 * 1000,
      "lifetime: it owns the clipboard: it stays, at most an hour")
_lt.cap.stop()
_lt.clipboard = NepKlembord(False)
knip.ACTIEF["notices"].show(_bestand)
_lt.check()
klopt(not _gestopt and _lt.cap.isActive(), "lifetime: its notification can still be clicked: it stays")
_melder.closed.emit(7, 3)
klopt(_gestopt == [True] and not knip.ACTIEF["notices"].pending,
      "lifetime: the notification closed by the service (reason 3): it stops")
_gestopt.clear()
knip.ACTIEF["notices"].show(_bestand)
_open = knip.Bewerker()
_open.show()
_lt.expire()
klopt(not _gestopt and knip.ACTIEF["notices"].pending, "lifetime: after the hour, but a window is open: it waits")
_open.close()
_lt.expire()
klopt(_gestopt == [True] and _melder.dicht == [7] and not knip.ACTIEF["notices"].pending,
      "lifetime: after the hour it closes its notification (no dead card left behind) and stops")
_lt.cap.stop()

# --------------------------------------------------------------------- the real D-Bus notifier against a fake service
# On the private session bus of this test (when dbus-daemon is there): a fake org.freedesktop.Notifications (as strict
# about types as the BugOS shell, which also uses QtDBus) answers Notify and clicks 'Edit' itself.
NEP_DIENST = '''
import json, sys
from PySide6.QtCore import ClassInfo, QCoreApplication, QObject, QTimer, Signal, Slot
from PySide6.QtDBus import QDBusAbstractAdaptor, QDBusConnection


@ClassInfo({"D-Bus Interface": "org.freedesktop.Notifications"})
class Service(QDBusAbstractAdaptor):
    ActionInvoked = Signal("uint", str)
    NotificationClosed = Signal("uint", "uint")

    @Slot(str, "uint", str, str, str, "QStringList", "QVariantMap", int, result="uint")
    def Notify(self, app, replaces, icon, title, body, actions, hints, timeout):
        print(json.dumps({"notify": [app, replaces, icon, title, body, list(actions), dict(hints), timeout]}), flush=True)
        QTimer.singleShot(100, lambda: self.ActionInvoked.emit(5, "edit"))
        return 5

    @Slot("uint")
    def CloseNotification(self, note_id):
        print(json.dumps({"close": note_id}), flush=True)


app = QCoreApplication([])
owner = QObject()
service = Service(owner)
bus = QDBusConnection.sessionBus()
bus.registerObject("/org/freedesktop/Notifications", owner, QDBusConnection.RegisterOption.ExportAdaptors)
bus.registerService("org.freedesktop.Notifications")
QTimer.singleShot(30000, app.quit)
app.exec()
'''
if BUS_PID:
    import json  # noqa: E402

    (TMP / "nep_dienst.py").write_text(NEP_DIENST)
    _dienst = subprocess.Popen([sys.executable, str(TMP / "nep_dienst.py")], stdout=subprocess.PIPE, text=True,
                               env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    _echt = knip.DesktopNotifier()
    for _i in range(100):
        if _echt._service() is not None:
            break
        wacht(100)
    _geopend: list = []
    _echte_meldingen = knip.Notices(_echt, open_editor=_geopend.append)
    _id = _echte_meldingen.show(_bestand)
    for _i in range(50):
        if _geopend:
            break
        wacht(50)
    _echt.close(_id)
    _dienst.terminate()
    _regels = [json.loads(r_) for r_ in _dienst.communicate(timeout=10)[0].splitlines() if r_.startswith("{")]
    _notify = next((r_["notify"] for r_ in _regels if "notify" in r_), None)
    klopt(_id == 5 and _notify is not None and _notify[1] == 0 and _notify[3] == "Schermafbeelding"
          and _notify[6].get("image-path") == str(_bestand) and _notify[5][0::2] == ["default", "edit", "folder"],
          f"D-Bus: Notify reaches the service with the right types (replaces_id as uint) and hints ({_notify})")
    klopt(_geopend == [_bestand], "D-Bus: the service's ActionInvoked ('Edit') opens the editor on that file")
    klopt({"close": 5} in _regels, "D-Bus: CloseNotification reaches the service (as uint)")
else:
    print("SKIP  D-Bus round trip: no dbus-daemon here")

# ------------------------------------------------------------------------------------------------ vastleggen
desk = (ROOT / "system_files/usr/share/applications/bugos-knip.desktop").read_text()
stijl = (ROOT / "build_files/style.sh").read_text()
klopt("X-KDE-Shortcuts=Print,Meta+Shift+S" in desk and "Exec=bugos-knip" in desk and "Name[nl]=Knipprogramma" in desk,
      "bugos-knip.desktop: Print Screen en Windows+Shift+S, 'Knipprogramma'")
klopt("bugos-task-manager bugos-files bugos-settings bugos-knip" in stijl
      and "X-KDE-Shortcuts=Print,Meta+Shift+S$//" in stijl and "verberg org.kde.spectacle.desktop" in stijl,
      "bij het bouwen: de sneltoets via kglobalaccel, Spectacle zonder Print en uit het startmenu")
klopt((ROOT / "system_files/usr/share/icons/BugOS/apps/scalable/bugos-knip.svg").is_file(), "het eigen pictogram")

if BUS_PID:
    try:
        os.kill(BUS_PID, signal.SIGTERM)
    except OSError:
        pass
shutil.rmtree(TMP, ignore_errors=True)
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.stdout.flush()
os._exit(1 if fouten else 0)
