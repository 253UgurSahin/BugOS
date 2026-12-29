#!/usr/bin/env python3
"""Test of the task list on the BugOS taskbar (system_files/usr/share/bugos/shell/Takenlijst.qml).

The real task list reads the windows from KWin through libtaskmanager (org.kde.taskmanager), which is not here. This
test puts a stand-in TasksModel in its place (same names as libtaskmanager Plasma/6.5: launcherList, SortManual,
move(), syncLaunchers(), makeModelIndex(), request*() and the roles the task list reads) and drives the task list with
real mouse events. What it checks:
  - a click on a pinned app starts it, on an open app activates or minimizes it; middle click: a new window;
  - bringing an app to the front, with a stand-in that acts like KWin and libtaskmanager (requestActivate on a group
    does nothing; StackingOrder): an app with more windows (Steam) comes to the front with its most recently used
    window, also when another app (Chrome) is in front, when Steam has the focus but is behind, or when it was active
    last but got covered; the app in front minimizes (each window, not the group toggle) and the next click brings
    those windows back ("chrome is actief en als ik op steam klik opent het niet op de voorgrond"); the app's own
    keep-above window (Chrome's picture-in-picture) does not take over the click, a window minimized by hand stays
    down while another of the app shows, and a button never keeps a focus its window lost;
  - drag to reorder ("taakbalk iconen verplaatsen net als windows"): below the drag threshold a press stays a click;
    past it the button follows the mouse, the others slide aside (the gap), and on release the task moves, the
    release is not a click, and the new order of the pinned apps is reported (the shell saves it);
  - an open app that is not pinned can be dragged between pinned ones: it keeps that place, the pinned order stays;
  - dragging past the ends stops at the first or last place; dragging back to where it was changes nothing;
  - the right-click menu: Pin to / Unpin from taskbar and Pin to / Unpin from Start
    ("pin to start moet een optie zijn");
  - window previews (WindowPreview.qml, "ik krijg ook geen preview als ik erover hover"): hovering an app with windows
    shows, after the delay, one card per window with its title (a grouped app: all its windows, in order); moving to the
    next button while it is open shows the next one at once; leaving the button closes it after a moment, unless the
    mouse goes onto the card; a click on a card activates that window, the close button and a middle click close it,
    and the card follows when a window goes away; a pinned app without windows gets a text tooltip, no preview;
    pressing a button puts the preview away;
  - live thumbnails: without the PipeWire QML module (as here) the card shows the app icon and the task list still
    works; with a stand-in org.kde.pipewire and ScreencastingRequest the live picture asks KWin for the window's uuid,
    one stream per window that stops when its card, the preview or a menu takes it away; when KWin gives no stream for
    three windows (and never one before) the live pictures switch off and the journal says why, once.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_taskbar.py
        (with BUGOS_SHELL_FOTO=<folder>: also pictures of the window preview)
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
    Q_ARG, Q_RETURN_ARG, Property, QAbstractItemModel, QCoreApplication, QEnum, QEvent, QMetaObject, QModelIndex,
    QMimeData, QObject, QPointF, QRect, QRectF, Qt, QUrl, Signal, Slot, qInstallMessageHandler,
)
from PySide6.QtGui import QAccessible, QColor, QDragEnterEvent, QDragMoveEvent, QDropEvent, QGuiApplication, QMouseEvent  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression, qmlRegisterType  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SHELL = ROOT / "system_files" / "usr" / "share" / "bugos" / "shell"
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


class TasksModel(QAbstractItemModel):
    """Stand-in for libtaskmanager's TasksModel: pinned apps (launchers) and windows, one row per app.

    Like libtaskmanager with GroupApplications, an app with more than one window is a group: its windows are the
    children of its row (makeModelIndex(row, child)), and the row's WinIdList holds all of them.

    The task list makes two: the buttons' model (objectName takenModel, the current desktop only) and allWindows
    (every window on every desktop, one row per window), which only notices new windows. The test opens windows in
    the buttons' model; add_window copies each one to all_windows (see models()). other_desktop() opens a window in
    all_windows only: a window on another virtual desktop."""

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
             Qt.ItemDataRole.UserRole + 3: b"LauncherUrlWithoutIcon", Qt.ItemDataRole.UserRole + 4: b"ChildCount",
             Qt.ItemDataRole.UserRole + 5: b"WinIdList", Qt.ItemDataRole.UserRole + 6: b"IsMinimized",
             Qt.ItemDataRole.UserRole + 7: b"IsGroupParent", Qt.ItemDataRole.UserRole + 8: b"AppName",
             Qt.ItemDataRole.UserRole + 9: b"StackingOrder", Qt.ItemDataRole.UserRole + 10: b"IsHidden",
             Qt.ItemDataRole.UserRole + 11: b"IsKeepAbove", Qt.ItemDataRole.UserRole + 12: b"Geometry",
             Qt.ItemDataRole.UserRole + 13: b"IsFullScreen", Qt.ItemDataRole.UserRole + 14: b"IsMaximized",
             Qt.ItemDataRole.UserRole + 15: b"SkipTaskbar", Qt.ItemDataRole.UserRole + 16: b"IsWindow",
             Qt.ItemDataRole.UserRole + 17: b"IsDemandingAttention", Qt.ItemDataRole.UserRole + 18: b"AppPid"}
    launcherListChanged = Signal()
    last = None   # the model the QML made last (for the test)
    made: list = []   # every model the QML made, in order

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict] = []
        self._launchers: list[str] = []
        self.calls: list[str] = []
        self._group = self._sort = 0
        self._sep = self._in_place = self._filter = False
        self._uuids = 0
        self._stack = 0      # StackingOrder of the newest window: higher is further to the front, as in KWin
        # live: the requests change the windows the way KWin would (activate raises and focuses, minimize hides and
        # focuses the next window). Off for the older checks, which only look at which request was made.
        self.live = False
        self._screen = self._activity = False
        # The desktop and activity to filter on (libtaskmanager: filtering only happens when these are set).
        self._desktop = None
        self._activity_id = ""
        self._parked: list[dict] = []   # windows on another desktop, left out while the filter is on
        self.all_windows: TasksModel | None = None
        TasksModel.last = self
        TasksModel.made.append(self)

    # Properties the task list sets.
    groupMode = Property(int, lambda s: s._group, lambda s, v: setattr(s, "_group", v))
    sortMode = Property(int, lambda s: s._sort, lambda s, v: setattr(s, "_sort", v))
    separateLaunchers = Property(bool, lambda s: s._sep, lambda s, v: setattr(s, "_sep", v))
    launchInPlace = Property(bool, lambda s: s._in_place, lambda s, v: setattr(s, "_in_place", v))
    filterByVirtualDesktop = Property(bool, lambda s: s._filter, lambda s, v: setattr(s, "_filter", v))
    filterByScreen = Property(bool, lambda s: s._screen, lambda s, v: setattr(s, "_screen", v))
    filterByActivity = Property(bool, lambda s: s._activity, lambda s, v: setattr(s, "_activity", v))

    def _set_desktop(self, value):
        self._desktop = value
        self._refilter()

    def _set_activity_id(self, value):
        self._activity_id = str(value or "")

    virtualDesktop = Property("QVariant", lambda s: s._desktop, _set_desktop)
    activity = Property(str, lambda s: s._activity_id, _set_activity_id)

    def _shows(self, row: dict) -> bool:
        """Like TaskFilterProxyModel::filterAcceptsRow: a window on another desktop is left out, but only when
        filterByVirtualDesktop is on AND a desktop is set (filterByVirtualDesktop alone filters nothing)."""
        if not self._filter or self._desktop in (None, ""):
            return True
        return row.get("Desktop", self._desktop) == self._desktop

    def _refilter(self) -> None:
        every = self.rows + self._parked
        if not any("Desktop" in r for r in every):
            return
        self.beginResetModel()
        self.rows = [r for r in every if self._shows(r)]
        self._parked = [r for r in every if not self._shows(r)]
        self.endResetModel()

    def append_on_desktop(self, window: dict, desktop: str) -> None:
        """A window on a given virtual desktop: a row if this model shows that desktop, else parked."""
        window["Desktop"] = desktop
        if self._shows(window):
            self.append_window(window)
        else:
            self._parked.append(window)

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
                "LauncherUrlWithoutIcon": url, "ChildCount": 0, "WinIdList": [], "IsMinimized": False,
                "IsGroupParent": False, "AppName": name, "children": [], "StackingOrder": -1}

    def _window(self, title, url, active=False, minimized=False, app=""):
        """One window: display is its title, AppName the app's name (libtaskmanager: Name= of its .desktop file)."""
        self._uuids += 1
        self._stack += 1
        return {"display": title, "decoration": "app", "IsLauncher": False, "IsActive": active,
                "LauncherUrlWithoutIcon": url, "ChildCount": 0, "WinIdList": [f"uuid-{self._uuids}"],
                "IsMinimized": minimized, "IsGroupParent": False, "AppName": app or title, "children": [],
                "StackingOrder": self._stack, "IsKeepAbove": False}

    def add_window(self, name, url, active=False, title=None, minimized=False):
        """A window opens: in place of its pinned app (launchInPlace), in the group of its app, or at the end."""
        if self.live and active:
            # The new window takes the focus from the others. Tell the views, as libtaskmanager does: else a button
            # keeps showing a focus its window lost (a stale isActive, and lastActive goes wrong).
            for w in self._windows():
                w["IsActive"] = False
            self._changed()
        window = self._window(title or name, url, active, minimized, app=name)
        if self.all_windows is not None:
            self.all_windows.append_window(dict(window))
        focused = [w for w in self._windows() if w["IsActive"]]
        if not active and focused:
            # A window that opens without the focus goes just under the active one (KWin: restackWindowUnderActive).
            under = focused[0]["StackingOrder"]
            for w in self._windows():
                if w["StackingOrder"] >= under:
                    w["StackingOrder"] += 1
            window["StackingOrder"] = under
            self._changed()   # the windows above it moved up one place in the stacking order
        for i, r in enumerate(self.rows):
            if r["LauncherUrlWithoutIcon"] != url:
                continue
            if r["IsLauncher"]:
                r.update({k: v for k, v in window.items() if k != "children"})
                self.dataChanged.emit(self.index(i, 0), self.index(i, 0))
                return window["WinIdList"][0]
            if self._group == 0:
                # GroupDisabled (Settings > Taskbar > Windows of one app: Separate): every window a row of its own,
                # next to the other windows of its app.
                last = max(j for j, x in enumerate(self.rows) if x["LauncherUrlWithoutIcon"] == url)
                self.beginInsertRows(QModelIndex(), last + 1, last + 1)
                self.rows.insert(last + 1, window)
                self.endInsertRows()
                return window["WinIdList"][0]
            # A second window of a running app: the row becomes a group with the windows as its children.
            parent = self.index(i, 0)
            if not r["children"]:
                first = {k: v for k, v in r.items() if k != "children"} | {"children": []}
                self.beginInsertRows(parent, 0, 1)
                r["children"] = [first, window]
                self.endInsertRows()
                r["display"] = name
            else:
                n = len(r["children"])
                self.beginInsertRows(parent, n, n)
                r["children"].append(window)
                self.endInsertRows()
            r.update(IsGroupParent=True, ChildCount=len(r["children"]),
                     WinIdList=[w["WinIdList"][0] for w in r["children"]],
                     IsActive=any(w["IsActive"] for w in r["children"]))
            self.dataChanged.emit(parent, parent)
            return window["WinIdList"][0]
        self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows))
        self.rows.append(window)
        self.endInsertRows()
        return window["WinIdList"][0]

    def set_geometry(self, title, rect) -> None:
        """Where KWin has a window (the Geometry role, in screen coordinates)."""
        for i, r in enumerate(self.rows):
            if r["display"] == title:
                r["Geometry"] = rect
                self.dataChanged.emit(self.index(i, 0), self.index(i, 0))

    def remove_row(self, row: int) -> None:
        """A task goes away (its last window closed, an unpinned app's button): the rows after it move up one."""
        self.beginRemoveRows(QModelIndex(), row, row)
        self.rows.pop(row)
        self.endRemoveRows()

    def close_pinned(self, name: str, url: str) -> None:
        """The last window of a pinned app closes: its row goes, and the pinned app comes back as a new row there."""
        i = self.names().index(name)
        self.remove_row(i)
        self.beginInsertRows(QModelIndex(), i, i)
        self.rows.insert(i, self._row(name, url, launcher=True))
        self.endInsertRows()

    def append_window(self, window: dict) -> None:
        """A window as its own row, at the end (GroupDisabled, no launchers: the model of every window)."""
        self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows))
        self.rows.append(window)
        self.endInsertRows()

    def other_desktop(self, name, url) -> dict:
        """A window on another virtual desktop: only in the model of every window, not among the buttons."""
        window = self._window(name, url, app=name)
        (self.all_windows or self).append_window(window)
        return window

    def show_here(self, window: dict) -> None:
        """The user switches to the desktop of 'window' (or moves it here): now the buttons' model has it too."""
        self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows))
        self.rows.append(dict(window))
        self.endInsertRows()

    def set_launcher(self, title, url) -> None:
        """KWin matches a window to its .desktop file (a little after it opened), in both models."""
        for m in (self, self.all_windows):
            for i, r in enumerate(m.rows if m else []):
                if r["display"] == title:
                    r["LauncherUrlWithoutIcon"] = url
                    m.dataChanged.emit(m.index(i, 0), m.index(i, 0))

    def remove_child(self, row, child):
        """A window of a group closes (with one left, libtaskmanager ends the group: the row is that window)."""
        r = self.rows[row]
        parent = self.index(row, 0)
        self.beginRemoveRows(parent, child, child)
        r["children"].pop(child)
        self.endRemoveRows()
        if len(r["children"]) == 1:
            self.beginRemoveRows(parent, 0, 0)
            last = r["children"].pop()
            self.endRemoveRows()
            r.update({k: v for k, v in last.items() if k != "children"})
        else:
            r.update(ChildCount=len(r["children"]), WinIdList=[w["WinIdList"][0] for w in r["children"]])
        self.dataChanged.emit(parent, parent)

    def _item(self, index):
        if not index.isValid():
            return None
        if index.internalId() == 0:
            return self.rows[index.row()]
        return self.rows[index.internalId() - 1]["children"][index.row()]

    # A child's internal id is its parent's row + 1; a top-level row has 0.
    def index(self, row, column=0, parent=QModelIndex()):
        if parent.isValid():
            if parent.internalId() != 0 or not (0 <= row < len(self.rows[parent.row()]["children"])):
                return QModelIndex()
            return self.createIndex(row, column, parent.row() + 1)
        return self.createIndex(row, column, 0) if 0 <= row < len(self.rows) else QModelIndex()

    def parent(self, index=QModelIndex()):
        if not index.isValid() or index.internalId() == 0:
            return QModelIndex()
        return self.createIndex(index.internalId() - 1, 0, 0)

    def set_active(self, name, active):
        """A window becomes (in)active, as KWin reports it (a window of a group too, by its title)."""
        for r in self.rows:
            if r["display"] == name and not r["children"]:
                r["IsActive"] = active
            for w in r["children"]:
                if w["display"] == name:
                    w["IsActive"] = active
        self._changed()

    # ---- the windows as KWin has them (for the 'live' checks)
    def _windows(self):
        """Every window: rows that are one window, and the windows of groups."""
        for r in self.rows:
            if r["children"]:
                yield from r["children"]
            elif not r["IsLauncher"]:
                yield r

    def window(self, title):
        return next(w for w in self._windows() if w["display"] == title)

    def _changed(self):
        """Tell the views that any row or window may have changed."""
        for i, r in enumerate(self.rows):
            parent = self.index(i, 0)
            if r["children"]:
                self.dataChanged.emit(self.index(0, 0, parent), self.index(len(r["children"]) - 1, 0, parent))
            self.dataChanged.emit(parent, parent)

    def _keep_above_on_top(self):
        """KWin keeps windows that stay on top (keep above) in a higher layer: above every other window, in their own
        order."""
        for w in sorted((w for w in self._windows() if w.get("IsKeepAbove")), key=lambda w: w["StackingOrder"]):
            self._stack += 1
            w["StackingOrder"] = self._stack

    def set_keep_above(self, title):
        """A window asks to stay on top (keep above: a picture-in-picture video, a sticky note)."""
        self.window(title)["IsKeepAbove"] = True
        self._keep_above_on_top()
        self._changed()

    def raise_(self, title):
        """A window goes to the top of the stacking order (without becoming active)."""
        self._stack += 1
        self.window(title)["StackingOrder"] = self._stack
        self._keep_above_on_top()
        self._changed()

    def activate(self, title):
        """KWin activates a window: it comes back if minimized, goes to the top and gets the focus."""
        for w in self._windows():
            w["IsActive"] = False
        w = self.window(title)
        self._stack += 1
        w.update(IsActive=True, IsMinimized=False, StackingOrder=self._stack, IsDemandingAttention=False)
        self._keep_above_on_top()
        self._changed()

    def focus_to_panel(self):
        """The taskbar gets the keyboard (a click on an empty part of it): no window is active."""
        for w in self._windows():
            w["IsActive"] = False
        self._changed()

    def _set_minimized(self, w, minimized):
        w["IsMinimized"] = minimized
        if minimized and w["IsActive"]:
            # KWin gives the focus to the next window: here the topmost one that is not minimized.
            w["IsActive"] = False
            rest = [x for x in self._windows() if not x["IsMinimized"]]
            if rest:
                max(rest, key=lambda x: x["StackingOrder"])["IsActive"] = True
        self._changed()

    def front(self):
        """The title of the topmost window that is not minimized (what you see in front)."""
        shown = [w for w in self._windows() if not w["IsMinimized"]]
        return max(shown, key=lambda w: w["StackingOrder"])["display"] if shown else None

    def front_normal(self):
        """The title of the topmost window that shows, not counting windows that stay on top (keep above)."""
        shown = [w for w in self._windows() if not w["IsMinimized"] and not w.get("IsKeepAbove")]
        return max(shown, key=lambda w: w["StackingOrder"])["display"] if shown else None

    def active(self):
        return [w["display"] for w in self._windows() if w["IsActive"]]

    def minimized(self):
        return [w["display"] for w in self._windows() if w["IsMinimized"]]

    def rowCount(self, parent=QModelIndex()):  # noqa: N802
        if not parent.isValid():
            return len(self.rows)
        return len(self.rows[parent.row()]["children"]) if parent.internalId() == 0 else 0

    def columnCount(self, parent=QModelIndex()):  # noqa: N802
        return 1

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        name = self.ROLES.get(role)
        item = self._item(index)
        if not name or item is None:
            return None
        key = name.decode()
        if item["children"] and index.internalId() == 0:
            # A group, as TaskGroupingProxyModel has it: active if any window is, minimized if all are; the roles it
            # has no rule for (StackingOrder, IsHidden, ...) come from its first window.
            kids = item["children"]
            if key == "IsActive":
                return any(w["IsActive"] for w in kids)
            if key == "IsMinimized":
                return all(w["IsMinimized"] for w in kids)
            if key in ("StackingOrder", "IsHidden"):
                item = kids[0]
        if key == "IsHidden":
            return item["IsMinimized"]
        return item.get(key)

    def roleNames(self):  # noqa: N802
        return self.ROLES

    def names(self):
        return [r["display"] for r in self.rows]

    @Slot(int, result=QModelIndex)
    @Slot(int, int, result=QModelIndex)
    def makeModelIndex(self, row, child=-1):  # noqa: N802
        parent = self.index(row, 0)
        return self.index(child, 0, parent) if child >= 0 else parent

    def _name(self, index):
        item = self._item(index)
        return item["display"] if item else "?"

    @Slot(QModelIndex)
    def requestNewInstance(self, index):  # noqa: N802
        self.calls.append(f"new:{self._name(index)}")

    @Slot(QModelIndex, "QVariantList")
    def requestOpenUrls(self, index, urls):  # noqa: N802
        self.calls.append(f"open:{self._name(index)}:" + ",".join(QUrl(u).toString() for u in urls))

    def _is_group(self, index):
        item = self._item(index)
        return bool(item and item["children"] and index.internalId() == 0)

    @Slot(QModelIndex)
    def requestActivate(self, index):  # noqa: N802
        if self._is_group(index):
            # TaskGroupingProxyModel::requestActivate only forwards a window or a task that is not a group: on a group
            # it does nothing (libtaskmanager Plasma/6.5, taskgroupingproxymodel.cpp).
            self.calls.append(f"activate-noop:{self._name(index)}")
            return
        self.calls.append(f"activate:{self._name(index)}")
        if self.live and self._item(index):
            self.activate(self._name(index))

    @Slot(QModelIndex)
    def requestToggleMinimized(self, index):  # noqa: N802
        item = self._item(index)
        if self._is_group(index):
            # TaskGroupingProxyModel: the goal comes from the group's IsHidden, which is its FIRST window's; the windows
            # that differ from the goal are toggled.
            self.calls.append(f"toggle-group:{self._name(index)}")
            if self.live:
                goal = not item["children"][0]["IsMinimized"]
                for w in item["children"]:
                    if w["IsMinimized"] != goal:
                        self._set_minimized(w, goal)
            return
        self.calls.append(f"{'unminimize' if item and item['IsMinimized'] else 'minimize'}:{self._name(index)}")
        if self.live and item:
            self._set_minimized(item, not item["IsMinimized"])

    @Slot(QModelIndex)
    def requestClose(self, index):  # noqa: N802
        self.calls.append(f"close:{self._name(index)}")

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


class ScreencastingRequest(QObject):
    """Stand-in for libtaskmanager's ScreencastingRequest: a window uuid in, a PipeWire node id out.

    As the real one, a request with a uuid holds KWin's stream of that window until the uuid changes or the request is
    destroyed: open_streams lists the streams that are running now (request key -> uuid). kwin_streams False: KWin
    gives no node id (the protocol was not offered to the shell, or PipeWire is not running)."""

    uuidChanged = Signal(str, arguments=["uuid"])
    nodeIdChanged = Signal(int, arguments=["nodeId"])
    asked: list[str] = []
    open_streams: dict[int, str] = {}
    kwin_streams = True
    _made = 0

    def __init__(self, parent=None):
        super().__init__(parent)
        self._uuid = ""
        self._node = 0
        ScreencastingRequest._made += 1
        key = self._key = ScreencastingRequest._made
        self.destroyed.connect(lambda *_: ScreencastingRequest.open_streams.pop(key, None))

    def _set_uuid(self, value):
        if value == self._uuid:
            return
        self._uuid = value
        ScreencastingRequest.open_streams.pop(self._key, None)
        self._node = 0
        if value:
            ScreencastingRequest.asked.append(value)
            if ScreencastingRequest.kwin_streams:
                ScreencastingRequest.open_streams[self._key] = value
                self._node = 40 + len(value)
        self.uuidChanged.emit(self._uuid)
        self.nodeIdChanged.emit(self._node)

    uuid = Property(str, lambda s: s._uuid, _set_uuid, notify=uuidChanged)
    nodeId = Property(int, lambda s: s._node, notify=nodeIdChanged)


class VirtualDesktopInfo(QObject):
    """Stand-in for libtaskmanager's VirtualDesktopInfo: the current virtual desktop (an id, as in KWin)."""

    currentDesktopChanged = Signal()
    made: list = []

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current = "desktop-1"
        VirtualDesktopInfo.made.append(self)

    def set_current(self, value: str) -> None:
        self._current = value
        self.currentDesktopChanged.emit()

    currentDesktop = Property("QVariant", lambda s: s._current, notify=currentDesktopChanged)


class ActivityInfo(QObject):
    """Stand-in for libtaskmanager's ActivityInfo: the current activity (a uuid)."""

    currentActivityChanged = Signal()
    made: list = []

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current = "activity-1"
        ActivityInfo.made.append(self)

    currentActivity = Property(str, lambda s: s._current, notify=currentActivityChanged)


class FakeShell(QObject):
    """The part of bugos-shell's 'schil' object that layer windows use (LaagVenster.qml, WindowPreview.qml)."""

    def __init__(self):
        super().__init__()
        self.layers: list[str] = []
        self.places: list[tuple[int, int]] = []

    @Slot(QObject, str, int, result=bool)
    def laag(self, _window, kind, _margin):
        self.layers.append(kind)
        return False

    @Slot(result=bool)
    def heeftLagen(self):  # noqa: N802
        return False

    @Slot(QObject, int, int, result=bool)
    def plaats(self, window, x, y):
        """Like plaats() without layer-shell: a normal window at that place (away from the taskbar window)."""
        self.places.append((int(x), int(y)))
        if hasattr(window, "setPosition"):
            window.setPosition(int(x), int(y))
        return False


class FakeIcons(QObject):
    """Stand-in for bugos-shell's 'themeIcons' (shell/src/themeicons.h): the icon in the list goes in, one that is safe to draw comes out."""

    @Slot("QVariant", str, result="QVariant")
    def safe(self, icon, launcher):
        return f"{icon} of {launcher}"


stand_ins = Path(tempfile.mkdtemp(prefix="bugos-taskbar-"))
(stand_ins / "org/kde/kirigami").mkdir(parents=True)
(stand_ins / "org/kde/kirigami/qmldir").write_text("module org.kde.kirigami\nIcon 2.0 Icon.qml\n")
(stand_ins / "org/kde/kirigami/Icon.qml").write_text(
    "import QtQuick\nRectangle { property var source; property bool roundToIconSize; color: '#DE2F3E'; radius: 4 }\n")

# A stand-in for kpipewire's QML module (org.kde.pipewire), for the second scene only: the first has none, as on a
# computer without kpipewire, and must fall back to the app icon.
pipewire_stand_in = Path(tempfile.mkdtemp(prefix="bugos-pipewire-"))
(pipewire_stand_in / "org/kde/pipewire").mkdir(parents=True)
(pipewire_stand_in / "org/kde/pipewire/qmldir").write_text(
    "module org.kde.pipewire\nPipeWireSourceItem 6.0 PipeWireSourceItem.qml\n")
(pipewire_stand_in / "org/kde/pipewire/PipeWireSourceItem.qml").write_text(
    # As the real one (kpipewire, PipeWireSourceItem::itemChange): the stream of an item that is not visible is paused, so it is only
    # ready once it was visible with a stream.
    "import QtQuick\nRectangle { property int nodeId: 0; readonly property bool ready: nodeId > 0 && visible; color: 'teal' }\n")

app = QGuiApplication(sys.argv)
qmlRegisterType(TasksModel, "org.kde.taskmanager", 0, 1, "TasksModel")
qmlRegisterType(ScreencastingRequest, "org.kde.taskmanager", 0, 1, "ScreencastingRequest")
qmlRegisterType(VirtualDesktopInfo, "org.kde.taskmanager", 0, 1, "VirtualDesktopInfo")
qmlRegisterType(ActivityInfo, "org.kde.taskmanager", 0, 1, "ActivityInfo")
fake_shell, fake_icons = FakeShell(), FakeIcons()
engine = QQmlApplicationEngine()
engine.addImportPath(str(stand_ins))
engine.rootContext().setContextProperty("schil", fake_shell)
engine.rootContext().setContextProperty("themeIcons", fake_icons)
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
    property int appUses: 0
    property var reorders: []
    property var startPins: []
    property var taskbarPins: []
    property var tooltips: []
    property var opened: []
    property var actions: []
    property var ended: []
    property var known: ({{}})
    property alias list: taskList
    property alias preview: previewWin
    // The part of Shell.qml (root) that the window preview reads.
    QtObject {{
        id: fakeShell
        property string open: ""
        property real schaal: 1
        property int paneelHoogte: 48
        property var hoofdScherm: null
        property var o: ({{ rKnop: 8, vlak: "#FFFFFF", rand: "#CFC9C9", knop: "#DFDADA", knopHover: "#D3CDCD",
                           accent: "#DE2F3E", accentTekst: "#FFFAEF", tekst: "#16171C", tekst2: "#454A56", achter: "#F2F0F0" }})
        function tr(nl, en) {{ return en }}
    }}
    WindowPreview {{
        id: previewWin
        r: fakeShell
    }}
    Takenlijst {{
        id: taskList
        objectName: "taskList"
        x: 20; y: 8
        knopMaat: 40
        launchers: {PINNED!r}
        startIds: ["browser.desktop"]
        onMenuVraag: (rows, x, back) => {{ menus.push({{ rows: rows, back: back }}) }}
        onReordered: order => {{ reorders.push(order) }}
        jump: id => known[id]
        onAppAction: (id, action) => {{ actions.push(id + ":" + action) }}
        onEndTask: pids => {{ ended.push(pids) }}
        onAppUsed: appUses++
        onAppOpened: launcher => {{ opened.push(launcher) }}
        onPinToStart: (id, pin) => {{ startPins.push(id + ":" + pin) }}
        onVastzetten: (url, pin) => {{ taskbarPins.push(url + ":" + pin) }}
        // Wired as in Paneel.qml.
        onPreviewRequest: (preview, x, source) => previewWin.request(preview, taskList.mapToItem(null, x, 0).x,
                                                                     screen, source, taskList)
        onPreviewUpdate: (preview, x) => previewWin.update(taskList, preview, taskList.mapToItem(null, x, 0).x)
        onPreviewHide: previewWin.hide()
        onTooltipRequest: (text, x, source) => {{ tooltips.push(text) }}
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
from PySide6.QtQuick import QQuickItem, QQuickWindow  # noqa: E402
task_list = win.findChild(QQuickItem, "taskList")


def models() -> TasksModel:
    """The buttons' model of the scene loaded last, linked to its model of every window (allWindows)."""
    def last(name: str) -> TasksModel:
        return next(m for m in reversed(TasksModel.made) if m.objectName() == name)
    buttons_model, every_window = last("takenModel"), last("allWindows")
    check(buttons_model is not every_window and buttons_model.filterByVirtualDesktop is True
          and every_window.filterByVirtualDesktop is False and every_window.filterByScreen is False
          and every_window.filterByActivity is False and every_window.groupMode == 0 and not every_window.launcherList,
          "new windows are noticed in a second model of every window: all desktops, screens and activities, "
          "no groups, no launchers")
    buttons_model.all_windows = every_window
    return buttons_model


model = models()


def wait(ms: int = 50) -> None:
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def prop(obj, name):
    v = obj.property(name)
    return v.toVariant() if hasattr(v, "toVariant") else v


def walk(item):
    yield item
    for child in item.childItems():
        yield from walk(child)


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
check(win.property("appUses") == 4,
      f"every left or middle click on an app tells the shell, which closes an open Start menu ({win.property('appUses')})")
# Recently used in Start: a click that starts a pinned app tells the shell which app (appOpened). The two windows that
# were already open when the task list started (browser, terminal) are not reported: they were not opened just now.
check(prop(win, "opened") == ["applications:files.desktop", "applications:store.desktop"],
      f"starting a pinned app (click or middle click) reports the app for Recently used; windows already open at the "
      f"start do not ({prop(win, 'opened')})")

# When the taskbar has the keyboard (after a click on an empty part), KWin made the window inactive before the click. The
# button of the window that was active last still minimizes it; the next click brings it back (2026-12-13).
model.calls.clear()
model.set_active("browser", False)   # (the click above minimized it)
wait(20)
model.set_active("browser", True)
wait(20)
model.set_active("browser", False)   # the taskbar took the focus
wait(20)
click(1)
model.raise_("terminal")             # the user worked in the terminal: KWin raised it and gave it the focus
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

# A program with a start screen: that window closes while the button of the program itself still fades in. The button stayed
# faded and small until something else on the taskbar changed (B223).
model.add_window("start screen", "applications:splash.desktop")
wait(400)
_seen = []
for _after in (20, 60, 110):
    model.add_window("program", "applications:program.desktop")
    wait(_after)
    model.remove_row(model.names().index("start screen"))
    wait(600)
    _seen.append([(round(b.opacity(), 2), round(b.scale(), 2)) for b in buttons()])
    model.remove_row(model.names().index("program"))
    model.add_window("start screen", "applications:splash.desktop")
    wait(400)
model.remove_row(model.names().index("start screen"))
wait(400)
check(all(b == (1, 1) for bar in _seen for b in bar) and len(_seen[0]) == 6,
      f"a new button is there completely, also when another one goes away while it fades in ({_seen})")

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

# The menu of an app: its last files, its own actions and End task. And what the app says about itself, on its button.
win.setProperty("menus", [])
win.setProperty("known", {"browser.desktop": {"recent": [{"naam": "a b.txt", "pad": "/home/x/a b#.txt", "icoon": "text-plain"}],
                                              "acties": [{"id": "private", "naam": "New Private Window", "icoon": ""}]}})
next(r for r in model.rows if r["display"] == "browser")["AppPid"] = 4321
model.dataChanged.emit(model.index(0, 0), model.index(model.rowCount() - 1, 0))
_browser = model.names().index("browser")
click(_browser, Qt.MouseButton.RightButton)
_rows = prop(win, "menus")[0]["rows"]
check([k["tekst"] for k in _rows[0].get("kinderen", [])] == ["a b.txt"]
      and [r["tekst"] for r in _rows if r.get("tekst")][1:3] == ["New Private Window", "New window"]
      and _rows[-1].get("tekst") == "End task", f"the menu of an app: recent files, its own actions, End task last ({_rows})")
QMetaObject.invokeMethod(win, "choose", Q_ARG("QVariant", 0), Q_ARG("QVariant", "actie"))
QMetaObject.invokeMethod(win, "choose", Q_ARG("QVariant", 0), Q_ARG("QVariant", "end"))
_expr = QQmlExpression(engine.rootContext(), win, "menus[0].back(menus[0].rows[0].kinderen[0])")
_expr.evaluate()
wait(50)
check(prop(win, "actions") == ["browser.desktop:private"] and prop(win, "ended") == [[4321]],
      f"an action goes to the app, End task to the program behind the window ({prop(win, 'actions')}, {prop(win, 'ended')})")
check(model.calls[-1] == "open:browser:file:///home/x/a b%23.txt", f"a recent file opens in that app ({model.calls[-1]})")
task_list.setProperty("entries", {"browser.desktop": {"count": 128, "progress": 0.5, "urgent": False}})
wait(50)
_button = buttons()[_browser]
_badge, _bar = (next(i for i in walk(_button) if i.objectName() == n) for n in ("taskBadge", "taskProgress"))
check(_badge.isVisible() and _bar.isVisible() and "128" in QQmlExpression(engine.contextForObject(_button), _button, "Accessible.description").evaluate()[0]
      and _badge.mapToItem(_button, QPointF(_badge.width(), 0)).x() <= _button.width(),
      "the number and the progress an app gives are on its button, inside it")
task_list.setProperty("entries", {})
wait(50)
check(not _badge.isVisible() and not _bar.isVisible(), "and gone again when the app takes them back")
_n = len(model.calls)
QMetaObject.invokeMethod(task_list, "useTask", Q_ARG("QVariant", _browser))
QMetaObject.invokeMethod(task_list, "useTask", Q_ARG("QVariant", 40))
wait(50)
check(len(model.calls) == _n + 1 and model.calls[-1].endswith(":browser"), f"Win+number is a click on that app ({model.calls[_n:]})")
# Files dragged to an app: held there its window comes, dropped it opens them.
_mime = QMimeData()
_mime.setUrls([QUrl.fromLocalFile("/home/x/letter.txt")])
_at = _button.mapToScene(QPointF(_button.width() / 2, _button.height() / 2))
_n = len(model.calls)
_args = (Qt.DropAction.CopyAction, _mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
QCoreApplication.sendEvent(win, QDragEnterEvent(_at.toPoint(), *_args))
QCoreApplication.sendEvent(win, QDragMoveEvent(_at.toPoint(), *_args))
wait(750)
_held = model.calls[_n:]
QCoreApplication.sendEvent(win, QDropEvent(_at, *_args))
wait(50)
check(len(_held) <= 1 and model.calls[-1] == "open:browser:file:///home/x/letter.txt",
      f"files dropped on an app open in it ({_held}, {model.calls[_n:]})")
win.setProperty("known", {})

# KDE's task model writes the address of a pinned app as a web address: % # and ? in a name (a Windows program, "100% Orange
# Juice") have a code there. Without it the button of "C# Tool" was an empty one, and "100%..." could not be unpinned (B202).
win.setProperty("menus", [])
task_list.setProperty("launchers", ["applications:100% Orange Juice.desktop", "applications:C# Tool.desktop"])
wait(100)
_given = list(model.launcherList)
_texts = []
for _i in range(2):
    click(_i, Qt.MouseButton.RightButton)
    _texts.append([t for t in menu_texts(_i) if t in ("Losmaken van taakbalk", "Unpin from taskbar", "Vastmaken aan taakbalk", "Pin to taskbar")])
win.setProperty("taskbarPins", [])
QMetaObject.invokeMethod(win, "choose", Q_ARG("QVariant", 0), Q_ARG("QVariant", "los"))
check(_given == ["applications:100%25 Orange Juice.desktop", "applications:C%23 Tool.desktop"]
      and all(t and t[0] in ("Losmaken van taakbalk", "Unpin from taskbar") for t in _texts)
      and prop(win, "taskbarPins") == ["applications:100% Orange Juice.desktop:false"],
      f"a pinned program with % or # in its name: the task model gets the code, the menu says Unpin ({_given}, {_texts}, {prop(win, 'taskbarPins')})")
task_list.setProperty("launchers", PINNED)
wait(100)

# ------------------------------------------------------------------------------------- window previews
preview = win.findChild(QQuickWindow, "windowPreview")


def flush_deletes() -> None:
    """Run the deleteLater()s: a destroyed card takes its ScreencastingRequest (and the stream) with it."""
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()




def named(window, name):
    """Items with this objectName in a window, left to right."""
    items = [i for i in walk(window.contentItem()) if i.objectName() == name and i.isVisible()]
    return sorted(items, key=lambda i: i.mapToScene(QPointF(0, 0)).x())


def titles():
    return [t.property("text") for t in named(preview, "previewTitle")] if preview.isVisible() else []


def hover(i: int) -> None:
    send(QEvent.Type.MouseMove, centre(i), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton)


def leave(window) -> None:
    QGuiApplication.sendEvent(window, QEvent(QEvent.Type.Leave))
    app.processEvents()


def send_to(window, kind, pos: QPointF, button, held) -> None:
    ev = QMouseEvent(kind, pos, pos, window.mapToGlobal(pos), button, held, Qt.KeyboardModifier.NoModifier)
    QGuiApplication.sendEvent(window, ev)
    app.processEvents()


def middle_of(item) -> QPointF:
    return item.mapToScene(QPointF(item.width() / 2, item.height() / 2))


def click_in_preview(item, button=Qt.MouseButton.LeftButton) -> None:
    p = middle_of(item)
    send_to(preview, QEvent.Type.MouseMove, p, Qt.MouseButton.NoButton, Qt.MouseButton.NoButton)
    send_to(preview, QEvent.Type.MouseButtonPress, p, button, button)
    send_to(preview, QEvent.Type.MouseButtonRelease, p, button, Qt.MouseButton.NoButton)
    wait(30)


def row_of(name: str) -> int:
    return model.names().index(name)


BROWSER = "applications:browser.desktop"
# The clicks above pressed buttons without moving over them first (a press marks a button as hovered); move over each
# and away, so every button starts from 'mouse not here'.
for i in range(len(buttons())):
    hover(i)
send(QEvent.Type.MouseMove, QPointF(590, 28), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton)
leave(win)
wait(400)
model.calls.clear()
check(preview is not None and not preview.isVisible() and "preview" in fake_shell.layers,
      f"the window preview is a layer window of its own kind ('preview'), hidden until needed ({fake_shell.layers})")

# A pinned app without windows: its name as a tooltip, never a preview.
hover(row_of("files"))
wait(600)
check(not preview.isVisible() and prop(win, "tooltips")[-1:] == ["files"],
      f"a pinned app without windows: a text tooltip with its name, no preview ({prop(win, 'tooltips')[-1:]})")
p = centre(row_of("files"))
send(QEvent.Type.MouseButtonPress, p, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
check(prop(win, "tooltips")[-1:] == [""], "pressing it puts the tooltip away")
send(QEvent.Type.MouseButtonRelease, p, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)

# An app with one window: after the delay one card with its title.
hover(row_of("browser"))
wait(150)
check(not preview.isVisible(), "hover an open app: no preview at once (it waits a moment, like Windows)")
wait(400)
check(preview.isVisible() and titles() == ["browser"],
      f"after the delay the preview shows one card for its one window, with the title ({titles()})")
sh = preview.screen().size().height() if preview.screen() else 800
check(bool(fake_shell.places) and fake_shell.places[-1][1] == sh - 48 - preview.height() - 8,
      f"the preview sits just above the taskbar ({fake_shell.places[-1:]}, {preview.height()} px high)")
first_card = named(preview, "previewWindow")[0]

# A second window of the same app: the app becomes a group; the open preview follows with a card per window.
docs_uuid = model.add_window("browser", BROWSER, title="Docs - Browser")
wait(100)
cards = named(preview, "previewWindow")
check(titles() == ["browser", "Docs - Browser"],
      f"a second window opens: the open preview shows both windows side by side, in order ({titles()})")
check(len(cards) == 2 and cards[0] == first_card,
      "the card that was already there stays (its live picture does not restart)")

# Moving to the next button while a preview is open: the next one at once.
hover(row_of("terminal"))
wait(40)
check(titles() == ["terminal"], f"to the next app while it is open: its preview at once ({titles()})")
hover(row_of("browser"))
wait(40)
check(titles() == ["browser", "Docs - Browser"], f"and back ({titles()})")

# Leaving the button: it stays a moment; onto the card, it stays open.
leave(win)
wait(100)
check(preview.isVisible(), "leaving the button: the preview waits a moment (time to reach it)")
send_to(preview, QEvent.Type.MouseMove, middle_of(named(preview, "previewWindow")[0]), Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton)
wait(500)
check(preview.isVisible() and prop(preview, "cardHovered") is True, "the mouse on the card: the preview stays open")

# The close button closes that window; the preview follows when the window is gone. Its cross is on the accent then, in the
# colour for a text there: white, and dark in the contrast themes with a light accent (B230).
_close = named(preview, "previewClose")[1]
send_to(preview, QEvent.Type.MouseMove, middle_of(_close), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton)
wait(30)
_cross = [i.property("color").name() for i in _close.childItems() if i.rotation()]
check(_close.property("color").name() == "#de2f3e" and _cross == ["#fffaef"] * 2, f"the cross of the close button stands off its red ({_cross})")
model.calls.clear()
click_in_preview(named(preview, "previewCloseArea")[1])
check(model.calls == ["close:Docs - Browser"] and preview.isVisible(),
      f"the close button on a card closes that window, the preview stays open ({model.calls})")
model.remove_child(row_of("browser"), 1)
wait(100)
check(titles() == ["browser"], f"the window went away: its card too ({titles()})")

# Middle click on a card: close that window.
model.calls.clear()
click_in_preview(named(preview, "previewWindowArea")[0], Qt.MouseButton.MiddleButton)
check(model.calls == ["close:browser"], f"middle click on a card closes that window ({model.calls})")

# A click on a card: that window comes to the front, and the preview goes away.
model.add_window("browser", BROWSER, title="Mail - Browser")
wait(100)
model.calls.clear()
click_in_preview(named(preview, "previewWindowArea")[1])
check(model.calls == ["activate:Mail - Browser"] and not preview.isVisible(),
      f"a click on a card activates that window (not the app) and closes the preview ({model.calls})")

# Leaving the card for a moment closes it.
leave(preview)
hover(row_of("browser"))
wait(550)
send_to(preview, QEvent.Type.MouseMove, middle_of(named(preview, "previewWindow")[0]), Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton)
leave(win)
wait(50)
leave(preview)
wait(150)
check(preview.isVisible(), "leaving the card: not gone at once")
wait(300)
check(not preview.isVisible(), "leaving the button and the card for a moment closes the preview")

# Pressing the button puts it away.
hover(row_of("terminal"))
wait(550)
shown = preview.isVisible()
p = centre(row_of("terminal"))
send(QEvent.Type.MouseButtonPress, p, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
check(shown and not preview.isVisible(), "pressing the button puts its preview away")
send(QEvent.Type.MouseButtonRelease, p, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
wait(500)
check(not preview.isVisible(), "and it does not come back while the mouse stays on the button")
leave(win)

# B232: the last window of a pinned app closes while its preview is open: the preview goes away. The button the preview
# belonged to is gone from the list then (index -1), and that was read as "every app on the taskbar": one card per app.
model.add_window("files", "applications:files.desktop", title="Home")
hover(row_of("Home"))
wait(550)
shown = titles()
model.close_pinned("Home", "applications:files.desktop")
seen = []
for _ in range(10):
    wait(20)
    seen.append(titles())
check(shown == ["Home"] and seen[-1] == [] and not any(len(s) > 1 for s in seen),
      f"the last window of a pinned app closes: its preview goes, and never shows the other apps ({shown}, {seen})")
leave(win)
wait(400)

# Without the PipeWire QML module (as here): the app icon large in place of the live picture, and nothing breaks.
hover(row_of("browser"))
wait(550)
big_icons = named(preview, "previewBigIcon")
check(preview.isVisible() and prop(preview, "liveThumbnails") is False and len(big_icons) == 2
      and all(i.property("item") is not None for i in big_icons),
      "without kpipewire: the cards show the app icon large, the live pictures are off "
      f"(liveThumbnails={prop(preview, 'liveThumbnails')}, {len(big_icons)} icons)")
# An app brings its own icon, and Kirigami would read that file here, on the thread of the whole desktop: a hostile one stopped it for good
# (B694). So no icon on the taskbar and in the preview comes straight from KDE's list.
drawn = [prop(i, "source") for part in (task_list, preview.contentItem()) for i in walk(part) if i.property("roundToIconSize") is not None]
raw = [s for s in drawn if not str(s).startswith("app of applications:")]
check(not raw and drawn.count(f"app of {BROWSER}") == 5,   # its button, and two on each of its two cards
      f"every icon on the taskbar and in the preview goes through themeIcons ({len(drawn)} icons, not these: {raw})")
if os.environ.get("BUGOS_SHELL_FOTO"):
    preview.grabWindow().save(os.path.join(os.environ["BUGOS_SHELL_FOTO"], "window-preview-icons.png"))
pipewire_warnings = [w for w in warnings if "LiveThumbnail.qml" in w]
check(bool(pipewire_warnings) and all("org.kde.pipewire" in w for w in pipewire_warnings),
      f"only the live picture failed to load (LiveThumbnail.qml: {pipewire_warnings[:1]})")

# More than five windows: smaller cards, all of them, still on the screen.
full_width = prop(preview, "cardWidth")
for n in range(5):
    model.add_window("browser", BROWSER, title=f"Tab {n + 1} - Browser")
wait(100)
sw = preview.screen().size().width() if preview.screen() else 1280
check(len(titles()) == 7 and prop(preview, "cardWidth") < full_width and preview.width() <= sw - 16,
      f"seven windows: seven smaller cards, all on the screen ({len(titles())} cards of "
      f"{prop(preview, 'cardWidth')} px instead of {full_width}, {preview.width()} px wide)")
leave(win)
wait(400)

# Recently used in Start: every new window of an app reports that app, once per window; a new launcher list (the
# model is reset and the buttons are made again) does not report the open windows again.
for _ in range(100):
    if prop(task_list, "reportWindows"):
        break
    wait(50)
win.setProperty("opened", [])
model.add_window("krita", "applications:krita.desktop")
model.add_window("krita", "applications:krita.desktop", title="Second - Krita")
wait(100)
first_opened = prop(win, "opened")
task_list.setProperty("launchers", PINNED[:3])
wait(100)
task_list.setProperty("launchers", PINNED)
wait(100)
check(first_opened == ["applications:krita.desktop", "applications:krita.desktop"]
      and prop(win, "opened") == first_opened,
      f"a new window of an app reports the app (each new window once; a model reset reports nothing again) "
      f"({prop(win, 'opened')})")
# A window whose app KWin does not know yet (no .desktop file matched): nothing; once its app is known, that app.
win.setProperty("opened", [])
model.add_window("helper", "")
wait(50)
_before = prop(win, "opened")
model.set_launcher("helper", "applications:gimp.desktop")
wait(50)
check(_before == [] and prop(win, "opened") == ["applications:gimp.desktop"],
      f"a window without a known app reports nothing until its app is known ({_before}, {prop(win, 'opened')})")
# Virtual desktops: the buttons only show the current desktop. Switching to another desktop (its windows appear among
# the buttons) or moving a window here is not opening an app; a window that opens on another desktop is.
win.setProperty("opened", [])
_elsewhere = model.other_desktop("inkscape", "applications:inkscape.desktop")
wait(50)
_opened_elsewhere = prop(win, "opened")
win.setProperty("opened", [])
model.show_here(_elsewhere)
wait(50)
check(_opened_elsewhere == ["applications:inkscape.desktop"] and prop(win, "opened") == []
      and "inkscape" in model.names(),
      f"a window that opens on another desktop counts once; switching to that desktop does not count it again "
      f"({_opened_elsewhere}, {prop(win, 'opened')})")
# The shell runs for days and windows open and close all day: the task list only remembers the windows that are
# open, so its list of seen windows does not grow with every window that was ever opened.
_every = model.all_windows
win.setProperty("opened", [])
for _i in range(300):
    _every.append_window(model._window(f"Dialog {_i}", "applications:krita.desktop", app="krita"))
    _every.remove_row(len(_every.rows) - 1)
wait(100)
_seen = prop(task_list, "seenWindows") or {}
_open_ids = {str(i) for r in _every.rows for i in r["WinIdList"]}
check(len(prop(win, "opened")) == 300 and set(_seen) <= _open_ids,
      f"300 windows opened and closed: each reported once, and only the open windows stay remembered "
      f"({len(prop(win, 'opened'))} reported, {len(_seen)} remembered, {len(_open_ids)} open)")
win.setProperty("opened", [])
_every.beginResetModel()
_every.endResetModel()
wait(100)
check(prop(win, "opened") == [] and set(prop(task_list, "seenWindows") or {}) == _open_ids,
      f"after forgetting closed windows, a reset of the model of every window still reports nothing again "
      f"({prop(win, 'opened')})")

serious = [w for w in warnings if "image://" not in w and "LiveThumbnail.qml" not in w]
check(not serious, f"no QML warnings ({serious[:3]})")

# ------------------------------------------------------------------------------------- live thumbnails
# A second scene with stand-ins for org.kde.pipewire and ScreencastingRequest: the live picture asks for the window.
engine2 = QQmlApplicationEngine()
engine2.addImportPath(str(stand_ins))
engine2.addImportPath(str(pipewire_stand_in))
engine2.rootContext().setContextProperty("schil", fake_shell)
warnings2: list[str] = []
engine2.warnings.connect(lambda ws: warnings2.extend(w.toString() for w in ws))
journal2: list[str] = []
_previous_handler = qInstallMessageHandler(lambda _kind, _ctx, text: journal2.append(text))
engine2.loadData(QML.encode(), QUrl.fromLocalFile(str(SHELL / "test-taskbar-live.qml")))
win = engine2.rootObjects()[0]
task_list = win.findChild(QQuickItem, "taskList")
preview = win.findChild(QQuickWindow, "windowPreview")
model = models()
wait(200)
uuid = model.add_window("browser", BROWSER, title="Inbox - Browser")
wait(100)
hover(row_of("Inbox - Browser"))
wait(700)
live = named(preview, "liveThumbnail")
item = live[0].property("item") if live else None
source = next((i for i in walk(item) if i.objectName() == "pipeWireSource"), None) if item else None
check(preview.isVisible() and item is not None and item.property("ready") is True and uuid in ScreencastingRequest.asked,
      f"with PipeWire: the card shows the live picture of that window (asked for {ScreencastingRequest.asked})")
check(source is not None and source.property("nodeId") > 0 and not named(preview, "previewBigIcon"),
      "the picture plays the stream KWin gives for it (nodeId), the icon steps aside")
check(not [w for w in warnings2 if "image://" not in w], f"no QML warnings with live pictures ({warnings2[:3]})")
qInstallMessageHandler(_previous_handler)
check(not [m for m in journal2 if ".qml:" in m], f"B703: nothing in the journal for every live picture ({journal2[:3]})")
_shown = prop(preview, "shown") or {}
_app = (_shown.get("preview") or {}).get("appName") if isinstance(_shown, dict) else None
check(_app == "browser" and titles() == ["Inbox - Browser"],
      f"one window with a document title: the preview knows the app by its name (AppName), the card shows the title "
      f"({_app!r}, {titles()})")
if os.environ.get("BUGOS_SHELL_FOTO"):
    preview.grabWindow().save(os.path.join(os.environ["BUGOS_SHELL_FOTO"], "window-preview-live.png"))
check(list(ScreencastingRequest.open_streams.values()) == [uuid] and prop(preview, "streamsWork") is True,
      f"one stream, for that window, while its card is on screen ({ScreencastingRequest.open_streams})")
leave(win)
wait(400)
flush_deletes()
cards_view = next(i for i in walk(preview.contentItem()) if i.objectName() == "previewCards")
check(not preview.isVisible() and cards_view.property("count") == 0 and not ScreencastingRequest.open_streams,
      f"the preview closed: the live pictures and their streams are gone ({ScreencastingRequest.open_streams})")
# One stream per window, stopped as soon as its card goes away; a menu that opens takes the preview and its streams.
drafts = model.add_window("browser", BROWSER, title="Drafts - Browser")
wait(100)
hover(row_of("browser"))
wait(700)
check(sorted(ScreencastingRequest.open_streams.values()) == sorted([uuid, drafts]) and len(titles()) == 2,
      f"two windows: two cards, each with the stream of its own window ({ScreencastingRequest.open_streams}, "
      f"{titles()})")
model.remove_child(row_of("browser"), 1)
wait(100)
flush_deletes()
check(list(ScreencastingRequest.open_streams.values()) == [uuid] and titles() == ["Inbox - Browser"],
      f"a window closes: its stream stops, the other card keeps its own ({ScreencastingRequest.open_streams})")
fake_root = preview.property("r")
fake_root.setProperty("open", "start")
wait(50)
flush_deletes()
check(not preview.isVisible() and prop(preview, "shown") is None and not ScreencastingRequest.open_streams,
      f"a menu opens: the preview goes away and its streams stop ({ScreencastingRequest.open_streams})")
fake_root.setProperty("open", "")
leave(win)
wait(400)

# The right-click menu of that window's button starts with the app's name, not the window title (BugOS's apps put only
# the document in the title: the title bar shows the app icon).
click(row_of("Inbox - Browser"), Qt.MouseButton.RightButton)
_menus = prop(win, "menus")
_head = [r.get("tekst", "") for r in _menus[-1]["rows"]][:1] if _menus else []
check(_head == ["browser"], f"the menu of a window with a document title starts with the app's name ({_head})")

# KWin gives no stream (the screencast protocol is not offered to bugos-shell, PipeWire is not running). Once a stream
# worked this session, a window without one never switches the live pictures off.
journal: list[str] = []
_previous_handler = qInstallMessageHandler(lambda _kind, _ctx, text: journal.append(text))
ScreencastingRequest.kwin_streams = False
preview.setProperty("streamTimeout", 150)
model.add_window("editor", "applications:editor.desktop", title="Notes - Editor")
wait(100)
hover(row_of("Notes - Editor"))
wait(700)
check(preview.isVisible() and prop(preview, "streamMisses") == 0 and prop(preview, "liveThumbnails") is True,
      "no stream for one window after streams worked before: the live pictures stay on")
check(len(named(preview, "previewBigIcon")) == 1, "a window without a stream shows the app icon large")
leave(win)
wait(400)
# Never a stream this session: a minimized window does not count, three other windows without one switch them off.
preview.setProperty("streamsWork", False)
model.add_window("editor", "applications:editor.desktop", title="Old - Editor", minimized=True)
model.add_window("editor", "applications:editor.desktop", title="Todo - Editor")
wait(100)
hover(row_of("editor"))
wait(700)
check(preview.isVisible() and len(titles()) == 3 and prop(preview, "streamMisses") == 2
      and prop(preview, "liveThumbnails") is True and not [m for m in journal if "live window thumbnails" in m],
      f"two windows without a stream (and a minimized one): still asking, nothing logged yet "
      f"(misses {prop(preview, 'streamMisses')}, {titles()})")
model.add_window("editor", "applications:editor.desktop", title="Plan - Editor")
wait(400)
flush_deletes()
logged = [m for m in journal if "live window thumbnails" in m]
check(prop(preview, "liveThumbnails") is False and len(logged) == 1 and "zkde_screencast_unstable_v1" in logged[0],
      f"a third window without a stream: live pictures off, the reason logged once ({logged})")
check(len(titles()) == 4 and len(named(preview, "previewBigIcon")) == 4 and not ScreencastingRequest.open_streams
      and all(i.property("item") is None for i in named(preview, "liveThumbnail")),
      f"the cards keep their titles and show the app icon, nothing is asked of KWin any more ({titles()})")
qInstallMessageHandler(_previous_handler)
ScreencastingRequest.kwin_streams = True
leave(win)
wait(400)

# ------------------------------------------------------------------------------------- bringing an app to the front
# A third scene where the stand-in behaves like KWin (live): activating raises and focuses a window, minimizing hides
# it. Every click first gives the focus to the taskbar, as on the device (layer-shell 'on demand'). The bug
# (2026-12-14): "Chrome is active and when I click Steam on the taskbar it does not come to the front". Steam has more
# than one window (the main window, Friends List), so its button is a group, and libtaskmanager ignores requestActivate
# on a group.
engine3 = QQmlApplicationEngine()
engine3.addImportPath(str(stand_ins))
engine3.rootContext().setContextProperty("schil", fake_shell)
warnings3: list[str] = []
engine3.warnings.connect(lambda ws: warnings3.extend(w.toString() for w in ws))
engine3.loadData(QML.encode(), QUrl.fromLocalFile(str(SHELL / "test-taskbar-front.qml")))
win = engine3.rootObjects()[0]
task_list = win.findChild(QQuickItem, "taskList")
model = models()
model.live = True
wait(200)
STEAM, CHROME = "applications:steam.desktop", "applications:chrome.desktop"
model.add_window("steam", STEAM, title="Steam", active=True)
model.add_window("steam", STEAM, title="Friends List", active=True)
model.activate("Steam")                                                  # the Steam window used last
model.add_window("chrome", CHROME, title="Google Chrome", active=True)   # then Chrome, on top
wait(100)


def click_app(title: str, button=Qt.MouseButton.LeftButton) -> None:
    """Click an app's button the way it goes on the device: the taskbar takes the focus first."""
    model.focus_to_panel()
    wait(20)
    click(row_of(title), button)
    wait(20)


def state() -> str:
    return f"calls {model.calls}, in front {model.front()!r}, active {model.active()}, minimized {model.minimized()}"


check(model.names()[-2:] == ["steam", "Google Chrome"] and model.front() == "Google Chrome",
      f"Steam (a group of two windows) and Chrome, Chrome in front ({model.names()}, {model.front()!r})")


def focus_shown() -> list[str]:
    """The buttons that show the focus (isActive in the QML), against the model's IsActive."""
    return [model.names()[b.property("index")] for b in buttons() if b.property("isActive")]


def focus_in_model() -> list[str]:
    return [model.names()[i] for i in range(len(model.rows)) if model.data(model.index(i), Qt.ItemDataRole.UserRole + 2)]


# A window that opens with the focus takes it from the others, and the stand-in tells the views (dataChanged), as
# libtaskmanager does: no button keeps showing a focus it lost (a stale isActive makes lastActive go wrong).
check(focus_shown() == focus_in_model() == ["Google Chrome"],
      f"Chrome opened with the focus: only its button shows it, Steam's no longer does "
      f"(buttons {focus_shown()}, model {focus_in_model()})")

# 1. The bug: Chrome in front, click Steam: Steam's most recently used window comes to the front.
model.calls.clear()
click_app("steam")
check(model.calls == ["activate:Steam"] and model.front() == "Steam" and model.active() == ["Steam"],
      "Chrome in front, click Steam (a group): its most recently used window comes to the front and gets the focus, "
      f"not a request libtaskmanager ignores ({state()})")

# 2. Click Steam again: it is in front now, so all its windows minimize, each one by itself (not the group toggle).
model.calls.clear()
click_app("steam")
check(sorted(model.calls) == ["minimize:Friends List", "minimize:Steam"]
      and sorted(model.minimized()) == ["Friends List", "Steam"] and model.front() == "Google Chrome",
      f"click Steam while it is in front: all its windows minimize ({state()})")

# 3. And again: they come back, in the order they had; the window used last on top, with the focus.
model.calls.clear()
click_app("steam")
check(model.calls == ["activate:Friends List", "activate:Steam"] and not model.minimized()
      and model.front() == "Steam" and model.active() == ["Steam"],
      f"a second click brings the windows the first one minimized back, the last used on top ({state()})")

# 4. Friends List used last: that one comes to the front.
model.activate("Friends List")
model.activate("Google Chrome")
wait(20)
model.calls.clear()
click_app("steam")
check(model.calls == ["activate:Friends List"] and model.front() == "Friends List",
      f"Friends List was used last: a click on Steam brings that window to the front ({state()})")

# 5. Active but behind: an XWayland window can take the focus without being raised (Steam does), so KWin calls Steam
#    active while Chrome is still in front. The click must raise Steam, not minimize it.
model.activate("Google Chrome")
wait(20)
model.focus_to_panel()
model.set_active("Steam", True)    # focus without a raise
wait(20)
model.calls.clear()
click_app("steam")
check(model.calls and model.calls[0].startswith("activate:") and model.front() in ("Steam", "Friends List")
      and not model.minimized(),
      f"Steam has the focus but Chrome is in front: a click brings Steam to the front, it does not minimize it ({state()})")

# 6. Stale 'last active': Steam was the last app with a button to have the focus, then the focus went to a window
#    without a button and Chrome came above Steam. Steam is not in front, so the click raises it.
model.activate("Steam")
wait(20)
model.set_active("Steam", False)
model.raise_("Google Chrome")
wait(20)
model.calls.clear()
click_app("steam")
check(model.calls == ["activate:Steam"] and model.front() == "Steam",
      f"Steam was active last but Chrome came above it: a click brings Steam back to the front ({state()})")

# 7. Steam in front with its first window (child 0) minimized by hand: a click minimizes only the window that shows.
#    The group toggle would take its goal from the first window and bring that one back instead.
model.activate("Friends List")
model._set_minimized(model.window("Steam"), True)
model.activate("Friends List")
wait(20)
model.calls.clear()
click_app("steam")
check(model.calls == ["minimize:Friends List"] and sorted(model.minimized()) == ["Friends List", "Steam"],
      f"Steam in front with one window already minimized: the click minimizes the other one ({state()})")

# 8. All of Steam's windows minimized (not by the taskbar): a click brings back the one used last.
model.calls.clear()
click_app("steam")
check(model.calls == ["activate:Friends List"] and model.front() == "Friends List",
      f"all of Steam's windows minimized: a click brings back the one used last ({state()})")

# 9. One window (Chrome): in front, a click minimizes it; again, it comes back. Middle click: a new window.
model.activate("Google Chrome")
wait(20)
model.calls.clear()
click_app("Google Chrome")
click_app("Google Chrome")
click_app("steam", Qt.MouseButton.MiddleButton)
check(model.calls == ["minimize:Google Chrome", "activate:Google Chrome", "new:steam"]
      and model.front() == "Google Chrome",
      f"one window: a click minimizes the app in front, the next brings it back; middle click: new window ({state()})")
# 10. A window that stays on top (keep above, here a sticky note of another app) does not hide the app in front: a
#     click on Chrome still minimizes it.
model.add_window("notes", "applications:notes.desktop", title="Sticky note")
model.window("Sticky note")["IsKeepAbove"] = True
model.raise_("Sticky note")
model.activate("Google Chrome")
model.raise_("Sticky note")
wait(20)
model.calls.clear()
click_app("Google Chrome")
check(model.calls == ["minimize:Google Chrome"],
      f"a window of another app that stays on top (keep above) does not stop a click from minimizing the app in "
      f"front ({state()})")

# 11. A window of the app itself that stays on top (keep above: Chrome's picture-in-picture video, a child of the
#     browser's group) is always the highest in the stacking order: KWin keeps it in a higher layer. It must not take
#     over the click. Steam over Chrome's main window, click Chrome: the main window comes to the front, not the video.
model.activate("Google Chrome")
model.add_window("chrome", CHROME, title="Picture in picture")
model.set_keep_above("Picture in picture")
model.activate("Steam")
wait(20)
model.calls.clear()
click_app("chrome")
check(model.calls == ["activate:Google Chrome"] and model.front_normal() == "Google Chrome"
      and model.active() == ["Google Chrome"],
      f"Steam over Chrome's main window, Chrome's picture-in-picture on top: a click on Chrome brings the main window "
      f"to the front, not the video ({state()})")

# 12. Chrome has the focus (or had it last) but Steam came over its main window; only the video is above Steam. Chrome
#     is not in front, so the click raises its main window; it does not minimize Chrome.
model.activate("Google Chrome")
model.raise_("Steam")
wait(20)
model.calls.clear()
click_app("chrome")
check(model.calls == ["activate:Google Chrome"] and model.front_normal() == "Google Chrome" and not
      {"Google Chrome", "Picture in picture"} & set(model.minimized()),
      f"Chrome active last but its main window covered by Steam, its video on top: a click raises Chrome, it does not "
      f"minimize it ({state()})")

# 13. Chrome in front with its video: a click minimizes both; the next brings both back, and the main window gets the
#     focus (not the video, which is above it anyway).
model.activate("Picture in picture")
model.activate("Google Chrome")
wait(20)
model.calls.clear()
click_app("chrome")
first = sorted(model.calls)
model.calls.clear()
click_app("chrome")
check(first == ["minimize:Google Chrome", "minimize:Picture in picture"]
      and model.calls == ["activate:Picture in picture", "activate:Google Chrome"]
      and model.active() == ["Google Chrome"] and model.front_normal() == "Google Chrome",
      f"Chrome in front with its video: a click minimizes both ({first}); the next brings both back, the main window "
      f"with the focus ({state()})")

# 14. A window the user minimized by hand stays minimized: Steam's main window shows (behind Chrome), Friends List was
#     used last and then minimized. A click on Steam brings the window that shows to the front, not Friends List.
model.activate("Steam")
model.activate("Friends List")
model._set_minimized(model.window("Friends List"), True)
model.activate("Google Chrome")
wait(20)
model.calls.clear()
click_app("steam")
check(model.calls == ["activate:Steam"] and model.front_normal() == "Steam" and "Friends List" in model.minimized(),
      f"Steam's main window behind Chrome, Friends List used last but minimized by hand: a click brings the main "
      f"window to the front and leaves Friends List minimized ({state()})")

# 15. The focus moves to a new window and back: Steam active, a terminal opens with the focus, then Steam gets it back.
#     Steam is the app in front (and was active last), so a click minimizes it. With a stale isActive (no dataChanged
#     when the terminal took the focus) Steam's button never saw the focus come back, and the click raised it instead.
model.activate("Steam")
wait(20)
model.add_window("terminal", "applications:terminal.desktop", title="Terminal", active=True)
wait(20)
model.activate("Friends List")
wait(20)
model.calls.clear()
click_app("steam")
check(sorted(model.calls) == ["minimize:Friends List", "minimize:Steam"],
      f"Steam gets the focus back from a new window: a click on Steam minimizes it ({state()})")

# 16. Chrome's main window minimized by hand, only its video (keep above) shows. Chrome is not in front: a click brings
#     the main window back, both with the focus on Chrome and with the focus on the video.
for focus in ("Google Chrome", "Picture in picture"):
    model._set_minimized(model.window("Picture in picture"), False)
    model.activate(focus)
    model._set_minimized(model.window("Google Chrome"), True)
    wait(20)
    model.calls.clear()
    click_app("chrome")
    check(model.calls == ["activate:Google Chrome"] and "Google Chrome" not in model.minimized(),
          f"Chrome's main window minimized, only its video shows (focus on {focus}): a click brings the main window "
          f"back ({state()})")

check(not [w for w in warnings3 if "image://" not in w and "LiveThumbnail.qml" not in w],
      f"no QML warnings while bringing apps to the front ({warnings3[:3]})")

# ------------------------------------------------------------------------------------- Settings > Taskbar
# "Windows of one app: Separate" (a button per window) and "Names next to apps: With name" (the window title next to
# the icon), as Paneel.qml passes them. The Steam and Chrome clicks must work the same with a button per window, and
# dragging must follow the real widths of the buttons.
engine4 = QQmlApplicationEngine()
engine4.addImportPath(str(stand_ins))
engine4.rootContext().setContextProperty("schil", fake_shell)
warnings4: list[str] = []
engine4.warnings.connect(lambda ws: warnings4.extend(w.toString() for w in ws))
QML4 = QML.replace("width: 600; height: 56", "width: 1400; height: 56").replace(
    "        knopMaat: 40\n", "        knopMaat: 40\n        groeperen: false\n        namen: true\n")
assert QML4 != QML and "groeperen: false" in QML4
engine4.loadData(QML4.encode(), QUrl.fromLocalFile(str(SHELL / "test-taskbar-options.qml")))
win = engine4.rootObjects()[0]
task_list = win.findChild(QQuickItem, "taskList")
model = models()
model.live = True
wait(200)
check(prop(model, "groupMode") == 0, f"Separate: the task list asks for no groups (GroupDisabled) ({prop(model, 'groupMode')})")
model.add_window("steam", STEAM, title="Steam", active=True)
model.add_window("steam", STEAM, title="Friends List", active=True)
model.activate("Steam")
model.add_window("chrome", CHROME, title="Google Chrome", active=True)
wait(200)
check(model.names()[-3:] == ["Steam", "Friends List", "Google Chrome"],
      f"Separate: Steam's two windows are two buttons, next to each other ({model.names()})")
widths = {model.names()[b.property("index")]: b.width() for b in buttons()}
name_texts = [t.property("text") for b in buttons() for t in b.childItems()
              if t.objectName() == "taskName" and t.property("visible")]
_plain, _most = prop(task_list, "knopBreedte"), prop(task_list, "maxNameWidth")
check(widths["files"] == _plain and _plain < widths["Steam"] <= _most and widths["Friends List"] > widths["Steam"]
      and sorted(name_texts) == ["Friends List", "Google Chrome", "Steam"],
      f"With name: an open window's button shows its title (at most {_most} px); a pinned app that is not open stays an "
      f"icon ({widths}, {name_texts})")
name_text = next(t for b in buttons() for t in b.childItems() if t.objectName() == "taskName" and t.property("text") == "Steam")
_letters = [name_text.property("font").pixelSize()]
for _scale in (1.5, 1):
    task_list.setProperty("textScale", _scale)
    wait(50)
    _letters.append(name_text.property("font").pixelSize())
check(_letters == [12, 18, 12], f"With name: the names grow with Big letters (B206) ({_letters})")


def spoken() -> list[str]:
    """The names of the buttons for a screen reader, of the apps that are open."""
    return [QAccessible.queryAccessibleInterface(b).text(QAccessible.Text.Name) for b in buttons()
            if not model.rows[b.property("index")]["IsLauncher"]]


# A button per window: a screen reader said the name of the app for each of them (B225).
_said = {}
for _names, _grouped in ((True, False), (False, False), (True, True), (False, True)):
    task_list.setProperty("namen", _names)
    task_list.setProperty("groeperen", _grouped)   # (this stand-in for the model keeps its rows as they are)
    wait(50)
    _said[_names, _grouped] = spoken()
task_list.setProperty("namen", True)
task_list.setProperty("groeperen", False)
wait(50)
_windows = ["Steam", "Friends List - steam", "Google Chrome"]
check(_said == {(True, False): _windows, (False, False): _windows, (True, True): _windows,
                (False, True): ["steam", "steam", "chrome"]},
      f"a screen reader: which window it is, and of which app; with one icon for an app only the app ({_said})")
model.calls.clear()
click_app("Friends List")
check(model.calls == ["activate:Friends List"] and model.front() == "Friends List",
      f"Separate: Chrome in front, click Steam's Friends List: that window comes to the front ({state()})")
model.calls.clear()
click_app("Friends List")
check(model.calls == ["minimize:Friends List"] and model.minimized() == ["Friends List"],
      f"Separate: click it again: only that window minimizes ({state()})")
model.calls.clear()
click_app("Steam")
check(model.calls == ["activate:Steam"] and model.front() == "Steam",
      f"Separate: click Steam's main window: it comes to the front ({state()})")
# Drag the last (wide) button left past the middle of the one before it: they swap; the order follows real widths.
names_before = model.names()
last = len(buttons()) - 1
before_w = buttons()[last - 1].width()
drag(last, -(before_w / 2 + 6))
check(model.names() == names_before[:-2] + [names_before[-1], names_before[-2]],
      f"With name: dragging a wide button past the middle of its neighbour swaps them ({model.names()})")
names_before = model.names()
drag(last - 1, -(buttons()[last - 2].width() / 2 - 12))
check(model.names() == names_before, f"and not yet before the middle ({model.names()})")
model.calls.clear()

# Smart hiding: a window that shows on this desktop and covers the bar.
dodge = next(m for m in reversed(TasksModel.made) if m.objectName() == "dodgeWindows")
dodge.append_window(dodge._window("Editor", "applications:editor.desktop"))
dodge.set_geometry("Editor", QRect(100, 100, 800, 500))
task_list.setProperty("dodgeRects", [QRectF(0, 1032, 1920, 48)])
task_list.setProperty("dodgeActive", True)
wait(50)
check(task_list.property("windowOverlaps") is False, "Smart hiding: a window well above the bar does not cover it")
dodge.set_geometry("Editor", QRect(100, 100, 800, 1000))
wait(50)
check(task_list.property("windowOverlaps") is True, "Smart hiding: a window that reaches into the bar covers it")
dodge._set_minimized(dodge.rows[-1], True)
dodge.dataChanged.emit(dodge.index(len(dodge.rows) - 1), dodge.index(len(dodge.rows) - 1))
wait(50)
check(task_list.property("windowOverlaps") is False, "Smart hiding: a minimized window does not count")
# The bar had the keyboard (a click on an empty part) and gives it back with Esc: to the window that was in front (B193).
dodge.append_window(dodge._window("Letter", "applications:editor.desktop"))
dodge.activate("Editor")
dodge.raise_("Letter")
dodge.focus_to_panel()
wait(50)
dodge.calls.clear()
_given = QMetaObject.invokeMethod(task_list, "activateLast", Q_RETURN_ARG("QVariant"))
check(_given is True and dodge.calls == ["activate:Editor"],
      f"the bar gives the keyboard back to the window that had it, not to the one on top ({_given}, {dodge.calls})")
dodge._set_minimized(dodge.window("Editor"), True)
wait(50)
dodge.calls.clear()
_given = QMetaObject.invokeMethod(task_list, "activateLast", Q_RETURN_ARG("QVariant"))
check(_given is False and dodge.calls == [], f"a window that was minimized meanwhile stays down ({_given}, {dodge.calls})")
dodge.rows[:] = [r for r in dodge.rows if r["display"] != "Letter"]
dodge.layoutChanged.emit()
wait(50)
# A window on another virtual desktop must not keep the bar hidden. libtaskmanager only filters when the model is told
# which desktop and activity are current (filterByVirtualDesktop alone does nothing), as Plasma's task manager does.
desktops = VirtualDesktopInfo.made[-1]
taken_now = next(m for m in reversed(TasksModel.made) if m.objectName() == "takenModel")
check(dodge.property("virtualDesktop") == "desktop-1" and dodge.property("activity") == "activity-1"
      and taken_now.property("virtualDesktop") == "desktop-1" and taken_now.property("activity") == "activity-1"
      and dodge.property("filterByVirtualDesktop") and taken_now.property("filterByActivity"),
      f"Smart hiding and the buttons follow the current desktop and activity "
      f"({dodge.property('virtualDesktop')}, {dodge.property('activity')}, {taken_now.property('virtualDesktop')})")
_player = dodge._window("Player", "applications:player.desktop")
_player["Geometry"] = QRect(0, 0, 1920, 1080)   # maximised, over the bar
dodge.append_on_desktop(_player, "desktop-2")
wait(50)
check(task_list.property("windowOverlaps") is False,
      "Smart hiding: a maximised window on another desktop does not keep the bar hidden on this one")
desktops.set_current("desktop-2")
wait(50)
check(dodge.property("virtualDesktop") == "desktop-2" and task_list.property("windowOverlaps") is True,
      f"Smart hiding: switch to that desktop and the window there covers the bar ({dodge.property('virtualDesktop')})")
desktops.set_current("desktop-1")
wait(50)
check(task_list.property("windowOverlaps") is False, "Smart hiding: and back on the empty desktop it does not")
task_list.setProperty("dodgeActive", False)

# A fullscreen game: the bar steps aside while the active window is fullscreen on its screen, or covers that whole
# screen without being maximised (borderless fullscreen); not for a maximised window, an inactive one, or a game on
# another screen. (Paneel.qml hides its window on fullscreenActive.)
dodge.rows[:] = [r for r in dodge.rows if r["display"] != "Editor"]
dodge.layoutChanged.emit()
task_list.setProperty("screenRect", QRectF(0, 0, 1920, 1080))
_game = dodge._window("Game", "applications:game.desktop", active=True)
_game["Geometry"] = QRect(0, 0, 1920, 1080)
dodge.append_window(_game)
wait(50)
check(task_list.property("fullscreenActive") is True,
      "fullscreen: an active borderless game that covers the screen hides the bar")


def _set_game(**roles):
    _game.update(roles)
    row = dodge.rows.index(_game)
    dodge.dataChanged.emit(dodge.index(row), dodge.index(row))
    wait(50)


_set_game(IsMaximized=True)
check(task_list.property("fullscreenActive") is False,
      "fullscreen: a maximised window that covers the screen (bar that hides) does not hide the bar")
_set_game(IsFullScreen=True)
check(task_list.property("fullscreenActive") is True, "fullscreen: a real fullscreen window hides the bar")
_set_game(IsActive=False)
check(task_list.property("fullscreenActive") is False,
      "fullscreen: once another window is active (Alt+Tab, Start), the bar comes back")
_set_game(IsActive=True, Geometry=QRect(1920, 0, 2560, 1440))
check(task_list.property("fullscreenActive") is False,
      "fullscreen: a fullscreen game on another screen leaves this screen's bar alone")
_set_game(Geometry=QRect(0, 0, 1920, 1000), IsFullScreen=False, IsMaximized=False)
check(task_list.property("fullscreenActive") is False, "fullscreen: a window smaller than the screen does not")
_set_game(Geometry=QRect(0, 0, 1920, 1080), IsMinimized=True)
check(task_list.property("fullscreenActive") is False, "fullscreen: a minimised game does not")
_set_game(IsMinimized=False, IsFullScreen=True)
check(task_list.property("fullscreenActive") is True and task_list.property("fullscreenState") is True,
      "fullscreen: a window that is fullscreen to KWin (the bar keeps its strip at the edge)")
_set_game(IsFullScreen=False)
check(task_list.property("fullscreenActive") is True and task_list.property("fullscreenState") is False,
      "fullscreen: a borderless game is not fullscreen to KWin (the bar's window goes away)")
# A leftover window must not keep the bar away ("na het verwijderen van een Windows-app kwam mijn taakbalk niet meer
# terug"): only a real window with a taskbar button and a name counts, and a desktop switch works it out again.
_set_game(SkipTaskbar=True)
check(task_list.property("fullscreenActive") is False, "fullscreen: a window that skips the taskbar does not count")
_set_game(SkipTaskbar=False, IsWindow=False)
check(task_list.property("fullscreenActive") is False, "fullscreen: a row that is no window does not count")
_set_game(IsWindow=True, AppName="", display="")
check(task_list.property("fullscreenActive") is False, "fullscreen: a window without any name does not count")
_set_game(AppName="Game", display="Game", Geometry=QRect(0, 0, 0, 0))
check(task_list.property("fullscreenActive") is False, "fullscreen: a window without a size does not count")
_set_game(Geometry=QRect(0, 0, 1920, 1080))
check(task_list.property("fullscreenActive") is True, "fullscreen: the real game counts again")
_game["Desktop"] = "desktop-1"
desktops.set_current("desktop-2")
wait(50)
check(task_list.property("fullscreenActive") is False,
      "fullscreen: switch to another desktop and the game there no longer keeps the bar away")
desktops.set_current("desktop-1")
wait(50)
check(task_list.property("fullscreenActive") is True, "fullscreen: and back on its desktop it does")
dodge.rows[:] = [r for r in dodge.rows if r is not _game]
dodge.layoutChanged.emit()
wait(50)
check(task_list.property("fullscreenActive") is False, "fullscreen: the game closed, the bar is back")
check(not [w for w in warnings4 if "image://" not in w and "LiveThumbnail.qml" not in w],
      f"no QML warnings with names and a button per window ({warnings4[:3]})")

# ------------------------------------------------------------------------------------- the design, a stale menu,
# the keyboard and too many apps (a scene of its own, at the size of a normal 56 px bar: buttons 46 x 50)
engine5 = QQmlApplicationEngine()
engine5.addImportPath(str(stand_ins))
engine5.rootContext().setContextProperty("schil", fake_shell)
warnings5: list[str] = []
engine5.warnings.connect(lambda ws: warnings5.extend(w.toString() for w in ws))
QML5 = QML.replace("width: 600; height: 56", "width: 1400; height: 64").replace(
    "        knopMaat: 40\n", "        knopMaat: 50\n        actiefKleur: \"#FF6B78\"\n        openKleur: \"#A3A8B4\"\n")
assert QML5 != QML and "knopMaat: 50" in QML5
engine5.loadData(QML5.encode(), QUrl.fromLocalFile(str(SHELL / "test-taskbar-design.qml")))
win = engine5.rootObjects()[0]
task_list = win.findChild(QQuickItem, "taskList")
model = models()
model.live = True
wait(200)
model.add_window("files", "applications:files.desktop", title="Documents")
model.add_window("editor", "applications:editor.desktop", title="notes.txt")
model.add_window("mail", "applications:mail.desktop", title="Inbox", active=True)
model.add_window("player", "applications:player.desktop", title="Song")
wait(100)
# ["files"(Documents), "browser", "store", "settings", "notes.txt", "Inbox", "Song"]


def kids(button, name):
    return [c for c in walk(button) if c.objectName() == name]


def described(item) -> str:
    """What a screen reader says after the name of this button (Accessible.description)."""
    return QQmlExpression(engine5.contextForObject(item), item, "Accessible.description").evaluate()[0] or ""


_b = {model.names()[b.property("index")]: b for b in buttons()}
_active, _open, _pinned = _b["Inbox"], _b["notes.txt"], _b["store"]
_ind = lambda b: kids(b, "taskIndicator")[0]  # noqa: E731
_slot = lambda b: kids(b, "taskIconSlot")[0]  # noqa: E731
check(_active.width() == 46 and _active.height() == 50 and kids(_active, "taskPlate")[0].property("radius") == 11
      and _slot(_active).width() == 34,
      f"design: an app button is 46 x 50 with radius 11, the icon's place 34 px ({_active.width()} x {_active.height()})")
check(_ind(_active).isVisible() and _ind(_active).width() == 16 and _ind(_active).height() == 3
      and QColor(_ind(_active).property("color")) == QColor("#FF6B78")
      and _ind(_active).y() == _slot(_active).y() + 34 + 4,
      "design: the app in front has a 16 x 3 pill in the accent, 4 px under its icon")
check(_ind(_open).isVisible() and _ind(_open).width() == 5 and QColor(_ind(_open).property("color")) == QColor("#A3A8B4")
      and not _ind(_pinned).isVisible(),
      "design: an open app a 5 px grey dot, a pinned app that is not open nothing")
check(QColor(kids(_active, "taskPlate")[0].property("color")) == QColor(prop(task_list, "actiefVlak"))
      and QColor(kids(_open, "taskPlate")[0].property("color")).alpha() == 0,
      "design: only the app in front has the soft plate")

# A window that wants to come forward (a chat message, a link that opened in the browser behind) gets a mark, as in Windows:
# a red plate, and the pill in the accent. It goes away when the window comes to the front (B196).
def attention(title, on=True):
    model.window(title)["IsDemandingAttention"] = on
    model._changed()
    wait(250)   # the colours fade


_accent = QColor(prop(task_list, "actiefKleur"))
attention("notes.txt")
_plate = QColor(kids(_open, "taskPlate")[0].property("color"))
check(_plate.alpha() > 40 and _plate.red() > _plate.green() + 60 and QColor(_ind(_open).property("color")) == _accent
      and _ind(_open).width() == 16,
      f"a window that asks for attention: a red plate and the pill in the accent ({_plate.name(QColor.NameFormat.HexArgb)})")
check(described(_open) == "Needs attention" and described(_active) == "",
      f"a screen reader says it too ({described(_open)!r})")
model.activate("notes.txt")
wait(250)
check(QColor(kids(_open, "taskPlate")[0].property("color")) == QColor(prop(task_list, "actiefVlak")) and described(_open) == "",
      "it came to the front: the soft plate of the app in front again")
model.activate("Inbox")
wait(250)

# A stale menu: the right-click menu of 'Song' stays open while 'notes.txt' (to its left) closes. Close window must
# close Song, not the app that moved into its old row, and New window must start the right app.
model.calls.clear()
_m0 = len(prop(win, "menus"))
click(row_of("Song"), Qt.MouseButton.RightButton)
check(len(prop(win, "menus")) == _m0 + 1, "the menu of Song is open")
model.remove_row(row_of("notes.txt"))
wait(50)
QMetaObject.invokeMethod(win, "choose", Q_ARG("QVariant", _m0), Q_ARG("QVariant", "sluit"))
QMetaObject.invokeMethod(win, "choose", Q_ARG("QVariant", _m0), Q_ARG("QVariant", "nieuw"))
check(model.calls == ["close:Song", "new:Song"],
      f"a row to the left went away while the menu was open: Close window and New window still go to Song "
      f"({model.calls})")
model.calls.clear()
click(row_of("Inbox"), Qt.MouseButton.RightButton)
model.remove_row(row_of("Inbox"))
wait(50)
QMetaObject.invokeMethod(win, "choose", Q_ARG("QVariant", _m0 + 1), Q_ARG("QVariant", "sluit"))
check(model.calls == [], f"the app of an open menu closed meanwhile: choosing Close does nothing ({model.calls})")

# The keyboard: Tab reaches the apps; Enter is a click, the Menu key opens the menu.
model.calls.clear()
win.requestActivate()
wait(50)
_target = buttons()[row_of("Song")]
_target.forceActiveFocus()
wait(20)
check(_target.hasActiveFocus() and _target.property("activeFocusOnTab") is True
      and QQmlExpression(engine5.contextForObject(kids(_target, "taskPlate")[0]), kids(_target, "taskPlate")[0],
                         "border.width").evaluate()[0] == 2,
      "the keyboard: an app button takes the focus (Tab), with the 2 px focus ring")
from PySide6.QtGui import QKeyEvent  # noqa: E402


def key(k, mods=Qt.KeyboardModifier.NoModifier):
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QGuiApplication.sendEvent(win, QKeyEvent(kind, k, mods))
    wait(30)


_uses = win.property("appUses")
key(Qt.Key.Key_Return)
check(model.calls == ["activate:Song"] and win.property("appUses") == _uses + 1,
      f"the keyboard: Enter on an app brings it to the front, like a click, and closes Start ({model.calls})")
_m1 = len(prop(win, "menus"))
key(Qt.Key.Key_Menu)
key(Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
check(len(prop(win, "menus")) == _m1 + 2, "the keyboard: the Menu key and Shift+F10 open the app's menu")

# Too many apps for the room: the buttons get narrower, then the rest goes behind "More apps". Nothing runs past the
# room (the tray and the clock on a real bar).
for n in range(26):
    model.add_window(f"app{n}", f"applications:app{n}.desktop", title=f"App {n}")
wait(100)
_room = 700
task_list.setProperty("maxWidth", _room)
wait(100)
_shown = [b for b in buttons() if b.isVisible()]
_over = next(c for c in task_list.childItems() if c.objectName() == "taskOverflow")
_right = max(b.x() + b.width() for b in _shown + [_over] if b.isVisible())
check(task_list.width() <= _room and _right <= _room and _over.isVisible()
      and len(_shown) < len(buttons()) and min(b.width() for b in _shown) >= round(46 * 0.75) - 1,
      f"30 apps in {_room} px: narrower buttons, the rest behind 'More apps', nothing past the room "
      f"({len(_shown)} of {len(buttons())} shown, right edge {_right}, list {task_list.width()})")
_m2 = len(prop(win, "menus"))
QMetaObject.invokeMethod(task_list, "openOverflow")
_rows = prop(win, "menus")[_m2]["rows"] if len(prop(win, "menus")) > _m2 else []
_hidden = [model.names()[b.property("index")] for b in buttons() if not b.isVisible()]
check([r["tekst"] for r in _rows] == [model.rows[model.names().index(n)]["AppName"] for n in _hidden],
      f"'More apps' lists the apps that did not fit ({[r['tekst'] for r in _rows][:3]}...)")
attention(_hidden[-1])
_marked = QColor(kids(_over, "overflowPlate")[0].property("color"))
attention(_hidden[-1], False)
_plain = QColor(kids(_over, "overflowPlate")[0].property("color"))
check(_marked.alpha() > 40 and _marked.red() > _marked.green() + 60 and _plain.alpha() == 0,
      f"an app behind 'More apps' asks for attention: that button gets the mark ({_marked.name(QColor.NameFormat.HexArgb)})")
model.calls.clear()
QMetaObject.invokeMethod(win, "choose", Q_ARG("QVariant", _m2), Q_ARG("QVariant", "taak"))
check(bool(_hidden) and model.calls == [f"activate:{_hidden[0]}"] and model.front() == _hidden[0],
      f"choosing an app in 'More apps' brings it to the front ({model.calls})")
task_list.setProperty("maxWidth", 100000)
wait(100)
check(all(b.isVisible() and b.width() == 46 for b in buttons()) and not _over.isVisible(),
      "with room again every app shows at full size")
check(not [w for w in warnings5 if "image://" not in w and "LiveThumbnail.qml" not in w],
      f"no QML warnings in the design scene ({warnings5[:3]})")

# Close the scenes before Python tears down the stand-ins they use (else: warnings about a missing 'schil').
for e in (engine5, engine4, engine3, engine2, engine):
    for o in e.rootObjects():
        o.deleteLater()
QGuiApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
del engine5, engine4, engine3, engine2, engine
print(f"{failures} failure(s).")
sys.exit(1 if failures else 0)
