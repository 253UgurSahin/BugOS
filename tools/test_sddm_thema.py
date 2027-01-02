#!/usr/bin/env python3
"""Test van het BugOS-inlogscherm (het SDDM-thema 'bugos', fase 3 van docs/STANDALONE.md).

SDDM controleert het wachtwoord zelf (PAM); hier staat er een nep-'sddm' voor in de plaats, met dezelfde namen als in de
broncode van SDDM (GreeterApp.cpp, GreeterProxy.h, UserModel, SessionModel). Wat we nagaan:
  - de laatste gebruiker staat klaar, met zijn naam; Enter geeft naam, wachtwoord en sessie aan sddm.login;
  - fout wachtwoord: een melding, het veld leeg; Caps Lock: dat zegt het scherm ook, and the keyboard layout is there;
  - refused for another reason (screen time, an account that expired): that reason, not 'the password is not right';
  - een andere gebruiker kiezen (pijltjes), een andere sessie (de proefsessie met de nieuwe schil);
  - geen gebruikerslijst: dan typ je je inlognaam;
  - de knoppen voor slaapstand, opnieuw opstarten en uitzetten alleen als het kan, en ze werken;
  - het inlogvak op één scherm, ook als dat scherm later kwam of terugkwam; op een tweede scherm alleen de achtergrond;
  - Accessibility: large text, high contrast and the on-screen keyboard, with the mouse, the keys and a screen reader; it is
    remembered; every character of a password can be typed; nothing over each other on a small screen;
  - het thema zelf (metadata: Qt 6, Main.qml), de SDDM-instelling en het vangnet.

Met BUGOS_SHELL_FOTO=<map> ook schermafbeeldingen.
Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_sddm_thema.py
"""

from __future__ import annotations

import configparser
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import (  # noqa: E402
    Property, QAbstractListModel, QDate, QDateTime, QLocale, QModelIndex, QObject, QPoint, Qt, QRectF, QTime, QUrl, Signal, Slot,
    qInstallMessageHandler,
)
from PySide6.QtGui import QAccessible, QAccessibleActionInterface, QColor, QGuiApplication  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import fake_keyboard_qml  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
THEMA = ROOT / "system_files" / "usr" / "share" / "sddm" / "themes" / "bugos"
FOTO = os.environ.get("BUGOS_SHELL_FOTO", "")
fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


class Lijst(QAbstractListModel):
    def __init__(self, rollen: list[str], rijen: list[dict], laatste: int, laatste_gebruiker: str = "jan"):
        super().__init__()
        self._laatste_gebruiker = laatste_gebruiker
        self.rollen = {Qt.ItemDataRole.UserRole + 1 + i: r.encode() for i, r in enumerate(rollen)}
        self.rijen = rijen
        self._laatste = laatste

    def rowCount(self, _o=QModelIndex()):  # noqa: N802
        return len(self.rijen)

    def data(self, index, rol):
        naam = self.rollen.get(rol)
        return self.rijen[index.row()].get(naam.decode()) if naam else None

    def roleNames(self):  # noqa: N802
        return self.rollen

    lastIndex = Property(int, lambda self: self._laatste, constant=True)
    lastUser = Property(str, lambda self: self._laatste_gebruiker, constant=True)
    count = Property(int, lambda self: len(self.rijen), constant=True)


class NepSddm(QObject):
    loginFailed = Signal()
    loginSucceeded = Signal()
    informationMessage = Signal(str)
    veranderd = Signal()

    def __init__(self, kan=True):
        super().__init__()
        self.pogingen: list[tuple[str, str, int]] = []
        self.gedaan: list[str] = []
        self._kan = kan

    canPowerOff = Property(bool, lambda self: self._kan, notify=veranderd)
    canReboot = Property(bool, lambda self: self._kan, notify=veranderd)
    canSuspend = Property(bool, lambda self: self._kan, notify=veranderd)
    hostName = Property(str, lambda self: "bugos-laptop", constant=True)

    @Slot(str, str, int)
    def login(self, naam, wachtwoord, sessie):
        self.pogingen.append((naam, wachtwoord, sessie))

    @Slot()
    def powerOff(self):  # noqa: N802
        self.gedaan.append("uit")

    @Slot()
    def reboot(self):
        self.gedaan.append("herstart")

    @Slot()
    def suspend(self):
        self.gedaan.append("slaap")


class NepToetsenbord(QObject):
    """SDDM's own 'keyboard' as it is on Wayland: nobody fills it in (waylandkeyboardbackend.cpp has only empty functions)."""
    capsLock = Property(bool, lambda self: False, constant=True)
    layouts = Property("QVariantList", lambda self: [], constant=True)
    currentLayout = Property(int, lambda self: 0, constant=True)


class NepConfig(QObject):
    background = Property(str, lambda self: str(ROOT / "system_files/usr/share/wallpapers/bugos/contents/images_dark/3840x2160.jpg"),
                          constant=True)


_folder = tempfile.TemporaryDirectory(prefix="bugos-sddm-")
os.environ["XDG_CONFIG_HOME"] = str(Path(_folder.name) / "config")   # what the sign-in screen remembers (Access.qml)
_said: list[str] = []      # what QML complains about


def _listen(_kind, _context, text: str) -> None:
    _said.append(text)
    print(text, file=sys.stderr)


qInstallMessageHandler(_listen)
app = QGuiApplication(sys.argv)
kde_keyboard = fake_keyboard_qml.Keyboard(Path(_folder.name) / "qml")
GEBRUIKERS = [{"name": "bugie", "realName": "Bugie Lieveheer", "icon": "", "needsPassword": True, "homeDir": "/home/bugie"},
              {"name": "jan", "realName": "Jan", "icon": "", "needsPassword": True, "homeDir": "/home/jan"}]
SESSIES = [{"name": "BugOS", "file": "plasma.desktop", "comment": "The BugOS desktop"},
           {"name": "BugOS klassiek (Plasma)", "file": "z-bugos-klassiek.desktop", "comment": ""}]


def laad(gebruikers, sessies, primair=True, kan=True, laatste_gebruiker="jan", laatste_sessie=0, screen=None, kde=True, size=(1280, 800)):
    view = QQuickView()
    if kde:
        kde_keyboard.add_to(view.engine())
    if screen is not None:   # SDDM makes a window for each monitor (GreeterApp::addViewForScreen)
        view.setScreen(screen)
        view.setPosition(screen.geometry().topLeft())
    sddm, toets, conf = NepSddm(kan), NepToetsenbord(), NepConfig()
    users = Lijst(["name", "realName", "homeDir", "icon", "needsPassword"], gebruikers, 1 if len(gebruikers) > 1 else 0,
                  laatste_gebruiker)
    sess = Lijst(["file", "type", "name", "exec", "comment"], sessies, laatste_sessie)
    ctx = view.rootContext()
    for naam, obj in (("sddm", sddm), ("userModel", users), ("sessionModel", sess), ("keyboard", toets),
                      ("config", conf), ("primaryScreen", primair)):
        ctx.setContextProperty(naam, obj)
    view._houd = (sddm, toets, users, sess, conf)   # niet opruimen
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.resize(*size)
    view.setSource(QUrl.fromLocalFile(str(THEMA / "Main.qml")))
    view.show()
    # Zonder vensterbeheer (Xvfb) wordt een venster niet vanzelf actief, en dan komen de toetsen nergens aan.
    view.requestActivate()
    eind = time.time() + 2
    while not view.isActive() and time.time() < eind:
        QTest.qWait(20)
    return view, sddm, toets


def wacht(ms: int = 150) -> None:
    # At least five rounds of events, however busy the computer is: what QML does 'later' (Qt.callLater, a queued call)
    # needs a next round. By the clock alone, one slow repaint used up all the time and the check looked too early.
    eind, rondes = time.monotonic() + ms / 1000, 0
    while rondes < 5 or time.monotonic() < eind:
        app.processEvents()
        time.sleep(0.01)
        rondes += 1


def box_on(*views) -> list[bool]:
    """On which of these monitors are the clock and the sign-in box?"""
    return [all(v.rootObject().findChild(QObject, n).property("visible") for n in ("klok", "inlogBlok")) for v in views]


if "--two-monitors" in sys.argv:   # the same theme on a computer with two monitors (started below, in its own process)
    one, two = QGuiApplication.screens()
    # SDDM says 'primaryScreen' once, when it makes a window. The first of three monitors went away: nobody has it any more.
    left, right = laad(GEBRUIKERS, SESSIES, primair=False, screen=one)[0], laad(GEBRUIKERS, SESSIES, primair=False, screen=two)[0]
    wacht(200)
    klopt(sum(box_on(left, right)) == 1,
          f"two monitors, SDDM's primary one is gone: the sign-in box is on one of the two that are left ({box_on(left, right)})")
    left.hide()
    right.hide()
    first, second = laad(GEBRUIKERS, SESSIES, screen=one)[0], laad(GEBRUIKERS, SESSIES, primair=False, screen=two)[0]
    wacht(200)
    klopt(sum(box_on(first, second)) == 1, f"two monitors: the sign-in box on one, only the wallpaper on the other ({box_on(first, second)})")

    # B194: KWin gives the keyboard to the window that opened last, the second monitor's here: the box must be there.
    def typing_arrives(view) -> bool:
        field = view.rootObject().findChild(QObject, "wachtwoord")
        field.setProperty("text", "")
        QTest.keyClick(view, "g")
        return view.isActive() and field.property("activeFocus") is True and field.property("text") == "g"

    klopt(second.isActive() and box_on(first, second) == [False, True] and typing_arrives(second),
          f"the sign-in box is on the monitor that has the keyboard, and typing arrives in it ({box_on(first, second)})")
    first.requestActivate()
    wacht(200)
    klopt(first.isActive() and box_on(first, second) == [True, False] and typing_arrives(first),
          f"a click on the other monitor: the box comes along, ready to type in ({box_on(first, second)})")
    sys.exit(1 if fouten else 0)

view, sddm, toets = laad(GEBRUIKERS, SESSIES)
klopt(view.status() == QQuickView.Status.Ready, f"Main.qml laadt ({[e.toString() for e in view.errors()][:2]})")
if view.status() != QQuickView.Status.Ready:
    sys.exit(1)
root = view.rootObject()
# The wallpaper was read at the width of the window in Qt's units, so at 150 % it was enlarged: blurry (B342).
_wallpaper, _scale = root.findChild(QObject, "wallpaper"), view.devicePixelRatio()
_size = _wallpaper.property("sourceSize").toTuple() if _wallpaper else None
klopt(_size == (round(1280 * _scale), round(800 * _scale)), f"the wallpaper has as many pixels as the screen at {_scale:.0%} ({_size})")
if "--scaled" in sys.argv:   # the same theme at 150 % (started below, in its own process)
    sys.exit(1 if fouten else 0)


def zoek(wortel, naam: str):
    """Op naam zoeken, ook tussen de onderdelen van een Repeater (die hangen alleen in de boom van zichtbare
    onderdelen, niet in die van findChild)."""
    gevonden = wortel.findChild(QObject, naam)
    if gevonden is not None:
        return gevonden
    te_doen = [wortel]
    while te_doen:
        item = te_doen.pop()
        if item.objectName() == naam:
            return item
        te_doen.extend(item.childItems())
    return None


def kind(naam: str):
    return zoek(root, naam)


def accessible(item):
    return QAccessible.queryAccessibleInterface(item)


def press(item) -> None:
    """What a screen reader does with a button."""
    accessible(item).actionInterface().doAction(QAccessibleActionInterface.pressAction())
    wacht()


wacht(300)
klopt(kind("naam").property("text") == "Jan", f"de laatste gebruiker staat klaar ({kind('naam').property('text')!r})")
if FOTO:
    Path(FOTO).mkdir(parents=True, exist_ok=True)
    view.grabWindow().scaled(960, 600).save(f"{FOTO}/inlogscherm.png")
# B162: the time and the date as the region writes them, the same as on the lock screen and the taskbar.
_clock = {}
_five_past_two = QDateTime(QDate(2026, 12, 22), QTime(14, 5))
for _name in ("en_US", "en_GB", "en_IE", "nl_NL", "es_ES", "tr_TR", "hu_HU", "lt_LT"):
    QLocale.setDefault(QLocale(_name))
    root.setProperty("nu", _five_past_two.addSecs(-1))
    root.setProperty("nu", _five_past_two)
    _clock[_name] = [x.property("text").replace("\u202f", " ") for x in kind("klok").childItems()]
QLocale.setDefault(QLocale.system())
klopt([_clock[n][0] for n in ("en_US", "en_GB", "en_IE", "nl_NL")] == ["2:05 PM", "14:05", "14:05", "14:05"],
      f"clock: 12 or 24 hours, as the region writes it ({ {n: v[0] for n, v in _clock.items()} })")
klopt([_clock[n][1] for n in _clock] == [
    "Tuesday, December 22", "Tuesday 22 December" if "," not in _clock["en_GB"][1] else "Tuesday, 22 December",
    "Tuesday 22 December", "dinsdag 22 december", "martes, 22 de diciembre", "22 Aralık Salı", "december 22., kedd",
    "gruodžio 22 d., antradienis"],
      f"date: in the order of the region, without the year and what belongs to it ({ {n: v[1] for n, v in _clock.items()} })")
for t in "geheim":
    QTest.keyClick(view, t)
QTest.keyClick(view, Qt.Key.Key_Return)
wacht()
klopt(sddm.pogingen == [("jan", "geheim", 0)], f"Enter: naam, wachtwoord en sessie naar sddm.login ({sddm.pogingen})")
sddm.loginFailed.emit()
wacht()
melding = kind("melding").property("text")
klopt(("klopt niet" in melding or "not right" in melding) and kind("wachtwoord").property("text") == "",
      f"fout wachtwoord: een melding en het veld leeg ({melding!r})")
klopt(accessible(kind("melding")).text(QAccessible.Text.Name) == melding,
      f"a screen reader gets that message as well ({accessible(kind('melding')).text(QAccessible.Text.Name)!r})")


def refused(*said: tuple[str, bool]) -> str:
    """Type a password, press Enter, and SDDM refuses. said: what the greeter hears, (a line of PAM, does loginFailed come
    with it); SDDM ends with loginFailed once more (0.21, Display.cpp: slotAuthError, slotAuthenticationFinished)."""
    QTest.keyClick(view, "x")
    QTest.keyClick(view, Qt.Key.Key_Return)
    for line, failed in said:
        sddm.informationMessage.emit(line)
        if failed:
            sddm.loginFailed.emit()
    sddm.loginFailed.emit()
    wacht()
    return kind("melding").property("text")


# B142: PAM's own word for a refusal comes last, in the language of the computer. What a PAM module said before it is why:
# the password can be right then.
_wrong = refused(("Authenticatiefout", True))
klopt(_wrong == melding, f"a wrong password as SDDM really tells it: the same message ({_wrong!r})")
_time = refused(("Er is nu geen schermtijd.", False), ("Toegang geweigerd", True))
klopt(_time == "Er is nu geen schermtijd." and kind("wachtwoord").property("text") == "",
      f"B142: outside a child's hours: screen time is the reason, not the password ({_time!r})")
_expired = refused(("Your account has expired.", True), ("User account has expired", True))
klopt(_expired == "Your account has expired.", f"B142: any other reason that PAM gives, too ({_expired!r})")
klopt(refused(("Authentication failure", True)) == melding, "B142: and then a wrong password is a wrong password again")
kde_keyboard.press_caps_lock()
wacht()
_caps = kind("melding").property("text")
klopt("Caps Lock" in _caps and melding in _caps and kind("melding").property("visible"),
      f"Caps Lock aan: dat zegt het scherm ook ({_caps!r})")
kde_keyboard.press_caps_lock()
wacht()
klopt(kind("melding").property("text") == melding, "Caps Lock off again: only what was wrong with the password")
klopt(not kind("toetsenbord").property("visible"), "the keyboard layout is not known: no letters")
kde_keyboard.set_layouts(["us", "nl"], 1)
wacht()
klopt(kind("toetsenbord").property("visible") and kind("toetsenbord").property("text") == "NL",
      f"the keyboard layout you type with is at the bottom ({kind('toetsenbord').property('text')!r})")
# Without those parts of Plasma there is still a sign-in screen.
view7, sddm7, _ = laad(GEBRUIKERS, SESSIES, kde=False)
wacht(200)
QTest.keyClick(view7, "g")
QTest.keyClick(view7, Qt.Key.Key_Return)
wacht()
klopt(sddm7.pogingen == [("jan", "g", 0)] and not zoek(view7.rootObject(), "toetsenbord").property("visible"),
      f"without KDE's Caps Lock and keyboard layout you can sign in as well ({sddm7.pogingen})")
view7.close()
view.requestActivate()
wacht()

# Een andere gebruiker en een andere sessie
QTest.keyClick(view, Qt.Key.Key_Up)
wacht()
klopt(kind("naam").property("text") == "Bugie Lieveheer", "pijltje: een andere gebruiker")
klopt(kind("sessieKnop").property("visible"), "een keus van sessies: de knop staat er")
klopt(kind("gebruikersRij").property("visible") and kind("gebruiker-0") is not None and kind("gebruiker-1") is not None,
      "meer mensen op de computer: hun foto's staan onder het wachtwoordveld")


def klik(view_, item):
    QTest.mouseClick(view_, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     item.mapToScene(item.boundingRect().center()).toPoint())
    wacht()


klik(view, kind("sessieKnop"))
klopt(kind("sessieLijst").property("visible"), "klik op de sessie: de lijst met sessies gaat open")
if FOTO:
    view.grabWindow().scaled(960, 600).save(f"{FOTO}/inlogscherm-sessies.png")
QTest.keyClick(view, Qt.Key.Key_Escape)
wacht()
klopt(not kind("sessieLijst").property("visible") and kind("wachtwoord").property("activeFocus"),
      "Escape: de lijst dicht, terug in het wachtwoordveld")
klik(view, kind("sessieKnop"))
klik(view, kind("sessie-1"))
klopt(root.property("sessie") == 1 and not kind("sessieLijst").property("visible"),
      "een sessie kiezen in de lijst: gekozen, en de lijst gaat dicht")
klopt(kind("wachtwoord").property("activeFocus"), "na het kiezen kun je meteen je wachtwoord typen")
sddm.pogingen.clear()
for t in "x":
    QTest.keyClick(view, t)
QTest.keyClick(view, Qt.Key.Key_Enter)
wacht()
klopt(sddm.pogingen == [("bugie", "x", 1)], f"inloggen in de gekozen sessie (BugOS klassiek) ({sddm.pogingen})")
sddm.loginFailed.emit()
wacht()

# Het oogje: het wachtwoord even laten zien
for t in "abc":
    QTest.keyClick(view, t)
wacht()
klopt(kind("wachtwoord").property("displayText") == "●●●", "het wachtwoord is verborgen (bolletjes)")
klik(view, kind("kijkKnop"))
klopt(kind("wachtwoord").property("displayText") == "abc" and kind("wachtwoord").property("activeFocus"),
      "het oogje: het wachtwoord is te zien, en je typt gewoon verder")
if FOTO:
    view.grabWindow().scaled(960, 600).save(f"{FOTO}/inlogscherm-oog.png")
# The same without a mouse and for a screen reader (B224): Tab goes to the eye and back to the field, space presses it.
_eye, _seen = kind("kijkKnop"), []
QTest.keyClick(view, Qt.Key.Key_Tab)
for _ in range(2):
    QTest.keyClick(view, Qt.Key.Key_Space)
    wacht()
    _seen.append((_eye.property("activeFocus"), kind("wachtwoord").property("displayText"), accessible(_eye).state().checked))
QTest.keyClick(view, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
klopt(_seen == [(True, "●●●", 0), (True, "abc", 1)] and kind("wachtwoord").property("activeFocus")
      and kind("wachtwoord").property("text") == "abc",
      f"the keyboard: Tab goes to the eye, space hides and shows the password, Shift+Tab goes back ({_seen})")
_seen = []
for _ in range(2):
    press(_eye)
    _seen.append((kind("wachtwoord").property("displayText"), accessible(_eye).state().checked))
klopt(_seen == [("●●●", 0), ("abc", 1)], f"a screen reader can press the eye, and hears what it is now ({_seen})")
kind("wachtwoord").forceActiveFocus()
QTest.keyClick(view, Qt.Key.Key_Down)
wacht()
klopt(not kind("kijkKnop").property("aan") and kind("wachtwoord").property("text") == "",
      "een andere gebruiker: het veld leeg en weer verborgen")

# Een andere gebruiker kiezen door op zijn foto te klikken
klik(view, kind("gebruiker-1"))
klopt(kind("naam").property("text") == "Jan" and kind("wachtwoord").property("activeFocus"),
      "klik op een foto: die gebruiker is gekozen, en je typt meteen je wachtwoord")
sddm.pogingen.clear()
press(kind("gebruiker-0"))
_who = kind("naam").property("text")
press(kind("sessieKnop"))
press(kind("sessie-0"))
QTest.keyClick(view, "y")
press(kind("inlogKnop"))
klopt(_who == "Bugie Lieveheer" and sddm.pogingen == [("bugie", "y", 0)],
      f"a screen reader can choose who signs in, choose the desktop and press Sign in ({_who!r}, {sddm.pogingen})")
sddm.loginFailed.emit()
klik(view, kind("gebruiker-1"))

# Aan/uit: ronde knoppen met alleen een pictogram; de naam als uitleg bij aanwijzen
uit = kind("knop-uit")
QTest.mouseMove(view, uit.mapToScene(uit.boundingRect().center()).toPoint())
wacht(200)
uitleg = [k for k in uit.childItems() if k.property("tekst") is not None]
klopt(bool(uitleg) and uitleg[0].property("visible") and uitleg[0].property("tekst") in ("Uitzetten", "Shut down"),
      "muis op de knop: de uitleg ('Uitzetten') verschijnt")
if uitleg:
    tip = uitleg[0]
    links = tip.mapToItem(root, 0, 0).x()
    klopt(links >= 0 and links + tip.property("width") <= root.property("width"),
          f"de uitleg blijft binnen het scherm (ook bij de knop in de hoek) ({links:.0f})")
if FOTO:
    view.grabWindow().scaled(960, 600).save(f"{FOTO}/inlogscherm-uitleg.png")
# The name of a person stays clear of the password field above the photos.
_photo = kind("gebruiker-0")
QTest.mouseMove(view, _photo.mapToScene(_photo.boundingRect().center()).toPoint())
wacht(200)
_name = [k for k in _photo.childItems() if k.property("tekst") is not None and k.property("visible")]
_field = kind("wachtwoord")
_bottom = _field.mapToItem(root, 0, _field.property("height")).y()
klopt(bool(_name) and _name[0].mapToItem(root, 0, 0).y() >= _bottom
      and _name[0].mapToItem(root, 0, _name[0].property("height")).y() <= root.property("height"),
      "mouse on the photo of a person: the name is below the password field and on the screen")
if FOTO:
    view.grabWindow().scaled(960, 600).save(f"{FOTO}/inlogscherm-naam.png")
QTest.mouseMove(view, QPoint(5, 5))
wacht()
for naam in ("knop-slaap", "knop-herstart", "knop-uit"):
    klopt(kind(naam) is not None and kind(naam).property("visible"), f"{naam}: zichtbaar als het kan")
# Klikken op Opnieuw opstarten: naar sddm.reboot
knop = kind("knop-herstart")
QTest.mouseClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                 knop.mapToScene(knop.boundingRect().center()).toPoint())
wacht()
klopt(sddm.gedaan == ["herstart"], f"Opnieuw opstarten werkt ({sddm.gedaan})")
view.close()
view2, sddm2, _ = laad(GEBRUIKERS[:1], SESSIES[:1], kan=False)
wacht(200)
r2 = view2.rootObject()
klopt(not zoek(r2, "knop-uit").property("visible") and not zoek(r2, "sessieKnop").property("visible")
      and not zoek(r2, "gebruikersRij").property("visible"),
      "kan niet uitzetten, één sessie, één gebruiker: die knoppen staan er niet")
view2.close()

# Geen gebruikerslijst: inlognaam typen
view3, sddm3, _ = laad([], SESSIES)
wacht(200)
r3 = view3.rootObject()
klopt(r3.findChild(QObject, "naamVeld").property("activeFocus"), "geen gebruikerslijst: eerst je inlognaam typen")
for t in "piet":
    QTest.keyClick(view3, t)
QTest.keyClick(view3, Qt.Key.Key_Return)
for t in "pw":
    QTest.keyClick(view3, t)
QTest.keyClick(view3, Qt.Key.Key_Return)
wacht()
klopt(sddm3.pogingen == [("piet", "pw", 0)], f"met een getypte naam inloggen ({sddm3.pogingen})")
view3.close()

# Tweede scherm: alleen de achtergrond
# First sign-in on this computer (no last user): SDDM gives index 0, the first session file by name, which is the
# classic desktop (z-bugos-klassiek.desktop sorts before plasma.desktop). The theme picks BugOS itself then.
_klassiek_eerst = [SESSIES[1], SESSIES[0]]
view5, sddm5, _ = laad(GEBRUIKERS, _klassiek_eerst, laatste_gebruiker="", laatste_sessie=0)
klopt(view5.rootObject().property("sessie") == 1,
      f"first sign-in: the BugOS session, not the classic one SDDM puts first ({view5.rootObject().property('sessie')})")
# Signed in before with the classic desktop on purpose: that stays.
view6, _, _ = laad(GEBRUIKERS, _klassiek_eerst, laatste_gebruiker="jan", laatste_sessie=0)
klopt(view6.rootObject().property("sessie") == 0, "signed in before: the session you used last time stays")

# Console mode (zz-bugos-console.desktop, docs/GAME_MODE.md): opt-in, so a new user never lands in it. Its file name
# sorts after every other session (SDDM lists them by file name, QDir::LocaleAware), and whatever order SDDM gives,
# the theme picks the BugOS desktop for a first sign-in.
import itertools  # noqa: E402
import locale  # noqa: E402

_wsess = ROOT / "system_files/usr/share/wayland-sessions"
_console_file = _wsess / "zz-bugos-console.desktop"
klopt(_console_file.is_file() and "Name=BugOS Console mode" in _console_file.read_text(encoding="utf-8"),
      "Console mode: the session file is there, named 'BugOS Console mode'")
_names = sorted({p.name for p in _wsess.glob("*.desktop")} | {"plasma.desktop"})
_orders = [sorted(_names)]
for _lang in ("en_US.UTF-8", "nl_NL.UTF-8", "C.UTF-8"):
    try:
        locale.setlocale(locale.LC_COLLATE, _lang)
        _orders.append(sorted(_names, key=locale.strxfrm))
    except locale.Error:
        pass
locale.setlocale(locale.LC_COLLATE, "C")
klopt(all(v[-1] == "zz-bugos-console.desktop" for v in _orders),
      f"Console mode: its session file sorts last, in byte order and in locale order ({_orders[-1]})")
CONSOLE = {"name": "BugOS Console mode", "file": "zz-bugos-console.desktop",
           "comment": "Steam full screen, for controllers and TVs"}
_never = []
_kept = []   # keep the views (and their models) alive: a view that is collected early complains about its models
for _order in itertools.permutations([SESSIES[0], SESSIES[1], CONSOLE]):
    _v, _, _ = laad(GEBRUIKERS, list(_order), laatste_gebruiker="", laatste_sessie=0)
    _chosen = _order[_v.rootObject().property("sessie")]["file"]
    if _chosen != "plasma.desktop":
        _never.append(([s["file"] for s in _order], _chosen))
    _v.hide()
    _kept.append(_v)
klopt(not _never, f"Console mode: a first sign-in gets the BugOS desktop in every session order SDDM could give ({_never})")
# The session list on the sign-in screen with Console mode in it (screenshot).
_v, _, _ = laad(GEBRUIKERS, SESSIES + [CONSOLE])
wacht(200)
klik(_v, zoek(_v.rootObject(), "sessieKnop"))
wacht(300)
_session_list = zoek(_v.rootObject(), "sessieLijst")
klopt(_session_list is not None and _session_list.property("visible") and zoek(_v.rootObject(), "sessie-2") is not None,
      "Console mode: listed as the last choice in the session list")
if FOTO:
    _v.grabWindow().scaled(960, 600).save(f"{FOTO}/inlogscherm-sessies-console.png")
_v.hide()
_kept.append(_v)

# The only monitor was off and on again, or was switched on after the computer. SDDM makes a new window for it, and says
# 'primaryScreen: no', because its old (or stand-in) screen was still there at that moment. There was only the wallpaper then,
# and no way to sign in (B188).
view4, sddm4, _ = laad(GEBRUIKERS, SESSIES, primair=False)
wacht(200)
for t in "geheim":
    QTest.keyClick(view4, t)
QTest.keyClick(view4, Qt.Key.Key_Return)
wacht()
klopt(box_on(view4) == [True] and sddm4.pogingen == [("jan", "geheim", 0)],
      f"the monitor came back, or came later: the sign-in box is there and works (box {box_on(view4)}, {sddm4.pogingen})")
view4.close()
with tempfile.TemporaryDirectory() as _tmp:
    _conf2 = Path(_tmp) / "screens.json"
    _conf2.write_text(json.dumps({"screens": [
        {"name": n, "x": x, "y": 0, "width": 1280, "height": 800, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}
        for n, x in (("DP-1", 0), ("DP-2", 1280))]}), encoding="utf-8")
    _two = subprocess.run([sys.executable, __file__, "--two-monitors"], capture_output=True, text=True, timeout=60,
                          env=dict(os.environ, QT_QPA_PLATFORM=f"offscreen:configfile={_conf2}"))
    print(_two.stdout, end="")
    klopt(_two.returncode == 0, "two monitors: every check above" + ("" if _two.returncode == 0 else f" ({_two.stderr[-400:]})"))
_scaled = subprocess.run([sys.executable, __file__, "--scaled"], capture_output=True, text=True, timeout=60,
                         env=dict(os.environ, QT_SCALE_FACTOR="1.5"))
print(_scaled.stdout, end="")
klopt(_scaled.returncode == 0, "a screen at 150 %: every check above" + ("" if _scaled.returncode == 0 else f" ({_scaled.stderr[-400:]})"))

# Without a photo SDDM gives everyone its own default face (FacesDir/.face.icon), never an empty text. The sign-in
# screen drew that figure in the red circle, half cut off, instead of your initial as on the lock screen (B027).
view5, _s5, _t5 = laad([dict(GEBRUIKERS[0], icon="file:///usr/share/sddm/faces/.face.icon"),
                        dict(GEBRUIKERS[1], icon="file:///usr/share/sddm/faces/jan.face.icon")], SESSIES)
wacht(200)


def foto(naam: str) -> str:
    return zoek(view5.rootObject(), naam).property("bron")


klopt(foto("foto") == foto("foto-1") == "file:///usr/share/sddm/faces/jan.face.icon" and foto("foto-0") == "",
      f"your own photo is shown; SDDM's default face is not: then your initial, as on the lock screen ({foto('foto-0')!r})")
QTest.keyClick(view5, Qt.Key.Key_Up)
wacht()
klopt(zoek(view5.rootObject(), "naam").property("text") == "Bugie Lieveheer" and foto("foto") == "",
      f"the big circle too, after choosing someone without a photo ({foto('foto')!r})")
view5.close()

# An account photo can be minutes of work, in a file of 200 kB: this one goes 20,000 times over its 8000 x 8000 pixels. QML reads the
# pictures one by one, so until then there was no wallpaper, for nobody on this computer (B638). (It goes on until this test ends.)
_photo = Path(_folder.name) / "bugie.face.icon"
_part = bytes.fromhex
_photo.write_bytes(_part("ffd8ffdb004300") + b"\1" * 64 + _part("ffc2000b081f401f4001011100ffc4001400") + b"\1" + bytes(16)
                   + _part("ffda0008010100000000") * 20000 + _part("ffd9"))
view6, _s6, _t6 = laad([dict(GEBRUIKERS[0], icon=_photo.as_uri()), GEBRUIKERS[1]], SESSIES, size=(1300, 810))   # (QML has the wallpaper of the others)
_seen = []
for _size in ((1300, 810), (1310, 820)):   # and then the monitor changes
    view6.resize(*_size)
    for _ in range(60):
        wacht(50)
        _edge = view6.grabWindow().pixelColor(_size[0] - 20, _size[1] // 2)   # BugOS's wallpaper is red at the right side
        if _edge.red() > 2 * _edge.blue():
            break
    _seen.append((_edge.name(), _edge.red() > 2 * _edge.blue()))
klopt(all(good for _, good in _seen), f"the photo of one of the users takes minutes: the sign-in screen has its wallpaper, also when the monitor changes ({_seen})")
klopt(zoek(view6.rootObject(), "foto-0").property("bron") == _photo.as_uri(), "(it was that photo)")
view6.hide()

# A long name or a row of many people made the sign-in box wider, and then the password field was not in the middle any more,
# or partly off a small screen (B216).
LONG_NAME = "Maria-Francesca van der Bergen-Hoogendoorn de la Cruz Rodriguez"


def people(n: int, name: str = "Person") -> list[dict]:
    return [{"name": f"user{i}", "realName": f"{name} {i}", "icon": "", "needsPassword": True, "homeDir": f"/home/user{i}"}
            for i in range(n)]


def place(view, item) -> QRectF:
    return item.mapRectToItem(view.rootObject(), QRectF(0, 0, item.width(), item.height()))


_wrong, _field_moves = {}, {}
for _what, _users in (("2 people", people(2)), ("6 people", people(6)), ("9 people", people(9)), ("24 people", people(24)),
                      ("a long name", people(1, LONG_NAME))):
    _view, _sddm, _ = laad(_users, SESSIES, laatste_gebruiker="user0")
    _root = _view.rootObject()
    for _size in ((1280, 800), (1024, 600), (540, 960)):
        _view.resize(*_size)
        wacht(120)
        _screen = QRectF(20, 20, _size[0] - 40, _size[1] - 40)
        _field, _name = place(_view, zoek(_root, "wachtwoord").parentItem()), place(_view, zoek(_root, "naam"))
        _faces = [place(_view, zoek(_root, f"gebruiker-{i}")) for i in range(len(_users))] if len(_users) > 1 else []
        _row = _faces[0].united(_faces[-1]) if _faces else _field
        for _part, _rect in (("the field", _field), ("the name", _name), ("the people", _row)):
            if not _screen.contains(_rect):
                _wrong[f"{_what}, {_size[0]}x{_size[1]}: {_part} is off the screen"] = _rect.getRect()
            elif _part != "the people" and abs(_rect.center().x() - _size[0] / 2) > 1:
                _wrong[f"{_what}, {_size[0]}x{_size[1]}: {_part} is not in the middle"] = round(_rect.center().x() - _size[0] / 2)
        if any(a.intersects(b) for i, a in enumerate(_faces) for b in [*_faces[i + 1:], _field, _name]):
            _wrong[f"{_what}, {_size[0]}x{_size[1]}: people over each other"] = [f.getRect() for f in _faces[:3]]
    # A message under the field does not move the field while you type in it.
    _sddm.loginFailed.emit()
    kde_keyboard.press_caps_lock()
    wacht(600)
    _after = place(_view, zoek(_root, "wachtwoord").parentItem())
    if not zoek(_root, "melding").property("visible") or abs(_after.y() - _field.y()) > 1:
        _field_moves[_what] = _after.y() - _field.y()
    kde_keyboard.press_caps_lock()
    if FOTO:
        _view.resize(1024, 600)
        wacht()
        _view.grabWindow().save(f"{FOTO}/signin-{_what.replace(' ', '-')}.png")
    _view.close()
klopt(not _wrong, f"a long name or many people: the password field stays in the middle and everything on the screen ({_wrong})")
klopt(not _field_moves, f"a message does not move the password field ({_field_moves})")

# Accessibility: a button at the bottom right with three switches (large text, high contrast, the on-screen keyboard).
_config = Path(os.environ["XDG_CONFIG_HOME"]) / "bugos-sign-in.conf"
klopt(not _config.exists(), "accessibility: nothing is written until you choose something")
_v, _s, _t = laad(GEBRUIKERS, SESSIES)
_r = _v.rootObject()


def part(name: str):
    return zoek(_r, name)


def choices(r=None) -> list[bool]:
    return [(r or _r).property(n) for n in ("largeText", "contrast", "screenKeys")]


def field_text() -> str:
    return part("wachtwoord").property("text")


def key(name: str):
    """The key that you see (a page of the keyboard has its own Shift, Enter and Backspace)."""
    todo = [part("screenKeyboard")]
    while todo:
        item = todo.pop()
        if item.objectName() == f"key-{name}" and item.isVisible():
            return item
        todo.extend(item.childItems())
    raise AssertionError(f"no key {name!r}")


wacht(200)
klopt(choices() == [False] * 3 and not part("accessPanel").isVisible() and not part("screenKeyboard").isVisible(),
      f"accessibility: all off to begin with ({choices()})")
klik(_v, part("knop-toegankelijk"))
klopt(part("accessPanel").isVisible() and part("access-largeText").property("activeFocus")
      and accessible(part("knop-toegankelijk")).text(QAccessible.Text.Name) in ("Toegankelijkheid", "Accessibility"),
      "accessibility: the button opens the switches, and the keyboard is on the first")
klik(_v, part("naam"))
klopt(not part("accessPanel").isVisible() and part("wachtwoord").property("activeFocus"), "accessibility: a click next to it closes it")

# The screen reader (tools below: bugos-signin-reader): the same keys as after signing in, because you cannot look for the button.
QTest.keyClick(_v, Qt.Key.Key_Return, Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.ControlModifier)
wacht()
_reader = _r.property("screenReader"), "screenReader=true" in _config.read_text().splitlines()
press(part("access-screenReader"))
_reader += _r.property("screenReader"), "screenReader=false" in _config.read_text().splitlines()
klopt(_reader == (True, True, False, True), f"screen reader: Win+Ctrl+Enter and its switch are the same choice, and it is written down ({_reader})")
klopt(_v.title() in ("Sign in to BugOS", "Inloggen bij BugOS"), f"screen reader: the window has a name to read ({_v.title()!r})")
klopt(accessible(part("wachtwoord")).text(QAccessible.Text.Description) == "Jan", "screen reader: the password field says whose password it is")

# Without a mouse: Tab to the button, Enter, the arrows, space, Escape.
for _ in range(12):
    QTest.keyClick(_v, Qt.Key.Key_Tab)
    if part("knop-toegankelijk").property("activeFocus"):
        break
QTest.keyClick(_v, Qt.Key.Key_Return)
wacht()
QTest.keyClick(_v, Qt.Key.Key_Space)
QTest.keyClick(_v, Qt.Key.Key_Down)
QTest.keyClick(_v, Qt.Key.Key_Space)
wacht()
klopt(choices() == [True, True, False] and part("accessPanel").isVisible(),
      f"accessibility: with the keys alone you get there and switch on what you want ({choices()})")
QTest.keyClick(_v, Qt.Key.Key_Escape)
QTest.keyClick(_v, "a")
wacht()
klopt(not part("accessPanel").isVisible() and field_text() == "a", "accessibility: Escape closes it, and you type your password")
_field, _edge = part("wachtwoord").parentItem(), _v.grabWindow().pixelColor(1270, 400)
klopt(abs(place(_v, _field).height() - 66) < 1 and _edge.name() == "#000000",
      f"accessibility: large text is 1.5 times as large, high contrast has no picture behind it ({place(_v, _field).height()}, {_edge.name()})")
klopt(_config.exists(), "accessibility: it is written down")

# A new sign-in screen (after a restart, or on another monitor) has the same; and a screen reader can switch it.
_v.close()
_v, _s, _t = laad(GEBRUIKERS, SESSIES)
_r = _v.rootObject()
wacht(200)
klopt(choices() == [True, True, False], f"accessibility: remembered the next time ({choices()})")
klik(_v, part("knop-toegankelijk"))
_state = []
for _name in ("largeText", "contrast"):
    _state.append(accessible(part(f"access-{_name}")).state().checked)
    press(part(f"access-{_name}"))
    _state.append(accessible(part(f"access-{_name}")).state().checked)
press(part("access-screenKeys"))
klopt(_state == [1, 0, 1, 0] and choices() == [False, False, True], f"accessibility: a screen reader hears and changes the switches ({_state}, {choices()})")
klopt(part("screenKeyboard").isVisible() and not part("accessPanel").isVisible() and part("wachtwoord").property("activeFocus"),
      "on-screen keyboard: there at once, the switches are gone, and the field is ready")

# Every character that a password can have on an ordinary keyboard, and some with an accent.
_missing = []
for _page, _chars in (("letters", "abcdefghijklmnopqrstuvwxyz0123456789"), ("symbols", "!@#$%^&*()-_=+[]{}\\|;:'\",.<>/?`~€"), ("accents", "éëïöüçñß")):
    if _page != "letters":
        klik(_v, key(_page))
    for _c in _chars:
        part("wachtwoord").setProperty("text", "")
        klik(_v, key(_c))
        if field_text() != _c:
            _missing.append((_c, field_text()))
    if _page != "letters":
        klik(_v, key("abc"))
klopt(not _missing, f"on-screen keyboard: every letter, number and symbol arrives in the field ({_missing})")
part("wachtwoord").setProperty("text", "")
for _k in ("shift", "a", "b", "shift", "shift", "c", "d", "shift", "e", "space", "f", "g", "erase"):
    klik(_v, key(_k))
klopt(field_text() == "AbCDe f", f"on-screen keyboard: Shift for one letter, twice to keep it, space and backspace ({field_text()!r})")
QTest.keyClick(_v, "h")
part("wachtwoord").setProperty("cursorPosition", 0)
klik(_v, key("erase"))
klik(_v, key("z"))
klopt(field_text() == "zAbCDe fh", f"on-screen keyboard: where the cursor is, and together with the real keyboard ({field_text()!r})")
_s.pogingen.clear()
klik(_v, key("enter"))
klopt(_s.pogingen == [("jan", "zAbCDe fh", 0)], f"on-screen keyboard: Enter signs in ({_s.pogingen})")
klik(_v, key("q"))
klopt(field_text() == "zAbCDe fh", "on-screen keyboard: nothing is typed while the password is being checked")
_s.loginFailed.emit()
wacht(400)
klopt(field_text() == "" and part("melding").isVisible(), "on-screen keyboard: a wrong password, and you can try again")
_order = {}
for _layout in ("us", "fr", "de"):
    kde_keyboard.set_layouts([_layout], 0)
    wacht()
    _order[_layout] = "".join(part("screenKeyboard").property("letters").toVariant()[0][:6])
klopt(_order == {"us": "qwerty", "fr": "azerty", "de": "qwertz"}, f"on-screen keyboard: the order of your own keyboard ({_order})")
kde_keyboard.set_layouts([], 0)
_v.close()

# No list of accounts: the keys go to the field you are in.
_v, _s, _t = laad([], SESSIES)
_r = _v.rootObject()
wacht(200)
klik(_v, key("j"))
klik(_v, key("enter"))
klik(_v, key("p"))
klik(_v, key("enter"))
klopt(_s.pogingen == [("j", "p", 0)], f"on-screen keyboard: your user name first, then your password ({_s.pogingen})")
_v.close()

# Nothing over each other, on small screens too, with every combination that takes room.
_over = {}
for _who, _users in (("1 person", people(1)), ("9 people", people(9)), ("24 people", people(24)), ("no list", [])):
    _v, _s, _t = laad(_users, SESSIES, laatste_gebruiker="user0")
    _r = _v.rootObject()
    for _size in ((1920, 1080), (1280, 800), (1280, 720), (1024, 600), (540, 960)):
        _v.resize(*_size)
        for _large in (False, True):
            _r.setProperty("largeText", _large)
            _s.loginFailed.emit()
            wacht(80)
            _screen = QRectF(0, 0, *_size)
            _seen = {n: place(_v, i) for n, i in (("keyboard", part("screenKeyboard")), ("field", part("wachtwoord").parentItem()),
                     ("name", part("naam")), ("message", part("melding")), ("photo", part("foto")), ("clock", part("klok")),
                     ("people", part("gebruikersRij")), ("shut down", part("knop-uit")), ("desktop", part("sessieKnop")),
                     ("user name", part("naamVeld").parentItem())) if i.isVisible()}
            _names = list(_seen)
            _bad = [n for n in _names if not _screen.contains(_seen[n])]
            _bad += [(a, b) for i, a in enumerate(_names) for b in _names[i + 1:]
                     if _seen[a].adjusted(1, 1, -1, -1).intersects(_seen[b].adjusted(1, 1, -1, -1))]
            if _bad or not {"keyboard", "field"} <= set(_names):
                _over[f"{_who}, {_size}, large={_large}"] = _bad
    if FOTO:
        _v.grabWindow().save(f"{FOTO}/signin-keyboard-{_who.replace(' ', '-')}.png")
    _v.close()
klopt(not _over, f"on-screen keyboard: nothing is cut off or over something else, also with large text on a small screen ({_over})")


def bright(colour) -> float:
    return sum(w * (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
               for w, c in zip((0.2126, 0.7152, 0.0722), (colour.redF(), colour.greenF(), colour.blueF())))


# The screen reader's other half: /usr/libexec/bugos-signin-reader starts and stops Orca, as that file says.
_reader_dir = tempfile.TemporaryDirectory()
_rd = Path(_reader_dir.name)
_rtools = _rd / "bin"
_rtools.mkdir()
for _name in ("systemctl", "busctl", "orca"):
    (_rtools / _name).write_text(f'#!/bin/sh\necho "{_name} $* $WAYLAND_DISPLAY" >>"{_rd}/log"\n')
    (_rtools / _name).chmod(0o755)


def reader(*args: str, wait: str = "1") -> tuple[int, list[str]]:
    (_rd / "log").unlink(missing_ok=True)
    env = {"PATH": f"{_rtools}:/usr/bin:/bin", "HOME": str(_rd), "XDG_RUNTIME_DIR": str(_rd), "BUGOS_READER_WAIT": wait}
    done = subprocess.run([str(ROOT / "system_files/usr/libexec/bugos-signin-reader"), *args], env=env, capture_output=True, timeout=30)
    return done.returncode, [x.strip() for x in (_rd / "log").read_text().splitlines()] if (_rd / "log").exists() else []


_unit = "--no-block bugos-signin-reader.service"
_file = _rd / ".config/bugos-sign-in.conf"
_none = reader("apply")
_file.parent.mkdir()
_file.write_text("[General]\nlargeText=true\nscreenReader=true\n")
_on = reader("apply")
_file.write_text("[General]\nlargeText=true\nscreenReader=false\n")
_off = reader("apply")
klopt((_none, _on, _off) == ((0, [f"systemctl --user stop {_unit}"]), (0, [f"systemctl --user start {_unit}"]), (0, [f"systemctl --user stop {_unit}"])),
      f"screen reader: the file starts it and stops it, and without a file it is off ({_none}, {_on}, {_off})")
_early = reader("run")
_socket = socket.socket(socket.AF_UNIX)
_socket.bind(str(_rd / "wayland-7"))
(_rd / "wayland-7.lock").touch()
_later = reader("run")
klopt(_early == (3, []) and _later[0] == 0 and _later[1][-1] == "orca --replace wayland-7"
      and [x.split()[-3:] for x in _later[1][:-1]] == [["IsEnabled", "b", "true"], ["ScreenReaderEnabled", "b", "true"]],
      f"screen reader: it waits for the screen, switches the accessibility bus on and is Orca then ({_early}, {_later})")
_socket.close()
_units = {p.name: p.read_text() for p in (ROOT / "system_files/usr/lib/systemd/user").glob("bugos-signin-reader*")}
klopt(len(_units) == 3 and all("\nConditionUser=sddm\n" in x for x in _units.values())
      and "systemctl --global enable bugos-signin-reader-switch.path bugos-signin-reader-switch.service" in (ROOT / "build_files/build.sh").read_text(),
      f"screen reader: its services are for the account of the sign-in screen only ({sorted(_units)})")


# High contrast: 7:1 for what you read, and the colours are those of our contrast theme.
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))
from bugos_ui import CONTRAST_THEMES  # noqa: E402

_v, _s, _t = laad(GEBRUIKERS, SESSIES)
_r = _v.rootObject()
_r.setProperty("contrast", True)
wacht(200)
_night = CONTRAST_THEMES["night-sky"]
_low = {}
for _what, _ink, _under in (("words", "#FFFFFF", "panel"), ("words under the pointer", "#FFFFFF", "#262626"), ("the main button", "accentInk", "accent"),
                            ("the ring", "ringColor", "panel"), ("a switch that is on", "accent", "panel"), ("outlines", "outline", "panel")):
    _a, _b = (bright(_r.property(c) if not c.startswith("#") else QColor(c)) for c in (_ink, _under))
    _ratio = (max(_a, _b) + 0.05) / (min(_a, _b) + 0.05)
    if _ratio < 7:
        _low[_what] = round(_ratio, 1)
klopt(not _low, f"high contrast: at least 7:1 ({_low})")
klopt([_r.property(n).name().upper() for n in ("accent", "accentHover", "panel", "ringColor", "outline")]
      == [_night[n] for n in ("knop_hoofd", "knop_hoofd_hover", "achter", "rand_sterk", "rand")], "high contrast: the colours of the contrast theme Night sky")
_v.close()

# What was remembered cannot be read or written: the sign-in screen works as before.
_config.unlink()
_config.mkdir()
_v, _s, _t = laad(GEBRUIKERS, SESSIES)
_r = _v.rootObject()
wacht(200)
_first = choices()
klik(_v, part("knop-toegankelijk"))
klik(_v, part("access-largeText"))
QTest.keyClick(_v, Qt.Key.Key_Escape)
QTest.keyClick(_v, "k")
QTest.keyClick(_v, Qt.Key.Key_Return)
wacht()
klopt(_first == [False] * 3 and choices()[0] and _s.pogingen == [("jan", "k", 0)],
      f"accessibility: when it cannot be remembered it still works, and so does signing in ({_first}, {choices()}, {_s.pogingen})")
_v.close()
klopt(not [x for x in _said if "Binding loop" in x or "ReferenceError" in x or "is not a type" in x],
      f"QML finds no fault in the sign-in screen ({[x for x in _said if 'Binding loop' in x or 'ReferenceError' in x][:3]})")

# Het thema, de instelling en het vangnet
meta = configparser.ConfigParser()
meta.read(THEMA / "metadata.desktop")
klopt(meta["SddmGreeterTheme"].get("QtVersion") == "6" and meta["SddmGreeterTheme"].get("MainScript") == "Main.qml",
      "metadata: Qt 6 (anders start SDDM de Qt 5-versie) en Main.qml")
conf = (ROOT / "system_files/usr/lib/sddm/sddm.conf.d/50-bugos.conf").read_text()
klopt("\nFont=Inter," in conf, "50-bugos.conf: the sign-in screen has the BugOS font (Inter), like the lock screen")
klopt("Current=bugos" in conf and "DisplayServer=wayland" in conf, "SDDM gebruikt het thema 'bugos', op Wayland")
_drop_ins = "\n".join(p.read_text() for p in sorted((ROOT / "system_files/usr/lib/systemd/system/sddm.service.d")
                                                    .glob("*.conf"))).splitlines()
klopt("EnvironmentFile=-/etc/xdg/plasma-localerc" in _drop_ins,
      "sddm.service: an English computer outside the US has its 24 hours in that file, and SDDM passes LC_TIME on")
vangnet = (ROOT / "system_files/usr/lib/systemd/system/sddm.service.d/50-bugos-vangnet.conf").read_text()
terug = (ROOT / "system_files/usr/lib/systemd/system/bugos-inlogscherm-terug.service").read_text()
klopt("OnFailure=bugos-inlogscherm-terug.service" in vangnet and "bugos-inlogscherm plasma --nu" in terug,
      "het vangnet: start SDDM niet, dan vanzelf terug naar Plasma Login")


def jpeg_progressive(pad: Path) -> bool:
    """Is this JPEG progressive (an SOF2 frame) rather than baseline? Walks the markers up to the first frame."""
    data = pad.read_bytes()
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        if marker in (0xC2, 0xC6, 0xCA, 0xCE):
            return True
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            return False
        i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    return False


# The wallpapers are baseline JPEGs: a progressive 3840x2160 took twice as long to decode at full size and four times
# as long scaled down, on the login screen, the desktop, the lock screen and in Welcome (tools/wallpaper/make.js).
_achtergronden = sorted((ROOT / "system_files/usr/share/wallpapers/bugos/contents").glob("images*/*.jpg"))
klopt(len(_achtergronden) == 6 and not any(jpeg_progressive(p) for p in _achtergronden),
      f"the wallpapers (light, dark, true black) are baseline JPEGs (fast to decode), not progressive ({len(_achtergronden)})")

# The true-black Dot (images_black, for true black on OLED screens): the same sizes as the dark one, and pure black
# (#000000, every pixel off) outside the circles and the dot. The login screen itself keeps the dark Dot (theme.conf):
# it is the same for everyone on the computer, and true black is a choice per person.
from PySide6.QtGui import QImage, QImageReader  # noqa: E402

_dot = ROOT / "system_files/usr/share/wallpapers/bugos/contents"
_zwart = sorted(p.name for p in (_dot / "images_black").glob("*.jpg"))
klopt(_zwart == sorted(p.name for p in (_dot / "images_dark").glob("*.jpg")),
      f"true black: the same picture sizes as the dark Dot ({_zwart})")
for _naam in _zwart:
    _lezer = QImageReader(str(_dot / "images_black" / _naam))
    _lezer.setScaledSize(_lezer.size() / 8)   # (enough to see the black; fast)
    _b = _lezer.read().convertToFormat(QImage.Format.Format_RGB32)
    _w, _h = _b.width(), _b.height()
    # The left half and the top-left area are background only; the dot stays dark grey, the circles red.
    _plekken = [(x, y) for x in range(0, _w // 2, 8) for y in range(0, _h // 2, 8)] + [(0, _h - 1), (_w // 3, _h - 1)]
    _niet_zwart = [(x, y) for x, y in _plekken if _b.pixel(x, y) & 0xFFFFFF]
    _stip = _b.pixelColor(int(_w * 0.775), int(_h * 0.70))
    _ring = _b.pixelColor(_w - 2, _h - 2)
    klopt(not _niet_zwart and _stip.red() < 70 and _ring.red() > 150,
          f"true black {_naam}: pure #000000 behind, the dot and the red circles as in the dark Dot "
          f"({len(_niet_zwart)} non-black spots, dot {_stip.name()}, circle {_ring.name()})")
klopt("images_dark" in (ROOT / "system_files/usr/share/sddm/themes/bugos/theme.conf").read_text(encoding="utf-8"),
      "the login screen (one for the whole computer) keeps the dark Dot")

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.stdout.flush()
os._exit(1 if fouten else 0)
