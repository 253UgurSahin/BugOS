#!/usr/bin/env python3
"""Test of the BugOS overview (system_files/usr/share/kwin/effects/bugos_overview), KDE's Overview replaced.

KWin is not here, so stand-ins take the place of its QML types, with the same names and shape as KWin Plasma/6.5
(src/scripting/scripting.cpp, scriptedquicksceneeffect.h, windowmodel.h, shortcuthandler.h, gesturehandler.h,
src/window.h):
  - SceneEffect (visible; delegate made once per screen, here one screen in a window of its own), SceneView.screen;
  - ShortcutHandler (name, text, sequence, activated), SwipeGestureHandler (direction, fingerCount, activated);
  - WindowModel / WindowFilterModel (role "window"; desktop, activity, screenName, windowType, minimizedWindows,
    filter) and windows with caption, icon, minimized, closeable, width, height, skipSwitcher, active, closeWindow();
  - WindowThumbnail (client), DesktopBackground, the Workspace singleton (activeWindow, currentDesktop,
    currentActivity), and Kirigami's Icon.
What we check: it loads; Meta+W (KDE's own "Overview" action, so a key someone set stays), Meta+Tab and four fingers
up open it; a preview per window of this screen and desktop, laid out in rows without overlap and never bigger than
the window; the active window is picked; arrows, Enter, typing to search, Escape; click to go to a window (also a
minimized one), the round button and a middle click close one; a click next to the windows closes the overview, a
click on the search field does not; no windows or nothing found: a message.

With BUGOS_OVERVIEW_FOTO=<file.png> it also saves a screenshot.
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_overview.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import (  # noqa: E402
    Property,
    QAbstractListModel,
    QByteArray,
    QMetaObject,
    QModelIndex,
    QObject,
    QPoint,
    QPointF,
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
    QQmlExpression,
    qmlRegisterSingletonInstance,
    qmlRegisterType,
)
from PySide6.QtQuick import QQuickItem, QQuickWindow  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import fake_dbus_qml  # noqa: E402
import fake_units_qml  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "system_files" / "usr" / "share" / "kwin" / "effects" / "bugos_overview"
MAIN = PACKAGE / "contents" / "ui" / "main.qml"
PHOTO = os.environ.get("BUGOS_OVERVIEW_FOTO", "")
SCREEN = "eDP-1"
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


class FakeWindow(QObject):
    """KWin::Window, as far as the overview uses it."""

    changed = Signal()

    def __init__(self, caption: str, icon: str, w: int, h: int, *, minimized: bool = False, closeable: bool = True,
                 output: str = SCREEN, desktop: str = "desk-1", skip: bool = False, active: bool = False) -> None:
        super().__init__()
        self._caption, self._icon, self._w, self._h = caption, icon, w, h
        self._minimized, self._closeable, self._skip, self._active = minimized, closeable, skip, active
        self.output, self.desktop = output, desktop
        self.closed = False

    caption = Property(str, lambda s: s._caption, notify=changed)
    icon = Property(str, lambda s: s._icon, notify=changed)
    width = Property(float, lambda s: float(s._w), notify=changed)
    height = Property(float, lambda s: float(s._h), notify=changed)
    closeable = Property(bool, lambda s: s._closeable, notify=changed)
    skipSwitcher = Property(bool, lambda s: s._skip, notify=changed)
    active = Property(bool, lambda s: s._active, notify=changed)

    def _get_minimized(self) -> bool:
        return self._minimized

    def _set_minimized(self, value: bool) -> None:
        self._minimized = value
        self.changed.emit()

    minimized = Property(bool, _get_minimized, _set_minimized, notify=changed)

    @Slot()
    def closeWindow(self) -> None:  # noqa: N802 (KWin's name)
        self.closed = True
        WINDOWS.remove(self)


class WindowList(QAbstractListModel):
    """KWin's WindowModel: every window, role "window". One shared list, like KWin's."""

    ROLE = Qt.UserRole + 1

    def __init__(self) -> None:
        super().__init__()
        self.items: list[FakeWindow] = []

    def set(self, windows: list[FakeWindow]) -> None:
        self.beginResetModel()
        self.items = list(windows)
        self.endResetModel()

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
        if role == Qt.DisplayRole:
            return self.items[index.row()].caption
        return None


WINDOWS = WindowList()


class TestWindowModel(QSortFilterProxyModel):
    """WindowModel {}: every instance shows the shared list."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSourceModel(WINDOWS)


class TestFilterModel(QSortFilterProxyModel):
    """KWin's WindowFilterModel, same properties."""

    windowModelChanged = Signal()  # noqa: N815
    activityChanged = Signal()  # noqa: N815
    desktopChanged = Signal()  # noqa: N815
    screenNameChanged = Signal()  # noqa: N815
    windowTypeChanged = Signal()  # noqa: N815
    minimizedWindowsChanged = Signal()  # noqa: N815
    filterChanged = Signal()  # noqa: N815

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._model = None
        self._activity, self._desktop, self._screen, self._type, self._minimized, self._filter = "", None, "", 0, True, ""

    def _prop(name: str, kind, signal):  # noqa: N805
        def get(self):
            return getattr(self, name)

        def put(self, value):
            setattr(self, name, value)
            signal.__get__(self).emit()
            self.invalidate()
        return Property(kind, get, put, notify=signal)

    def _get_model(self):
        return self._model

    def _set_model(self, model):
        self._model = model
        self.setSourceModel(model)
        self.windowModelChanged.emit()

    windowModel = Property(QObject, _get_model, _set_model, notify=windowModelChanged)  # noqa: N815
    activity = _prop("_activity", str, activityChanged)
    desktop = _prop("_desktop", "QVariant", desktopChanged)
    screenName = _prop("_screen", str, screenNameChanged)  # noqa: N815
    windowType = _prop("_type", int, windowTypeChanged)  # noqa: N815
    minimizedWindows = _prop("_minimized", bool, minimizedWindowsChanged)  # noqa: N815
    filter = _prop("_filter", str, filterChanged)

    def roleNames(self) -> dict:  # noqa: N802
        return WINDOWS.roleNames()

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:  # noqa: N802
        source = self.sourceModel()
        window = source.data(source.index(row, 0, parent), WindowList.ROLE)
        if window is None:
            return False
        if self._screen and window.output != self._screen:
            return False
        if self._desktop is not None and window.desktop != self._desktop:
            return False
        if not self._minimized and window.minimized:
            return False
        return not self._filter or self._filter.lower() in window.caption.lower()


class Log(QObject):
    """Where the stand-ins report: shortcuts and gestures that were set up, windows that were activated."""

    def __init__(self) -> None:
        super().__init__()
        self.shortcuts: dict[str, tuple[str, QObject]] = {}
        self.gestures: list[tuple[int, int, QObject]] = []
        self.activated: list[QObject] = []

    @Slot(str, str, QObject)
    def shortcut(self, name: str, sequence: str, handler: QObject) -> None:
        self.shortcuts[name] = (sequence, handler)

    @Slot(int, int, QObject)
    def gesture(self, direction: int, fingers: int, handler: QObject) -> None:
        self.gestures.append((direction, fingers, handler))

    @Slot(QObject)
    def activate(self, window: QObject) -> None:
        if window is not None:
            self.activated.append(window)


STAND_INS = {
    "org/kde/kwin/qmldir": "\n".join([
        "module org.kde.kwin",
        "SceneEffect 3.0 SceneEffect.qml",
        "singleton SceneView 3.0 SceneView.qml",
        "singleton Workspace 3.0 Workspace.qml",
        "ShortcutHandler 3.0 ShortcutHandler.qml",
        "SwipeGestureHandler 3.0 SwipeGestureHandler.qml",
        "WindowModel 3.0 WindowModel.qml",
        "WindowFilterModel 3.0 WindowFilterModel.qml",
        "WindowThumbnail 3.0 WindowThumbnail.qml",
        "DesktopBackground 3.0 DesktopBackground.qml",
    ]) + "\n",
    # Like ScriptedQuickSceneEffect: children in 'data', a delegate per screen while visible.
    "org/kde/kwin/SceneEffect.qml": """import QtQuick
import QtQuick.Window
QtObject {
    id: effect
    default property list<QtObject> data
    property Component delegate
    property bool visible: false
    property var view: null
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
    property bool refuse: false   // KWin does not start a SceneEffect while another full-screen effect runs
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
    # The attached SceneView.screen of KWin, as a singleton (one screen here).
    "org/kde/kwin/SceneView.qml": 'pragma Singleton\nimport QtQml\nQtObject { property var screen: ({ name: "eDP-1" }) }\n',
    "org/kde/kwin/Workspace.qml": """pragma Singleton
import QtQml
import BugOSTest
QtObject {
    property var activeWindow: null
    property var currentDesktop: "desk-1"
    property string currentActivity: "activity-1"
    onActiveWindowChanged: TestLog.activate(activeWindow)
}
""",
    "org/kde/kwin/ShortcutHandler.qml": """import QtQml
import BugOSTest
QtObject {
    property string name
    property string text
    property var sequence
    signal activated()
    Component.onCompleted: TestLog.shortcut(name, String(sequence), this)
}
""",
    "org/kde/kwin/SwipeGestureHandler.qml": """import QtQml
import BugOSTest
QtObject {
    enum Direction { Invalid, Down, Left, Up, Right }
    enum Device { Touchpad, Touchscreen }
    property int direction
    property int fingerCount
    property int deviceType
    property real progress
    signal activated()
    signal cancelled()
    Component.onCompleted: TestLog.gesture(direction, fingerCount, this)
}
""",
    "org/kde/kwin/WindowModel.qml": "import BugOSTest\nTestWindowModel {}\n",
    "org/kde/kwin/WindowFilterModel.qml": """import BugOSTest
TestFilterModel {
    enum WindowType { Normal = 1, Dialog = 2, Dock = 4, Desktop = 8, Notification = 16, CriticalNotification = 32 }
}
""",
    # A drawn stand-in for a live window: a light window with a title bar and a block in the app's colour.
    "org/kde/kwin/WindowThumbnail.qml": """import QtQuick
Item {
    id: thumb
    property var client
    property var wId
    readonly property var tints: ({ "files": "#E5383F", "settings": "#6B7280", "terminal": "#16171C",
                                    "editor": "#2F7BF5", "photos": "#1FA35B", "music": "#8B5CF6" })
    readonly property color tint: client ? (tints[client.icon] || "#0EA5A4") : "#888888"
    Rectangle {
        anchors.fill: parent
        radius: 8
        color: client && client.icon === "terminal" ? "#16171C" : "#FFFFFF"
        clip: true
        Rectangle { width: parent.width; height: Math.max(18, parent.height * 0.07); color: "#F6F5F5" }
        Rectangle {
            x: parent.width * 0.05; y: parent.height * 0.14
            width: parent.width * 0.22; height: parent.height * 0.78; radius: 6
            color: thumb.tint; opacity: 0.18
        }
        Column {
            x: parent.width * 0.32; y: parent.height * 0.16; spacing: parent.height * 0.06
            Rectangle { width: thumb.width * 0.45; height: thumb.height * 0.09; radius: 6; color: thumb.tint }
            Repeater {
                model: 5
                Rectangle { width: (index % 2 ? 0.40 : 0.58) * thumb.width; height: 6; radius: 3
                            color: client && client.icon === "terminal" ? "#3A3E48" : "#E6E2E2" }
            }
        }
    }
}
""",
    "org/kde/kwin/DesktopBackground.qml": """import QtQuick
Item {
    property string outputName
    property string activity
    property var desktop
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "#F2A3A9" }
            GradientStop { position: 0.55; color: "#DE2F3E" }
            GradientStop { position: 1.0; color: "#5B1A24" }
        }
    }
    Rectangle { x: parent.width * 0.62; y: parent.height * 0.18; width: parent.height * 0.5; height: width
                radius: width / 2; color: "#16171C"; opacity: 0.25 }
}
""",
    "org/kde/kirigami/qmldir": "module org.kde.kirigami\nIcon 2.0 Icon.qml\n" + fake_units_qml.QMLDIR,
    "org/kde/kirigami/Units.qml": fake_units_qml.UNITS,
    "org/kde/kirigami/Icon.qml": """import QtQuick
Item {
    id: icon
    property var source
    property color color: "#16171C"
    property bool isMask: false
    readonly property string name: String(source)
    readonly property var tints: ({ "files": "#E5383F", "settings": "#6B7280", "terminal": "#16171C",
                                    "editor": "#2F7BF5", "photos": "#1FA35B", "music": "#8B5CF6" })
    Rectangle {
        visible: icon.name !== "window-close" && icon.name !== "edit-find"
        anchors.fill: parent
        radius: width * 0.28
        color: icon.tints[icon.name] || "#0EA5A4"
        border.color: "#33FFFFFF"
        Text { anchors.centerIn: parent; text: icon.name.charAt(0).toUpperCase(); color: "white"
               font.pixelSize: parent.height * 0.55; font.bold: true }
    }
    Repeater {
        model: icon.name === "window-close" ? 2 : 0
        Rectangle { anchors.centerIn: parent; width: icon.width * 0.9; height: 2; radius: 1; color: icon.color
                    rotation: index ? -45 : 45 }
    }
    Rectangle {
        visible: icon.name === "edit-find"
        x: 0; y: 0; width: icon.width * 0.7; height: width; radius: width / 2
        color: "transparent"; border.color: icon.color; border.width: 2
    }
    Rectangle {
        visible: icon.name === "edit-find"
        x: icon.width * 0.58; y: icon.height * 0.72; width: icon.width * 0.42; height: 2; radius: 1
        color: icon.color; rotation: 45
    }
}
""",
}


def sample() -> list[FakeWindow]:
    return [
        FakeWindow("Files — Documents", "files", 1100, 720),
        FakeWindow("Settings", "settings", 900, 640, active=True),
        FakeWindow("Terminal", "terminal", 820, 520),
        FakeWindow("Text editor — notes.txt", "editor", 1000, 760),
        FakeWindow("Photos", "photos", 1200, 800, minimized=True),
        FakeWindow("Music", "music", 760, 560, closeable=False),
        FakeWindow("On the other screen", "files", 800, 600, output="HDMI-1"),
        FakeWindow("On desktop 2", "files", 800, 600, desktop="desk-2"),
        FakeWindow("Hidden helper", "files", 300, 200, skip=True),
    ]


def wait(condition, seconds: float = 3.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QGuiApplication.processEvents()
        if condition():
            return True
        QTest.qWait(20)
    return condition()


# Kirigami.Theme (attached): only what the overview reads, the window colour of the colour scheme. THEME["black"]
# plays the colour scheme BugOSBlack (true black, Settings > Appearance), whose window colour is pure black.
THEME = {"black": False}


class ThemeAttached(QObject):
    changed = Signal()

    def _background(self) -> QColor:
        return QColor("#000000" if THEME["black"] else "#0B0B0D")

    backgroundColor = Property(QColor, _background, notify=changed)  # noqa: N815 (Kirigami's name)


QML_IMPORT_NAME = "org.kde.kirigami"
QML_IMPORT_MAJOR_VERSION = 2


@QmlNamedElement("Theme")
@QmlUncreatable("Theme is only an attached property")
@QmlAttached(ThemeAttached)
class Theme(QObject):
    @staticmethod
    def qmlAttachedProperties(self, o):  # noqa: N805
        return ThemeAttached(o)


app = QGuiApplication(sys.argv)
LOG = Log()
qmlRegisterType(TestWindowModel, "BugOSTest", 1, 0, "TestWindowModel")
qmlRegisterType(TestFilterModel, "BugOSTest", 1, 0, "TestFilterModel")
qmlRegisterSingletonInstance(Log, "BugOSTest", 1, 0, "TestLog", LOG)

stand_ins = Path(tempfile.mkdtemp(prefix="bugos-overview-"))
for rel, text in STAND_INS.items():
    (stand_ins / rel).parent.mkdir(parents=True, exist_ok=True)
    (stand_ins / rel).write_text(text, encoding="utf-8")
engine = QQmlEngine()
engine.addImportPath(str(stand_ins))
fake_dbus_qml.add_to(engine, stand_ins)
warnings: list[str] = []
engine.warnings.connect(lambda ws: warnings.extend(w.toString() for w in ws))

WINDOWS.set(sample())
component = QQmlComponent(engine, QUrl.fromLocalFile(str(MAIN)))
effect = component.create()
check(effect is not None, f"the overview loads {[e.toString() for e in component.errors()][:2]}")
if effect is None:
    sys.exit(1)
QQmlEngine.setObjectOwnership(effect, QQmlEngine.CppOwnership)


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
    found = [i for i in items(w.contentItem()) if i.objectName().startswith("overviewWindow-")]
    return sorted(found, key=lambda i: int(i.objectName().split("-")[1]))


def centre(item: QQuickItem, dy: float = 0.4) -> QPoint:
    p = item.mapToScene(QPointF(item.width() / 2, item.height() * dy))
    return QPoint(int(p.x()), int(p.y()))


def visible_texts() -> list[str]:
    w = view_window()
    return [i.property("text") for i in items(w.contentItem())
            if i.metaObject().className().startswith("QQuickText") and i.isVisible()] if w else []


def type_text(window: QQuickWindow, text: str) -> None:
    for ch in text:
        QTest.keyClick(window, Qt.Key(ord(ch.upper())))


def fire(handler: QObject, signal: str = "activated") -> None:
    QMetaObject.invokeMethod(handler, signal)


def selected() -> int:
    return find("overviewView").property("selected")


def open_overview() -> QQuickWindow | None:
    fire(LOG.shortcuts["Overview"][1])
    wait(lambda: view_window() is not None and len(cards()) > 0, 3)
    w = view_window()
    if w:
        w.requestActivate()
        wait(lambda: w.isActive(), 2)
        QTest.keyRelease(w, Qt.Key_W, Qt.KeyboardModifier.MetaModifier)     # (KWin keeps the press, the overview gets the release)
        QTest.qWait(50)
    return w


def closed() -> bool:
    return wait(lambda: not effect.property("visible") and view_window() is None, 3)


# 1. How it opens.
check(LOG.shortcuts.get("Overview", ("",))[0] == "Meta+W",
      "Meta+W, on KDE's own action 'Overview' (a key someone set for KDE's Overview keeps working)")
check(LOG.shortcuts.get("BugOS Task View", ("",))[0] == "Meta+Tab", "Meta+Tab, like Task View in Windows")
check(sorted((d, f) for d, f, _ in LOG.gestures) == [(1, 4), (3, 4)], "four fingers up opens, four fingers down closes")
check(view_window() is None, "closed: nothing on the screen")
win = open_overview()
check(win is not None and effect.property("visible"), "Meta+W opens the overview")

# 2. What it shows.
shown = cards()
captions = [c.property("window").property("caption") for c in shown]
check(captions == ["Files — Documents", "Settings", "Terminal", "Text editor — notes.txt", "Photos", "Music",
                   "Hidden helper"], f"the windows of this screen and desktop only {captions}")
check([c.isVisible() for c in shown][-1] is False, "windows that keep out of Alt+Tab (helpers) are not shown")
boxes = [(c.x(), c.y(), c.width(), c.height()) for c in shown if c.isVisible()]
overlap = any(a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]
              for i, a in enumerate(boxes) for b in boxes[i + 1:])
area = shown[0].parentItem()
inside = all(x >= -0.5 and y >= -0.5 and x + w <= area.width() + 0.5 and y + h <= area.height() + 0.5
             for x, y, w, h in boxes)
check(not overlap and inside, f"the previews do not overlap and fit on the screen ({len(boxes)} windows)")
rows_of = {}
for c in shown:
    if c.isVisible():
        rows_of.setdefault(round(c.y()), []).append(c)
centred = all(abs((min(c.x() for c in r) + max(c.x() + c.width() for c in r)) / 2 - area.width() / 2) < 1
              for r in rows_of.values())
check(centred, "every row is in the middle (a helper that is not shown takes no room)")
check(all(c.property("place").toVariant()["h"] <= c.property("window").property("height") + 0.5
          if hasattr(c.property("place"), "toVariant") else c.property("place")["h"] <= c.property("window").property("height") + 0.5
          for c in shown if c.isVisible()), "no preview is bigger than its window")
check(selected() == 1, "the window you were in (Settings) is picked")

if PHOTO:
    QTest.mouseMove(win, centre(shown[3]))
    wait(lambda: selected() == 3, 1)
    QTest.qWait(250)
    shot = win.grabWindow()

# 3. Keyboard.
start = selected()
QTest.keyClick(win, Qt.Key_Right)
check(wait(lambda: selected() == (start + 1) % 6), "arrow right: the next window")
rows = [c.property("place") for c in shown]
rows = [r.toVariant() if hasattr(r, "toVariant") else r for r in rows]
QTest.keyClick(win, Qt.Key_Down)
before = (start + 1) % 6
check(wait(lambda: rows[selected()]["row"] == rows[before]["row"] + 1) or rows[before]["row"] == max(r["row"] for r in rows),
      f"arrow down: a window in the next row ({selected()})")
type_text(win, "term")
check(wait(lambda: len([c for c in cards() if c.isVisible()]) == 1), "typing searches the titles ('term': Terminal)")
QTest.keyClick(win, Qt.Key_Return)
check(closed() and LOG.activated and LOG.activated[-1].property("caption") == "Terminal",
      "Enter goes to the window that was found, and the overview closes")
win = open_overview()
type_text(win, "zzz")
check(wait(lambda: "No window found" in visible_texts()), "nothing found: 'No window found'")
QTest.keyClick(win, Qt.Key_Escape)
check(wait(lambda: len(cards()) == 7) and effect.property("visible"), "Escape first clears the search")
QTest.keyClick(win, Qt.Key_Escape)
check(closed(), "then Escape closes the overview")
open_overview()
fake_dbus_qml.about_to_lock(engine)
check(closed(), "the screen locks: the overview closes, or its picture stays on the screen instead of the lock screen (B750)")

# KWin sends a shortcut again and again while its key is down (B752).
task_view = LOG.shortcuts["BugOS Task View"][1]
fire(task_view)
win = view_window()
win.requestActivate()
wait(lambda: win.isActive(), 2)
for _ in range(5):
    fire(task_view)
check(effect.property("visible") and view_window() is win, "hold Meta+Tab: the overview opens once and stays")
QTest.keyRelease(win, Qt.Key_Tab, Qt.KeyboardModifier.MetaModifier)
for _ in range(5):
    fire(task_view)
check(closed(), "let go and hold it again: it closes once and stays closed")
QTest.qWait(1300)
check(open_overview() is not None and effect.property("visible"), "a moment later the key opens it again")
effect.setProperty("visible", False)
closed()
effect.setProperty("refuse", True)
fire(task_view)
QTest.qWait(1300)
effect.setProperty("refuse", False)
fire(task_view)
check(wait(lambda: view_window() is not None), "KWin did not start it (another effect was open): the next press opens it")
QTest.keyRelease(view_window(), Qt.Key_Tab, Qt.KeyboardModifier.MetaModifier)
effect.setProperty("visible", False)
closed()

# 4. Mouse.
win = open_overview()
photos = cards()[4]
QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, centre(photos))
check(closed() and LOG.activated[-1].property("caption") == "Photos" and not LOG.activated[-1].property("minimized"),
      "a click goes to that window (a minimized one comes back)")
win = open_overview()
QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, centre(find("overviewSearch"), 0.5))
QTest.qWait(150)
check(effect.property("visible"), "a click on the search field keeps the overview open")
QTest.mouseMove(win, centre(cards()[0]))
close0 = find("overviewClose-0")
check(wait(lambda: close0 is not None and close0.isVisible()), "the window under the mouse shows a close button")
files = cards()[0].property("window")
QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, centre(close0, 0.5))
check(wait(lambda: files.closed and len(cards()) == 6) and effect.property("visible"),
      "the close button closes that window; the overview stays")
music = next(c for c in cards() if c.property("window").property("caption") == "Music")
check(find(f"overviewClose-{music.property('index')}") is None or not find(f"overviewClose-{music.property('index')}").isVisible()
      or not music.property("window").property("closeable"), "a window that cannot be closed has no close button")
terminal = next(c for c in cards() if c.property("window").property("caption") == "Terminal")
term_window = terminal.property("window")
QTest.mouseClick(win, Qt.MiddleButton, Qt.NoModifier, centre(terminal))
check(wait(lambda: term_window.closed), "a middle click closes a window")
QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, QPoint(8, win.height() - 8))
check(closed(), "a click next to the windows closes the overview")

# 5. Gestures and no windows.
WINDOWS.set([])
up = next(h for d, f, h in LOG.gestures if d == 3)
down = next(h for d, f, h in LOG.gestures if d == 1)
fire(up)
check(wait(lambda: view_window() is not None and "No open windows" in visible_texts()),
      "four fingers up opens it; no windows: 'No open windows'")
fire(down)
check(closed(), "four fingers down closes it")

# 6. As on a real computer: KWin's list also has the taskbar and the wallpaper, which keep out of Alt+Tab (B215).
def shell_windows(active: bool = False) -> list[FakeWindow]:
    return [FakeWindow("", "", 1280, 56, closeable=False, skip=True),
            FakeWindow("", "", 1280, 800, closeable=False, skip=True, active=active)]


def marked() -> str | None:
    """The caption of the window with the mark, None when no window you can see has it."""
    card = next((c for c in cards() if c.property("index") == selected() and c.isVisible()), None)
    return card.property("window").property("caption") if card else None


def open_with(windows: list[FakeWindow]) -> QQuickWindow:
    if effect.property("visible"):
        fire(down)
        closed()
    WINDOWS.set(windows)
    return open_overview()


open_with(shell_windows())
check(wait(lambda: "No open windows" in visible_texts()), "only the taskbar and the wallpaper: 'No open windows' too")
seen = {}
for key in (Qt.Key_Down, Qt.Key_Up, Qt.Key_Right, Qt.Key_Left):
    win = open_with(shell_windows() + [FakeWindow(f"Window {n}", "files", 900, 600, minimized=True) for n in range(3)])
    before, said = marked(), len(warnings)
    QTest.keyClick(win, key)
    QTest.qWait(50)
    seen[Qt.Key(key).name] = (before, marked(), [w.split("main.qml:")[-1] for w in warnings[said:]])
check(seen == {"Key_Down": (None, "Window 0", []), "Key_Up": (None, "Window 0", []), "Key_Right": (None, "Window 0", []),
               "Key_Left": (None, "Window 2", [])} and "No open windows" not in visible_texts(),
      f"every window is minimized: each arrow key marks one ({seen})")

# The mark belongs to a window, not to a row of the list: others come and go before it.
three = [FakeWindow(t, "files", 900, 600, active=t == "Letters") for t in ("Files", "Letters", "Settings")]
win = open_with(shell_windows() + three)
seen = [marked()]
type_text(win, "set")
wait(lambda: len(cards()) == 1)
seen.append(marked())
for _ in range(3):
    QTest.keyClick(win, Qt.Key_Backspace)
wait(lambda: len(cards()) == 5)
seen.append(marked())
QTest.keyClick(win, Qt.Key_Return)
closed()
seen.append(LOG.activated[-1].property("caption"))
check(seen == ["Letters", "Settings", "Settings", "Settings"], f"after a search is erased the same window has the mark, and Enter goes there ({seen})")
win = open_with(three + shell_windows())
seen = [marked()]
three[0].closeWindow()
QTest.qWait(50)
seen.append(marked())
QTest.keyClick(win, Qt.Key_Right)
seen.append(marked())
three[2].closeWindow()
QTest.qWait(50)
seen.append(marked())
check(seen == ["Letters", "Letters", "Settings", "Letters"], f"another window closes: the mark stays; the marked one closes: it goes to the next ({seen})")
# The mouse rests on the second window that is found, and moves only afterwards.
win = open_with([FakeWindow(t, "files", 900, 600, active=t == "Other") for t in ("Set A", "Set B", "Other")])
for y in (460, 461):
    QTest.mouseMove(win, QPoint(1000, y))
    QTest.qWait(50)
type_text(win, "set")
wait(lambda: len(cards()) == 2)
QTest.qWait(100)
seen = [marked()]
QTest.mouseMove(win, QPoint(1000, 464))
QTest.qWait(50)
seen.append(marked())
check(seen == ["Set A", "Set B"], f"a search marks the first window it finds, not the one that comes under a mouse that rests ({seen})")
open_with(shell_windows(active=True) + [FakeWindow("Files", "files", 900, 600)])
check(marked() is None and selected() == -1, f"opened from the desktop: no window has the mark ({selected()})")
fire(down)
closed()
WINDOWS.set([])

# 7. The layout itself: one window keeps its own size; many windows fill rows without growing.
expr = QQmlExpression(engine.rootContext(), effect,
                      "JSON.stringify([arrange([{w: 800, h: 600}], 1200, 700, 28, 38),"
                      " arrange(Array(12).fill({w: 1600, h: 1000}), 1200, 700, 28, 38)])")
value, _ = expr.evaluate()
one, many = json.loads(value)
check(abs(one[0]["w"] - 800) < 1 and abs(one[0]["h"] - 600) < 1, f"one small window is shown at its own size {one[0]}")
check(len({r["row"] for r in many}) >= 3 and all(r["x"] >= 0 and r["x"] + r["w"] <= 1200.5 for r in many),
      f"12 big windows: in rows across the screen ({len({r['row'] for r in many})} rows)")

# 8. True black (OLED): the wallpaper is dimmed with pure black, so a black wallpaper stays #000000. Otherwise the
#    usual tint, exactly as before. (Kirigami.Theme is read when the overview opens.)
for black, expected in ((False, "#0b0c10"), (True, "#000000")):
    THEME["black"] = black
    win = open_overview()
    dim = find("overviewDim")
    colour = dim.property("color").name() if dim is not None else None
    check(colour == expected and dim.property("opacity") == 0.55,
          f"{'true black' if black else 'dark'}: the wallpaper is dimmed with {expected} ({colour})")
    QTest.keyClick(win, Qt.Key.Key_Escape)
    closed()
THEME["black"] = False


# 9. Big letters (Settings > Accessibility): the words grow along, as on Alt+Tab (B206).
def letters(points: float) -> dict[str, int]:
    """{text: letter size} of what the overview shows with this letter size."""
    font = app.font()
    font.setPointSizeF(points)
    app.setFont(font)
    win = open_overview()
    sizes = {i.property("text"): i.property("font").pixelSize() for i in items(win.contentItem())
             if i.metaObject().className().startswith("QQuickText") and i.isVisible() and len(i.property("text")) > 1}   # (no icons)
    QTest.keyClick(win, Qt.Key.Key_Escape)
    closed()
    return sizes


normal, big = letters(10), letters(15)
WINDOWS.set(sample())
normal, big = {**normal, **letters(10)}, {**big, **letters(15)}
letters(10)
WINDOWS.set([])
check({"Settings", "Search for a window", "No open windows"} <= set(normal) and set(big) == set(normal)
      and all(big[t] >= 1.4 * normal[t] for t in normal), f"Big letters: every text of the overview grows ({normal} -> {big})")

# Settings > Accessibility > Animation effects off: the overview is there at once (B227).
WINDOWS.set(sample())
fades = {}
for on in (True, False):
    fake_units_qml.animations(engine, on)
    fades[on] = fake_units_qml.on_the_way(lambda: round(find("overviewView").opacity(), 2) if find("overviewView") else 0,
                                          lambda: fire(LOG.shortcuts["Overview"][1]))
    QTest.keyClick(view_window(), Qt.Key.Key_Escape)
    closed()
fake_units_qml.animations(engine, True)
check(bool(fades[True]) and not fades[False], f"Animation effects: the overview fades in, with the effects off not ({fades})")

if PHOTO:
    shot.save(PHOTO)
    print(f"Screenshot: {PHOTO}")
serious = [w for w in warnings if "main.qml" in w]
check(not serious, f"no QML warnings from the overview {serious[:3]}")
meta = json.loads((PACKAGE / "metadata.json").read_text(encoding="utf-8"))
check(meta.get("KPackageStructure") == "KWin/Effect" and meta.get("X-Plasma-API") == "declarativescript"
      and meta["KPlugin"].get("Id") == "bugos_overview" and meta["KPlugin"].get("EnabledByDefault") is True,
      "metadata.json: a QML KWin effect, id bugos_overview, on by default")
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
