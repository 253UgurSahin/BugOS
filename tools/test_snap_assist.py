#!/usr/bin/env python3
"""Test of BugOS Snap Assist (system_files/usr/share/kwin/effects/bugos_snapassist) and its two settings
(Settings > Display and appearance > Multitasking: Snap windows, Show snap suggestions).

KWin is not here, so stand-ins take the place of its QML types, with the same names and shape as KWin 6.8
(src/scripting/workspace_wrapper.h, scriptedquicksceneeffect.h, windowmodel.h, src/window.h, src/tiles/tile.h and
quicktile.cpp, src/options.h): a screen of 1280x800 with a 48 px taskbar (so the quick tiles fill 1280x752), the
screen's quick root tile with its 8 children in KWin's order (left, right, top, bottom, the four quarters), windows
with the properties and signals the effect reads, and Tile.manage() doing what KWin's does for the effect (the window
leaves its old tile, gets the tile's geometry and emits quickTileModeChanged).

What we check:
  - it shows after a window is snapped to a half while other windows are open, in the other half, with the right
    windows (this desktop, Alt+Tab windows, minimized ones too, most recently used first);
  - it does not show without other windows, over a fullscreen window, with Snap windows off, for a window that is not
    active or just opened, or right after a desktop change;
  - choosing a window (Enter, or a click) snaps it into the free half and activates it; a quarter fills one part
    after another;
  - Escape and a click outside dismiss it without touching the active window; another window becoming active, a
    window going fullscreen or the snapped window closing dismisses it;
  - the arrow keys move the choice;
  - the settings write what KWin reads (kwinrc [Windows] ElectricBorderTiling, [Plugins] bugos_snapassistEnabled) and
    reconfigure KWin, so the effect loads or unloads at once; /etc/xdg/kwinrc turns it on by default.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_snap_assist.py
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import (  # noqa: E402
    Property,
    QAbstractListModel,
    QByteArray,
    QModelIndex,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSortFilterProxyModel,
    Qt,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QGuiApplication  # noqa: E402
from PySide6.QtQml import (  # noqa: E402
    QmlAttached,
    QmlNamedElement,
    QmlUncreatable,
    QQmlComponent,
    QQmlEngine,
    qmlRegisterType,
)
from PySide6.QtQuick import QQuickItem, QQuickWindow  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import fake_dbus_qml  # noqa: E402
import fake_units_qml  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "system_files" / "usr" / "share" / "kwin" / "effects" / "bugos_snapassist"
MAIN = PACKAGE / "contents" / "ui" / "main.qml"
KWINRC = ROOT / "system_files" / "etc" / "xdg" / "kwinrc"
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
SCREEN_W, SCREEN_H, TASKBAR = 1280, 800, 48
AREA = QRectF(0, 0, SCREEN_W, SCREEN_H - TASKBAR)   # KWin's MaximizeArea: the screen without the taskbar
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


# ------------------------------------------------------------------------------------------ the stand-ins ---

class FakeOutput(QObject):
    """KWin::LogicalOutput: name and geometry."""

    def __init__(self, name: str, geometry: QRect) -> None:
        super().__init__()
        self._name, self._geometry = name, geometry

    name = Property(str, lambda s: s._name, constant=True)
    geometry = Property(QRect, lambda s: s._geometry, constant=True)


class FakeDesktop(QObject):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.setObjectName(name)


SCREEN = FakeOutput("eDP-1", QRect(0, 0, SCREEN_W, SCREEN_H))
DESK1, DESK2 = FakeDesktop("desk-1"), FakeDesktop("desk-2")


class FakeTile(QObject):
    """KWin::Tile, as far as the effect uses it."""

    changed = Signal()

    def __init__(self, rel: QRectF, root: FakeTile | None = None, name: str = "") -> None:
        super().__init__()
        self.setObjectName(name)
        self._rel, self._root = rel, root
        self.children_: list[FakeTile] = []
        self.held: list[FakeWindow] = []

    relativeGeometry = Property(QRectF, lambda s: s._rel, notify=changed)  # noqa: N815 (KWin's name)

    def _absolute(self) -> QRectF:
        r = self._rel
        return QRectF(round(AREA.x() + r.x() * AREA.width()), round(AREA.y() + r.y() * AREA.height()),
                      round(r.width() * AREA.width()), round(r.height() * AREA.height()))

    absoluteGeometry = Property(QRectF, _absolute, notify=changed)  # noqa: N815
    parent = Property(QObject, lambda s: s._root, constant=True)  # KWin's Tile.parent (the parent tile)
    tiles = Property("QVariantList", lambda s: list(s.children_), notify=changed)
    windows = Property("QVariantList", lambda s: list(s.held), notify=changed)

    @Slot(QObject, result=bool)
    def manage(self, window: QObject) -> bool:
        if not window.property("resizeable"):
            return False
        old = window._tile
        if old is self:
            return True
        if old is not None and window in old.held:
            old.held.remove(window)
        self.held.append(window)
        window._tile = self
        window._frame = self._absolute()
        MANAGED.append((window, self))
        window.changed.emit()
        window.quickTileModeChanged.emit()
        return True


def quick_root() -> tuple[FakeTile, dict[str, FakeTile]]:
    """KWin's QuickRootTile: children in its order (src/tiles/quicktile.cpp)."""
    root = FakeTile(QRectF(0, 0, 1, 1), None, "quick-root")
    names = {"left": (0, 0, .5, 1), "right": (.5, 0, .5, 1), "top": (0, 0, 1, .5), "bottom": (0, .5, 1, .5),
             "top-left": (0, 0, .5, .5), "top-right": (.5, 0, .5, .5), "bottom-left": (0, .5, .5, .5),
             "bottom-right": (.5, .5, .5, .5)}
    tiles = {n: FakeTile(QRectF(*g), root, n) for n, g in names.items()}
    root.children_ = list(tiles.values())
    return root, tiles


ROOT_TILE, TILE = quick_root()
CUSTOM_ROOT = FakeTile(QRectF(0, 0, 1, 1), None, "custom-root")
MANAGED: list[tuple[QObject, FakeTile]] = []


class FakeWindow(QObject):
    """KWin::Window, as far as the effect uses it."""

    changed = Signal()
    quickTileModeChanged = Signal()  # noqa: N815 (KWin's names)
    fullScreenChanged = Signal()  # noqa: N815
    minimizedChanged = Signal()  # noqa: N815

    def __init__(self, caption: str, icon: str, frame: tuple[int, int, int, int], *, minimized: bool = False,
                 desktop: FakeDesktop = DESK1, normal: bool = True, skip: bool = False, resizeable: bool = True,
                 desktop_window: bool = False) -> None:
        super().__init__()
        self._caption, self._icon, self._frame = caption, icon, QRectF(*frame)
        self._minimized, self._fullscreen, self._deleted = minimized, False, False
        self._desktop, self._normal, self._skip, self._resizeable = desktop, normal, skip, resizeable
        self._desktop_window = desktop_window
        self._tile: FakeTile | None = None
        self._move = False

    caption = Property(str, lambda s: s._caption, notify=changed)
    icon = Property(str, lambda s: s._icon, notify=changed)
    active = Property(bool, lambda s: WORKSPACE[0] is not None and WORKSPACE[0]._active is s, notify=changed)
    deleted = Property(bool, lambda s: s._deleted, notify=changed)
    hidden = Property(bool, lambda s: False, constant=True)
    normalWindow = Property(bool, lambda s: s._normal, constant=True)  # noqa: N815
    desktopWindow = Property(bool, lambda s: s._desktop_window, constant=True)  # noqa: N815
    skipSwitcher = Property(bool, lambda s: s._skip, constant=True)  # noqa: N815
    resizeable = Property(bool, lambda s: s._resizeable, constant=True)
    move = Property(bool, lambda s: s._move, notify=changed)
    resize = Property(bool, lambda s: False, constant=True)
    output = Property(QObject, lambda s: SCREEN, constant=True)
    desktops = Property("QVariantList", lambda s: [s._desktop], notify=changed)
    onAllDesktops = Property(bool, lambda s: False, constant=True)  # noqa: N815
    activities = Property("QStringList", lambda s: [], constant=True)
    frameGeometry = Property(QRectF, lambda s: s._frame, notify=changed)  # noqa: N815
    tile = Property(QObject, lambda s: s._tile, notify=changed)

    def _get_minimized(self) -> bool:
        return self._minimized

    def _set_minimized(self, value: bool) -> None:
        self._minimized = value
        self.changed.emit()
        self.minimizedChanged.emit()

    minimized = Property(bool, _get_minimized, _set_minimized, notify=changed)

    def _get_fullscreen(self) -> bool:
        return self._fullscreen

    def _set_fullscreen(self, value: bool) -> None:
        self._fullscreen = value
        self.changed.emit()
        self.fullScreenChanged.emit()

    fullScreen = Property(bool, _get_fullscreen, _set_fullscreen, notify=changed)  # noqa: N815

    def untile(self) -> None:
        if self._tile is not None:
            if self in self._tile.held:
                self._tile.held.remove(self)
            self._tile = None
            self.changed.emit()
            self.quickTileModeChanged.emit()


class WindowList(QAbstractListModel):
    """KWin's WindowModel: every window, role "window"."""

    ROLE = Qt.UserRole + 1

    def __init__(self) -> None:
        super().__init__()
        self.items: list[FakeWindow] = []

    def add(self, window: FakeWindow) -> None:
        self.beginInsertRows(QModelIndex(), len(self.items), len(self.items))
        self.items.append(window)
        self.endInsertRows()

    def remove(self, window: FakeWindow) -> None:
        row = self.items.index(window)
        self.beginRemoveRows(QModelIndex(), row, row)
        del self.items[row]
        self.endRemoveRows()

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self.items)

    def roleNames(self) -> dict:  # noqa: N802
        return {self.ROLE: QByteArray(b"window"), Qt.DisplayRole: QByteArray(b"display")}

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid():
            return None
        if role == self.ROLE:
            return self.items[index.row()]
        return self.items[index.row()].caption if role == Qt.DisplayRole else None


WINDOWS = WindowList()


class TestWindowModel(QSortFilterProxyModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSourceModel(WINDOWS)


WORKSPACE: list = [None]


class FakeWorkspace(QObject):
    """KWin's Workspace singleton (DeclarativeScriptWorkspaceWrapper)."""

    windowActivated = Signal(QObject)  # noqa: N815
    windowAdded = Signal(QObject)  # noqa: N815
    windowRemoved = Signal(QObject)  # noqa: N815
    currentDesktopChanged = Signal()  # noqa: N815
    currentActivityChanged = Signal()  # noqa: N815
    screensChanged = Signal()  # noqa: N815

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        WORKSPACE[0] = self
        self._active: FakeWindow | None = None
        self.stack: list[FakeWindow] = []   # bottom first, like KWin's stackingOrder

    def _get_active(self):
        return self._active

    def _set_active(self, window) -> None:
        old, self._active = self._active, window
        for w in (old, window):
            if w is not None:
                w.changed.emit()
        if window is not None and window in self.stack:
            self.stack.remove(window)
            self.stack.append(window)
        self.windowActivated.emit(window)

    activeWindow = Property(QObject, _get_active, _set_active, notify=windowActivated)  # noqa: N815
    currentDesktop = Property(QObject, lambda s: DESK1, notify=currentDesktopChanged)  # noqa: N815
    currentActivity = Property(str, lambda s: "", notify=currentActivityChanged)  # noqa: N815
    stackingOrder = Property("QVariantList", lambda s: list(s.stack), constant=True)  # noqa: N815

    @Slot(QObject, QObject, result=QObject)
    def rootTile(self, output, desktop):  # noqa: N802
        return CUSTOM_ROOT

    @Slot(QPointF, int, result="QVariantList")
    def windowAt(self, pos: QPointF, count: int = 1):  # noqa: N802
        hits = [w for w in reversed(self.stack) if not w._minimized and w._frame.contains(pos)]
        return hits[:count]


class FakeOptions(QObject):
    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._tiling = True

    def _get(self) -> bool:
        return self._tiling

    def _set(self, value: bool) -> None:
        self._tiling = value
        self.changed.emit()

    electricBorderTiling = Property(bool, _get, _set, notify=changed)  # noqa: N815


STAND_INS = {
    "org/kde/kwin/qmldir": "\n".join([
        "module org.kde.kwin",
        "SceneEffect 3.0 SceneEffect.qml",
        "singleton SceneView 3.0 SceneView.qml",
        "singleton Workspace 3.0 Workspace.qml",
        "singleton Options 3.0 Options.qml",
        "WindowModel 3.0 WindowModel.qml",
        "WindowThumbnail 3.0 WindowThumbnail.qml",
        "DesktopBackground 3.0 DesktopBackground.qml",
    ]) + "\n",
    # Like ScriptedQuickSceneEffect: children in 'data', a delegate per screen while visible (one screen here).
    "org/kde/kwin/SceneEffect.qml": """import QtQuick
import QtQuick.Window
QtObject {
    id: effect
    default property list<QtObject> data
    property Component delegate
    property bool visible: false
    property var view: null
    property var activatedView: null
    property bool refuse: false   // KWin does not start a SceneEffect while another full-screen effect runs
    function viewForScreen(screen) { return view }
    function activateView(v) { activatedView = v }
    property Component viewWindow: Component {
        Window {
            objectName: "sceneView"
            width: 1280
            height: 800
            visible: true
            color: "black"
            property Item root: null
            Component.onCompleted: {
                root = effect.delegate.createObject(contentItem, { width: width, height: height });
                root.forceActiveFocus();
            }
        }
    }
    onVisibleChanged: {
        if (visible && !refuse) {
            view = viewWindow.createObject(null);
        } else if (view) {
            Qt.callLater(v => v.destroy(), view);
            view = null;
        }
    }
}
""",
    "org/kde/kwin/SceneView.qml": "pragma Singleton\nimport QtQml\n"
                                  "QtObject { property var screen: ({ name: \"eDP-1\", geometry: Qt.rect(0, 0, 1280, 800) }) }\n",
    "org/kde/kwin/Workspace.qml": "pragma Singleton\nimport BugOSTest\nTestWorkspace {}\n",
    "org/kde/kwin/Options.qml": "pragma Singleton\nimport BugOSTest\nTestOptions {}\n",
    "org/kde/kwin/WindowModel.qml": "import BugOSTest\nTestWindowModel {}\n",
    "org/kde/kwin/WindowThumbnail.qml": "import QtQuick\nRectangle { property var client; property var wId; color: \"#FFFFFF\"; radius: 6 }\n",
    "org/kde/kwin/DesktopBackground.qml": "import QtQuick\nRectangle { property string outputName; property string activity; "
                                          "property var desktop; color: \"#DE2F3E\" }\n",
    "org/kde/kirigami/qmldir": "module org.kde.kirigami\nIcon 2.0 Icon.qml\n" + fake_units_qml.QMLDIR,
    "org/kde/kirigami/Units.qml": fake_units_qml.UNITS,
    "org/kde/kirigami/Icon.qml": "import QtQuick\nItem { property var source; property color color; property bool isMask }\n",
}


class ThemeAttached(QObject):
    changed = Signal()
    backgroundColor = Property(QColor, lambda s: QColor("#0B0B0D"), notify=changed)  # noqa: N815


QML_IMPORT_NAME = "org.kde.kirigami"
QML_IMPORT_MAJOR_VERSION = 2


@QmlNamedElement("Theme")
@QmlUncreatable("Theme is only an attached property")
@QmlAttached(ThemeAttached)
class Theme(QObject):
    @staticmethod
    def qmlAttachedProperties(self, o):  # noqa: N805
        return ThemeAttached(o)


# --------------------------------------------------------------------------------------------- the world ---

app = QGuiApplication(sys.argv)
qmlRegisterType(TestWindowModel, "BugOSTest", 1, 0, "TestWindowModel")
qmlRegisterType(FakeWorkspace, "BugOSTest", 1, 0, "TestWorkspace")
qmlRegisterType(FakeOptions, "BugOSTest", 1, 0, "TestOptions")
stand_ins = Path(tempfile.mkdtemp(prefix="bugos-snapassist-"))
for rel, text in STAND_INS.items():
    (stand_ins / rel).parent.mkdir(parents=True, exist_ok=True)
    (stand_ins / rel).write_text(text, encoding="utf-8")
engine = QQmlEngine()
engine.addImportPath(str(stand_ins))
fake_dbus_qml.add_to(engine, stand_ins)
warnings: list[str] = []
engine.warnings.connect(lambda ws: warnings.extend(w.toString() for w in ws))

wallpaper = FakeWindow("Desktop", "desktop", (0, 0, SCREEN_W, SCREEN_H), normal=False, desktop_window=True)
files = FakeWindow("Files", "files", (100, 80, 900, 600))
browser = FakeWindow("Browser", "browser", (200, 60, 1000, 680))
terminal = FakeWindow("Terminal", "terminal", (300, 200, 700, 450))
photos = FakeWindow("Photos", "photos", (150, 100, 800, 600), minimized=True)
other_desk = FakeWindow("On desktop 2", "files", (0, 0, 800, 600), desktop=DESK2)
helper = FakeWindow("Helper", "files", (0, 0, 300, 200), skip=True)
fixed = FakeWindow("Fixed size", "calculator", (0, 0, 320, 480), resizeable=False)
taskbar = FakeWindow("Taskbar", "panel", (0, SCREEN_H - TASKBAR, SCREEN_W, TASKBAR), normal=False)
ALL = [wallpaper, photos, other_desk, helper, fixed, terminal, browser, files, taskbar]
for w in ALL:
    WINDOWS.add(w)

component = QQmlComponent(engine, QUrl.fromLocalFile(str(MAIN)))
effect = component.create()
check(effect is not None, f"Snap Assist loads {[e.toString() for e in component.errors()][:3]}")
if effect is None:
    print(warnings[:5])
    sys.exit(1)
QQmlEngine.setObjectOwnership(effect, QQmlEngine.CppOwnership)
# The singletons are made when QML first uses them; one engine has one of each, so this probe makes the effect's own.
probe = QQmlComponent(engine)
probe.setData(b"import QtQml\nimport org.kde.kwin as KWin\n"
              b"QtObject { property var a: KWin.Options; property var b: KWin.Workspace }", QUrl())
probe_object = probe.create()
ws: FakeWorkspace = probe_object.property("b")
options: FakeOptions = probe_object.property("a")
check(isinstance(ws, FakeWorkspace) and isinstance(options, FakeOptions) and WORKSPACE[0] is ws,
      "the Workspace and Options singletons are the stand-ins")


def wait(condition, seconds: float = 2.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QGuiApplication.processEvents()
        if condition():
            return True
        QTest.qWait(20)
    return condition()


def stays(condition, seconds: float = 0.5) -> bool:
    """condition holds the whole time (the effect waits 150 ms before it shows)."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QGuiApplication.processEvents()
        if not condition():
            return False
        QTest.qWait(20)
    return condition()


def reset() -> None:
    """Everything floating, in the order of ALL, Files active, nothing showing."""
    if effect.property("visible"):
        effect.setProperty("visible", False)
    for w in ALL:
        w.untile()
        w._fullscreen = False
    photos._minimized = True
    ws.stack = list(ALL)
    ws.activeWindow = files
    options.electricBorderTiling = True
    MANAGED.clear()
    wait(lambda: view_window() is None, 1)
    QTest.qWait(250)   # let the untile signals pass the effect's wait


def view_window() -> QQuickWindow | None:
    found = [w for w in QGuiApplication.topLevelWindows() if w.objectName() == "sceneView" and w.isVisible()]
    return found[-1] if found else None


def items(root: QQuickItem):
    for child in root.childItems():
        yield child
        yield from items(child)


def find(name: str) -> QQuickItem | None:
    w = view_window()
    return next((i for i in items(w.contentItem()) if i.objectName() == name), None) if w else None


def cards() -> list[QQuickItem]:
    w = view_window()
    if not w:
        return []
    found = [i for i in items(w.contentItem()) if i.objectName().startswith("snapAssistCard-")]
    return sorted(found, key=lambda i: int(i.objectName().split("-")[1]))


def js_list(name: str) -> list:
    v = effect.property(name)
    v = v.toVariant() if hasattr(v, "toVariant") else v
    return list(v or [])


def captions() -> list[str]:
    return [w.property("caption") for w in js_list("suggestions")]


def snap(window: FakeWindow, where: str) -> None:
    """What KWin does for a drag to an edge or Meta+arrow: the window goes into that quick tile (it is active)."""
    ws.activeWindow = window
    TILE[where].manage(window)


def showing() -> bool:
    return wait(lambda: effect.property("visible") and view_window() is not None and len(cards()) > 0)


def hidden(seconds: float = 0.5) -> bool:
    return stays(lambda: not effect.property("visible"), seconds)


def centre(item: QQuickItem) -> QPoint:
    p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    return QPoint(int(p.x()), int(p.y()))


def selected() -> int:
    v = find("snapAssistView")
    return v.property("selected") if v else -1


def key(k) -> None:
    w = view_window()
    w.requestActivate()
    wait(lambda: w.isActive(), 1)
    QTest.keyClick(w, k)


def zone_of(item_rect: QRectF) -> tuple[float, float, float, float]:
    return (item_rect.x(), item_rect.y(), item_rect.width(), item_rect.height())


QTest.qWait(1100)   # windows that were open when the effect loaded are no longer "just opened"
reset()

# 1. A half snap with other windows open: the other half, the right windows.
snap(files, "left")
check(showing(), "Files snapped to the left half: Snap Assist shows")
zone = effect.property("zone")
check(zone is TILE["right"], f"the free part is the right half ({zone.objectName() if zone else None})")
z = find("snapAssistZone")
check(z is not None and z.isVisible() and (z.x(), z.y(), z.width(), z.height()) == (640, 0, 640, 752),
      f"drawn in the right half, above the taskbar {(z.x(), z.y(), z.width(), z.height()) if z else None}")
check(captions() == ["Browser", "Terminal", "Photos"],
      f"suggests the other windows of this desktop, most recent first, minimized too {captions()}")
check(not {"On desktop 2", "Helper", "Fixed size", "Taskbar", "Desktop"} & set(captions()),
      "not: another desktop, windows Alt+Tab skips, a window KWin cannot resize, the taskbar, the desktop")
scene = [w.property("caption") for w in js_list("scene")]
check(set(scene) == {"Helper", "Fixed size", "Terminal", "Browser", "Files", "Taskbar"}
      and scene.index("Terminal") < scene.index("Browser"),
      f"behind it, the screen as it is: every window on screen, bottom first, not minimized ones or the desktop {scene}")
check(len(cards()) == 3 and all(c.width() > 100 and c.height() > 60 for c in cards()),
      f"a card per window ({len(cards())})")
inside = all(z.mapFromItem(c, QPointF(0, 0)).x() >= 0 and z.mapFromItem(c, QPointF(c.width(), c.height())).x() <= z.width()
             and z.mapFromItem(c, QPointF(c.width(), c.height())).y() <= z.height() for c in cards())
check(inside, "the cards fit in the free half")
check(effect.property("activatedView") is not None, "the keyboard goes to the screen with the assist")

# 2. Keyboard: arrows move, Enter chooses; the chosen window fills the free half and becomes active.
check(selected() == 0, "the first window is picked")
key(Qt.Key_Right)
check(wait(lambda: selected() == 1), "arrow right: the next window")
key(Qt.Key_Left)
check(wait(lambda: selected() == 0), "arrow left: back")
key(Qt.Key_Return)
check(wait(lambda: not effect.property("visible")), "Enter: the assist goes away")
check(browser._tile is TILE["right"] and zone_of(browser._frame) == (640, 0, 640, 752),
      f"Browser is snapped into the right half ({zone_of(browser._frame)})")
check(ws.activeWindow is browser, "and is the active window")
check(hidden(), "both halves are full: nothing more to suggest")

# 3. Escape: nothing changes, the snapped window stays active.
reset()
snap(files, "left")
check(showing(), "snapped again: it shows")
key(Qt.Key_Escape)
check(wait(lambda: not effect.property("visible")) and ws.activeWindow is files and not MANAGED[1:],
      "Escape dismisses it; Files stays active and no other window moves")
reset()
snap(files, "left")
shown = showing()
fake_dbus_qml.about_to_lock(engine)
check(shown and wait(lambda: not effect.property("visible")), "the screen locks: the assist goes away (B750)")

# 4. A click: on a card it chooses that window; outside the cards it only dismisses.
reset()
snap(files, "left")
check(showing(), "it shows")
QTest.mouseClick(view_window(), Qt.LeftButton, Qt.NoModifier, centre(cards()[1]))
check(wait(lambda: terminal._tile is TILE["right"]) and ws.activeWindow is terminal,
      "a click on Terminal snaps it into the right half and activates it")
reset()
snap(files, "left")
check(showing(), "it shows")
QTest.mouseClick(view_window(), Qt.LeftButton, Qt.NoModifier, QPoint(300, 300))
check(wait(lambda: not effect.property("visible")) and ws.activeWindow is files and len(MANAGED) == 1,
      "a click on the snapped window dismisses it; Files stays active, nothing moves")
reset()
snap(files, "left")
check(showing(), "it shows")
QTest.mouseClick(view_window(), Qt.LeftButton, Qt.NoModifier, QPoint(1260, 20))
check(wait(lambda: not effect.property("visible")) and ws.activeWindow is files and len(MANAGED) == 1,
      "a click in the free half next to the cards dismisses it")
reset()
snap(files, "left")
ws.stack.append(ws.stack.pop(ws.stack.index(terminal)))   # Terminal on top, over the left half
terminal._frame = QRectF(40, 40, 300, 200)
check(showing(), "it shows")
QTest.mouseClick(view_window(), Qt.LeftButton, Qt.NoModifier, QPoint(100, 100))
check(wait(lambda: not effect.property("visible")) and ws.activeWindow is terminal,
      "a click on another window dismisses it and activates that window, as using it would")
terminal._frame = QRectF(300, 200, 700, 450)

# 5. When it does not show.
reset()
ws.stack = [wallpaper, files, taskbar]
snap(files, "left")
check(hidden(), "no other windows: nothing shows")
reset()
terminal.fullScreen = True
snap(files, "left")
check(hidden(), "a fullscreen window (a game, a video) is on screen: nothing shows")
reset()
options.electricBorderTiling = False
snap(files, "left")
check(hidden(), "Snap windows is off (KWin's electricBorderTiling): nothing shows, also after Meta+arrow")
reset()
TILE["left"].manage(browser)   # Browser is put in a tile while Files is the active window
check(hidden(), "a window that is not the active one is tiled (by KWin or a rule): nothing shows")
reset()
newcomer = FakeWindow("Just opened", "editor", (0, 0, 600, 400))
ALL.append(newcomer)
WINDOWS.add(newcomer)
ws.stack.append(newcomer)
ws.windowAdded.emit(newcomer)
snap(newcomer, "left")
check(hidden(), "a window that just opened in a tile (a window rule): nothing shows")
newcomer.untile()
ALL.remove(newcomer)
WINDOWS.remove(newcomer)
ws.windowRemoved.emit(newcomer)
reset()
ws.currentDesktopChanged.emit()
snap(files, "left")
check(hidden(), "right after a desktop change (KWin re-tiles windows itself): nothing shows")
QTest.qWait(1100)
reset()
files._move = True   # still being dragged
snap(files, "left")
check(hidden(0.4), "while the window is still being dragged: nothing yet")
files._move = False
check(showing(), "let go: it shows")

# 6. While it shows: what dismisses it.
reset()
snap(files, "left")
check(showing(), "it shows")
terminal.fullScreen = True
check(wait(lambda: not effect.property("visible")), "a window that goes fullscreen dismisses it")
reset()
snap(files, "left")
check(showing(), "it shows")
ws.activeWindow = browser   # a notification's action or a new window takes the focus
check(wait(lambda: not effect.property("visible")), "another window that becomes active dismisses it")
reset()
snap(files, "left")
check(showing(), "it shows")
ws.stack.remove(terminal)
ws.windowRemoved.emit(terminal)
check(wait(lambda: captions() == ["Browser", "Photos"]) and effect.property("visible"),
      "a suggested window that closes leaves the list; the rest stays")
ws.stack.remove(files)
ws.windowRemoved.emit(files)
check(wait(lambda: not effect.property("visible")), "the snapped window that closes dismisses it")
ws.stack = list(ALL)

# KWin runs another full-screen effect (the overview) and does not start this one: it does not stay "visible".
reset()
effect.setProperty("refuse", True)
snap(files, "left")
check(wait(lambda: effect.property("visible"), 1) and wait(lambda: not effect.property("visible"), 2),
      "KWin did not start it (another full-screen effect): after a second it no longer counts as showing")
effect.setProperty("refuse", False)
reset()
snap(files, "left")
check(showing(), "and the next snap shows it again")

# 7. Quarters: one part after another, like Windows.
reset()
snap(files, "top-left")
check(showing() and effect.property("zone") is TILE["bottom-left"],
      "Files in the top-left quarter: first the quarter under it")
QTest.mouseClick(view_window(), Qt.LeftButton, Qt.NoModifier, centre(cards()[1]))
check(wait(lambda: terminal._tile is TILE["bottom-left"]), "Terminal goes into the bottom-left quarter")
check(showing() and effect.property("zone") is TILE["right"] and captions() == ["Browser", "Photos"],
      f"then the whole right half, with the windows that are left {captions()}")
key(Qt.Key_Return)
check(wait(lambda: browser._tile is TILE["right"]) and hidden(), "Browser fills it; the screen is full, nothing more")
reset()
snap(files, "left")
check(showing(), "it shows")
key(Qt.Key_Escape)
wait(lambda: not effect.property("visible"))
snap(browser, "top-right")
check(showing() and effect.property("zone") is TILE["bottom-right"],
      "Files in the left half and Browser in the top-right quarter: the bottom-right quarter")
key(Qt.Key_Escape)

# 8. The settings: what they write, and the default.
reset()
sys.path.insert(0, str(PY))
os.environ["BUGOS_INSTELLINGEN_VOORBEELD"] = ""
import bugos_config as bi  # noqa: E402
import bugos_settings_multitasking as mt  # noqa: E402

bi.VOORBEELD = False
calls: list[tuple[str, ...]] = []


def fake_draai(*cmd: str, invoer=None, timeout: int = 15) -> tuple[int, str]:
    calls.append(cmd)
    if cmd[0] == "kreadconfig6":
        return 0, cmd[-1] + "\n"   # the default
    return 0, ""


bi.draai = fake_draai
_which = bi.shutil.which
bi.shutil.which = lambda name: "/usr/bin/" + name
try:
    check(mt.snap_windows() is True and mt.snap_assist() is True, "both are on by default (KWin's and BugOS's default)")
    calls.clear()
    mt.set_snap_assist(False)
    write = next((c for c in calls if c[0] == "kwriteconfig6"), ())
    check(list(write[1:]) == ["--file", "kwinrc", "--group", "Plugins", "--key", "bugos_snapassistEnabled", "false"]
          and any("org.kde.KWin.reconfigure" in c for c in calls),
          f"Show snap suggestions off: kwinrc [Plugins] bugos_snapassistEnabled=false, then KWin reconfigures and "
          f"unloads the effect {write}")
    calls.clear()
    mt.set_snap_windows(False)
    write = next((c for c in calls if c[0] == "kwriteconfig6"), ())
    check(list(write[1:]) == ["--file", "kwinrc", "--group", "Windows", "--key", "ElectricBorderTiling", "false"]
          and any("org.kde.KWin.reconfigure" in c for c in calls),
          f"Snap windows off: kwinrc [Windows] ElectricBorderTiling=false and a reconfigure {write}")
finally:
    bi.shutil.which = _which
kwinrc = KWINRC.read_text(encoding="utf-8")
plugins = re.search(r"^\[Plugins\]\n(.*?)(?=^\[|\Z)", kwinrc, re.M | re.S)
check(plugins is not None and re.search(r"^bugos_snapassistEnabled=true$", plugins.group(1), re.M) is not None,
      "/etc/xdg/kwinrc: [Plugins] bugos_snapassistEnabled=true")
meta = json.loads((PACKAGE / "metadata.json").read_text(encoding="utf-8"))
check(meta.get("KPackageStructure") == "KWin/Effect" and meta.get("X-Plasma-API") == "declarativescript"
      and meta["KPlugin"].get("Id") == "bugos_snapassist" and meta["KPlugin"].get("EnabledByDefault") is True,
      "metadata.json: a QML KWin effect, id bugos_snapassist, on by default")

# Large text (Settings > Accessibility): the names of the windows grow along, as on Alt+Tab (B206).
sizes = []
for points in (10, 15, 10):
    font = app.font()
    font.setPointSizeF(points)
    app.setFont(font)
    reset()
    snap(files, "left")
    showing()
    sizes.append({i.property("font").pixelSize() for c in cards() for i in items(c) if i.metaObject().className().startswith("QQuickText")})
check(sizes[0] == sizes[2] and len(sizes[0]) == 1 and min(sizes[1]) >= 1.4 * max(sizes[0]),
      f"Large text: the names of the windows grow ({sizes})")
reset()

# Settings > Accessibility > Animation effects off: the cards are there at once (B227).
fades = {}
for on in (True, False):
    fake_units_qml.animations(engine, on)
    fades[on] = fake_units_qml.on_the_way(lambda: round(find("snapAssistZone").opacity(), 2) if find("snapAssistZone") else 0,
                                          lambda: snap(files, "left"), 700)
    reset()
fake_units_qml.animations(engine, True)
check(bool(fades[True]) and not fades[False], f"Animation effects: Snap Assist fades in, with the effects off not ({fades})")

serious = [w for w in warnings if "main.qml" in w]
check(not serious, f"no QML warnings from Snap Assist {serious[:3]}")
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
