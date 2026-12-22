#!/usr/bin/env python3
"""Photos of the BugOS desktop for the website, without KWin and without a graphics card.

KWin 6.8 does not start on a machine without a render device (a cloud computer, a CI runner), so desktop.sh cannot
take a real screenshot there. This script puts the desktop together from the real parts instead:

  - the BugOS shell (system_files/usr/share/bugos/shell: wallpaper, taskbar, start menu, quick menu), loaded with
    stand-ins for the C++ side of bugos-shell and drawn offscreen at 1440x900, scale 2;
  - the start menu data from the real bugos-start-data, in a demo home with English names;
  - a window with the BugOS title bar (the Aurorae theme, drawn by tools/aurorae/preview.py) around a screenshot of
    an app (for example the Store shot from studio.py).

Run it inside the BugOS image, so the KDE QML modules, icons and fonts are the real ones:

  docker run --rm -v "$PWD:/repo:ro" -v "$OUT:/out" -e LANG=en_US.UTF-8 --entrypoint /usr/bin/python3 \
      ghcr.io/253ugursahin/bugos:latest /repo/tools/screenshots/shell_photo.py light /out \
      --app /repo/website/assets/store-light.webp --title "BugOS Store"

It writes <out>/desktop-<theme>.png (the whole screen with the start menu open), plus startmenu-<theme>.png and
quickmenu-<theme>.png (each menu over its corner of the wallpaper).

With --bar NAME it only photographs the taskbar: <out>/bar-NAME-<theme>.png, the edge of the screen with the bar over
the wallpaper, for the choices of Settings > Taskbar given with --taskbar (the JSON of ~/.config/bugos/taakbalkstijl,
e.g. '{"stijl": "zwevend"}'). With auto-hide the bar is first left alone until it slid away (bar-NAME-hidden-...),
then the pointer touches the edge of the screen and it comes back (bar-NAME-<theme>.png). --open adds apps that are
open but not in front (a grey dot), --true-black the OLED palette.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SYS = REPO / "system_files"
SHELL = SYS / "usr/share/bugos/shell"
W, H, SCALE = 1440, 900, 2

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("theme", choices=("light", "dark"))
ap.add_argument("out", type=Path)
ap.add_argument("--app", type=Path, help="screenshot of the app window's contents (at scale 2)")
ap.add_argument("--title", default="BugOS Store")
ap.add_argument("--running", default="bugos-store.desktop",
                help="the app whose window is open (and in front), as its .desktop name; it shows as open on the taskbar")
ap.add_argument("--open", default="", help="more open apps (not in front), as .desktop names, comma separated")
ap.add_argument("--bar", default="", help="only photograph the taskbar, saved as bar-<BAR>-<theme>.png")
ap.add_argument("--taskbar", default="{}", help="the taskbar choices (JSON, as ~/.config/bugos/taakbalkstijl)")
ap.add_argument("--true-black", action="store_true", help="the true black (OLED) palette, with --bar and dark")
args = ap.parse_args()
DARK = args.theme == "dark"

# --- A demo home: English names, a few recent files, the taskbar and the browser like a fresh BugOS -------------
HOME = Path(tempfile.mkdtemp(prefix="bugos-photo-"))
DATA = HOME / "extra"   # extra .desktop files and icons for the Flathub apps (not installed in the image)
docs = HOME / "Documents"
docs.mkdir()
for f in (REPO / "tools/screenshots/demo").iterdir():
    shutil.copy(f, docs / f.name)
(HOME / "Desktop").mkdir()
cfg = HOME / ".config"
(cfg / "bugos").mkdir(parents=True)
(cfg / "bugos/browser").write_text("org.mozilla.firefox\n")
(cfg / "bugos/taakbalkstijl").write_text(args.taskbar)
(cfg / "bugos/taakbalk").write_text(json.dumps([
    "applications:bugos-files.desktop", "applications:org.mozilla.firefox.desktop",
    "applications:bugos-store.desktop", "applications:bugos-settings.desktop",
]))
recent = ['<?xml version="1.0" encoding="UTF-8"?>', '<xbel version="1.0">']
for i, name in enumerate(("Energy bill November.pdf", "Shopping list.odt", "Bugie's recipes.odt", "Birthdays.ods")):
    href = "file://" + str(docs / name).replace(" ", "%20").replace("'", "%27")
    recent.append(f'<bookmark href="{href}" modified="2026-12-0{8 - i}T10:00:00Z" visited="2026-12-0{8 - i}T10:00:00Z"/>')
recent.append("</xbel>")
(HOME / ".local/share").mkdir(parents=True)
(HOME / ".local/share/recently-used.xbel").write_text("\n".join(recent))

FLATHUB = {  # id: (name, comment, categories)
    "org.mozilla.firefox": ("Firefox", "Web browser", "Network;WebBrowser;"),
    "org.libreoffice.LibreOffice": ("LibreOffice", "Letters, spreadsheets and presentations", "Office;"),
    "org.videolan.VLC": ("VLC media player", "Plays every movie and music file", "AudioVideo;Player;"),
    "com.valvesoftware.Steam": ("Steam", "Games", "Game;"),
}
ICONS = Path("/usr/share/bugos/store-icons")
(DATA / "applications").mkdir(parents=True)
(DATA / "icons/hicolor/128x128/apps").mkdir(parents=True)
for app_id, (name, comment, cats) in FLATHUB.items():
    icon = ICONS / f"{app_id}.png"
    if icon.is_file():
        shutil.copy(icon, DATA / f"icons/hicolor/128x128/apps/{app_id}.png")
    (DATA / f"applications/{app_id}.desktop").write_text(
        f"[Desktop Entry]\nType=Application\nName={name}\nComment={comment}\nIcon={app_id}\nExec=true\n"
        f"Categories={cats}\n")

os.environ.update({
    "HOME": str(HOME), "XDG_CONFIG_HOME": str(cfg), "XDG_DATA_HOME": str(HOME / ".local/share"),
    "XDG_DATA_DIRS": f"{DATA}:/usr/local/share:/usr/share", "QT_QPA_PLATFORM": "offscreen",
    "QT_SCALE_FACTOR": str(SCALE), "QML_XHR_ALLOW_FILE_READ": "1", "USER": "bugie",
})
screen = HOME / "screen.json"
screen.write_text(json.dumps({"screens": [{"name": "eDP-1", "x": 0, "y": 0, "width": W * SCALE,
                                           "height": H * SCALE, "logicalDpi": 96, "logicalBaseDpi": 96,
                                           "dpr": 1}]}))
os.environ["QT_QPA_PLATFORM"] = f"offscreen:configfile={screen}"


def start_data() -> dict:
    """The real bugos-start-data, then the pins of a BugOS that has been used for a while (Flathub apps too)."""
    out = subprocess.run([sys.executable, str(SYS / "usr/bin/bugos-start-data")], capture_output=True, text=True,
                         env=os.environ | {"QT_QPA_PLATFORM": "offscreen"}, check=True).stdout
    d = json.loads(out)
    d["gebruiker"]["naam"] = "Bugie"
    by_id = {a["id"]: a for a in d["apps"]}
    pins = ["org.mozilla.firefox.desktop", "bugos-files.desktop", "bugos-store.desktop", "bugos-settings.desktop",
            "org.libreoffice.LibreOffice.desktop", "org.videolan.VLC.desktop", "com.valvesoftware.Steam.desktop",
            "bugos-help.desktop"]
    d["favorieten"] = [dict(by_id[p], vastgezet=True) for p in pins if p in by_id]
    return d


GEGEVENS = start_data()


def task_list_stand_in() -> Path:
    """A stand-in for KDE's org.kde.taskmanager, for the task list on the taskbar (Takenlijst.qml).

    The real TasksModel reads the open windows from KWin, and there is no KWin here; it would only show the pinned
    apps. This one shows the pinned apps too, with --running as an open window in front (the line under its icon).
    Returns the folder to put first in the QML import path."""
    folder = HOME / "qml"
    module = folder / "org/kde/taskmanager"
    module.mkdir(parents=True)
    apps = {}
    for dirs in (DATA / "applications", SYS / "usr/share/applications", Path("/usr/share/applications")):
        for f in sorted(dirs.glob("*.desktop")):
            entry = {}
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("[") and line != "[Desktop Entry]":
                    break
                key, _, value = line.partition("=")
                entry.setdefault(key.strip(), value.strip())
            apps.setdefault(f"applications:{f.name}", {"name": entry.get("Name", ""), "icon": entry.get("Icon", "")})
    (module / "qmldir").write_text("module org.kde.taskmanager\nTasksModel 1.0 TasksModel.qml\n"
                                   "VirtualDesktopInfo 1.0 VirtualDesktopInfo.qml\nActivityInfo 1.0 ActivityInfo.qml\n")
    (module / "VirtualDesktopInfo.qml").write_text("import QtQuick\nQtObject { property var currentDesktop: 'desktop-1' }\n")
    (module / "ActivityInfo.qml").write_text("import QtQuick\nQtObject { property string currentActivity: 'activity-1' }\n")
    (module / "TasksModel.qml").write_text("""import QtQuick

ListModel {
    enum GroupMode { GroupDisabled, GroupApplications }
    enum SortMode { SortDisabled, SortManual }
    property int groupMode
    property int sortMode
    property bool separateLaunchers
    property bool launchInPlace
    property bool filterByVirtualDesktop
    property bool filterByScreen
    property bool filterByActivity
    property var virtualDesktop
    property string activity
    property var launcherList: []
    readonly property var apps: __APPS__
    readonly property string running: __RUNNING__
    readonly property var others: __OPEN__
    function fill() {
        clear()
        if (objectName !== "takenModel")
            return   // the model of every window and the one for smart hiding: no windows here
        for (const url of launcherList) {
            const app = apps[url] || { name: "", icon: "" }
            const open = url === running || others.indexOf(url) >= 0
            append({ display: app.name, decoration: app.icon, IsLauncher: !open, IsActive: url === running,
                     LauncherUrlWithoutIcon: url, ChildCount: open ? 1 : 0, AppName: app.name })
        }
    }
    onLauncherListChanged: fill()
    Component.onCompleted: fill()
    function makeModelIndex(i) { return i }
    function requestNewInstance(i) {}
    function requestActivate(i) {}
    function requestToggleMinimized(i) {}
    function requestClose(i) {}
}
""".replace("__APPS__", json.dumps(apps)).replace("__RUNNING__", json.dumps(f"applications:{args.running}"))
       .replace("__OPEN__", json.dumps([f"applications:{a}" for a in args.open.split(",") if a])))
    # Kirigami's icon, for the task list, when the KDE QML modules are not here (outside the BugOS image): the same
    # icons through image://icon.
    from PySide6.QtCore import QLibraryInfo  # noqa: PLC0415
    qml_dirs = [Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.QmlImportsPath)), Path("/usr/lib64/qt6/qml"),
                Path("/usr/lib/x86_64-linux-gnu/qt6/qml")]
    if not any((d / "org/kde/kirigami").is_dir() for d in qml_dirs):
        kirigami = folder / "org/kde/kirigami"
        kirigami.mkdir(parents=True)
        (kirigami / "qmldir").write_text("module org.kde.kirigami\nIcon 2.0 Icon.qml\n")
        (kirigami / "Icon.qml").write_text(
            "import QtQuick\nItem { id: icon; property var source; property bool roundToIconSize\n"
            "  Image { anchors.fill: parent; sourceSize.width: width * 2; sourceSize.height: height * 2;"
            " source: icon.source ? 'image://icon/' + icon.source : '' } }\n")
    return folder
SNEL = {"wifi": True, "wifi_naam": "Home", "internet": "wifi", "bluetooth": True, "spel": False, "donker": DARK,
        "nachtlicht": False, "volume": 60, "stil": False, "niet_storen": False, "helderheid": 80, "batterij": 86,
        "laadt": False, "verborgen": []}
TRAY = {k: SNEL[k] for k in ("internet", "wifi", "volume", "stil", "batterij", "laadt")}

from PySide6.QtCore import (
    Q_ARG,
    Property,
    QAbstractListModel,
    QByteArray,
    QMetaObject,
    QObject,
    QRectF,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QIcon,
    QImage,
    QPainter,
    QPalette,
    QPixmap,
)
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtSvg import QSvgRenderer

sys.path.insert(0, str(REPO / "tools/aurorae"))
import preview


class Command(QObject):
    """Stand-in for bugos-shell's 'opdracht': answers the data requests, starts nothing."""
    klaar = Signal(str, int, str)

    @Slot("QVariantList", str)
    def voerUit(self, argv, key):
        answer = {"gegevens": GEGEVENS, "snel": SNEL, "tray": TRAY}.get(key)
        if answer is not None:
            QTimer.singleShot(0, lambda: self.klaar.emit(key, 0, json.dumps(answer)))

    @Slot("QVariantList", result=bool)
    def start(self, _argv):
        return True


class Shell(QObject):
    """Stand-in for 'schil': no layer-shell here, so the windows stay where we put them."""
    startmenu = Signal()
    bureaublad = Signal(bool)
    hoofdSchermNaam = Property(str, lambda self: QGuiApplication.primaryScreen().name(), constant=True)

    @Slot(QObject, str, int, result=bool)
    def laag(self, *_a):
        return False

    @Slot(result=bool)
    def heeftLagen(self):
        return False

    @Slot(QObject, int, int, result=bool)
    def plaats(self, *_a):
        return False

    @Slot(bool)
    def bureaubladTonen(self, _show):
        pass

    @Slot()
    def bureaubladKlaar(self):  # noqa: N802
        pass


class ScreenChoice(QObject):
    """Stand-in for 'schermkeuze' (Win+P): never asked here."""
    tonen = Signal()
    verbergen = Signal()


class Notifications(QObject):
    lijstVeranderd = Signal()
    geschiedenisVeranderd = Signal()
    lijst = Property("QVariantList", lambda self: [], notify=lijstVeranderd)
    geschiedenis = Property("QVariantList", lambda self: [], notify=geschiedenisVeranderd)
    ongelezen = Property(int, lambda self: 0, notify=geschiedenisVeranderd)

    @Slot()
    def allesGelezen(self):
        pass

    @Slot()
    def wisGeschiedenis(self):
        pass

    @Slot(int)
    def sluit(self, _id):
        pass

    @Slot(int, str)
    def actie(self, *_a):
        pass


class Settings(QObject):
    veranderd = Signal(str)
    bureaubladMap = Property(str, lambda self: str(HOME / "Desktop"), constant=True)

    @Slot(str, result=str)
    def lees(self, name):
        try:
            return (cfg / "bugos" / name).read_text()
        except OSError:
            return ""

    @Slot(str, str, result=bool)
    def bewaar(self, *_a):
        return True

    @Slot(str, result=bool)
    def appBestaat(self, _launcher):  # noqa: N802
        return True

    @Slot(bool, bool, result=str)
    def achtergrondBeeld(self, dark, _black=False):
        return str(SYS / "usr/share/wallpapers/bugos/contents" / ("images_dark" if dark else "images") / "3840x2160.jpg")


class Tray(QAbstractListModel):
    """The system tray: empty (nothing runs in the background on this photo)."""

    def rowCount(self, _parent=None):
        return 0

    def data(self, _index, _role):
        return None

    def roleNames(self):
        return {Qt.ItemDataRole.UserRole + 1: b"titel", Qt.ItemDataRole.UserRole + 2: b"icoon"}


class Osd(QObject):
    getoond = Signal()
    icoon = Property(str, lambda self: "", notify=getoond)
    tekst = Property(str, lambda self: "", notify=getoond)
    waarde = Property(int, lambda self: -1, notify=getoond)
    maximum = Property(int, lambda self: 100, notify=getoond)


def scheme(name: str) -> dict[str, dict[str, QColor]]:
    """The BugOS colour scheme (BugOSLight.colors or BugOSDark.colors): section -> key -> colour."""
    out: dict[str, dict[str, QColor]] = {}
    part = ""
    for line in (SYS / "usr/share/color-schemes" / f"{name}.colors").read_text().splitlines():
        if line.startswith("["):
            part = line.strip("[]")
        elif "=" in line and part.startswith("Colors:"):
            key, value = line.split("=", 1)
            rgb = value.split(",")
            if len(rgb) == 3 and all(v.strip().isdigit() for v in rgb):
                out.setdefault(part, {})[key] = QColor(*(int(v) for v in rgb))
    return out


COLOURS = scheme("BugOSBlack" if DARK and args.true_black and (SYS / "usr/share/color-schemes/BugOSBlack.colors").exists()
                 else "BugOSDark" if DARK else "BugOSLight")
ICON_DIRS = [SYS / "usr/share/icons/BugOS", Path("/usr/share/icons") / ("breeze-dark" if DARK else "breeze")]


def icon_svg(name: str) -> Path | None:
    """The SVG of a line icon (BugOS theme first, then Breeze), biggest size first."""
    for base in ICON_DIRS:
        found = sorted(base.glob(f"*/*/{name}.svg"), key=lambda f: (f.parent.name != "scalable", f.parent.name))
        found += sorted(base.glob(f"*/{name}.svg"))
        if found:
            return found[0]
    return None


class IconProvider(QQuickImageProvider):
    """image://icon/<name>, like bugos-shell's. KDE colours the line icons (FollowsColorScheme) with the colour
    scheme; plain Qt does not, so we do it here: the ColorScheme-* classes in the SVG get the scheme's colours."""

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Pixmap)

    def requestPixmap(self, name, _size, wanted):
        side = max(16, wanted.width(), wanted.height())
        # 'name?fill=RRGGBB': the same icon in one colour (on a red button that is on, in the quick menu), like bugos-shell.
        # 'name?kleur=RRGGBB': the line colour the shell asks for (its text colour: the tray icons, the start menu).
        line = ""
        match = re.fullmatch(r"(.*)\?(?:kleur|fill)=([0-9A-Fa-f]{6})", name)
        if match:
            name, line = match.group(1), "#" + match.group(2)
        svg = icon_svg(name)
        if svg is not None:
            text = svg.read_text(encoding="utf-8")
            if "ColorScheme-" in text:
                fg = line or COLOURS["Colors:Window"]["ForegroundNormal"].name()
                for cls, colour in (("Text", fg), ("ButtonText", fg), ("ViewText", fg),
                                    ("Background", COLOURS["Colors:Window"]["BackgroundNormal"].name()),
                                    ("ViewBackground", COLOURS["Colors:View"]["BackgroundNormal"].name())):
                    text = re.sub(rf"(\.ColorScheme-{cls}\s*{{\s*color:\s*)#[0-9A-Fa-f]{{3,8}}", rf"\g<1>{colour}", text)
                renderer = QSvgRenderer(QByteArray(text.encode()))
                pm = QPixmap(side, side)
                pm.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pm)
                renderer.render(painter, QRectF(0, 0, side, side))
                painter.end()
                return pm
        return QIcon.fromTheme(name, QIcon.fromTheme("application-x-executable")).pixmap(side, side)


class PhotoProvider(QQuickImageProvider):
    """image://photo/<path>, like bugos-shell's: a picture file (the wallpaper) with the pixels that the screen has."""

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Pixmap)

    def requestPixmap(self, path, _size, wanted):
        return QPixmap(QUrl.fromPercentEncoding(path.encode())).scaled(
            wanted, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)


app = QGuiApplication(sys.argv)
# The BugOS icon theme from this repository first (the image can be older), then the Flathub icons above.
QIcon.setThemeSearchPaths([str(SYS / "usr/share/icons"), str(DATA / "icons"), "/usr/share/icons"])
QIcon.setThemeName("BugOS")
# The palette from the BugOS colour scheme, like KDE's platform theme gives it (the shell picks light or dark by it).
pal = app.palette()
for role, part, key in ((QPalette.ColorRole.Window, "Window", "BackgroundNormal"),
                        (QPalette.ColorRole.WindowText, "Window", "ForegroundNormal"),
                        (QPalette.ColorRole.Base, "View", "BackgroundNormal"),
                        (QPalette.ColorRole.Text, "View", "ForegroundNormal"),
                        (QPalette.ColorRole.Button, "Button", "BackgroundNormal"),
                        (QPalette.ColorRole.ButtonText, "Button", "ForegroundNormal"),
                        (QPalette.ColorRole.Highlight, "Selection", "BackgroundNormal")):
    if key in COLOURS.get(f"Colors:{part}", {}):
        pal.setColor(role, COLOURS[f"Colors:{part}"][key])
app.setPalette(pal)

engine = QQmlApplicationEngine()
engine.addImportPath(str(task_list_stand_in()))
engine.addImageProvider("icon", IconProvider())
engine.addImageProvider("photo", PhotoProvider())
parts = {"opdracht": Command(), "schil": Shell(), "meldingen": Notifications(), "instellingen": Settings(),
         "systeemvak": Tray(), "osd": Osd(), "schermkeuze": ScreenChoice()}
for name, obj in parts.items():
    engine.rootContext().setContextProperty(name, obj)
warnings: list[str] = []
engine.warnings.connect(lambda ws: warnings.extend(w.toString() for w in ws))
engine.load(QUrl.fromLocalFile(str(SHELL / "Shell.qml")))
if not engine.rootObjects():
    sys.exit("Shell.qml did not load: " + "\n".join(warnings[:5]))
root = engine.rootObjects()[0]



def wait(ms: int) -> None:
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def window(name: str):
    return next((w for w in app.topLevelWindows() if w.objectName() == name), None)


def grab(w) -> QImage:
    img = w.grabWindow()
    img.setDevicePixelRatio(SCALE)
    return img


def bar_photo() -> None:
    """Only the taskbar, over the bottom (or top) of the wallpaper: --bar NAME."""
    from PySide6.QtCore import QEvent, QPointF  # noqa: PLC0415
    from PySide6.QtGui import QMouseEvent  # noqa: PLC0415
    wait(300)
    for w in warnings:
        print("QML:", w)
    wallpaper = next(w for w in app.topLevelWindows() if w.isVisible() and w.width() == W and w.height() == H
                     and w.objectName() not in ("vangnet",))
    panel = window("paneel")
    top = root.property("paneelBoven")
    strip = 150
    # Where layer-shell would put it (offscreen it stays at 0,0, under the pointer, and would never hide).
    panel.setPosition(0, 0 if top else H - panel.height())
    # The pointer is somewhere else on the screen, not on the bar.
    QGuiApplication.sendEvent(panel, QEvent(QEvent.Type.Leave))

    def save(name: str) -> None:
        desk, bar = grab(wallpaper), grab(panel)
        img = QImage(W * SCALE, strip * SCALE, QImage.Format.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(SCALE)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        y0 = 0 if top else H - strip
        p.drawImage(QRectF(0, 0, W, strip), desk, QRectF(0, y0 * SCALE, W * SCALE, strip * SCALE))
        ph = bar.height() / SCALE
        p.drawImage(QRectF(0, 0 if top else strip - ph, W, ph), bar)
        p.end()
        img.save(str(args.out / f"{name}-{args.theme}{'-black' if args.true_black else ''}.png"))

    args.out.mkdir(parents=True, exist_ok=True)
    wait(1500)
    if root.property("paneelVerbergt"):
        # Left alone, the bar slid away; the pointer touching the edge of the screen brings it back.
        save(f"bar-{args.bar}-hidden")
        edge = QPointF(W / 2, 0.5 if top else panel.height() - 0.5)
        for kind in (QEvent.Type.Enter, QEvent.Type.MouseMove):
            ev = QMouseEvent(kind, edge, edge, panel.mapToGlobal(edge), Qt.MouseButton.NoButton,
                             Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
            QGuiApplication.sendEvent(panel, ev)
        wait(600)
    save(f"bar-{args.bar}")
    print("Saved in", args.out, f"(taskbar window {panel.height()} px high)")


if args.bar:
    bar_photo()
    sys.exit(0)


wait(1500)
for w in warnings:
    print("QML:", w)
wallpaper = next(w for w in app.topLevelWindows() if w.isVisible() and w.width() == W and w.height() == H
                 and w.objectName() not in ("vangnet",))
panel = window("paneel")
def show(what: str) -> None:
    QMetaObject.invokeMethod(root, "toon", Q_ARG("QVariant", what), Q_ARG("QVariant", None))


show("start")
wait(1500)
start = grab(window("startVenster"))
bar_start = grab(panel)   # the bar with Start open: Start on its plate, as in the design
show("snel")
wait(1200)
quick = grab(window("snelVenster"))
root.setProperty("open", "")
wait(300)
desk, bar = grab(wallpaper), grab(panel)
ph = bar.height() / SCALE


def canvas() -> tuple[QImage, QPainter]:
    img = QImage(W * SCALE, H * SCALE, QImage.Format.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(SCALE)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.drawImage(QRectF(0, 0, W, H), desk)
    return img, p


args.out.mkdir(parents=True, exist_ok=True)
sw, sh = start.width() / SCALE, start.height() / SCALE
qw, qh = quick.width() / SCALE, quick.height() / SCALE

# The whole screen: an app window, the start menu over it, the taskbar.
img, p = canvas()
if args.app:
    shot = QImage(str(args.app))
    cw, chh = shot.width() / SCALE, shot.height() / SCALE
    theme = preview.Theme("BugOSDark" if DARK else "BugOS")
    title_h = max(theme.num("TitleHeight"), theme.num("ButtonHeight") + theme.num("ButtonMarginTop"))
    x = W - cw - 56
    y = max(title_h + 14, (H - ph - chh + title_h) / 2)
    preview.window(p, theme, x, y, cw, chh, title=args.title)
    p.drawImage(QRectF(x, y, cw, chh), shot)
p.drawImage(QRectF(8, H - ph - 8 - sh, sw, sh), start)
p.drawImage(QRectF(0, H - ph, W, ph), bar_start)
p.end()
img.save(str(args.out / f"desktop-{args.theme}.png"))

# Each menu on its own, over its corner of the wallpaper (for the website: the menu with a small margin).
for name, menu, mw, mh, left, margin in (("startmenu", start, sw, sh, True, 0), ("quickmenu", quick, qw, qh, False, 24)):
    img, p = canvas()
    mx, my = (8 if left else W - 8 - mw), H - ph - 8 - mh
    p.drawImage(QRectF(mx, my, mw, mh), menu)
    p.end()
    x0, y0 = max(0, mx - margin), max(0, my - margin)
    x1, y1 = min(W, mx + mw + margin), min(H, my + mh + margin)
    crop = img.copy(int(x0 * SCALE), int(y0 * SCALE), int((x1 - x0) * SCALE), int((y1 - y0) * SCALE))
    crop.save(str(args.out / f"{name}-{args.theme}.png"))
print("Saved in", args.out, f"(start menu {sw:.0f}x{sh:.0f}, quick menu {qw:.0f}x{qh:.0f}, taskbar {ph:.0f} high)")
