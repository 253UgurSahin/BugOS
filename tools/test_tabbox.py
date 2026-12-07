#!/usr/bin/env python3
"""Test of the BugOS window switcher (Alt+Tab): system_files/usr/share/kwin-wayland/tabbox/bugos.

KWin is not here, so stand-ins take the place of its QML types, with the same names and the same shape as KWin
Plasma/6.5 (src/tabbox/switcheritem.h, clientmodel.cpp):
  - org.kde.kwin: TabBoxSwitcher (model, visible, screenGeometry, currentIndex, noModifierGrab; one child only,
    like KWin's default property 'item') and WindowThumbnail (wId);
  - org.kde.plasma.core: Dialog (a window holding mainItem) and Types.Floating;
  - org.kde.kirigami: Icon (source, color, isMask);
  - the model: roles caption, icon, windowId, minimized, closeable, and activate(index) / close(index).
What we check:
  - the file loads without errors or warnings (if it does not, KWin has no switcher at all);
  - the window opens only while the switcher is visible, centred on the screen, a card per window;
  - KWin moving the selection moves the red frame, and the arrow keys move KWin's selection (wrapping round);
  - a click on a card brings that window to the front, the round button closes it;
  - many windows wrap into rows that fit the screen; no windows: a short message;
  - light and dark: the text colour of the colour scheme and the BugOS red.

With BUGOS_TABBOX_FOTO=<file.png> it also saves screenshots (light and dark).
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_tabbox.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import (  # noqa: E402
    QAbstractListModel,
    QByteArray,
    QModelIndex,
    QPoint,
    QPointF,
    QRect,
    Qt,
    QUrl,
    Slot,
)
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPalette  # noqa: E402
from PySide6.QtQml import QQmlComponent, QQmlEngine  # noqa: E402
from PySide6.QtQuick import QQuickItem, QQuickWindow  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "system_files" / "usr" / "share" / "kwin-wayland" / "tabbox" / "bugos"
MAIN = PACKAGE / "contents" / "ui" / "main.qml"
PHOTO = os.environ.get("BUGOS_TABBOX_FOTO", "")
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


STAND_INS = {
    "org/kde/kwin/qmldir": "module org.kde.kwin\nTabBoxSwitcher 3.0 TabBoxSwitcher.qml\n"
                           "WindowThumbnail 3.0 WindowThumbnail.qml\n",
    # Like KWin's SwitcherItem: a plain object whose default property holds exactly one object.
    "org/kde/kwin/TabBoxSwitcher.qml": """import QtQml
QtObject {
    default property QtObject item
    property var model
    property rect screenGeometry
    property bool visible: false
    property int currentIndex: 0
    property bool noModifierGrab: false
    property bool allDesktops: false
    property bool compositing: true
    property bool automaticallyHide: false
}
""",
    # A drawn stand-in for the live preview: a small window in the colour that goes with its id.
    "org/kde/kwin/WindowThumbnail.qml": """import QtQuick
Item {
    id: thumb
    property var wId
    readonly property var tints: ["#2F7BF5", "#1FA35B", "#F2711C", "#8B5CF6", "#0EA5A4", "#E2457A", "#E8A317"]
    readonly property real aspect: 1.6
    Rectangle {
        anchors.centerIn: parent
        width: Math.min(parent.width, parent.height * thumb.aspect)
        height: width / thumb.aspect
        radius: 6
        color: "#FFFFFF"
        border.color: "#22000000"
        clip: true
        Rectangle { width: parent.width; height: parent.height * 0.16; color: "#F6F5F5" }
        Rectangle {
            x: parent.width * 0.06; y: parent.height * 0.26
            width: parent.width * 0.26; height: parent.height * 0.64; radius: 4
            color: thumb.tints[String(thumb.wId).charCodeAt(1) % thumb.tints.length]
            opacity: 0.85
        }
        Column {
            x: parent.width * 0.38; y: parent.height * 0.28; spacing: parent.height * 0.08
            Repeater {
                model: 4
                Rectangle { width: (index % 2 ? 0.42 : 0.54) * thumb.width; height: 5; radius: 2; color: "#E6E2E2" }
            }
        }
    }
}
""",
    "org/kde/plasma/core/qmldir": "module org.kde.plasma.core\nDialog 2.0 Dialog.qml\nTypes 2.0 Types.qml\n",
    "org/kde/plasma/core/Types.qml": "import QtQml\nQtObject { enum Location { Floating = 0 } }\n",
    # Like PlasmaCore.Dialog: a window with the Plasma frame around mainItem (here: a BugOS-like card).
    "org/kde/plasma/core/Dialog.qml": """import QtQuick
import QtQuick.Window
Window {
    id: dialog
    objectName: "switcherDialog"
    property Item mainItem
    property int location
    readonly property int pad: 12
    SystemPalette { id: pal; colorGroup: SystemPalette.Active }
    color: "transparent"
    width: mainItem ? mainItem.width + 2 * pad : 10
    height: mainItem ? mainItem.height + 2 * pad : 10
    Rectangle {
        id: frame
        anchors.fill: parent
        radius: 18
        color: pal.window
        border.color: Qt.rgba(pal.windowText.r, pal.windowText.g, pal.windowText.b, 0.12)
    }
    onMainItemChanged: {
        if (mainItem) {
            mainItem.parent = dialog.contentItem;
            mainItem.x = pad;
            mainItem.y = pad;
            mainItem.forceActiveFocus();
        }
    }
}
""",
    "org/kde/kirigami/qmldir": "module org.kde.kirigami\nIcon 2.0 Icon.qml\n",
    # App icons as a coloured tile with a letter; window-close as a cross.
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
        visible: icon.name !== "window-close"
        anchors.fill: parent
        radius: width * 0.28
        color: icon.tints[icon.name] || "#0EA5A4"
        Text {
            anchors.centerIn: parent
            text: icon.name.charAt(0).toUpperCase()
            color: "white"
            font.pixelSize: parent.height * 0.55
            font.bold: true
        }
    }
    Repeater {
        model: icon.name === "window-close" ? 2 : 0
        Rectangle {
            anchors.centerIn: parent
            width: icon.width * 0.85; height: 2; radius: 1
            color: icon.color
            rotation: index ? -45 : 45
        }
    }
}
""",
}


class Windows(QAbstractListModel):
    """KWin's ClientModel, as far as the switcher sees it."""

    ROLES = {Qt.UserRole + 1: b"caption", Qt.UserRole + 2: b"icon", Qt.UserRole + 3: b"windowId",
             Qt.UserRole + 4: b"minimized", Qt.UserRole + 5: b"closeable", Qt.UserRole + 6: b"desktopName"}

    def __init__(self, rows: list[dict]) -> None:
        super().__init__()
        self.rows = rows
        self.activated: list[int] = []
        self.closed: list[int] = []

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.rows)

    def roleNames(self) -> dict:
        return {k: QByteArray(v) for k, v in self.ROLES.items()}

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid() or role not in self.ROLES:
            return None
        return self.rows[index.row()].get(self.ROLES[role].decode())

    @Slot(int)
    def activate(self, row: int) -> None:
        self.activated.append(row)

    @Slot(int)
    def close(self, row: int) -> None:
        self.closed.append(row)
        self.beginRemoveRows(QModelIndex(), row, row)
        del self.rows[row]
        self.endRemoveRows()


def row(caption: str, icon: str, wid: str, minimized: bool = False, closeable: bool = True) -> dict:
    return {"caption": caption, "icon": icon, "windowId": wid, "minimized": minimized, "closeable": closeable,
            "desktopName": "Desktop 1"}


def sample() -> list[dict]:
    return [
        row("Files — Documents", "files", "{a1}"),
        row("Settings", "settings", "{b2}"),
        row("Terminal", "terminal", "{c3}"),
        row("Text editor — notes about the trip to the coast in the summer.txt", "editor", "{d4}"),
        row("Photos", "photos", "{e5}", minimized=True),
        row("Music", "music", "{f6}", closeable=False),
    ]


def wait(condition, seconds: float = 3.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QGuiApplication.processEvents()
        if condition():
            return True
        QTest.qWait(20)
    return condition()


app = QGuiApplication(sys.argv)
stand_ins = Path(tempfile.mkdtemp(prefix="bugos-tabbox-"))
for rel, text in STAND_INS.items():
    (stand_ins / rel).parent.mkdir(parents=True, exist_ok=True)
    (stand_ins / rel).write_text(text, encoding="utf-8")

engine = QQmlEngine()
engine.addImportPath(str(stand_ins))
warnings: list[str] = []
engine.warnings.connect(lambda ws: warnings.extend(w.toString() for w in ws))


def palette(dark: bool) -> QPalette:
    pal = QPalette()
    bg, fg = (QColor("#111216"), QColor("#EDEEF1")) if dark else (QColor("#F6F5F5"), QColor("#16171C"))
    for role, colour in ((QPalette.Window, bg), (QPalette.WindowText, fg), (QPalette.Base, bg), (QPalette.Text, fg)):
        pal.setColor(role, colour)
    return pal


keep: list = []  # Python must not throw these away while QML still uses them


def load(rows: list[dict], dark: bool = False, screen: QRect = QRect(0, 0, 1920, 1080)):  # noqa: B008
    app.setPalette(palette(dark))
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(MAIN)))
    switcher = component.create()
    if switcher is None:
        return None, None, [e.toString() for e in component.errors()]
    QQmlEngine.setObjectOwnership(switcher, QQmlEngine.CppOwnership)
    model = Windows(rows)
    keep.extend([component, switcher, model])
    switcher.setProperty("model", model)
    switcher.setProperty("screenGeometry", screen)
    switcher.setProperty("currentIndex", 1)
    return switcher, model, []


def dialog_window() -> QQuickWindow | None:
    found = [w for w in QGuiApplication.topLevelWindows() if w.objectName() == "switcherDialog" and w.isVisible()]
    return found[-1] if found else None


def items(root: QQuickItem):
    """Every item under root, following the visual tree (delegates have no QObject parent to search)."""
    for child in root.childItems():
        yield child
        yield from items(child)


def find(window: QQuickWindow, name: str) -> QQuickItem | None:
    return next((i for i in items(window.contentItem()) if i.objectName() == name), None)


def texts(root: QQuickItem) -> list[QQuickItem]:
    return [i for i in items(root) if i.metaObject().className().startswith("QQuickText")]


def centre(item: QQuickItem) -> QPoint:
    p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    return QPoint(int(p.x()), int(p.y()))


def grab(window: QQuickWindow) -> QImage:
    return window.grabWindow()


# 1. Loading and opening.
switcher, model, errors = load(sample())
check(switcher is not None and not errors, f"the switcher loads (KWin would otherwise have no Alt+Tab) {errors[:2]}")
if switcher is None:
    sys.exit(1)
check(dialog_window() is None, "closed: no window while the switcher is not shown")
switcher.setProperty("visible", True)
check(wait(lambda: dialog_window() is not None), "Alt+Tab: the window opens")
win = dialog_window()
win.requestActivate()
wait(lambda: win.isActive(), 2)
grid = find(win, "switcherGrid")
check(grid is not None and grid.property("count") == 6, "a card per window (6)")
check(abs(win.x() + win.width() / 2 - 960) <= 1 and abs(win.y() + win.height() / 2 - 540) <= 1,
      f"centred on the screen ({win.x()}, {win.y()}, {win.width()} x {win.height()})")
check(grid.property("currentIndex") == 1, "the card KWin is on (the previous window) has the frame")

# 2. KWin moves the selection; the arrow keys move KWin's selection.
switcher.setProperty("currentIndex", 3)
check(wait(lambda: grid.property("currentIndex") == 3), "Alt+Tab again: the frame moves along")
card3 = find(win, "window-3")
check(card3 is not None and card3.property("current"), "the current card knows it is current")
QTest.keyClick(win, Qt.Key_Right)
check(wait(lambda: switcher.property("currentIndex") == 4), "arrow right: KWin's selection moves to the next window")
QTest.keyClick(win, Qt.Key_Right)
QTest.keyClick(win, Qt.Key_Right)
check(wait(lambda: switcher.property("currentIndex") == 0), "past the last window it starts again at the first")
QTest.keyClick(win, Qt.Key_Left)
check(wait(lambda: switcher.property("currentIndex") == 5), "arrow left from the first: the last window")

# 3. Long titles fit, minimized windows are dimmer.
check(any(t.property("truncated") for t in texts(card3)), "a long title is cut off with … (it stays on one line)")

if PHOTO:
    switcher.setProperty("currentIndex", 1)
    wait(lambda: grid.property("currentIndex") == 1)
    QTest.qWait(100)
    light = grab(win)

# 4. Mouse: a click brings a window to the front; the round button closes it.
card2 = find(win, "window-2")
QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, centre(card2))
check(wait(lambda: model.activated == [2]), f"a click on a card brings that window to the front {model.activated}")
switcher.setProperty("currentIndex", 2)
wait(lambda: grid.property("currentIndex") == 2)
close2 = find(win, "close-2")
check(close2 is not None and close2.isVisible(), "the current card shows its close button")
close5 = find(win, "close-5")
check(close5 is not None and not close5.isVisible(), "a window that cannot be closed has no close button")
QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, centre(close2))
check(wait(lambda: model.closed == [2] and grid.property("count") == 5), "the close button closes that window")

# 5. Closing the switcher closes the window.
switcher.setProperty("visible", False)
check(wait(lambda: dialog_window() is None), "letting go of Alt: the window goes away")

# 6. Many windows: rows that fit the screen; no windows: a message.
many = [row(f"Window {i}", "files", f"{{m{i}}}") for i in range(20)]
switcher2, _, _ = load(many, screen=QRect(0, 0, 1600, 900))
switcher2.setProperty("visible", True)
wait(lambda: dialog_window() is not None)
w2 = dialog_window()
content = find(w2, "switcherContent")
check(content is not None and content.property("columns") == 6 and w2.width() <= 1600,
      f"20 windows on a small screen: 6 per row, within the screen ({content.property('columns')}, {w2.width()})")
check(content.height() <= 900 * 0.7, "and not higher than the screen allows (it scrolls)")
switcher2.setProperty("visible", False)
wait(lambda: dialog_window() is None)
switcher3, _, _ = load([])
switcher3.setProperty("visible", True)
wait(lambda: dialog_window() is not None)
w3 = dialog_window()
empty = [t for t in texts(w3.contentItem()) if t.isVisible()]
check(any("No open windows" in (t.property("text") or "") for t in empty), "no windows: 'No open windows'")
switcher3.setProperty("visible", False)
wait(lambda: dialog_window() is None)

# 7. Dark: the light text of the colour scheme and the lighter BugOS red.
switcher4, _, _ = load(sample(), dark=True)
check(switcher4.property("dark") and QColor(switcher4.property("accent")).name() == "#ea3b4b"
      and QColor(switcher4.property("ink")).name() == "#edeef1", "dark: light text and the BugOS red for dark")
check(not switcher.property("dark") and QColor(switcher.property("accent")).name() == "#de2f3e", "light: the BugOS red")
if PHOTO:
    switcher4.setProperty("visible", True)
    wait(lambda: dialog_window() is not None)
    w4 = dialog_window()
    QTest.qWait(100)
    dark_img = grab(w4)
    switcher4.setProperty("visible", False)
    margin = 60
    width = max(light.width(), dark_img.width()) + 2 * margin
    sheet = QImage(width, light.height() + dark_img.height() + 3 * margin, QImage.Format_ARGB32)
    sheet.fill(QColor("#9E5560"))
    p = QPainter(sheet)
    p.fillRect(0, 0, width, light.height() + margin * 3 // 2, QColor("#D9C9CB"))
    p.fillRect(0, light.height() + margin * 3 // 2, width, sheet.height(), QColor("#2A1C22"))
    p.drawImage((width - light.width()) // 2, margin, light)
    p.drawImage((width - dark_img.width()) // 2, light.height() + 2 * margin, dark_img)
    p.end()
    sheet.save(PHOTO)
    print(f"Screenshot: {PHOTO}")

serious = [w for w in warnings if "main.qml" in w]
check(not serious, f"no QML warnings from the switcher {serious[:3]}")
check((PACKAGE / "metadata.json").read_text(encoding="utf-8").count('"KWin/WindowSwitcher"') == 1
      and '"Id": "bugos"' in (PACKAGE / "metadata.json").read_text(encoding="utf-8"),
      "metadata.json: a KWin window switcher with the id bugos (kwinrc LayoutName=bugos)")
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
