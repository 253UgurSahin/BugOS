#!/usr/bin/env python3
"""Test van het Knipprogramma (bugos-knip): knippen, tekenen, bewaren, klembord. Zonder Spectacle: een nep-foto.

Also the Lightshot-style flow: the selection stays with a toolbar, drawing on the frozen screen (in photo pixels),
Done copies, saves and shows a 'Screenshot' notification (a fake one) instead of opening the editor, a click on it
opens the editor, bugos-knip --bewerk PATH, and how long the process stays. With dbus-daemon, the D-Bus notifier
is also checked against a fake notification service on a private session bus.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_knip.py   (met BUGOS_KNIP_FOTO=<map>: ook foto's)
"""
from __future__ import annotations

import errno
import importlib.machinery
import importlib.util
import json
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
import hostile_pictures as hostile  # noqa: E402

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

import gc  # noqa: E402

import shiboken6  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice, QPoint, QPointF, QRect, QRectF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFrame, QMenu, QPushButton  # noqa: E402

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


def capture(image, action="done", path=None) -> None:
    uitkomst.append((image, action, path))


def drag(layer, start: tuple[int, int], end: tuple[int, int], steps: int = 4) -> None:
    """Drag with the left button on a Laag from start to end (screen pixels of that Laag)."""
    QTest.mousePress(layer, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(*start))
    for i in range(1, steps + 1):
        QTest.mouseMove(layer, QPoint(start[0] + (end[0] - start[0]) * i // steps,
                                      start[1] + (end[1] - start[1]) * i // steps))
        wacht(5)
    QTest.mouseRelease(layer, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(*end))
    wacht(20)


kp = knip.Knipper(nep_foto(), capture)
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
_bar = laag.toolbar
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
_tips = [k.toolTip() for k in list(_bar.gereedschap.values()) + [_bar.knop_ongedaan, _bar.save_button,
                                                                 _bar.stop_button, _bar.copy_button]]
klopt(all("(" in tip and ")" in tip for tip in _tips), f"every toolbar button names its key in its tooltip ({_tips})")
_r = kp.resultaat()
klopt((_r.width(), _r.height()) == (200, 100) and QColor(_r.pixel(100, 50)).name() == "#de2f3e",
      f"the snip of (100,100)-(200,150) at 200 %: 200x100 photo pixels, exactly the red block "
      f"({(_r.width(), _r.height())})")
# Before anything is drawn: move it (drag inside) and resize it (a handle).
drag(laag, (150, 125), (170, 135))
klopt(kp.sel == QRectF(120, 110, 100, 50), f"dragging inside the selection (no tool) moves it ({kp.sel})")
drag(laag, (220, 160), (240, 170))
klopt(kp.sel == QRectF(120, 110, 120, 60), f"dragging the bottom-right handle resizes it ({kp.sel})")
drag(laag, (120, 110), (100, 100))
klopt(kp.sel == QRectF(100, 100, 140, 70), f"... and the top-left one too ({kp.sel})")
QTest.keyClick(laag, Qt.Key.Key_Return)
wacht(30)
klopt(len(uitkomst) == 1 and uitkomst[0][1] == "done" and uitkomst[0][0].size().toTuple() == (280, 140)
      and not kp.lagen, f"Enter: done, with the snip; the frozen screen is gone ({uitkomst[:1]})")

# A new drag outside replaces the selection (nothing drawn yet); a click outside keeps it.
uitkomst.clear()
kp = knip.Knipper(nep_foto(), capture)
kp.toon()
wacht(50)
laag = kp.lagen[0]
drag(laag, (50, 50), (150, 120))
QTest.mouseClick(laag, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(300, 300))
wacht(20)
klopt(not uitkomst and kp.sel == QRectF(50, 50, 100, 70), "a click outside the selection keeps it")
drag(laag, (200, 200), (260, 240))
klopt(kp.sel == QRectF(200, 200, 60, 40) and laag.toolbar.isVisible(), f"dragging outside chooses anew ({kp.sel})")
QTest.mouseClick(laag, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(10, 10))
wacht(20)
klopt(kp.sel is None and not laag.toolbar.isVisible() and laag.balk.isVisible() and kp.lagen,
      "right-click before drawing: choose again (the mode bar is back)")
QTest.mouseClick(kp.lagen[0], Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(50, 50))
wacht(30)
klopt(not uitkomst and kp.lagen and kp.sel is None, "a click without dragging snips nothing (the screen stays frozen)")
kp.balk().knoppen["scherm"].click()
klopt(kp.modus == "scherm" and "Klik op een scherm" in kp.balk().uitleg.text(), "'Een scherm': de uitleg zegt 'klik op een scherm'")
QTest.mouseClick(kp.lagen[0], Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(300, 300))
wacht(30)
_wb = kp.lagen[0].toolbar
klopt(not uitkomst and kp.sel == QRectF(kp.lagen[0].rect()) and _wb is not None and _wb.isVisible()
      and QRectF(kp.lagen[0].rect()).contains(QRectF(_wb.geometry())),
      "'One screen': a click selects that whole screen, with the toolbar inside it (there is no room outside)")
kp.finish()
klopt(len(uitkomst) == 1 and uitkomst[0][0].size().toTuple() == (g.width() * 2, g.height() * 2),
      "'One screen': ... and Copy gives that whole screen")

# B530: the same without a mouse, on two screens: the left one blue, the right one brown. (In a program of its own: the
# number of screens is fixed when Qt starts.)
TWO_SCREENS = '''
import importlib.machinery, importlib.util, json, sys
loader = importlib.machinery.SourceFileLoader("knip", sys.argv[1])
knip = importlib.util.module_from_spec(importlib.util.spec_from_loader("knip", loader))
loader.exec_module(knip)
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
app = knip.maak_app("bugos-knip", "bugos-knip", ["test"])
COLOURS = ("#3070c0", "#804020")
photo = QImage(1600, 800, QImage.Format.Format_RGB32)
p = QPainter(photo)
for i, colour in enumerate(COLOURS):
    p.fillRect(800 * i, 0, 800, 800, QColor(colour))
p.end()
said, results, shown = {}, [], []
show = knip.Laag.showFullScreen
knip.Laag.showFullScreen = lambda layer: (shown.append(layer), show(layer))


def frozen():
    k = knip.Knipper(photo, lambda image, *_more: results.append(image))
    k.toon()
    QTest.qWait(100)
    for layer in k.lagen:
        app.sendEvent(layer, QEvent(QEvent.Type.Leave))     # there is no mouse at all
    return k


def press(*keys):
    for key in keys:
        QTest.keyClick(QApplication.focusWidget() or QApplication.activeWindow(), key)
        QTest.qWait(30)


def bright():
    """The screens that are not dimmed (0 is the left one)."""
    seen = [QColor(layer.grab().toImage().pixel(400, 400)).name() for layer in k.lagen]
    return [i for i, colour in enumerate(COLOURS) if colour in seen]


def tab_to(button):
    for _ in range(9):
        if not button.hasFocus():
            press(Qt.Key.Key_Tab)


k = frozen()
said["the bar is on the screen that opens last"] = shown[-1] is k.balk().window()       # (KWin gives that one the keys)
tab_to(k.balk().knoppen["scherm"])
press(Qt.Key.Key_Space)
said["One screen, with Tab and Space"] = [k.modus, bright()]
for key in ("Right", "Right", "Left", "Down", "Up"):
    press(getattr(Qt.Key, "Key_" + key))
    said[f"{len(said)} {key}"] = bright()
QTest.mouseMove(k.lagen[0], QPoint(300, 300))
QTest.mouseMove(k.lagen[0], QPoint(320, 300))
QTest.qWait(30)
said["the mouse moves on the left one"] = bright()
press(Qt.Key.Key_Right, Qt.Key.Key_Return)
said["Right, Enter"] = [k.sel_laag is k.lagen[1], len(results)]
press(Qt.Key.Key_Return)
said["Enter"] = [[image.width(), image.height(), QColor(image.pixel(400, 400)).name()] for image in results]
k = frozen()
press(Qt.Key.Key_Return, Qt.Key.Key_Right)
said["Enter without One screen"] = [k.sel is None, len(results), bright()]
tab_to(k.balk().knoppen["scherm"])
press(Qt.Key.Key_Return)
said["One screen, with Tab and Enter"] = [k.modus, k.sel is None, bright()]
tab_to(next(b for b in k.balk().findChildren(QPushButton) if b.property("rol") == "sluiten"))
press(Qt.Key.Key_Return)
said["the cross, with Tab and Enter"] = [k.sel is None, len(k.lagen), results[1:] == [None]]
print(json.dumps(said))
'''
(TMP / "two.json").write_text(json.dumps({"screens": [
    {"name": n, "x": x, "y": 0, "width": 800, "height": 800, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}
    for n, x in (("left", 0), ("right", 800))]}))
_r = subprocess.run([sys.executable, "-W", "ignore", "-c", TWO_SCREENS, str(ROOT / "system_files/usr/bin/bugos-knip")],
                    env={**os.environ, "QT_QPA_PLATFORM": f"offscreen:configfile={TMP / 'two.json'}"},
                    capture_output=True, text=True, timeout=60)
_said = json.loads(_r.stdout.splitlines()[-1]) if _r.returncode == 0 and _r.stdout.strip() else {"error": _r.stderr[-600:]}
klopt(_said == {"the bar is on the screen that opens last": True, "One screen, with Tab and Space": ["scherm", [0]],
                "2 Right": [1], "3 Right": [0], "4 Left": [1], "5 Down": [0], "6 Up": [1],
                "the mouse moves on the left one": [0], "Right, Enter": [True, 0], "Enter": [[800, 800, "#804020"]],
                "Enter without One screen": [True, 1, []], "One screen, with Tab and Enter": ["scherm", True, [0]],
                "the cross, with Tab and Enter": [True, 0, True]},
      f"B530: 'One screen' without a mouse: the arrow keys go to the next screen, Enter takes it ({_said})")

uitkomst.clear()
kp = knip.Knipper(nep_foto(), capture)
kp.toon()
wacht(50)
kp.balk().knoppen["alles"].click()
klopt(len(uitkomst) == 1 and uitkomst[0][1] == "done" and uitkomst[0][0].size().toTuple() == (g.width() * 2, g.height() * 2)
      and not kp.lagen, "'Everything' finishes at once (no drawing stage)")

uitkomst.clear()
kp = knip.Knipper(nep_foto(), capture)
kp.toon()
wacht(50)
QTest.keyClick(kp.lagen[0], Qt.Key.Key_Escape)
wacht(30)
klopt(uitkomst == [(None, "done", None)] and not kp.lagen, "Esc stops: no snip, the frozen screen is gone")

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
kp = knip.Knipper(nep_foto(), capture)
kp.toon()
wacht(50)
laag = kp.lagen[0]
drag(laag, (g.width() - 120, g.height() - 70), (g.width() - 20, g.height() - 10))
_wb = laag.toolbar
klopt(_wb.isVisible() and QRectF(laag.rect()).contains(QRectF(_wb.geometry()))
      and not QRectF(_wb.geometry()).intersects(kp.sel) and _wb.geometry().bottom() < kp.sel.top(),
      f"on the frozen screen near the bottom-right corner the toolbar flips above the selection and stays on "
      f"screen ({_wb.geometry()}, {kp.sel})")
if FOTO:
    laag.grab().save(f"{FOTO}/knip-werkbalk-hoek.png")
kp.stop()

# ------------------------------------------------------------------------------------- drawing on the frozen screen
uitkomst.clear()
kp = knip.Knipper(nep_foto(), capture)      # 200 %: the photo has twice the pixels of the screen
kp.toon()
wacht(50)
laag = kp.lagen[0]
drag(laag, (100, 100), (300, 250))      # photo (200,200)-(600,500): a snip of 400x300
QTest.keyClick(laag, Qt.Key.Key_C)        # C: the circle
klopt(kp.gereedschap == "ellips" and laag.toolbar.gereedschap["ellips"].isChecked(), "C chooses the circle")


def names(dots) -> list[tuple[str, str]]:
    """What a screen reader says of each colour, and its tooltip."""
    return [(k.accessibleName(), k.toolTip()) for k in dots]


_colours = [(n, n) for n in ("Rood", "Zwart", "Blauw", "Geel")]
klopt(names(laag.toolbar.kleur_knoppen) == _colours,
      f"B529: on the frozen screen every colour has its name, for a screen reader and as tooltip ({names(laag.toolbar.kleur_knoppen)})")
laag.toolbar.kleur_knoppen[1].click()    # black
drag(laag, (120, 120), (220, 200))      # photo (240,240)-(440,400): in the snip (40,40)-(240,200)
_ell = kp.lijnen[-1] if kp.lijnen else {}
klopt(_ell.get("soort") == "ellips" and _ell.get("kleur") == knip.PEN_KLEUREN[1]
      and [p_.toTuple() for p_ in _ell.get("punten", [])] == [(240.0, 240.0), (440.0, 400.0)]
      and _ell.get("dikte") == 8.0,
      f"dragging inside with the circle draws a black ellipse, stored in photo pixels, 8 px thick at 200 % "
      f"({_ell.get('punten')}, {_ell.get('dikte')})")
klopt(kp.handle_at(QPointF(300, 250)) is None and kp.cursor_at(laag, QPointF(10, 10)) == Qt.CursorShape.ArrowCursor,
      "once something is drawn, the selection can no longer be resized")
laag.toolbar.gereedschap["pijl"].click()
drag(laag, (150, 230), (280, 230))      # photo (300,460)-(560,460): in the snip (100,260)-(360,260)
laag.toolbar.gereedschap["pen"].click()
drag(laag, (250, 180), (350, 180))      # a pen line that goes outside the selection: clipped
_r = kp.resultaat()
_black, _red = knip.PEN_KLEUREN[1].lower(), knip.PEN_KLEUREN[0].lower()
klopt(_r.size().toTuple() == (400, 300) and QColor(_r.pixel(41, 120)).name() == _black
      and QColor(_r.pixel(140, 120)).name() != _black and QColor(_r.pixel(140, 41)).name() == _black,
      "the result: the ellipse merged in at photo pixels (its left and top edge black, its middle not)")
klopt(QColor(_r.pixel(200, 260)).name() == _red and QColor(_r.pixel(350, 256)).name() == _red
      and QColor(_r.pixel(200, 250)).name() != _red,
      "the result: the red arrow along y=260, with a head at its end")
if FOTO:
    laag.grab().save(f"{FOTO}/knip-tekenen.png")
_screen_img = laag.grab().toImage()
_outside = QColor(_screen_img.pixel(int(330 * _screen_img.devicePixelRatio()), int(180 * _screen_img.devicePixelRatio())))
klopt(len(kp.lijnen) == 3 and not (_outside.red() > 150 and _outside.green() < 80),
      f"drawing is clipped to the selection on the frozen screen ({_outside.name()})")
QTest.keyClick(laag, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
klopt(len(kp.lijnen) == 2 and laag.toolbar.knop_opnieuw.isEnabled(), "Ctrl+Z takes the last stroke away")
QTest.keyClick(laag, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
klopt(len(kp.lijnen) == 3, "Ctrl+Y puts it back")
_n = len(kp.lijnen)
QTest.mouseDClick(laag, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(200, 160))
wacht(30)
klopt(len(uitkomst) == 1 and uitkomst[0][1] == "done" and len(kp.lijnen) == _n,
      "a double-click inside finishes (without leaving a dot from its first click)")

# Dots clicked on purpose stay when a double-click finishes later: only the double-click's own dot goes.
uitkomst.clear()
kp = knip.Knipper(nep_foto(), capture)
kp.toon()
wacht(50)
laag = kp.lagen[0]
drag(laag, (100, 100), (400, 300))
kp.kies_gereedschap("pen")
for _x, _y in ((150, 250), (250, 200)):
    QTest.mouseClick(laag, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(_x, _y))
    wacht(QApplication.doubleClickInterval() + 200)
_n = len(kp.lijnen)
QTest.mouseDClick(laag, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(350, 250))
wacht(30)
_r = uitkomst[0][0] if uitkomst else QImage()
klopt(_n == 2 and len(kp.lijnen) == 2 and uitkomst and uitkomst[0][1] == "done"
      and QColor(_r.pixel(100, 300)).name() == _red and QColor(_r.pixel(300, 200)).name() == _red,
      f"a double-click keeps the dots you clicked before on purpose ({_n} -> {len(kp.lijnen)}, "
      f"{QColor(_r.pixel(100, 300)).name()}, {QColor(_r.pixel(300, 200)).name()})")

# Enter after clicking a toolbar button with the mouse finishes; it does not press that button again.
uitkomst.clear()
kp = knip.Knipper(nep_foto(), capture)
kp.toon()
wacht(50)
laag = kp.lagen[0]
drag(laag, (100, 100), (400, 300))
QTest.mouseClick(laag.toolbar.gereedschap["ellips"], Qt.MouseButton.LeftButton)
wacht(20)
_focus_after_click = QApplication.focusWidget()
drag(laag, (150, 150), (300, 250))
drag(laag, (160, 160), (290, 240))
drag(laag, (170, 170), (280, 230))
QTest.mouseClick(laag.toolbar.knop_ongedaan, Qt.MouseButton.LeftButton)
wacht(20)
klopt(kp.gereedschap == "ellips" and len(kp.lijnen) == 2
      and not isinstance(_focus_after_click, QPushButton) and not isinstance(QApplication.focusWidget(), QPushButton),
      f"a mouse click on a toolbar button does not take the keyboard focus ({_focus_after_click}, "
      f"{QApplication.focusWidget()})")
QTest.keyClick(QApplication.focusWidget() or laag, Qt.Key.Key_Return)
wacht(30)
klopt(len(uitkomst) == 1 and uitkomst[0][1] == "done" and len(kp.lijnen) == 2 and not kp.lagen,
      f"click Circle, draw, click Undo, then Enter: finished, with both circles left ({uitkomst[:1]}, "
      f"{len(kp.lijnen)})")

# With the keyboard: Tab reaches the toolbar's buttons, Enter presses the one Tab reached, every colour dot shows the
# focus ring, and a press on the frozen screen takes the keys back (Enter finishes again).
uitkomst.clear()
kp = knip.Knipper(nep_foto(), capture)
kp.toon()
wacht(50)
laag = kp.lagen[0]
drag(laag, (100, 100), (400, 300))
QTest.keyClick(laag, Qt.Key.Key_Tab)
wacht(20)
_pen = laag.toolbar.gereedschap["pen"]
_tabbed_to_pen = QApplication.focusWidget() is _pen
QTest.keyClick(_pen, Qt.Key.Key_Return)
klopt(_tabbed_to_pen and kp.gereedschap == "pen" and not uitkomst,
      "Tab reaches the first tool; Enter on it chooses it (no finish)")
_dot = laag.toolbar.kleur_knoppen[2]
for _i in range(12):
    if QApplication.focusWidget() is _dot:
        break
    QTest.keyClick(QApplication.focusWidget() or laag, Qt.Key.Key_Tab)
    wacht(10)
wacht(30)
_dot_img = _dot.grab().toImage()
_dpr = _dot_img.devicePixelRatio()
_corner = QColor(_dot_img.pixel(int(1 * _dpr), int(_dot.height() / 2 * _dpr)))
_accent = QColor(knip.K["accent"])
klopt(QApplication.focusWidget() is _dot and _dot.property("ring") is True
      and abs(_corner.red() - _accent.red()) < 40 and abs(_corner.green() - _accent.green()) < 40,
      f"a colour dot reached with Tab shows the red focus outline ({_corner.name()})")
drag(laag, (200, 200), (250, 220))
QTest.keyClick(QApplication.focusWidget() or laag, Qt.Key.Key_Return)
wacht(30)
klopt(len(uitkomst) == 1 and uitkomst[0][1] == "done" and len(kp.lijnen) == 1,
      "after drawing on the frozen screen, Enter finishes again")

# A selection resized past the screen's edge ends at that edge (not a pixel into the next screen).
uitkomst.clear()
kp = knip.Knipper(nep_foto(), capture)
kp.toon()
wacht(50)
laag = kp.lagen[0]
drag(laag, (g.width() - 300, g.height() - 200), (g.width() - 100, g.height() - 100))
drag(laag, (g.width() - 100, g.height() - 100), (g.width() + 150, g.height() + 150))
klopt(kp.sel.right() == laag.width() and kp.sel.bottom() == laag.height()
      and kp.selection_in_photo(laag, kp.sel)[2:] == (600, 400),
      f"resizing past the screen's edge stops at the edge ({kp.sel}, {kp.selection_in_photo(laag, kp.sel)})")
kp.stop()

# A small selection with a tool chosen: dragging inside draws (it does not grab a handle).
kp = knip.Knipper(nep_foto(), capture)
kp.toon()
wacht(50)
laag = kp.lagen[0]
drag(laag, (100, 100), (116, 116))
kp.kies_gereedschap("pen")
drag(laag, (106, 106), (112, 111))
klopt(len(kp.lijnen) == 1 and kp.sel == QRectF(100, 100, 16, 16),
      f"on a 16 px selection, dragging inside with the pen draws ({len(kp.lijnen)}, {kp.sel})")
drag(laag, (121, 121), (130, 130))
klopt(len(kp.lijnen) == 1 and kp.sel == QRectF(100, 100, 16, 16),
      "... and once drawn, the handles no longer resize it")
kp.stop()

# Save as… (Ctrl+S): the frozen screen steps aside for the file chooser; cancelled, it is back as it was.
import types  # noqa: E402

_chosen = [""]
_chooser_calls: list = []
sys.modules["bugos_kiezer"] = types.SimpleNamespace(
    bewaar_als=lambda *a, **k: _chooser_calls.append(a) or _chosen[0])
uitkomst.clear()
kp = knip.Knipper(nep_foto(), capture)
kp.toon()
wacht(50)
laag = kp.lagen[0]
drag(laag, (100, 100), (200, 150))
QTest.keyClick(laag, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
wacht(30)
klopt(len(_chooser_calls) == 1 and not uitkomst and laag.isVisible() and kp.sel == QRectF(100, 100, 100, 50)
      and Path(_chooser_calls[0][2]).parent == _m,
      "Save as… cancelled: the frozen screen is back with the selection (the chooser started in Screenshots)")
_chosen[0] = str(TMP / "mijn knipsel")
kp.opslaan_als()
wacht(30)
klopt(len(uitkomst) == 1 and uitkomst[0][1] == "saved" and uitkomst[0][2] == TMP / "mijn knipsel.png"
      and QImage(str(TMP / "mijn knipsel.png")).size().toTuple() == (200, 100) and not kp.lagen,
      f"Save as…: written where you chose (.png added), then done ({uitkomst[:1]})")
# B477: a shortcut (a symbolic link) that you choose there stays one, and the picture itself is written, as in Photos.
_chosen[0] = str(TMP / "shortcut.png")
(TMP / "shortcut.png").symlink_to(TMP / "mijn knipsel.png")
kp = knip.Knipper(nep_foto(), capture)
kp.toon()
wacht(50)
drag(kp.lagen[0], (100, 100), (160, 130))
kp.opslaan_als()
_editor = knip.Bewerker()
_editor.zet_knipsel(nep_foto(1.0).copy(0, 0, 40, 30), 1.0)
_sizes = [QImage(str(TMP / "mijn knipsel.png")).size().toTuple(), _editor.opslaan_als(),
          QImage(str(TMP / "mijn knipsel.png")).size().toTuple()]
_editor.close()
for _p in _m.glob("Schermafbeelding *.png"):   # (the editor saved the snip there by itself too)
    _p.unlink()
klopt((TMP / "shortcut.png").is_symlink() and _sizes == [(120, 60), None, (40, 30)],
      f"B477: Save as… over a shortcut writes the picture itself, from the frozen screen and from the editor ({_sizes})")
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
klopt(names(bw.kleur_knoppen) == _colours, f"B529: ... and in the editor ({names(bw.kleur_knoppen)})")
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
from PySide6.QtCore import QEvent, QObject, Signal  # noqa: E402


class FakeNotifier(QObject):
    """A fake notification service: records the cards, gives them a number (or 0: no service)."""

    action_invoked = Signal(int, str)
    closed = Signal(int, int)

    def __init__(self, number: int = 41):
        super().__init__()
        self.number = number
        self.cards: list[tuple] = []
        self.closed_ids: list[int] = []

    def notify(self, app_name, title, body, hints, actions):
        self.cards.append((app_name, title, body, dict(hints), list(actions)))
        return self.number

    def close(self, note_id):
        self.closed_ids.append(note_id)


_quits: list[bool] = []
app.quit = lambda: _quits.append(True)
_source = TMP / "bureaublad.png"
nep_foto(2.0).save(str(_source))
os.environ["BUGOS_KNIP_BRON"] = str(_source)
_notifier = FakeNotifier()
knip.ACTIEF["notices"] = knip.Notices(_notifier)


def editors() -> list:
    return [w for w in QApplication.topLevelWidgets() if isinstance(w, knip.Bewerker) and w.isVisible()]


def new_snip() -> knip.Knipper:
    knip.knippen(None)
    wacht(50)
    return knip.ACTIEF["knipper"]


# Esc after choosing a part: nothing saved, nothing copied, no notification.
QApplication.clipboard().setText("iets anders")
_files = set(_m.glob("*.png"))
kp = new_snip()
drag(kp.lagen[0], (100, 100), (200, 150))
QTest.keyClick(kp.lagen[0], Qt.Key.Key_Escape)
wacht(30)
klopt(set(_m.glob("*.png")) == _files and QApplication.clipboard().text() == "iets anders"
      and not _notifier.cards and not editors() and "knipper" not in knip.ACTIEF,
      "Esc after choosing a part: nothing saved, nothing copied, no notification, no editor")

# Done: clipboard, a new file in Screenshots, the notification; no editor.
_quits.clear()
kp = new_snip()
drag(kp.lagen[0], (100, 100), (200, 150))
kp.kies_gereedschap("ellips")
drag(kp.lagen[0], (110, 110), (190, 140))
QTest.keyClick(kp.lagen[0], Qt.Key.Key_Return)
wacht(50)
_new_files = sorted(set(_m.glob("*.png")) - _files)
_file = _new_files[0] if _new_files else None
klopt(len(_new_files) == 1 and QImage(str(_file)).size().toTuple() == (200, 100)
      and QApplication.clipboard().image().size().toTuple() == (200, 100),
      f"Done: on the clipboard and in a new file in Screenshots, with the circle in it ({[p_.name for p_ in _new_files]}, "
      f"{QImage(str(_file)).size().toTuple() if _file else None}, {QApplication.clipboard().image().size().toTuple()})")
klopt(not editors() and not kp.lagen, "Done opens NO editor (and the frozen screen is gone)")
_card = _notifier.cards[0] if _notifier.cards else ("", "", "", {}, [])
klopt(len(_notifier.cards) == 1 and _card[1] == "Schermafbeelding" and "Klik om te bewerken" in _card[2]
      and _card[3].get("image-path") == str(_file) and _card[3].get("desktop-entry") == "bugos-knip"
      and _card[4][0::2] == ["default", "edit", "folder"] and _card[4][3] == "Bewerken" and _card[4][5] == "Map openen",
      f"... and a 'Screenshot' notification: thumbnail, click = edit, buttons Edit and Open folder ({_card})")
_lifetime = knip.lifetime()
klopt(not _quits and _lifetime.cap.isActive() and knip.ACTIEF["notices"].pending == {41: _file},
      f"the process stays while its notification can be clicked (at most an hour) "
      f"({_quits}, {_lifetime.cap.isActive()}, {knip.ACTIEF['notices'].pending})")
# Its card leaves the screen after six seconds and stays in the notification centre of the BugOS shell, where a click still
# reaches us. The shell says 'closed' (NotificationClosed) only when it leaves the centre.
_notifier.closed.emit(99, 1)
_notifier.action_invoked.emit(99, "default")
klopt(not editors() and 41 in knip.ACTIEF["notices"].pending,
      "another program's card is closed or clicked: nothing happens here, and ours can still be clicked")
_notifier.action_invoked.emit(41, "default")
wacht(50)
_bw = editors()
klopt(len(_bw) == 1 and _bw[0].pad == _file and _bw[0].doek.beeld.size().toTuple() == (200, 100)
      and not knip.ACTIEF["notices"].pending,
      f"clicking the notification opens the editor on that file ({_bw[0].pad if _bw else None})")
_bw = _bw[0] if _bw else knip.Bewerker()
_doek, _v = _bw.doek, _bw.doek.vak()
QTest.mousePress(_doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(_v.x() + 10), int(_v.y() + 90)))
QTest.mouseMove(_doek, QPoint(int(_v.x() + 90), int(_v.y() + 90)))
QTest.mouseRelease(_doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(_v.x() + 90), int(_v.y() + 90)))
wacht(600)
_scale = 200 / _v.width()
klopt(sorted(set(_m.glob("*.png")) - _files) == [_file]
      and QColor(QImage(str(_file)).pixel(int(50 * _scale), int(90 * _scale))).name() == knip.PEN_KLEUREN[0].lower(),
      "drawing in that editor saves into the same file (and copies it again)")
_bw.close()
wacht(20)

# 'Edit' on the toolbar: the editor right away (for those who want it), no notification.
_notifier.cards.clear()
kp = new_snip()
drag(kp.lagen[0], (100, 100), (200, 150))
kp.lagen[0].toolbar.edit_button.click()
wacht(50)
klopt(len(editors()) == 1 and editors()[0].doek.beeld.size().toTuple() == (200, 100) and not _notifier.cards,
      "'Edit' on the toolbar opens the full editor with the snip (and no notification)")
_bw = editors()[0]

# 'New' in an open editor: the new snip goes into that editor, as before (no notification).
_bw.nieuw_knipsel = lambda sec: knip.knippen(_bw)
_bw.hide()
knip.knippen(_bw)
wacht(50)
kp = knip.ACTIEF["knipper"]
drag(kp.lagen[0], (50, 50), (150, 80))
QTest.keyClick(kp.lagen[0], Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
wacht(50)
klopt(_bw.isVisible() and _bw.doek.beeld.size().toTuple() == (200, 60) and not _notifier.cards,
      "'New' from the editor: the new snip (Ctrl+C) loads into that editor, no notification")
_bw.close()

# No notification service: no crash, no editor; the snip is still copied and saved.
knip.ACTIEF["notices"] = knip.Notices(FakeNotifier(0))
_count = len(list(_m.glob("*.png")))
kp = new_snip()
drag(kp.lagen[0], (100, 100), (200, 150))
kp.finish()
wacht(30)
klopt(len(list(_m.glob("*.png"))) == _count + 1 and not editors() and not knip.ACTIEF["notices"].pending,
      "without a notification service: copied and saved all the same, no editor, nothing pending")
_no_bus = knip.DesktopNotifier()
klopt(_no_bus.notify("x", "y", "z", {}, ["default", "Edit"]) == 0,
      "DesktopNotifier without a (reachable) notification service: notify gives 0, no crash")

# bugos-knip --bewerk PATH opens the editor on that picture.
_bw = knip.bewerk(_file)
klopt(_bw is not None and _bw.isVisible() and _bw.pad == _file and _bw in knip.BEWERKERS,
      "bewerk(PATH) (bugos-knip --bewerk PATH) opens the editor on that file")
klopt(knip.bewerk(_file) is _bw, "... and a second time brings that same editor to the front")
_bw.close()
_told = knip.ACTIEF["notices"] = knip.Notices(FakeNotifier(43))
klopt(knip.bewerk(TMP / "bestaat-niet.png") is None, "bewerk() of a file that is not a picture: no editor")
(TMP / "tekst.png").write_text("geen plaatje")
knip.bewerk(TMP / "tekst.png")
_told.pending[43] = _m / "weg.png"
_told.notifier.action_invoked.emit(43, "edit")
_said = [(*card[1:3], card[4]) for card in _told.notifier.cards]
_gone = "is niet gevonden.\nHet bestand is misschien verplaatst of verwijderd."
klopt(_said == [("Openen lukte niet", f"'{_name}' {_why}", []) for _name, _why in (
          ("bestaat-niet.png", _gone), ("tekst.png", "is geen afbeelding."), ("weg.png", _gone))] and not _told.pending,
      f"B714: ... and you hear why, also after a click on the card of a snip that is gone ({_said})")
(TMP / "drawing.png").write_bytes(hostile.svg(1))
klopt(knip.bewerk(TMP / "drawing.png") is None, "B637: nor of a drawing with the name of a picture, which can keep it busy for good")

# Closed right after drawing (sooner than the 0.4 s save): the stroke is saved and copied all the same.
_quick = TMP / "quick.png"
nep_foto(1.0).copy(0, 0, 300, 200).save(str(_quick))
_bw = knip.bewerk(_quick)
_doek, _v = _bw.doek, _bw.doek.vak()
_s = _v.width() / 300
QTest.mousePress(_doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                 QPoint(int(_v.x() + 20 * _s), int(_v.y() + 180 * _s)))
QTest.mouseMove(_doek, QPoint(int(_v.x() + 280 * _s), int(_v.y() + 180 * _s)))
QTest.mouseRelease(_doek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                   QPoint(int(_v.x() + 280 * _s), int(_v.y() + 180 * _s)))
_pending = _bw.bewaar_klok.isActive()
_bw.close()
klopt(_pending and QColor(QImage(str(_quick)).pixel(150, 180)).name() == knip.PEN_KLEUREN[0].lower()
      and QColor(QApplication.clipboard().image().pixel(150, 180)).name() == knip.PEN_KLEUREN[0].lower(),
      "the editor closed within 0.4 s of a stroke: the stroke is in the file and on the clipboard all the same")

# ------------------------------------------------------------------------------------------- the disk is full (B512)
import resource  # noqa: E402


def with_room_for(size: int, work):
    """What work() gives while no file can grow beyond this many bytes: writing stops half-way then, as on a full disk.
    (No .pyc files meanwhile: Python can leave half a one behind.)"""
    room, no_pyc = resource.getrlimit(resource.RLIMIT_FSIZE), sys.dont_write_bytecode
    sys.stdout.flush()
    sys.dont_write_bytecode = True
    resource.setrlimit(resource.RLIMIT_FSIZE, (size, room[1]))
    try:
        return work()
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, room)
        sys.dont_write_bytecode = no_pyc


def noise(width: int, height: int) -> QImage:
    """A picture that cannot be made smaller: 4 bytes for a pixel, also as a PNG."""
    return QImage(os.urandom(width * height * 4), width, height, QImage.Format.Format_RGB32).copy()


def stroke(editor, y: int) -> None:
    """Draw a red line over the whole width of the picture, y pixels from its top."""
    canvas, box = editor.doek, editor.doek.vak()
    scale = box.width() / canvas.beeld.width()
    ends = [QPoint(int(box.x() + x), int(box.y() + y * scale)) for x in (2, box.width() - 2)]
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, ends[0])
    QTest.mouseMove(canvas, ends[1])
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, ends[1])


def red_lines(picture: QImage, *heights: int) -> list[bool]:
    return [QColor(picture.pixel(picture.width() // 2, y)).name() == knip.PEN_KLEUREN[0].lower() for y in heights]


_asked: list[tuple] = []
_answer = [False]
_real_question = knip.bugos_ui.vraag_ja
knip.bugos_ui.vraag_ja = lambda _parent, *words, **_options: _asked.append(words) or _answer[0]
_shot = _m / "Schermafbeelding vol.png"
noise(200, 150).save(str(_shot))
_before = _shot.read_bytes()
_bw = knip.bewerk(_shot)
wacht(50)
stroke(_bw, 30)
with_room_for(8192, lambda: wacht(600))
_label = (_bw.toast.isVisible(), _bw.toast.vink.isVisible(), _bw.melding.text())
klopt(_shot.read_bytes() == _before and _label == (True, False, "Gekopieerd (bewaren lukte niet; kies Opslaan als…)")
      and not [p_.name for p_ in _m.iterdir() if p_.name.startswith(".")] and red_lines(QApplication.clipboard().image(), 30) == [True],
      f"B512: drawing on a full disk: the picture that was there stays whole, and the editor says that it was not saved {_label}")
stroke(_bw, 70)
wacht(600)
klopt(red_lines(QImage(str(_shot)), 30, 70) == [True, True] and _bw.toast.vink.isVisible()
      and "Gekopieerd en bewaard" in _bw.melding.text(),
      f"B512: ... and with room again, the next stroke saves them both ({_bw.melding.text()!r})")
_before = _shot.read_bytes()
stroke(_bw, 110)
with_room_for(8192, _bw.close)
_stays = (_bw.isVisible(), [words[0] for words in _asked])
with_room_for(8192, lambda: (_bw.nieuw_knipsel(0), wacht(500)))
_stays += (_bw.isVisible(), "knipper" in knip.ACTIEF, len(_asked))
klopt(_stays == (True, ["Wijzigingen weggooien?"], True, False, 2) and _shot.read_bytes() == _before,
      f"B512: closing it, or New, right after a stroke that cannot be saved: it asks first {_stays}")
_answer[0] = True
with_room_for(8192, _bw.close)
klopt(not _bw.isVisible() and len(_asked) == 3 and _shot.read_bytes() == _before, "B512: ... and closes when you say that it may go")
_bw = knip.bewerk(_shot)
stroke(_bw, 110)
with_room_for(8192, lambda: wacht(600))
_bw.close()
klopt(not _bw.isVisible() and len(_asked) == 3 and red_lines(QImage(str(_shot)), 110) == [True],
      "B512: ... and does not ask when it can be saved after all")
# A new snip: nothing half in Screenshots, and what does not fit is never called saved. (Of a small picture Qt writes the
# last bytes when it closes the file, and does not look whether that went well.)
_files = set(_m.iterdir())
_saved = [with_room_for(size, lambda side=side: knip.save_snip(noise(side, side))) for side, size in ((100, 8192), (10, 300))]
klopt(_saved == [None, None] and set(_m.iterdir()) == _files, f"B512: a new snip that does not fit leaves nothing behind {_saved}")
_bw = knip.Bewerker()
with_room_for(8192, lambda: _bw.zet_knipsel(noise(200, 150), 1.0))
knip.toon_bewerker(_bw)
_bw.hide()
knip.knippen(_bw)
wacht(50)
QTest.keyClick(knip.ACTIEF["knipper"].lagen[0], Qt.Key.Key_Escape)
wacht(30)
klopt(_bw.isVisible(), "B512: New and then Esc: the snip that could not be saved comes back")
_asked.clear()
_bw.close()
klopt(not _bw.isVisible() and not _asked and len(set(_m.iterdir()) - _files) == 1, "B512: ... and is saved as soon as it can be")
_bw = knip.bewerk(_shot)
stroke(_bw, 130)
with_room_for(8192, lambda: wacht(600))
sys.modules["bugos_kiezer"] = types.SimpleNamespace(bewaar_als=lambda *_a, **_k: str(TMP / "elsewhere.png"))
_bw.opslaan_als()
del sys.modules["bugos_kiezer"]
with_room_for(8192, _bw.close)
klopt(not _bw.isVisible() and not _asked and red_lines(QImage(str(TMP / "elsewhere.png")), 130) == [True],
      "B512: ... or is saved somewhere else with Save as…: closing asks nothing")
knip.bugos_ui.vraag_ja = _real_question
_shot.unlink()

# B513: Save as… over a picture that you had, on a full disk: from the frozen screen and from the editor.
_had = TMP / "had already.png"
_words = f"Opslaan lukte niet: {os.strerror(errno.EFBIG)}."   # (in the image the system says it in Dutch)
sys.modules["bugos_kiezer"] = types.SimpleNamespace(bewaar_als=lambda *_a, **_k: str(_had))
_photo = noise(g.width(), g.height())
for _side, _size in ((100, 8192), (10, 300)):
    noise(60, 60).save(str(_had))
    _before = _had.read_bytes()
    uitkomst.clear()
    kp = knip.Knipper(_photo, capture)
    kp.toon()
    laag = kp.lagen[0]
    kp.kies_stuk(laag, QRectF(300, g.height() - _side, _side, _side))
    with_room_for(_size, kp.opslaan_als)
    _back = bool(kp.lagen) and laag.isVisible()
    _said = [x for x in laag.findChildren(knip.rustig.Toast) if x.isVisible() and x.tekst.text() == _words] if _back else []
    klopt(_had.read_bytes() == _before and not uitkomst and len(_said) == 1 and not _said[0].vink.isVisible()
          and laag.rect().contains(_said[0].geometry()) and not _said[0].geometry().intersects(laag.toolbar.geometry()),
          f"B513: Save as… of {_side} x {_side} on a full disk: the picture you had stays whole, the frozen screen is back and says "
          f"so, clear of the toolbar ({[u[1:] for u in uitkomst]}, {_back}, {len(_said)})")
    kp.opslaan_als()
    klopt([u[1:] for u in uitkomst] == [("saved", _had)] and QImage(str(_had)).size().toTuple() == (_side, _side),
          f"B513: ... and with room again it is saved there ({[u[1:] for u in uitkomst]})")
    noise(60, 60).save(str(_had))
    _before = _had.read_bytes()
    _bw = knip.Bewerker()
    _bw.zet_knipsel(noise(_side, _side), 1.0)
    knip.toon_bewerker(_bw)
    with_room_for(_size, _bw.opslaan_als)
    _label = (_bw.toast.isVisible(), _bw.toast.vink.isVisible(), _bw.melding.text())
    klopt(_had.read_bytes() == _before and _label == (True, False, _words), f"B513: ... and from the editor {_label}")
    _bw.close()
del sys.modules["bugos_kiezer"]

_r = subprocess.run([sys.executable, str(ROOT / "system_files/usr/bin/bugos-knip"), "--bewerk", str(TMP / "weg.png")],
                    capture_output=True, text=True, timeout=60, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
klopt(_r.returncode == 0 and "cannot open" in _r.stderr,
      f"bugos-knip --bewerk with a missing file says so and stops ({_r.returncode}, {_r.stderr.strip()[-80:]})")

# --------------------------------------------------------------------------- Pictures on a drive that is off (B709)
# A network drive that is off never answers. The window may not ask it anything itself: it would stand still for good, with your snip.
import time  # noqa: E402

import bugos_files_silent  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402

_dirs = TMP / "thuis" / ".config" / "user-dirs.dirs"
_home_dirs = _dirs.read_text()
(TMP / "nas" / "Foto's").mkdir(parents=True)
_dirs.write_text(f'XDG_PICTURES_DIR="{TMP}/nas/Foto\'s"\n')
_there = kn.map_schermafbeeldingen()
_nas = SilentDrive(TMP / "nas", TMP / "proc")
_nas.start()
_nas.mount()
_asked: list[tuple] = []
knip.bugos_ui.vraag_ja = lambda _parent, *words, **_options: _asked.append(words) or True
_times: list[float] = []


def timed(work):
    began = time.monotonic()
    try:
        return work()
    finally:
        _times.append(round(time.monotonic() - began, 2))


def snip_on_nas() -> tuple:
    """Print Screen, a part, Enter: what the card says, and whether the snip is on the clipboard."""
    _notifier.cards.clear()
    QApplication.clipboard().setText("iets anders")
    kp = new_snip()
    drag(kp.lagen[0], (100, 100), (200, 150))
    timed(kp.finish)
    return _notifier.cards[0][2], QApplication.clipboard().image().size().toTuple()


knip.ACTIEF["notices"] = knip.Notices(_notifier)
_said = [snip_on_nas(), snip_on_nas()]
klopt(_said == [("Gekopieerd. Bewaren in Schermafbeeldingen lukte niet.", (200, 100))] * 2 and not _nas.questions and _times[0] < 3
      and _times[1] < 0.5, f"B709: Pictures on a drive that is off: the snip is copied, and you hear that it was not saved, the second time "
      f"at once ({_times} s, {_said}, {_nas.questions})")
_nas.questions.clear()
_bw = knip.Bewerker()
timed(lambda: _bw.zet_knipsel(noise(200, 150), 1.0))
knip.toon_bewerker(_bw)
stroke(_bw, 30)
wacht(600)
_label = (_bw.toast.isVisible(), _bw.toast.vink.isVisible(), _bw.melding.text())
klopt(_label == (True, False, "Gekopieerd (bewaren lukte niet; kies Opslaan als…)") and not _nas.questions and _times[-1] < 0.5
      and red_lines(QApplication.clipboard().image(), 30) == [True], f"B709: ... and in the editor too ({_label}, {_nas.questions})")
_notifier.cards.clear()
timed(lambda: knip.bewerk(_there / "weg.png"))
_said = [card[2] for card in _notifier.cards]
klopt(_said == ["'weg.png' staat op een schijf die niet reageert."] and _times[-1] < 0.5 and not _nas.questions,
      f"B714: ... and a click on its card ({_said}, {_nas.questions})")
_begin: list[str] = []
_elsewhere = [str(TMP / "nas" / "zelf.png"), str(TMP / "hier.png")]
sys.modules["bugos_kiezer"] = types.SimpleNamespace(bewaar_als=lambda _p, _t, begin, *_a, **_k: _begin.append(begin) or _elsewhere[0])
timed(_bw.opslaan_als)
_label = _bw.melding.text()
kp = knip.Knipper(noise(g.width(), g.height()), capture)
kp.toon()
kp.kies_stuk(kp.lagen[0], QRectF(100, 100, 60, 40))
timed(kp.opslaan_als)
_back = [x.tekst.text() for x in kp.lagen[0].findChildren(knip.rustig.Toast) if x.isVisible()]
klopt([_label, *_back] == ["Opslaan lukte niet: de schijf reageert niet."] * 2 and not _nas.questions and max(_times[-2:]) < 0.5,
      f"B709: Save as… to that drive says so ({_label!r}, {_back}, {_nas.questions})")
_elsewhere.pop(0)
uitkomst.clear()
kp.opslaan_als()
_bw.opslaan_als()
_bw.close()
klopt([u[2] for u in uitkomst] == [TMP / "hier.png"] and (TMP / "hier.png").is_file() and not _asked and not _nas.questions
      and [(Path(b).parent, Path(b).name[:19]) for b in _begin] == [(_there, "Schermafbeelding 20")] * 4,
      f"B709: ... and you can save it somewhere else ({_begin}, {_asked}, {_nas.questions})")
_nas.lag = 0.1
_nas.on.set()
bugos_files_silent.answers_within(_there, 5)
_said = snip_on_nas()
klopt(_said[0].startswith("Gekopieerd en opgeslagen") and [p.parent for p in knip.ACTIEF["notices"].pending.values()] == [_there]
      and all(p.is_file() for p in knip.ACTIEF["notices"].pending.values()),
      f"B709: with that drive on again a snip is saved there, also when it is slow ({_said}, {_times[-1]} s)")
_nas.stop()
del sys.modules["bugos_kiezer"]
knip.bugos_ui.vraag_ja = _real_question
_dirs.write_text(_home_dirs)
knip.ACTIEF["notices"] = knip.Notices(FakeNotifier(0))

# ------------------------------------------------------------------------------------------- the snip stays (B656)
# When this program ends, the classic desktop (Klipper) only keeps a picture that was copied with this mark, as KDE's own
# screenshots are. It puts each of them in its list of twenty, so a stroke in the editor does not get it: the last does.
KEEP = "x-kde-force-image-copy"


def on_clipboard() -> tuple[bool, list[bool]]:
    """Does the picture on the clipboard have the mark, and which lines were drawn on it?"""
    return QApplication.clipboard().mimeData().hasFormat(KEEP), red_lines(QApplication.clipboard().image(), 30, 70)


kp = new_snip()
drag(kp.lagen[0], (100, 100), (200, 150))
QTest.keyClick(kp.lagen[0], Qt.Key.Key_Return)
wacht(50)
_mime = QApplication.clipboard().mimeData()
klopt(_mime.hasFormat(KEEP) and QApplication.clipboard().image().size().toTuple() == (200, 100),
      f"B656: a snip is copied with the mark for Klipper ({_mime.formats()})")
klopt(_mime.data(KEEP).isEmpty() and not (_mime.hasText() or _mime.text() or _mime.hasHtml() or _mime.hasUrls()),
      "B656: ... and the mark is nothing that a program can paste: it is empty, and there is no text")
_two = []
for _name in ("een", "twee"):
    noise(200, 150).save(str(_m / f"Schermafbeelding {_name}.png"))
    _two.append(knip.bewerk(_m / f"Schermafbeelding {_name}.png"))
wacht(50)
_states = []
for _editor, _y in zip(_two, (30, 70)):
    stroke(_editor, _y)
    wacht(600)
    _states.append(on_clipboard())
for _editor in _two:
    _editor.close()
    _states.append(on_clipboard())
klopt(_states == [(False, [True, False]), (False, [False, True]), (False, [False, True]), (True, [False, True])],
      f"B656: two editors: a stroke is copied without the mark, closing the editor whose picture that is adds it {_states}")
_bw = knip.bewerk(_m / "Schermafbeelding een.png")
stroke(_bw, 70)
wacht(600)
_bw.kopieer()
_states = [on_clipboard()]
QApplication.clipboard().setText("from another program")
_bw.close()
klopt(_states == [(True, [True, True])] and QApplication.clipboard().text() == "from another program",
      f"B656: Copy in the editor adds the mark at once {_states}, and closing it leaves what you copied elsewhere alone "
      f"({QApplication.clipboard().text()!r})")

# ------------------------------------------------------------------------------------------- one PNG for both (B657)
# The BugOS shell reads every copy at once, as a PNG, to have it when this program ends.
_made: list[str] = []
_real_save = QImage.save


def counted_save(picture: QImage, *where) -> bool:
    _made.append(where[1])
    return _real_save(picture, *where)


def desktop_reads(kind: str = "png") -> bytes:
    """What another program gets on Wayland: of a copy that has a QImage Qt makes the picture itself, again each time."""
    mime = QApplication.clipboard().mimeData()
    if not mime.hasImage():
        return bytes(mime.data(f"image/{kind}").data()) if mime.hasFormat(f"image/{kind}") else b""
    data = QBuffer()
    data.open(QIODevice.OpenModeFlag.WriteOnly)
    QImage(mime.imageData()).save(data, kind)
    return bytes(data.data())


_drawn = _m / "Schermafbeelding een.png"
_bw = knip.bewerk(_drawn)
QImage.save = counted_save
stroke(_bw, 30)
wacht(600)
_read = [desktop_reads(), desktop_reads()]     # the shell, and a program that pastes
_bw.close()
_read.append(desktop_reads())
QImage.save = _real_save
klopt(_made == ["png"] and _read == [_drawn.read_bytes()] * 3,
      f"B657: a stroke in the editor makes one PNG, for the file and for everyone who reads the clipboard, also after the "
      f"editor closed ({_made}, {[len(x) for x in _read]} and {_drawn.stat().st_size} bytes)")
_others = [QImage.fromData(desktop_reads(kind)) for kind in ("bmp", "jpeg", "tiff")]
klopt([x.size().toTuple() for x in _others] == [(200, 150)] * 3 and red_lines(_others[0], 30) == [True]
      and QApplication.clipboard().mimeData().hasFormat(KEEP),
      f"B657: ... a program that wants another kind (a Windows program: a bitmap) still gets it, and the mark of B656 is there "
      f"{[x.size().toTuple() for x in _others]}")
_logged: list[str] = []
_real_log, knip.log_error = knip.log_error, _logged.append
knip.copy_picture(QImage())
klopt(desktop_reads() == b"" and _logged == ["cannot give the snip as image/png"],
      f"B657: ... and a picture that cannot be made gives nothing, with a line in the journal {_logged}")
knip.log_error = _real_log

# ------------------------------------------------------------------------------------------- how long it stays


class FakeClipboard:
    def __init__(self, ours: bool):
        self.ours = ours

    def ownsClipboard(self) -> bool:  # noqa: N802
        return self.ours


_notifier = FakeNotifier(7)
knip.ACTIEF["notices"] = knip.Notices(_notifier)
_lt = knip.Lifetime(app)
knip.ACTIEF["lifetime"] = _lt
_lt.clipboard = FakeClipboard(False)
_quits.clear()
_lt.check()
klopt(_quits == [True], "lifetime: no window, not the clipboard, no notification: it stops at once")
_quits.clear()
_lt.clipboard = FakeClipboard(True)
_lt.check()
klopt(not _quits and _lt.cap.isActive() and _lt.cap.interval() == 60 * 60 * 1000,
      "lifetime: it owns the clipboard: it stays, at most an hour")
_lt.cap.stop()
_lt.clipboard = FakeClipboard(False)
knip.ACTIEF["notices"].show(_file)
_lt.check()
klopt(not _quits and _lt.cap.isActive(), "lifetime: its notification can still be clicked: it stays")
for _reason in (1, 2, 3):        # pushed out of the notification centre, removed there, closed by a program
    _quits.clear()
    knip.ACTIEF["notices"].show(_file)
    _notifier.closed.emit(7, _reason)
    klopt(_quits == [True] and not knip.ACTIEF["notices"].pending,
          f"lifetime: its notification is closed (reason {_reason}): nothing left to click, it stops")
_quits.clear()
knip.ACTIEF["notices"].show(_file)
_open = knip.Bewerker()
_open.show()
_lt.expire()
klopt(not _quits and knip.ACTIEF["notices"].pending, "lifetime: after the hour, but a window is open: it waits")
_open.close()
_lt.expire()
klopt(_quits == [True] and _notifier.closed_ids == [7] and not knip.ACTIEF["notices"].pending,
      "lifetime: after the hour it closes its notification (no dead card left behind) and stops")
_lt.cap.stop()
# The hour counts from the last window closing: an editor opened late from the notification gets a full hour after.
_lt.clipboard = FakeClipboard(True)
_lt.cap.setTimerType(Qt.TimerType.PreciseTimer)     # a coarse one-hour timer rounds its remaining time to seconds
_lt.check()
wacht(300)
_before = _lt.cap.remainingTime()
_open = knip.Bewerker()
_open.show()
_lt.check()                  # e.g. the editor copied the snip again
_while_open = _lt.cap.isActive()
_open.close()
_lt.window_closed()          # what app.lastWindowClosed calls
klopt(_before <= _lt.CAP_MS - 250 and not _while_open and _lt.cap.isActive()
      and _lt.cap.remainingTime() >= _lt.CAP_MS - 200,
      f"lifetime: the hour starts anew when its last window closes ({_before} -> {_lt.cap.remainingTime()})")
_lt.cap.stop()

# B534: New > In 3 seconds hides the editor until the photo. Copying something in another program meanwhile (or an hour that
# is over) ended the program: no frozen screen, and the editor was gone.
_quits.clear()
_lt.clipboard = FakeClipboard(False)
_bw = knip.bewerk(_file)
_bw.nieuw_knipsel(1)
wacht(20)
_lt.check()
_lt.expire()
klopt(not _quits and not _bw.isVisible() and "knipper" not in knip.ACTIEF,
      "B534: a snip that is still to come keeps the program, also when something is copied elsewhere")
wacht(1200)
klopt("knipper" in knip.ACTIEF, "B534: ... and it comes")
QTest.keyClick(knip.ACTIEF["knipper"].lagen[0], Qt.Key.Key_Escape)
wacht(30)
klopt(_bw.isVisible() and "soon" not in knip.ACTIEF, "B534: ... Esc: the editor is back")
_other = knip.bewerk(_quick)
_bw.nieuw_knipsel(1)
_other.nieuw_knipsel(0)
klopt(_bw.isVisible() and not _other.isVisible(), "B534: New in another editor meanwhile: that one waits now, and the first is back")
wacht(1200)
_layers = [w for w in QApplication.topLevelWidgets() if isinstance(w, knip.Laag) and w.isVisible()]
klopt(len(_layers) == 1, f"B534: ... and there is one frozen screen, not two ({len(_layers)})")
for laag in _layers:
    QTest.keyClick(laag, Qt.Key.Key_Escape)
wacht(30)
klopt(_bw.isVisible() and _other.isVisible(), "B534: ... Esc: both editors are there")
_bw.close()
_other.close()
_quits.clear()
_lt.check()
klopt(_quits == [True], "B534: ... and with nothing to come any more the program can stop")

# One program for all screenshots: what it keeps has to stay right when it makes the next one (B511).
_lt = knip.Lifetime(app)
_lt.clipboard = FakeClipboard(True)
_lt.cap.setTimerType(Qt.TimerType.PreciseTimer)
knip.ACTIEF["lifetime"] = _lt
_lt.check()
wacht(300)
_before = _lt.cap.remainingTime()
kp = new_snip()
_while_open = _lt.cap.isActive()
drag(kp.lagen[0], (100, 100), (200, 150))
QTest.keyClick(kp.lagen[0], Qt.Key.Key_Return)
wacht(30)
klopt(_before <= _lt.CAP_MS - 250 and not _while_open and _lt.cap.remainingTime() >= _lt.CAP_MS - 200,
      f"B511: the hour starts anew with the next snip, or that one would go too soon ({_before} -> {_lt.cap.remainingTime()})")
_lt.cap.stop()
_bw = knip.bewerk(_file)
_bw.close()
wacht(30)
klopt(_bw not in knip.BEWERKERS and not shiboken6.isValid(_bw), "B511: a closed editor is gone")


def memory() -> int:
    """What this program has in memory now, in MB."""
    return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGESIZE") // 2 ** 20


gc.disable()        # as when Python does not come to its cleaning up for a while
for _n in range(8):
    kp = new_snip()
    drag(kp.lagen[0], (100, 100), (200, 150))
    QTest.keyClick(kp.lagen[0], Qt.Key.Key_Escape)
    knip.bewerk(_source).close()
    wacht(30)
    if _n == 1:
        _before = memory()
_grown = memory() - _before
gc.enable()
klopt(_grown < 30, f"B511: the pictures (10 MB each here) go at once with the frozen screen and the editor: six more times is "
                   f"{_grown} MB more")
kp = new_snip()
kp.lagen[0].close()
klopt("knipper" not in knip.ACTIEF and not kp.lagen, "B510: Alt+F4 on the frozen screen stops it, as Esc: the next one can come")
_menu = QMenu()
_menu.addAction("Over 3 seconden")
_menu.popup(QPoint(20, 20))
kp = new_snip()
klopt(not _menu.isVisible() and QApplication.activePopupWidget() is None,
      "B511: an open menu of its own is on the photo and then closes (it would get the first click on the frozen screen)")

# The same key again (what bugos_ui.luister calls).
class Shown(QObject):
    """How many times a window came on the screen anew."""

    def __init__(self, window):
        super().__init__(window)
        self.times = 0
        window.installEventFilter(self)

    def eventFilter(self, _window, e) -> bool:  # noqa: N802
        self.times += e.type() == QEvent.Type.Show
        return False


_plans, _photo = [], kn.vang_alles
kn.vang_alles = lambda pad, *a: _plans.append(pad) or _photo(pad, *a)
_shown = Shown(kp.lagen[0])
klopt(knip.second_start([], "a token") and "soon" not in knip.ACTIEF and os.environ.get("XDG_ACTIVATION_TOKEN") == "a token"
      and kp.lagen[0].isVisible() and not _shown.times, "B510: Print Screen while the screen is frozen: nothing happens")
os.environ.pop("XDG_ACTIVATION_TOKEN")
_front = QFrame()
_front.show()
_front.activateWindow()
wacht(30)
_was = QApplication.activeWindow() is _front and knip.second_start([], "")
wacht(30)
klopt(_was and _shown.times == 1 and QApplication.activeWindow() is kp.lagen[0],
      f"B510: ... behind another window (Alt+Tab): it comes to the front, as a new window ({_was}, {_shown.times})")
drag(kp.lagen[0], (100, 100), (200, 150))
_seen: list = []


def again_with_a_dialog() -> None:
    """Print Screen while a dialog of the frozen screen or an editor is open (this runs in the loop of that dialog)."""
    dialog = QApplication.activeModalWidget()
    _seen.append((dialog.__class__.__name__, knip.second_start([], ""), "soon" in knip.ACTIEF,
                  [laag.isVisible() for laag in kp.lagen], dialog.isVisible()))
    dialog.close()


QTimer.singleShot(200, again_with_a_dialog)
QTest.keyClick(kp.lagen[0], Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
klopt(_seen == [("KiesVenster", True, False, [False], True)] and kp.lagen[0].isVisible(),
      f"B510: ... while you choose where to save it: that stays in front, no frozen screen over it ({_seen})")
QTest.keyClick(kp.lagen[0], Qt.Key.Key_Escape)
wacht(30)
_seen.clear()
_bw = knip.bewerk(_file)
QTimer.singleShot(200, again_with_a_dialog)
knip.bugos_ui.vraag_ja(_bw, "Weg?", "Uitleg.", "Ja", "Nee")
klopt([x[:3] for x in _seen] == [("VraagDialoog", False, False)],
      f"B511: ... while an editor asks something: this program could not take a click there, so the new start does it ({_seen})")
_seen.clear()


def snip_with_a_chooser() -> None:
    """The same while an editor asks where to save. Through the windows (windowHandle): Qt drops what a dialog blocks."""
    dialog = QApplication.activeModalWidget()
    taken = knip.second_start([], "")
    wacht(300)
    kp = knip.ACTIEF.get("knipper")
    if kp is not None:
        glass = kp.lagen[0].windowHandle()
        QTest.mousePress(glass, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(100, 100))
        QTest.mouseMove(glass, QPoint(160, 130))
        QTest.mouseMove(glass, QPoint(200, 150))
        QTest.mouseRelease(glass, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(200, 150))
        _seen.append((taken, kp.sel is not None))
        QTest.keyClick(glass, Qt.Key.Key_Escape)
        _seen.append("knipper" in knip.ACTIEF)
    dialog.close()


QTimer.singleShot(200, snip_with_a_chooser)
_bw.opslaan_als()
klopt(_seen == [(True, True), False] and len(_plans) == 1,
      f"B511: ... while an editor asks where to save: that does not block the frozen screen ({_seen})")
_plans.clear()
_shown = Shown(_bw)
_front.activateWindow()
wacht(30)
_was = QApplication.activeWindow() is _front and knip.second_start(["--bewerk", str(_file)], "")
wacht(30)
klopt(_was and editors() == [_bw] and _shown.times == 1 and QApplication.activeWindow() is _bw,
      f"B511: --bewerk PATH that is open already: that editor comes to the front ({_was}, {_shown.times})")
_bw.showMinimized()
_front.activateWindow()
wacht(30)
klopt(knip.second_start(["--bewerk", str(_file)], "") and editors() == [_bw] and not _bw.isMinimized(),
      "B511: ... also when it was minimized")
_front.close()
_bw.close()
klopt(not _plans, f"B510: ... and no photo was taken for any of these ({_plans})")
kn.vang_alles = _photo
_quits.clear()
_lt.stop()
klopt(_quits and not knip.second_start([], "") and "soon" not in knip.ACTIEF,
      "B511: a program that is ending does not take a new snip: the new start does it")
_name = knip.one_program()
_scale = knip.bugos_ui.letter_schaal
knip.bugos_ui.letter_schaal = lambda font: _scale(font) * 1.25
klopt(_name != knip.one_program(), f"B511: another text size: a new program, that one starts with it ({knip.one_program()})")
knip.bugos_ui.letter_schaal = _scale

# --------------------------------------------------------------------- the real D-Bus notifier against a fake service
# On the private session bus of this test (when dbus-daemon is there): a fake org.freedesktop.Notifications (as strict
# about types as the BugOS shell, which also uses QtDBus) answers Notify and clicks 'Edit' itself.
FAKE_SERVICE = '''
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

    (TMP / "nep_dienst.py").write_text(FAKE_SERVICE)
    _service_proc = subprocess.Popen([sys.executable, str(TMP / "nep_dienst.py")], stdout=subprocess.PIPE, text=True,
                               env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    _real = knip.DesktopNotifier()
    for _i in range(100):
        if _real._service() is not None:
            break
        wacht(100)
    _opened: list = []
    _real_notices = knip.Notices(_real, open_editor=_opened.append)
    _id = _real_notices.show(_file)
    for _i in range(50):
        if _opened:
            break
        wacht(50)
    _real.close(_id)
    _service_proc.terminate()
    _lines = [json.loads(r_) for r_ in _service_proc.communicate(timeout=10)[0].splitlines() if r_.startswith("{")]
    _notify = next((r_["notify"] for r_ in _lines if "notify" in r_), None)
    klopt(_id == 5 and _notify is not None and _notify[1] == 0 and _notify[3] == "Schermafbeelding"
          and _notify[6].get("image-path") == str(_file) and _notify[5][0::2] == ["default", "edit", "folder"],
          f"D-Bus: Notify reaches the service with the right types (replaces_id as uint) and hints ({_notify})")
    klopt(_opened == [_file], "D-Bus: the service's ActionInvoked ('Edit') opens the editor on that file")
    klopt({"close": 5} in _lines, "D-Bus: CloseNotification reaches the service (as uint)")
else:
    print("SKIP  D-Bus round trip: no dbus-daemon here")

# ------------------------------------------------------------------ one program for all screenshots (B510, B511)
# Real programs, started as the keys and the quick menu do, without a screen. Each one writes what it shows in <pid>.json,
# and does what stands in <pid>.do. Its cards stay in the notification centre, and the stand-in for Spectacle counts the
# photos.
DRIVER = '''
import importlib.machinery, importlib.util, json, os, sys
from pathlib import Path
loader = importlib.machinery.SourceFileLoader("knip", sys.argv[1])
knip = importlib.util.module_from_spec(importlib.util.spec_from_loader("knip", loader))
loader.exec_module(knip)
from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
me, make = Path(sys.argv[2]) / str(os.getpid()), knip.maak_app


class Cards(QObject):
    action_invoked, closed, number = Signal(int, str), Signal(int, int), 0

    def notify(self, *card):
        self.number += 1
        return self.number


def look():
    seen = [w for w in QApplication.topLevelWidgets() if w.isVisible()]
    state = {"frozen": len([w for w in seen if isinstance(w, knip.Laag)]),
             "editors": [str(w.pad) for w in seen if isinstance(w, knip.Bewerker)]}
    me.with_suffix(".tmp").write_text(json.dumps(state))
    me.with_suffix(".tmp").rename(me.with_suffix(".json"))
    if me.with_suffix(".do").exists():
        what = me.with_suffix(".do").read_text()
        me.with_suffix(".do").unlink()
        exec(what, globals())


def app(*args, **options):
    made = make(*args, **options)
    made.clock = QTimer(made)
    made.clock.timeout.connect(look)
    made.clock.start(30)
    return made


knip.maak_app, knip.DesktopNotifier = app, Cards
sys.exit(knip.main(["bugos-knip", *sys.argv[3:]]))
'''
ESC = "QTest.keyClick(knip.ACTIEF['knipper'].lagen[0], Qt.Key.Key_Escape)"
ENTER = ("k = knip.ACTIEF['knipper']; k.kies_stuk(k.lagen[0], QRectF(10, 10, 120, 90)); "
         "QTest.keyClick(k.lagen[0], Qt.Key.Key_Return)")


class Start:
    """One start of the Snipping tool, in a program of its own."""

    all: list["Start"] = []

    def __init__(self, *args: str, session: str = "wayland-1", folder: Path = TMP):
        self.p = subprocess.Popen([sys.executable, "-W", "ignore", "-c", DRIVER, str(ROOT / "system_files/usr/bin/bugos-knip"),
                                   str(_run), *args], cwd=folder, env={**_env, "WAYLAND_DISPLAY": session},
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        Start.all.append(self)

    def shows(self) -> dict:
        try:
            return json.loads((_run / f"{self.p.pid}.json").read_text()) if self.p.poll() is None else {}
        except (OSError, ValueError):
            return {}

    def do(self, what: str) -> None:
        (_run / "do.tmp").write_text(what)
        (_run / "do.tmp").rename(_run / f"{self.p.pid}.do")

    def frozen(self) -> int:
        return self.shows().get("frozen", 0)


def alive() -> list[Start]:
    return [x for x in Start.all if x.p.poll() is None]


def photos() -> int:
    return len((_run / "photos").read_text().split())


def until(true, seconds: float = 30) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end and not true():
        time.sleep(.05)
    return bool(true())


def now() -> tuple:
    """(photos so far, frozen screens, programs)"""
    return photos(), sum(x.frozen() for x in alive()), len(alive())


import time  # noqa: E402

_run = TMP / "run"
_run.mkdir(mode=0o700)
(_run / "photos").touch()
nep_foto(1.0).save(str(_run / "screen.png"))
(TMP / "bin").mkdir()
(TMP / "bin" / "spectacle").write_text(f"""#!/bin/sh
echo photo >> {_run}/photos
[ -e {_run}/slow ] && sleep 4
for last; do :; done
cp {_run}/screen.png "$last"
""")
(TMP / "bin" / "spectacle").chmod(0o755)
_env = {k_: v_ for k_, v_ in os.environ.items() if k_ not in ("BUGOS_KNIP_BRON", "BUGOS_MEERDERE")}
_env.update(PATH=f"{TMP / 'bin'}:{os.environ['PATH']}", XDG_RUNTIME_DIR=str(_run))
try:
    _one = Start()
    until(lambda: _one.frozen())
    _again = Start()
    until(lambda: _again.p.poll() is not None or _again.frozen())
    klopt(now() == (1, 1, 1) and _one.frozen() == 1,
          f"B510: Print Screen again while the screen is frozen: no second photo, no second frozen screen {now()}")
    _one.do(ESC)
    klopt(until(lambda: not alive(), 10), "B510: ... and one Esc is enough: nothing of it is left")

    _one = Start()
    _count = len(list(_m.glob("*.png")))
    for _n in range(3):
        until(lambda: _one.frozen())
        _one.do(ENTER)
        until(lambda _n=_n: len(list(_m.glob("*.png"))) == _count + _n + 1 and not _one.frozen())
        if _n < 2:
            _next = Start()
            until(lambda: _next.p.poll() is not None or _next.frozen())
    klopt(len(list(_m.glob("*.png"))) == _count + 3 and now() == (4, 0, 1) and _one in alive(),
          f"B511: three snips one after the other: one program, the first one {now()}")
    Start("--over", "1")
    _early = until(lambda: len(alive()) == 1) and photos()
    until(lambda: _one.frozen())
    klopt(_early == 4 and now() == (5, 1, 1) and _one.frozen() == 1,
          f"B511: --over 1 (the quick menu) goes to that program too, and waits its second ({_early}, {now()})")
    _one.do(ESC)
    until(lambda: not _one.frozen())
    shutil.copy(_run / "screen.png", TMP / "thuis" / "old one.png")
    Start("--bewerk", "old one.png", folder=TMP / "thuis")
    until(lambda: _one.shows().get("editors"))
    klopt(_one.shows().get("editors") == [str(TMP / "thuis" / "old one.png")] and until(lambda: len(alive()) == 1),
          f"B511: --bewerk PATH too, also with the name as you type it in that folder ({_one.shows()})")
    _one.do("knip.BEWERKERS[-1].nieuw_knipsel(60)")
    until(lambda: not _one.shows().get("editors"))
    Start()
    until(lambda: sum(x.frozen() for x in alive()))
    if _one.frozen():
        _one.do(ENTER)
    until(lambda: _one.shows().get("editors") and len(alive()) == 1, 10)
    klopt(len(_one.shows().get("editors", [])) == 1 and "old one" not in str(_one.shows()) and now() == (6, 0, 1),
          f"B511: Print Screen while New > In 60 seconds waits: the photo is now, for the editor that waited ({_one.shows()}, {now()})")

    (_run / "slow").touch()
    _first = Start()
    until(lambda: photos() == 7)
    _again = Start()
    until(lambda: _again.p.poll() is not None or photos() > 7, 15)
    (_run / "slow").unlink()
    until(lambda: _one.frozen(), 15)
    time.sleep(.5)
    klopt(now() == (7, 1, 1), f"B510: Print Screen again while the photo is being taken (4 seconds here): one photo {now()}")
    if _one.frozen():
        _one.do(ESC)
        until(lambda: not _one.frozen())

    os.kill(_one.p.pid, signal.SIGSTOP)
    _new = Start()
    until(lambda: _new.frozen())
    os.kill(_one.p.pid, signal.SIGCONT)
    time.sleep(1.5)
    klopt(_new.frozen() == 1 and now() == (8, 1, 2),
          f"B511: the program that runs hangs: the key works all the same, and later there is no second one {now()}")
    _again = Start()
    until(lambda: _again.p.poll() is not None or _again.frozen())
    klopt(now() == (8, 1, 2), f"B511: ... and from now on the new one is asked {now()}")
    _other = Start(session="wayland-2")
    until(lambda: _other.frozen())
    klopt(_other.frozen() == 1 and _new.frozen() == 1 and now() == (9, 2, 3),
          f"B511: in a second session of the same person, the screen of that session is frozen {now()}")
finally:
    for _x in alive():
        _x.p.kill()
        _x.p.wait()

# ------------------------------------------------------------------------------------- the pills in every theme
import bugos_ui  # noqa: E402
from painted import mark_on  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402

for _theme in ("", *bugos_ui.CONTRAST_THEMES):
    bugos_ui.zet_thema(False, app, zwart=False, contrast=_theme)
    _editor, _screen = knip.Bewerker(), QWidget()
    _toolbar = knip.SnipToolbar(kp, _screen)
    _toolbar.setGraphicsEffect(None)
    _editor.show()
    _toolbar.show()
    _screen.show()
    wacht(20)
    _seen = {}
    for _what, _pill, _button in (("New", _editor.nieuw.parentWidget(), _editor.nieuw),
                                  ("New with a delay", _editor.nieuw.parentWidget(), _editor.later),
                                  ("Copy", _toolbar.copy_button, _toolbar.copy_button)):
        _image = _pill.grab().toImage()
        _place = QRect(_button.mapTo(_pill, QPoint(0, 0)).x(), 0, _button.width(), _pill.height())
        _side = bugos_ui.px(28) if _button.text() else _place.width()
        _seen[f"{_what}: the icon"] = mark_on(_image, bugos_ui.K["knop_hoofd"], QRect(_place.x(), 0, _side, _place.height()))
        if _button.text():
            _seen[f"{_what}: the words"] = mark_on(_image, bugos_ui.K["knop_hoofd"], _place.adjusted(_side, 0, 0, 0))
    klopt(all(v >= (6.5 if _theme else 4) for v in _seen.values()),
          f"{_theme or 'light'}: the words and the icons on New and Copy are clear ({ {w: round(v, 1) for w, v in _seen.items()} })")
    _editor.close()
    _screen.close()
bugos_ui.zet_thema(False, app, contrast="")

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
