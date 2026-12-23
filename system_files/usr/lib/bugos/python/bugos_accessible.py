"""Items that a widget draws itself, for a screen reader (Orca) and for a magnifier that follows the keyboard.

To them such a widget is one empty box. Here each item gets its own name and place, the way Qt does it for its own lists.
(Another name for the widget itself is not enough: Orca says nothing when it looks like the old one, as with "Left single
quotation mark" and "Right single quotation mark".)

The widget has item_count(), item_name(i), item_rect(i) (in the widget; empty = not on screen) and current_item() (-1 = none).
It calls items(self) once, and moved(self) when another item is the current one. Without a screen reader this does nothing.
"""
from __future__ import annotations

from functools import partial

import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QTimer
from PySide6.QtGui import QAccessible, QAccessibleEvent, QAccessibleInterface
from PySide6.QtWidgets import QAccessibleWidget, QWidget

send = QAccessible.updateAccessibility      # (the tests listen here)


class _Item(QAccessibleInterface):
    def __init__(self, w: QWidget, i: int, name: str):
        super().__init__()
        self.w, self.i, self.name = w, i, name

    def isValid(self) -> bool:  # noqa: N802
        return shiboken6.isValid(self.w) and self.i < self.w.item_count()

    def text(self, kind) -> str:
        return self.name if kind == QAccessible.Text.Name else ""

    def role(self):
        return QAccessible.Role.ListItem

    def rect(self) -> QRect:
        r = self.w.item_rect(self.i)
        return QRect(self.w.mapToGlobal(r.topLeft()), r.size())

    def state(self):
        s = QAccessible.State()
        s.focusable = True
        s.focused = self.i == self.w.current_item() and self.w.hasFocus()
        s.offscreen = not self.w.item_rect(self.i).intersects(self.w.rect())
        return s

    def parent(self):
        return QAccessible.queryAccessibleInterface(self.w)

    def window(self):
        return self.w.window().windowHandle()

    def object(self) -> None:
        return None

    def child(self, _i: int) -> None:
        return None

    def childAt(self, _x: int, _y: int) -> None:  # noqa: N802
        return None

    def childCount(self) -> int:  # noqa: N802
        return 0

    def indexOfChild(self, _child) -> int:  # noqa: N802
        return -1

    def setText(self, _kind, _text: str) -> None:  # noqa: N802
        pass


class _List(QAccessibleWidget):
    def __init__(self, w: QWidget):
        super().__init__(w, QAccessible.Role.List)
        self.w = w
        self.made: dict[int, _Item] = {}
        w.destroyed.connect(partial(_forget_all, self.made))

    def childCount(self) -> int:  # noqa: N802
        return self.w.item_count()

    def child(self, i: int):
        if not 0 <= i < self.w.item_count():
            return None
        name = self.w.item_name(i)
        if i in self.made and self.made[i].name != name:        # (something else came in its place: another item)
            _forget(self.made, i)
        if i not in self.made:
            self.made[i] = _Item(self.w, i, name)
        return self.made[i]

    def childAt(self, x: int, y: int):  # noqa: N802
        p = self.w.mapFromGlobal(QPoint(x, y))
        return next((self.child(i) for i in range(self.w.item_count()) if self.w.item_rect(i).contains(p)), None)

    def indexOfChild(self, child) -> int:  # noqa: N802
        return child.i if isinstance(child, _Item) else -1

    def focusChild(self):  # noqa: N802
        return self.child(self.w.current_item())


def _forget(made: dict[int, _Item], i: int) -> None:
    item = made.pop(i)          # (hold it until Qt let it go: otherwise it is freed twice)
    QAccessible.deleteAccessibleInterface(QAccessible.uniqueId(item))


def _forget_all(made: dict[int, _Item], _w: QObject | None = None) -> None:
    for i in list(made):
        _forget(made, i)


def _make(_kind: str, w: QObject):
    if hasattr(w, "item_name"):
        return _List(w)
    return QAccessibleWidget(w, QAccessible.Role.Graphic) if w.property("is_picture") else None


class _Focus(QObject):
    def eventFilter(self, w, e) -> bool:  # noqa: N802
        if e.type() == QEvent.Type.FocusIn and QAccessible.isActive():
            QTimer.singleShot(0, w, partial(moved, w))          # (after what Qt itself sends: the whole widget has it)
        return False


_focus: _Focus | None = None


def _install() -> _Focus:
    global _focus
    if _focus is None:
        _focus = _Focus()
        QAccessible.installFactory(_make)
    return _focus


def items(w: QWidget) -> None:
    w.installEventFilter(_install())


def picture(w: QWidget) -> None:
    """This widget is one picture: its accessible name says of what."""
    _install()
    w.setProperty("is_picture", True)


def moved(w: QWidget) -> None:
    """The keyboard is at another item (or at none: then at the widget itself)."""
    if not QAccessible.isActive() or not w.hasFocus():
        return
    e = QAccessibleEvent(w, QAccessible.Event.Focus)
    if 0 <= w.current_item() < w.item_count():
        e.setChild(w.current_item())
    send(e)
