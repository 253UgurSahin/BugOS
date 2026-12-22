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
  - de namen die kscreenlocker op het scherm zoekt (locked, viewVisible, suspendToRam ...) bestaan;
  - slaapstand alleen als het kan; het pakket zelf (metadata) klopt.

Met BUGOS_SHELL_FOTO=<map> ook schermafbeeldingen.
Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_lockscreen.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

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

for naam, venster_kleur, map_, achter in (("light", "#F6F5F5", "images_dark", "#0e0f13"),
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
