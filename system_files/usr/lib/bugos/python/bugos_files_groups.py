"""Files: a folder that is sorted on date, in groups: Today, Yesterday, Earlier this week, Last week, ... like Windows 11 does in Downloads.

  - day_heads() says in front of which rows a heading comes (a mixed list on date: bugos_files_tegels.Sorteerder.set_mixed);
  - GroupedTiles are the tiles, GroupedRows is for the list. Without groups they are the QListView and the QTreeView that they were.

Which folders have groups is kept with how they are sorted (bugos_files_find)."""

from __future__ import annotations

from bisect import bisect_right

from bugos_files_drag import DragList
from bugos_files_tegels import Sorteerder
from bugos_ui import K, px, t
from PySide6.QtCore import QDate, QItemSelection, QLocale, QModelIndex, QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QPainter, QPen, QRegion
from PySide6.QtWidgets import QAbstractItemView, QStyle, QStyleOptionViewItem

HEIGHT = 34     # of a heading


# ================================================================ which groups ===

def group_names() -> tuple[str, ...]:
    return (t("Vandaag", "Today"), t("Gisteren", "Yesterday"), t("Eerder deze week", "Earlier this week"), t("Vorige week", "Last week"),
            t("Eerder deze maand", "Earlier this month"), t("Vorige maand", "Last month"), t("Eerder dit jaar", "Earlier this year"),
            t("Langer geleden", "A long time ago"))


def group_starts(today: QDate) -> tuple[QDate, ...]:
    """The first day of each group but the last."""
    week = today.addDays(-((today.dayOfWeek() - QLocale().firstDayOfWeek().value) % 7))
    month = QDate(today.year(), today.month(), 1)
    return today, today.addDays(-1), week, week.addDays(-7), month, month.addMonths(-1), QDate(today.year(), 1, 1)


def group_of(day: QDate, starts: tuple[QDate, ...]) -> int:
    """The number of the group of this day. (A clock that was wrong: a day that is still to come is today.)"""
    return next((i for i, start in enumerate(starts) if day.isValid() and day >= start), len(starts))


def day_heads(model: Sorteerder, root: QModelIndex, today: QDate | None = None) -> dict[int, str]:
    """The rows with a heading above them. The rows are in the order of their dates, so a few looks find where each group begins."""
    rows, source = model.rowCount(root), model.sourceModel()
    starts, names = group_starts(today or QDate.currentDate()), group_names()
    sign = -1 if model.omgekeerd else 1

    def group(row: int) -> int:
        return group_of(source.lastModified(model.mapToSource(model.index(row, 0, root))).date(), starts)

    heads, row = {}, 0
    while row < rows:
        now = group(row)
        heads[row] = names[now]
        row = bisect_right(range(rows), sign * now, lo=row + 1, key=lambda r: sign * group(r))
    return heads


def paint_head(p: QPainter, r: QRectF, words: str, font: QFont) -> None:
    """The heading: its words, and a thin line after them."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    f = QFont(font)
    f.setPixelSize(px(13))
    f.setWeight(QFont.Weight.DemiBold)
    p.setFont(f)
    p.setPen(QColor(K["tekst2"]))
    left = r.left() + px(12)
    p.drawText(QRectF(left, r.top(), r.width() - px(24), r.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, words)
    left += QFontMetrics(f).horizontalAdvance(words) + px(12)
    if left < r.right() - px(12):
        p.setPen(QPen(QColor(K["rand"]), 1))
        y = int(r.center().y()) + 0.5
        p.drawLine(QRectF(left, y, r.right() - px(12) - left, 0).topLeft(), QRectF(left, y, r.right() - px(12) - left, 0).topRight())
    p.restore()


class Grouped:
    """What both views have: groups on or off, and the headings of what is in the list now."""

    grouped = False
    _heads: dict[int, str] | None = None
    _heads_of: tuple = ()       # (which folder, with how many rows)

    def set_grouped(self, on: bool) -> None:
        if on != self.grouped:
            self.grouped, self._heads = on, None
            self.groups_changed()

    def groups_changed(self) -> None:
        self.scheduleDelayedItemsLayout()

    def heads(self) -> dict[int, str]:
        """row: the words above it."""
        if not self.grouped or not isinstance(self.model(), Sorteerder):   # (the trash and the levels of the System drive have other models)
            return {}
        root = self.rootIndex()
        of = self.model().rowCount(root), root.row(), root.internalId()
        if self._heads is None or self._heads_of != of:
            self._heads, self._heads_of = day_heads(self.model(), root), of
        return self._heads

    def doItemsLayout(self) -> None:  # noqa: N802
        self._heads = None
        super().doItemsLayout()


# ================================================================ the tiles ===

class GroupedTiles(Grouped, DragList):
    """The tiles. In groups each heading is a line of its own, and the tiles after it begin on a new line: a QListView cannot do that, so then
    this view says itself where every tile is."""

    _places: tuple | None = None    # (first row of each group, its top, how many tiles side by side, the height of everything)

    def doItemsLayout(self) -> None:  # noqa: N802
        self._places = None
        super().doItemsLayout()
        if self.heads():
            self.updateGeometries()

    def resizeEvent(self, e) -> None:  # noqa: N802
        self._places = None
        super().resizeEvent(e)

    def setGridSize(self, size) -> None:  # noqa: N802
        self._places = None
        super().setGridSize(size)

    def places(self) -> tuple[list[int], list[int], int, int]:
        rows = self.model().rowCount(self.rootIndex())
        across = max(1, self.viewport().width() // max(1, self.gridSize().width()))
        if self._places is None or self._places[2] != across or self._places[4] != rows:
            firsts, tops, y = sorted(self.heads()), [], 0
            for first, end in zip(firsts, [*firsts[1:], rows]):
                tops.append(y)
                y += px(HEIGHT) + -(-(end - first) // across) * self.gridSize().height()
            self._places = firsts, tops, across, y, rows
        return self._places[:4]

    def _line(self, row: int) -> tuple[int, int, int]:
        """Of this row: its place on its line, the first row of that line and the last."""
        firsts, _tops, across, _height = self.places()
        g = bisect_right(firsts, row) - 1
        end = firsts[g + 1] if g + 1 < len(firsts) else self.model().rowCount(self.rootIndex())
        at = (row - firsts[g]) % across
        return at, row - at, min(row - at + across, end) - 1

    def _place(self, row: int) -> QRect:
        """Where this tile is, when the list is not scrolled."""
        firsts, tops, across, _height = self.places()
        g, grid = bisect_right(firsts, row) - 1, self.gridSize()
        line, at = divmod(row - firsts[g], across)
        return QRect(at * grid.width(), tops[g] + px(HEIGHT) + line * grid.height(), grid.width(), grid.height())

    def _rows_in(self, area: QRect) -> list[int]:
        """The tiles that are (partly) in this part of the whole list."""
        firsts, tops, across, _height = self.places()
        grid, rows, found = self.gridSize(), self.model().rowCount(self.rootIndex()), []
        columns = range(max(0, area.left() // grid.width()), min(across - 1, area.right() // grid.width()) + 1)
        for g, first in enumerate(firsts):
            end, top = firsts[g + 1] if g + 1 < len(firsts) else rows, tops[g] + px(HEIGHT)
            if top > area.bottom():
                break
            last_line = (end - first - 1) // across
            for line in range(max(0, (area.top() - top) // grid.height()), min(last_line, (area.bottom() - top) // grid.height()) + 1):
                found += [row for at in columns if (row := first + line * across + at) < end]
        return found

    def _scrolled(self) -> QPoint:
        return QPoint(self.horizontalOffset(), self.verticalOffset())

    def visualRect(self, index: QModelIndex) -> QRect:  # noqa: N802
        if not self.heads():
            return super().visualRect(index)
        if not index.isValid() or index.parent() != self.rootIndex() or index.column():
            return QRect()
        return self._place(index.row()).translated(-self._scrolled())

    def indexAt(self, point: QPoint) -> QModelIndex:  # noqa: N802
        if not self.heads():
            return super().indexAt(point)
        at = point + self._scrolled()
        rows = self._rows_in(QRect(at.x(), at.y(), 1, 1)) if at.x() >= 0 and at.y() >= 0 else []
        return self.model().index(rows[0], 0, self.rootIndex()) if rows else QModelIndex()

    def scrollTo(self, index: QModelIndex, hint=QAbstractItemView.ScrollHint.EnsureVisible) -> None:  # noqa: N802
        if not self.heads():
            super().scrollTo(index, hint)
            return
        if not index.isValid() or index.parent() != self.rootIndex():
            return
        self.executeDelayedItemsLayout()
        self.updateGeometries()      # (files that just came: the bar does not go that far yet)
        place, bar, room, hints = self._place(index.row()), self.verticalScrollBar(), self.viewport().height(), QAbstractItemView.ScrollHint
        top = place.top()
        if self._line(index.row())[1] in self.heads():
            top -= px(HEIGHT)        # (the first line of a group: with its heading)
        if hint == hints.PositionAtCenter:
            bar.setValue(place.center().y() - room // 2)
        elif hint == hints.PositionAtTop or hint == hints.EnsureVisible and top < bar.value():
            bar.setValue(top)
        elif hint == hints.PositionAtBottom or place.bottom() >= bar.value() + room:
            bar.setValue(min(place.bottom() + 1 - room, place.top()))

    def updateGeometries(self) -> None:  # noqa: N802
        super().updateGeometries()
        if self.heads():
            bar, room = self.verticalScrollBar(), self.viewport().height()
            bar.setRange(0, max(0, self.places()[3] - room))
            bar.setPageStep(room)
            bar.setSingleStep(px(40))
            self.horizontalScrollBar().setRange(0, 0)

    def setSelection(self, rect: QRect, command) -> None:  # noqa: N802
        if not self.heads():
            super().setSelection(rect, command)
            return
        if self.state() == QAbstractItemView.State.DragSelectingState:
            rows = self._rows_in(rect.normalized().translated(self._scrolled()))
        else:   # (with Shift: from the one to the other, as you read)
            ends = [at.row() for at in (self.indexAt(rect.topLeft()), self.indexAt(rect.bottomRight())) if at.isValid()]
            rows = list(range(min(ends), max(ends) + 1)) if ends else []
        chosen, root, start = QItemSelection(), self.rootIndex(), 0
        for i, row in enumerate(rows):
            if i + 1 == len(rows) or rows[i + 1] != row + 1:
                chosen.select(self.model().index(rows[start], 0, root), self.model().index(row, 0, root))
                start = i + 1
        self.selectionModel().select(chosen, command)

    def visualRegionForSelection(self, selection: QItemSelection) -> QRegion:  # noqa: N802
        if not self.heads():
            return super().visualRegionForSelection(selection)
        region, seen = QRegion(), self.viewport().rect().translated(self._scrolled())
        for row in self._rows_in(seen):
            if selection.contains(self.model().index(row, 0, self.rootIndex())):
                region += self._place(row).translated(-self._scrolled())
        return region

    def moveCursor(self, action, modifiers) -> QModelIndex:  # noqa: N802
        if not self.heads():
            return super().moveCursor(action, modifiers)
        rows, now, keys = self.model().rowCount(self.rootIndex()), self.currentIndex(), QAbstractItemView.CursorAction
        row = now.row() if now.isValid() and now.parent() == self.rootIndex() else -1
        if row < 0:
            row = 0
        elif action in (keys.MoveHome, keys.MoveEnd):
            row = 0 if action == keys.MoveHome else rows - 1
        elif action in (keys.MoveNext, keys.MovePrevious):
            row += 1 if action == keys.MoveNext else -1
        elif action in (keys.MoveLeft, keys.MoveRight):
            _at, first, last = self._line(row)
            row = max(first, row - 1) if (action == keys.MoveLeft) == (not self.isRightToLeft()) else min(last, row + 1)
        else:
            up = action in (keys.MoveUp, keys.MovePageUp)
            lines = max(1, self.viewport().height() // self.gridSize().height() - 1) if action in (keys.MovePageUp, keys.MovePageDown) else 1
            wanted = self._line(row)[0]
            for _ in range(lines):
                _at, first, last = self._line(row)
                beside = first - 1 if up else last + 1
                if not 0 <= beside < rows:
                    break
                _at, first, last = self._line(beside)
                row = min(first + wanted, last)
        return self.model().index(max(0, min(row, rows - 1)), 0, self.rootIndex())

    def paintEvent(self, e) -> None:  # noqa: N802
        heads = self.heads()
        if not heads:
            super().paintEvent(e)
            return
        p, off, state = QPainter(self.viewport()), self._scrolled(), QStyle.StateFlag
        area = e.rect().translated(off)
        firsts, tops, _across, _height = self.places()
        for first, top in zip(firsts, tops):
            r = QRect(0, top, self.viewport().width(), px(HEIGHT))
            if r.intersects(area):
                paint_head(p, QRectF(r.translated(-off)), heads[first], self.font())
        base = QStyleOptionViewItem()
        self.initViewItemOption(base)
        under = self.indexAt(self.viewport().mapFromGlobal(QCursor.pos())) if self.viewport().underMouse() else QModelIndex()
        now, chosen = self.currentIndex(), self.selectionModel()
        for row in self._rows_in(area):
            index, option = self.model().index(row, 0, self.rootIndex()), QStyleOptionViewItem(base)
            option.rect = self._place(row).translated(-off)
            option.state = base.state & ~(state.State_HasFocus | state.State_Selected | state.State_MouseOver) | state.State_Enabled
            if chosen.isSelected(index):
                option.state |= state.State_Selected
            if index == under:
                option.state |= state.State_MouseOver
            if index == now and self.hasFocus():
                option.state |= state.State_HasFocus
            self.itemDelegateForIndex(index).paint(p, option, index)
        p.end()


# ================================================================ the list ===

class GroupedRows(Grouped):
    """For the list, before QTreeView: the first row of a group is higher, with the heading in its upper part."""

    def groups_changed(self) -> None:
        self.setUniformRowHeights(not self.grouped)
        super().groups_changed()

    def head_height(self, index: QModelIndex) -> int:
        """How much of this row is its heading."""
        return px(HEIGHT) if self.grouped and index.row() in self.heads() and index.parent() == self.rootIndex() else 0

    def indexAt(self, point: QPoint) -> QModelIndex:  # noqa: N802
        index = super().indexAt(point)
        if index.isValid() and (head := self.head_height(index)) and point.y() < self.visualRect(index).top() + head:
            return QModelIndex()    # (on the heading: on no file)
        return index

    def drawRow(self, p: QPainter, option, index: QModelIndex) -> None:  # noqa: N802
        if head := self.head_height(index):
            r = QRectF(option.rect)
            r.setLeft(0)
            paint_head(p, QRectF(0, r.top(), self.viewport().width(), head), self.heads()[index.row()], self.font())
            option = QStyleOptionViewItem(option)
            option.rect = option.rect.adjusted(0, head, 0, 0)
        super().drawRow(p, option, index)
