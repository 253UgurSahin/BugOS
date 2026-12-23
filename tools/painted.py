"""What a widget really paints: colours read from a picture of it (for the tests, with Qt running)."""
from __future__ import annotations

import functools
from collections import Counter

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QAbstractItemView, QListView, QWidget


@functools.lru_cache(maxsize=None)
def luminance(colour: str) -> float:
    h = colour.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a: str, b: str) -> float:
    """The contrast of two colours (WCAG): 1 to 21."""
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def pixels(picture: QImage, box: QRect | None = None) -> Counter:
    """How often each colour is in (this part of) the picture."""
    box, found = (box or picture.rect()).intersected(picture.rect()), Counter()
    if not box.isEmpty():
        part = picture.copy(box).convertToFormat(QImage.Format.Format_RGB32)
        for rgb, times in Counter(memoryview(part.constBits()).cast("I")).items():
            found[f"#{rgb & 0xFFFFFF:06x}"] += times
    return found


def surface(picture: QImage, colour: str) -> QRect:
    """The part of the picture where this colour is (empty: nowhere)."""
    colour = QColor(colour).name()
    spots = [(x, y) for y in range(picture.height()) for x in range(picture.width())
             if picture.pixelColor(x, y).name() == colour]
    if not spots:
        return QRect()
    xs, ys = [x for x, _y in spots], [y for _x, y in spots]
    return QRect(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)


def mark_on(picture: QImage, colour: str, box: QRect | None = None) -> float:
    """How well you see what lies on a surface in this colour (an icon, a word, a knob): the best contrast with it of
    anything inside it, 0 without such a surface. The outer fifth does not count: its round corners show what is
    behind it. box: the part to look in, for a surface that is not one flat colour."""
    r = surface(picture, colour) if box is None else box
    if r.isEmpty():
        return 0.0
    dx, dy = r.width() // 5, r.height() // 5
    return max(ratio(c, colour) for c in pixels(picture, r.adjusted(dx, dy, -dx, -dy)))


def on_screen(widget: QWidget) -> QImage:
    """What stands on the screen in the place of this widget. grab() paints it all again, so it hides a part that was not updated."""
    window = widget.window()
    picture = window.screen().grabWindow(window.winId()).toImage()
    picture.setDevicePixelRatio(1)
    return picture.copy(QRect(widget.mapTo(window, QPoint(0, 0)) * widget.devicePixelRatio(), widget.size() * widget.devicePixelRatio()))


def is_red(colour: QColor) -> bool:
    return colour.red() > max(colour.green(), colour.blue()) + 25


def ringed_rows(view: QAbstractItemView) -> list[int]:
    """The rows of a list that have a red line along their upper edge: the focus ring, or the frame that Qt draws itself."""
    picture, model, root = on_screen(view.viewport()), view.model(), view.rootIndex()
    found = []
    for row in range(model.rowCount(root)):
        box = QRect()
        for column in range(1 if isinstance(view, QListView) else model.columnCount(root)):
            box = box.united(view.visualRect(model.index(row, column, root)))
        across = range(max(0, box.left() + 12), min(picture.width(), box.right() - 11))
        if any(across and sum(is_red(picture.pixelColor(x, y)) for x in across) > 0.8 * len(across)
               for y in range(max(0, box.top()), min(picture.height(), box.top() + 9))):
            found.append(row)
    return found


def is_pill(window: QWidget, button: QWidget) -> bool:
    """A filled button with round ends: its four corners show what is behind it, the middle of its sides does not, and its ends are
    half circles. (Qt draws square corners when a style sheet asks for a corner of more than half the height.)"""
    def far(a: QColor, b: QColor) -> int:
        return max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue()))

    picture = window.grab().toImage()
    box = QRect(button.mapTo(window, QPoint(0, 0)), button.size())
    for x, out in ((box.left(), -1), (box.right(), 1)):
        side = picture.pixelColor(x - 2 * out, box.center().y())
        for y, away in ((box.top(), -1), (box.bottom(), 1)):
            corner, behind = picture.pixelColor(x, y), picture.pixelColor(x + out, y + away)
            if far(corner, side) <= far(corner, behind):
                return False
    # Half a circle as high as the button (inside its edge, which can be see-through): its fourth row begins this far from the left.
    behind = picture.pixelColor(box.left() - 1, box.top() - 1)

    def filled(x: int, y: int) -> bool:
        colour = picture.pixelColor(box.left() + x, box.top() + y)
        return far(colour, side) < far(colour, behind)

    edge = next((y for y in range(4) if filled(box.width() // 2, y)), 0)
    half = box.height() / 2 - edge
    begins = next((x for x in range(box.width()) if filled(x, edge + 3)), 0)
    return abs(begins - edge - (half - (half ** 2 - (half - 3.5) ** 2) ** 0.5)) <= 1.6
