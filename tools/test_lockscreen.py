#!/usr/bin/env python3
"""Test van het BugOS-vergrendelscherm (shell-pakket org.bugos.schil, fase 3 van docs/STANDALONE.md).

Het scherm draait echt in kscreenlocker_greet van KDE; die controleert het wachtwoord (PAM). Hier staat er een
nep-'authenticator' voor in de plaats, met dezelfde namen als in kscreenlocker Plasma/6.5 (pamauthenticators.h):
startAuthenticating(), respond(), succeeded(), failed(soort), hadPrompt, infoMessage, errorMessage, prompt.
Wat we nagaan:
  - eerst alleen de klok; een toets toont het wachtwoordveld (en die eerste letter telt mee);
  - Enter geeft het wachtwoord aan de authenticator; fout: een melding, het veld leeg, even wachten, opnieuw;
  - goed: Qt.quit() (zo ontgrendelt kscreenlocker); zonder wachtwoord (vingerafdruk): eerst een knop;
  - Escape verbergt het veld weer en wist wat je typte;
  - Caps Lock: the screen says so under the password field (and only there);
  - the accessibility button: large text, high contrast and the on-screen keyboard, remembered for you alone;
  - de namen die kscreenlocker op het scherm zoekt (locked, viewVisible, suspendToRam ...) bestaan;
  - slaapstand alleen als het kan; het pakket zelf (metadata) klopt.

Met BUGOS_SHELL_FOTO=<map> ook schermafbeeldingen.
Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_lockscreen.py
"""

from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_config = Path(tempfile.mkdtemp(prefix="bugos-lock-config-"))   # (what the screen remembers: never in your own folder)
atexit.register(shutil.rmtree, _config, True)
os.environ["XDG_CONFIG_HOME"] = str(_config)

from PySide6.QtCore import (  # noqa: E402
    Property, QByteArray, QDate, QDateTime, QLocale, QObject, QPoint, Qt, QTime, QUrl, Signal, Slot,
)
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import fake_keyboard_qml  # noqa: E402
import fake_units_qml  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PAKKET = ROOT / "system_files" / "usr" / "share" / "plasma" / "shells" / "org.bugos.schil"
FOTO = os.environ.get("BUGOS_SHELL_FOTO", "")
fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


class NepAuthenticator(QObject):
    succeeded = Signal()
    failed = Signal(int, QObject)
    infoMessageChanged = Signal()
    errorMessageChanged = Signal()
    promptChanged = Signal()
    promptForSecretChanged = Signal()
    hadPromptChanged = Signal()

    def __init__(self):
        super().__init__()
        self.gestart = 0
        self.antwoorden: list[str] = []
        self._had_prompt = True
        self._info = ""

    @Slot()
    def startAuthenticating(self):  # noqa: N802
        self.gestart += 1

    @Slot(QByteArray)
    def respond(self, antwoord):
        tekst = bytes(antwoord).decode()
        self.antwoorden.append(tekst)
        if tekst == "goed":
            self.succeeded.emit()
        else:
            self.failed.emit(0, None)

    def _hp(self):
        return self._had_prompt

    hadPrompt = Property(bool, _hp, notify=hadPromptChanged)

    def _im(self):
        return self._info

    infoMessage = Property(str, _im, notify=infoMessageChanged)
    errorMessage = Property(str, lambda self: "", notify=errorMessageChanged)
    prompt = Property(str, lambda self: "", notify=promptChanged)
    busy = Property(bool, lambda self: False, constant=True)


app = QGuiApplication(sys.argv)
gestopt: list[bool] = []
auth = NepAuthenticator()
view = QQuickView()
view.engine().quit.connect(lambda: gestopt.append(True))
_folder = tempfile.TemporaryDirectory(prefix="bugos-lock-")
kde_keyboard = fake_keyboard_qml.Keyboard(Path(_folder.name) / "qml")
kde_keyboard.add_to(view.engine())
fake_units_qml.add_to(view.engine(), Path(_folder.name) / "qml")
ctx = view.rootContext()
ctx.setContextProperty("authenticator", auth)
ctx.setContextProperty("kscreenlocker_userName", "bugie")
ctx.setContextProperty("kscreenlocker_userImage", "")
view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
view.resize(1280, 800)
fouten_qml: list[str] = []
view.engine().warnings.connect(lambda ws: fouten_qml.extend(w.toString() for w in ws))
view.setSource(QUrl.fromLocalFile(str(PAKKET / "contents" / "lockscreen" / "LockScreen.qml")))
klopt(view.status() == QQuickView.Status.Ready, f"LockScreen.qml laadt ({[e.toString() for e in view.errors()][:2]})")
if view.status() != QQuickView.Status.Ready:
    sys.exit(1)
view.show()
# Without a window manager (Xvfb) a window does not become active by itself, and then key presses go nowhere.
view.requestActivate()
_end = time.time() + 2
while not view.isActive() and time.time() < _end:
    QTest.qWait(20)
root = view.rootObject()


def wacht(ms: int = 100) -> None:
    # At least five rounds of events, however busy the computer is: what QML does 'later' (Qt.callLater, a queued call)
    # needs a next round. By the clock alone, one slow repaint used up all the time and the check looked too early.
    eind, rondes = time.monotonic() + ms / 1000, 0
    while rondes < 5 or time.monotonic() < eind:
        app.processEvents()
        time.sleep(0.01)
        rondes += 1


def kind(naam: str):
    return root.findChild(QObject, naam)


wacht(400)
ernstig = [f for f in fouten_qml if "3840x2160.jpg" not in f]
klopt(not ernstig, f"geen QML-fouten ({ernstig[:2]})")
# The wallpaper was read at the width of the window in Qt's units, so at 150 % it was enlarged: blurry (B342).
_size, _scale = kind("wallpaper").property("sourceSize").toTuple(), view.devicePixelRatio()
klopt(_size == (round(1280 * _scale), round(800 * _scale)), f"the wallpaper has as many pixels as the screen at {_scale:.0%} ({_size})")
if "--scaled" in sys.argv:   # the same screen at 150 % (started at the end of this file, in its own process)
    sys.stdout.flush()
    os._exit(1 if fouten else 0)
mo = root.metaObject()
namen = [mo.property(i).name() for i in range(mo.propertyCount())]
seinen = [bytes(mo.method(i).methodSignature()).decode() for i in range(mo.methodCount())]
klopt(all(n in namen for n in ("locked", "viewVisible", "suspendToRamSupported", "suspendToDiskSupported"))
      and "suspendToRam()" in seinen and "suspendToDisk()" in seinen,
      "de namen die kscreenlocker op het scherm zoekt, bestaan (locked, viewVisible, suspendToRam ...)")
klopt(auth.gestart == 1, "bij het openen: de authenticator begint (ook voor een vingerafdruk)")
klopt(kind("grooteKlok").property("visible") and not kind("invoerBlok").property("visible"),
      "eerst alleen de klok, zoals Windows")
# The time and the date as the region writes them, the same as on the sign-in screen (B226).
_clock = {}
_five_past_two = QDateTime(QDate(2026, 12, 22), QTime(14, 5))
for _name in ("en_US", "en_GB", "en_IE", "nl_NL", "es_ES", "tr_TR", "hu_HU", "lt_LT"):
    QLocale.setDefault(QLocale(_name))
    root.setProperty("nu", _five_past_two.addSecs(-1))
    root.setProperty("nu", _five_past_two)
    _clock[_name] = [x.property("text").replace("\u202f", " ") for x in kind("grooteKlok").childItems() if x.property("text")]
QLocale.setDefault(QLocale.system())
klopt([_clock[n][0] for n in ("en_US", "en_GB", "en_IE", "nl_NL")] == ["2:05 PM", "14:05", "14:05", "14:05"],
      f"clock: 12 or 24 hours, as the region writes it ({ {n: v[0] for n, v in _clock.items()} })")
klopt([_clock[n][1] for n in _clock] == [
    "Tuesday, December 22", "Tuesday 22 December" if "," not in _clock["en_GB"][1] else "Tuesday, 22 December",
    "Tuesday 22 December", "dinsdag 22 december", "martes, 22 de diciembre", "22 Aralık Salı", "december 22., kedd",
    "gruodžio 22 d., antradienis"],
      f"date: in the order of the region, without the year and what belongs to it ({ {n: v[1] for n, v in _clock.items()} })")
if FOTO:
    Path(FOTO).mkdir(parents=True, exist_ok=True)
    view.grabWindow().scaled(960, 600).save(f"{FOTO}/vergrendeld-klok.png")

# KDE's program always sends this signal right after it has loaded the screen (kscreenlocker 6.8, PamAuthenticators), before
# anybody touched a key. It gave the keyboard to the password field, that is hidden then: no key did anything any more, although
# the screen says "Press a key or click" (B189).
auth.promptForSecretChanged.emit()
wacht(100)

# Een toets: het veld komt, en die eerste letter telt mee.
QTest.keyClick(view, Qt.Key.Key_F, Qt.KeyboardModifier.NoModifier)
wacht(400)
veld = kind("wachtwoord")
klopt(kind("invoerBlok").property("visible") and veld.property("text") == "f",
      f"een toets toont het wachtwoordveld; de eerste letter gaat niet verloren ({veld.property('text')!r})")
klopt(veld.property("displayText") == "●", f"het wachtwoord staat er als bolletjes ({veld.property('displayText')!r})")
if FOTO:
    view.grabWindow().scaled(960, 600).save(f"{FOTO}/vergrendeld-invoer.png")


def click(item) -> None:
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     item.mapToScene(item.boundingRect().center()).toPoint())
    wacht(200)


# The eye: show the password for a moment, and keep typing
click(kind("kijkKnop"))
klopt(veld.property("displayText") == "f" and veld.property("activeFocus"),
      "eye icon: the password is visible, and you keep typing")
click(kind("kijkKnop"))
klopt(veld.property("displayText") == "●", "eye icon again: hidden again")

# The same without a mouse and for a screen reader (B224): Tab goes to the eye and back to the field, space presses it.
from PySide6.QtGui import QAccessible, QAccessibleActionInterface  # noqa: E402


def accessible(item):
    return QAccessible.queryAccessibleInterface(item)


def press(item) -> None:
    """What a screen reader does with a button."""
    accessible(item).actionInterface().doAction(QAccessibleActionInterface.pressAction())
    wacht(50)


_eye, _seen = kind("kijkKnop"), []
QTest.keyClick(view, Qt.Key.Key_Tab)
for _ in range(2):
    QTest.keyClick(view, Qt.Key.Key_Space)
    wacht(50)
    _seen.append((_eye.property("activeFocus"), veld.property("displayText"), accessible(_eye).state().checked))
QTest.keyClick(view, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
klopt(_seen == [(True, "f", 1), (True, "●", 0)] and veld.property("activeFocus") and veld.property("text") == "f",
      f"the keyboard: Tab goes to the eye, space shows and hides the password, Shift+Tab goes back ({_seen})")
_seen = []
for _ in range(2):
    press(_eye)
    _seen.append((veld.property("displayText"), accessible(_eye).state().checkable, accessible(_eye).state().checked))
klopt(_seen == [("f", 1, 1), ("●", 1, 0)], f"a screen reader can press the eye, and hears what it is now ({_seen})")
veld.forceActiveFocus()

# Fout wachtwoord
for t in "out":
    QTest.keyClick(view, t)
QTest.keyClick(view, Qt.Key.Key_Return)
wacht(300)
melding = kind("melding").property("text")
klopt(auth.antwoorden == ["fout"] and veld.property("text") == "" and ("klopt niet" in melding or "not right" in melding),
      f"fout wachtwoord: naar de authenticator, het veld leeg, en een melding ({auth.antwoorden}, {melding!r})")
klopt(accessible(kind("melding")).text(QAccessible.Text.Name) == melding,
      f"a screen reader gets that message as well ({accessible(kind('melding')).text(QAccessible.Text.Name)!r})")
klopt(not veld.property("enabled"), "na een fout wachtwoord even wachten (zoals KDE)")
if FOTO:
    view.grabWindow().scaled(960, 600).save(f"{FOTO}/vergrendeld-fout.png")
gestart_voor = auth.gestart
wacht(3300)
klopt(veld.property("enabled") and auth.gestart == gestart_voor + 1, "na het wachten: opnieuw beginnen")
# Wrong again: the old message goes away with Enter, so the new one is seen, and read by a screen reader.
_told = []
kind("melding").textChanged.connect(lambda *_: _told.append(kind("melding").property("text")))
QTest.keyClick(view, "x")
press(kind("ontgrendelKnop"))
klopt(auth.antwoorden == ["fout", "x"] and _told == ["", melding],
      f"a screen reader can press Unlock; wrong again: the message comes once more ({auth.antwoorden}, {_told})")
kind("melding").textChanged.disconnect()
wacht(3300)

# Caps Lock: the most common reason for "That password is not right" (B209).
kde_keyboard.press_caps_lock()
wacht(100)
_caps = kind("melding").property("text")
klopt("Caps Lock" in _caps and kind("melding").property("visible"), f"Caps Lock is on: the lock screen says so ({_caps!r})")
kde_keyboard.press_caps_lock()
wacht(100)
klopt("Caps Lock" not in kind("melding").property("text"), "Caps Lock is off again: that line is gone")

# A long name made the block wider, and then the password field was not in the middle any more, or partly off a small screen.
# And a message under the field pushed the field up while you typed in it (B216).
from PySide6.QtCore import QRectF  # noqa: E402

LONG_NAME = "Maria-Francesca van der Bergen-Hoogendoorn de la Cruz Rodriguez"


def place(item) -> QRectF:
    return item.mapRectToItem(root, QRectF(0, 0, item.width(), item.height()))


def shown_name():
    """The text with the name in the block: the only one with that text."""
    return next(i for i in kind("invoerBlok").childItems() if i.property("text") == ctx.contextProperty("kscreenlocker_userName"))


_wrong, _moves = {}, {}
for _who in ("bugie", LONG_NAME):
    ctx.setContextProperty("kscreenlocker_userName", _who)
    for _size in ((1280, 800), (1024, 600), (540, 960)):
        view.resize(*_size)
        wacht(150)
        _before = place(veld.parentItem())
        for _part, _rect in (("the field", _before), ("the name", place(shown_name()))):
            if not QRectF(20, 20, _size[0] - 40, _size[1] - 40).contains(_rect):
                _wrong[f"{_who[:5]}, {_size[0]}x{_size[1]}: {_part} is off the screen"] = _rect.getRect()
            elif abs(_rect.center().x() - _size[0] / 2) > 1:
                _wrong[f"{_who[:5]}, {_size[0]}x{_size[1]}: {_part} is not in the middle"] = round(_rect.center().x() - _size[0] / 2)
        kde_keyboard.press_caps_lock()
        wacht(100)
        if not kind("melding").property("visible") or abs(place(veld.parentItem()).y() - _before.y()) > 1:
            _moves[f"{_who[:5]}, {_size[0]}x{_size[1]}"] = place(veld.parentItem()).y() - _before.y()
        if FOTO and _size[0] == 1024:
            view.grabWindow().save(f"{FOTO}/lock-{_who[:5]}.png")
        kde_keyboard.press_caps_lock()
view.resize(1280, 800)
ctx.setContextProperty("kscreenlocker_userName", "bugie")
wacht(100)
klopt(not _wrong, f"a long name: the password field stays in the middle, and all of it is on the screen ({_wrong})")
klopt(not _moves, f"a message does not move the password field ({_moves})")

# Escape verbergt en wist
veld.setProperty("text", "half")
QTest.keyClick(view, Qt.Key.Key_Escape)
wacht(300)
klopt(not kind("invoerBlok").property("visible") and veld.property("text") == "", "Escape: terug naar de klok, getypte tekst weg")

# Settings > Accessibility > Animation effects off: nothing fades, and the field does not shake (B227).
_moves = {}
for _on in (True, False):
    fake_units_qml.animations(view.engine(), _on)
    _moves[_on] = [
        fake_units_qml.on_the_way(lambda: round(kind("invoerBlok").opacity(), 2), lambda: QTest.keyClick(view, Qt.Key.Key_F)),
        fake_units_qml.on_the_way(lambda: round(place(veld.parentItem()).x()), lambda: auth.failed.emit(0, None))]
    wacht(3300)   # (after a wrong password the field waits)
    _moves[_on].append(fake_units_qml.on_the_way(lambda: round(kind("grooteKlok").opacity(), 2),
                                                 lambda: QTest.keyClick(view, Qt.Key.Key_Escape)))
fake_units_qml.animations(view.engine(), True)
klopt(all(_moves[True]) and not any(_moves[False]),
      f"Animation effects: the password and the clock fade and a wrong password shakes; with the effects off not ({_moves})")

# Typing on before the next frame is drawn, on a slow or just woken computer or simply fast: the first key shows the field, and
# the letters after it went nowhere, because the field only came on the screen (and took keys) with that frame (B189).
for t in "geheim123":
    QTest.keyClick(view, t)
_typed = veld.property("text")
wacht(300)
klopt(_typed == "geheim123" == veld.property("text"), f"every letter counts from the first key on, also before the next frame ({_typed!r})")
QTest.keyClick(view, Qt.Key.Key_Escape)
wacht(300)

# Goed wachtwoord: Qt.quit (zo ontgrendelt kscreenlocker)
QTest.keyClick(view, Qt.Key.Key_G)
wacht(300)
for t in "oed":
    QTest.keyClick(view, t)
QTest.keyClick(view, Qt.Key.Key_Enter)
wacht(200)
klopt(auth.antwoorden[-1] == "goed" and gestopt == [True], f"goed wachtwoord: ontgrendelen (Qt.quit) ({auth.antwoorden})")

# Zonder wachtwoord (vingerafdruk): eerst een knop
gestopt.clear()
auth._had_prompt = False
auth.succeeded.emit()
wacht(300)
knop = kind("zonderWachtwoordKnop")
klopt(knop.property("visible") and not gestopt, "ontgrendeld zonder wachtwoord: eerst de knop 'Ontgrendelen'")
# That button works without a mouse as well: it has the keyboard, and a screen reader can press it (B199). A letter, Escape or
# a click next to it does not take the keyboard away from it.
_focus = [knop.property("activeFocus")]
for _key in (Qt.Key.Key_A, Qt.Key.Key_Escape):
    QTest.keyClick(view, _key)
    wacht(50)
    _focus.append(knop.property("activeFocus"))
QTest.mouseClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(40, 40))
wacht(50)
_focus.append(knop.property("activeFocus"))
klopt(_focus == [True] * 4 and not gestopt and veld.property("text") == "",
      f"after a fingerprint the Unlock button has the keyboard and keeps it ({_focus}, {veld.property('text')!r})")
_opened = {}
for _name, _key in (("Enter", Qt.Key.Key_Return), ("Enter on the number pad", Qt.Key.Key_Enter), ("space", Qt.Key.Key_Space)):
    gestopt.clear()
    QTest.keyClick(view, _key)
    wacht(50)
    _opened[_name] = gestopt == [True]
gestopt.clear()
press(knop)
_opened["a screen reader"] = gestopt == [True]
gestopt.clear()
klopt(all(_opened.values()), f"Enter, space and a screen reader unlock ({_opened})")
kde_keyboard.press_caps_lock()
wacht(100)
klopt("Caps Lock" not in kind("melding").property("text"), "no password needed any more: Caps Lock does not matter")
kde_keyboard.press_caps_lock()

# Slaapstand alleen als het kan
klopt(not kind("slaapKnop").property("visible"), "geen slaapstand-knop als de computer dat niet kan")
root.setProperty("suspendToRamSupported", True)
wacht(100)
klopt(kind("slaapKnop").property("visible"), "wel een slaapstand-knop als het kan")
slaap = kind("slaapKnop")
QTest.mouseMove(view, slaap.mapToScene(slaap.boundingRect().center()).toPoint())
wacht(200)
tips = [k for k in slaap.childItems() if k.property("target") is not None]
klopt(bool(tips) and tips[0].property("visible") and tips[0].property("text") in ("Slaapstand", "Sleep"),
      "sleep is a round icon button; hovering shows its name ('Sleep')")
if tips:
    links = tips[0].mapToItem(root, 0, 0).x()
    klopt(links >= 0 and links + tips[0].property("width") <= root.property("width"),
          f"the tooltip stays on screen (button in the corner) ({links:.0f})")
if FOTO:
    view.grabWindow().scaled(960, 600).save(f"{FOTO}/vergrendeld-zonder.png")
QTest.mouseMove(view, QPoint(5, 5))

# True black (OLED, Settings > Appearance): the colour scheme BugOSBlack makes the window colour pure black. Then the
# lock screen shows the true-black Dot on #000000; light and plain dark keep the dark Dot, exactly as before.
from PySide6.QtGui import QColor, QPalette  # noqa: E402

for naam, venster_kleur, map_, achter in (("light", "#F2F0F0", "images_dark", "#0e0f13"),
                                          ("dark", "#0B0B0D", "images_dark", "#0e0f13"),
                                          ("true black", "#000000", "images_black", "#000000")):
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(venster_kleur))
    app.setPalette(pal)
    wacht(100)
    bron = kind("wallpaper").property("source").toString()
    kleur = kind("achtergrond").property("color").name()
    bestand = ROOT / "system_files" / bron.removeprefix("file:///")
    klopt(bron == f"file:///usr/share/wallpapers/bugos/contents/{map_}/3840x2160.jpg" and bestand.is_file()
          and kleur == achter, f"{naam}: the lock screen shows {map_} on {achter} ({bron}, {kleur})")
app.setPalette(QPalette())

# Your own photo can be minutes of work, in a file of 200 kB: this one goes 20,000 times over its 8000 x 8000 pixels. QML reads the
# pictures one by one, and until then the lock screen had no wallpaper (B638). (It goes on until this test ends.)
_photo = Path(_folder.name) / "face"
_part = bytes.fromhex
_photo.write_bytes(_part("ffd8ffdb004300") + b"\1" * 64 + _part("ffc2000b081f401f4001011100ffc4001400") + b"\1" + bytes(16)
                   + _part("ffda0008010100000000") * 20000 + _part("ffd9"))
_qml = Path(shutil.copytree(PAKKET / "contents/lockscreen", Path(_folder.name) / "lockscreen")) / "LockScreen.qml"
_wallpapers = (ROOT / "system_files/usr/share/wallpapers").as_uri()   # not in /usr/share on every computer that runs this test
_qml.write_text(_qml.read_text().replace("file:///usr/share/wallpapers", _wallpapers))
_second = QQuickView()
kde_keyboard.add_to(_second.engine())
fake_units_qml.add_to(_second.engine(), Path(_folder.name) / "qml")
for _name, _value in (("authenticator", auth), ("kscreenlocker_userName", "bugie"), ("kscreenlocker_userImage", str(_photo))):
    _second.rootContext().setContextProperty(_name, _value)
_second.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
_second.setSource(QUrl.fromLocalFile(str(_qml)))
_seen = []
for _size in ((1300, 810), (1310, 820)):   # and then the monitor changes
    _second.resize(*_size)
    _second.show()
    for _ in range(60):
        wacht(50)
        _edge = _second.grabWindow().pixelColor(_size[0] - 20, _size[1] // 2)   # BugOS's wallpaper is red at the right side
        if _edge.red() > 2 * _edge.blue():
            break
    _seen.append((_edge.name(), _edge.red() > 2 * _edge.blue()))
klopt(all(good for _, good in _seen), f"your photo takes minutes: the lock screen has its wallpaper, also when the monitor changes ({_seen})")
_second.hide()

# Accessibility: a button at the bottom right with three switches (large text, high contrast, the on-screen keyboard).
_remembered = _config / "bugos" / "lock-screen.conf"
klopt(not _remembered.exists(), "accessibility: nothing is written until you choose something")
_views: list[QQuickView] = []
auth._had_prompt = True


def new_screen(size=(1280, 800)):
    """A lock screen of its own, as after locking again (or on another monitor), with the password field on it."""
    global view, root, veld
    for old in _views:
        old.close()
    view.hide()
    view = QQuickView()
    _views[:] = [view]
    view.engine().quit.connect(lambda: gestopt.append(True))
    view.engine().warnings.connect(lambda ws: fouten_qml.extend(w.toString() for w in ws))
    kde_keyboard.add_to(view.engine())
    fake_units_qml.add_to(view.engine(), Path(_folder.name) / "qml")
    for name, value in (("authenticator", auth), ("kscreenlocker_userName", "bugie"), ("kscreenlocker_userImage", "")):
        view.rootContext().setContextProperty(name, value)
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.resize(*size)
    view.setSource(QUrl.fromLocalFile(str(_qml)))
    view.show()
    view.requestActivate()
    root = view.rootObject()
    veld = kind("wachtwoord")
    wacht(150)


def open_field() -> None:
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(5, 5))
    wacht(300)


def shown(name: str) -> bool:
    return kind(name).isVisible()


def choices() -> list[bool]:
    return [root.property(n) for n in ("largeText", "contrast", "screenKeys")]


def find(name: str):
    """A part that a Repeater made (those are not children in the sense of findChild)."""
    todo = [root]
    while todo:
        item = todo.pop()
        if item.objectName() == name and item.isVisible():
            return item
        todo.extend(item.childItems())
    raise AssertionError(f"nothing on the screen with the name {name!r}")


new_screen()
klopt(not shown("accessButton"), "accessibility: with only the clock there is no button")
open_field()
klopt(choices() == [False] * 3 and shown("accessButton") and not shown("accessPanel") and not shown("screenKeyboard"),
      f"accessibility: a button next to the password field, and all off to begin with ({choices()})")
click(kind("accessButton"))
klopt(shown("accessPanel") and find("access-largeText").property("activeFocus")
      and accessible(kind("accessButton")).text(QAccessible.Text.Name) in ("Toegankelijkheid", "Accessibility"),
      "accessibility: the button opens the three switches, and the keyboard is on the first")
klopt(not [i for i in kind("accessButton").childItems() if i.property("target") is not None and i.isVisible()],
      "accessibility: the name of the button does not stick out behind the switches")
QTest.mouseClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(40, 40))
wacht(50)
klopt(not shown("accessPanel") and shown("invoerBlok") and veld.property("activeFocus"), "accessibility: a click next to it closes it")
# Without a mouse: Tab to the button, Enter, the arrows, space, Escape.
for _ in range(6):
    QTest.keyClick(view, Qt.Key.Key_Tab)
    if kind("accessButton").property("activeFocus"):
        break
for _key in (Qt.Key.Key_Return, Qt.Key.Key_Space, Qt.Key.Key_Down, Qt.Key.Key_Space):
    QTest.keyClick(view, _key)
    wacht(50)
klopt(choices() == [True, True, False] and shown("accessPanel"),
      f"accessibility: with the keys alone you get there and switch on what you want ({choices()})")
QTest.keyClick(view, Qt.Key.Key_Escape)
QTest.keyClick(view, "a")
wacht(300)
klopt(not shown("accessPanel") and veld.property("text") == "a", "accessibility: Escape closes it, and you type your password")
_height, _edge = place(veld.parentItem()).height(), view.grabWindow().pixelColor(1270, 400).name()
klopt(abs(_height - 1.5 * veld.parentItem().height()) < 1 and _edge == "#000000",
      f"accessibility: large text is 1.5 times as large, high contrast has no picture behind it ({_height}, {_edge})")
if FOTO:
    click(kind("accessButton"))
    view.grabWindow().save(f"{FOTO}/lock-accessibility.png")
klopt(_remembered.exists() and _remembered.stat().st_uid == os.getuid(), "accessibility: it is written down, in your own folder")

# Lock again: the same choice, at once (also with only the clock); and a screen reader can switch it.
new_screen()
klopt(choices() == [True, True, False], f"accessibility: remembered the next time ({choices()})")
if FOTO:
    view.grabWindow().save(f"{FOTO}/lock-clock-contrast.png")
open_field()
click(kind("accessButton"))
_state = []
for _name in ("largeText", "contrast"):
    _state.append(accessible(find(f"access-{_name}")).state().checked)
    press(find(f"access-{_name}"))
    _state.append(accessible(find(f"access-{_name}")).state().checked)
press(find("access-screenKeys"))
klopt(_state == [1, 0, 1, 0] and choices() == [False, False, True], f"accessibility: a screen reader hears and changes the switches ({_state}, {choices()})")
klopt(shown("screenKeyboard") and not shown("accessPanel") and veld.property("activeFocus"),
      "on-screen keyboard: there at once, the switches are gone, and the field is ready")

# The on-screen keyboard alone unlocks. (Every character: tools/test_sddm_thema.py; it is the same keyboard.)
for _k in ("shift", "a", "b", "symbols", "!", "€", "abc", "accents", "é", "abc", "x", "erase"):
    click(find(f"key-{_k}"))
klopt(veld.property("text") == "Ab!€é", f"on-screen keyboard: what you see on the key arrives in the field ({veld.property('text')!r})")
veld.setProperty("text", "")
auth.antwoorden.clear()
click(find("key-q"))
click(find("key-enter"))
click(find("key-w"))
klopt(auth.antwoorden == ["q"] and veld.property("text") == "", f"on-screen keyboard: Enter tries it; nothing is typed while you wait ({auth.antwoorden})")
wacht(3200)
gestopt.clear()
for _k in ("g", "o", "e", "d", "enter"):
    click(find(f"key-{_k}"))
klopt(gestopt == [True], f"on-screen keyboard: the right password unlocks ({auth.antwoorden})")
_order = {}
for _layout in ("us", "fr", "de"):
    kde_keyboard.set_layouts([_layout], 0)
    wacht(50)
    _order[_layout] = "".join(kind("screenKeyboard").property("letters").toVariant()[0][:6])
kde_keyboard.set_layouts([], 0)
klopt(_order == {"us": "qwerty", "fr": "azerty", "de": "qwertz"}, f"on-screen keyboard: the order of your own keyboard ({_order})")
QTest.keyClick(view, Qt.Key.Key_Escape)
wacht(300)
klopt(shown("grooteKlok") and not shown("screenKeyboard"), "on-screen keyboard: not with only the clock")

# Nothing over each other or cut off, on small screens too, with every combination that takes room, and when a message comes.
_over, _moves = {}, {}
_letters = app.font()
kde_keyboard.press_caps_lock()
for _points in (10, 15):   # 15: the letters of your desktop are at their largest (Settings > Text size)
    _font = app.font()
    _font.setPointSize(_points)
    app.setFont(_font)
    new_screen()
    root.setProperty("suspendToRamSupported", True)
    for _size in ((1920, 1080), (1280, 800), (1280, 720), (1024, 600), (540, 960)):
        view.resize(*_size)
        for _large in (False, True):
            root.setProperty("largeText", _large)
            _case = f"{_size}, {_points} points, large={_large}"
            wacht(50)
            _screen = QRectF(0, 0, *_size)
            for _part in kind("grooteKlok").childItems():
                if _part.property("paintedWidth") and not _screen.contains(place(_part).adjusted(0, 0, -place(_part).width() + _part.property(
                        "paintedWidth") * root.property("zoom"), 0)):
                    _over[f"{_case}: the clock"] = place(_part).getRect()
            for _keys in (False, True):
                root.setProperty("screenKeys", _keys)
                open_field()
                root.setProperty("screenKeys", _keys)   # (it was read again)
                root.setProperty("largeText", _large)
                wacht(50)
                _before = place(veld.parentItem()).y()
                root.setProperty("melding", root.metaObject() and "Het wachtwoord klopt niet. Probeer het nog eens.")
                wacht(50)
                if abs(place(veld.parentItem()).y() - _before) > 1:
                    _moves[f"{_case}, keyboard={_keys}"] = place(veld.parentItem()).y() - _before
                _seen = {n: place(i) for n, i in (("field", veld.parentItem()), ("message", kind("melding")), ("name", kind("name")),
                         ("picture", kind("picture")), ("keyboard", kind("screenKeyboard")), ("sleep", kind("slaapKnop")),
                         ("accessibility", kind("accessButton"))) if i.isVisible()}
                _names = list(_seen)
                _bad = [n for n in _names if not _screen.contains(_seen[n])]
                _bad += [(a, b) for i, a in enumerate(_names) for b in _names[i + 1:]
                         if _seen[a].adjusted(1, 1, -1, -1).intersects(_seen[b].adjusted(1, 1, -1, -1))]
                if _bad or not {"field", "message", "accessibility", "sleep"} <= set(_names) or ("keyboard" in _names) != _keys:
                    _over[f"{_case}, keyboard={_keys}"] = _bad or _names
                kind("accessPanel").setProperty("visible", True)
                if not _screen.contains(place(kind("accessPanel"))):
                    _over[f"{_case}, keyboard={_keys}: the switches"] = place(kind("accessPanel")).getRect()
                if FOTO and _keys:
                    kind("accessPanel").setProperty("visible", False)
                    view.grabWindow().save(f"{FOTO}/lock-keys-{_size[0]}-{_points}-{_large}.png")
                root.metaObject().invokeMethod(root, "verberg")
                wacht(20)
app.setFont(_letters)
kde_keyboard.press_caps_lock()
klopt(not _over, f"accessibility: nothing is cut off or over something else, also with large text on a small screen ({_over})")
klopt(not _moves, f"accessibility: a message does not move the password field ({_moves})")

# High contrast: 7:1 for what you read, on what is really drawn.
def bright(colour) -> float:
    return sum(w * (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
               for w, c in zip((0.2126, 0.7152, 0.0722), (colour.redF(), colour.greenF(), colour.blueF())))


new_screen()
root.setProperty("contrast", True)
_low = {}
for _step in ("clock", "field"):
    if _step == "field":
        open_field()
        root.setProperty("contrast", True)
        root.setProperty("suspendToRamSupported", True)
        wacht(100)
    for _name in (("grooteKlok",) if _step == "clock" else ("wachtwoord", "name", "kijkKnop", "ontgrendelKnop", "accessButton", "slaapKnop")):
        _image = view.grabWindow()
        _box = place(kind(_name)).toRect().adjusted(6, 6, -6, -6)
        _light = [bright(_image.pixelColor(x, y)) for x in range(_box.left(), _box.right()) for y in range(_box.top(), _box.bottom())]
        _ratio = (max(_light) + 0.05) / (min(_light) + 0.05)
        if _ratio < 7:
            _low[_name] = round(_ratio, 1)
klopt(not _low, f"high contrast: at least 7:1 for the clock, the field, your name and the buttons ({_low})")

# Your desktop has a contrast theme: the lock screen too, until you choose otherwise here.
_seen = []
_remembered.unlink()
for _scheme in ("BugOSDark", "BugOSContrastDesert"):
    (_config / "kdeglobals").write_text(f"[General]\nColorScheme={_scheme}\n")
    new_screen()
    _seen.append(root.property("contrast"))
klopt(_seen == [False, True] and not _remembered.exists(), f"high contrast: goes along with the contrast theme of your desktop ({_seen})")
open_field()
click(kind("accessButton"))
press(find("access-contrast"))
new_screen()
klopt(not root.property("contrast") and (_config / "kdeglobals").read_text() == "[General]\nColorScheme=BugOSContrastDesert\n",
      "high contrast: what you choose here counts, and your desktop stays as it is")

# After a fingerprint: no keyboard needed, and the button stays the way on.
root.setProperty("screenKeys", True)
auth._had_prompt = False
auth.succeeded.emit()
wacht(300)
click(kind("accessButton"))
_opened = shown("accessPanel")
QTest.keyClick(view, Qt.Key.Key_Escape)
wacht(50)
klopt(_opened and not shown("screenKeyboard") and kind("zonderWachtwoordKnop").property("activeFocus"),
      "accessibility: after a fingerprint no on-screen keyboard, and closing the switches goes back to Unlock")
auth._had_prompt = True

# What was remembered cannot be read or written, or the file for it does not load: you can still unlock.
_works = {}
_remembered.unlink()
_remembered.mkdir()
for _case in ("a folder in its place", "no Access.qml"):
    if _case == "no Access.qml":
        (_qml.parent / "Access.qml").write_text("import Not.There\nItem {}\n")
    new_screen()
    open_field()
    click(kind("accessButton"))
    click(find("access-largeText"))
    QTest.keyClick(view, Qt.Key.Key_Escape)
    gestopt.clear()
    for _k in "goed":
        QTest.keyClick(view, _k)
    QTest.keyClick(view, Qt.Key.Key_Return)
    wacht(100)
    _works[_case] = root.property("largeText") and gestopt == [True]
klopt(all(_works.values()), f"accessibility: when it cannot be remembered it still works, and so does unlocking ({_works})")
klopt(not [f for f in fouten_qml if "Binding loop" in f or "ReferenceError" in f or "TypeError" in f],
      f"QML finds no fault in the lock screen ({[f for f in fouten_qml if 'Binding loop' in f or 'Error' in f][:3]})")

# The switches and the keyboard are the same file as on the sign-in screen: change both.
_signin = ROOT / "system_files/usr/share/sddm/themes/bugos"
_differ = [n for n in ("AccessPanel.qml", "OnScreenKeyboard.qml")
           if (_signin / n).read_bytes() != (PAKKET / "contents/lockscreen" / n).read_bytes()]
klopt(not _differ, f"accessibility: the sign-in screen and the lock screen have the same switches and the same keyboard ({_differ})")

# Het pakket
meta = json.loads((PAKKET / "metadata.json").read_text())
klopt(meta.get("KPackageStructure") == "Plasma/Shell" and meta.get("X-Plasma-APIVersion") == "2"
      and meta["KPlugin"]["Id"] == "org.bugos.schil",
      "het pakket: Plasma/Shell, API-versie 2 (anders valt kscreenlocker terug op KDE), id org.bugos.schil")
env = (ROOT / "system_files/etc/xdg/plasma-workspace/env/bugos-schil.sh").read_text()
klopt("export PLASMA_DEFAULT_SHELL=org.bugos.schil" in env and "unset-environment" in env,
      "met het nieuwe bureaublad het BugOS-vergrendelscherm; klassiek haalt het weg (bugos-schil.sh)")
_scaled = subprocess.run([sys.executable, __file__, "--scaled"], capture_output=True, text=True, timeout=60,
                         env=dict(os.environ, QT_SCALE_FACTOR="1.5"))
print(_scaled.stdout, end="")
klopt(_scaled.returncode == 0, "a screen at 150 %: every check above" + ("" if _scaled.returncode == 0 else f" ({_scaled.stderr[-400:]})"))

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.stdout.flush()
os._exit(1 if fouten else 0)
