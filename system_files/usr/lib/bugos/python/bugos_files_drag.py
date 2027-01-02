"""Files: what you see while dragging files, like Windows 11 Explorer.

Qt's own drag image is a picture of every selected row or tile, so dragging forty files showed a long stack of
rows under the pointer. Here the drag shows one icon (the item you grabbed), at most two cards behind it when more
are selected, and a badge with the number of items. A photo shows its own thumbnail and an app its own icon, as in the view. The data that is dragged is the same as before (the model's
mimeData), only the picture changes.

Every view of Files uses it: the tiles (DragList), the list (Details.startDrag) and the columns (DragList in
Kolommen.createColumn).
"""

from __future__ import annotations

import os

from bugos_files_plekken import PAD_ROL
from bugos_files_links import FILE, folder_look, item_kind
from bugos_files_programs import APP_ICON_ROL
from bugos_files_tegels import FileList, paint_mark, teken_map, teken_papier
from bugos_ui import K
from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QDrag, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QListView

ICON = 56          # the icon in front, in device-independent pixels
STACK = 2          # cards behind it at most
STEP = 5           # how far each card behind sits up and to the right


def dragged_rows(view: QAbstractItemView) -> list:
    """The selected items, one index per row (the list selects every column of a row), the grabbed one first."""
    rows, seen = [], set()
    for i in view.selectedIndexes():
        i = i.siblingAtColumn(0)
        key = (i.row(), i.parent())
        if i.isValid() and key not in seen and bool(i.flags() & Qt.ItemFlag.ItemIsDragEnabled):
            seen.add(key)
            rows.append(i)
    current = view.currentIndex().siblingAtColumn(0) if view.currentIndex().isValid() else None
    if current is not None and current in rows:
        rows.remove(current)
        rows.insert(0, current)
    return rows


def badge_text(count: int) -> str:
    return "99+" if count > 99 else str(count)


def _paint_item(p: QPainter, r: QRectF, index, previews=None) -> None:
    app_icon = index.data(APP_ICON_ROL)
    if isinstance(app_icon, QIcon):
        app_icon.paint(p, r.toRect())
        return
    pad = index.data(PAD_ROL) or ""
    kind = item_kind(index)
    preview = previews.pixmap(pad) if previews is not None and kind == FILE else None
    if preview is not None and not preview.isNull():
        size = preview.size().scaled(r.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
        target = QRectF(0, 0, size.width(), size.height())
        target.moveCenter(r.center())
        p.drawPixmap(target, preview, QRectF(preview.rect()))
        return
    if folder_look(kind):
        teken_map(p, r)
    else:
        teken_papier(p, r, os.path.splitext(pad)[1].lower().lstrip("."))
    paint_mark(p, r, kind)


def drag_pixmap(rows: list, dpr: float = 1.0, previews=None) -> tuple[QPixmap, QPoint]:
    """The picture for a drag of these rows, and where the pointer holds it (nothing to drag: an empty picture)."""
    count = len(rows)
    if not count:
        return QPixmap(), QPoint()
    behind = min(STACK, count - 1)
    badge = 22 if count > 1 else 0
    w = ICON + behind * STEP + badge // 2 + 2
    h = ICON + behind * STEP + badge // 2 + 2
    pm = QPixmap(int(w * dpr), int(h * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    top = badge // 2 + 2
    # The cards behind first (the next selected items), a little up and to the right, a little fainter.
    for n in range(behind, 0, -1):
        p.setOpacity(1 - 0.25 * n)
        _paint_item(p, QRectF(n * STEP, top + (behind - n) * STEP, ICON, ICON), rows[n], previews)
    p.setOpacity(1)
    front = QRectF(0, top + behind * STEP, ICON, ICON)
    _paint_item(p, front, rows[0], previews)
    if count > 1:
        text = badge_text(count)
        font = QFont(p.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        bw = max(badge, p.fontMetrics().horizontalAdvance(text) + 12)
        r = QRectF(w - bw - 1, 1, bw, badge)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(K["accent"]))
        p.drawRoundedRect(r, badge / 2, badge / 2)
        p.setPen(QColor(K["accent_tekst"]))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
    p.end()
    return pm, QPoint(int(front.center().x()), int(front.bottom()) - 6)


def start_drag(view: QAbstractItemView, supported) -> None:
    """QAbstractItemView.startDrag with our picture. The drop itself is handled where it was (the window's event
    filter, or the app you drop on), so what the drag returns is not acted on here."""
    rows = dragged_rows(view)
    if not rows:
        return
    data = view.model().mimeData(rows)
    if data is None:
        return
    drag = QDrag(view)
    drag.setMimeData(data)
    previews = getattr(view.itemDelegate(), "voorbeelden", None)   # the thumbnails the view itself draws
    pm, hot = drag_pixmap(rows, view.devicePixelRatioF(), previews)
    drag.setPixmap(pm)
    drag.setHotSpot(hot)
    default = view.defaultDropAction()
    if default == Qt.DropAction.IgnoreAction or not (supported & default):
        default = Qt.DropAction.CopyAction if supported & Qt.DropAction.CopyAction else Qt.DropAction.IgnoreAction
    drag.exec(supported, default)


class DragList(FileList, QListView):
    """A QListView (the tiles, a column) that drags with the Files picture."""

    def startDrag(self, supported) -> None:  # noqa: N802
        start_drag(self, supported)
