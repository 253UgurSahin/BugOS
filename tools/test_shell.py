#!/usr/bin/env python3
"""Test van de eigen BugOS-schil (bugos-shell, docs/STANDALONE.md fase 1): de QML met nep-onderdelen.

bugos-shell (C++) geeft de QML drie dingen: opdracht (programma's uitvoeren), schil (layer-shell en de Meta-toets) en
meldingen (de meldingendienst). Hier staan daar Python-nepversies voor in de plaats, zodat de QML zonder KWin en
zonder D-Bus te testen is. Wat we nagaan:
  - de taakbalk staat er meteen, de menu's pas als je erom vraagt;
  - Start (en de Meta-toets) opent het startmenu en haalt de gegevens op; nog een keer sluit het;
  - wat het startmenu en het snelmenu vragen, gaat als losse argumenten naar bugos-start-data (nooit via een shell);
  - meldingen: een kaartje verschijnt, het kruisje en de knoppen gaan naar de meldingendienst;
  - de klok, de kalender, en een klik naast een menu sluit het;
  - het startmenu biedt in de schil geen 'Vastmaken aan taakbalk' (komt in fase 2);
  - de bestanden voor de sessie (bugos-shell.desktop, de proefsessie, de keuze tussen schil en Plasma).

Met BUGOS_SHELL_FOTO=<map> bewaart de test ook schermafbeeldingen van de taakbalk en de menu's (met
BUGOS_SHELL_DONKER=1 in donker; de taal volgt LANG).

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_shell.py
"""

from __future__ import annotations

import json
import math
import re
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QML_XHR_ALLOW_FILE_READ"] = "1"

from PySide6.QtCore import (  # noqa: E402
    Q_ARG, Q_RETURN_ARG, Property, QAbstractListModel, QFileSystemWatcher, QMetaObject, QModelIndex, QObject, Qt, QTimer, QUrl, Signal, Slot,
)
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QKeyEvent, QPainter, QPixmap  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickImageProvider  # noqa: E402
from PySide6.QtQuickControls2 import QQuickStyle  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SHELL = ROOT / "system_files" / "usr" / "share" / "bugos" / "shell"
TMP = Path(tempfile.mkdtemp(prefix="bugos-shell-"))
(TMP / "config" / "bugos").mkdir(parents=True)
(TMP / "config" / "bugos" / "browser").write_text("com.google.Chrome\n")
BUREAUBLAD = TMP / "Bureaublad #1 (50%20)"   # B114: a name with characters that mean something in a URL
BUREAUBLAD.mkdir()
(BUREAUBLAD / "Boodschappen.txt").write_text("melk")
(BUREAUBLAD / "Setup.exe").write_text("MZ")
(BUREAUBLAD / "Foto's").mkdir()
os.environ["XDG_CONFIG_HOME"] = str(TMP / "config")
FOTO = os.environ.get("BUGOS_SHELL_FOTO", "")

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


GEGEVENS = {
    "apps": [{"id": "org.mozilla.firefox.desktop", "pad": "/usr/share/applications/org.mozilla.firefox.desktop",
              "naam": "Firefox", "uitleg": "Browser", "icoon": "firefox", "groep": "Internet", "zoek": "firefox",
              "soort": "app", "acties": [], "verwijder": "org.mozilla.firefox", "quarantaine": True}],
    "favorieten": [{"id": "org.mozilla.firefox.desktop", "pad": "/usr/share/applications/org.mozilla.firefox.desktop",
                    "naam": "Firefox", "uitleg": "Browser", "icoon": "firefox", "groep": "Internet", "zoek": "firefox",
                    "soort": "app", "acties": [], "verwijder": "org.mozilla.firefox", "quarantaine": True,
                    "vastgezet": True}],
    "recent": [], "gebruiker": {"naam": "Bugie"}, "taakbalk_kan": True,
}
SNEL = {"wifi": True, "wifi_naam": "Thuis", "bluetooth": False, "volume": 40, "stil": False, "niet_storen": False}


class NepOpdracht(QObject):
    klaar = Signal(str, int, str)

    def __init__(self):
        super().__init__()
        self.uitgevoerd: list[tuple[list, str]] = []
        self.gestart: list[list] = []
        self.opened: list[tuple[list, str]] = []     # what opened with a start token: the command and the app's id
        self.without_token: list[list] = []          # what opens a window, but was started without one
        # What 'bugos-start-data' answers (the start menu data); None: GEGEVENS.
        self.gegevens: dict | None = None
        # Win+P: wat 'kscreen-doctor -j' antwoordt (de schermen), en wat 'kscreen-doctor <stappen>' zegt. Met
        # schermen_wacht=True komt het antwoord pas als de test geef_schermen() roept (een trage kscreen-doctor).
        self.schermen_json = ""
        self.schermen_code = 0
        self.schermen_wacht = False
        self.zet_uitvoer = "Enabling output 1\n"
        self.snelzet_wacht = False   # True: the test answers a quick-settings change (--zet) itself
        self.snel_wacht = False      # True: the same for a read of the quick settings (--snel), as on a slow computer
        self.limited: dict[str, str] = {}   # a command with a time limit (timeout SECONDS ...): its key -> the seconds

    def geef_schermen(self):
        self.klaar.emit("schermkeuze-lees", self.schermen_code, self.schermen_json)

    @Slot("QVariantList", str)
    def voerUit(self, argv, sleutel):  # noqa: N802
        argv = [str(a) for a in argv]
        if argv[0] == "timeout":
            self.limited[sleutel], argv = argv[1], argv[2:]
        self.uitgevoerd.append((argv, sleutel))
        if argv[0] == "bugos-start-data" and argv[1:2] in (["--start"], ["--open"], ["--actie"], ["--verwijder"], ["--quarantaine"]):
            self.without_token.append(argv)
        if sleutel == "gegevens":
            QTimer.singleShot(0, lambda: self.klaar.emit(sleutel, 0, json.dumps(self.gegevens or GEGEVENS)))
        elif (sleutel.startswith("snel:") and not self.snel_wacht
              or sleutel.split(":")[0] == "snelzet" and not self.snelzet_wacht):
            QTimer.singleShot(0, lambda: self.klaar.emit(sleutel, 0, json.dumps(SNEL)))
        elif sleutel == "schermkeuze-lees" and not self.schermen_wacht:
            QTimer.singleShot(0, self.geef_schermen)
        elif sleutel == "schermkeuze-zet":
            QTimer.singleShot(0, lambda: self.klaar.emit(sleutel, 0, self.zet_uitvoer))

    @Slot("QVariantList", result=bool)
    def start(self, argv):
        self.gestart.append([str(a) for a in argv])
        if str(argv[0]).startswith("bugos-"):
            self.without_token.append([str(a) for a in argv])
        return True

    @Slot("QVariantList", str)
    def open(self, argv, app_id):
        """Like start, with a start token for KWin (Opdracht::open, tested in shell/test/opdracht_test.cpp)."""
        argv = [str(a) for a in argv]
        self.opened.append((argv, app_id))
        if argv[0] == "bugos-start-data":
            self.uitgevoerd.append((argv, ""))
        else:
            self.gestart.append(argv)


class NepSchil(QObject):
    startmenu = Signal()
    snelleLijst = Signal()  # noqa: N815 (the C++ signal's name)
    closeKey = Signal()  # noqa: N815
    quickMenuKey = Signal()  # noqa: N815
    notificationsKey = Signal()  # noqa: N815
    taskKey = Signal(int)  # noqa: N815
    snapLayoutsAsked = Signal(str)  # noqa: N815
    bureaublad = Signal(bool)

    def __init__(self):
        super().__init__()
        self.lagen: list[tuple[str, int]] = []
        self.plekken: list[tuple[int, int]] = []
        self.bureaublad_getoond: list[bool] = []
        self.snaps: list[str] = []   # the answers of the snap layouts
        self.klaar = 0   # hoe vaak de QML zei dat de taakbalk er staat (KSplash 'desktop')
        self.ruimtes: list[tuple[str, int]] = []          # (window, exclusive zone) as the taskbar asked
        self.invoeren: list[tuple[str, list]] = []        # (window, input region rectangles)
        self.vervaagd: list[tuple[str, bool, int]] = []   # (window, blur on, number of rectangles)
        self.volgorde: list[tuple] = []   # laag and ruimte calls in the order they came, for the taskbar
        self.keyboards: list[tuple[str, bool]] = []       # (window, it takes the keyboard) as the taskbar asked

    @Slot()
    def bureaubladKlaar(self):  # noqa: N802
        self.klaar += 1

    @Slot(str)
    def snapChosen(self, part):  # noqa: N802
        self.snaps.append(part)

    @Slot(QObject, str, int, result=bool)
    def laag(self, _venster, soort, marge):
        self.lagen.append((soort, marge))
        self.volgorde.append(("laag", soort))
        return False

    @Slot(result=bool)
    def heeftLagen(self):  # noqa: N802
        return False

    @Slot(QObject, int, result=bool)
    def ruimte(self, venster, zone):
        self.ruimtes.append((venster.objectName(), int(zone)))
        self.volgorde.append(("ruimte", venster.objectName(), int(zone)))
        return False

    @Slot(QObject, "QVariantList")
    def invoer(self, venster, vlakken):
        self.invoeren.append((venster.objectName(), [(r.x(), r.y(), r.width(), r.height()) for r in vlakken]))

    @Slot(QObject, bool, "QVariantList", int, result=bool)
    def vervaag(self, venster, aan, vlakken, _straal):
        self.vervaagd.append((venster.objectName(), bool(aan), len(vlakken)))
        return False

    @Slot(QObject, bool)
    def takeKeyboard(self, window, take):  # noqa: N802
        self.keyboards.append((window.objectName(), bool(take)))

    # Het hoofdscherm van KDE (in bugos-shell: QGuiApplication::primaryScreen()).
    main_screen = ""   # a test can choose another one
    mainScreenChanged = Signal()  # noqa: N815
    hoofdSchermNaam = Property(str, lambda self: self.main_screen or QGuiApplication.primaryScreen().name(), notify=mainScreenChanged)

    @Slot(QObject, int, int, result=bool)
    def plaats(self, _venster, x, y):
        self.plekken.append((int(x), int(y)))
        return False

    @Slot(bool)
    def bureaubladTonen(self, tonen):  # noqa: N802
        self.bureaublad_getoond.append(bool(tonen))

    # Whether KWin shows the desktop now (bugos-shell asks KWin for it: org.kde.KWin showingDesktop).
    kwin_toont = False

    @Slot()
    def bureaubladWissel(self):  # noqa: N802
        """Like Schil::bureaubladWissel: the opposite of what KWin shows now, whatever the shell remembers."""
        self.kwin_toont = not self.kwin_toont
        self.bureaublad_getoond.append(self.kwin_toont)


class NepMeldingen(QObject):
    lijstVeranderd = Signal()

    def __init__(self):
        super().__init__()
        self._lijst: list = []
        self.gesloten: list[int] = []
        self.acties: list[tuple[int, str]] = []

    def _lees(self):
        return self._lijst

    lijst = Property("QVariantList", _lees, notify=lijstVeranderd)

    def zet(self, lijst):
        self._lijst = lijst
        self.lijstVeranderd.emit()

    geschiedenisVeranderd = Signal()
    _geschiedenis: list = []
    _ongelezen = 0
    geschiedenis = Property("QVariantList", lambda self: self._geschiedenis, notify=geschiedenisVeranderd)
    ongelezen = Property(int, lambda self: self._ongelezen, notify=geschiedenisVeranderd)

    doNotDisturbChanged = Signal()
    _do_not_disturb = False
    doNotDisturb = Property(bool, lambda self: self._do_not_disturb, notify=doNotDisturbChanged)

    def set_do_not_disturb(self, on):
        self._do_not_disturb = on
        self.doNotDisturbChanged.emit()

    def zet_geschiedenis(self, lijst, ongelezen):
        self._geschiedenis, self._ongelezen = lijst, ongelezen
        self.geschiedenisVeranderd.emit()

    @Slot()
    def allesGelezen(self):  # noqa: N802
        self.zet_geschiedenis(self._geschiedenis, 0)

    @Slot()
    def wisGeschiedenis(self):  # noqa: N802
        self.zet_geschiedenis([], 0)

    @Slot(int)
    def uitGeschiedenis(self, id_):  # noqa: N802
        self.zet_geschiedenis([m for m in self._geschiedenis if m["id"] != id_], self._ongelezen)

    @Slot(int, str)
    def actieUitGeschiedenis(self, id_, sleutel):  # noqa: N802
        self.acties.append((int(id_), sleutel))
        self.uitGeschiedenis(id_)

    @Slot(int)
    def sluit(self, id_):
        self.gesloten.append(int(id_))
        self.zet([m for m in self._lijst if m["id"] != id_])

    @Slot(int, str)
    def actie(self, id_, sleutel):
        self.acties.append((int(id_), sleutel))
        self.zet([m for m in self._lijst if m["id"] != id_])

    # Even stil (Inhibit: een app deelt je scherm) en een kaartje van de schil zelf (eigenMelding).
    stilVeranderd = Signal()
    _stil = False
    _stil_door = ""
    stil = Property(bool, lambda self: self._stil, notify=stilVeranderd)
    stilDoor = Property(str, lambda self: self._stil_door, notify=stilVeranderd)
    eigen: list = []

    def zet_stil(self, aan, door=""):
        self._stil, self._stil_door = aan, door
        self.stilVeranderd.emit()

    @Slot(str, str, str, result=int)
    def eigenMelding(self, kop, tekst, icoon):  # noqa: N802
        self.eigen.append((kop, tekst, icoon))
        return 99

    # Written by Shell.qml: a fullscreen window is active (Quiet during games and movies, shell/src/meldingen.h).
    fullscreenChanged = Signal()
    _fullscreen = False

    def _set_fullscreen(self, on):
        if bool(on) != self._fullscreen:
            self._fullscreen = bool(on)
            self.fullscreenChanged.emit()

    fullscreen = Property(bool, lambda self: self._fullscreen, _set_fullscreen, notify=fullscreenChanged)


class NepSchermkeuze(QObject):
    """De C++-kant van Win+P (shell/src/schermkeuze.h): alleen de twee seinen naar de QML."""
    tonen = Signal()
    verbergen = Signal()


class NepInstellingen(QObject):
    veranderd = Signal(str)
    driveAnswers = Signal()

    def __init__(self, map_: Path, bureaublad: Path):
        super().__init__()
        self.map = map_
        self._bureaublad = str(bureaublad)
        self.bewaard: list[str] = []

    def _bb(self):
        return self._bureaublad

    bureaubladMap = Property(str, _bb, constant=True)

    @Slot(str, result=str)
    def lees(self, naam):
        try:
            return (self.map / naam).read_text()
        except OSError:
            return ""

    @Slot(str, str, result=bool)
    def bewaar(self, naam, tekst):
        (self.map / naam).write_text(tekst)
        self.bewaard.append(naam)
        # Zoals de echte (QFileSystemWatcher): een seintje, net na het schrijven.
        QTimer.singleShot(0, lambda: self.veranderd.emit(naam))
        return True

    # Like the real one: is the app of a pinned launcher installed? Every app counts, except the ids in 'ontbreekt'.
    ontbreekt: set[str] = set()

    @Slot(str, result=bool)
    def appBestaat(self, launcher):  # noqa: N802
        return launcher not in self.ontbreekt

    # Like the real one (shell/test/instellingen_test.cpp tests that one): your own photo stays; otherwise the Dot in
    # light, dark, or with true black (zwart, only in dark) its true-black version. Remembers how it was asked.
    gevraagd: list[tuple[bool, bool]] = []

    @Slot(bool, result=str)
    @Slot(bool, bool, result=str)
    @Slot(bool, bool, bool, result=str)
    def achtergrondBeeld(self, donker, zwart=False, own=False):  # noqa: N802
        if not own:
            self.gevraagd.append((donker, zwart))
        gekozen = "" if own else self.lees("achtergrond").strip()
        if gekozen and Path(gekozen).is_file():
            return gekozen
        pakket = ROOT / "system_files/usr/share/wallpapers/bugos/contents"
        return str(pakket / ("images_black" if donker and zwart else "images_dark" if donker else "images") / "3840x2160.jpg")


class FakeFileClipboard(QObject):
    """The files on the clipboard (shell/src/fileclipboard.h)."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self._files: list[str] = []
        self._cut = False

    files = Property("QStringList", lambda self: self._files, notify=changed)
    cut = Property(bool, lambda self: self._cut, notify=changed)

    @Slot("QStringList", bool)
    def put(self, paths, cut):
        self._files, self._cut = list(paths), cut
        self.changed.emit()

    @Slot()
    def pasted(self):
        self.put([], False)


class FakeLauncherEntries(QObject):
    """What apps say on their button of the taskbar (shell/src/launcherentries.h)."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self._entries: dict = {}

    entries = Property("QVariantMap", lambda self: self._entries, notify=changed)

    def set(self, entries: dict) -> None:
        self._entries = entries
        self.changed.emit()


class FakeDesktopFiles(QAbstractListModel):
    """What is on the desktop (shell/src/desktopfiles.h; shell/test/desktopfiles_test.cpp tests the real one). marks: which name has which
    mark, and icons: which name has which icon."""
    changed = Signal()
    ROLES = ("fileName", "filePath", "fileIsDir", "likeFolder", "title", "icon", "mark", "target", "modified", "size")

    def __init__(self, folder: Path):
        super().__init__()
        self.folder, self.rows, self.reads = folder, [], 0
        self.marks: dict[str, str] = {}
        self.icons: dict[str, str] = {}
        self._watcher = QFileSystemWatcher([str(folder)])
        self._watcher.directoryChanged.connect(self.look)
        self.look()

    count = Property(int, lambda self: len(self.rows), notify=changed)

    def _row(self, path: Path) -> dict:
        name, mark = path.name, self.marks.get(path.name, "")
        title = re.search(r"^Name=(.*)", path.read_text(), re.M) if name.endswith(".desktop") else None
        folder = path.is_dir() or mark != "" and "." not in name
        kind = "folder" if folder else "type:text/plain" if name.endswith(".txt") else "type:application/octet-stream"
        return dict(zip(self.ROLES, (name, str(path), path.is_dir(), folder, title[1] if title else "", self.icons.get(name, kind), mark,
                                     os.path.normpath(self.folder / os.readlink(path)) if path.is_symlink() else "",
                                     path.lstat().st_mtime, path.lstat().st_size), strict=True))

    def look(self, *_):
        rows = sorted((self._row(p) for p in self.folder.iterdir() if not p.name.startswith(".")),
                      key=lambda r: (not r["likeFolder"], r["fileName"].lower()))
        for i in reversed([i for i, r in enumerate(self.rows) if r["fileName"] not in [r["fileName"] for r in rows]]):
            self.beginRemoveRows(QModelIndex(), i, i)
            del self.rows[i]
            self.endRemoveRows()
        for i, row in enumerate(rows):
            was = next((n for n, r in enumerate(self.rows) if r["fileName"] == row["fileName"]), -1)
            if was < 0:
                self.beginInsertRows(QModelIndex(), i, i)
                self.rows.insert(i, row)
                self.endInsertRows()
            elif was > i:   # (it is a folder now)
                self.beginMoveRows(QModelIndex(), was, was, QModelIndex(), i)
                self.rows.insert(i, self.rows.pop(was))
                self.endMoveRows()
            self.rows[i] = row
            self.dataChanged.emit(self.index(i), self.index(i))
        self.changed.emit()

    def rowCount(self, _parent=QModelIndex()):  # noqa: N802
        return len(self.rows)

    def roleNames(self):  # noqa: N802
        return {Qt.ItemDataRole.UserRole + 1 + i: name.encode() for i, name in enumerate(self.ROLES)}

    def data(self, index, role):
        return self.rows[index.row()][self.ROLES[role - Qt.ItemDataRole.UserRole - 1]]

    @Slot(int, str, result="QVariant")
    def get(self, row, role):
        return self.rows[row][role]

    @Slot(str, result=str)
    def markOf(self, path):  # noqa: N802
        return next((r["mark"] for r in self.rows if r["filePath"] == path), "")

    @Slot()
    def read(self):
        self.reads += 1


class NepSysteemvak(QAbstractListModel):
    menuReady = Signal(str, "QVariantList")
    ROLLEN = {Qt.ItemDataRole.UserRole + 1: b"titel", Qt.ItemDataRole.UserRole + 2: b"icoon",
              Qt.ItemDataRole.UserRole + 3: b"status", Qt.ItemDataRole.UserRole + 4: b"uitleg",
              Qt.ItemDataRole.UserRole + 5: b"heeftMenu", Qt.ItemDataRole.UserRole + 6: b"alleenMenu",
              Qt.ItemDataRole.UserRole + 7: b"sleutel"}

    def __init__(self):
        super().__init__()
        self.items = [{"titel": "Steam", "icoon": "image://icon/steam", "status": "Active", "uitleg": "Steam",
                       "heeftMenu": True, "alleenMenu": False, "sleutel": "a"},
                      {"titel": "Stil", "icoon": "image://icon/x", "status": "Passive", "uitleg": "",
                       "heeftMenu": False, "alleenMenu": False, "sleutel": "b"},
                      # An app that came just now and has not said anything yet (it can be busy with starting).
                      {"titel": "", "icoon": "", "status": "", "uitleg": "", "heeftMenu": False, "alleenMenu": False, "sleutel": "c"}]
        self.geactiveerd: list[int] = []
        self.geklikt: list[tuple[str, int]] = []
        self.scrolled: list[tuple[int, int]] = []
        self.own_menus: list[str] = []   # the apps that were asked to draw their own menu
        self.slow = False                # True: the app gives its menu later (answer)

    def rowCount(self, _ouder=QModelIndex()):  # noqa: N802
        return len(self.items)

    def data(self, index, rol):
        naam = self.ROLLEN.get(rol)
        return self.items[index.row()].get(naam.decode()) if naam else None

    def roleNames(self):  # noqa: N802
        return self.ROLLEN

    @Slot(int, int, int, result=bool)
    def activeer(self, rij, _x, _y):
        self.geactiveerd.append(rij)
        return True

    @Slot(int, int, int)
    def secundair(self, *_a):
        pass

    @Slot(int, int)
    def scroll(self, row, steps):
        self.scrolled.append((row, steps))

    @Slot(str)
    def askMenu(self, key):  # noqa: N802
        if not self.slow:
            self.answer(key)

    def answer(self, key):
        self.menuReady.emit(key, [] if key != "a" else [
            {"id": 1, "tekst": "Openen", "aan": True, "scheiding": False, "kinderen": []},
            {"id": 0, "tekst": "", "aan": True, "scheiding": True, "kinderen": []},
            {"id": 9, "tekst": "Stoppen", "aan": True, "scheiding": False, "kinderen": []}])

    @Slot(str, int, int)
    def contextMenu(self, key, _x, _y):  # noqa: N802
        self.own_menus.append(key)

    @Slot(str, int)
    def menuKlik(self, key, id_):  # noqa: N802
        self.geklikt.append((key, id_))


class NepOsd(QObject):
    getoond = Signal()

    def __init__(self):
        super().__init__()
        self._icoon, self._tekst, self._waarde, self._maximum = "", "", -1, 100

    icoon = Property(str, lambda self: self._icoon, notify=getoond)
    tekst = Property(str, lambda self: self._tekst, notify=getoond)
    waarde = Property(int, lambda self: self._waarde, notify=getoond)
    maximum = Property(int, lambda self: self._maximum, notify=getoond)

    def toon(self, icoon, tekst, waarde):
        self._icoon, self._tekst, self._waarde = icoon, tekst, waarde
        self.getoond.emit()


class FakePhoto(QQuickImageProvider):
    """image://photo/<path>: a picture file, as big as the pixels it is shown on (Photo in shell/src/main.cpp)."""

    asked: list[tuple[str, tuple[int, int]]] = []   # (path, the size in pixels) that the QML asked for

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Pixmap)

    def requestPixmap(self, id_, size, wanted):  # noqa: N802
        path = QUrl.fromPercentEncoding(id_.partition("?")[0].encode())
        self.asked.append((path, (wanted.width(), wanted.height())))
        return QPixmap(path).scaled(wanted, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)


def kleur_lijnen(pm: QPixmap, kleur: str) -> QPixmap:
    """Like kleurLijnen in shell/src/main.cpp: pixels in the light theme's line colour (#16171C, Breeze #232629) get
    the given colour, with their own transparency."""
    from PySide6.QtGui import QImage
    doel = QColor("#" + kleur)
    beeld = pm.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    for y in range(beeld.height()):
        for x in range(beeld.width()):
            p = beeld.pixelColor(x, y)
            if p.alpha() and any(abs(p.red() - r) <= 10 and abs(p.green() - g) <= 10 and abs(p.blue() - bl) <= 10
                                 for r, g, bl in ((0x16, 0x17, 0x1C), (0x23, 0x26, 0x29))):
                beeld.setPixelColor(x, y, QColor(doel.red(), doel.green(), doel.blue(), p.alpha()))
    return QPixmap.fromImage(beeld)


class NepPictogram(QQuickImageProvider):
    """image://icon/<naam>: uit het BugOS-pictogramthema van de repo als het daar staat (mooiere schermafbeeldingen),
    anders een rood vlakje. melding:<n> (een beeld dat een melding als bytes meestuurde, shell/src/plaatjes.h): een
    getekend rondje, zoals het pictogram van een app."""

    asked: list[str] = []   # every id that the QML asked for

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Pixmap)

    def requestPixmap(self, id_, maat, gevraagd):  # noqa: N802
        self.asked.append(id_)
        b, h = max(16, gevraagd.width()), max(16, gevraagd.height())
        if id_.startswith("melding:"):
            pm = QPixmap(b, h)
            pm.fill(QColor(0, 0, 0, 0))
            from PySide6.QtGui import QPainter, QRadialGradient
            verf = QPainter(pm)
            verf.setRenderHint(QPainter.RenderHint.Antialiasing)
            verloop = QRadialGradient(b * 0.35, h * 0.35, b * 0.7)
            verloop.setColorAt(0, QColor("#FFB347"))
            verloop.setColorAt(1, QColor("#E8590C"))
            verf.setBrush(verloop)
            verf.setPen(Qt.PenStyle.NoPen)
            verf.drawEllipse(1, 1, b - 2, h - 2)
            verf.end()
            return pm
        # The same options as Pictogram in shell/src/main.cpp: '?fill=RRGGBB' and '?kleur=RRGGBB' (line icons light on dark).
        naam, _, optie = id_.rpartition("?") if "?" in id_ else (id_, "", "")
        icoon = QIcon.fromTheme(naam)
        if not icoon.isNull():
            pm = icoon.pixmap(b, h)
            if not pm.isNull():
                return kleur_lijnen(pm, optie[6:]) if optie.startswith("kleur=") else pm
        pm = QPixmap(b, h)
        pm.fill(QColor("#DE2F3E"))
        return pm


class FakeAppStarts(QObject):
    """bugos-shell's AppStarts (shell/src/appstarts.cpp): an app started by any route (its systemd unit appeared)."""
    started = Signal(str)


class FakeKdeGlobaal(QObject):
    """bugos-shell's KdeGlobaal (shell/src/kdeglobaal.cpp, tested in shell/test/kdeglobaal_test.cpp): kdeglobals
    [KDE] SingleClick and AnimationDurationFactor, and the size in [General] font."""
    veranderd = Signal()

    def __init__(self):
        super().__init__()
        self._enkel, self._factor, self._points = False, 1.0, 10.0

    def zet(self, enkel: bool | None = None, factor: float | None = None, points: float | None = None) -> None:
        if points is not None:
            self._points = points
        if enkel is not None:
            self._enkel = enkel
        if factor is not None:
            self._factor = factor
        self.veranderd.emit()

    enkeleKlik = Property(bool, lambda self: self._enkel, notify=veranderd)
    animatieFactor = Property(float, lambda self: self._factor, notify=veranderd)
    fontPoints = Property(float, lambda self: self._points, notify=veranderd)


class FakeGamepads(QObject):
    """bugos-shell's Gamepads (shell/src/gamepads.cpp, tested in shell/test/gamepads_test.cpp with fake evdev
    devices): the controllers' Guide button, D-pad, A and B as signals, and what the overlay asks of it."""
    guide = Signal()
    navigate = Signal(str)
    accept = Signal()
    back = Signal()
    enabledChanged = Signal()
    holdModeChanged = Signal()
    grabbedChanged = Signal()
    lastChanged = Signal()

    def __init__(self):
        super().__init__()
        self._enabled, self._hold, self._grabbed, self._battery = False, False, False, -1
        self.grabs: list[bool] = []
        self.ended: list[int] = []

    def _get_enabled(self):
        return self._enabled

    def _set_enabled(self, on):
        if on != self._enabled:
            self._enabled = on
            self.enabledChanged.emit()

    def _get_hold(self):
        return self._hold

    def _set_hold(self, on):
        if on != self._hold:
            self._hold = on
            self.holdModeChanged.emit()

    enabled = Property(bool, _get_enabled, _set_enabled, notify=enabledChanged)
    holdMode = Property(bool, _get_hold, _set_hold, notify=holdModeChanged)
    grabbed = Property(bool, lambda self: self._grabbed, notify=grabbedChanged)
    lastBattery = Property(int, lambda self: self._battery, notify=lastChanged)
    lastName = Property(str, lambda self: "Xbox Wireless Controller", notify=lastChanged)
    available = Property(bool, lambda self: True, constant=True)

    def set_battery(self, value):
        self._battery = value
        self.lastChanged.emit()

    @Slot(bool)
    def grab(self, on):
        self.grabs.append(bool(on))
        self._grabbed = bool(on)
        self.grabbedChanged.emit()

    @Slot(int, str, result=bool)
    def steamOwns(self, pid, app_id):  # noqa: N802
        return app_id.lower() == "steam" or app_id.lower().startswith("steam_app_") or pid == 777

    @Slot(int, result=bool)
    def endProcess(self, pid):  # noqa: N802
        self.ended.append(int(pid))
        return True


app = QGuiApplication(sys.argv)
if os.environ.get("BUGOS_SHELL_DONKER") == "1":
    # Schermafbeeldingen in donker: de schil volgt het palet van het systeem (SystemPalette in Shell.qml).
    from PySide6.QtGui import QPalette
    donker = QPalette()
    for rol, kleur in ((QPalette.ColorRole.Window, "#111216"), (QPalette.ColorRole.WindowText, "#EDEEF1"),
                       (QPalette.ColorRole.Base, "#1C1E24"), (QPalette.ColorRole.Text, "#EDEEF1"),
                       (QPalette.ColorRole.Button, "#262930"), (QPalette.ColorRole.ButtonText, "#EDEEF1")):
        donker.setColor(rol, QColor(kleur))
    app.setPalette(donker)
# Het BugOS-pictogramthema uit de repo (zonder Breeze: wat daar niet in staat, wordt een rood vlakje).
QIcon.setThemeSearchPaths([str(ROOT / "system_files" / "usr" / "share" / "icons")] + QIcon.themeSearchPaths())
QIcon.setThemeName("BugOS")
# KDE's style for the controls of Qt Quick, which the real shell has, fades its scroll bar, tooltip and popup with an Animator.
# A stand-in that does the same (tools/qml-style/KdeLike), for the checks of B396.
QQuickStyle.setStyle("KdeLike")
QQuickStyle.setFallbackStyle("Fusion")
opdracht, schil, meldingen = NepOpdracht(), NepSchil(), NepMeldingen()
instellingen, systeemvak = NepInstellingen(TMP / "config" / "bugos", BUREAUBLAD), NepSysteemvak()
osd = NepOsd()
schermkeuze = NepSchermkeuze()
engine = QQmlApplicationEngine()
engine.addImageProvider("icon", NepPictogram())
engine.addImportPath(str(ROOT / "tools" / "qml-style"))
engine.addImageProvider("photo", FakePhoto())
ctx = engine.rootContext()
ctx.setContextProperty("opdracht", opdracht)
ctx.setContextProperty("schil", schil)
ctx.setContextProperty("meldingen", meldingen)
ctx.setContextProperty("instellingen", instellingen)
desktop_files = FakeDesktopFiles(BUREAUBLAD)
desktop_files.icons["Boodschappen.txt"] = "/games/100% Orange #1? & co/a b.png"   # (B117)
desktop_files.look()
ctx.setContextProperty("desktopFiles", desktop_files)
file_clipboard, launcher_entries = FakeFileClipboard(), FakeLauncherEntries()
ctx.setContextProperty("fileClipboard", file_clipboard)
ctx.setContextProperty("launcherEntries", launcher_entries)
ctx.setContextProperty("systeemvak", systeemvak)
ctx.setContextProperty("osd", osd)
ctx.setContextProperty("schermkeuze", schermkeuze)
app_starts = FakeAppStarts()
ctx.setContextProperty("appStarts", app_starts)
gamepads = FakeGamepads()
ctx.setContextProperty("gamepads", gamepads)
kde_globaal = FakeKdeGlobaal()
ctx.setContextProperty("kdeGlobaal", kde_globaal)
fout_meldingen: list[str] = []
engine.warnings.connect(lambda ws: fout_meldingen.extend(w.toString() for w in ws))
engine.load(QUrl.fromLocalFile(str(SHELL / "Shell.qml")))
klopt(bool(engine.rootObjects()), f"Shell.qml laadt ({fout_meldingen[:3]})")
if not engine.rootObjects():
    sys.exit(1)
root = engine.rootObjects()[0]


def wacht(ms: int = 100) -> None:
    import time
    # At least five rounds of events, however busy the computer is: what QML does 'later' (Qt.callLater, a queued call)
    # needs a next round. By the clock alone, one slow repaint used up all the time and the check looked too early.
    eind, rondes = time.monotonic() + ms / 1000, 0
    while rondes < 5 or time.monotonic() < eind:
        app.processEvents()
        time.sleep(0.01)
        rondes += 1


def waarde(naam: str):
    """Een eigenschap van de QML als gewone Python-waarde (een lijst of object komt als QJSValue)."""
    w = root.property(naam)
    return w.toVariant() if hasattr(w, "toVariant") else w


def kind(naam: str):
    return root.findChild(QObject, naam)


wacht(300)
ernstig = [w for w in fout_meldingen if "Takenlijst.qml" not in w and "image://" not in w]
klopt(not ernstig, f"geen QML-fouten (behalve de takenlijst zonder KDE hier) ({ernstig[:3]})")


# A still desktop draws nothing. KDE's style fades its scroll bar with an Animator, and that one only goes on while its window
# draws. In Start, closed or not opened yet, it never ended: every window of the shell was drawn again and again, at full speed,
# for as long as you were signed in (B396).
def _moving() -> list[str]:
    """Which transitions are not done yet: the kind of thing that they belong to."""
    return sorted({x.parent().metaObject().className() for x in engine.findChildren(QObject) + root.findChildren(QObject)
                   if x.metaObject().className() == "QQuickTransition" and x.property("running")})


wacht(900)
klopt(not _moving(), f"rest: the desktop is there and nothing was opened yet: nothing keeps moving ({_moving()})")
klopt((["bugos-start-data", "--tray"], "tray") in opdracht.uitgevoerd,
      "de taakbalk vraagt bij het begin de status voor de icoontjes rechts (bugos-start-data --tray)")


def venster(naam: str):
    """Een venster van de schil op naam (objectName), ook die van een Instantiator (per scherm)."""
    for w in app.topLevelWindows():
        if w.objectName() == naam:
            return w
    return kind(naam)


# The wallpaper was read at the width of the window in Qt's units, so at 150 % it was enlarged: blurry (B342).
_scale, _pixels = app.primaryScreen().devicePixelRatio(), app.primaryScreen().size() * app.primaryScreen().devicePixelRatio()
_asked = sorted({size for _path, size in FakePhoto.asked})
klopt(_asked == [_pixels.toTuple()], f"the wallpaper has as many pixels as the screen at {_scale:.0%} ({_asked}, {_pixels.toTuple()})")
if "--scaled" in sys.argv:   # the same shell on a 1920 x 1200 screen at 150 % (started at the end of this file, in its own process)
    sys.stdout.flush()
    os._exit(1 if fouten else 0)

if "--small-screen" in sys.argv:   # the same shell on one small screen (started at the end of this file)
    # Start and the notification centre were partly off a small or a narrow screen (B218). Layer-shell decides where a window
    # comes, so that is worked out here as in Schil::laag: next to the room that the taskbar keeps, and to the side of the screen.
    from PySide6.QtCore import QRectF
    from PySide6.QtTest import QTest

    SCREEN = app.primaryScreen()
    _name, _wide, _high = SCREEN.name(), SCREEN.size().width(), SCREEN.size().height()

    def rect(name: str) -> QRectF | None:
        w = venster(name)
        if not w.isVisible():
            return None
        gap = w.property("marge")
        x = {"midden": (_wide - w.width()) / 2, "links": min(gap, 8), "bij": w.property("vanLinks"),
             "rechts": _wide - w.width() - min(gap, 8)}[w.property("soort")]
        return QRectF(x, _high - root.property("paneelRuimte") - gap - w.height(), w.width(), w.height())

    def below(item):
        yield item
        for c in item.childItems():
            yield from below(c)

    opdracht.gegevens = dict(GEGEVENS, favorieten=[dict(GEGEVENS["apps"][0], id=f"p{i}", naam=f"Pinned app {i}") for i in range(12)])
    root.setProperty("snelStatus", dict(SNEL, helderheid=60, wifi_naam="A network with a long name"))
    meldingen.zet_geschiedenis([{"id": n, "app": "Mail", "icoon": "", "kop": f"Message {n}", "tekst": "Some text of a message",
                                 "standaard": True, "dringend": False, "knoppen": [], "tijd": "11:58"} for n in range(8)], 8)
    wacht(200)
    for _letters, _points in (("normal letters", 10), ("Big letters", 12)):
        kde_globaal.zet(points=_points)
        wacht(100)
        _free = QRectF(0, 0, _wide, _high - root.property("paneelRuimte"))
        _off, _at = {}, {}
        for _button, _menus in (("startKnop", ["startVenster"]), ("snelKnop", ["snelVenster"]), ("klok", ["kalenderVenster", "meldingenCentrum"])):
            _b = next(i for i in below(venster("paneel").contentItem()) if i.isVisible() and i.objectName() == _button)
            QTest.mouseClick(venster("paneel"), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                             _b.mapToScene(_b.boundingRect().center()).toPoint())
            wacht(250)
            for _m in _menus:
                _at[_m] = rect(_m)
                if _at[_m] is None or not _free.contains(_at[_m]):
                    _off[_m] = _at[_m] and _at[_m].getRect()
            if _button == "startKnop":
                _page = venster("startVenster").contentItem()
                _tiles = [i.mapRectToScene(QRectF(0, 0, i.width(), i.height())) for i in below(_page) if i.objectName().startswith("tegel")]
            QMetaObject.invokeMethod(root, "sluitAlles")
            wacht(50)
        klopt(not _off, f"{_name}, {_letters}: every menu is on the screen as a whole ({_off or {k: v.getRect() for k, v in _at.items()}})")
        _calendar, _centre = _at["kalenderVenster"], _at["meldingenCentrum"]
        klopt(_calendar is not None and _centre is not None and not _calendar.intersects(_centre) and _centre.height() >= 180,
              f"{_name}, {_letters}: the clock shows the calendar, and the notifications with room for one at least "
              f"({[r and r.getRect() for r in (_calendar, _centre)]})")
        klopt(min(t.width() for t in _tiles) >= 88 and max(t.right() for t in _tiles) <= _at["startVenster"].width(),
              f"{_name}, {_letters}: the tiles of Start are as wide as on a large screen "
              f"({sum(abs(t.y() - _tiles[0].y()) < 1 for t in _tiles)} in a row, {min(t.width() for t in _tiles):.0f} px)")
    # A dock with the tray next to the apps: the menus open above the tray, wherever it ends.
    _off = []
    for _end in (_wide // 3, _wide * 2 // 3, _wide - 20):
        root.setProperty("trayEinden", {_name: _end})
        QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "kalender"), Q_ARG("QVariant", None))
        wacht(150)
        _pair = [rect("kalenderVenster"), rect("meldingenCentrum")]
        if not all(_free.contains(r) for r in _pair) or _pair[0].intersects(_pair[1]):
            _off.append((_end, [r.getRect() for r in _pair]))
        QMetaObject.invokeMethod(root, "sluitAlles")
    klopt(not _off, f"{_name}, a dock: the calendar and the notifications are on the screen, one next to or above the other ({_off})")
    sys.stdout.flush()
    os._exit(1 if fouten else 0)
if "--two-monitors" in sys.argv:   # the same shell on two monitors (started at the end of this file, in its own process)
    # Qt 6.11 puts a window that is shown for the first time on the monitor under its own place (QWindowPrivate::create), and that
    # was 0,0 for every window. So whatever 'screen' the QML asked for, menus and notifications opened on the monitor in the
    # top left corner (B190). Offscreen Qt does the same.
    from PySide6.QtTest import QTest

    LEFT, RIGHT = (x.name() for x in app.screens())

    def on(name: str) -> str | None:
        w = venster(name)
        return w.screen().name() if w is not None and w.isVisible() else None

    def below(item):
        yield item
        for c in item.childItems():
            yield from below(c)

    def click_on(bar: str, button: str, menu: str) -> str | None:
        """Click a button on the taskbar of one of the monitors; on which one does its menu open?"""
        w = venster(bar)
        b = next(i for i in below(w.contentItem()) if i.isVisible() and i.objectName() == button)
        QTest.mouseClick(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, b.mapToScene(b.boundingRect().center()).toPoint())
        wacht(150)
        place = on(menu)
        QMetaObject.invokeMethod(root, "sluitAlles")
        wacht(50)
        return place

    _bars = ("paneel", "bureaublad", "paneel-extra", "bureaublad-extra")
    klopt([on(n) for n in _bars] == [LEFT, LEFT, RIGHT, RIGHT], f"two monitors: a taskbar and a desktop on each ({[on(n) for n in _bars]})")
    for _bar, _want in (("paneel-extra", RIGHT), ("paneel", LEFT), ("paneel-extra", RIGHT)):
        _where = {b: click_on(_bar, b, m) for b, m in (("startKnop", "startVenster"), ("snelKnop", "snelVenster"), ("klok", "kalenderVenster"))}
        klopt(set(_where.values()) == {_want}, f"two monitors: a menu opens on the monitor where you clicked, {_want} ({_where})")
    # The main monitor is the right one: Start with the Windows key, notifications and the volume display belong there.
    schil.main_screen = RIGHT
    schil.mainScreenChanged.emit()
    wacht(150)
    schil.startmenu.emit()
    wacht(150)
    _main = {"Windows key": on("startVenster")}
    QMetaObject.invokeMethod(root, "sluitAlles")
    meldingen.zet([{"id": 5, "app": "Mail", "icoon": "", "kop": "Lunch?", "tekst": "", "knoppen": [], "standaard": True, "dringend": False}])
    osd.getoond.emit()
    wacht(150)
    _main.update({"notification": on("meldingVenster"), "volume": on("osdVenster")})
    klopt(set(_main.values()) == {RIGHT}, f"two monitors: the main one is on the right, and so is what belongs to it ({_main})")
    # A monitor goes away while its desktop and its taskbar still have something to do: no error in the journal (B221).
    from PySide6.QtQml import QQmlExpression
    (BUREAUBLAD / "app.desktop").write_text("[Desktop Entry]\nType=Application\nName=An app\nExec=true\n")
    for _ in range(60):
        if len(venster("bureaublad").property("info").toVariant()) == 4:
            break
        wacht(50)
    _before = len(fout_meldingen)
    QMetaObject.invokeMethod(venster("bureaublad"), "vraagHerindelen")
    QMetaObject.invokeMethod(venster("paneel"), "geefDoor")
    QQmlExpression(engine.rootContext(), root, "volgSchermen(schermen.filter(s => s !== hoofdScherm))").evaluate()
    wacht(150)
    _new = [w for w in fout_meldingen[_before:] if "Bureaublad.qml" in w or "Paneel.qml" in w]
    _left = QQmlExpression(engine.rootContext(), root, "schermen.map(s => s.name).join()").evaluate()[0]
    klopt(_left == LEFT and not _new, f"two monitors: one goes away, with its desktop and its taskbar ({_left}, {_new})")
    sys.stdout.flush()
    os._exit(1 if fouten else 0)

paneel = venster("paneel")
start_v, snel_v, kal_v, meld_v = (venster(n) for n in ("startVenster", "snelVenster", "kalenderVenster",
                                                         "meldingVenster"))
klopt(paneel is not None and paneel.isVisible() and not start_v.isVisible() and not snel_v.isVisible()
      and not meld_v.isVisible(), "de taakbalk staat er meteen; de menu's en meldingen nog niet "
      f"({[w.isVisible() for w in (paneel, start_v, snel_v, kal_v, meld_v)]})")
klopt(("paneel", 0) in schil.lagen and ("midden", 8) in schil.lagen and ("melding", 12) in schil.lagen
      and ("achtergrond", 0) in schil.lagen and ("vangnet", 0) in schil.lagen,
      f"elk venster vraagt zijn plek met layer-shell ({sorted(set(s for s, _ in schil.lagen))})")
klopt(paneel.height() == 56, f"the taskbar is 56 px high, as in the design ({paneel.height()})")
klopt(waarde("launchers")[1] == "applications:com.google.Chrome.desktop",
      f"de takenlijst heeft de browser die je in Welkom koos ({waarde('launchers')})")
# A pinned app that is not installed (the browser, still being installed or never) is not on the taskbar; it comes
# when it is there (here: when the start menu data comes in), and the pinned list itself stays the same.
instellingen.ontbreekt = {"applications:com.google.Chrome.desktop"}
root.setProperty("appsTel", root.property("appsTel") + 1)
klopt("applications:com.google.Chrome.desktop" not in waarde("zichtbareLaunchers")
      and len(waarde("zichtbareLaunchers")) == 3 and len(waarde("launchers")) == 4,
      f"a pinned browser that is not installed stays off the taskbar ({waarde('zichtbareLaunchers')})")
instellingen.ontbreekt = set()
opdracht.klaar.emit("gegevens", 0, '{"apps": [], "favorieten": [], "recent": [], "gebruiker": {"naam": ""}}')
klopt(waarde("zichtbareLaunchers") == waarde("launchers"),
      f"once installed, the browser is on the taskbar again ({waarde('zichtbareLaunchers')})")
klopt(opdracht.uitgevoerd and opdracht.uitgevoerd[0] == (["bugos-start-data"], "gegevens"),
      "bij het starten: de gegevens van het startmenu ophalen")

# Start: de Meta-toets (KWin -> org.kde.plasmashell activateLauncherMenu -> schil.startmenu)
opdracht.uitgevoerd.clear()
schil.startmenu.emit()
wacht()
klopt(start_v.isVisible() and paneel.findChild(QObject, "startKnop") is not None, "de Meta-toets opent het startmenu")
klopt((["bugos-start-data"], "gegevens") in opdracht.uitgevoerd, "het startmenu haalt bij het openen de gegevens opnieuw op")
gegevens = waarde("gegevens")
klopt(gegevens.get("gebruiker", {}).get("naam") == "Bugie" and gegevens.get("taakbalk_kan") is True
      and gegevens["apps"][0].get("op_taakbalk") is False,
      "de gegevens komen aan; 'Vastmaken aan taakbalk' kan (de schil weet zelf wat er vastzit)")
if FOTO:
    Path(FOTO).mkdir(parents=True, exist_ok=True)
    start_v.grabWindow().save(f"{FOTO}/startmenu.png")
schil.startmenu.emit()
wacht()
klopt(not start_v.isVisible(), "nog een keer de Meta-toets: het startmenu gaat dicht")

# Wat het startmenu vraagt, als losse argumenten (een naam met ' of ; wordt nooit een opdracht)
root.setProperty("open", "start")
wacht()
startmenu = None
for o in start_v.contentItem().childItems():
    if o.property("gegevens") is not None:
        startmenu = o
klopt(startmenu is not None, "het startmenu (StartMenu.qml) staat in zijn venster")
opdracht.uitgevoerd.clear()
lastig = "/tmp/a'; rm -rf ~; echo '.desktop"
startmenu.start.emit(lastig)
wacht()
klopt((["bugos-start-data", "--start", lastig], "") in opdracht.uitgevoerd and not start_v.isVisible(),
      f"een app starten: het pad als één argument, en het menu gaat dicht ({opdracht.uitgevoerd})")
root.setProperty("open", "start")
wacht()
opdracht.uitgevoerd.clear()
startmenu.quarantaine.emit("/usr/share/applications/x.desktop")
startmenu.aanUit.emit("herstarten")
wacht()
klopt((["bugos-start-data", "--quarantaine", "/usr/share/applications/x.desktop"], "") in opdracht.uitgevoerd
      and (["bugos-start-data", "--aan-uit", "herstarten"], "") in opdracht.uitgevoerd,
      "quarantaine en aan/uit gaan naar bugos-start-data")

# Snelmenu
root.setProperty("open", "")
QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "snel"), Q_ARG("QVariant", None))
wacht()
klopt(snel_v.isVisible() and not start_v.isVisible(), "het snelmenu gaat open (en het startmenu niet)")
klopt(waarde("snelStatus").get("wifi_naam") == "Thuis", "het snelmenu krijgt de status")
snel = snel_v.contentItem().childItems()[0]
opdracht.uitgevoerd.clear()
snel.zet.emit("donker", "aan")
snel.open.emit("instellingen")
wacht()
klopt((["bugos-start-data", "--zet", "donker", "aan"], "snelzet") in opdracht.uitgevoerd
      and (["bugos-start-data", "--start", "instelling:start"], "") in opdracht.uitgevoerd,
      f"snelmenu: zetten en Instellingen openen ({opdracht.uitgevoerd})")
klopt(not snel_v.isVisible(), "na 'Instellingen openen' gaat het snelmenu dicht")

# A read of the quick settings that started before a change, but comes back after the change's answer, does not put
# the old state back (the tile flipped back for up to 5 seconds, and a second click undid the change).
wacht()
_k = waarde("snelZetKlaar")
_oud_snel = json.dumps(dict(SNEL, bluetooth=False, volume=11))
opdracht.snelzet_wacht = True
snel.zet.emit("bluetooth", "aan")
wacht()
opdracht.klaar.emit(f"snel:{_k}", 0, _oud_snel)   # a read that was already running: dropped while the change runs
wacht()
_tijdens = waarde("snelStatus").get("volume")
opdracht.klaar.emit("snelzet", 0, json.dumps(dict(SNEL, bluetooth=True)))
wacht()
opdracht.klaar.emit(f"snel:{_k}", 0, _oud_snel)   # the same read, after the answer
wacht()
_na = (waarde("snelStatus").get("bluetooth"), waarde("snelStatus").get("volume"))
opdracht.klaar.emit(f"snel:{_k + 1}", 0, json.dumps(dict(SNEL, bluetooth=True, volume=55)))   # a read after it
wacht()
opdracht.snelzet_wacht = False
klopt(_tijdens != 11 and _na == (True, SNEL["volume"]) and waarde("snelStatus").get("volume") == 55
      and waarde("snelZetBezig") == 0,
      f"quick settings: a read from before a change does not undo it; a later read is shown ({_tijdens}, {_na})")

# Kalender, en een klik naast het menu sluit het
QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "kalender"), Q_ARG("QVariant", None))
wacht()
vangnet = venster("vangnet")
klopt(kal_v.isVisible() and vangnet is not None, "de klok opent de kalender, met het vangnet eronder")
# The red circle is on the day of today, also when the computer has been on (or asleep) since another day. Qt's MonthGrid
# only works out 'today' for another month, so the circle stayed on the day you signed in (B198).
from datetime import date  # noqa: E402

from PySide6.QtCore import QDateTime  # noqa: E402


def circled() -> list[int]:
    """The days with the red circle in the calendar."""
    days, todo = [], [kal_v.contentItem()]
    while todo:
        item = todo.pop()
        todo.extend(item.childItems())
        if item.objectName() == "calendarDay" and item.property("color") == QColor("#DE2F3E"):
            days += [int(c.property("text")) for c in item.childItems()]
    return days


_month, _today = kal_v.findChild(QObject, "calendarMonth"), date.today()
_other = _today.replace(day=15 if _today.day != 15 else 16)
_days = {"open": circled()}
if _month is not None:
    _month.setProperty("today", QDateTime(_other.year, _other.month, _other.day, 12, 0, 0))
wacht()
_days["another day"] = circled()
QMetaObject.invokeMethod(root, "sluitAlles")
wacht()
QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "kalender"), Q_ARG("QVariant", None))
wacht()
_days["opened again"] = circled()
klopt(_days == {"open": [_today.day], "another day": [_other.day], "opened again": [_today.day]},
      f"the calendar has its red circle on the day of today, also after another day ({_days})")
if FOTO:
    kal_v.grabWindow().save(f"{FOTO}/kalender.png")
QMetaObject.invokeMethod(root, "sluitAlles")
wacht()
klopt(not kal_v.isVisible() and not vangnet.isVisible(), "sluiten: de kalender en het vangnet zijn weg")

# Meldingen
meldingen.zet([{"id": 7, "app": "BugOS", "icoon": "bugos-logo", "kop": "Firefox is klaar",
                "tekst": "Je vindt hem in het <b>startmenu</b>.", "knoppen": [{"sleutel": "open", "tekst": "Openen"}],
                "standaard": True, "dringend": False}])
wacht(200)
klopt(meld_v.isVisible() and meld_v.height() > 60, f"een melding: het kaartje verschijnt ({meld_v.height()} px)")
if FOTO:
    paneel.grabWindow().save(f"{FOTO}/taakbalk.png")
    meld_v.grabWindow().save(f"{FOTO}/melding.png")
kaart = meld_v.contentItem().childItems()[0].childItems()[0]
kaart.actie.emit("open")
wacht()
klopt(meldingen.acties == [(7, "open")] and not meld_v.isVisible(), "een knop op de melding gaat naar de app; het kaartje is weg")
meldingen.zet([{"id": 8, "app": "", "icoon": "", "kop": "Hallo", "tekst": "", "knoppen": [], "standaard": False,
                "dringend": False}])
wacht(100)
meld_v.contentItem().childItems()[0].childItems()[0].dicht.emit()
wacht()
klopt(meldingen.gesloten == [8], "het kruisje sluit de melding")


# A card slides in when it comes on the screen, also when it comes back: an app that updates its notification after you closed
# the card uses the same number again. One that is on the screen already stays where it is while the list changes.
def _slides(*ids):
    meldingen.zet([{"id": i, "app": "", "icoon": "", "kop": f"Step {i}", "tekst": "", "knoppen": [], "standaard": False,
                    "dringend": False} for i in ids])
    wacht(20)
    moving = [c.property("melding")["id"] for c in meld_v.contentItem().childItems()[0].childItems()
              if c.property("melding") and c.opacity() < 1]
    wacht(300)
    return moving


_slid = [_slides(61), _slides(61, 62), _slides(62), _slides(61, 62), _slides()]
klopt(_slid == [[61], [62], [], [61], []], f"a card slides in when it comes, also when it comes back ({_slid})")

# ===================================================================================================== fase 2 ===
def laatste_invoer(venster_naam: str):
    """The input region a window last asked for (schil.invoer), as a list of (x, y, width, height)."""
    gevonden = [v for n, v in schil.invoeren if n == venster_naam]
    return [tuple(int(x) for x in r) for r in gevonden[-1]] if gevonden else None


def roep(obj, naam, *args):
    return QMetaObject.invokeMethod(obj, naam, *[Q_ARG("QVariant", a) for a in args])


klopt(root.property("aantalPanelen") == len(app.screens()) and root.property("aantalBureaubladen") == len(app.screens()),
      f"per scherm een taakbalk en een bureaublad ({len(app.screens())} scherm(en))")

# Vastmaken aan de taakbalk vanuit het startmenu: de schil bewaart het zelf (~/.config/bugos/taakbalk).
root.setProperty("open", "start")
wacht()
startmenu.taakbalk.emit("org.mozilla.firefox.desktop", True)
wacht()
bewaard = json.loads((TMP / "config" / "bugos" / "taakbalk").read_text())
klopt(bewaard[-1] == "applications:org.mozilla.firefox.desktop" and waarde("launchers") == bewaard
      and waarde("gegevens")["apps"][0]["op_taakbalk"] is True,
      f"vastmaken aan de taakbalk: bewaard, in de takenlijst, en het startmenu weet het ({bewaard})")
startmenu.taakbalk.emit("org.mozilla.firefox.desktop", False)
wacht()
klopt("applications:org.mozilla.firefox.desktop" not in json.loads((TMP / "config" / "bugos" / "taakbalk").read_text()),
      "losmaken van de taakbalk")
# Een ander programma verandert de lijst (of iemand met de hand): alleen echte starters tellen.
(TMP / "config" / "bugos" / "taakbalk").write_text(json.dumps(
    ["applications:bugos-files.desktop", "applications:../../etc/passwd", "rm -rf ~", 7]))
instellingen.veranderd.emit("taakbalk")
wacht()
klopt(waarde("launchers") == ["applications:bugos-files.desktop"], f"een vreemde regel in de lijst telt niet ({waarde('launchers')})")
(TMP / "config" / "bugos" / "taakbalk").write_text("geen json")
instellingen.veranderd.emit("taakbalk")
wacht()
klopt(len(waarde("launchers")) == 4, "een kapot bestand: de standaardlijst (Bestanden, browser, Winkel, Instellingen)")

# Drag to reorder on the taskbar (Takenlijst.qml, tested in tools/test_taskbar.py) hands the shell the new order of the
# pinned apps it shows; the shell saves it. A pinned app the taskbar does not show (not installed yet) keeps its place.
_taakbalk = TMP / "config" / "bugos" / "taakbalk"
_vier = [f"applications:{n}.desktop" for n in ("a", "b", "c", "d")]
_taakbalk.write_text(json.dumps(_vier))
instellingen.veranderd.emit("taakbalk")
instellingen.ontbreekt = {"applications:b.desktop"}
root.setProperty("appsTel", root.property("appsTel") + 1)
wacht()
roep(root, "saveTaskbarOrder", ["applications:d.desktop", "applications:a.desktop", "applications:c.desktop"])
wacht()
klopt(json.loads(_taakbalk.read_text()) == ["applications:d.desktop", "applications:b.desktop", "applications:a.desktop",
                                             "applications:c.desktop"]
      and waarde("launchers")[0] == "applications:d.desktop",
      f"a new taskbar order is saved; a hidden pinned app keeps its place ({_taakbalk.read_text().strip()})")
roep(root, "saveTaskbarOrder", ["applications:c.desktop", "applications:x.desktop", "applications:a.desktop"])
wacht()
klopt(json.loads(_taakbalk.read_text())[0] == "applications:d.desktop",
      "an order that no longer matches the pinned apps (changed elsewhere meanwhile) is not saved")
instellingen.ontbreekt = set()
_taakbalk.write_text("geen json")
instellingen.veranderd.emit("taakbalk")
wacht()

# Pin to Start from the taskbar or the desktop: the start menu's own favourites, through bugos-start-data.
opdracht.uitgevoerd.clear()
roep(root, "pinToStart", "org.mozilla.firefox.desktop", False)
roep(root, "pinToStart", "steam.desktop", True)
roep(root, "pinToStart", "../../etc/passwd", True)
wacht()
klopt(opdracht.uitgevoerd[:2] == [(["bugos-start-data", "--losmaken", "org.mozilla.firefox.desktop"], "gegevens"),
                                  (["bugos-start-data", "--vastzetten", "steam.desktop"], "gegevens")]
      and not any("passwd" in " ".join(a) for a, _ in opdracht.uitgevoerd),
      f"Pin to / Unpin from Start go to bugos-start-data; a strange id does not ({opdracht.uitgevoerd})")
# A Windows program: Wine names it after its menu entry, with spaces and other signs. It was not pinned to Start, and it was
# off the taskbar again at the next sign-in (B202).
_wine = "wine-Programs-7-Zip-7-Zip File Manager (x86) & Co.desktop"
opdracht.uitgevoerd.clear()
roep(root, "pinToStart", _wine, True)
roep(root, "zetVast", "applications:" + _wine, True)
instellingen.veranderd.emit("taakbalk")
wacht()
klopt((["bugos-start-data", "--vastzetten", _wine], "gegevens") in opdracht.uitgevoerd and "applications:" + _wine in waarde("launchers"),
      f"a Windows program can be pinned to Start and stays on the taskbar ({opdracht.uitgevoerd}, {waarde('launchers')})")
_taakbalk.write_text(json.dumps(["applications:a.desktop", "applications:../x.desktop", "applications:a\nb.desktop", "file:///x.desktop"]))
instellingen.veranderd.emit("taakbalk")
wacht()
klopt(waarde("launchers") == ["applications:a.desktop"], f"a strange line in the saved taskbar is left out ({waarde('launchers')})")
_taakbalk.write_text("geen json")
instellingen.veranderd.emit("taakbalk")
wacht()
opdracht.klaar.emit("gegevens", 0, json.dumps(GEGEVENS))
wacht()
klopt(waarde("startIds") == ["org.mozilla.firefox.desktop"], f"the shell knows what is pinned to Start ({waarde('startIds')})")

# Je eigen achtergrond (Instellingen > Uiterlijk schrijft ~/.config/bugos/achtergrond)
foto = TMP / "vakantie.jpg"
foto.write_bytes((ROOT / "system_files/usr/share/wallpapers/bugos/contents/images/3840x2160.jpg").read_bytes())
(TMP / "config" / "bugos" / "achtergrond").write_text(str(foto) + "\n")
instellingen.veranderd.emit("achtergrond")
wacht()
klopt(root.property("achtergrondBeeld") == str(foto), "je eigen achtergrond: de schil wisselt meteen mee")
# B114: your photo can have a # or a ? in its name, or %20: the desktop then stayed empty, and Settings said it had worked.
_bb114 = venster("bureaublad")
_items114 = _bb114.contentItem().childItems()
_wall114 = next(o for o in _items114 if o.metaObject().className() == "QQuickImage")
_seen114 = {}
for _name in ("Sunset 2.jpg", "Sunset #2.jpg", "What a view?.jpg", "50%20off.jpg", "Zürich & Genève.jpg"):
    _photo = TMP / _name
    _photo.write_bytes(foto.read_bytes())
    (TMP / "config" / "bugos" / "achtergrond").write_text(str(_photo) + "\n")
    instellingen.veranderd.emit("achtergrond")
    wacht()
    for _ in range(60):
        if _wall114.property("progress") == 1.0:
            break
        wacht(50)
    _seen114[_name] = _wall114.property("implicitWidth") > 0
klopt(all(_seen114.values()), f"B114: every photo you choose is shown on the desktop, whatever its name is ({_seen114})")
# A file that is no picture (any more), or one that is too much work (B638): BugOS's own wallpaper, as when the file is gone. The file is
# not tried again and again, and the next one that you choose is shown.
_page = TMP / "page.jpg"
_page.write_text("<html></html>")
_shown = []
for _file, _setting in ((_page, "achtergrond"), (_page, "taakbalk"), (foto, "achtergrond")):
    (TMP / "config" / "bugos" / "achtergrond").write_text(f"{_file}\n")
    instellingen.veranderd.emit(_setting)
    for _ in range(60):
        wacht(50)
        if _wall114.property("progress") == 1.0 and _wall114.property("implicitWidth") > 0:
            break
    _shown.append((root.property("achtergrondBeeld").split("/")[-3:], _wall114.property("implicitWidth") > 0))
_own = ["contents", "images_dark" if root.property("donker") else "images", "3840x2160.jpg"]
_tried = [path for path, _ in FakePhoto.asked].count(str(_page))
klopt(_shown == [(_own, True), (_own, True), (str(foto).split("/")[-3:], True)] and _tried == 1,
      f"a wallpaper that is no picture: the desktop shows BugOS's own ({_shown}, tried {_tried} times)")
# Your wallpaper or a pinned app can be on a network drive that was off, or asleep (B679): both come when it answers.
(TMP / "config" / "bugos" / "achtergrond").write_text(f"{_page}\n")
instellingen.ontbreekt = {root.property("launchers").toVariant()[0]}
instellingen.veranderd.emit("achtergrond")
root.setProperty("appsTel", root.property("appsTel") + 1)
wacht()
_drive = lambda: (Path(root.property("achtergrondBeeld")).name, len(root.property("zichtbareLaunchers").toVariant()))  # noqa: E731
_silent = _drive()
_page.write_bytes(foto.read_bytes())
instellingen.ontbreekt = set()
instellingen.driveAnswers.emit()
for _ in range(60):
    wacht(50)
    if _wall114.property("progress") == 1.0:
        break
klopt(_silent[0] == "3840x2160.jpg" and _drive() == (_page.name, _silent[1] + 1) and _wall114.property("implicitWidth") > 0,
      f"a drive that did not answer does now: your wallpaper, and the pinned app ({_silent}, then {_drive()})")
(TMP / "config" / "bugos" / "achtergrond").write_text(str(foto) + "\n")
instellingen.veranderd.emit("achtergrond")
wacht()

# Het systeemvak
klopt(roep(root, "vakMenu", None, 900, "a"), "het systeemvak: menu opvragen")
wacht()
los = venster("losMenu")
regels = los.property("platteRegels").toVariant()
klopt(los.isVisible() and [r["tekst"] for r in regels] == ["Openen", "", "Stoppen"],
      f"rechtermuisknop op een app in het systeemvak: zijn eigen menu ({[r['tekst'] for r in regels]})")
klopt(schil.plekken and schil.plekken[-1][1] + los.height() <= (app.screens()[0].size().height() - 48),
      f"het menu staat boven de taakbalk ({schil.plekken[-1:]}, {los.height()} px hoog)")
if FOTO:
    los.grabWindow().save(f"{FOTO}/vakmenu.png")
roep(los, "kies", 2)
wacht()
klopt(systeemvak.geklikt == [("a", 9)] and not los.isVisible(), "een keuze in het menu gaat naar de app; het menu gaat dicht")
# The menu comes when the app answers. Nothing else opened in the meantime: then it opens as late as it is. Start open: Start stays.
systeemvak.slow, _late = True, []
for _what in ("", "start"):
    roep(root, "vakMenu", None, 900, "a")
    wacht()
    _late.append(los.isVisible())
    if _what:
        roep(root, "toon", _what, None)
    systeemvak.answer("b")   # of an app that was asked before
    systeemvak.answer("a")
    wacht()
    _late += [los.isVisible(), root.property("open")]
    roep(root, "sluitAlles")
    wacht()
systeemvak.answer("a")
wacht()
klopt(_late == [False, True, "menu", False, False, "start"] and not los.isVisible(),
      f"the menu of a tray app that is slow opens when its answer comes, not over something you opened since ({_late})")
systeemvak.slow = False
roep(root, "vakMenu", None, 900, "b")
wacht()
klopt(systeemvak.own_menus == ["b"] and not los.isVisible(), f"a tray app without a menu for the shell draws its own ({systeemvak.own_menus})")

# Klikken met de muis op een pictogram in het systeemvak: links opent de app (Activate), rechts zijn menu.
from PySide6.QtCore import QPoint, QPointF  # noqa: E402
from PySide6.QtGui import QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
vak = paneel.findChild(QObject, "systeemvak")
vak_knop = next((k for k in vak.childItems() if k.property("titel") == "Steam"), None) if vak else None
_seen = [k.property("sleutel") for k in vak.childItems() if k.property("sleutel") and k.isVisible()] if vak else None
klopt(vak_knop is not None and _seen == ["a"], f"the tray shows Steam, not the passive app and not an app without an icon yet ({_seen})")
vak_plek = vak_knop.mapToScene(QPointF(vak_knop.width() / 2, vak_knop.height() / 2)).toPoint()
systeemvak.geactiveerd.clear()
QTest.mouseClick(paneel, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vak_plek)
wacht()
klopt(systeemvak.geactiveerd == [0], f"links klikken op Steam in het systeemvak opent Steam ({systeemvak.geactiveerd})")
QTest.mouseClick(paneel, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, vak_plek)
wacht()
klopt(los.isVisible() and [r["tekst"] for r in los.property("platteRegels").toVariant()] == ["Openen", "", "Stoppen"],
      "rechts klikken op Steam: zijn menu")
roep(los, "sluit")
wacht()
# The same menu with the keyboard, like the apps on the taskbar: Quit or Disconnect needed a mouse. The menu of the Start
# button too (B228).
_by_key = {}
for _button in (vak_knop, paneel.findChild(QObject, "startKnop")):
    _menus = []
    for _key, _held in ((None, None), (Qt.Key.Key_Menu, Qt.KeyboardModifier.NoModifier),
                        (Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier), (Qt.Key.Key_F10, Qt.KeyboardModifier.NoModifier)):
        if _key is None:
            QTest.mouseClick(paneel, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier,
                             _button.mapToScene(QPointF(_button.width() / 2, _button.height() / 2)).toPoint())
        else:
            paneel.requestActivate()
            _button.forceActiveFocus()
            wacht(100)
            QTest.keyClick(paneel, _key, _held)
        wacht(100)
        _menus.append([r.get("tekst", "") for r in los.property("platteRegels").toVariant()] if los.isVisible() else None)
        roep(los, "sluit")
        wacht()
    _by_key[_button.property("naam")] = _menus
klopt(len(_by_key) == 2 and all(m[0] and m[1:] == [m[0], m[0], None] for m in _by_key.values()),
      f"the Menu key and Shift+F10 on a tray icon and on Start open the menu of the right mouse button ({_by_key})")
# A menu with more rows than fit on the screen (a tray app with a long menu, More apps with many windows): the arrow keys
# walked out of view, and it opened in the middle when you had scrolled the time before (B214).
_long = [{"tekst": f"Game {n}", "aan": True} for n in range(1, 41)]
roep(los, "openOp", None, 100, 100, _long, None)
wacht(200)


def in_menu(kind=None):
    """What the menu has: its scrolling list, its rows from top to bottom, or the marked row as (text, in view)."""
    def walk(item):
        yield item
        for c in item.childItems():
            yield from walk(c)
    view = next(i for i in walk(los.contentItem()) if i.metaObject().className().startswith("QQuickFlickable"))
    if kind is None:
        return view
    rows = [i for i in walk(view) if i.metaObject().indexOfProperty("index") >= 0 and i.width() > 0]
    if kind == "rows":
        return rows
    top = view.mapFromItem(rows[los.property("gekozen")], QPointF(0, 0)).y()
    return _long[los.property("gekozen")]["tekst"], top >= 0 and top + rows[0].height() <= view.height()


_fit = int(in_menu().height() // in_menu("rows")[0].height())
_walk = []
for _key, _times in ((Qt.Key.Key_Down, 1), (Qt.Key.Key_Down, _fit + 4), (Qt.Key.Key_Up, 3), (Qt.Key.Key_Up, _fit + 2),
                     (Qt.Key.Key_Down, 1)):
    for _ in range(_times):
        QTest.keyClick(los, _key)
    wacht(60)
    _walk.append(in_menu("marked"))
klopt(5 < _fit < 30 and [w[0] for w in _walk] == ["Game 1", f"Game {_fit + 5}", f"Game {_fit + 2}", "Game 40", "Game 1"]
      and all(w[1] for w in _walk) and in_menu().property("contentY") == 0,
      f"a menu higher than the screen: the arrow keys keep the marked row in view ({_fit} of 40 rows fit; {_walk})")
# The mouse stays where it is while the rows move under it: it does not take the mark from the arrow keys.
_middle = QPoint(100, los.height() // 2)
for _y in (1, 0):
    QTest.mouseMove(los, _middle + QPoint(0, _y))
    wacht(60)
_by_mouse = los.property("gekozen")
_steps = []
for _ in range(_fit):
    QTest.keyClick(los, Qt.Key.Key_Down)
    wacht(30)
    _steps.append(los.property("gekozen") - _by_mouse)
QTest.mouseMove(los, _middle + QPoint(0, 3))
wacht(60)
_moved = los.property("gekozen")
klopt(_by_mouse >= 0 and _steps == list(range(1, _fit + 1)) and in_menu().property("contentY") > 0
      and _moved != _by_mouse and in_menu("rows")[_moved].contains(in_menu("rows")[_moved].mapFromScene(QPointF(_middle))),
      f"the mouse marks the row it moves to, not the rows that scroll under it (row {_by_mouse}, then {_steps}, then {_moved})")
_bar = los.findChild(QObject, "menuScroll")
_shown = [bool(_bar and _bar.isVisible()), round(_bar.y() / in_menu().height(), 2) if _bar else None]
_again = []
for _ in range(6):               # the mouse rests on it all the time: that marks no row, also not while the menu grows
    roep(los, "sluit")
    wacht(30)
    roep(los, "openOp", None, 100, 100, _long, None)
    wacht(230)
    _again.append((in_menu().property("contentY"), los.property("gekozen")))
klopt(_again == [(0, -1)] * 6, f"opened again, it starts at the top, with no row marked ({_again})")
klopt(_shown[0] and _shown[1] > 0.2 and _bar.isVisible() and _bar.y() < 10, f"a bar at the side says that there is more ({_shown})")
roep(los, "openOp", None, 100, 100, _long[:3], None)
wacht()
klopt(los.isVisible() and not _bar.isVisible(), "no bar in a menu that fits")
roep(los, "sluit")
wacht()

# The wheel on the quick menu button: 5 % for each notch (120). A touchpad sends many small events, for the same distance
# together as much as one notch. Each of them was a whole step, so one small swipe took the volume to about 95 % (B197).


def wheel(part, *deltas):
    """Scroll with the pointer on this part of the taskbar: a mouse wheel is 120 for each notch, a touchpad much less."""
    place = part.mapToScene(QPointF(part.width() / 2, part.height() / 2))
    for d in deltas:
        app.sendEvent(paneel, QWheelEvent(place, place, QPoint(0, 0), QPoint(0, d), Qt.MouseButton.NoButton,
                                          Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))


quick_button = paneel.findChild(QObject, "snelKnop")


def volumes() -> list[int]:
    return [int(a[3]) for a, _s in opdracht.uitgevoerd if a[1:3] == ["--zet", "volume"]]


def tray_volume(value=None):
    if value is not None:
        root.setProperty("trayStatus", {"internet": "wifi", "volume": value, "stil": False})
        opdracht.uitgevoerd.clear()
        wacht()
    return waarde("trayStatus").get("volume")


_status_before = [(n, root.property(n)) for n in ("trayStatus", "snelStatus")]
tray_volume(50)
wheel(quick_button, *[12] * 10, 0)
wacht()
_swipe = volumes()
tray_volume(50)
wheel(quick_button, 110)
wheel(quick_button, -120)
wacht()
klopt(_swipe == [55] and volumes() == [45],
      f"a swipe on the touchpad as long as one notch: one step of 5 %, up {_swipe} and, after a start the other way, down {volumes()}")
# The wheel turns faster than the volume can be set: one program at a time, and then the last value. All at once they were
# done in any order, and the volume stayed somewhere in the middle.
tray_volume(50)
opdracht.snelzet_wacht = True
for _ in range(4):
    wheel(quick_button, 120)
    wacht(30)
_first = volumes()
opdracht.klaar.emit("snelzet:volume", 0, json.dumps(dict(SNEL, volume=55)))
wacht()
_then, _shown_volume = volumes(), tray_volume()
opdracht.klaar.emit("snelzet:volume", 0, json.dumps(dict(SNEL, volume=70)))
wacht()
opdracht.snelzet_wacht = False
klopt(_first == [55] and _then == [55, 70] == volumes() and _shown_volume == 70 == tray_volume() and waarde("snelZetBezig") == 0,
      f"four fast notches: the first, and when that is done the last ({_first}, {_then}); the taskbar shows the last ({_shown_volume})")
tray_volume(100)
wheel(quick_button, 120)
wacht()
klopt(volumes() == [], f"already at 100 %: nothing is started ({volumes()})")
systeemvak.scrolled.clear()
wheel(vak_knop, *[12] * 10, 0, -240)
wacht()
klopt(systeemvak.scrolled == [(0, 1), (0, -2)], f"a tray icon gets whole notches too ({systeemvak.scrolled})")
for _name, _value in _status_before:
    root.setProperty(_name, _value)

# A click on the bar while Start is open: the bar gets it (the catch layer leaves the bar free) and closes Start
# itself, as the task list does (appUsed), for a tray icon and for an empty part of the bar too (like Windows 11).
QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "start"), Q_ARG("QVariant", None))
wacht()
_vang = venster("vangnet")
_sh = app.screens()[0].size().height()
_sb = app.screens()[0].size().width()
klopt(start_v.isVisible() and laatste_invoer("vangnet") == [(0, 0, _sb, _sh - 56)],
      f"the catch layer under an open menu leaves the taskbar free: clicks there go to the bar "
      f"({laatste_invoer('vangnet')})")
systeemvak.geactiveerd.clear()
QTest.mouseClick(paneel, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vak_plek)
wacht()
klopt(systeemvak.geactiveerd == [0] and root.property("open") == "" and not start_v.isVisible(),
      f"Start open, click Steam in the tray: Start closes and Steam opens, in one click ({systeemvak.geactiveerd})")
QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "start"), Q_ARG("QVariant", None))
wacht()
QTest.mouseClick(paneel, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                 QPoint(int(paneel.width() * 0.2), int(paneel.height() / 2)))
wacht()
klopt(root.property("open") == "" and not start_v.isVisible(), "Start open, click an empty part of the taskbar: it closes")
# The keyboard stays with the window you were typing in, whatever you click on the taskbar (B193): the bar only takes it
# when you click an empty part with nothing open, for Tab, and gives it back with Esc.
klopt(schil.keyboards == [], f"a click on the taskbar does not take the keyboard from your window ({schil.keyboards})")
QTest.mouseClick(paneel, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                 QPoint(int(paneel.width() * 0.2), int(paneel.height() / 2)))
wacht()
klopt(root.property("open") == "" and not los.isVisible() and schil.keyboards == [("paneel", True)],
      f"a left click on an empty part with nothing open: no menu, and the taskbar takes the keyboard ({schil.keyboards})")
paneel.requestActivate()
wacht()
QTest.keyClick(paneel, Qt.Key.Key_Tab)
klopt(paneel.findChild(QObject, "startKnop").property("activeFocus") is True, "Tab goes to the first button, Start")
QTest.keyClick(paneel, Qt.Key.Key_Escape)
wacht()
klopt(schil.keyboards == [("paneel", True), ("paneel", False)], f"Esc: the taskbar gives the keyboard back ({schil.keyboards})")

# Aanwijzen: na even wachten verschijnt de uitleg boven de taakbalk (de tooltip van de app), en hij gaat weer weg.
uitleg_v = venster("uitlegVenster")
QTest.mouseMove(paneel, QPoint(5, 5))
wacht(250)
QTest.mouseMove(paneel, vak_plek)
wacht(200)
klopt(uitleg_v is not None and not uitleg_v.isVisible(), "aanwijzen: niet meteen een uitleg (pas na even wachten)")
wacht(600)
uitleg_tekst = uitleg_v.findChild(QObject, "uitlegTekst") if uitleg_v else None
klopt(uitleg_v.isVisible() and uitleg_tekst.property("text") == "Steam",
      f"een app in het systeemvak even aanwijzen: zijn uitleg ({uitleg_tekst.property('text') if uitleg_tekst else None})")
hoogte = app.screens()[0].size().height()
klopt(schil.plekken and schil.plekken[-1][1] + uitleg_v.height() <= hoogte - 48
      and abs(schil.plekken[-1][0] + uitleg_v.width() / 2 - vak_plek.x()) <= 2,
      f"de uitleg staat boven de taakbalk, midden boven het pictogram ({schil.plekken[-1:]}, {uitleg_v.width()} px)")
klopt(bool(uitleg_v.flags() & Qt.WindowType.WindowTransparentForInput), "de uitleg pakt de muis niet")
if FOTO:
    uitleg_v.grabWindow().save(f"{FOTO}/uitleg.png")
klok = paneel.findChild(QObject, "klok")
klok_plek = klok.mapToScene(QPointF(klok.width() / 2, klok.height() / 2)).toPoint()
QTest.mouseMove(paneel, klok_plek)
wacht(150)
tekst = uitleg_tekst.property("text")
klopt(uitleg_v.isVisible() and tekst != "Steam" and any(c.isdigit() for c in tekst) and len(tekst.split()) >= 4,
      f"naar de klok: meteen de hele datum in woorden ({tekst})")
QTest.mouseMove(paneel, QPoint(5, 5))
wacht(300)
klopt(not uitleg_v.isVisible(), "de muis eraf: de uitleg gaat weg")
snel_knop = paneel.findChild(QObject, "snelKnop")
klopt("\n" in snel_knop.property("uitleg") or snel_knop.property("uitleg") != "",
      f"het snelmenu legt uit hoe het ervoor staat ({snel_knop.property('uitleg')!r})")
QTest.mouseMove(paneel, vak_plek)
wacht(800)
QTest.mouseClick(paneel, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, vak_plek)
wacht()
klopt(los.isVisible() and not uitleg_v.isVisible(), "een menu open: geen uitleg erdoorheen")
roep(los, "sluit")
QTest.mouseMove(paneel, QPoint(5, 5))
wacht(300)


# Window previews (WindowPreview.qml; the task list drives them, see tools/test_taskbar.py). The shell loads with them
# although the PipeWire QML module and Kirigami are missing here: a preview shows its cards, without live pictures.
class FakeTaskList(QObject):
    def __init__(self):
        super().__init__()
        self.actions: list[tuple[str, int, int]] = []
        self.closed = 0

    @Slot(str, int, int)
    def windowAction(self, action, row, child):  # noqa: N802
        self.actions.append((action, row, child))

    @Slot()
    def previewClosed(self):  # noqa: N802
        self.closed += 1


def items_named(window, name):
    def walk(item):
        yield item
        for c in item.childItems():
            yield from walk(c)
    found = [i for i in walk(window.contentItem()) if i.objectName() == name]
    return sorted(found, key=lambda i: i.mapToScene(QPointF(0, 0)).x())


preview_v = venster("windowPreview")
klopt(preview_v is not None and not preview_v.isVisible() and ("preview", 0) in schil.lagen,
      f"window previews: a layer window of their own kind, hidden until needed ({schil.lagen[-3:]})")
owner = FakeTaskList()
fout_voor = len(fout_meldingen)
roep(preview_v, "request", {"appName": "Files", "icon": "folder", "windows": [
    {"key": "a", "uuid": "a", "title": "Documents", "row": 3, "child": 0},
    {"key": "b", "uuid": "b", "title": "Pictures", "row": 3, "child": 1}]}, 400, None, owner, owner)
wacht(150)
klopt(not preview_v.isVisible(), "window preview: not at once")
wacht(450)
titels = [t.property("text") for t in items_named(preview_v, "previewTitle")]
klopt(preview_v.isVisible() and titels == ["Documents", "Pictures"],
      f"window preview: after a moment a card per window with its title ({titels})")
klopt(schil.plekken and schil.plekken[-1][1] + preview_v.height() <= hoogte - 48
      and abs(schil.plekken[-1][0] + preview_v.width() / 2 - 400) <= 2,
      f"the preview sits above the taskbar, centred on the button ({schil.plekken[-1:]}, {preview_v.width()} px)")
if FOTO:
    preview_v.grabWindow().save(f"{FOTO}/window-preview.png")
kaart = items_named(preview_v, "previewWindowArea")[1]
QTest.mouseClick(preview_v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                 kaart.mapToScene(QPointF(kaart.width() / 2, kaart.height() / 2)).toPoint())
wacht()
klopt(owner.actions == [("activate", 3, 1)] and not preview_v.isVisible() and owner.closed == 1,
      f"a click on a card: the task list activates that window, the preview closes ({owner.actions})")
roep(preview_v, "request", {"appName": "Files", "icon": "folder", "windows": [
    {"key": "a", "uuid": "a", "title": "Documents", "row": 3, "child": -1}]}, 400, None, owner, owner)
wacht(550)
roep(root, "toon", "kalender", None)
wacht()
klopt(not preview_v.isVisible() and root.property("open") == "kalender", "a menu opens: the preview goes away")
roep(root, "sluitAlles")
nieuw = [w for w in fout_meldingen[fout_voor:] if not any(n in w for n in ("LiveThumbnail.qml", "AppIcon.qml"))]
klopt(not nieuw and preview_v.property("liveThumbnails") is False,
      f"without kpipewire and Kirigami only the live picture and the icon are missing, nothing else ({nieuw[:2]})")
wacht(300)

# Rechtermuisknop op Start: de snelle lijst (Win+X)
roep(root, "startKnopMenu", None, 8)
wacht()
teksten = [r.get("tekst", "") for r in los.property("platteRegels").toVariant()]
klopt(los.isVisible() and teksten[0] in ("Taakbeheer", "Task Manager") and len(teksten) == 10,
      f"rechtermuisknop op Start: Taakbeheer, ... en aan/uit ({teksten})")
opdracht.uitgevoerd.clear()
roep(los, "kies", 8)
wacht()
klopt((["bugos-start-data", "--aan-uit", "herstarten"], "") in opdracht.uitgevoerd, "Win+X: Opnieuw opstarten")

# Win+X itself (kglobalaccel -> schil.snelleLijst): the same menu opens, and a second press closes it.
wacht(300)
schil.snelleLijst.emit()
wacht()
teksten = [r.get("tekst", "") for r in los.property("platteRegels").toVariant()]
klopt(los.isVisible() and root.property("open") == "menu" and teksten[:1] in (["Taakbeheer"], ["Task Manager"]),
      f"Win+X opens the Start button's quick link menu ({teksten[:2]})")
schil.snelleLijst.emit()
wacht()
klopt(root.property("open") != "menu", "Win+X pressed again closes the quick link menu")

# Het bureaublad: je bestanden als pictogrammen, met een menu
bb = venster("bureaublad")
pictogrammen = bb.findChild(QObject, "bureaubladPictogrammen") if bb is not None else None
import time as _t  # noqa: E402
_eind = _t.monotonic() + 3
while pictogrammen is not None and pictogrammen.property("count") < 3 and _t.monotonic() < _eind:
    wacht(50)
klopt(pictogrammen is not None and pictogrammen.property("count") == 3,
      f"het bureaublad toont de bestanden uit je bureaubladmap ({pictogrammen.property('count') if pictogrammen else None})")
# B117: Qt gives a % in a path to the icon provider (Pictogram in main.cpp) as %25, and it opened that: the starter of the
# game "100% Orange Juice" had a general icon. (tools/test_shell_dbus.sh asks the real provider.)
_asked117 = set(NepPictogram.asked)
if "QUrl::fromPercentEncoding(" in (ROOT / "shell/src/main.cpp").read_text():
    _asked117 = {QUrl.fromPercentEncoding(i.encode()) for i in _asked117}
_icons117 = {r["icon"] for r in desktop_files.rows}
klopt(len(_icons117) == 3 and _icons117 <= _asked117, f"B117: every file on the desktop gets its own icon, whatever the path of that is ({_icons117})")
if FOTO and bb is not None:
    bb.grabWindow().scaled(960, 600).save(f"{FOTO}/bureaublad.png")
exe = str(BUREAUBLAD / "Setup.exe")
roep(root, "bureaubladMenu", None, 300, 200, exe)
wacht()
teksten = [r.get("tekst", "") for r in los.property("platteRegels").toVariant()]
klopt(any(t in ("Openen in quarantaine", "Open in quarantine") for t in teksten),
      f"rechtermuisknop op een programma op het bureaublad: 'Openen in quarantaine' ({teksten})")
opdracht.gestart.clear()
roep(los, "kies", next(i for i, t in enumerate(teksten) if t in ("Openen in quarantaine", "Open in quarantine")))
wacht()
klopt(opdracht.gestart == [["bugos-quarantaine", "--venster", exe]], f"quarantaine vanaf het bureaublad ({opdracht.gestart})")
roep(root, "bureaubladMenu", None, 300, 200, str(BUREAUBLAD / "Boodschappen.txt"))
wacht()
teksten = [r.get("tekst", "") for r in los.property("platteRegels").toVariant()]
klopt(not any("quarantaine" in t or "quarantine" in t for t in teksten), "bij een document geen quarantaine")
roep(los, "sluit")
opdracht.uitgevoerd.clear()
roep(root, "openBestand", "/home/x/Bureaublad/Steam.desktop")
roep(root, "openBestand", "/home/x/Bureaublad/brief.odt")
wacht()
klopt((["bugos-start-data", "--start", "/home/x/Bureaublad/Steam.desktop"], "") in opdracht.uitgevoerd
      and (["bugos-start-data", "--open", "/home/x/Bureaublad/brief.odt"], "") in opdracht.uitgevoerd,
      "dubbelklik: een starter start de app, een bestand opent")

# A shortcut to an installed app on the desktop: Pin to / Unpin from Start and the taskbar, like Windows.
opdracht.klaar.emit("gegevens", 0, json.dumps(GEGEVENS))
wacht()
roep(root, "bureaubladMenu", None, 300, 200, str(BUREAUBLAD / "org.mozilla.firefox.desktop"))
wacht()
teksten = [r.get("tekst", "") for r in los.property("platteRegels").toVariant()]
_los_start = next((i for i, t in enumerate(teksten) if t in ("Losmaken van Start", "Unpin from Start")), -1)
klopt(any("quarant" in t for t in teksten), f"right click on a shortcut to an app that can: 'Open in quarantine' ({teksten})")
klopt(_los_start >= 0 and any(t in ("Vastmaken aan taakbalk", "Pin to taskbar") for t in teksten),
      f"right click on an app shortcut on the desktop: Unpin from Start (it is on Start) and Pin to taskbar ({teksten})")
opdracht.uitgevoerd.clear()
roep(los, "kies", _los_start)
wacht()
klopt((["bugos-start-data", "--losmaken", "org.mozilla.firefox.desktop"], "gegevens") in opdracht.uitgevoerd,
      f"Unpin from Start from the desktop ({opdracht.uitgevoerd})")
roep(root, "bureaubladMenu", None, 300, 200, str(BUREAUBLAD / "Steam.desktop"))
wacht()
teksten = [r.get("tekst", "") for r in los.property("platteRegels").toVariant()]
klopt(not any("Start" in t for t in teksten), f"a shortcut to an app that is not installed: no Pin to Start ({teksten})")
klopt(not any("quarant" in t for t in teksten), f"B255: and no 'Open in quarantine', a Steam game cannot start there ({teksten})")
roep(los, "sluit")

# Slepen op het bureaublad: een plek kiezen (die BugOS onthoudt), in een map zetten, iets van buiten neerzetten.
def indeling() -> dict:
    w = bb.property("indeling")
    return w.toVariant() if hasattr(w, "toVariant") else w


def plekken_bestand() -> dict:
    try:
        return json.loads((TMP / "config" / "bugos" / "bureaublad-plekken").read_text())
    except (OSError, ValueError):
        return {}


def midden(k: int, r: int) -> tuple[int, int]:
    return 12 + k * 100 + 48, 12 + r * 104 + 50


def laat_los(naam: str, k: int, r: int) -> str:
    x, y = midden(k, r)
    uit = QMetaObject.invokeMethod(bb, "laatLos", Qt.ConnectionType.DirectConnection,
                                   Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", naam), Q_ARG("QVariant", x),
                                   Q_ARG("QVariant", y))
    wacht(50)
    return uit


wacht(100)
klopt(indeling() == {"Foto's": [0, 0], "Boodschappen.txt": [0, 1], "Setup.exe": [0, 2]},
      f"pictogrammen: van linksboven naar beneden, mappen eerst ({indeling()})")
klopt(laat_los("Setup.exe", 3, 2) == "plek" and indeling().get("Setup.exe") == [3, 2],
      f"een pictogram naar een lege plek slepen: het blijft daar staan ({indeling()})")
klopt(plekken_bestand() == {"Foto's": [0, 0], "Boodschappen.txt": [0, 1], "Setup.exe": [3, 2]},
      f"de plekken worden bewaard, ook die van de andere pictogrammen (die schuiven niet op) ({plekken_bestand()})")
klopt(laat_los("Setup.exe", 0, 1) == "plek" and indeling().get("Setup.exe") in ([0, 2], [1, 1]),
      f"op een ander bestand loslaten: de dichtstbijzijnde vrije plek ({indeling()})")
klopt(laat_los("Setup.exe", 3, 2) == "plek" and laat_los("Setup.exe", 3, 2) == "zelfde",
      "op zijn eigen plek loslaten doet niets")
opdracht.uitgevoerd.clear()
klopt(laat_los("Boodschappen.txt", 0, 0) == "map", "een bestand op een map loslaten")
klopt(opdracht.uitgevoerd == [(["bugos-start-data", "--naar-map", "verplaats", str(BUREAUBLAD / "Foto's"),
                                str(BUREAUBLAD / "Boodschappen.txt")], "bureaublad-slepen")],
      f"... gaat met bugos-start-data --naar-map verplaats in die map (losse argumenten) ({opdracht.uitgevoerd})")
klopt(laat_los("Foto's", 0, 0) == "zelfde", "een map op zichzelf loslaten doet niets")

# Echt slepen met de muis: drukken, bewegen, loslaten (Setup.exe van [3,2] naar [5,1]).
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
van, naar = midden(3, 2), midden(5, 1)
QTest.mousePress(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(*van))
for i in range(1, 11):
    QTest.mouseMove(bb, QPoint(van[0] + (naar[0] - van[0]) * i // 10, van[1] + (naar[1] - van[1]) * i // 10))
    wacht(10)
sleep_beeld = bb.findChild(QObject, "bureaubladSleepbeeld")
klopt(sleep_beeld is not None and sleep_beeld.property("visible"), "tijdens het slepen gaat er een pictogram met de muis mee")
if FOTO:
    bb.grabWindow().scaled(960, 600).save(f"{FOTO}/bureaublad-slepen.png")
QTest.mouseRelease(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(*naar))
wacht(100)
klopt(indeling().get("Setup.exe") == [5, 1] and not sleep_beeld.property("visible"),
      f"met de muis slepen en loslaten: het pictogram staat op zijn nieuwe plek ({indeling().get('Setup.exe')})")

# Selecting like Windows ("kan niks op bureaublad slepen met muis voor selectie"): drag on an empty part of the desktop
# draws a rectangle in the accent colour that selects the icons it touches; Ctrl or Shift adds to what was selected, Esc
# cancels, a click on an empty part clears it, and dragging one of several selected icons moves them all.
def selectie() -> list:
    w = bb.findChild(QObject, "bureaubladPictogrammen").property("selectie")
    return sorted(w.toVariant() if hasattr(w, "toVariant") else w)


def wie_op(k: int, r: int) -> str:
    return next((n for n, p in indeling().items() if p == [k, r]), "")


def band(van, naar, mods=Qt.KeyboardModifier.NoModifier, los=True) -> None:
    QTest.mousePress(bb, Qt.MouseButton.LeftButton, mods, QPoint(*van))
    for i in range(1, 9):
        QTest.mouseMove(bb, QPoint(van[0] + (naar[0] - van[0]) * i // 8, van[1] + (naar[1] - van[1]) * i // 8))
        wacht(10)
    if los:
        QTest.mouseRelease(bb, Qt.MouseButton.LeftButton, mods, QPoint(*naar))
        wacht(50)


_rechthoek = bb.findChild(QObject, "bureaubladSelectie")
_kol0 = sorted(n for n, p in indeling().items() if p[0] == 0)
band((110, 4), (30, 12 + 104 + 30), los=False)
klopt(_rechthoek is not None and _rechthoek.property("visible") and selectie() == _kol0
      and QColor(_rechthoek.property("accent")).name() == "#de2f3e",
      f"desktop: dragging on an empty spot draws a rectangle in the accent colour and selects the icons it touches "
      f"({selectie()}, {_kol0})")
if FOTO:
    bb.grabWindow().scaled(960, 600).save(f"{FOTO}/bureaublad-selectie.png")
QTest.mouseRelease(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(30, 146))
wacht(50)
klopt(not _rechthoek.property("visible") and selectie() == _kol0,
      f"desktop: let go and the rectangle goes; the icons stay selected (no click that clears them) ({selectie()})")
_setup = midden(*indeling()["Setup.exe"])
band((_setup[0] + 52, _setup[1] - 54), (_setup[0], _setup[1]), mods=Qt.KeyboardModifier.ControlModifier)
klopt(selectie() == sorted(_kol0 + ["Setup.exe"]), f"desktop: with Ctrl a new rectangle adds to the selection ({selectie()})")
bb.requestActivate()
band((_setup[0] + 52, _setup[1] + 54), (20, 20), los=False)
klopt(len(selectie()) == 3, f"desktop: a rectangle over everything selects everything ({selectie()})")
QTest.keyClick(bb, Qt.Key.Key_Escape)
wacht(50)
klopt(not _rechthoek.property("visible") and selectie() == [],
      f"desktop: Esc while dragging cancels the rectangle; what was selected before (nothing: no Ctrl) is back "
      f"({selectie()})")
QTest.mouseRelease(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(20, 20))
wacht(50)
klopt(selectie() == [] and not _rechthoek.property("visible"), "desktop: and the rest of that drag does nothing")
QTest.keyClick(bb, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
wacht(50)
klopt(len(selectie()) == 3, f"desktop: Ctrl+A selects every icon ({selectie()})")
QTest.mouseClick(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(110, 500))
wacht(50)
klopt(selectie() == [], f"desktop: a click on an empty spot clears the selection ({selectie()})")


# B090: the keyboard on the desktop, as in Windows. Only Esc and Ctrl+A did something.
def toets(key: str, mods=Qt.KeyboardModifier.NoModifier, ms: int = 30) -> list:
    if len(key) == 1:
        QTest.keyClick(bb, key, mods)
    else:
        QTest.keyClick(bb, getattr(Qt.Key, f"Key_{key}"), mods)
    wacht(ms)
    return selectie()


def ringen() -> list:
    """The icons with a focus ring that you can see, and the item that has the keyboard (a screen reader says its name)."""
    with_ring = [p.property("fileName") for p in pictogrammen.childItems() for o in p.childItems()
                 if o.objectName() == "bureaubladRing" and o.isVisible()]
    focus = bb.activeFocusItem()
    return with_ring + [focus.objectName() if focus is not None else ""]


_shift, _ctrl = Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.ControlModifier
_boo, _set, _fot = "Boodschappen.txt", "Setup.exe", "Foto's"
klopt(laat_los(_set, 5, 1) in ("plek", "zelfde") and [indeling()[n] for n in (_fot, _boo, _set)] == [[0, 0], [0, 1], [5, 1]],
      f"B090: the icons for this test stand in two columns ({indeling()})")
_loop90 = [toets(k) for k in ("Down", "Down", "Down", "Right", "Left", "Up", "Right", "Home", "End")]
klopt(_loop90 == [[_fot], [_boo], [_boo], [_set], [_boo], [_fot], [_set], [_fot], [_set]],
      f"B090: the arrows go to the nearest icon that way, Home and End to the first and the last ({_loop90})")
klopt(ringen() == [_set, f"pictogram:{_set}"], f"B090: the icon has a focus ring and the keyboard itself ({ringen()})")
_letters90 = [toets("b"), toets("b"), toets("s", ms=1150), toets("f"), toets("o", ms=1150), toets("x")]
klopt(_letters90 == [[_boo], [_boo], [_set], [_fot], [_fot], [_fot]],
      f"B090: letters go to the next name that begins with them ({_letters90})")
wacht(1100)
_meer90 = [toets("Home"), toets("Down", _shift), toets("Right", _ctrl), ringen()[:1], toets("Space", _ctrl),
           toets("Space", _ctrl), toets("Space")]
klopt(_meer90 == [[_fot], [_boo, _fot], [_boo, _fot], [_set], [_boo, _fot, _set], [_boo, _fot], [_boo, _fot, _set]],
      f"B090: Shift adds, Ctrl only moves the ring, Space chooses ({_meer90})")
opdracht.uitgevoerd.clear()
opdracht.gestart.clear()
toets("Home")
toets("Down", _shift)
toets("Return")
_open90 = [a[0][1:] for a in opdracht.uitgevoerd]
opdracht.uitgevoerd.clear()
toets("Delete", _shift)   # (Windows deletes for good with Shift: that does nothing here)
_not90 = list(opdracht.gestart) + [a for a in opdracht.uitgevoerd]
toets("Delete")
_paths90 = [str(BUREAUBLAD / _fot), str(BUREAUBLAD / _boo)]
klopt(_open90 == [["--open", p] for p in _paths90] and _not90 == []
      and "gio" in str(opdracht.gestart + opdracht.uitgevoerd) and all(p in str(opdracht.gestart + opdracht.uitgevoerd)
                                                                       for p in _paths90[1:]),
      f"B090: Enter opens and Delete puts in the trash what is chosen ({_open90}, {opdracht.gestart + opdracht.uitgevoerd})")
toets("End")
toets("Menu", ms=100)
_menu90 = ([r.get("tekst", "") for r in los.property("platteRegels").toVariant()], root.property("open"))
roep(root, "sluitAlles")
wacht()
klopt(_menu90[1] == "menu" and _menu90[0][0] in ("Openen", "Open") and any("quarantaine" in x or "quarantine" in x for x in _menu90[0])
      and any(x in ("Naam wijzigen", "Rename") for x in _menu90[0]), f"B090: the menu key opens the menu of the icon ({_menu90})")
bb.requestActivate()
wacht()
opdracht.uitgevoerd.clear()
toets("F2")
toets("F2")   # (the question takes a moment to come: not two of them)
_f290 = list(opdracht.uitgevoerd)
klopt(len(_f290) == 1 and _f290[0][0] == ["bugos-files", "--rename", str(BUREAUBLAD / _set)],
      f"B090: F2 asks for another name, with the question of Files ({_f290})")
# The file has another name: the icon stays where it is and stays chosen.
_new90 = BUREAUBLAD / "Installer.exe"
(BUREAUBLAD / _set).rename(_new90)
_eind = _t.monotonic() + 3
while "Installer.exe" not in indeling() and _t.monotonic() < _eind:
    wacht(50)
opdracht.klaar.emit(_f290[0][1] if _f290 else "?", 0, json.dumps({"nieuw": [str(_new90)]}))
wacht(50)
klopt(indeling().get("Installer.exe") == [5, 1] and selectie() == ["Installer.exe"]
      and ringen() == ["Installer.exe", "pictogram:Installer.exe"],
      f"B090: after another name the icon stays in its place, and chosen ({indeling()}, {ringen()})")
meldingen.eigen.clear()
opdracht.klaar.emit(_f290[0][1] if _f290 else "?", 0, json.dumps({"nieuw": [], "kop": "a", "tekst": "b"}))
opdracht.klaar.emit(_f290[0][1] if _f290 else "?", 0, json.dumps({"nieuw": []}))   # Cancel
klopt([k[:2] for k in meldingen.eigen] == [("a", "b")], f"B090: a name that cannot be used is said ({meldingen.eigen})")
meldingen.eigen.clear()
_new90.rename(BUREAUBLAD / _set)
_eind = _t.monotonic() + 3
while _set not in indeling() and _t.monotonic() < _eind:
    wacht(50)
_weg90 = toets("Home")   # the file that was chosen is gone: the keyboard still works
QTest.mouseClick(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(*midden(0, 1)))
wacht(50)
klopt(_weg90 == [_fot] and selectie() == [_boo] and ringen() == [f"pictogram:{_boo}"] and toets("Up") == [_fot]
      and ringen()[:1] == [_fot],
      f"B090: a click shows no ring, and the arrows go on from there ({_weg90}, {selectie()}, {ringen()})")
klopt(laat_los(_set, 5, 1) in ("plek", "zelfde"), "B090: (back for the next tests)")
opdracht.uitgevoerd.clear()
opdracht.gestart.clear()
QTest.mouseClick(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(110, 500))
wacht(50)
# Settings > Accessibility > Animation effects off (kdeglobals AnimationDurationFactor=0, also Light mode): the shell's
# own fades and slides take no time; KWin does the same for its effects.
# The menus' and desktop's opening fade (LaagVenster.qml openAnim) as the probe.
_lijsten = [o for o in bb.findChildren(QObject) if "NumberAnimation" in o.metaObject().className()]
_normaal = [o.property("duration") for o in _lijsten]
kde_globaal.zet(factor=0.0)
wacht(20)
_uit = [o.property("duration") for o in _lijsten]
kde_globaal.zet(factor=1.0)
_qml_tekst = "\n".join(f.read_text(encoding="utf-8") for f in (ROOT / "system_files/usr/share/bugos/shell").glob("*.qml"))
_vast = [r for r in _qml_tekst.splitlines() if re.search(r"\bduration:\s*\d+\s*[;}]", r)]
klopt(_lijsten and all(d == 160 for d in _normaal) and all(d == 0 for d in _uit) and not _vast,
      f"Animation effects off: the menus' opening fade takes 0 ms, and no shell animation has a fixed length "
      f"({_normaal} -> {_uit}, fixed: {_vast[:3]})")
# Settings > Accessibility > Mouse, "Double-click to open" off (kdeglobals SingleClick): one click opens, as in Files.
opdracht.uitgevoerd.clear()
_setup = QPoint(*midden(*indeling()["Setup.exe"]))
QTest.mouseClick(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _setup)
wacht(50)
_dubbel_stand = list(opdracht.uitgevoerd)
kde_globaal.zet(enkel=True)
QTest.mouseClick(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _setup)
wacht(50)
_enkel_stand = list(opdracht.uitgevoerd)
opdracht.uitgevoerd.clear()
QTest.mouseDClick(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _setup)
wacht(50)
_enkel_dubbel = [o for o in opdracht.uitgevoerd if "Setup.exe" in " ".join(o[0])]
kde_globaal.zet(enkel=False)
klopt(not any("Setup.exe" in " ".join(o[0]) for o in _dubbel_stand)
      and any("Setup.exe" in " ".join(o[0]) for o in _enkel_stand) and len(_enkel_dubbel) == 1,
      f"desktop: one click only selects; with 'Double-click to open' off one click opens it, and a double click opens "
      f"it once ({_dubbel_stand}, {_enkel_stand}, {_enkel_dubbel})")
QTest.mouseClick(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(110, 500))
wacht(50)
QTest.mouseClick(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(*midden(*indeling()["Setup.exe"])))
_boods = midden(*indeling()["Boodschappen.txt"])
QTest.mouseClick(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, QPoint(*_boods))
wacht(50)
klopt(selectie() == ["Boodschappen.txt", "Setup.exe"], f"desktop: Ctrl+click adds an icon ({selectie()})")
# Drag one of the two selected icons a row down: both move a row down, keeping their places.
_voor = {n: indeling()[n] for n in ("Boodschappen.txt", "Setup.exe")}
_van = midden(*_voor["Setup.exe"])
_naar = (_van[0], _van[1] + 104)
QTest.mousePress(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(*_van))
for i in range(1, 11):
    QTest.mouseMove(bb, QPoint(_van[0], _van[1] + (_naar[1] - _van[1]) * i // 10))
    wacht(10)
_aantal = bb.findChild(QObject, "bureaubladSleepAantal")
klopt(_aantal is not None and _aantal.property("visible"), "desktop: dragging two icons shows the number on the icon")
QTest.mouseRelease(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(*_naar))
wacht(100)
_na = {n: indeling()[n] for n in ("Boodschappen.txt", "Setup.exe")}
klopt(all(_na[n] == [_voor[n][0], _voor[n][1] + 1] for n in _na) and plekken_bestand().get("Setup.exe") == _na["Setup.exe"],
      f"desktop: dragging one of several selected icons moves them all, and their places are saved ({_voor} -> {_na})")
# Right click on one of them: the menu for both (Open, Compress, Show in Files, Cut, Copy, Delete).
QTest.mouseClick(bb, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(*midden(*_na["Setup.exe"])))
wacht()
teksten = [r.get("tekst", "") for r in los.property("platteRegels").toVariant()]
klopt(teksten[0] in ("Openen", "Open") and teksten[-1] in ("Weggooien", "Delete") and len(teksten) == 7,
      f"desktop: right click on one of several selected icons: one menu for all of them ({teksten})")
opdracht.uitgevoerd.clear()


def _deletes() -> list:
    """The deletes that the shell started (not what it reads now and then, for the taskbar)."""
    return [x for x in opdracht.uitgevoerd if x[0][:2] in (["gio", "trash"], ["bugos-start-data", "--naar-prullenbak"])]


roep(los, "kies", len(teksten) - 1)
wacht()
_deleted, _delete_key = _deletes()[0] if _deletes() else ([], "")
klopt(_deleted[:2] == ["gio", "trash"] and sorted(_deleted[2:]) == [str(BUREAUBLAD / "Boodschappen.txt"), str(BUREAUBLAD / "Setup.exe")]
      and len(_deletes()) == 1,
      f"desktop: Delete moves every selected icon to the trash at once ({opdracht.uitgevoerd})")
# What could not be deleted or pinned is said once, with the reason; what worked says nothing (B205).
meldingen.eigen.clear()
opdracht.uitgevoerd.clear()
opdracht.klaar.emit(_delete_key, 0, "")
wacht()
klopt(not _deletes() and not meldingen.eigen, f"desktop: a delete that worked says nothing ({opdracht.uitgevoerd}, {meldingen.eigen})")
opdracht.klaar.emit(_delete_key, 1, "")
wacht()
_again, _again_key = _deletes()[0] if _deletes() else ([], "")
klopt(_again[:2] == ["bugos-start-data", "--naar-prullenbak"] and _again[2:] == _deleted[2:],
      f"desktop: what gio could not delete is tried with the code of Files, which knows why ({opdracht.uitgevoerd})")
opdracht.klaar.emit(_again_key, 1, json.dumps({"kop": "Could not delete", "tekst": "'film.mp4' did not work: the drive is full."}))
opdracht.klaar.emit(_again_key, 128, "")
opdracht.klaar.emit(_again_key, 0, "{}")
opdracht.klaar.emit("gegevens", 0, json.dumps(dict(GEGEVENS, kop="Could not pin to Start")))
opdracht.klaar.emit("gegevens", 0, json.dumps(GEGEVENS))
wacht()
klopt([m[:2] for m in meldingen.eigen] == [("Could not delete", "'film.mp4' did not work: the drive is full."), ("Could not delete", ""),
                                           ("Could not pin to Start", "")],
      f"desktop: a delete or a pin that did not work is said once ({meldingen.eigen})")
meldingen.eigen.clear()
QTest.mouseClick(bb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(110, 500))
wacht(50)

# Iets uit Bestanden hierheen slepen: kopiëren naar de bureaubladmap, en neerzetten waar je losliet.
opdracht.uitgevoerd.clear()
x, y = midden(4, 3)
uit = QMetaObject.invokeMethod(bb, "zetNeer", Qt.ConnectionType.DirectConnection, Q_RETURN_ARG("QVariant"),
                               Q_ARG("QVariant", ["/home/x/Downloads/reis.pdf"]), Q_ARG("QVariant", x),
                               Q_ARG("QVariant", y), Q_ARG("QVariant", False))
klopt(uit == "bureaublad" and opdracht.uitgevoerd == [(["bugos-start-data", "--naar-map", "kopieer", str(BUREAUBLAD),
                                                       "/home/x/Downloads/reis.pdf"], "bureaublad-neerzetten")],
      f"iets van buiten op het bureaublad loslaten: kopiëren naar de bureaubladmap ({opdracht.uitgevoerd})")
opdracht.klaar.emit("bureaublad-neerzetten", 0, json.dumps({"nieuw": [str(BUREAUBLAD / "reis.pdf")], "fouten": []}))
wacht(50)
klopt(plekken_bestand().get("reis.pdf") == [4, 3],
      f"... en het nieuwe bestand komt waar je het losliet ({plekken_bestand().get('reis.pdf')})")
# B089: the drive is full, the stick is gone: it went to the log only, and the desktop said nothing.
_quiet89 = list(meldingen.eigen)
meldingen.eigen.clear()
opdracht.klaar.emit("bureaublad-neerzetten", 1, json.dumps(
    {"nieuw": [], "fouten": [{"pad": "/stick/film.mp4", "reden": "x"}], "kop": "Could not copy",
     "tekst": "'film.mp4' did not work: the drive is full."}))
opdracht.klaar.emit("bureaublad-slepen", 1, "")   # the helper itself fell over
opdracht.klaar.emit("something-else", 1, "")
klopt(_quiet89 == [] and [k[:2] for k in meldingen.eigen] in (
    [("Could not copy", "'film.mp4' did not work: the drive is full."), (_k, _t)] for _k, _t in (
        ("Could not copy or move", "Something went wrong."),
        ("Kopiëren of verplaatsen lukte niet", "Er ging iets mis."))),
      f"B089: dropping on the desktop that does not work says so, once ({_quiet89}, {meldingen.eigen})")
meldingen.eigen.clear()
opdracht.uitgevoerd.clear()
x, y = midden(0, 0)
uit = QMetaObject.invokeMethod(bb, "zetNeer", Qt.ConnectionType.DirectConnection, Q_RETURN_ARG("QVariant"),
                               Q_ARG("QVariant", ["/home/x/Downloads/a.jpg"]), Q_ARG("QVariant", x),
                               Q_ARG("QVariant", y), Q_ARG("QVariant", True))
klopt(uit == "map" and opdracht.uitgevoerd and opdracht.uitgevoerd[0][0][2:4] == ["verplaats", str(BUREAUBLAD / "Foto's")],
      f"van buiten op een map loslaten, met Shift: verplaatsen in die map ({opdracht.uitgevoerd})")
uit = QMetaObject.invokeMethod(bb, "zetNeer", Qt.ConnectionType.DirectConnection, Q_RETURN_ARG("QVariant"),
                               Q_ARG("QVariant", [str(BUREAUBLAD / "Setup.exe")]), Q_ARG("QVariant", 700),
                               Q_ARG("QVariant", 300), Q_ARG("QVariant", False))
klopt(uit == "", "een bestand dat al op het bureaublad staat, wordt niet nog eens gekopieerd")

# Right click on the desktop > Sort by > Name puts everything in order again.
def desktop_menu(path: str = "") -> list[str]:
    roep(root, "bureaubladMenu", None, 300, 200, path)
    wacht()
    return [r.get("tekst") for r in los.property("platteRegels").toVariant()]


def pick(*names: str) -> bool:
    """Choose this row of the open menu: its Dutch or its English name."""
    rows = [r.get("tekst") for r in los.property("platteRegels").toVariant()]
    at = next((i for i, r in enumerate(rows) if r in names), -1)
    if at >= 0:
        roep(los, "kies", at)
        wacht(100)
    return at >= 0


regels = desktop_menu()
klopt(pick("Sorteren op", "Sort by") and los.isVisible() and pick("Naam", "Name") and not los.isVisible(),
      f"right click on the desktop: Sort by opens inside the menu, with Name in it ({regels})")
klopt(plekken_bestand() == {} and indeling().get("Setup.exe") == [0, 2],
      f"... dan staat alles weer op naam, van linksboven ({indeling()})")

# In the order of Files: folders first, then the names you see, capitals and accents no matter, 2 before 10 (B221).
_sorted = {"apple.txt": "", "Banana.txt": "", "zz.desktop": "[Desktop Entry]\nType=Application\nName=Calculator\nExec=true\n",
           "\u00e9cole.txt": "", "fiets.txt": "", "photo 2.txt": "", "photo 10.txt": "", "Zebra.txt": ""}
for _n, _content in _sorted.items():
    (BUREAUBLAD / _n).write_text(_content)
(BUREAUBLAD / "Work").mkdir()
_eind = _t.monotonic() + 3
while pictogrammen.property("count") < 12 and _t.monotonic() < _eind:
    wacht(50)
wacht(50)
_order = sorted(indeling(), key=lambda n: indeling()[n])
klopt(_order == ["Foto's", "Work", "apple.txt", "Banana.txt", "Boodschappen.txt", "zz.desktop", "\u00e9cole.txt", "fiets.txt",
                 "photo 2.txt", "photo 10.txt", "Setup.exe", "Zebra.txt"],
      f"desktop, sorted by name: the order of Files, by the names you see ({_order})")
for _n in _sorted:
    (BUREAUBLAD / _n).unlink()
(BUREAUBLAD / "Work").rmdir()
_eind = _t.monotonic() + 3
while pictogrammen.property("count") > 3 and _t.monotonic() < _eind:
    wacht(50)

# Sort by date and by size, View, and the files of the menu: New folder, New text file, Cut, Copy, Paste and Undo.
import os as _os  # noqa: E402
_now = _t.time()
for _n, _age, _size in (("Boodschappen.txt", 100, 10), ("Setup.exe", 50, 5000)):
    (BUREAUBLAD / _n).write_text("x" * _size)
    _os.utime(BUREAUBLAD / _n, (_now - _age, _now - _age))
desktop_files.look()
_sorted_by = []
for _by in (("Gewijzigd op", "Date modified"), ("Grootte", "Size"), ("Soort", "Type"), ("Naam", "Name")):
    desktop_menu()
    pick("Sorteren op", "Sort by")
    pick(*_by)
    _sorted_by.append(sorted(indeling(), key=lambda n: indeling()[n]))
klopt(_sorted_by == [["Foto's", "Setup.exe", "Boodschappen.txt"], ["Foto's", "Setup.exe", "Boodschappen.txt"],
                     ["Foto's", "Setup.exe", "Boodschappen.txt"], ["Foto's", "Boodschappen.txt", "Setup.exe"]],
      f"desktop: Sort by date, size, type and name, folders first ({_sorted_by})")
_cells = []
for _size in (("Grote pictogrammen", "Large icons"), ("Kleine pictogrammen", "Small icons"), ("Normale pictogrammen", "Medium icons")):
    desktop_menu()
    pick("Beeld", "View")
    pick(*_size)
    _cells.append(bb.property("iconSize"))
klopt(_cells == [72, 32, 48], f"desktop: View makes the icons large, small and medium ({_cells})")
for _shown in (False, True):
    desktop_menu()
    pick("Beeld", "View")
    pick("Pictogrammen tonen", "Show desktop icons")
    klopt(pictogrammen.property("visible") is _shown, f"desktop: View > Show desktop icons {'on' if _shown else 'off'}")

opdracht.uitgevoerd.clear()
klopt("Paste" not in (_rows := desktop_menu()) and "Plakken" not in _rows, "desktop: no Paste while the clipboard has no files")
pick("Nieuwe map", "New folder")
klopt((["bugos-files", "--new-folder", str(BUREAUBLAD)], "bureaublad-nieuw") in opdracht.uitgevoerd,
      f"desktop: New folder ({opdracht.uitgevoerd})")
(BUREAUBLAD / "Holiday plans").mkdir()
desktop_files.look()
opdracht.klaar.emit("bureaublad-nieuw", 0, json.dumps({"nieuw": [str(BUREAUBLAD / "Holiday plans")]}))
wacht(100)
_at = indeling().get("Holiday plans")
klopt(_at == [int((300 - bb.property("rand")) // bb.property("celB")), int((200 - bb.property("bovenRand")) // bb.property("celH"))],
      f"desktop: the new folder is where you clicked ({_at})")


def _undo() -> dict | None:
    opdracht.uitgevoerd.clear()
    desktop_menu()
    if not pick("Nieuw ongedaan maken", "Undo new", "Verplaatsen ongedaan maken", "Undo move", "Kopiëren ongedaan maken", "Undo copy",
                "Naam wijzigen ongedaan maken", "Undo rename", "Weggooien ongedaan maken", "Undo delete"):
        roep(los, "sluit")
        return None
    return next((json.loads(c[2]) for c, _k in opdracht.uitgevoerd if c[1:2] == ["--desktop-undo"]), None)


klopt((_u := _undo()) == {"made": str(BUREAUBLAD / "Holiday plans")} and _undo() is None, f"desktop: Undo new, once ({_u})")
(BUREAUBLAD / "Holiday plans").rmdir()
_exe = str(BUREAUBLAD / "Setup.exe")
desktop_menu(_exe)
pick("Knippen", "Cut")
_item = next(i for i in pictogrammen.childItems() if i.objectName() == "pictogram:Setup.exe")
klopt(file_clipboard.files == [_exe] and file_clipboard.cut and _item.property("cut") is True, "desktop: Cut puts the file on the clipboard and dims it")
opdracht.uitgevoerd.clear()
desktop_menu()
pick("Plakken", "Paste")
klopt(not any(c[1:2] == ["--naar-map"] for c, _k in opdracht.uitgevoerd), "desktop: a file cut here and pasted here stays where it is")
file_clipboard.put(["/home/x/a.txt"], True)
desktop_menu()
pick("Plakken", "Paste")
klopt((["bugos-start-data", "--naar-map", "verplaats", str(BUREAUBLAD), "/home/x/a.txt"], "bureaublad-neerzetten") in opdracht.uitgevoerd
      and file_clipboard.files == [], f"desktop: Paste moves what was cut, and it is off the clipboard then ({opdracht.uitgevoerd})")
_pairs = [["/home/x/a.txt", str(BUREAUBLAD / "a.txt")]]
opdracht.klaar.emit("bureaublad-neerzetten", 0, json.dumps({"nieuw": [], "move": True, "pairs": _pairs}))
wacht()
klopt((_u := _undo()) == {"move": True, "pairs": _pairs}, f"desktop: Undo move ({_u})")
meldingen.eigen.clear()
opdracht.klaar.emit("desktop-undone", 1, json.dumps({"kop": "Could not undo", "tekst": "The file is gone."}))
klopt([m[:2] for m in meldingen.eigen] == [("Could not undo", "The file is gone.")], f"desktop: an undo that does not work says so ({meldingen.eigen})")
meldingen.eigen.clear()
opdracht.gestart.clear()
desktop_menu(_exe)
pick("Eigenschappen", "Properties")
desktop_menu(str(BUREAUBLAD / "Boodschappen.txt"))
pick("Openen met…", "Open with…")
desktop_menu(str(BUREAUBLAD / "Boodschappen.txt"))
pick("Inpakken als zip", "Compress to zip")
desktop_menu(str(BUREAUBLAD / "Foto's"))
pick("Openen in Terminal", "Open in Terminal")
klopt(opdracht.gestart == [["bugos-files", "--eigenschappen", _exe], ["bugos-files", "--open-with", str(BUREAUBLAD / "Boodschappen.txt")],
                           ["bugos-uitpakken", "--inpakken", str(BUREAUBLAD / "Boodschappen.txt")],
                           ["bugos-terminal", "--map", str(BUREAUBLAD / "Foto's")]],
      f"desktop: Properties, Open with, Compress to zip and Open in Terminal ({opdracht.gestart})")
klopt("Alles uitpakken" in (_rows := desktop_menu(str(BUREAUBLAD / "x.zip"))) or "Extract all" in _rows, "desktop: a zip file has Extract all")
roep(los, "sluit")

# The keys of Windows: Win+A, Win+N.
for _key, _menu in ((schil.quickMenuKey, "snel"), (schil.notificationsKey, "meldingen")):
    _key.emit()
    wacht()
    _open = root.property("open")
    _key.emit()
    wacht()
    klopt(_open == _menu and root.property("open") == "", f"Win+{'A' if _menu == 'snel' else 'N'} opens and closes its menu ({_open})")

# Snap layouts: Win+Z or the pointer on a maximize button (the KWin script bugos_snaplayouts asks for the panel).
_snap = next(w for w in QGuiApplication.allWindows() if w.objectName() == "snapLayouts")
_screen = QGuiApplication.primaryScreen()


def _ask_snap(pointer: bool, x: int = 400, current: str = "") -> None:
    schil.snaps.clear()
    schil.plekken.clear()
    schil.snapLayoutsAsked.emit(json.dumps({"screen": _screen.name(), "x": x, "y": 60, "pointer": pointer, "current": current}))
    wacht()


_ask_snap(True)
klopt(_snap.isVisible() and _snap.property("soort") == "preview" and schil.plekken[-1] == (round(400 - _snap.width() / 2), 64)
      and _snap.width() <= _screen.size().width(), f"snap layouts: under the pointer, and the window keeps the keyboard ({schil.plekken})")


def _snap_part(name: str):
    todo = list(_snap.contentItem().childItems())
    while todo:
        it = todo.pop()
        if it.objectName() == name:
            return it
        todo.extend(it.childItems())
    return None


_parts = [_snap_part(f"snap-{n}") for n in ("left", "right", "top", "bottom", "top-left", "top-right", "bottom-left", "bottom-right")]
klopt(all(p is not None and p.width() >= 32 and p.height() >= 32 for p in _parts), "snap layouts: two halves twice and four quarters, big enough to click")
QTest.mouseClick(_snap, Qt.MouseButton.LeftButton, pos=_parts[5].mapToScene(QPointF(10, 10)).toPoint())
wacht()
klopt(schil.snaps == ["top-right"] and not _snap.isVisible(), f"snap layouts: a click answers with that part and closes the panel ({schil.snaps})")
_ask_snap(False, x=5000)
klopt(_snap.property("soort") == "menu" and schil.plekken[-1][0] == _screen.size().width() - _snap.width() - 8,
      f"snap layouts: with Win+Z the panel has the keyboard, and stays inside the screen ({schil.plekken})")
QTest.keyClick(_snap, Qt.Key.Key_Right)
QTest.keyClick(_snap, Qt.Key.Key_Return)
wacht()
_ask_snap(False)
QTest.keyClick(_snap, Qt.Key.Key_5)
wacht()
klopt(schil.snaps == ["top-left"] and not _snap.isVisible(), f"snap layouts: the number of a part chooses it ({schil.snaps})")
_ask_snap(False)
QTest.keyClick(_snap, Qt.Key.Key_Escape)
wacht()
klopt(schil.snaps == [""] and not _snap.isVisible(), f"snap layouts: Escape chooses nothing, and the script hears it ({schil.snaps})")
_ask_snap(True)
schil.snapLayoutsAsked.emit(json.dumps({"screen": "gone", "x": 1, "y": 1, "pointer": True}))
wacht()
klopt(schil.snaps == ["", ""] and not _snap.isVisible(), f"snap layouts: a screen that is not there: no panel, and an answer ({schil.snaps})")

# A launcher on the desktop shows its own name, not its file name (the live installer: "liveinst.desktop").
(BUREAUBLAD / "liveinst.desktop").write_text("[Desktop Entry]\nType=Application\nName=Install BugOS\nExec=bugos-install\n")
_eind = _t.monotonic() + 3
while pictogrammen.property("count") < 4 and _t.monotonic() < _eind:
    wacht(50)
# Repeater delegates are child items, not QObject children: look among the visual children.
_lanceer = next((i for i in pictogrammen.childItems() if i.objectName() == "pictogram:liveinst.desktop"), None)
klopt(_lanceer is not None and _lanceer.property("naam") == "Install BugOS",
      f"desktop: a launcher shows its name ({_lanceer.property('naam') if _lanceer is not None else None})")
(BUREAUBLAD / "liveinst.desktop").unlink()
_eind = _t.monotonic() + 3
while pictogrammen.property("count") > 3 and _t.monotonic() < _eind:
    wacht(50)
# B128: a character that turns the rest of a name around ('Invoice_<U+202E>fdp.exe' looked like 'Invoice_exe.pdf') is shown as a mark,
# like in Files.
_turned = BUREAUBLAD / "Invoice_\u200e\u200f\u061c\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069fdp.exe"
_turned.write_text("MZ")
_eind = _t.monotonic() + 3
while pictogrammen.property("count") < 4 and _t.monotonic() < _eind:
    wacht(50)
_named = next((i.property("naam") for i in pictogrammen.childItems() if i.objectName() == "pictogram:" + _turned.name), None)
klopt(_named == "Invoice_" + "\ufffd" * 12 + "fdp.exe",
      f"desktop: a character that turns a name around is shown as a mark ({ascii(_named)})")
_turned.unlink()
_eind = _t.monotonic() + 3
while pictogrammen.property("count") > 3 and _t.monotonic() < _eind:
    wacht(50)
# B679: a shortcut to a drive that does not answer, and one that leads nowhere, have the sign and the words of Files; the list itself is
# DesktopFiles (shell/test/desktopfiles_test.cpp). Such a folder stands where it stood and nothing can be dropped in it, and opening it
# says at once why that does not work.
from PySide6.QtGui import QAccessible  # noqa: E402
from PySide6.QtQml import QQmlExpression  # noqa: E402
for _n679, _to679 in (("Holiday", "nas/Holiday"), ("Report.odt", "../gone/Report.odt")):
    (BUREAUBLAD / _n679).symlink_to(_to679)
_eind = _t.monotonic() + 3
while pictogrammen.property("count") < 5 and _t.monotonic() < _eind:
    wacht(50)


def _item679(name: str) -> dict:
    """The icon of this file: its sign, how dark the drawing on that is, and what a screen reader says."""
    item = next(i for i in pictogrammen.childItems() if i.objectName() == f"pictogram:{name}")
    sign = next(i for i in item.childItems() if i.objectName() == "bureaubladTeken")
    middle, picture = sign.mapToScene(QPointF(sign.width() / 2, sign.height() / 2)).toPoint(), bb.grabWindow()
    drawing = next(i for i in sign.childItems() if i.metaObject().className().startswith("QQuickImage"))
    return {"sign": sign.isVisible(), "icon": QUrl(drawing.property("source")).toString().removeprefix("image://icon/"),
            "dark": min(picture.pixelColor(middle.x() + x, middle.y() + y).lightness() for x in range(-5, 6) for y in range(-5, 6)),
            "words": QAccessible.queryAccessibleInterface(item).text(QAccessible.Text.Description),
            "at": item.mapToScene(QPointF(item.width() / 2, 40)).toPoint(), "below": round(item.y() + item.height())}


_plain679 = {n: _item679(n) for n in ("Holiday", "Foto's", "Setup.exe")}
desktop_files.marks = {"Holiday": "silent", "Report.odt": "nowhere"}
desktop_files.look()
wacht(200)
_silent679, _nowhere679 = _item679("Holiday"), _item679("Report.odt")
_red679, _amber679 = (QQmlExpression(ctx, root, f"String(o.{c})").evaluate()[0] for c in ("fout", "letOp"))
if FOTO:
    bb.grabWindow().save(f"{FOTO}/bureaublad-tekens.png")
klopt(not any(i["sign"] or i["words"] for i in _plain679.values()), f"B679: an ordinary file or folder has no sign ({_plain679})")
klopt(_silent679["sign"] and _silent679["icon"] == f"dialog-close?fill={_red679[1:]}" and _silent679["dark"] < 60
      and _silent679["words"] == "Drive not responding",
      f"B679: a drive that does not answer: a red cross, and 'Drive not responding' ({_silent679})")
klopt(_nowhere679["sign"] and _nowhere679["icon"] == f"remove-link?fill={_amber679[1:]}" and _nowhere679["dark"] < 60
      and (ROOT / "system_files/usr/share/icons/BugOS/actions/22/remove-link.svg").is_file()
      and _nowhere679["words"] == f"Broken shortcut to {TMP / 'gone' / 'Report.odt'}", f"B679: a shortcut that leads nowhere: a broken link, and where to ({_nowhere679})")
_after679 = indeling()
klopt(_after679["Foto's"] == [0, 0] and _after679["Holiday"] == [0, 1] and laat_los("Report.odt", *_after679["Holiday"]) == "plek"
      and laat_los("Report.odt", 2, 2) == "plek", f"B679: it stands with the folders, and nothing goes in a folder on such a drive ({_after679})")
_silent679, _nowhere679 = _item679("Holiday"), _item679("Report.odt")
QTest.mouseMove(bb, _silent679["at"])
wacht(800)
_tip679 = (uitleg_v.isVisible(), uitleg_tekst.property("text"), schil.plekken[-1][1])
QTest.mouseMove(bb, _nowhere679["at"])
wacht(100)
_tips679 = [_tip679, (uitleg_v.isVisible(), uitleg_tekst.property("text"), schil.plekken[-1][1])]
QTest.mouseMove(bb, _plain679["Setup.exe"]["at"])
wacht(300)
klopt(_tips679 == [(True, i["words"], i["below"]) for i in (_silent679, _nowhere679)] and not uitleg_v.isVisible(),
      f"B679: point at it, and those words are below it ({_tips679})")
opdracht.uitgevoerd.clear()
meldingen.eigen.clear()
desktop_files.reads = 0
for _n679 in ("Holiday", "Report.odt", "Foto's"):
    roep(root, "openBestand", str(BUREAUBLAD / _n679))
wacht()
klopt([m[:2] for m in meldingen.eigen] == [("Could not open", "'Holiday' is on a drive that is not responding.")] and desktop_files.reads == 1
      and [o[0] for o in opdracht.uitgevoerd if "--open" in o[0]] == [["bugos-start-data", "--open", str(BUREAUBLAD / n)] for n in ("Report.odt", "Foto's")],
      f"B679: opening what is on that drive says so at once, and looks again; the helper opens the rest ({meldingen.eigen}, {opdracht.uitgevoerd})")
meldingen.eigen.clear()
opdracht.uitgevoerd.clear()
desktop_files.marks.clear()
for _n679 in ("Holiday", "Report.odt"):
    (BUREAUBLAD / _n679).unlink()
_eind = _t.monotonic() + 3
while pictogrammen.property("count") > 3 and _t.monotonic() < _eind:
    wacht(50)

roep(root, "bureaubladWissel")
klopt(schil.bureaublad_getoond == [True], "Show desktop (Win+D, right-click on the taskbar)")
# KWin leaves show-desktop mode by itself (a window activated from the taskbar, an app that opens) and does not always
# say so: the next 'Show desktop' must show the desktop again, not send 'off' a second time (it then did nothing).
schil.kwin_toont = False
roep(root, "bureaubladWissel")
klopt(schil.bureaublad_getoond == [True, True],
      f"Show desktop asks KWin for the real state, so a second 'Show desktop' works ({schil.bureaublad_getoond})")
_schil_cpp = (ROOT / "shell/src/schil.cpp").read_text()
klopt('QStringLiteral("showingDesktop")' in _schil_cpp and 'QStringLiteral("showingDesktopChanged")' in _schil_cpp
      and "bureaubladTonen(!nu)" in _schil_cpp,
      "bugos-shell reads KWin's showingDesktop and follows showingDesktopChanged")
# KWin takes the kind of a window of the shell from its name. While it shows the desktop it hides every window but a "desktop" and a
# "dock": with names of our own the wallpaper, the icons and the taskbar went too, and Win+D gave a black screen (B746).
klopt(all(re.search(rf'QLatin1String\("{kind}"\)\s*\?\s*QStringLiteral\("{name}"\)', _schil_cpp)
          for kind, name in (("achtergrond", "desktop"), ("paneel", "dock"))),
      "Show desktop: KWin knows the wallpaper as a desktop and the taskbar as a dock (B746)")
schil.bureaublad.emit(True)
wacht()
roep(root, "paneelMenu", None, 100)
wacht()
_regels = [r.get("tekst", "") for r in venster("losMenu").property("platteRegels").toVariant()]
klopt(any(t in _regels for t in ("Open vensters tonen", "Show open windows")),
      f"taskbar menu while the desktop shows: 'Show open windows' ({_regels})")
roep(venster("losMenu"), "sluit")
schil.bureaublad.emit(False)
wacht()
roep(root, "paneelMenu", None, 100)
wacht()
_regels = [r.get("tekst", "") for r in venster("losMenu").property("platteRegels").toVariant()]
klopt(any(t in _regels for t in ("Bureaublad tonen", "Show desktop")),
      f"taskbar menu: 'Show desktop' once KWin left that mode ({_regels})")
# The last entry opens Settings on the Taskbar page itself (not Appearance).
opdracht.uitgevoerd.clear()
roep(venster("losMenu"), "kies", len(_regels) - 1)
wacht()
klopt((["bugos-start-data", "--start", "instelling:taakbalk"], "") in opdracht.uitgevoerd,
      f"taskbar menu > Taskbar settings opens Settings > Taskbar ({opdracht.uitgevoerd})")
klopt(paneel is not None and paneel.findChild(QObject, "bureaubladTonen") is None,
      "taskbar: no Show desktop strip at the far right (it looked like a dead button)")
klopt(paneel is not None and paneel.findChild(QObject, "systeemvak") is not None, "de taakbalk van het hoofdscherm heeft het systeemvak")

# ===================================================================================================== fase 3 ===
# The notifications: no separate bell (the design's right side is the quick menu and the clock). Like Windows 11 the
# clock carries the number of new notifications and opens the notification centre above the calendar.
klok_knop = paneel.findChild(QObject, "klok")
meldingen.zet_geschiedenis([
    {"id": 21, "app": "Steam", "icoon": "steam", "kop": "Update klaar", "tekst": "", "knoppen": [{"sleutel": "open", "tekst": "Openen"}],
     "standaard": False, "dringend": False, "tijd": "09:12"},
    {"id": 20, "app": "BugOS", "icoon": "bugos-logo", "kop": "Firefox is klaar", "tekst": "", "knoppen": [],
     "standaard": False, "dringend": False, "tijd": "09:10"}], 2)
wacht()
_teller = paneel.findChild(QObject, "klokTeller")
klopt(paneel.findChild(QObject, "belKnop") is None and _teller is not None and _teller.property("visible")
      and "2" in klok_knop.property("naam"),
      f"the clock counts the new notifications (no bell on the bar) ({klok_knop.property('naam')})")
_twee = klok_knop.property("naam")
meldingen.zet_geschiedenis(meldingen.property("geschiedenis"), 1)
wacht()
klopt(_twee.endswith(", 2 new notifications") and klok_knop.property("naam").endswith(", 1 new notification"),
      f"the clock's name says one notification and two notifications ({klok_knop.property('naam')!r}, {_twee!r})")
meldingen.zet_geschiedenis(meldingen.property("geschiedenis"), 2)
wacht()
centrum = venster("meldingenCentrum")
QMetaObject.invokeMethod(klok_knop, "geklikt")
wacht(200)
klopt(centrum.isVisible() and kal_v.isVisible() and meldingen.property("ongelezen") == 0
      and not _teller.property("visible"),
      "a click on the clock opens the notification centre and the calendar; everything counts as seen")
klopt(centrum.property("marge") == kal_v.property("marge") + kal_v.height() + 12
      and centrum.width() == kal_v.width(),
      f"the notification centre sits above the calendar, as wide ({centrum.property('marge')}, {kal_v.property('marge')}, "
      f"{kal_v.height()})")
lijst = centrum.findChild(QObject, "centrumLijst")
klopt(lijst is not None and lijst.property("count") == 2, f"het meldingencentrum toont de bewaarde meldingen ({lijst.property('count') if lijst else None})")
if FOTO:
    centrum.grabWindow().save(f"{FOTO}/meldingencentrum.png")
meldingen.acties.clear()
eerste = lijst.property("contentItem").childItems()[0]
eerste.actie.emit("open")
wacht()
klopt(meldingen.acties == [(21, "open")] and len(meldingen.property("geschiedenis")) == 1,
      "een knop op een oude melding gaat naar de app, en de melding gaat uit het centrum")
opdracht.uitgevoerd.clear()
centrum.findChild(QObject, "nietStorenKnop").geklikt.emit()
wacht()
klopt((["bugos-start-data", "--zet", "niet_storen", "aan"], "snelzet") in opdracht.uitgevoerd, "niet storen aanzetten vanuit het centrum")
centrum.findChild(QObject, "allesWissen").geklikt.emit()
wacht()
klopt(len(meldingen.property("geschiedenis")) == 0, "Alles wissen")
# Grouped per app: the first of each app carries the app's name, and its X clears that app only.
meldingen.zet_geschiedenis([
    {"id": 31, "app": "Store", "icoon": "bugos-store", "kop": "Firefox is ready", "tekst": "", "knoppen": [],
     "standaard": False, "dringend": False, "tijd": "09:10"},
    {"id": 30, "app": "Files", "icoon": "bugos-files", "kop": "Copy finished", "tekst": "", "knoppen": [],
     "standaard": False, "dringend": False, "tijd": "08:15"},
    {"id": 29, "app": "Store", "icoon": "bugos-store", "kop": "2 updates installed", "tekst": "", "knoppen": [],
     "standaard": False, "dringend": False, "tijd": "08:41"}], 0)
wacht(100)
_items = [i for i in lijst.property("contentItem").childItems() if i.property("melding") is not None]
_items.sort(key=lambda i: i.property("y"))
_volgorde = [(i.property("melding").toVariant()["id"] if hasattr(i.property("melding"), "toVariant") else i.property("melding")["id"],
              i.property("groepKop")) for i in _items]
klopt(_volgorde == [(31, True), (29, False), (30, True)],
      f"notification centre: grouped per app, newest app first, the app's name above its first ({_volgorde})")
_items[0].groepDicht.emit()
wacht()
klopt([m["id"] for m in meldingen.property("geschiedenis")] == [30],
      f"notification centre: the X next to an app clears that app only ({meldingen.property('geschiedenis')})")
# You scrolled down: the list stays there when a notification comes or goes, and starts at the top the next time (B213).


def _one(n, app_=None):
    return {"id": n, "app": app_ or f"App {n}", "icoon": "", "kop": f"Message {n}", "tekst": "Text", "standaard": True,
            "dringend": False, "tijd": "09:10", "knoppen": []}


def _at_top():
    """The notification at the top of what you see, and how far from the top."""
    top = lijst.property("contentY")
    seen = [i for i in lijst.property("contentItem").childItems()
            if i.property("melding") is not None and i.isVisible() and i.y() + i.height() > top]
    first = min(seen, key=lambda i: i.y())
    m = first.property("melding")
    return (m.toVariant() if hasattr(m, "toVariant") else m)["id"], round(first.y() - top)


meldingen.zet_geschiedenis([_one(n) for n in range(140, 100, -1)], 0)
wacht(100)
lijst.setProperty("contentY", 900.0)
wacht(50)
_places = [_at_top()]
meldingen.zet_geschiedenis([_one(141)] + meldingen.property("geschiedenis"), 1)
wacht(50)
_places.append(_at_top())
meldingen.uitGeschiedenis(139)
wacht(50)
_places.append(_at_top())
meldingen.uitGeschiedenis(102)
wacht(50)
_places.append(_at_top())
klopt(_places[0][0] < 135 and len(set(_places)) == 1,
      f"notification centre: the list stays where you are when one comes or goes ({_places})")
_order = [n for n in range(141, 100, -1) if n not in (139, 102)]
klopt(lijst.property("count") == len(_order), f"notification centre: and it shows them all ({lijst.property('count')} of {len(_order)})")
meldingen.zet_geschiedenis([_one(142, "App 120")] + meldingen.property("geschiedenis"), 1)
wacht(50)
QMetaObject.invokeMethod(lijst, "positionViewAtBeginning")
for _ in range(20):              # on a busy computer the list puts its cards in their places a bit later
    wacht(50)
    _cards = sorted((i for i in lijst.property("contentItem").childItems() if i.property("melding") is not None and i.isVisible()),
                    key=lambda i: i.y())[:3]
    _cards = [((i.property("melding").toVariant() if hasattr(i.property("melding"), "toVariant") else i.property("melding"))["id"],
               i.property("groepKop")) for i in _cards]
    if _cards == [(142, True), (120, False), (141, True)]:
        break
klopt(_cards == [(142, True), (120, False), (141, True)],
      f"notification centre: a new one brings the others of its app along to the top ({_cards})")
lijst.setProperty("contentY", 900.0)
QMetaObject.invokeMethod(root, "sluitAlles")
wacht(50)
roep(root, "toon", "kalender", None)
wacht(100)
klopt(_at_top() == (142, 0), f"notification centre: opened again it starts at the newest ({_at_top()})")
# Without a mouse (B203): Tab goes through the notifications and on to the calendar, which is a window of its own; up and
# down choose a notification, Enter opens it, Delete clears it. A screen reader can press every button.
from PySide6.QtGui import QAccessible  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402


def acc_name(item):
    a = QAccessible.queryAccessibleInterface(item) if item is not None else None
    return a.text(QAccessible.Text.Name) if a else ""


def key_centre(key, times=1):
    """A key for the window with the keyboard: the notification centre or the calendar. What has the keyboard after it."""
    for _ in range(times):
        QTest.keyClick(app.focusWindow(), key)
        wacht(15)
    w = app.focusWindow()
    return acc_name(w.activeFocusItem()) if w is not None else "?"


def press(name):
    """What a screen reader does: press the button with this name (the highest one)."""
    found = []
    for i in _tree(centrum.contentItem()):
        a = QAccessible.queryAccessibleInterface(i)
        if a and i.isVisible() and a.role() in (QAccessible.Role.Button, QAccessible.Role.CheckBox) and acc_name(i) == name:
            found.append((i.mapToScene(QPointF(0, 0)).y(), len(found), a))
    if not found:
        return False
    act = min(found)[2].actionInterface()
    if act and act.actionNames():
        act.doAction(act.actionNames()[0])
    wacht(50)
    return True


def _tree(item):
    yield item
    for kind in item.childItems():
        yield from _tree(kind)


def _three():
    return [{"id": n, "app": a, "icoon": "", "kop": k, "tekst": "", "standaard": True, "dringend": False, "tijd": "09:10",
             "knoppen": [{"sleutel": "reply", "tekst": "Reply"}] if n == 41 else []}
            for n, a, k in ((41, "Mail", "Lunch?"), (42, "Mail", "Report"), (43, "Store", "Updates"))]


def _ids():
    return [m["id"] for m in meldingen.property("geschiedenis")]


meldingen.zet_geschiedenis(_three(), 0)
QMetaObject.invokeMethod(root, "sluitAlles")
roep(root, "toon", "kalender", None)
wacht(200)
_stops = [key_centre(Qt.Key.Key_Tab) for _ in range(9)]
klopt(_stops == ["Do not disturb", "Lunch?. ", "Clear this app's notifications", "Close", "Reply", "Clear all", "Previous month",
                 "Next month", "Do not disturb"],
      f"clock panel: Tab goes through the notifications, on to the calendar and round again ({_stops})")
_back = [key_centre(Qt.Key.Key_Backtab) for _ in range(4)]
klopt(_back == ["Next month", "Previous month", "Clear all", "Reply"], f"clock panel: and back with Shift+Tab ({_back})")
meldingen.acties.clear()
_walk = [key_centre(Qt.Key.Key_Down), key_centre(Qt.Key.Key_Down), key_centre(Qt.Key.Key_Up)]
key_centre(Qt.Key.Key_Return)
_left = _ids()
key_centre(Qt.Key.Key_Delete)
klopt(_walk == ["Report. ", "Updates. ", "Report. "] and meldingen.acties == [(42, "default")] and _left == [41, 43] and _ids() == [41],
      f"notification centre: up and down choose a notification, Enter opens it, Delete clears it "
      f"({_walk}, {meldingen.acties}, {_left}, {_ids()})")
meldingen.zet_geschiedenis(_three(), 0)
wacht(50)
_one_stop = [key_centre(k) for k in (Qt.Key.Key_Tab, Qt.Key.Key_Tab, Qt.Key.Key_Down, Qt.Key.Key_Backtab)]
klopt(_one_stop[-2:] == ["Report. ", "Do not disturb"],
      f"notification centre: only the notification you chose is on the way of Tab, also after the arrows ({_one_stop})")
meldingen.zet_geschiedenis(_three()[:1], 0)
wacht(50)
key_centre(Qt.Key.Key_Tab)
_then = key_centre(Qt.Key.Key_Delete)
klopt(_ids() == [] and key_centre(Qt.Key.Key_Tab) == "Do not disturb" and key_centre(Qt.Key.Key_Tab) == "Previous month",
      f"clock panel: with the last notification gone Tab goes from Do not disturb to the calendar ({_ids()}, {_then!r})")
meldingen.zet_geschiedenis(_three(), 0)
wacht(50)
opdracht.uitgevoerd.clear()
meldingen.acties.clear()
_pressed = [press("Do not disturb"), press("Reply")]
_after = [_ids()]
_pressed.append(press("Close"))
_after.append(_ids())
meldingen.zet_geschiedenis(_three(), 0)
wacht(50)
_pressed += [press("Report. ")]
_after.append(_ids())
_pressed.append(press("Clear this app's notifications"))
_after.append(_ids())
_pressed.append(press("Clear all"))
_after.append(_ids())
klopt(all(_pressed) and any("niet_storen" in a for a, _ in opdracht.uitgevoerd) and meldingen.acties == [(41, "reply"), (42, "default")]
      and _after == [[42, 43], [43], [41, 43], [43], []],
      f"clock panel: a screen reader can press every button ({_pressed}, {meldingen.acties}, {_after})")
QMetaObject.invokeMethod(root, "sluitAlles")
meldingen.zet_geschiedenis(_three(), 0)
roep(root, "toon", "meldingen", None)
wacht(200)
_alone = [key_centre(Qt.Key.Key_Tab) for _ in range(7)]
klopt(_alone[0] == "Do not disturb" and _alone[-2:] == ["Clear all", "Do not disturb"] and app.focusWindow() is not None and app.focusWindow().objectName() == "meldingenCentrum",
      f"notification centre without the calendar: Tab starts at the top again and stays in it ({_alone})")
meldingen.zet_geschiedenis([], 0)
QMetaObject.invokeMethod(root, "sluitAlles")

# De schermmelding bij de volumetoetsen (OSD)
osd_v = venster("osdVenster")
klopt(not osd_v.isVisible(), "de schermmelding is er niet vanzelf")
osd.toon("audio-volume-medium", "", 40)
wacht(100)
balk = osd_v.findChild(QObject, "osdBalk")
klopt(osd_v.isVisible() and balk.property("visible"), "volumetoets: de schermmelding met een balk")
if FOTO:
    osd_v.grabWindow().save(f"{FOTO}/osd.png")
osd.toon("audio-volume-muted", "Geluid uit", -1)
wacht(100)
klopt(osd_v.isVisible() and not balk.property("visible"), "geluid uit: alleen tekst")
# Every text the shell puts there (shell/src/osd.cpp) is there in full, in both languages: the end of "Slaapstand en
# vergrendelen staan even uit" says what it is about.
_osd_text = osd_v.findChild(QObject, "osdTekst")
_cut = []
for _text in sum(re.findall(r't\("([^"]+)",\s*"([^"]+)"\)', (ROOT / "shell/src/osd.cpp").read_text(encoding="utf-8")), ()):
    osd.toon("audio-volume-muted", _text, -1)
    wacht(5)
    if _osd_text.property("text") != _text or _osd_text.property("truncated") or _osd_text.property("implicitHeight") > osd_v.height():
        _cut.append(_text)
klopt(not _cut, f"the on-screen display shows its texts in full ({_cut})")
osd.toon("audio-volume-muted", "Geluid uit", -1)
wacht(2000)
klopt(not osd_v.isVisible(), "na een paar tellen gaat de schermmelding weg")
klopt(("osd", 104) in schil.lagen, f"de schermmelding staat onderaan, boven de taakbalk ({[l for l in schil.lagen if l[0] == 'osd']})")

# De bestanden voor de sessie
bureaublad = (ROOT / "system_files/usr/share/applications/bugos-shell.desktop").read_text()
klopt("Exec=/usr/bin/bugos-shell" in bureaublad and "org_kde_plasma_window_management" in bureaublad
      and "NoDisplay=true" in bureaublad, "bugos-shell.desktop: KWin geeft de schil de vensterlijst")
sessie = (ROOT / "system_files/usr/share/wayland-sessions/z-bugos-klassiek.desktop").read_text()
klopt("Exec=/usr/bin/bugos-sessie klassiek" in sessie, "fase 4: 'BugOS klassiek (Plasma)' staat op het inlogscherm als terugweg")
keuze = (ROOT / "system_files/usr/libexec/bugos-schil-of-plasma").read_text()
klopt("BUGOS_SCHIL" in keuze and 'exec "$SHELL_BIN"' in keuze and 'exec "$PLASMA_BIN"' in keuze,
      "de dienst van de schil kiest: bugos-shell (standaard), anders het klassieke Plasma")
dropin = (ROOT / "system_files/usr/lib/systemd/user/plasma-plasmashell.service.d/50-bugos-schil.conf").read_text()
klopt("ExecStart=\n" in dropin and "ExecStart=/usr/libexec/bugos-schil-of-plasma" in dropin,
      "plasma-plasmashell.service start de keuze in plaats van plasmashell")
# 2026-11 (gebruiker: "taakbalk cleaner, professioneler, instelbaar"): rechts één knop met de icoontjes van internet,
# geluid en batterij (het snelmenu); de grootte en de plek van Start en je apps zijn in te stellen.
root.setProperty("trayStatus", {"internet": "wifi", "wifi": True, "volume": 60, "stil": False, "batterij": 76, "laadt": True})
wacht(100)
snelk = paneel.findChild(QObject, "snelKnop")
klopt(snelk.property("internetIcoon") == "network-wireless" and snelk.property("geluidIcoon") == "audio-volume-medium"
      and snelk.property("batterijIcoon") == "battery-080-charging"
      and any(w in snelk.property("naam") for w in ("internet via wifi", "internet over Wi-Fi"))
      and any(w in snelk.property("naam") for w in ("batterij 76%", "battery 76%")),
      f"snelmenu-knop: wifi, geluid en batterij als icoontjes, en voor een schermlezer in woorden ({snelk.property('naam')})")
root.setProperty("trayStatus", {"internet": "geen", "wifi": False, "volume": 30, "stil": True, "batterij": None})
wacht(50)
klopt(snelk.property("internetIcoon") == "network-offline" and snelk.property("geluidIcoon") == "audio-volume-muted"
      and snelk.property("batterijIcoon") == "", "snelmenu-knop: geen internet, geluid uit, geen batterij (een pc)")
root.setProperty("trayStatus", {"internet": "kabel", "wifi": False, "volume": 30, "stil": False, "batterij": None})
wacht(50)
_thema = ROOT / "system_files/usr/share/icons/BugOS/status/scalable"
klopt(snelk.property("internetIcoon") == "bugos-internet" and (_thema / "bugos-internet.svg").exists(),
      f"tray: internet over a cable is the screen-with-cable icon of the BugOS icon theme ({snelk.property('internetIcoon')})")
root.setProperty("trayStatus", {"internet": "mobiel", "wifi": True, "volume": 30, "stil": False, "batterij": None})
wacht(50)
klopt(snelk.property("internetIcoon") == "network-mobile-100" and (_thema / "network-mobile-100.svg").exists()
      and any(w in snelk.property("naam") for w in ("mobiel internet", "mobile internet")),
      f"tray: internet over a SIM card or a phone has the icon of a mobile signal ({snelk.property('internetIcoon')}, {snelk.property('naam')})")
root.setProperty("trayStatus", {"internet": "kabel", "wifi": False, "volume": 30, "stil": False, "batterij": None})
wacht(50)
# A busy computer: bugos-start-data names what it could not read in time ('late'). The taskbar and the quick menu keep
# the state they had; they said "no internet" and the sound icon disappeared.
_bezig = {"internet": None, "wifi": None, "volume": None, "stil": None, "batterij": 41, "laadt": False,
          "late": ["internet", "wifi", "volume", "stil"]}
opdracht.klaar.emit("tray", 0, json.dumps(_bezig))
wacht(50)
klopt(snelk.property("internetIcoon") == "bugos-internet" and snelk.property("geluidIcoon") == "audio-volume-low"
      and snelk.property("batterijIcoon") == "battery-040",
      f"taskbar: what was not read in time keeps its icon ({snelk.property('internetIcoon')}, "
      f"{snelk.property('geluidIcoon')}, {snelk.property('batterijIcoon')})")
root.setProperty("snelStatus", dict(SNEL, bluetooth=True, volume=30))
opdracht.klaar.emit(f"snel:{waarde('snelZetKlaar')}", 0,
                    json.dumps(dict(SNEL, bluetooth=None, volume=None, stil=None, late=["bluetooth", "volume", "stil"])))
wacht(50)
klopt(waarde("snelStatus").get("bluetooth") is True and waarde("snelStatus").get("volume") == 30
      and snelk.property("geluidIcoon") == "audio-volume-low",
      f"quick menu: what was not read in time keeps its state ({waarde('snelStatus').get('bluetooth')}, "
      f"{waarde('snelStatus').get('volume')})")
# The first read of the quick menu after the start has no state to keep. What the taskbar already knows counts then, and
# what nobody read yet is left out: it is not "there is none". The sound icon went away as soon as you opened the menu.
root.setProperty("snelStatus", {})
opdracht.klaar.emit("tray", 0, json.dumps({"internet": "kabel", "wifi": False, "volume": 30, "stil": False,
                                           "batterij": 76, "laadt": False}))
opdracht.klaar.emit(f"snel:{waarde('snelZetKlaar')}", 0,
                    json.dumps(dict(SNEL, bluetooth=None, volume=None, stil=None, late=["bluetooth", "volume", "stil"])))
wacht(50)
klopt("bluetooth" not in waarde("snelStatus") and waarde("snelStatus").get("volume") == 30
      and snelk.property("geluidIcoon") == "audio-volume-low",
      f"quick menu: at the first read, what came too late is what the taskbar knows, or left out "
      f"({'bluetooth' in waarde('snelStatus')}, {waarde('snelStatus').get('volume')}, {snelk.property('geluidIcoon')!r})")
# One read of a kind at a time. In a virtual machine an answer took longer than the 20 seconds between two reads: a new
# read came on top every time, up to eight ran at once, and that made the computer slower still (B277).
def reads(option: str) -> int:
    return sum(a[:2] == ["bugos-start-data", option] for a, _key in opdracht.uitgevoerd)


_tray = json.dumps({"internet": "kabel", "wifi": False, "volume": 30, "stil": False, "batterij": None, "laadt": False})
opdracht.klaar.emit("tray", 0, _tray)
wacht(50)
_before = reads("--tray")
for _ in range(3):   # three times a volume key, half a second apart, and no answer yet
    osd.getoond.emit()
    wacht(480)
_waiting = reads("--tray") - _before
opdracht.klaar.emit("tray", 0, _tray)
wacht(50)
_after = reads("--tray") - _before
opdracht.klaar.emit("tray", 1, "")   # a read that failed is an answer as well
wacht(50)
klopt(_waiting == 1 and _after == 2 and reads("--tray") - _before == 2,
      f"taskbar: one read of the status at a time, and one more when a volume key came in between "
      f"({_waiting}, then {_after}, then {reads('--tray') - _before})")
# B615: on a very slow computer one read took longer than a minute, and then the next one still came on top of it: eleven
# at once in a virtual machine. Now it waits, however long it takes; a read that hangs is stopped, and that is an answer too.
from PySide6.QtQml import QQmlExpression  # noqa: E402

_before = reads("--tray")
for _ in range(3):
    osd.getoond.emit()
    wacht(480)
    QQmlExpression(ctx, root, "runningReads.tray.since = Date.now() - 90000").evaluate()
_waiting = reads("--tray") - _before
opdracht.klaar.emit("tray", 124, "")
wacht(50)
opdracht.klaar.emit("tray", 0, _tray)
klopt(_waiting == 1 and reads("--tray") - _before == 2 and opdracht.limited.get("tray", "").isdigit(),
      f"taskbar: also one read at a time when it takes longer than a minute, and it has a time limit "
      f"({_waiting}, then {reads('--tray') - _before}; {opdracht.limited})")
opdracht.snel_wacht = True
_before = reads("--snel")
for _ in range(3):   # the quick menu reads every 5 seconds while it is open
    QMetaObject.invokeMethod(root, "snelLezen")
    wacht(20)
_waiting = reads("--snel") - _before
opdracht.klaar.emit(f"snel:{waarde('snelZetKlaar')}", 0, json.dumps(SNEL))
opdracht.snel_wacht = False
QMetaObject.invokeMethod(root, "snelLezen")
wacht(50)
klopt(_waiting == 1 and reads("--snel") - _before == 2,
      f"quick menu: one read at a time as well, and the next one after the answer ({_waiting}, {reads('--snel') - _before})")
# B208: the notification service of the shell says whether Do not disturb is on, not the last time that the quick menu asked.
root.setProperty("snelStatus", {})
meldingen.set_do_not_disturb(True)
wacht(50)
_stil = paneel.findChild(QObject, "klokStil")
_switch = venster("meldingenCentrum").findChild(QObject, "nietStorenKnop")
klopt(_stil is not None and _stil.property("visible")
      and "image://icon/notifications-disabled?kleur=" in _stil.property("source").toString()
      and (_thema / "notifications.svg").exists() and (_thema / "notifications-disabled.svg").exists(),
      f"clock: Do not disturb shows the theme's struck-through bell, also before a menu was open "
      f"({_stil.property('source') if _stil else None})")
klopt(_switch.property("aan"), "notifications: the Do not disturb switch is on with it")
opdracht.uitgevoerd.clear()
_switch.geklikt.emit()
klopt([a for a, _k in opdracht.uitgevoerd] == [["bugos-start-data", "--zet", "niet_storen", "uit"]],
      f"notifications: a click on the switch turns it off ({opdracht.uitgevoerd})")
wacht(100)
root.setProperty("snelStatus", {"niet_storen": True})
root.setProperty("snelZetBezig", 0)
meldingen.set_do_not_disturb(False)
wacht(50)
klopt(not _stil.property("visible") and not _switch.property("aan"),
      "clock: Do not disturb has ended: the bell is gone, also when the quick menu still had it on")
root.setProperty("snelStatus", {})
wacht(50)
stijl = TMP / "config" / "bugos" / "taakbalkstijl"
stijl.write_text(json.dumps({"grootte": "klein", "uitlijning": "midden"}))
instellingen.veranderd.emit("taakbalkstijl")
wacht(400)
links = paneel.findChild(QObject, "links")
midden_x = (paneel.width() - links.property("width")) / 2
klopt(paneel.height() == 48 and abs(links.property("x") - midden_x) <= 1,
      f"taskbar: small (48 px) and Start with your apps in the middle ({paneel.height()}, x {links.property('x')} ~ {midden_x:.0f})")
stijl.write_text(json.dumps({"grootte": "groot", "uitlijning": "links"}))
instellingen.veranderd.emit("taakbalkstijl")
wacht(400)
klopt(paneel.height() == 64 and links.property("x") == 8, f"taskbar: large (64 px) and on the left again ({paneel.height()})")
klopt(start_v.property("soort") == "links" and ("links", 8) in schil.lagen,
      f"start menu: on the left above a left-aligned taskbar ({start_v.property('soort')})")
stijl.write_text("kapot{")
instellingen.veranderd.emit("taakbalkstijl")
wacht(400)
klopt(paneel.height() == 56 and abs(links.property("x") - (paneel.width() - links.property("width")) / 2) <= 1,
      "taskbar: a broken setting = the default (56 px, centred)")
klopt(start_v.property("soort") == "midden", "start menu: in the middle above the centred taskbar (the default)")


# Every taskbar choice of Settings > Appearance > Taskbar (December 2026, "floating + on hover may be an option, make
# options of them"): the style (fixed by default, floating, dock), the place, hiding, the background, the clock,
# search and the screens. bugos-shell sees each change at once.
from PySide6.QtCore import QEvent, QPointF  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402


schil_cpp_tekst = (ROOT / "shell/src/schil.cpp").read_text()


def taakbalk(**keuzes) -> None:
    stijl.write_text(json.dumps(keuzes))
    instellingen.veranderd.emit("taakbalkstijl")
    wacht(150)


def p_(naam):
    v = paneel.property(naam)
    return v.toVariant() if hasattr(v, "toVariant") else v


def laatste(lijst, venster="paneel"):
    gevonden = [x for x in lijst if x[0] == venster]
    return gevonden[-1] if gevonden else None


def muis_weg() -> None:
    """The pointer is somewhere else on the screen (offscreen the window sits under it at 0,0)."""
    QGuiApplication.sendEvent(paneel, QEvent(QEvent.Type.Leave))
    wacht(50)


def muis_naar_rand() -> None:
    """The pointer touches the edge of the screen: the thin strip of the (hidden) bar."""
    y = 0.5 if root.property("paneelBoven") else paneel.height() - 0.5
    for soort in (QEvent.Type.Enter, QEvent.Type.MouseMove):
        punt = QPointF(paneel.width() / 2, y)
        QGuiApplication.sendEvent(paneel, QMouseEvent(soort, punt, punt, paneel.mapToGlobal(punt),
                                                      Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                                      Qt.KeyboardModifier.NoModifier))
    wacht(50)


breed = paneel.width()
taakbalk()
klopt(waarde("taakbalkStijl") == {"stijl": "vast", "plek": "bottom", "grootte": "normaal", "uitlijning": "midden",
                                  "verbergen": "none", "namen": "icoon", "zoeken": "uit", "achtergrond": "translucent",
                                  "klok": "tijd-datum", "groeperen": "samen", "schermen": "elk", "tray": "corner"},
      f"taskbar: without a choice the bar is fixed at the bottom, never hides, no search on it ({waarde('taakbalkStijl')})")
klopt(paneel.height() == 56 and laatste(schil.ruimtes) == ("paneel", 56) and laatste(schil.invoeren) == ("paneel", [])
      and p_("vlakken") is not None and len(p_("vlakken")) == 1,
      f"fixed: one bar across the width, it reserves its height and takes the mouse everywhere "
      f"({paneel.height()}, {laatste(schil.ruimtes)}, {laatste(schil.invoeren)})")
klopt(abs(QColor(p_("balkKleur")).alphaF() - 0.85) < 0.01 and laatste(schil.vervaagd) == ("paneel", True, 1),
      f"fixed: glass by default (85 %, blur asked from KWin) ({QColor(p_('balkKleur')).alphaF():.2f})")

# A fullscreen game on this screen (Takenlijst.qml fullscreenActive, tested in test_taskbar): the bar's window goes
# away completely, and when the game is no longer the active window it comes back with its room and input region.
schil.ruimtes.clear()
schil.invoeren.clear()
klopt(meldingen.property("fullscreen") is False, "fullscreen: no fullscreen window, the notification service knows")
paneel.setProperty("volScherm", True)
wacht(50)
klopt(not paneel.isVisible(), "fullscreen: the taskbar's window goes away while a fullscreen game is active")
klopt(meldingen.property("fullscreen") is True,
      "fullscreen: the notification service is told (Quiet during games and movies holds popups back)")
paneel.setProperty("volScherm", False)
wacht(50)
klopt(meldingen.property("fullscreen") is False, "fullscreen: and told again when the game is no longer in front")
klopt(paneel.isVisible() and laatste(schil.ruimtes) == ("paneel", 56) and laatste(schil.invoeren) == ("paneel", []),
      f"fullscreen: and comes back, with its room and input region sent again "
      f"({paneel.isVisible()}, {laatste(schil.ruimtes)}, {laatste(schil.invoeren)})")
# The bar must never get stuck away ("na het verwijderen van een Windows-app kwam mijn taakbalk niet meer terug, ook
# niet met Start"). Start (the Windows key) always brings it back on its screen, also over a borderless game, and it
# goes again when Start closes and the game is still in front.
paneel.setProperty("volScherm", True)
wacht(50)
roep(root, "toon", "start", None)
wacht(50)
klopt(paneel.isVisible() and p_("weg") is False and root.property("open") == "start",
      f"fullscreen: the Windows key (Start) always shows the bar, also over a borderless game "
      f"({paneel.isVisible()}, weg {p_('weg')})")
roep(root, "sluitAlles")
wacht(50)
klopt(not paneel.isVisible(), "fullscreen: Start closed and the game still in front: the bar steps aside again")
# A window that is fullscreen to KWin goes the same way: the bar's window and its reserved room go away (keeping them
# under the game left Hearts of Iron IV, a Proton game, a white screen that took no clicks), and the Windows key
# still brings the bar back.
paneel.setProperty("volSchermStaat", True)
wacht(100)
klopt(not paneel.isVisible(),
      f"fullscreen (to KWin): the bar's window goes away too, with its reserved room ({paneel.isVisible()})")
roep(root, "toon", "start", None)
wacht(50)
klopt(paneel.isVisible() and p_("weg") is False, "fullscreen (to KWin): the Windows key brings it back")
roep(root, "sluitAlles")
paneel.setProperty("volSchermStaat", False)
paneel.setProperty("volScherm", False)
wacht(50)
klopt(paneel.isVisible() and p_("weg") is False and laatste(schil.invoeren) == ("paneel", []),
      f"fullscreen: the game gone, the bar is back as before ({paneel.isVisible()}, {laatste(schil.invoeren)})")

taakbalk(stijl="zwevend")
klopt(root.property("paneelMarge") == 8 and root.property("paneelRuimte") == 64 and paneel.height() == 72
      and laatste(schil.ruimtes) == ("paneel", 64),
      f"floating: 8 px off the edges; windows keep the bar and its margin free (64), the window has room for the "
      f"shadow ({paneel.height()}, {laatste(schil.ruimtes)})")
klopt(laatste(schil.invoeren) == ("paneel", [(8, 8, breed - 16, 56)]) and p_("straal") == 16,
      f"floating: only the rounded bar (radius 16) takes the mouse; next to it clicks go to the windows below "
      f"({laatste(schil.invoeren)})")
klopt(abs(QColor(p_("balkKleur")).alphaF() - 0.72) < 0.01 and laatste(schil.vervaagd) == ("paneel", True, 1),
      f"floating: glass at 72 % with blur ({QColor(p_('balkKleur')).alphaF():.2f})")
klopt(start_v.property("marge") == 8 and ("midden", 8) in schil.lagen,
      "floating: Start opens 8 px above the bar (the reserved room already holds the margin)")


def vangnet_vrij_rond_balk() -> tuple[bool, list]:
    """Open Start and look at the catch layer's input region: it must leave exactly the bar's pieces free (no piece
    covered, every other pixel of the screen covered). Returns (right, region)."""
    QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "start"), Q_ARG("QVariant", None))
    wacht()
    vrij = laatste_invoer("vangnet") or []
    root.setProperty("open", "")
    wacht()
    stukken = []
    for r in p_("vlakken"):
        x0, y0 = math.floor(r.x()), math.floor(_sh - paneel.height() + r.y())
        stukken.append((x0, y0, math.ceil(r.x() + r.width()) - x0, math.ceil(_sh - paneel.height() + r.y() + r.height()) - y0))

    def binnen(px, py, rects):
        return any(x <= px < x + w and y <= py < y + h for x, y, w, h in rects)
    # Sample the bottom 100 px of the screen (where the bar is) and a point high up.
    goed = binnen(_sb // 2, 10, vrij)
    for py in range(_sh - 100, _sh, 2):
        for px in range(0, _sb, 7):
            if binnen(px, py, stukken) == binnen(px, py, vrij):
                goed = False
    return goed, vrij


_goed, _vrij = vangnet_vrij_rond_balk()
klopt(_goed and (0, _sh - 8, _sb, 8) in _vrij and (0, _sh - 64, 8, 56) in _vrij,
      f"floating, Start open: the catch layer covers the bar's margin too, so a click there closes Start; only the "
      f"bar itself is left free ({_vrij})")
taakbalk(stijl="dock")
_goed, _vrij = vangnet_vrij_rond_balk()
klopt(_goed and len(_vrij) >= 4,
      f"dock, Start open: a click next to the dock or between its pieces closes Start; only the pieces are left free "
      f"({_vrij})")
_v = p_("vlakken")
klopt(len(_v) == 2 and abs(_v[0].x() + _v[0].width() / 2 - breed / 2) <= 1 and _v[0].width() < breed / 2
      and abs(_v[1].x() + _v[1].width() - (breed - 8)) <= 1 and len(laatste(schil.invoeren)[1]) == 2,
      f"dock: a centred piece as wide as Start and the apps, and the quick menu and clock in the corner; only those "
      f"take the mouse ({[(r.x(), r.width()) for r in _v]})")
taakbalk(stijl="dock", uitlijning="links")
wacht(300)
_v = p_("vlakken")
klopt(abs(_v[0].x() - 8) < 0.5, f"dock on the left: it starts a margin from the edge ({_v[0].x()})")
# Settings > Taskbar > Clock and quick menu: With your apps. One piece of the dock (Start, the apps, a line, the tray,
# the quick menu and the clock), centred as a whole; the quick menu and the calendar open above its end, not in the
# corner (layer kind "bij", left edge vanLinks).
taakbalk(stijl="dock", tray="with-apps")
wacht(300)
_v = p_("vlakken")
_eind = p_("trayEind")
klopt(len(_v) == 1 and abs(_v[0].x() + _v[0].width() / 2 - breed / 2) <= 1 and _v[0].width() < breed / 2
      and paneel.findChild(QObject, "trayLijn").property("visible") is True
      and abs(_v[0].x() + _v[0].width() - 6 - _eind) <= 1 and root.property("trayEind") == _eind
      and len(laatste(schil.invoeren)[1]) == 1,
      f"dock with the clock next to the apps: one centred piece that ends with the tray ({[(r.x(), r.width()) for r in _v]}, "
      f"{_eind})")
for _wat, _v_naam in (("snel", "snelVenster"), ("kalender", "kalenderVenster")):
    roep(root, "toon", _wat, None)
    wacht(50)
    _w = venster(_v_naam)
    klopt(_w.property("soort") == "bij" and _w.property("vanLinks") == max(8, _eind - _w.width()),
          f"dock with the clock next to the apps: {_wat} opens with its right edge at the end of the tray "
          f"({_w.property('soort')}, {_w.property('vanLinks')}, {_eind - _w.width()})")
    roep(root, "sluitAlles")
taakbalk(stijl="dock", tray="with-apps", uitlijning="links")
wacht(300)
_v = p_("vlakken")
klopt(len(_v) == 1 and abs(_v[0].x() - 8) < 0.5, f"dock on the left with the clock next to the apps: one piece from the "
      f"left margin ({_v[0].x()})")
taakbalk(stijl="vast", tray="with-apps")
wacht(300)
klopt(len(p_("vlakken")) == 1 and p_("trayEind") == -1 and root.property("trayMenuSoort") == "rechts"
      and paneel.findChild(QObject, "trayLijn").property("visible") is False,
      "a fixed bar ignores Clock and quick menu: the clock stays at the end, the menus in the corner")
# Moving a floating bar or a dock to the top re-anchors its window (schil.laag sets the zone to the window's height,
# shadow included: 80); the bar must send its real room (64) again after that, though nothing else changed.
for _stijl in ("zwevend", "dock"):
    taakbalk(stijl=_stijl)
    schil.volgorde.clear()
    taakbalk(stijl=_stijl, plek="top")
    _na = schil.volgorde[max((i for i, x in enumerate(schil.volgorde) if x == ("laag", "paneel-boven")),
                             default=len(schil.volgorde)):]
    klopt(len(_na) > 1 and _na[-1] == ("ruimte", "paneel", 64) and paneel.height() == 80,
          f"{_stijl} moved to the top: after the re-anchor the bar reserves its room again, 64, not its window "
          f"height {paneel.height()} ({schil.volgorde})")
klopt('venster->setProperty("bugosRuimte"' in schil_cpp_tekst and 'property("bugosRuimte")' in schil_cpp_tekst,
      "and bugos-shell's laag() keeps the room given by ruimte() when the bar moves to the other edge")

taakbalk(plek="top")
klopt(laatste(schil.lagen, "paneel-boven") is not None and start_v.property("soort") == "midden-boven"
      and snel_v.property("soort") == "rechts-boven" and kal_v.property("soort") == "rechts-boven"
      and venster("meldingenCentrum").property("soort") == "rechts-boven",
      f"top: the bar hangs from the top edge, and Start, the quick menu, the calendar and the notification centre open "
      f"below it ({start_v.property('soort')}, {snel_v.property('soort')})")
from PySide6.QtQml import QQmlExpression  # noqa: E402
klopt(QQmlExpression(engine.rootContext(), root, "naastPaneel(100, 800)").evaluate()[0] == 64
      and venster("losMenu").property("bovenRand") == 64 and venster("losMenu").property("onderRand") == 0
      and venster("osdVenster").property("marge") == 48,
      "top: tooltips, previews and menus open just below the bar; the volume OSD stays near the bottom")
klopt("W::AnchorTop" in schil_cpp_tekst and 'endsWith(QLatin1String("-boven"))' in schil_cpp_tekst,
      "top: bugos-shell anchors the bar and its menus to the top edge")

taakbalk(stijl="vast", achtergrond="opaque")
klopt(QColor(p_("balkKleur")).alphaF() == 1 and laatste(schil.vervaagd) == ("paneel", False, 1),
      f"solid: the bar is opaque and asks no blur ({QColor(p_('balkKleur')).alphaF()})")

taakbalk(klok="tijd")
_tijd, _datum = paneel.findChild(QObject, "klokTijd"), paneel.findChild(QObject, "klokDatum")
klopt(_tijd.property("text").count(":") == 1 and not _datum.property("visible"),
      f"clock: time only ({_tijd.property('text')})")
taakbalk(klok="seconden")
wacht(50)
klopt(_tijd.property("text").count(":") == 2 and _datum.property("visible"),
      f"clock: with seconds, and the date ({_tijd.property('text')} {_datum.property('text')})")
taakbalk()
klopt(_tijd.property("text").count(":") == 1 and _datum.property("visible"), "clock: time and date (the default)")

_vak, _zk = paneel.findChild(QObject, "zoekVak"), paneel.findChild(QObject, "zoekKnop")
klopt(not _vak.property("visible") and not _zk.property("visible"),
      "search: nothing on the bar by default (Start searches as you type)")
taakbalk(zoeken="vak")
klopt(_vak.property("visible") and not _zk.property("visible") and _vak.property("width") == 150,
      "search: a search box (150 px) after Start")
QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "start"), Q_ARG("QVariant", None))
wacht()
klopt(start_v.isVisible(), "search: clicking it opens Start, ready to type")
root.setProperty("open", "")
taakbalk(zoeken="knop")
klopt(_zk.property("visible") and not _vak.property("visible"), "search: or just a button")

# Hide automatically, Always: the owner's "on hover". No room reserved, gone 600 ms after the pointer left, back as soon
# as it touches the edge of the screen, and never away while one of its menus is open.
taakbalk(verbergen="autohide")
muis_weg()
klopt(laatste(schil.ruimtes) == ("paneel", 0) and start_v.property("marge") == 8 + 56,
      f"auto-hide: windows may go under the bar (no room reserved); Start keeps the bar's room itself "
      f"({laatste(schil.ruimtes)}, {start_v.property('marge')})")
wacht(300)
klopt(not p_("weg"), "auto-hide: it does not go at once")
wacht(600)
klopt(p_("weg") and laatste(schil.invoeren) == ("paneel", [(0, 54, breed, 2)]),
      f"auto-hide: about 600 ms after the pointer left it slid away; only a 2 px strip at the edge takes the mouse "
      f"({laatste(schil.invoeren)})")
muis_naar_rand()
wacht(100)
klopt(not p_("weg") and len(laatste(schil.invoeren)[1]) == 2,
      f"auto-hide: the pointer at the edge of the screen brings it back ({laatste(schil.invoeren)})")
wacht(900)
klopt(not p_("weg"), "auto-hide: it stays while the pointer is on it")
muis_weg()
QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "snel"), Q_ARG("QVariant", None))
wacht(900)
klopt(not p_("weg") and snel_v.isVisible(), "auto-hide: it stays while its quick menu is open")
root.setProperty("open", "")
wacht(900)
klopt(p_("weg"), "auto-hide: and goes once the menu closed")
schil.startmenu.emit()
wacht(100)
klopt(not p_("weg") and start_v.isVisible(), "auto-hide: the Windows key brings it back with Start")
root.setProperty("open", "")
# The Windows key opens Start on the main screen (a QScreen); the Start button on the bar of that screen must see it is
# open and close it (its own screen is another wrapper of the same screen: compared by name).
schil.startmenu.emit()
wacht(100)
_sk = paneel.findChild(QObject, "startKnop")
_open_eerst = _sk.property("actief")
QMetaObject.invokeMethod(_sk, "geklikt")
wacht(100)
klopt(_open_eerst and not start_v.isVisible() and root.property("open") == "",
      f"Start opened with the Windows key: the Start button shows it open, and a click on it closes it ({_open_eerst})")
taakbalk(verbergen="dodgewindows")
muis_weg()
wacht(900)
klopt(not p_("weg") and laatste(schil.ruimtes) == ("paneel", 0),
      "smart hiding: no window covers the bar (no task list here), so it stays; it reserves no room")
taakbalk(verbergen="autohide", plek="top")
muis_weg()
wacht(900)
klopt(p_("weg") and laatste(schil.invoeren) == ("paneel", [(0, 0, breed, 2)]),
      f"auto-hide at the top: the strip is at the top edge ({laatste(schil.invoeren)})")
muis_naar_rand()
klopt(not p_("weg"), "auto-hide at the top: touching the top edge brings it back")
taakbalk(schermen="hoofd")
klopt(root.property("aantalPanelen") == 1, "several screens: a bar only on the main screen can be chosen")
taakbalk()
muis_weg()
klopt(not p_("weg") and paneel.height() == 56 and laatste(schil.ruimtes) == ("paneel", 56)
      and start_v.property("soort") == "midden",
      "and back to the defaults: fixed at the bottom, always there")

# The sizes of the design (Bureaublad step 6) on a 56 px bar: Start 44 x 44 with a 30 px ladybug, the quick menu and
# the clock 40 high, the quick menu 12 px inside on each side, 4 px between the buttons on the right, radius 11.
_start, _snel, _klok = (paneel.findChild(QObject, n) for n in ("startKnop", "snelKnop", "klok"))
_rechts = paneel.findChild(QObject, "rechts")
klopt(_start.property("width") == 44 and _start.property("height") == 44 and p_("logo") == 30
      and _snel.property("height") == 40 and _klok.property("height") == 40
      and _start.property("straal") == 11 and _snel.property("straal") == 11 and _rechts.property("spacing") == 4
      and p_("taakHoogte") == 50,
      f"sizes as in the design: Start {_start.property('width')}x{_start.property('height')}, logo {p_('logo')}, "
      f"quick menu and clock {_snel.property('height')}/{_klok.property('height')} high, app buttons {p_('taakHoogte')}")
klopt(abs(_snel.property("breedte") - (_snel.property("width"))) < 0.5
      and "icoontjes.implicitWidth + 24" in (SHELL / "Paneel.qml").read_text(),
      "the quick menu button keeps 12 px on each side of its icons")
# The clock: the time in medium weight over a short date in the second text colour ("wo 9 dec." / "Wed 9 Dec").
from PySide6.QtCore import QLocale  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
_tijd, _datum = paneel.findChild(QObject, "klokTijd"), paneel.findChild(QObject, "klokDatum")
_kleur = lambda naam: QColor(QQmlExpression(engine.rootContext(), root, "o." + naam).evaluate()[0])  # noqa: E731
klopt(_tijd.property("font").weight() == QFont.Weight.Medium and _datum.property("font").weight() < QFont.Weight.Medium
      and QColor(_datum.property("color")) == _kleur("tekst2") and QColor(_tijd.property("color")) == _kleur("tekst"),
      f"clock: the time in medium weight, the date grey ({_datum.property('text')})")
_klok_ctx = engine.contextForObject(_klok)
QLocale.setDefault(QLocale("nl_NL"))
_nl = QQmlExpression(_klok_ctx, _klok, "korteDatum(new Date(2026, 11, 9))").evaluate()[0]
_nl_mei = QQmlExpression(_klok_ctx, _klok, "korteDatum(new Date(2026, 4, 9))").evaluate()[0]
QLocale.setDefault(QLocale("en_GB"))
_en = QQmlExpression(_klok_ctx, _klok, "korteDatum(new Date(2026, 11, 9))").evaluate()[0]
QLocale.setDefault(QLocale.c())
klopt(_nl == "wo 9 dec." and _nl_mei == "za 9 mei" and _en == "Wed 9 Dec",
      f"clock: a short date in the language of the system ({_nl!r}, {_nl_mei!r}, {_en!r})")
# In US English the month comes first, in the short date and in the whole date when you point at the clock (B226).
_dates = {}
for _taal in ("en_US", "en_GB", "nl_NL", "sv_SE", "hu_HU"):
    QLocale.setDefault(QLocale(_taal))
    _dates[_taal] = [QQmlExpression(_klok_ctx, _klok, f"{f}(new Date(2026, 11, 9))").evaluate()[0] for f in ("korteDatum", "longDate")]
QLocale.setDefault(QLocale.c())
_dates["en_GB"][1] = _dates["en_GB"][1].replace(",", "")   # with or without a comma, by the version of Qt
klopt(_dates == {"en_US": ["Wed Dec 9", "Wednesday, December 9, 2026"], "en_GB": ["Wed 9 Dec", "Wednesday 9 December 2026"],
                 "nl_NL": ["wo 9 dec.", "woensdag 9 december 2026"], "sv_SE": ["ons 9 dec.", "onsdag 9 december 2026"],
                 "hu_HU": ["Sze dec. 9", "2026. december 9., szerda"]},
      f"clock: the day and the month in the order of the region ({_dates})")
# Settings > Formats: 14:05 or 2:05 PM "like the clock on the taskbar". The time follows the time format of the system.
_uur = {}
for _taal in ("nl_NL", "en_US"):
    QLocale.setDefault(QLocale(_taal))
    _uur[_taal] = [QQmlExpression(_klok_ctx, _klok, f"tijdTekst(new Date(2026, 11, 9, 14, 5, 7), {s})").evaluate()[0]
                   for s in ("false", "true")]
QLocale.setDefault(QLocale.c())
klopt(_uur["nl_NL"] == ["14:05", "14:05:07"] and _uur["en_US"][0].startswith("2:05") and "PM" in _uur["en_US"][0]
      and _uur["en_US"][1].startswith("2:05:07") and "PM" in _uur["en_US"][1],
      f"clock: 24 or 12 hours as the time format of the system says, with or without seconds ({_uur})")

# Screens: a new array with the same screens (a screen changed its resolution or scale, a game changed the mode) keeps
# every bar and desktop, with their state; another taskbar setting does not remake the bars either.
paneel.setProperty("merkTest", 7)
QQmlExpression(engine.rootContext(), root, "volgSchermen(schermenNu.slice())").evaluate()
wacht()
klopt(venster("paneel") is not None and venster("paneel").property("merkTest") == 7
      and root.property("aantalPanelen") == len(app.screens()),
      "screens: the same screens in a new list (a resolution change) keep the taskbar as it is")
taakbalk(klok="tijd")
klopt(venster("paneel").property("merkTest") == 7, "screens: changing the clock does not remake the taskbar")
taakbalk()
klopt("onSchermenNuChanged: volgSchermen(schermenNu)" in (SHELL / "Shell.qml").read_text(),
      "screens: the list of screens only changes when other screens come or go")

# Start below Pinned (2026-12): Settings > Appearance > Taskbar keeps in ~/.config/bugos/start-menu what Start shows
# below Pinned (Recently used, the default; All apps; or nothing) and how All apps looks (list or grid); the shell sees
# it at once.
def _var(x):
    return x.toVariant() if hasattr(x, "toVariant") else x


klopt(startmenu.property("belowPinned") == "recent" and startmenu.property("allAppsView") == "list"
      and root.property("recentAppsMax") == 15,
      "start menu: Recently used below Pinned by default (up to 15 apps; All apps as a list)")
_sm_stijl = TMP / "config" / "bugos" / "start-menu"
_recent_bestand = TMP / "config" / "bugos" / "start-recent-apps"
_sm_stijl.write_text(json.dumps({"below_pinned": "all", "all_apps_view": "list"}))
instellingen.veranderd.emit("start-menu")
wacht()
klopt(startmenu.property("belowPinned") == "all" and _var(root.property("recentApps")) == [],
      "start menu: a saved All apps stays All apps (and no list of used apps is kept)")
root.setProperty("open", "start")
wacht()
_lijst = startmenu.findChild(QObject, "begin")
klopt(_lijst is not None and _lijst.property("count") == 1 and _lijst.property("visible"),
      f"start menu: All apps below Pinned reuses the data of bugos-start-data (no second scan) "
      f"({_lijst.property('count') if _lijst else None} app)")
# Right-click on Firefox in All apps: the same menu as everywhere in Start (pin to Start or taskbar, uninstall).
_rij = next((c for c in _lijst.property("contentItem").childItems() if isinstance(c.property("huidig"), bool)), None)
if _rij is not None:
    from PySide6.QtCore import QPointF  # noqa: PLC0415
    from PySide6.QtTest import QTest  # noqa: PLC0415
    _p = _rij.mapToScene(QPointF(_rij.width() / 2, _rij.height() / 2)).toPoint()
    opdracht.uitgevoerd.clear()
    QTest.mouseClick(start_v, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, _p)
    wacht()
_soorten = [r["soort"] for r in _var(startmenu.property("appMenuRegels"))]
klopt(_rij is not None and startmenu.findChild(QObject, "appMenu").property("visible") is True
      and {"start", "taakbalk", "verwijder"} <= set(_soorten) and not opdracht.uitgevoerd,
      f"start menu: right-click on an app in All apps offers Pin to Start, Pin to taskbar and Uninstall ({_soorten})")
_verwijder = _soorten.index("verwijder") if "verwijder" in _soorten else -1
QMetaObject.invokeMethod(startmenu, "kiesAppMenu", Q_ARG("QVariant", _verwijder))
wacht()
klopt((["bugos-start-data", "--verwijder", "org.mozilla.firefox"], "") in opdracht.uitgevoerd,
      f"start menu: Uninstall from All apps opens the Store on that app ({opdracht.uitgevoerd})")
_sm_stijl.write_text(json.dumps({"below_pinned": "recent", "all_apps_view": "grid"}))
instellingen.veranderd.emit("start-menu")
wacht()
klopt(startmenu.property("belowPinned") == "recent" and startmenu.property("allAppsView") == "grid",
      "start menu: a new choice in Settings reaches Start at once (Recently used, grid)")
root.setProperty("open", "start")
wacht()
_ff = "/usr/share/applications/org.mozilla.firefox.desktop"
startmenu.start.emit(_ff)
root.setProperty("open", "start")
wacht()
startmenu.start.emit("instelling:wifi")
wacht()
_bewaard = json.loads(_recent_bestand.read_text()) if _recent_bestand.exists() else None
klopt(_bewaard == [_ff] and _var(root.property("recentApps")) == [_ff]
      and _var(startmenu.property("belowRows")) == [],
      f"Recently used: an app opened from Start is kept (a Settings page does not count), and one that is pinned is not "
      f"shown a second time under Pinned ({_bewaard})")
_learned = json.loads((TMP / "config" / "bugos" / "start-learned").read_text())
klopt(_learned["used"].get(_ff, 0) >= 1 and all(k.endswith(".desktop") for k in _learned["used"]),
      f"search in Start learns which apps you use ({_learned})")
startmenu.picked.emit("mail", "/usr/share/applications/app1.desktop")
wacht()
klopt(_var(startmenu.property("learned"))["picks"] == {"mail": "/usr/share/applications/app1.desktop"},
      "search in Start: what you opened after typing something is remembered")
# Not only Start: the taskbar tells the shell when you start a pinned app or a window of an app opens (Takenlijst.qml,
# appOpened -> rememberLauncher). Only real apps that Start lists count: not a window without a .desktop file Start
# knows (a dialog, a helper, a NoDisplay app), not a Settings page.
_paneel_qml = (SHELL / "Paneel.qml").read_text()
klopt("item.appOpened.connect(launcher => paneel.r.rememberLauncher(launcher))" in _paneel_qml,
      "Recently used: the taskbar's apps and new windows reach the shell (Paneel.qml connects appOpened)")
_extra = [dict(GEGEVENS["apps"][0], id=f"app{i}.desktop", pad=f"/usr/share/applications/app{i}.desktop",
               naam=f"App {i}", verwijder="") for i in range(20)]
_instelling = {"id": "instelling-wifi.desktop", "pad": "instelling:wifi", "naam": "Wi-Fi", "soort": "instelling"}
root.setProperty("gegevens", dict(GEGEVENS, apps=GEGEVENS["apps"] + _extra + [_instelling]))
wacht()


def _onthoud(launcher):
    QMetaObject.invokeMethod(root, "rememberLauncher", Q_ARG("QVariant", launcher))


for _l in ("applications:app3.desktop", "applications:bugos-quarantaine.desktop", "applications:instelling-wifi.desktop",
           "file:///tmp/x.desktop", ""):
    _onthoud(_l)
wacht()
klopt(_var(root.property("recentApps")) == ["/usr/share/applications/app3.desktop", _ff]
      and json.loads(_recent_bestand.read_text()) == _var(root.property("recentApps")),
      f"Recently used: an app used from the taskbar comes first; a window that is no app Start lists, or a Settings "
      f"page, does not count ({_var(root.property('recentApps'))})")
for _i in range(20):
    _onthoud(f"applications:app{_i}.desktop")
_onthoud("applications:app5.desktop")
wacht()
_lijst15 = _var(root.property("recentApps"))
_verwacht15 = ["/usr/share/applications/app5.desktop"] + [f"/usr/share/applications/app{i}.desktop"
                                                          for i in range(19, 5, -1)]
klopt(_lijst15 == _verwacht15 and json.loads(_recent_bestand.read_text()) == _verwacht15
      and [len(r["apps"]) for r in _var(startmenu.property("belowRows"))] == [6, 6],
      f"Recently used: at most 15 apps are kept, newest first, each once ({len(_lijst15)}), and two full rows of them shown")
# "Remember the files you opened" off (Settings > Privacy; bugos-start-data: onthoud_recent): the list is cleared at
# once and nothing is recorded until it is on again.
root.setProperty("gegevens", dict(GEGEVENS, apps=GEGEVENS["apps"] + _extra, onthoud_recent=False))
wacht()
_onthoud("applications:app1.desktop")
startmenu.start.emit(_ff)
root.setProperty("open", "")
wacht()
klopt(_var(root.property("recentApps")) == [] and _recent_bestand.read_text() == "[]"
      and (TMP / "config" / "bugos" / "start-learned").read_text() == "{}",
      "Recently used while 'Remember the files you opened' is off: the list is cleared and nothing is recorded")
root.setProperty("gegevens", GEGEVENS)
wacht()
startmenu.start.emit(_ff)
root.setProperty("open", "")
wacht()
klopt(_var(root.property("recentApps")) == [_ff], "remembering on again: Recently used records apps again")
# The switch in Settings > Privacy reaches the shell at once: Settings writes ~/.config/bugos/remember-recent, and the
# shell reads the start menu data again (onthoud_recent), without waiting for Start to open.
opdracht.gegevens = dict(GEGEVENS, apps=GEGEVENS["apps"] + _extra, onthoud_recent=False)
opdracht.uitgevoerd.clear()
instellingen.veranderd.emit("remember-recent")
wacht()
_onthoud("applications:app1.desktop")
wacht()
klopt(any(sleutel == "gegevens" for _a, sleutel in opdracht.uitgevoerd) and root.property("open") == ""
      and root.property("rememberRecent") is False and _var(root.property("recentApps")) == []
      and _recent_bestand.read_text() == "[]",
      "Privacy switch turned off in Settings: the shell reads it again at once, clears Recently used and records "
      "nothing more, with Start closed")
opdracht.gegevens = None
instellingen.veranderd.emit("remember-recent")
wacht()
startmenu.start.emit(_ff)
root.setProperty("open", "")
wacht()
klopt(root.property("rememberRecent") is True and _var(root.property("recentApps")) == [_ff],
      "and turned on again: recording starts again")
# Any route counts ("onlangs gebruikte apps list werkt niet goed", Chrome and Steam were missing): bugos-shell sees
# every app start as a new systemd unit (AppStarts): Flatpak's own scope for Chrome and Steam, Files, a .desktop file.
_chrome = dict(GEGEVENS["apps"][0], id="com.google.Chrome.desktop", naam="Google Chrome", verwijder="com.google.Chrome",
               pad="/var/lib/flatpak/exports/share/applications/com.google.Chrome.desktop")
_steam = dict(GEGEVENS["apps"][0], id="com.valvesoftware.Steam.desktop", naam="Steam", verwijder="com.valvesoftware.Steam",
              pad="/var/lib/flatpak/exports/share/applications/com.valvesoftware.Steam.desktop")
_alle = dict(GEGEVENS, apps=GEGEVENS["apps"] + _extra + [_chrome, _steam])
opdracht.gegevens = _alle
root.setProperty("gegevens", _alle)
wacht()
app_starts.started.emit("com.google.Chrome.desktop")
app_starts.started.emit("com.valvesoftware.Steam.desktop")
app_starts.started.emit("org.example.NotInStart.desktop")
wacht()
klopt(_var(root.property("recentApps")) == [_steam["pad"], _chrome["pad"], _ff]
      and json.loads(_recent_bestand.read_text()) == [_steam["pad"], _chrome["pad"], _ff],
      f"Recently used: Flatpak apps started outside Start (Steam, Chrome) come first, saved at once; an app Start does "
      f"not list does not count ({_var(root.property('recentApps'))})")
# Right after signing in the start menu data is not in yet: an app started then still counts once it is.
root.setProperty("gegevens", dict(GEGEVENS, apps=[]))
wacht()
app_starts.started.emit("app2.desktop")
wacht()
_voor = _var(root.property("recentApps"))
opdracht.klaar.emit("gegevens", 0, json.dumps(_alle))
wacht()
klopt(_voor == [_steam["pad"], _chrome["pad"], _ff]
      and _var(root.property("recentApps"))[0] == "/usr/share/applications/app2.desktop",
      f"Recently used: an app started before the start menu data was in counts once it is "
      f"({_var(root.property('recentApps'))[:2]})")
# Persistent: the list is the file in ~/.config/bugos, read again each time Start opens (a new session reads the same
# file), and an app is found by its desktop id when its folder changed (a Flatpak installed again for you only).
_chrome_eigen = "/home/x/.local/share/flatpak/exports/share/applications/com.google.Chrome.desktop"
_recent_bestand.write_text(json.dumps([_chrome_eigen, _ff]))
roep(root, "sluitAlles")
roep(root, "toon", "start", None)
wacht()
klopt(_var(root.property("recentApps")) == [_chrome_eigen, _ff]
      and [a["naam"] for r in _var(startmenu.property("belowRows")) for a in r["apps"]] == ["Google Chrome"],
      f"Recently used: Start reads the saved list when it opens, and finds Chrome by its desktop id "
      f"({[a['naam'] for r in _var(startmenu.property('belowRows')) for a in r['apps']]})")
roep(root, "sluitAlles")
opdracht.gegevens = None
root.setProperty("gegevens", GEGEVENS)
wacht()
_sm_stijl.write_text(json.dumps({"below_pinned": "none", "all_apps_view": "list"}))
instellingen.veranderd.emit("start-menu")
wacht()
klopt(_var(root.property("recentApps")) == [] and _recent_bestand.read_text() == "[]"
      and startmenu.property("belowPinned") == "none" and _lijst.property("count") == 0,
      "Recently used switched off: the list is cleared at once, and Start shows nothing below Pinned")
root.setProperty("open", "start")
wacht()
startmenu.start.emit(_ff)
wacht()
klopt(_recent_bestand.read_text() == "[]", "nothing is remembered while Start does not show Recently used")
_sm_stijl.write_text("kapot{")
instellingen.veranderd.emit("start-menu")
wacht()
klopt(startmenu.property("belowPinned") == "recent" and startmenu.property("allAppsView") == "list",
      "start menu: a broken setting = the default (Recently used; All apps as a list)")
_sm_stijl.unlink()
instellingen.veranderd.emit("start-menu")
klopt("l->setExclusiveZone(qMax(0, zone))" in (ROOT / "shell/src/schil.cpp").read_text()
      and "schil.ruimte(paneel, ruimte)" in (SHELL / "Paneel.qml").read_text(),
      "taakbalk: een andere grootte laat vensters ook meteen zoveel ruimte vrij (layer-shell, schil.ruimte)")

# De Windows-toets opent het startmenu op het hoofdscherm van KDE, niet op 'het eerste scherm in de lijst' (VM-test
# 2026-11-27: met twee schermen ging het naar een ander scherm dan dat met het systeemvak).
_hs = root.property("hoofdScherm")
_hs_naam = _hs.property("name") if _hs is not None else None
klopt(_hs_naam == QGuiApplication.primaryScreen().name() and "schil.hoofdSchermNaam" in (SHELL / "Shell.qml").read_text()
      and "m_outputOrder.names()" in (ROOT / "shell/src/schil.cpp").read_text(),
      f"het hoofdscherm (startmenu, systeemvak, bel) is het hoofdscherm van KDE ({_hs_naam})")

# Drie taakbalken op elkaar en een Windows-toets die niets deed (2026-11): één schil tegelijk, een taakbalk per
# (ongespiegeld) scherm en vast aan dat scherm, geen Plasma ernaast, en de naam org.kde.plasmashell opnieuw proberen.
hoofd_cpp = (ROOT / "shell/src/main.cpp").read_text()
schil_cpp = (ROOT / "shell/src/schil.cpp").read_text()
shell_qml = (ROOT / "system_files/usr/share/bugos/shell/Shell.qml").read_text()
klopt("QLockFile" in hoofd_cpp and "setStaleLockTime(0)" in hoofd_cpp and "tryLock(0)" in hoofd_cpp,
      "één schil tegelijk (een slot in XDG_RUNTIME_DIR; een tweede start stopt meteen)")
klopt(shell_qml.count("model: root.schermen") == 1 and "model: root.paneelSchermen" in shell_qml
      and "schermen.filter(s => zelfdeScherm(s, hoofdScherm))" in shell_qml and "u.virtualX === s.virtualX" in shell_qml,
      "een taakbalk en bureaublad per scherm; gespiegelde schermen (zelfde plek) maar één keer")
_bar_cpp = schil_cpp.split('if (soort == QLatin1String("paneel")) {', 1)[1].split("} else if (", 1)[0]
klopt("KeyboardInteractivityNone" in _bar_cpp and "KeyboardInteractivityOnDemand" in _bar_cpp
      and 'property("bugosKeyboard")' in _bar_cpp,
      "the taskbar's window only takes the keyboard when it asked for it (layer-shell, schil.takeKeyboard)")
klopt("l->setScreen(venster->screen())" in schil_cpp and "BUGOS_LAYERSHELL_SCHERM" in schil_cpp,
      "de taakbalk zit vast aan zijn eigen scherm (layer-shell 6.6+)")
klopt("pkill -u" in keuze and "plasmashell" in keuze, "in de nieuwe schil draait er geen Plasma ernaast")
dbusnaam_h = (ROOT / "shell/src/dbusnaam.h").read_text()
klopt("DbusNaam::neem(QStringLiteral(\"org.kde.plasmashell\")" in schil_cpp and "registerService" in dbusnaam_h
      and "QTimer" in dbusnaam_h and "activateLauncherMenu" in schil_cpp,
      "Windows-toets: de naam org.kde.plasmashell wordt opnieuw geprobeerd als hij nog bezet is")

# ============================================================================= minder KDE in de schil (2026-11-30) ===
# Het opstartscherm (KSplash): de laatste stap 'desktop' kwam van plasmashell. Zonder die stap bleef het BugOS-
# opstartscherm tot systemd het na 40 s stopte. Nu zegt de taakbalk het bij zijn eerste beeld, één keer.
klopt(schil.klaar == 1, f"opstartscherm: de taakbalk zegt één keer dat hij er staat (bureaubladKlaar: {schil.klaar}x)")
klopt('"setStage"' in schil_cpp.replace("QStringLiteral(", "") and "org.kde.KSplash" in schil_cpp
      and "desktop" in schil_cpp, "opstartscherm: de schil stuurt KSplash setStage('desktop'), zoals plasmashell deed")

# ------------------------------------------------------------------------------------------- Win+P: de schermkeuze
def uitgang(id_, naam, soort, aan, x, breed, hoog, schaal=1.0, prio=1, kopie=0, stand_id="1"):
    """Eén scherm zoals 'kscreen-doctor -j' het geeft (libkscreen 6.8 ConfigSerializer::serializeOutput)."""
    return {"id": id_, "name": naam, "type": soort, "connected": True, "enabled": aan, "priority": prio,
            "pos": {"x": x, "y": 0}, "scale": schaal, "rotation": 1, "currentModeId": stand_id,
            "preferredModes": [stand_id], "replicationSource": kopie, "size": {"width": breed, "height": hoog},
            "modes": [{"id": stand_id, "name": f"{breed}x{hoog}@60", "refreshRate": 60.0,
                       "size": {"width": breed, "height": hoog}}]}


def kscreen(*uitgangen):
    return json.dumps({"outputs": list(uitgangen)})


LAPTOP = uitgang(1, "eDP-1", 7, True, 0, 1920, 1200, 1.25, 1)
TV = uitgang(2, "HDMI-A-1", 6, True, 1536, 1920, 1080, 1.0, 2, stand_id="13")
TV_KOPIE = dict(TV, pos={"x": 0, "y": 0}, replicationSource=1)
TV_UIT = dict(TV, enabled=False)
skv = venster("schermKeuze")


def toets(sleutel):
    """Een toets op de schermkeuze (rechtstreeks naar het onderdeel dat de toetsen afhandelt)."""
    from PySide6.QtCore import QEvent
    doel = skv.findChild(QObject, "schermKeuzeToetsen")
    app.sendEvent(doel, QKeyEvent(QEvent.Type.KeyPress, sleutel, Qt.KeyboardModifier.NoModifier))
    wacht(50)


def zet_stappen():
    return [a[1:] for a, k in opdracht.uitgevoerd if k == "schermkeuze-zet"]


def item_met_naam(start, naam):
    """Een onderdeel op objectName in de boom van zichtbare onderdelen (childItems). findChild vindt wat een Repeater
    maakt niet: die onderdelen hangen in Qt niet als 'kind' onder hun ouder."""
    for kind_ in start.childItems():
        if kind_.objectName() == naam:
            return kind_
        gevonden = item_met_naam(kind_, naam)
        if gevonden is not None:
            return gevonden
    return None


def tegel(sleutel):
    return item_met_naam(skv.contentItem(), "schermTegel-" + sleutel)


opdracht.schermen_json = kscreen(LAPTOP, TV)
opdracht.uitgevoerd.clear()
schermkeuze.tonen.emit()
wacht(200)
klopt(skv is not None and skv.isVisible() and (["kscreen-doctor", "-j"], "schermkeuze-lees") in opdracht.uitgevoerd,
      "Win+P: de schermkeuze gaat open en leest de schermen (kscreen-doctor -j)")
klopt(skv.property("huidig") == "uitbreiden" and skv.property("gekozen") == 2 and skv.property("kan"),
      f"Win+P: 'uitbreiden' is nu de stand, de focus staat daar ({skv.property('huidig')}, {skv.property('gekozen')})")
klopt(("rechts", 8) in schil.lagen and venster("vangnet").isVisible(),
      "Win+P: rechtsonder boven de taakbalk (zoals Windows 11), en een klik ernaast sluit hem")
def tegel_tekst(sleutel, veld):
    t = tegel(sleutel).property("t")
    return (t.toVariant() if hasattr(t, "toVariant") else t)[veld]


teksten = [tegel_tekst(s, "kop") for s in ("eerste", "kopie", "uitbreiden", "tweede")]
klopt(teksten in (["Alleen scherm 1", "Hetzelfde beeld", "Uitbreiden", "Alleen scherm 2"],
                  ["Only screen 1", "Duplicate", "Extend", "Only screen 2"]),
      f"Win+P: vier BugOS-tegels, geen KDE-woorden ({teksten})")
klopt(tegel("uitbreiden").property("nu") and not tegel("kopie").property("nu"),
      "Win+P: de tegel van de stand van nu heeft een vinkje")
uitleg_eerste = tegel_tekst("eerste", "uitleg")
klopt(uitleg_eerste in ("Ingebouwd scherm", "Built-in screen"), f"Win+P: scherm 1 is het ingebouwde scherm ({uitleg_eerste})")
if FOTO:
    skv.grabWindow().save(f"{FOTO}/schermkeuze.png")
# Nog een keer Win+P terwijl hij open is: de volgende tegel (zoals in Windows); pijltjes doen hetzelfde.
schermkeuze.tonen.emit()
wacht(50)
klopt(skv.isVisible() and skv.property("gekozen") == 3, f"Win+P nog een keer: de volgende tegel ({skv.property('gekozen')})")
toets(Qt.Key.Key_Left)
klopt(skv.property("gekozen") == 2, "Win+P: pijltje links gaat terug")


def walk_project(*keys):
    """Win+P with the keyboard: what it is on after each key (a screen reader says the name of that)."""
    stops = []
    for key in keys:
        QTest.keyClick(skv, key)
        wacht(30)
        item = skv.activeFocusItem()
        stops.append((item.objectName().replace("schermTegel-", "") if item is not None else "", acc_name(item)))
    return stops


# "More display settings" could only be reached with a mouse, and a screen reader said nothing about the marked tile (B220).
_tab, _back, _down, _up = Qt.Key.Key_Tab, Qt.Key.Key_Backtab, Qt.Key.Key_Down, Qt.Key.Key_Up
_stops = walk_project(_tab, _tab, _tab, _tab, _tab, _back, _back, _back, _back, _back)
klopt([a for a, _b in _stops] == ["tweede", "schermKeuzeMeer", "eerste", "kopie", "uitbreiden",
                                   "kopie", "eerste", "schermKeuzeMeer", "tweede", "uitbreiden"],
      f"Win+P: Tab goes along the four choices and 'More display settings', and round again ({[a for a, _b in _stops]})")
klopt(all(tegel_tekst(a, "kop") in b if a != "schermKeuzeMeer" else b in ("More display settings", "Meer instellingen voor je schermen")
          for a, b in _stops), f"Win+P: a screen reader says what the keyboard is on ({_stops[:4]})")
_stops = [a for a, _b in walk_project(_down, _up, _up, _up, _down)]
klopt(_stops == ["schermKeuzeMeer", "uitbreiden", "eerste", "schermKeuzeMeer", "eerste"],
      f"Win+P: the arrows go up and down through the two rows and 'More display settings' below them ({_stops})")
walk_project(_up)
klopt(skv.activeFocusItem().objectName() == "schermKeuzeMeer"
      and not any(tegel(k).property("heeftFocus") for k in ("eerste", "kopie", "uitbreiden", "tweede")),
      "Win+P: on 'More display settings' no choice looks marked")
schermkeuze.tonen.emit()                         # Win+P again: back to the choices
wacht(50)
klopt(skv.activeFocusItem() == tegel("kopie") and skv.property("gekozen") == 1, "Win+P again on 'More display settings': the next choice")
walk_project(Qt.Key.Key_Right)
# 1: alleen scherm 1 (blind te doen als de tv uit staat).
opdracht.uitgevoerd.clear()
toets(Qt.Key.Key_1)
klopt(not skv.isVisible() and zet_stappen() == [["output.eDP-1.enable", "output.eDP-1.mirror.none",
                                                  "output.eDP-1.position.0,0", "output.HDMI-A-1.disable",
                                                  "output.eDP-1.priority.100", "output.HDMI-A-1.priority.2"]],
      f"Win+P, 1: alleen scherm 1 aan, de tv uit (zoals Instellingen) ({zet_stappen()})")
# Hetzelfde beeld, met Enter op de tegel.
opdracht.uitgevoerd.clear()
schermkeuze.tonen.emit()
wacht(100)
toets(Qt.Key.Key_Left)   # van 'uitbreiden' (2) naar 'hetzelfde beeld' (1)
toets(Qt.Key.Key_Return)
klopt(zet_stappen() == [["output.eDP-1.enable", "output.eDP-1.mirror.none", "output.HDMI-A-1.enable",
                         "output.HDMI-A-1.mirror.eDP-1", "output.eDP-1.priority.100", "output.HDMI-A-1.priority.100"]],
      f"Win+P: hetzelfde beeld (de tv doet het ingebouwde scherm na) ({zet_stappen()})")
# Wat nu al geldt, nog een keer kiezen: niets doen.
opdracht.uitgevoerd.clear()
schermkeuze.tonen.emit()
wacht(100)
toets(Qt.Key.Key_3)
klopt(zet_stappen() == [] and not skv.isVisible(), "Win+P: kies je wat al zo staat, dan gebeurt er niets (en hij gaat dicht)")
# Mislukt (kscreen-doctor geeft altijd code 0, maar zegt 'failed'): een BugOS-melding.
opdracht.schermen_json = kscreen(LAPTOP, TV_KOPIE)
opdracht.zet_uitvoer = "applying config failed! Something went wrong\n"
meldingen.eigen.clear()
schermkeuze.tonen.emit()
wacht(100)
klopt(skv.property("huidig") == "kopie", "Win+P: hetzelfde beeld wordt herkend (replicationSource)")
roep(skv, "kies", 2)
wacht(100)
klopt(len(zet_stappen()) == 1 and "output.HDMI-A-1.mirror.none" in zet_stappen()[0]
      and any(k in ("Het scherm veranderen lukte niet", "Changing the display did not work") for k, _t, _i in meldingen.eigen),
      f"Win+P: lukt het niet, dan zegt een BugOS-melding dat ({meldingen.eigen})")
opdracht.zet_uitvoer = "Enabling output 1\n"
# Eén scherm: niets te kiezen, en dat staat er in gewone woorden.
opdracht.uitgevoerd.clear()
opdracht.schermen_json = kscreen(LAPTOP)
schermkeuze.tonen.emit()
wacht(100)
uitleg = skv.findChild(QObject, "schermKeuzeUitleg").property("text")
klopt(not skv.property("kan") and ("één scherm" in uitleg or "one screen" in uitleg), f"Win+P met één scherm: zeggen wat er is ({uitleg})")
if FOTO:
    skv.grabWindow().save(f"{FOTO}/schermkeuze-een-scherm.png")
_here = acc_name(skv.activeFocusItem())
_stops = walk_project(_down, _tab)
klopt(uitleg in _here and [a for a, _b in _stops] == ["schermKeuzeMeer"] * 2,
      f"Win+P with one screen: a screen reader says why there is nothing to choose, and the keyboard goes to 'More display settings' ({_here!r}, {_stops})")
toets(Qt.Key.Key_4)
klopt(zet_stappen() == [], "Win+P met één scherm: een tegel kiezen doet niets")
# kscreen-doctor is er niet (of geeft niets): geen tegels, wel uitleg.
opdracht.schermen_json, opdracht.schermen_code = "", 127
schermkeuze.tonen.emit()
wacht(100)
uitleg = skv.findChild(QObject, "schermKeuzeUitleg").property("text")
klopt("lukte niet" in uitleg or "Could not" in uitleg, f"Win+P: schermen lezen lukt niet: dat staat er ({uitleg})")
QMetaObject.invokeMethod(root, "sluitAlles")
opdracht.schermen_code = 0
# Blind: Win+P en meteen 1, nog voordat kscreen-doctor geantwoord heeft (de tv staat uit en je ziet niets).
opdracht.schermen_json = kscreen(dict(LAPTOP, enabled=False), dict(TV, pos={"x": 0, "y": 0}, priority=1))
opdracht.schermen_wacht = True
opdracht.uitgevoerd.clear()
schermkeuze.tonen.emit()
wacht(50)
toets(Qt.Key.Key_1)
klopt(not skv.isVisible() and zet_stappen() == [], "Win+P, 1 vóór de schermen gelezen zijn: dicht, en het wacht")
opdracht.geef_schermen()
wacht(100)
klopt(zet_stappen() == [["output.eDP-1.enable", "output.eDP-1.mode.1", "output.eDP-1.mirror.none",
                         "output.eDP-1.position.0,0", "output.HDMI-A-1.disable", "output.eDP-1.priority.100",
                         "output.HDMI-A-1.priority.2"]],
      f"Win+P, 1 blind: zodra de schermen gelezen zijn, gaat het ingebouwde scherm weer aan ({zet_stappen()})")
opdracht.schermen_wacht = False
# 'Meer instellingen' gaat naar Instellingen > Scherm (niet naar KDE Systeeminstellingen).
opdracht.schermen_json = kscreen(LAPTOP, TV)
opdracht.uitgevoerd.clear()
schermkeuze.tonen.emit()
wacht(100)
skv.findChild(QObject, "schermKeuzeMeer").geklikt.emit()
wacht(50)
klopt((["bugos-start-data", "--start", "instelling:scherm"], "") in opdracht.uitgevoerd and not skv.isVisible(),
      "Win+P: 'Meer instellingen' opent Instellingen > Scherm")
schermkeuze.tonen.emit()
wacht(100)
schermkeuze.verbergen.emit()
wacht(50)
klopt(not skv.isVisible(), "Win+P: hideOsd (KDE) sluit de schermkeuze")

# De rekenregels van Win+P (schermkeuze.js) en van Instellingen > Scherm (bugos_config_scherm.py) geven dezelfde
# stappen: zo doen Win+P en Instellingen precies hetzelfde.
from PySide6.QtQml import QJSEngine  # noqa: E402

sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))
try:
    import bugos_config as bi  # noqa: E402
except Exception as e:  # noqa: BLE001  (zonder de Python-modules: dan alleen de JS-kant)
    bi = None
    print(f"(bugos_config laadt niet hier: {e})")
js = QJSEngine()
js.evaluate((SHELL / "schermkeuze.js").read_text().replace(".pragma library", ""), "schermkeuze.js")
SK = js.globalObject()


def jsroep(naam, *args):
    """Een functie uit schermkeuze.js; een Python-waarde gaat eerst naar JS (een JS-waarde blijft wat hij is)."""
    from PySide6.QtQml import QJSValue
    return SK.property(naam).call([a if isinstance(a, QJSValue) else js.toScriptValue(a) for a in args])


DRIE = uitgang(3, "DP-1", 14, True, 3456, 2560, 1440, 1.0, 3, stand_id="21")
gevallen = {
    "naast elkaar": kscreen(LAPTOP, TV),
    "tv uit": kscreen(LAPTOP, TV_UIT),
    "hetzelfde beeld": kscreen(LAPTOP, TV_KOPIE),
    "over elkaar": kscreen(LAPTOP, dict(TV, pos={"x": 0, "y": 0})),
    "laptop uit": kscreen(dict(LAPTOP, enabled=False), dict(TV, pos={"x": 0, "y": 0}, priority=1)),
    "drie": kscreen(LAPTOP, TV, DRIE),
    "half beeldpunt": kscreen(uitgang(1, "eDP-1", 7, True, 0, 1365, 768, 2.0, 1), dict(TV, enabled=False)),
}
verschil = []
for naam, tekst in gevallen.items():
    lijst_js = jsroep("leesSchermen", tekst)
    if bi is not None:
        lijst_py = bi.lees_beeldschermen(tekst)
        paren = [("uitbreiden", bi.stappen_uitbreiden(lijst_py), jsroep("stappenUitbreiden", lijst_js)),
                 ("kopie", bi.stappen_kopie(lijst_py), jsroep("stappenKopie", lijst_js)),
                 ("stand", bi.schermstand(lijst_py), jsroep("stand", lijst_js))]
        for s in lijst_py:
            paren.append((f"alleen {s.naam}", bi.stappen_alleen(lijst_py, s.naam),
                          jsroep("stappenAlleen", lijst_js, s.naam)))
        for wat, py, j in paren:
            j = j.toVariant()
            if py != j:
                verschil.append(f"{naam}/{wat}: Python {py} JS {j}")
    # Elke tegel geeft stappen die door de controle komen (kscreen-doctor krijgt niets anders).
    if lijst_js.property("length").toInt() >= 2:
        for t_ in ("eerste", "kopie", "uitbreiden", "tweede"):
            stappen = jsroep("stappenVoor", t_, lijst_js)
            if not jsroep("geldigeStappen", stappen).toBool():
                verschil.append(f"{naam}/{t_}: ongeldige stappen {stappen.toVariant()}")
klopt(not verschil, f"Win+P en Instellingen > Scherm maken dezelfde stappen ({len(gevallen)} gevallen) {verschil[:2]}")
# Scherm 2 is (zoals in Instellingen: het ingebouwde eerst, dan op aansluiting) DP-1, en wordt het nieuwe hoofdscherm.
drie = jsroep("stappenVoor", "tweede", jsroep("leesSchermen", gevallen["drie"])).toVariant()
klopt(drie[-4:] == ["output.eDP-1.disable", "output.eDP-1.priority.1", "output.DP-1.priority.100", "output.HDMI-A-1.priority.100"]
      and "output.DP-1.position.0,0" in drie and "output.HDMI-A-1.position.2560,0" in drie,
      f"Win+P bij drie schermen: 'alleen de andere' zet scherm 1 uit en de rest naast elkaar vanaf 0,0 ({drie})")
drie = jsroep("stappenVoor", "tweede", jsroep("leesSchermen", kscreen(dict(LAPTOP, priority=2), dict(TV, priority=1), DRIE))).toVariant()
klopt(drie[-4:] == ["output.eDP-1.disable", "output.HDMI-A-1.priority.100", "output.eDP-1.priority.2", "output.DP-1.priority.100"]
      and "output.HDMI-A-1.position.0,0" in drie and "output.DP-1.position.1920,0" in drie,
      f"Win+P: B207: three screens and the TV is the main one: with screen 1 off the TV is still the main one ({drie})")
# B207: KWin counts from 0 until the screens are changed for the first time, and the main screen stays the main one.
sys.path.insert(0, str(ROOT / "tools"))
import fake_kscreen  # noqa: E402

_new = fake_kscreen.Screens([fake_kscreen.output(1, "HDMI-A-1", 1, x=1920), fake_kscreen.output(2, "eDP-1", 0)])
_read = jsroep("leesSchermen", _new.json()).toVariant()
klopt([(s["naam"], s["hoofd"]) for s in _read] == [("eDP-1", True), ("HDMI-A-1", False)],
      f"Win+P: B207: screens that were never changed (0 and 1): the one with 0 is the main one, and only that one "
      f"({[(s['naam'], s['hoofd']) for s in _read]})")
_moved = fake_kscreen.main_screen_moves(
    lambda text, tile: jsroep("stappenVoor", tile, jsroep("leesSchermen", text)).toVariant(),
    ["eerste", "kopie", "uitbreiden", "tweede"])
klopt(not _moved, f"Win+P: B207: two choices after each other: the main screen stays the main one "
                  f"({len(_moved)} wrong: {_moved[:2]})")
if bi is not None:   # Settings gives the same steps in all those states, also after a choice
    _different = []
    for _start in fake_kscreen.starts():
        for _tile in ("eerste", "kopie", "uitbreiden", "tweede"):
            _s3 = fake_kscreen.Screens(_start)
            _s3.apply(jsroep("stappenVoor", _tile, jsroep("leesSchermen", _s3.json())).toVariant())
            _py, _js = bi.lees_beeldschermen(_s3.json()), jsroep("leesSchermen", _s3.json())
            _pairs = [(bi.stappen_uitbreiden(_py), jsroep("stappenUitbreiden", _js)), (bi.stappen_kopie(_py), jsroep("stappenKopie", _js))]
            _pairs += [(bi.stappen_alleen(_py, s.naam), jsroep("stappenAlleen", _js, s.naam)) for s in _py]
            _different += [(_tile, a, b.toVariant()) for a, b in _pairs if a != b.toVariant()]
            if [(s.naam, s.hoofd) for s in _py] != [(s["naam"], s["hoofd"]) for s in _js.toVariant()]:
                _different.append((_tile, [(s.naam, s.hoofd) for s in _py]))
    klopt(not _different, f"Win+P: B207: the same steps as Settings after a choice too ({len(_different)}: {_different[:1]})")
klopt(not jsroep("geldigeStappen", ["output.eDP-1.enable", "--help"]).toBool()
      and not jsroep("geldigeStappen", ["output.a.b.enable"]).toBool()
      and not jsroep("geldigeStappen", []).toBool(),
      "Win+P: kscreen-doctor krijgt nooit een optie of een vreemde naam (de stappen worden nagekeken)")
klopt(jsroep("misgegaan", 0, "applying config failed! x").toBool() and jsroep("misgegaan", 0, "Output with name X not found.").toBool()
      and not jsroep("misgegaan", 0, "Enabling output 1").toBool() and jsroep("misgegaan", 127, "").toBool(),
      "Win+P: 'failed' of 'not found' van kscreen-doctor telt als mislukt (het geeft altijd code 0)")

# ---------------------------------------------------------------------------------- meldingen: even stil, portaal
# Een app deelt je scherm (xdg-desktop-portal-kde vraagt Inhibit): het meldingencentrum zegt dat in gewone woorden.
centrum = venster("meldingenCentrum")
meldingen.zet_stil(True, "Firefox")
meldingen.zet_geschiedenis([
    {"id": 31, "app": "Firefox", "icoon": "melding:1", "appIcon": "firefox", "kop": "Download klaar", "tekst": "rapport.pdf is gedownload.",
     "knoppen": [{"sleutel": "knop0", "tekst": "Openen"}], "standaard": True, "dringend": False, "tijd": "10:02",
     "bron": "portaal"}], 1)
QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "meldingen"), Q_ARG("QVariant", None))
wacht(200)
regel = centrum.findChild(QObject, "stilRegel")
klopt(regel is not None and regel.property("visible") and "Firefox" in regel.findChildren(QObject)[0].property("text"),
      "meldingencentrum: 'meldingen staan even stil, op vraag van Firefox'")
# The picture on a card is of the message (who wrote it). Above the notifications of an app is the icon of the app (B612).
_icons = [i.property("source").toString().partition("?")[0] for i in _tree(centrum.contentItem())
          if i.isVisible() and isinstance(i.property("source"), QUrl) and "/icon/" in i.property("source").toString()]
klopt("image://icon/firefox" in _icons and "image://icon/melding%3A1" not in _icons,
      f"notification centre: the icon of the app above its notifications, also when they came with a picture ({_icons})")
if FOTO:
    centrum.grabWindow().save(f"{FOTO}/meldingencentrum-stil.png")
meldingen.zet_stil(False)
wacht(50)
klopt(not regel.property("visible"), "meldingencentrum: weer gewoon, dan is die regel weg")
QMetaObject.invokeMethod(root, "sluitAlles")
# Een kaartje van een Flatpak-app via het portaal (Firefox): het pictogram is een beeld uit het geheugen (melding:<n>).
meldingen.zet([{"id": 32, "app": "Firefox", "icoon": "melding:2", "kop": "Nieuw bericht van Sanne",
                "tekst": "Hoe laat zie je de tandarts morgen?", "knoppen": [{"sleutel": "knop0", "tekst": "Beantwoorden"},
                                                                          {"sleutel": "knop1", "tekst": "Later"}],
                "standaard": True, "dringend": False, "bron": "portaal"}])
wacht(200)
klopt(meld_v.isVisible(), "een melding van een Flatpak-app (via het portaal) is een gewoon BugOS-kaartje")
if FOTO:
    meld_v.grabWindow().save(f"{FOTO}/melding-portaal.png")
meldingen.acties.clear()
meld_v.contentItem().childItems()[0].childItems()[0].actie.emit("knop0")
wacht(50)
klopt(meldingen.acties == [(32, "knop0")], "een knop op een portaal-kaartje gaat naar de meldingendienst (die geeft hem door)")
# The Snipping Tool's 'Screenshot' card names the saved picture in its image-path hint: the picture fills the tile
# (like an image sent as bytes) and is not recoloured like a line icon.
_shot = str(TMP / "Screenshot 2026-12-15 101500.png")
_screen = QPixmap(1600, 900)
_screen.fill(QColor("#3a7bd5"))
_screen.save(_shot)
_card = {"id": 33, "app": "Snipping Tool", "icoon": _shot, "kop": "Screenshot",
         "tekst": "Copied and saved to Screenshots. Click to edit.",
         "knoppen": [{"sleutel": "edit", "tekst": "Edit"}, {"sleutel": "folder", "tekst": "Open folder"}],
         "standaard": True, "dringend": False, "bron": "fdo"}
meldingen.zet([_card])
wacht(200)


def _met_eigenschap(item, naam: str):
    if item.property(naam) is not None:
        return item
    for kind in item.childItems():
        gevonden = _met_eigenschap(kind, naam)
        if gevonden is not None:
            return gevonden
    return None


_kaart = meld_v.contentItem().childItems()[0].childItems()[0]
_tegel = _met_eigenschap(_kaart, "plaatje")
klopt(_kaart.property("picture") is True and _tegel is not None and _tegel.property("plaatje") is True
      and "kleur=" not in _tegel.property("source").toString() and _tegel.property("width") == 40,
      "a notification with a picture file (image-path, the Snipping Tool's screenshot) shows it filling the tile")


def _same(colour, other) -> bool:
    """The same colour to the eye. These tests draw without a graphics card, and that renderer leaves out the last step of a fade when it
    is under 0.001 %: the card then stays at 255/256, and white is #fefeff."""
    return all(abs(a - b) <= 3 for a, b in zip(QColor(colour).getRgb(), QColor(other).getRgb(), strict=True))


# The picture has the round corners of its tile (radius 10): the four corners have the colour of the card, a little further in and
# in the middle of every side is the picture (B621).
for _ in range(50):
    if _tegel.property("implicitWidth") > 0 and _kaart.property("opacity") == 1:   # the picture is read, the card has faded in
        break
    wacht(50)
wacht(50)
_grab, _at = meld_v.grabWindow(), _tegel.mapToScene(QPointF(0, 0)).toPoint()
_corners, _inside, _sides = (
    {_grab.pixelColor(_at.x() + x, _at.y() + y).name() for x, y in spots}
    for spots in ([(x, y) for x in (0, 39) for y in (0, 39)], [(x, y) for x in (5, 34) for y in (5, 34)],
                  [(20, 0), (20, 39), (0, 20), (39, 20)]))
klopt(all(_same(c, _kaart.property("color")) for c in _corners) and all(_same(c, "#3a7bd5") for c in _inside | _sides),
      f"the picture on a card has the round corners of its tile (corners {_corners}, inside {_inside}, sides {_sides})")
# A screenshot of a large screen is over the limits of an icon (4 MB), and reading it takes a moment: not while the shell waits (B345).
klopt(FakePhoto.asked[-1:] == [(_shot, (80, 80))] and _tegel.property("asynchronous") is True,
      f"the picture file is read as a photo, in the background ({FakePhoto.asked[-1:]})")
_seen = []   # a file that is gone, and then the picture again
for _icon in (str(TMP / "gone.png"), _shot):
    meldingen.zet([dict(_card, icoon=_icon)])
    wacht(200)
    _tegel = _met_eigenschap(meld_v.contentItem().childItems()[0].childItems()[0], "plaatje")
    _source = _tegel.property("source").toString(QUrl.ComponentFormattingOption.FullyEncoded).partition("?")[0]
    _seen.append((QUrl.fromPercentEncoding(_source.encode()), _tegel.property("width"), _tegel.property("implicitWidth") > 0))
klopt(_seen == [("image://icon/image-x-generic", 26, True), ("image://photo/" + _shot, 40, True)],
      f"a picture file that is gone: the icon of a picture in the tile ({_seen})")
if FOTO:
    meld_v.grabWindow().save(f"{FOTO}/melding-schermafbeelding.png")
# The text comes as markup (MeldingRegels::veiligeOpmaak). A screen reader says the text, on the card and under the bell.
_text = {"id": 34, "app": "Files", "icoon": "", "kop": "Copied", "knoppen": [], "standaard": True, "dringend": False, "tijd": "10:02",
         "tekst": "<b>Tom &amp; Jerry</b><br>1 &lt; 2 &quot;&amp;lt;&quot;&nbsp;<a href=\"https://bugos.nl\">BugOS</a>", "bron": "fdo"}
meldingen.zet([_text])
meldingen.zet_geschiedenis([_text], 1)
QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "meldingen"), Q_ARG("QVariant", None))
wacht(200)
_spoken = 'Copied. Tom & Jerry\n1 < 2 "&lt;" BugOS'
_names = [acc_name(i) for w in (meld_v, centrum) for i in _tree(w.contentItem()) if acc_name(i).startswith("Copied")]
klopt(len(_names) >= 2 and set(_names) == {_spoken}, f"a screen reader reads a notification without its markup ({_names})")
# An app can give a path as its icon. It went into the URL as it was, so "50%20off.png" was looked for as "50 off.png" (B357, the
# same mistake as B117). Every place that shows such an icon asks for exactly that path. (The tray: shell/test/systeemvak_test.cpp.)
_odd = "/tmp/50%20off #1?wit "
NepPictogram.asked.clear()
meldingen.zet([dict(_text, icoon=_odd + "picture.png")])
meldingen.zet_geschiedenis([dict(_text, icoon=_odd + "app.svg")], 1)
osd.toon(_odd + "player.svg", "Music", 40)
roep(los, "openOp", None, 200, 200, [{"tekst": "Open", "icoon": _odd + "menu.svg"}], None)
wacht(200)
_asked = {QUrl.fromPercentEncoding(i.partition("?kleur=")[0].encode()) for i in NepPictogram.asked} | {path for path, _size in FakePhoto.asked}
_not = [n for n in ("picture.png", "app.svg", "player.svg", "menu.svg") if _odd + n not in _asked]
_before = opdracht.gegevens
_odd_app = [dict(GEGEVENS["apps"][0], icoon=_odd + "start.svg")]
opdracht.gegevens = dict(GEGEVENS, apps=_odd_app, favorieten=_odd_app)
QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "start"), Q_ARG("QVariant", None))
wacht(300)
_not += [] if _odd + "start.svg" in {QUrl.fromPercentEncoding(i.encode()) for i in NepPictogram.asked} else ["start.svg"]
klopt(not _not, f"the icon of an app is found whatever its path is: a notification, a menu, the player and Start ({_not})")
# And the shell reads that file (NepPictogram here), not QML: whatever QML opens is read to the end, on the thread of the whole desktop.
_drawn = {i.property("source").toString() for i in _tree(venster("startVenster").contentItem()) if isinstance(i.property("source"), QUrl)}
klopt(_drawn and not [u for u in _drawn if u.startswith("file:") and str(ROOT) not in u],
      f"Start opens no file of an app itself ({[u for u in _drawn if u.startswith('file:')][:3]})")
QMetaObject.invokeMethod(root, "sluitAlles")

# Your own photo on the account button of Start is round. It was a square: an item with clip cuts to a rectangle (B624). Outside the
# circle you see what is behind the photo, also with the mouse on the button; inside is the photo, the middle of one that is not square.
# A new photo has the same file name as the one before, only a later time (U112).
_wrong = []
for _time, (_name, _w, _h, _colour) in enumerate((("square", 256, 256, "#2060d0"), ("wide", 300, 200, "#2060d0"),
                                                  ("high", 200, 300, "#2060d0"), ("new", 256, 256, "#d06020")), 1):
    _face = QPixmap(_w, _h)
    _face.fill(QColor("#20c040"))
    _paint = QPainter(_face)
    _side = min(_w, _h)
    _paint.fillRect((_w - _side) // 2, (_h - _side) // 2, _side, _side, QColor(_colour))
    _paint.end()
    _face.save(str(TMP / "account photo"), "PNG")
    opdracht.gegevens = dict(GEGEVENS, gebruiker={"naam": "Bugie", "foto": str(TMP / "account photo"), "foto_tijd": _time})
    QTest.mouseMove(start_v, QPoint(300, 5))
    QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", "start"), Q_ARG("QVariant", None))
    wacht(200)
    _button = next(i for i in _tree(start_v.contentItem()) if i.objectName() == "ikKnop")
    _avatar = next(i for i in _tree(_button) if i.property("foto"))
    _at = _avatar.mapToScene(QPointF(0, 0)).toPoint()
    for _mouse in (False, True):
        if _mouse:
            QTest.mouseMove(start_v, _at + QPoint(14, 14))
        for _ in range(15):   # the photo comes in the background, and the button fades to its colour under the mouse
            wacht(200)
            _grab = start_v.grabWindow()
            _behind = _grab.pixelColor(_at.x() - 2, _at.y() + 14).name()
            _spots = {(x, y): _grab.pixelColor(_at.x() + x, _at.y() + y).name() for x in range(28) for y in range(28)}
            _far = {(x, y): ((x - 13.5) ** 2 + (y - 13.5) ** 2) ** 0.5 for x, y in _spots}   # from the middle; the circle ends at 14
            _outside = sorted({c for k, c in _spots.items() if _far[k] > 15 and not _same(c, _behind)})
            _in = sorted({c for k, c in _spots.items() if _far[k] < 12 and not _same(c, _colour)})
            if _button.property("hovered") == _mouse and not _outside and not _in:
                break
        else:
            _wrong.append((_name, "mouse" if _mouse else "", _button.property("hovered"), _behind, _outside[:3], _in[:3]))
    QMetaObject.invokeMethod(root, "sluitAlles")
    wacht(50)
klopt(not _wrong, f"Start: your own photo is round, and a new photo with the same name is shown (U112) ({_wrong[:3]})")
klopt(str(TMP / "account photo") in {path for path, _ in FakePhoto.asked}, "and it is read as a photo, by the shell itself (B638)")
opdracht.gegevens = _before
root.setProperty("gegevens", GEGEVENS)
meldingen.zet_geschiedenis([], 0)

# Several notifications at once on a small screen: the pile was higher than the screen, and the oldest cards, the urgent one that
# waits for you too, were above its upper edge (B217). What does not fit waits in the notification centre.
_long_text = ("Hi, are you coming to the meeting this afternoon? We moved it to three o'clock because the big room is taken. "
              "Bring the printed plan with you, and tell Sam that he has to be there too. See you later!")
_five = [{"id": 50 + n, "app": "Chat", "icoon": "", "kop": f"Person {n}", "tekst": _long_text, "standaard": True, "dringend": n == 1,
          "knoppen": [{"sleutel": "reply", "tekst": "Reply"}, {"sleutel": "read", "tekst": "Mark as read"}]} for n in range(1, 6)]
_room = meld_v.screen().size().height() - root.property("paneelRuimte") - 2 * meld_v.property("marge")


def _pile(cards) -> tuple[list[str], bool]:
    """Which of these cards you see, and whether all of them are on the screen, next to the taskbar."""
    meldingen.zet(cards)
    wacht(300)
    seen = [i for i in meld_v.contentItem().childItems()[0].childItems() if i.isVisible() and i.property("melding") is not None]
    names = [(m.toVariant() if hasattr(m, "toVariant") else m)["kop"] for m in (i.property("melding") for i in seen)]
    return names, 0 < meld_v.height() <= _room and all(i.y() + i.height() <= meld_v.height() for i in seen)


_piles = [_pile(_five)]
meldingen.sluit(55)
_piles.append(_pile(meldingen._lijst))
_piles.append(_pile([dict(c, tekst="", knoppen=[]) for c in _five]))
klopt(_piles == [(["Person 1", "Person 4", "Person 5"], True), (["Person 1", "Person 3", "Person 4"], True),
                 ([f"Person {n}" for n in range(1, 6)], True)],
      f"five notifications at once: as many as fit, the urgent one and the newest; close one and the next is there ({_piles}, {_room})")
meldingen.zet([])

# ------------------------------------------------------------------------------------- true black (OLED)
# Settings > Appearance > True black: bugos-theme applies the colour scheme BugOSBlack, whose window colour is pure
# black. The shell follows the system palette: the taskbar, every pop-up and the desktop are then #000000, and the
# desktop shows the true-black Dot. Light and plain dark stay exactly as they were.
from PySide6.QtGui import QPalette  # noqa: E402


def palet(venster_kleur: str, tekst: str) -> QPalette:
    pal = QPalette()
    for rol, kleur in ((QPalette.ColorRole.Window, venster_kleur), (QPalette.ColorRole.WindowText, tekst),
                       (QPalette.ColorRole.Base, venster_kleur), (QPalette.ColorRole.Text, tekst),
                       (QPalette.ColorRole.Button, venster_kleur), (QPalette.ColorRole.ButtonText, tekst)):
        pal.setColor(rol, QColor(kleur))
    return pal


def kleur(c) -> str:
    return QColor(c).name(QColor.NameFormat.HexArgb)


def vlak_van(naam: str) -> str:
    """The background of a pop-up window: the rectangle that fills it."""
    w = venster(naam)
    return kleur(w.contentItem().childItems()[0].property("color")) if w is not None else "?"


def kleuren_nu() -> dict[str, str]:
    preview = venster("windowPreview").findChild(QObject, "previewCard")
    melding = meld_v.contentItem().childItems()[0].childItems()
    return {
        "taskbar": kleur(paneel.property("balkKleur")),
        "desktop": kleur(venster("bureaublad").color()),
        **{n: vlak_van(n) for n in ("losMenu", "kalenderVenster", "meldingenCentrum", "uitlegVenster", "osdVenster",
                                    "schermKeuze")},
        "startmenu": kleur(start_v.contentItem().childItems()[0].property("color")),
        "quickmenu": kleur(snel_v.contentItem().childItems()[0].property("color")),
        "preview": kleur(preview.property("color")) if preview is not None else "?",
        "notification": kleur(melding[0].property("color")) if melding else "?",
    }


# A notification card stays (for its colour), the chosen wallpaper goes (nothing chosen: the Dot).
meldingen.zet([{"id": 40, "app": "Test", "icoon": "", "kop": "Hallo", "tekst": "", "knoppen": [], "standaard": False,
                "dringend": False}])
(TMP / "config" / "bugos" / "achtergrond").unlink()
instellingen.veranderd.emit("achtergrond")
wacht(150)
dot = ROOT / "system_files/usr/share/wallpapers/bugos/contents"
zwart_wit = "#ff000000"
oud = {"licht": "#ffffff", "donker": "#1a1b1f"}   # the pop-ups as they always were (o.vlak)
for naam, venster_kleur, tekst in (("licht", "#F2F0F0", "#16171C"), ("donker", "#0B0B0D", "#EDEEF1"),
                                   ("zwart", "#000000", "#EDEEF1")):
    instellingen.gevraagd.clear()
    app.setPalette(palet(venster_kleur, tekst))
    wacht(150)
    nu = kleuren_nu()
    label = {"licht": "light", "donker": "dark", "zwart": "true black"}[naam]
    klopt(root.property("donker") == (naam != "licht") and root.property("zwart") == (naam == "zwart"),
          f"the shell knows it is {label} from the system palette (window {venster_kleur})")
    if naam == "zwart":
        klopt(all(v == zwart_wit for v in nu.values()),
              f"true black: taskbar, desktop, start and quick menu, menus, calendar, notification centre, tooltip, "
              f"OSD, Win+P, window preview and notification are all #000000 ({[k for k, v in nu.items() if v != zwart_wit]})")
        from PySide6.QtQml import QQmlExpression  # noqa: PLC0415
        rand, hover = (kleur(QQmlExpression(engine.rootContext(), root, f"o.{k}").evaluate()[0])
                       for k in ("rand", "knopHover"))
        klopt(zwart_wit not in (rand, hover), f"true black: borders and hover stay visible on the black ({rand}, {hover})")
        klopt(root.property("achtergrondBeeld") == str(dot / "images_black/3840x2160.jpg")
              and (True, True) in instellingen.gevraagd,
              f"true black: the desktop shows the true-black Dot at once ({root.property('achtergrondBeeld')})")
    else:
        # The fixed bar in glass (the default): 85 % (the design, step 6b), with KWin's blur behind it.
        verwacht_paneel = kleur(QColor(246, 245, 245, round(0.85 * 255)) if naam == "licht"
                                else QColor(20, 21, 26, round(0.85 * 255)))
        verwacht = {"taskbar": verwacht_paneel, "desktop": kleur(venster_kleur), "startmenu": kleur(venster_kleur),
                    "quickmenu": kleur(venster_kleur)}
        verwacht.update({k: kleur(oud[naam]) for k in nu if k not in verwacht})
        klopt(nu == verwacht, f"{label}: the taskbar, desktop and every pop-up look exactly as before "
              f"({ {k: v for k, v in nu.items() if v != verwacht[k]} })")
        klopt(root.property("achtergrondBeeld") == str(dot / ("images_dark" if naam == "donker" else "images") / "3840x2160.jpg"),
              f"{label}: the desktop shows the {label} Dot ({root.property('achtergrondBeeld')})")
# From light straight to true black (both change at once): the black Dot, chosen once (no dark picture in between).
app.setPalette(palet("#F2F0F0", "#16171C"))
wacht(150)
instellingen.gevraagd.clear()
app.setPalette(palet("#000000", "#EDEEF1"))
wacht(150)
klopt(instellingen.gevraagd == [(True, True)] and root.property("achtergrondBeeld") == str(dot / "images_black/3840x2160.jpg"),
      f"light straight to true black: the black Dot, asked for once ({instellingen.gevraagd})")
# Your own photo stays your own photo with true black.
app.setPalette(palet("#000000", "#EDEEF1"))
(TMP / "config" / "bugos" / "achtergrond").write_text(str(foto) + "\n")
instellingen.veranderd.emit("achtergrond")
wacht(150)
klopt(root.property("achtergrondBeeld") == str(foto) and instellingen.gevraagd[-1] == (True, True),
      "true black: your own photo stays (the shell asks with true black, and gets your photo)")
# And back to dark: true black off in Settings (bugos-theme zwart uit) brings the dark Dot back at once.
(TMP / "config" / "bugos" / "achtergrond").unlink()
instellingen.veranderd.emit("achtergrond")
wacht(50)
app.setPalette(palet("#0B0B0D", "#EDEEF1"))
wacht(150)
klopt(not root.property("zwart") and root.property("achtergrondBeeld") == str(dot / "images_dark/3840x2160.jpg")
      and kleur(paneel.color()) != zwart_wit,
      f"true black off: the dark Dot and the usual taskbar come back at once ({root.property('achtergrondBeeld')})")
meldingen.zet([])

# ------------------------------------------------------------------------------- the controller overlay (beta)
from PySide6.QtCore import QEvent  # noqa: E402

ov = venster("controllerOverlay")


def ov_row(key):
    return item_met_naam(ov.contentItem(), "overlayRow-" + key)


def ov_rows():
    keys = []

    def walk(item):
        for c in item.childItems():
            if c.objectName().startswith("overlayRow-") and c.isVisible():
                keys.append(c.objectName()[len("overlayRow-"):])
            walk(c)
    walk(ov.contentItem())
    return keys


def ov_key(key):
    app.sendEvent(ov.findChild(QObject, "overlayKeys"), QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))
    wacht(50)


def ov_ran(*argv):
    return any(a[:len(argv)] == list(argv) for a, _k in opdracht.uitgevoerd)


klopt(ov is not None and not ov.isVisible() and ("overlay", 24) in schil.lagen and gamepads.enabled
      and not gamepads.holdMode, "controller overlay: its own layer (above games), hidden; the controllers are read, "
                                 "press to open (the default)")
root.sluitAlles()
wacht(50)
opdracht.uitgevoerd.clear()
gamepads.guide.emit()
wacht(150)
klopt(ov.isVisible() and root.property("open") == "controller" and gamepads.grabbed and gamepads.grabs[-1] is True
      and ov_ran("bugos-start-data", "--snel"),
      "Guide: the overlay opens over the game, takes the controllers and reads volume and game mode")
klopt(ov_rows() == ["volume", "clip", "screenshot", "gamemode"],
      f"overlay: Volume, Save clip, Screenshot, Game mode; no Brightness without a display that has one, no Close game "
      f"without a game ({ov_rows()})")
klopt(ov_row("volume").property("chosen"), "overlay: Volume is chosen first")
if FOTO:
    ov.grabWindow().save(f"{FOTO}/controller-overlay.png")
opdracht.uitgevoerd.clear()
gamepads.navigate.emit("right")
wacht(50)
klopt(ov_ran("bugos-start-data", "--zet", "volume", "45"), "D-pad right: volume up 5 (bugos-start-data --zet)")
for _ in range(3):
    gamepads.navigate.emit("down")
wacht(50)
klopt(ov_row("gamemode").property("chosen"), "D-pad down: down the rows")
gamepads.accept.emit()
wacht(50)
klopt(ov_ran("bugos-start-data", "--zet", "spel", "aan") and ov.isVisible(), "A on Game mode: turns it on, stays open")
gamepads.navigate.emit("down")
wacht(50)
klopt(ov_row("volume").property("chosen"), "down from the last row: back to the first")
gamepads.back.emit()
wacht(50)
klopt(not ov.isVisible() and not gamepads.grabbed, "B: closed, the controllers go back to the game")
opdracht.uitgevoerd.clear()
gamepads.navigate.emit("right")
gamepads.accept.emit()
wacht(50)
klopt(not ov_ran("bugos-start-data", "--zet"), "closed: the D-pad and A are the game's, not the overlay's")

# Save clip and Screenshot (bugos-captures; the screenshot after the overlay is gone).
gamepads.guide.emit()
wacht(100)
gamepads.navigate.emit("down")
gamepads.accept.emit()
wacht(50)
klopt(ov_ran("bugos-captures", "replay") and not ov.isVisible(), "Save clip: bugos-captures replay, and closed")
gamepads.guide.emit()
wacht(100)
gamepads.navigate.emit("down")
gamepads.navigate.emit("down")
opdracht.uitgevoerd.clear()
gamepads.accept.emit()
wacht(100)
klopt(not ov.isVisible() and not ov_ran("bugos-captures", "screenshot"), "Screenshot: the overlay closes first")
wacht(500)
klopt(ov_ran("bugos-captures", "screenshot"), "Screenshot: then bugos-captures screenshot, without the overlay in it")

# Brightness where the display has one; the battery of the PC and the controller.
SNEL["helderheid"], SNEL["batterij"] = 70, 81
gamepads.set_battery(55)
gamepads.guide.emit()
wacht(150)
battery = item_met_naam(ov.contentItem(), "overlayBattery")
klopt(ov_rows()[:2] == ["volume", "brightness"] and battery is not None and battery.property("text") == "PC 81%  ·  Controller 55%",
      f"overlay: Brightness when the display has one; the battery of the PC and the controller "
      f"({ov_rows()}, {battery.property('text') if battery else None})")
ov_key(Qt.Key.Key_Escape)
klopt(not ov.isVisible(), "Esc closes it too")
del SNEL["helderheid"], SNEL["batterij"]

# Steam in front: its own overlay is in charge.
root.setProperty("frontWindow", {"appId": "steam_app_1158310", "pid": 4100, "title": "Hearts of Iron IV"})
gamepads.guide.emit()
wacht(100)
klopt(not ov.isVisible(), "Steam's game in front: the Guide button is Steam's (its overlay)")
root.setProperty("frontWindow", {"appId": "hoi4", "pid": 777, "title": "Hearts of Iron IV"})
gamepads.guide.emit()
wacht(100)
klopt(not ov.isVisible(), "a non-Steam game started from Steam: Steam's overlay too")

# Close game: a game in front; A once asks, A again closes it.
root.setProperty("frontWindow", {"appId": "org.libretro.RetroArch", "pid": 4242, "title": "RetroArch"})
gamepads.guide.emit()
wacht(150)
klopt(ov.isVisible() and ov_rows()[-1] == "close", f"a game in front: Close game is the last row ({ov_rows()})")
gamepads.navigate.emit("up")
gamepads.accept.emit()
wacht(50)
texts = []


def collect(item):
    for c in item.childItems():
        if c.property("text"):
            texts.append(c.property("text"))
        collect(c)


collect(ov_row("close"))
klopt(ov.isVisible() and "Press A again to close" in texts, f"Close game: A once asks again ({texts})")
gamepads.accept.emit()
wacht(50)
klopt(not ov.isVisible() and not gamepads.grabbed, "Close game: A again closes the overlay and the game's window")
ov_key(Qt.Key.Key_Escape)

# The Guide button again closes it; Settings turns it off or to a long press at once.
gamepads.guide.emit()
wacht(100)
gamepads.guide.emit()
wacht(100)
klopt(not ov.isVisible(), "Guide while it is open: closed")
(TMP / "config" / "bugos" / "controller-overlay").write_text('{"on": false, "hold": true}\n')
instellingen.veranderd.emit("controller-overlay")
wacht(50)
gamepads.guide.emit()
wacht(100)
klopt(not gamepads.enabled and gamepads.holdMode and not ov.isVisible(),
      "Settings: overlay off: no controller read and the Guide button does nothing; Hold is passed on")
(TMP / "config" / "bugos" / "controller-overlay").write_text('{"on": true, "hold": false}\n')
instellingen.veranderd.emit("controller-overlay")
wacht(50)
klopt(gamepads.enabled and not gamepads.holdMode, "Settings: on again, press")
root.setProperty("frontWindow", None)

# Alt+F4 on the desktop (2026-12-18): KWin closes the active layer surface, and LayerShellQt then closes the window.
# The desktop went black and the taskbar stopped working. Now the shell windows stay, and the desktop and the taskbar
# open the shut-down choice, like Alt+F4 on the Windows desktop; an open menu just closes.
_bb_f4, _pn_f4, _start_f4 = venster("bureaublad"), venster("paneel"), venster("startVenster")
for _naam_f4, _w_f4 in (("desktop", _bb_f4), ("taskbar", _pn_f4)):
    opdracht.uitgevoerd.clear()
    _w_f4.close()
    wacht()
    klopt(_w_f4.isVisible() and (["bugos-start-data", "--aan-uit", "kiezen"], "") in opdracht.uitgevoerd,
          f"Alt+F4 on the {_naam_f4}: it stays, and the shut-down choice opens ({opdracht.uitgevoerd})")
# KWin does not close a desktop or a taskbar (B746): then only its shortcut service says that Alt+F4 was pressed.
opdracht.uitgevoerd.clear()
schil.closeKey.emit()
wacht()
klopt(opdracht.uitgevoerd == [(["bugos-start-data", "--aan-uit", "kiezen"], "")],
      f"Alt+F4, told by the shortcut service: the shut-down choice opens ({opdracht.uitgevoerd})")
root.setProperty("open", "start")
wacht()
opdracht.uitgevoerd.clear()
_start_f4.close()
wacht()
klopt(not _start_f4.isVisible() and root.property("open") == "" and _bb_f4.isVisible() and _pn_f4.isVisible()
      and not opdracht.uitgevoerd, "Alt+F4 in the start menu: the menu closes, nothing else")
_start_data_f4 = (ROOT / "system_files/usr/bin/bugos-start-data").read_text()
klopt('"kiezen": ("org.kde.LogoutPrompt", "/LogoutPrompt", "org.kde.LogoutPrompt", "promptAll")' in _start_data_f4,
      "bugos-start-data --aan-uit kiezen: Plasma's shut-down screen with every choice")

# A monitor with a notification on it goes away (the dock, a TV that goes off): KWin closes the window of the cards. It has
# to open again, on a monitor that is left. It stayed 'visible' without a window: with an urgent card, which waits for you,
# no notification of any program was shown any more until you signed in again (B195).
meldingen.zet([{"id": 90, "app": "Disks", "icoon": "", "kop": "Disk is failing", "tekst": "", "knoppen": [],
                "standaard": False, "dringend": True}])
wacht()
_cards, _shown = venster("meldingVenster"), []
_cards.visibleChanged.connect(lambda *_: _shown.append(_cards.isVisible()))
klopt(_cards.isVisible(), "an urgent notification is on the screen")
_cards.close()
wacht(600)
klopt(_shown == [False, True], f"KWin closes the notifications with their monitor: they open again ({_shown})")
_cards.close()
meldingen.zet([])
wacht(600)
klopt(not _cards.isVisible(), "no card any more: they stay away")

# Big letters (Settings > Accessibility), turned on while the desktop runs: every text of the shell grows, at once, and
# still has its place. Notifications, the calendar, right-click menus, tooltips and the names on the desktop had a size of
# their own, and the rest only grew after you signed in again (B206).
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtQml import QQmlExpression  # noqa: E402


def written(*names) -> dict:
    """{(window, number, text): (letter size, place, inside the window)} of what these windows show; the place is that of
    the letters, without the room around them. A time is always 0:00: the clock goes on while this test runs."""
    out = {}

    def walk(item, name, clip):
        if not item.isVisible() or item.opacity() == 0:
            return
        if item.clip():
            clip = clip.intersected(item.mapRectToScene(QRectF(0, 0, item.width(), item.height())))
        text = item.property("text")
        if item.metaObject().className().startswith("QQuickText") and text and not clip.isEmpty():
            wide, high = min(item.property("contentWidth"), item.width()), item.property("contentHeight")
            across, down = divmod(int(QQmlExpression(engine.rootContext(), item, "1000 * effectiveHorizontalAlignment + "
                                                     "verticalAlignment").evaluate()[0]), 1000)
            left = {4: (item.width() - wide) / 2, 2: item.width() - wide}.get(across, 0)
            top = {128: (item.height() - high) / 2, 64: item.height() - high}.get(down, 0)
            place = item.mapRectToScene(QRectF(left, top, wide, high))
            if place.intersects(clip):
                out[name, sum(1 for k in out if k[0] == name), re.sub(r"\d{1,2}:\d\d", "0:00", str(text))] = (
                    item.property("font").pixelSize(), place, whole.adjusted(-1, -1, 1, 1).contains(place))
        for child in item.childItems():
            walk(child, name, clip)
    for name in names:
        w = venster(name)
        if w is not None and w.isVisible():
            whole = QRectF(0, 0, w.width(), w.height())
            walk(w.contentItem(), name, whole)
    return out


def every_text() -> dict:
    """What the shell shows in every part of it that has text, one menu after the other."""
    root.sluitAlles()
    meldingen.zet_geschiedenis([_card], 1)
    roep(root, "uitlegBij", "Files, two windows", 300, None, None, None)
    wacht(700)
    osd.toon("audio-volume-high", "", 40)
    wacht(150)
    out = written("paneel", "bureaublad", "meldingVenster", "osdVenster", "uitlegVenster")
    roep(root, "uitlegBij", "", 0, None, None, None)
    roep(root, "toon", "kalender", None)
    wacht(250)
    out |= written("kalenderVenster", "meldingenCentrum")
    roep(root, "paneelMenu", None, 400)
    wacht(250)
    out |= written("losMenu")
    root.sluitAlles()
    gamepads.guide.emit()
    wacht(250)
    out |= written("controllerOverlay")
    gamepads.guide.emit()
    wacht()
    return out


_card = {"id": 95, "app": "Mail", "icoon": "", "kop": "Lunch?", "tekst": "See you at twelve", "standaard": True, "dringend": False,
         "knoppen": [{"sleutel": "reply", "tekst": "Reply"}, {"sleutel": "later", "tekst": "Later"}], "tijd": "11:58"}
meldingen.zet([_card])
_normal = every_text()
kde_globaal.zet(points=15)
_big = every_text()
kde_globaal.zet(points=10)
_again = every_text()
_parts = {"paneel", "bureaublad", "meldingVenster", "osdVenster", "uitlegVenster", "kalenderVenster", "meldingenCentrum", "losMenu",
          "controllerOverlay"}
klopt({k[0] for k in _normal} == _parts and set(_big) == set(_normal),
      f"Big letters: every part of the shell shows the same texts ({_parts - {k[0] for k in _normal}}, {sorted(set(_big) ^ set(_normal))[:6]})")
_small = sorted({(k[0], k[2][:24], _normal[k][0], _big[k][0]) for k in _normal if k in _big and _big[k][0] < 1.4 * _normal[k][0]})
klopt(not _small, f"Big letters: every text of the shell grows while it runs ({len(_small)} do not: {_small[:8]})")
klopt({k: v[0] for k, v in _again.items()} == {k: v[0] for k, v in _normal.items()}, "Big letters off: every text as it was")
for _words, _what in ((_normal, "normal letters"), (_big, "Big letters")):
    _over = [(a[0], a[2], b[2]) for a in _words for b in _words if a[0] == b[0] and a[1] < b[1]
             and (lambda r: r.width() > 2 and r.height() > 4)(_words[a][1].intersected(_words[b][1]))]
    _off = [(k[0], k[2]) for k, v in _words.items() if not v[2]]
    klopt(not _over and not _off, f"{_what}: no text over another one or outside its window ({_over[:5]}, {_off[:5]})")
_fixed = [f"{p.name}: {m}" for p in sorted(SHELL.glob("*.qml")) for m in re.findall(r"font\.(?:pixel|point)Size: *[0-9.]+", p.read_text())]
klopt(not _fixed, f"no text of the shell has a size of its own ({_fixed[:6]})")
meldingen.zet([])
meldingen.zet_geschiedenis([], 0)
wacht()

# A contrast theme (Settings > Accessibility): every text stands off what is drawn behind it by at least 7:1 (WCAG AAA), also
# what is on the accent. That is light in three of the four themes, and white on it was 1.4:1 (B230).
def strength(front: QColor, back: QColor) -> float:
    """The contrast of a colour on another one (WCAG): 1 is invisible, 21 is black on white."""
    a = front.alphaF()
    mixed = [a * x + (1 - a) * y for x, y in zip(front.getRgbF()[:3], back.getRgbF()[:3])]
    light = [sum(w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for w, v in zip((0.2126, 0.7152, 0.0722), c))
             for c in (mixed, back.getRgbF()[:3])]
    return (max(light) + 0.05) / (min(light) + 0.05)


def stacked(item) -> list:
    """The children of an item, the lowest one first (a button's background has z -1)."""
    return [c for _z, _n, c in sorted((c.z(), n, c) for n, c in enumerate(item.childItems()))]


def behind(item) -> QColor | None:
    """The colour of the last solid thing drawn behind the middle of this item."""
    spot = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))

    def solid(i):
        c, at = i.property("color"), i.mapFromScene(spot)
        return c if (isinstance(c, QColor) and i.property("text") is None and c.alphaF() > 0.9 and i.isVisible() and i.opacity() > 0.9
                     and 0 <= at.x() <= i.width() and 0 <= at.y() <= i.height()) else None

    def last_in(i):
        return next((c for x in reversed(stacked(i)) if (c := last_in(x))), None) or solid(i)
    child, parent = item, item.parentItem()
    while parent is not None:
        around = stacked(parent)
        found = next((c for i in reversed(around[:around.index(child)]) if (c := last_in(i))), None) or solid(parent)
        if found:
            return found
        child, parent = parent, parent.parentItem()
    return None


def letters_and_icons(name: str) -> list:
    """What a window shows in one colour, texts and line icons: (the item, what it is, its colour)."""
    out, todo = [], [venster(name).contentItem()]
    while todo:
        i = todo.pop()
        if not i.isVisible() or i.opacity() == 0:
            continue
        todo.extend(i.childItems())
        if i.metaObject().className().startswith("QQuickImage"):
            if icon := re.search(r"image://icon/([^?]+)\?\w+=([0-9a-f]{6})$", i.property("source").toString()):
                out.append((i, "icon " + icon[1], QColor("#" + icon[2])))
            continue
        text, colour = i.property("text"), i.property("color")
        if isinstance(text, str) and text.strip() and isinstance(colour, QColor) and i.width() > 0:
            out.append((i, text.strip(), colour))
    return out


def menu_outlines() -> dict:
    """The menu of an app in the tray while you are on Quit: of each entry how thick the line around it is, and how well you see it."""
    roep(root, "vakMenu", None, 900, "a")
    wacht()
    los.setProperty("gekozen", 2)
    wacht()
    out, todo = {}, [los.contentItem()]
    while todo:
        i = todo.pop()
        todo.extend(i.childItems())
        if i.property("here") is not None and i.isVisible():
            thick, line, under = (QQmlExpression(engine.rootContext(), i, e).evaluate()[0] for e in ("border.width", "border.color", "color"))
            out[i.parentItem().property("modelData")["tekst"]] = (thick, round(strength(QColor(line), QColor(under)), 1) if thick else 0)
    roep(los, "sluit")
    wacht()
    return out


_theme_palette = app.palette()
klopt((_lines := menu_outlines()) == {"Openen": (0, 0), "Stoppen": (0, 0)}, f"the entry of a menu that you are on has no line around it ({_lines})")
for _theme in ("aquatic", "desert", "dusk", "night-sky"):
    root.setProperty("contrast", _theme)
    app.setPalette(palet(*(kleur(QQmlExpression(engine.rootContext(), root, f"o.{k}").evaluate()[0]) for k in ("achter", "tekst"))))
    meldingen.zet_geschiedenis([_card], 3)
    wacht(150)
    _seen, _weak = 0, []
    for _part, _open in (("paneel", ""), ("kalenderVenster", "kalender"), ("snelVenster", "snel"), ("snelVenster", "edit"),
                         ("startVenster", "start")):
        if _open:
            roep(root, "toon", "snel" if _open == "edit" else _open, None)
            wacht(100)
            snel.setProperty("bewerken", _open == "edit")
            wacht(250)
        for _item, _what, _colour in letters_and_icons(_part):
            if (_back := behind(_item)) is not None:
                _seen += 1
                if (_much := strength(_colour, _back)) < (4.5 if _what.startswith("icon ") else 7):
                    _weak.append((_open or "taskbar", _what[:20], _colour.name(), _back.name(), round(_much, 1)))
        root.sluitAlles()
        wacht()
    # Not a text: the round handle of the switch of Do not disturb, on and off. And the number of icons you drag.
    _switch = venster("meldingenCentrum").findChild(QObject, "nietStorenKnop")
    for _on in (True, False):
        meldingen.set_do_not_disturb(_on)
        wacht()
        if (_much := strength(_switch.childItems()[1].property("color"), _switch.property("color"))) < 3:
            _weak.append(("switch", "on" if _on else "off", round(_much, 1)))
    _badge = venster("bureaublad").findChild(QObject, "bureaubladSleepAantal")
    if (_much := strength(_badge.childItems()[0].property("color"), _badge.property("color"))) < 7:
        _weak.append(("desktop", "the number you drag", round(_much, 1)))
    # B711: the name of an icon of the desktop lies on a solid colour, not on the wallpaper, and a chosen icon is one solid surface.
    _icon = next(i for i in pictogrammen.childItems() if i.objectName().startswith("pictogram:"))
    _name = next(c for c in _icon.childItems() if c.property("text"))
    for _what, _chosen in (("the name of an icon", []), ("the icon that is chosen", [_icon.property("fileName")])):
        pictogrammen.setProperty("selectie", _chosen)
        wacht()
        _surface = next((c for c in reversed(_icon.childItems()[:_icon.childItems().index(_name)])
                         if c.isVisible() and isinstance(c.property("color"), QColor) and c.property("color").alphaF() == 1), None)
        if _surface is None or strength(_name.property("color"), _surface.property("color")) < 7:
            _weak.append(("desktop", _what, _name.property("color").name(), _surface and _surface.property("color").name()))
    pictogrammen.setProperty("selectie", [])
    klopt(_seen > 80 and not _weak, f"{_theme}: every text of the shell is at least 7:1, every icon 4.5:1 "
                                    f"({_seen} of them; too weak: {_weak[:12]})")
    # B691: that soft surface is nearly the colour of the menu here, so the entry that you are on has a line around it too.
    _lines = menu_outlines()
    klopt(_lines.pop("Openen") == (0, 0) and _lines["Stoppen"][0] == 2 and _lines["Stoppen"][1] >= 4.5,
          f"{_theme}: a menu shows the entry that you are on with a line around it (thick, contrast: {_lines})")
    # B304: the bar has the colour of the theme, solid, whatever you chose as its background, with the lines and marks of it.
    _own = {kleur(QQmlExpression(engine.rootContext(), root, f"o.{k}").evaluate()[0]): k for k in ("tekst2", "accent", "rand", "vlak")}
    _bars = {}
    for _kind in ("vast", "zwevend", "dock"):
        for _choice in ("translucent", "opaque"):
            taakbalk(stijl=_kind, achtergrond=_choice)
            _bars[_kind, _choice] = (*(_own.get(c := kleur(p_(k)), c) for k in ("balkKleur", "randKleur", "actiefKleur", "openKleur")),
                                     laatste(schil.vervaagd)[1])
    taakbalk()
    klopt(set(_bars.values()) == {("vlak", "rand", "accent", "tekst2", False)}, f"{_theme}: the bar has its colours ({_bars})")
root.setProperty("contrast", "")
app.setPalette(_theme_palette)
meldingen.zet_geschiedenis([], 0)
wacht()

# The same shell on two monitors, in its own process: offscreen Qt gets its screens when it starts.
import subprocess  # noqa: E402

(TMP / "two-monitors.json").write_text(json.dumps({"screens": [
    {"name": n, "x": x, "y": 0, "width": 1280, "height": 800, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}
    for n, x in (("DP-1", 0), ("DP-2", 1280))]}))
_two = subprocess.run([sys.executable, __file__, "--two-monitors"], capture_output=True, text=True, timeout=90,
                      env=dict(os.environ, QT_QPA_PLATFORM=f"offscreen:configfile={TMP / 'two-monitors.json'}", BUGOS_SHELL_FOTO=""))
print(_two.stdout, end="")
klopt(_two.returncode == 0, "two monitors: every check above" + ("" if _two.returncode == 0 else f" ({_two.stderr[-600:]})"))
# And on what is left of a 1280x720 screen at 150 % and of a portrait monitor at 200 %.
_small_screens = {}
for _n, _w, _h in (("853x480", 853, 480), ("540x960", 540, 960)):
    (TMP / f"{_n}.json").write_text(json.dumps({"screens": [{"name": _n, "x": 0, "y": 0, "width": _w, "height": _h, "logicalDpi": 96,
                                                             "logicalBaseDpi": 96, "dpr": 1}]}))
    _small_screens[_n] = subprocess.Popen(
        [sys.executable, __file__, "--small-screen"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env=dict(os.environ, QT_QPA_PLATFORM=f"offscreen:configfile={TMP / _n}.json", BUGOS_SHELL_FOTO=""))
for _n, _process in _small_screens.items():
    _out, _err = _process.communicate(timeout=90)
    print(_out, end="")
    klopt(_process.returncode == 0, f"{_n}: every check above" + ("" if _process.returncode == 0 else f" ({_err[-600:]})"))
(TMP / "scaled.json").write_text(json.dumps({"screens": [
    {"name": "DP-1", "x": 0, "y": 0, "width": 1920, "height": 1200, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
_two = subprocess.run([sys.executable, __file__, "--scaled"], capture_output=True, text=True, timeout=90,
                      env=dict(os.environ, QT_QPA_PLATFORM=f"offscreen:configfile={TMP / 'scaled.json'}", QT_SCALE_FACTOR="1.5", BUGOS_SHELL_FOTO=""))
print(_two.stdout, end="")
klopt(_two.returncode == 0, "a screen at 150 %: every check above" + ("" if _two.returncode == 0 else f" ({_two.stderr[-600:]})"))

# Whatever opens a window for the user (an app from Start or the desktop, a page of Settings, a file, Show in Files) goes
# with a start token: without one KWin leaves the window of a program that is already open behind the others (B191).
opdracht.opened.clear()
for _signal, _args in ((startmenu.start, ("/usr/share/applications/org.kde.kate.desktop",)), (startmenu.start, ("instelling:scherm#hdr",)),
                       (startmenu.appActie, ("/usr/share/applications/firefox.desktop", "new-window")),
                       (startmenu.openBestand, ("/home/x/brief.odt",)), (startmenu.verwijderApp, ("org.mozilla.firefox",)),
                       (snel.open, ("instellingen",))):
    _signal.emit(*_args)
    wacht()
QMetaObject.invokeMethod(root, "openBestand", Q_ARG("QVariant", "/home/x/Desktop/Chat.desktop"))
_opened = [(a[1:], app_id) for a, app_id in opdracht.opened]
klopt(_opened == [(["--start", "/usr/share/applications/org.kde.kate.desktop"], "org.kde.kate"),
                  (["--start", "instelling:scherm#hdr"], "bugos-settings"),
                  (["--actie", "/usr/share/applications/firefox.desktop", "new-window"], "firefox"),
                  (["--open", "/home/x/brief.odt"], ""), (["--verwijder", "org.mozilla.firefox"], ""),
                  (["--start", "instelling:start"], "bugos-settings"), (["--start", "/home/x/Desktop/Chat.desktop"], "Chat")],
      f"what you open comes to the front: a start token, with the name of the app ({_opened})")
klopt(not opdracht.without_token, f"nothing in this whole test opened a window without a start token ({opdracht.without_token[:4]})")

root.setProperty("open", "")
_sm_stijl.write_text(json.dumps({"below_pinned": "all", "all_apps_view": "list"}))
instellingen.veranderd.emit("start-menu")
_begin, _fits = startmenu.findChild(QObject, "begin"), []
for _apps in (GEGEVENS["apps"][:1] + _extra, GEGEVENS["apps"][:1]):
    root.setProperty("gegevens", dict(GEGEVENS, apps=_apps, favorieten=GEGEVENS["apps"][:1], recent=[]))
    wacht(900)
    _fits.append(_begin.property("contentHeight") <= _begin.property("height") + 1)
klopt(_fits == [False, True] and not start_v.isVisible() and not _moving(),
      f"rest: Start is closed and gets data for which it needs no scroll bar any more: nothing keeps moving ({_fits}, {_moving()})")
for _which, _window, _button in (("start", start_v, "aanUitKnop"), ("snel", snel_v, "tandwiel")):
    root.setProperty("open", _which)
    wacht()
    _item = _window.findChild(QObject, _button)
    QTest.mouseMove(_window, QPoint(1, 1))
    wacht()
    QTest.mouseMove(_window, _item.mapToScene(QPointF(_item.width() / 2, _item.height() / 2)).toPoint())
    wacht(900)
    _tip = next((x for x in engine.findChildren(QObject) if x.metaObject().className().startswith("ToolTip_")), None)
    _shown = bool(_tip and _tip.property("visible"))
    root.setProperty("open", "")
    wacht(400)
    klopt(_shown and not _tip.property("visible") and not _moving(),
          f"rest: a menu that closes under its tooltip: nothing keeps moving ({_which}, {_shown}, {_moving()})")

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.stdout.flush()
# Meteen stoppen: anders ruimt Python de nep-onderdelen op terwijl de QML er nog naar kijkt (alleen ruis in het log).
os._exit(1 if fouten else 0)
