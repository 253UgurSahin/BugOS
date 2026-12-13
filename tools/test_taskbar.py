#!/usr/bin/env python3
"""Test of the task list on the BugOS taskbar (system_files/usr/share/bugos/shell/Takenlijst.qml).

The real task list reads the windows from KWin through libtaskmanager (org.kde.taskmanager), which is not here. This
test puts a stand-in TasksModel in its place (same names as libtaskmanager Plasma/6.5: launcherList, SortManual,
move(), syncLaunchers(), makeModelIndex(), request*() and the roles the task list reads) and drives the task list with
real mouse events. What it checks:
  - a click on a pinned app starts it, on an open app activates or minimizes it; middle click: a new window;
  - drag to reorder ("taakbalk iconen verplaatsen net als windows"): below the drag threshold a press stays a click;
    past it the button follows the mouse, the others slide aside (the gap), and on release the task moves, the
    release is not a click, and the new order of the pinned apps is reported (the shell saves it);
  - an open app that is not pinned can be dragged between pinned ones: it keeps that place, the pinned order stays;
  - dragging past the ends stops at the first or last place; dragging back to where it was changes nothing;
  - the right-click menu: Pin to / Unpin from taskbar and Pin to / Unpin from Start
    ("pin to start moet een optie zijn").

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_taskbar.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from enum import IntEnum
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import (  # noqa: E402
    Q_ARG, Property, QAbstractListModel, QEnum, QEvent, QMetaObject, QModelIndex, QPointF, Qt, QUrl, Signal, Slot,
)
from PySide6.QtGui import QGuiApplication, QMouseEvent  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SHELL = ROOT / "system_files" / "usr" / "share" / "bugos" / "shell"
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


class TasksModel(QAbstractListModel):
    """Stand-in for libtaskmanager's TasksModel: pinned apps (launchers) and windows, one row per app."""

    @QEnum
    class GroupMode(IntEnum):
        GroupDisabled = 0
        GroupApplications = 1

    @QEnum
    class SortMode(IntEnum):
        SortDisabled = 0
        SortManual = 1
        SortAlpha = 2

    ROLES = {Qt.ItemDataRole.DisplayRole: b"display", Qt.ItemDataRole.DecorationRole: b"decoration",
             Qt.ItemDataRole.UserRole + 1: b"IsLauncher", Qt.ItemDataRole.UserRole + 2: b"IsActive",
             Qt.ItemDataRole.UserRole + 3: b"LauncherUrlWithoutIcon", Qt.ItemDataRole.UserRole + 4: b"ChildCount"}
    launcherListChanged = Signal()
    last = None   # the model the QML made (for the test)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict] = []
        self._launchers: list[str] = []
        self.calls: list[str] = []
        self._group = self._sort = 0
        self._sep = self._in_place = self._filter = False
        TasksModel.last = self

    # Properties the task list sets.
    groupMode = Property(int, lambda s: s._group, lambda s, v: setattr(s, "_group", v))
    sortMode = Property(int, lambda s: s._sort, lambda s, v: setattr(s, "_sort", v))
    separateLaunchers = Property(bool, lambda s: s._sep, lambda s, v: setattr(s, "_sep", v))
    launchInPlace = Property(bool, lambda s: s._in_place, lambda s, v: setattr(s, "_in_place", v))
    filterByVirtualDesktop = Property(bool, lambda s: s._filter, lambda s, v: setattr(s, "_filter", v))

    def _get_launchers(self):
        return self._launchers

    def _set_launchers(self, value):
        value = [str(v) for v in (value.toVariant() if hasattr(value, "toVariant") else value)]
        if value == self._launchers:
            return
        self._launchers = value
        self.beginResetModel()
        rest = [r for r in self.rows if not r["IsLauncher"] or r["LauncherUrlWithoutIcon"] in value]
        known = {r["LauncherUrlWithoutIcon"] for r in rest}
        new = [self._row(u.split(":")[1].removesuffix(".desktop"), u, launcher=True) for u in value if u not in known]
        # Like libtaskmanager: the pinned apps first, in the order of the list; then the other windows.
        pinned = sorted([r for r in rest + new if r["LauncherUrlWithoutIcon"] in value],
                        key=lambda r: value.index(r["LauncherUrlWithoutIcon"]))
        self.rows = pinned + [r for r in rest if r["LauncherUrlWithoutIcon"] not in value]
        self.endResetModel()
        self.launcherListChanged.emit()

    launcherList = Property("QVariantList", _get_launchers, _set_launchers, notify=launcherListChanged)

    @staticmethod
    def _row(name, url, launcher=False, active=False):
        return {"display": name, "decoration": "app", "IsLauncher": launcher, "IsActive": active,
                "LauncherUrlWithoutIcon": url, "ChildCount": 0 if launcher else 1}

    def add_window(self, name, url, active=False):
        """A window opens: in place of its pinned app (launchInPlace), or at the end."""
        for i, r in enumerate(self.rows):
            if r["LauncherUrlWithoutIcon"] == url and r["IsLauncher"]:
                r.update(IsLauncher=False, IsActive=active, ChildCount=1, display=name)
                self.dataChanged.emit(self.index(i), self.index(i))
                return
        self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows))
        self.rows.append(self._row(name, url, active=active))
        self.endInsertRows()

    def set_active(self, name, active):
        """A window becomes (in)active, as KWin reports it."""
        for i, r in enumerate(self.rows):
            if r["display"] == name:
                r["IsActive"] = active
                self.dataChanged.emit(self.index(i), self.index(i))

    def rowCount(self, parent=QModelIndex()):  # noqa: N802
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role):
        name = self.ROLES.get(role)
        return self.rows[index.row()].get(name.decode()) if name and index.isValid() else None

    def roleNames(self):  # noqa: N802
        return self.ROLES

    def names(self):
        return [r["display"] for r in self.rows]

    @Slot(int, result=int)
    def makeModelIndex(self, row):  # noqa: N802
        return row

    @Slot(int)
    def requestNewInstance(self, row):  # noqa: N802
        self.calls.append(f"new:{self.rows[row]['display']}")

    @Slot(int)
    def requestActivate(self, row):  # noqa: N802
        self.calls.append(f"activate:{self.rows[row]['display']}")

    @Slot(int)
    def requestToggleMinimized(self, row):  # noqa: N802
        self.calls.append(f"minimize:{self.rows[row]['display']}")

    @Slot(int)
    def requestClose(self, row):  # noqa: N802
        self.calls.append(f"close:{self.rows[row]['display']}")

    @Slot(int, int, result=bool)
    def move(self, row, new_pos):
        """Like TasksModel::move in SortManual mode: one row to a new place, at once."""
        if row == new_pos or not (0 <= row < len(self.rows)) or not (0 <= new_pos < len(self.rows)):
            return False
        self.beginMoveRows(QModelIndex(), row, row, QModelIndex(), new_pos + 1 if new_pos > row else new_pos)
        self.rows.insert(new_pos, self.rows.pop(row))
        self.endMoveRows()
        self.calls.append(f"move:{row}->{new_pos}")
        return True

    @Slot()
    def syncLaunchers(self):  # noqa: N802
        """Like TasksModel::syncLaunchers: the launcher list follows the order of the rows."""
        order = [r["LauncherUrlWithoutIcon"] for r in self.rows if r["LauncherUrlWithoutIcon"] in self._launchers]
        if order != self._launchers:
            self._launchers = order
            self.launcherListChanged.emit()
        self.calls.append("sync")


stand_ins = Path(tempfile.mkdtemp(prefix="bugos-taskbar-"))
(stand_ins / "org/kde/kirigami").mkdir(parents=True)
(stand_ins / "org/kde/kirigami/qmldir").write_text("module org.kde.kirigami\nIcon 2.0 Icon.qml\n")
(stand_ins / "org/kde/kirigami/Icon.qml").write_text(
    "import QtQuick\nRectangle { property var source; property bool roundToIconSize; color: '#DE2F3E'; radius: 4 }\n")

app = QGuiApplication(sys.argv)
qmlRegisterType(TasksModel, "org.kde.taskmanager", 0, 1, "TasksModel")
engine = QQmlApplicationEngine()
engine.addImportPath(str(stand_ins))
warnings: list[str] = []
engine.warnings.connect(lambda ws: warnings.extend(w.toString() for w in ws))

PINNED = ["applications:files.desktop", "applications:browser.desktop", "applications:store.desktop",
          "applications:settings.desktop"]
QML = f"""
import QtQuick
import QtQuick.Window
import "{QUrl.fromLocalFile(str(SHELL)).toString()}"
Window {{
    width: 600; height: 56; visible: true
    property var menus: []
    property var reorders: []
    property var startPins: []
    property var taskbarPins: []
    property alias list: taskList
    Takenlijst {{
        id: taskList
        objectName: "taskList"
        x: 20; y: 8
        knopMaat: 40
        launchers: {PINNED!r}
        startIds: ["browser.desktop"]
        onMenuVraag: (rows, x, back) => {{ menus.push({{ rows: rows, back: back }}) }}
        onReordered: order => {{ reorders.push(order) }}
        onPinToStart: (id, pin) => {{ startPins.push(id + ":" + pin) }}
        onVastzetten: (url, pin) => {{ taskbarPins.push(url + ":" + pin) }}
    }}
    function choose(menu, action) {{
        const row = menus[menu].rows.find(r => r.doe === action)
        if (row) menus[menu].back(row)
        return row ? row.tekst : ""
    }}
}}
"""
engine.loadData(QML.encode(), QUrl.fromLocalFile(str(SHELL / "test-taskbar.qml")))
check(bool(engine.rootObjects()), f"the task list loads with the stand-in TasksModel ({warnings[:3]})")
if not engine.rootObjects():
    sys.exit(1)
win = engine.rootObjects()[0]
from PySide6.QtQuick import QQuickItem  # noqa: E402
task_list = win.findChild(QQuickItem, "taskList")
model = TasksModel.last


def wait(ms: int = 50) -> None:
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def prop(obj, name):
    v = obj.property(name)
    return v.toVariant() if hasattr(v, "toVariant") else v


def buttons():
    """The task buttons, in model order (the Repeater keeps them in the Row in that order)."""
    items = [c for c in task_list.childItems() if c.property("gap") is not None]
    return sorted(items, key=lambda b: b.property("index"))


def centre(i: int) -> QPointF:
    b = buttons()[i]
    return b.mapToScene(QPointF(b.width() / 2, b.height() / 2))


def send(kind, pos: QPointF, button, held) -> None:
    ev = QMouseEvent(kind, pos, pos, win.mapToGlobal(pos), button, held, Qt.KeyboardModifier.NoModifier)
    QGuiApplication.sendEvent(win, ev)
    app.processEvents()


def click(i: int, button=Qt.MouseButton.LeftButton) -> None:
    p = centre(i)
    send(QEvent.Type.MouseButtonPress, p, button, button)
    send(QEvent.Type.MouseButtonRelease, p, button, Qt.MouseButton.NoButton)
    wait(30)


def drag(i: int, dx: float, steps: int = 8, release: bool = True, check_midway=None) -> None:
    start = centre(i)
    left = Qt.MouseButton.LeftButton
    send(QEvent.Type.MouseButtonPress, start, left, left)
    for n in range(1, steps + 1):
        send(QEvent.Type.MouseMove, QPointF(start.x() + dx * n / steps, start.y()), Qt.MouseButton.NoButton, left)
        wait(5)
    if check_midway:
        check_midway()
    if release:
        send(QEvent.Type.MouseButtonRelease, QPointF(start.x() + dx, start.y()), left, Qt.MouseButton.NoButton)
        wait(300)


wait(200)
model.add_window("browser", "applications:browser.desktop", active=True)   # the pinned browser has a window open
model.add_window("terminal", "applications:terminal.desktop")             # an app that is not pinned
wait(100)
check(model.names() == ["files", "browser", "store", "settings", "terminal"] and len(buttons()) == 5,
      f"four pinned apps and one open app that is not pinned ({model.names()})")
check(prop(model, "sortMode") == 1 and prop(model, "launchInPlace") is True,
      "the task list asks for manual order (SortManual) with windows in place of their pinned app")

# Clicks still work.
click(0)
click(1)
click(4)
click(2, Qt.MouseButton.MiddleButton)
check(model.calls == ["new:files", "minimize:browser", "activate:terminal", "new:store"],
      "click: start a pinned app, minimize the active window, activate another; middle click: new window "
      f"({model.calls})")

# Clicking the taskbar gives it keyboard focus, so KWin makes the window inactive before the click arrives. The
# button of the window that was active last still minimizes it; the next click brings it back (2026-12-13).
model.calls.clear()
model.set_active("browser", False)   # (the click above minimized it)
wait(20)
model.set_active("browser", True)
wait(20)
model.set_active("browser", False)   # the taskbar took the focus
wait(20)
click(1)
model.set_active("terminal", True)
wait(20)
model.set_active("terminal", False)
wait(20)
click(1)
click(4)
click(4)
check(model.calls == ["minimize:browser", "activate:browser", "minimize:terminal", "activate:terminal"],
      "click on the app you were working in: minimized, even though the taskbar took the focus; click again: back; "
      f"another app's button activates it ({model.calls})")
model.set_active("browser", True)
model.set_active("browser", False)
model.set_active("terminal", True)
model.set_active("terminal", False)
wait(20)

# A tiny move while clicking is still a click (the drag threshold).
model.calls.clear()
threshold = prop(task_list, "dragThreshold")
drag(0, threshold - 2, steps=2)
check(model.calls == ["new:files"] and model.names()[0] == "files" and not prop(win, "reorders"),
      f"moving less than the drag threshold ({threshold} px) is a click, not a drag ({model.calls})")

# Drag the first pinned app two places to the right.
model.calls.clear()
step = prop(task_list, "step")


def midway():
    b = buttons()
    gaps = [round(x.property("gap")) for x in b]
    check(prop(task_list, "dragIndex") == 0 and prop(task_list, "dropIndex") == 2,
          f"while dragging: the app is picked up and would land on place 3 ({prop(task_list, 'dropIndex')})")
    check(gaps == [0, -round(step), -round(step), 0, 0],
          f"while dragging: the two apps it passed slide aside to make room ({gaps})")
    check(model.names() == ["files", "browser", "store", "settings", "terminal"],
          "while dragging: nothing moves in the model yet")


drag(0, 2 * step + 6, check_midway=midway)
check(model.names() == ["browser", "store", "files", "settings", "terminal"],
      f"on release the app lands in its new place ({model.names()})")
check("move:0->2" in model.calls and "sync" in model.calls and not any(c.startswith("new:") for c in model.calls),
      f"the release moves the task (TasksModel.move, syncLaunchers) and does not start the app ({model.calls})")
reorders = prop(win, "reorders")
check(reorders == [["applications:browser.desktop", "applications:store.desktop", "applications:files.desktop",
                    "applications:settings.desktop"]],
      f"the new order of the pinned apps goes to the shell, which saves it ({reorders})")
check(prop(task_list, "dragIndex") == -1 and all(round(b.property("gap")) == 0 for b in buttons()),
      "after the drop no gaps are left")
wait(300)
xs = [round(b.x() + b.property("landing")) for b in buttons()]
check(all(abs(round(b.property("landing"))) == 0 for b in buttons()) and xs == sorted(xs),
      f"the dropped app glides into its slot and the row is in order again ({xs})")

# Drag the open app that is not pinned between pinned apps: it stays there; the pinned order does not change.
model.calls.clear()
drag(4, -3 * step)
check(model.names() == ["browser", "terminal", "store", "files", "settings"],
      f"an open app that is not pinned can be dragged between pinned ones ({model.names()})")
check(len(prop(win, "reorders")) == 1,
      f"the pinned order did not change, so nothing new to save ({prop(win, 'reorders')})")

# Past the ends: it stops at the first place. Back to where it was: nothing changes.
model.calls.clear()
drag(3, -20 * step)
check(model.names()[0] == "files" and "move:3->0" in model.calls,
      f"dragging far past the left end stops at the first place ({model.names()})")
model.calls.clear()
drag(2, step * 0.3)
check(not any(c.startswith("move") for c in model.calls) and not any(c.startswith("new:") for c in model.calls),
      f"dragging a little and letting go in the same place changes nothing ({model.calls})")

# Right-click menu: pin to taskbar / Start.
click(model.names().index("terminal"), Qt.MouseButton.RightButton)
menus = prop(win, "menus")
check(len(menus) == 1, "right click opens the app's menu")
def menu_texts(i):
    return [r.get("tekst", "") for r in prop(win, "menus")[i]["rows"]]


t0 = menu_texts(0)
check(any(t in ("Vastmaken aan taakbalk", "Pin to taskbar") for t in t0)
      and any(t in ("Vastmaken aan Start", "Pin to Start") for t in t0),
      f"an app that is not pinned: Pin to taskbar and Pin to Start ({t0})")
QMetaObject.invokeMethod(win, "choose", Q_ARG("QVariant", 0), Q_ARG("QVariant", "startVast"))
QMetaObject.invokeMethod(win, "choose", Q_ARG("QVariant", 0), Q_ARG("QVariant", "vast"))
check(prop(win, "startPins") == ["terminal.desktop:true"]
      and prop(win, "taskbarPins") == ["applications:terminal.desktop:true"],
      f"Pin to Start and Pin to taskbar go to the shell ({prop(win, 'startPins')}, {prop(win, 'taskbarPins')})")
click(model.names().index("browser"), Qt.MouseButton.RightButton)
t1 = menu_texts(1)
check(any(t in ("Losmaken van Start", "Unpin from Start") for t in t1)
      and any(t in ("Losmaken van taakbalk", "Unpin from taskbar") for t in t1)
      and any(t in ("Venster sluiten", "Close window") for t in t1),
      f"an app on Start and on the taskbar, with a window: Unpin from Start/taskbar and Close window ({t1})")
QMetaObject.invokeMethod(win, "choose", Q_ARG("QVariant", 1), Q_ARG("QVariant", "startLos"))
QMetaObject.invokeMethod(win, "choose", Q_ARG("QVariant", 1), Q_ARG("QVariant", "sluit"))
check(prop(win, "startPins")[-1] == "browser.desktop:false" and model.calls[-1] == "close:browser",
      f"Unpin from Start and Close window ({prop(win, 'startPins')}, {model.calls[-1:]})")

serious = [w for w in warnings if "image://" not in w]
check(not serious, f"no QML warnings ({serious[:3]})")
print(f"{failures} failure(s).")
sys.exit(1 if failures else 0)
