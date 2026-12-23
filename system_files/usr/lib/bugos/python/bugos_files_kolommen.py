"""The column view of Files, like the Finder on a Mac: every folder is a column, the folder you click opens in the
next column to the right of it, so the whole path stands side by side instead of in tabs. At the end, a preview of
the chosen file.

An option next to the tiles and the list (the buttons at the top right of the window); the tiles stay the default.
The choice is kept in ~/.config/bugos/bestanden-weergave ("tegels", "details" or "kolommen").

The columns show the same model as the tiles (the Sorteerder over a QFileSystemModel): sorting and searching work the
same, and every action (open, copy, rename, delete, the right-click menu) goes through the window's own code via
gekozen() and weergave() in bugos_files_venster."""

from __future__ import annotations

import os
from pathlib import Path

import bugos_pictures
from bugos_base import visible_name
from bugos_drives import mooie_maat
from bugos_files_plekken import AFBEELDING, PAD_ROL, SOORTEN, plek_namen, toon_naam
from bugos_files_appdata import is_appdata
from bugos_files_drag import DragList
from bugos_files_drive import system_locked
from bugos_files_links import FILE, FOLDER, SILENT, folder_look, item_kind, mark_words
from bugos_files_rows import mime_of
from bugos_files_silent import ask, no_answer
from bugos_files_tegels import Voorbeelden, paint_mark, teken_map, teken_papier, teken_slot
from bugos_ui import K, label, lijn_pixmap, paint_item_ring, px, row_colors, schaal_css, t
from PySide6.QtCore import (
    QItemSelectionModel,
    QLocale,
    QMimeType,
    QModelIndex,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    QSizeF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QColumnView,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

WEERGAVEN = ("tegels", "details", "kolommen")   # details: the list view (bugos_files_details)
BEELDEN = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".heic", ".avif", ".tif", ".tiff"}


def _weergave_pad() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "bestanden-weergave"


def lees_weergave() -> str:
    """'tegels' (the default), 'details' (the list) or 'kolommen'."""
    try:
        w = _weergave_pad().read_text(encoding="utf-8").strip()
    except OSError:
        return "tegels"
    return w if w in WEERGAVEN else "tegels"


def bewaar_weergave(weergave: str) -> None:
    if weergave not in WEERGAVEN:
        return
    pad = _weergave_pad()
    try:
        pad.parent.mkdir(parents=True, exist_ok=True)
        tijdelijk = pad.with_name(pad.name + ".nieuw")
        tijdelijk.write_text(weergave + "\n", encoding="utf-8")
        tijdelijk.replace(pad)
    except OSError:
        pass   # not kept: the next window starts with the tiles, nothing worse


class Voorbeeld(QScrollArea):
    """The last column: a picture of the chosen file (the photo itself, or its icon), its name, kind, size and date. It scrolls when the window
    is too low for that (with large letters)."""

    def __init__(self) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inside = QWidget()
        lay = QVBoxLayout(inside)
        lay.setContentsMargins(px(16), px(20), px(16), px(16))
        lay.setSpacing(px(6))
        self.beeld = QLabel()
        self.beeld.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.beeld.setFixedSize(px(200), px(150))
        self.naam, self.info = label("", "kop3", narrowest=px(200)), label("", "sub", narrowest=px(200))
        for words in (self.naam, self.info):
            words.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.beeld, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.naam)
        lay.addWidget(self.info)
        lay.addStretch(1)
        self.setWidgetResizable(True)
        self.setWidget(inside)
        inside.setAutoFillBackground(False)   # (setWidget switches it on, and in an item view that is the white of a list)
        self.setMinimumWidth(px(240))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.pad, self.kind = Path(), FILE
        self.room = QSize()   # for the picture, in pixels of the screen
        self.pictures = bugos_pictures.Viewer(self._read, self)
        self.pictures.there.connect(self._show_picture)

    def _read(self, pad: str, stopped) -> QImage:
        return bugos_pictures.read(pad, self.room.width(), self.room.height(), bugos_pictures.FIT, stopped=stopped)

    def _show_picture(self, _there: str = "") -> None:
        """The photo itself; its paper when that takes longer than a moment, until it is there."""
        # Read at the screen's own pixel ratio (at least 2, as before): sharp on a HiDPI screen, also at 250 or 300%.
        dpr = max(2.0, self.devicePixelRatioF())
        self.room = self.beeld.size() * dpr
        beeld = self.pictures.get(self.pad) if self.kind == FILE and self.pad.suffix.lower() in BEELDEN else None
        if beeld:
            pm = QPixmap.fromImage(beeld)
            pm.setDevicePixelRatio(dpr)
        else:
            pm = plaatje(str(self.pad), px(120), dpr, self.kind)
        self.beeld.setPixmap(pm)

    def toon(self, pad: Path, kind: str = FILE) -> None:
        st = ask(pad) if kind == FILE else None
        self.pad, self.kind = pad, SILENT if kind == FILE and no_answer(st) else kind
        self._show_picture()
        self.naam.setText(visible_name(pad.name))
        if not isinstance(st, os.stat_result):
            self.info.setText(mark_words(pad, self.kind))
            return
        mime = ask(pad, mime_of)
        soort = mime.comment() if isinstance(mime, QMimeType) else ""
        datum = QLocale().toString(_datum(st.st_mtime), QLocale.FormatType.LongFormat)
        self.info.setText(f"{soort}\n{mooie_maat(st.st_size)}\n{datum}")


def _datum(tijd: float):
    from PySide6.QtCore import QDateTime
    return QDateTime.fromSecsSinceEpoch(int(tijd)).date()


def stijl() -> str:
    """The columns: one calm surface, a thin line between the columns, no frame."""
    return schaal_css(f"""
QColumnView#kolommen, QColumnView#kolommen QAbstractScrollArea {{ background: transparent; border: none; outline: 0; }}
QColumnView#kolommen QListView {{ border-right: 1px solid {K['rand']}; padding: 4px 4px; }}
""")


def teken_blaadje(p: QPainter, r: QRectF, ext: str) -> None:
    """A small paper for a row (14 x 18): a thin outline with a folded corner and a coloured strip for the kind.
    The big paper of the tiles has lines and a label that turn to mush at this size."""
    kleur = SOORTEN.get(ext, ("#8A8F9A", "tekst"))[0]
    hoek = r.width() * 0.36
    blad = QPainterPath()
    blad.moveTo(r.left() + 2, r.top())
    blad.lineTo(r.right() - hoek, r.top())
    blad.lineTo(r.right(), r.top() + hoek)
    blad.lineTo(r.right(), r.bottom() - 2)
    blad.quadTo(r.right(), r.bottom(), r.right() - 2, r.bottom())
    blad.lineTo(r.left() + 2, r.bottom())
    blad.quadTo(r.left(), r.bottom(), r.left(), r.bottom() - 2)
    blad.lineTo(r.left(), r.top() + 2)
    blad.quadTo(r.left(), r.top(), r.left() + 2, r.top())
    p.save()
    p.fillPath(blad, QColor(K["vlak"]))
    p.setPen(QPen(QColor(K["tekst3"]), 1.0))
    p.drawPath(blad)
    p.drawPolyline([QPointF(r.right() - hoek, r.top()), QPointF(r.right() - hoek, r.top() + hoek),
                    QPointF(r.right(), r.top() + hoek)])
    strook = QPainterPath()
    strook.addRoundedRect(QRectF(r.left() + 3, r.bottom() - 6, r.width() - 6, 3), 1.2, 1.2)
    p.fillPath(strook, QColor(kleur))
    p.restore()


def plaatje(pad: str, maat: int, dpr: float = 2.0, kind: str = FILE) -> QPixmap:
    """A folder or paper drawn at maat x maat, for the preview of something that is not a photo. dpr: the screen's
    pixel ratio, so it is drawn sharp there."""
    pm = QPixmap(round(maat * dpr), round(maat * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if folder_look(kind):
        r = QRectF(maat * 0.1, maat * 0.18, maat * 0.8, maat * 0.63)
        teken_map(p, r)
    else:
        r = QRectF(maat * 0.22, maat * 0.08, maat * 0.56, maat * 0.74)
        teken_papier(p, r, Path(pad).suffix.lower().lstrip("."))
    paint_mark(p, r, kind)
    p.end()
    return pm


class RijTekenaar(QStyledItemDelegate):
    """One row in a column: a small folder or paper (or the photo itself), the name, and an arrow after a folder.

    The chosen row is the same calm grey as a chosen tile; the rows that make up the path to the last column keep
    that grey, so you can always see where you came from."""

    HOOGTE = 30

    def __init__(self, voorbeelden: Voorbeelden) -> None:
        super().__init__()
        self.voorbeelden = voorbeelden
        self.namen = plek_namen()
        self.pad_nu = ""   # the path of the current row: the folders on the way to it stay grey
        self.zoom = 1.0    # bugos_files_zoom: taller rows with a bigger icon

    def sizeHint(self, _optie, _index) -> QSize:  # noqa: N802
        # The width is the least a row needs, never more than a column has: a column's list makes every row as wide
        # as the widest hint, so a hint wider than the column pushed the arrow out of sight (zoomed out).
        return QSize(self.min_width(), px(self.HOOGTE * self.zoom))

    def min_width(self) -> int:
        """The narrowest a row can be: the margins, the icon, a few letters of the name and the arrow."""
        return round(2 + 8 + 20 * self.zoom + 10 + px(40) + 24 + 2)

    def paint(self, p: QPainter, optie, index) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(optie.rect).adjusted(2, 1, -2, -1)
        pad = index.data(PAD_ROL) or ""
        kind = item_kind(index)
        is_map = folder_look(kind)
        op_pad = is_map and bool(self.pad_nu) and (self.pad_nu + "/").startswith(pad.rstrip("/") + "/")
        gekozen = bool(optie.state & QStyle.StateFlag.State_Selected) or op_pad
        boven = bool(optie.state & QStyle.StateFlag.State_MouseOver)
        k = row_colors(gekozen)
        if gekozen or boven:
            vak = QPainterPath()
            vak.addRoundedRect(r, 8, 8)
            p.fillPath(vak, QColor(k["knop_hover"] if gekozen else K["knop"]))
        paint_item_ring(p, optie, r, 8, chosen=gekozen)
        z = self.zoom
        icoon = QRectF(r.left() + 8, r.center().y() - 9 * z, 20 * z, 18 * z)
        if is_map:
            folder = QRectF(icoon.left(), icoon.top() + 1.5 * z, 20 * z, 15.5 * z)
            teken_map(p, folder, k=k)
            if system_locked(pad):
                teken_slot(p, folder)
            paint_mark(p, folder, kind)
        else:
            voorbeeld = self.voorbeelden.pixmap(pad) if kind == FILE and Path(pad).suffix.lower() in AFBEELDING else None
            if voorbeeld is not None and not voorbeeld.isNull():
                maat = QSizeF(voorbeeld.size()).scaled(icoon.size(), Qt.AspectRatioMode.KeepAspectRatio)
                doel = QRectF(0, 0, maat.width(), maat.height())
                doel.moveCenter(icoon.center())
                rond = QPainterPath()
                rond.addRoundedRect(doel, 3, 3)
                p.setClipPath(rond)
                p.drawPixmap(doel, voorbeeld, QRectF(voorbeeld.rect()))
                p.setClipping(False)
            else:
                papier = QRectF(0, 0, 14 * z, 18 * z)
                papier.moveCenter(icoon.center())
                teken_blaadje(p, papier, Path(pad).suffix.lower().lstrip("."))
                paint_mark(p, papier, kind)
        naam = self.namen.get(pad) if is_map else None
        naam = naam or toon_naam(index.data(Qt.ItemDataRole.DisplayRole) or Path(pad).name, is_map)
        f = QFont(optie.font)
        f.setPixelSize(px(13))
        if gekozen:
            f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        rechts = r.right() - (24 if kind == FOLDER else 8)
        tekst_r = QRectF(icoon.right() + 10, r.top(), rechts - icoon.right() - 10, r.height())
        p.setPen(QColor(k["tekst"]))
        p.drawText(tekst_r, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   QFontMetrics(f).elidedText(naam, Qt.TextElideMode.ElideMiddle, int(tekst_r.width())))
        if kind == FOLDER:
            dpr = p.device().devicePixelRatioF() if p.device() else 1.0
            pm = lijn_pixmap("rechts", QColor(k["tekst3"]), int(14 * dpr), 1.5)
            p.drawPixmap(QRectF(r.right() - 20, r.center().y() - 7, 14, 14), pm, QRectF(pm.rect()))
        p.restore()


class Column(DragList):
    """The list of one folder. The one with the row that you are on has the view's selection model, and with it the keys (see Kolommen)."""

    def __init__(self, view: Kolommen) -> None:
        super().__init__(view.viewport())
        self.view = view

    def setSelectionModel(self, model) -> None:  # noqa: N802
        super().setSelectionModel(model)
        if model is self.view.selectionModel():
            self.view.give_keys(self)

    def on_no_file(self) -> bool:
        return self.view.opening or super().on_no_file()   # (the first row would open in the next column)

    def hideEvent(self, e) -> None:  # noqa: N802
        super().hideEvent(e)
        if self.window().focusWidget() is self and self.view.isVisible():   # Qt closes this column: the keys stay in the view for now
            self.view.setFocusProxy(None)
            self.view.move_keys(self.view)


class Kolommen(QColumnView):
    """The columns. menu_gevraagd: the right mouse button (or the Menu key) somewhere in a column, in the coordinates
    of this view's viewport, like customContextMenuRequested of the tiles.

    Selection and keys: only the column with the row that you are on has the view's selection model, the others have one
    of their own. Qt changes them over when its slide to another column is over (QColumnViewPrivate::changeCurrentColumn),
    and deletes the model that this column had; two columns with the view's model, and it deletes that one (seen in the
    VM: a click in the third column chose nothing). _go_to does the same as Qt, but at once: until the end of the slide
    the keys went to the old column. The folders on the way are drawn grey by RijTekenaar (pad_nu)."""

    menu_gevraagd = Signal(QPoint)
    map_gekozen = Signal(str)   # the folder of the chosen row: the path at the top follows it

    def __init__(self, voorbeelden: Voorbeelden | None = None) -> None:
        super().__init__()
        self.setObjectName("kolommen")
        self.setAccessibleName(t("Bestanden en mappen", "Files and folders"))
        self.tekenaar = RijTekenaar(voorbeelden or Voorbeelden())
        self.tekenaar.voorbeelden.bijgewerkt.connect(self._ververs_kolommen)
        self.setStyleSheet(stijl())
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setResizeGripsVisible(False)
        self.column_px = self.column_width()   # the width the folders' columns have now (see apply_column_width)
        self.setColumnWidths([self.column_px] * 32)
        # Qt slides the view to a new column (a private animation over SH_Widget_Animation_Duration) towards a place
        # it worked out from the widths at the click. A zoom during that slide is overruled by it: lay the columns
        # out once more when it is over.
        self.after_slide = QTimer(self)
        self.after_slide.setSingleShot(True)
        self.after_slide.timeout.connect(self._place_columns)
        # And it leaves that place as it is when you are in yet another column by then: slide on.
        self.sliding, self.behind = QTimer(self), False
        self.sliding.setSingleShot(True)
        self.sliding.timeout.connect(self._slide_on)
        self.opening = False          # another folder opens
        self.going_in = QTimer(self)  # you pressed Right on a folder that was not read yet: that counts for ten seconds
        self.going_in.setSingleShot(True)
        self.wiel_filter = None   # Ctrl + mouse wheel (bugos_files_zoom): also on every column made later
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.voorbeeld = Voorbeeld()
        self.setPreviewWidget(self.voorbeeld)
        # The column that Qt makes for it always shows its scroll bar, and leaves it as high as it was first. Here it fills the column.
        inside = self.voorbeeld.parentWidget()
        inside.parentWidget().setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        fill = QVBoxLayout(inside)
        fill.setContentsMargins(0, 0, 0, 0)
        fill.addWidget(self.voorbeeld)
        self.updatePreviewWidget.connect(self._voorbeeld)

    def thema_veranderd(self) -> None:
        self.setStyleSheet(stijl())   # (a new one: the lines between the columns; the rows draw themselves with K)

    def setSelectionModel(self, model) -> None:  # noqa: N802
        super().setSelectionModel(model)
        model.currentChanged.connect(self._huidig)
        model.selectionChanged.connect(lambda *_: self._path_follows(model.currentIndex()))

    def _huidig(self, index: QModelIndex, _vorige: QModelIndex | None = None) -> None:
        self.tekenaar.pad_nu = index.data(PAD_ROL) or ""
        self._ververs_kolommen()
        self._path_follows(index)

    def _path_follows(self, index: QModelIndex) -> None:
        pad = index.data(PAD_ROL) or ""
        # App data is opened as its own level (double-click), not here. And with Tab you come in on a row that you did not choose.
        if pad and not is_appdata(pad) and self.selectionModel().isSelected(index):
            self.map_gekozen.emit(pad if item_kind(index) == FOLDER else os.path.dirname(pad))

    # ---------------------------------------------------------------- the keys
    def setRootIndex(self, index: QModelIndex) -> None:  # noqa: N802
        self.opening = True
        try:
            super().setRootIndex(index)
        finally:
            self.opening = False

    def currentChanged(self, current: QModelIndex, previous: QModelIndex) -> None:  # noqa: N802
        self.going_in.stop()
        self.voorbeeld.pictures.stop()   # the one that you leave (first: Qt asks for the preview of the new one below)
        self._go_to(current)
        super().currentChanged(current, previous)
        self.behind = self.sliding.isActive()
        self.sliding.start(self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration, None, self) + 20)

    def rowsAboutToBeRemoved(self, parent: QModelIndex, first: int, last: int) -> None:  # noqa: N802
        """The row that you are on goes away, or a folder on the way to it: a search, or another program. For the row itself Qt goes on to the one
        next to it. But when a folder goes, it does not see that you were in there (the column showed the top of the computer, "/"), and in a folder
        that is empty now you were nowhere. Nothing is chosen then: Delete may not take a folder that you did not choose."""
        at, root = self.currentIndex(), self.rootIndex()
        while at.isValid() and at != root and at.parent() != parent:
            at = at.parent()
        if at.isValid() and at != root and first <= at.row() <= last:
            if last - first + 1 == self.model().rowCount(parent):
                at = parent
            if at == root:
                QTimer.singleShot(0, self, self._only_first_column)
            elif at != self.currentIndex():
                self.selectionModel().setCurrentIndex(at, QItemSelectionModel.SelectionFlag.Clear)
            self.map_gekozen.emit(parent.data(PAD_ROL) or "")
        super().rowsAboutToBeRemoved(parent, first, last)

    def _only_first_column(self) -> None:
        if self.rootIndex().isValid() and not self.currentIndex().isValid():
            self.setRootIndex(self.rootIndex())

    def _slide_on(self) -> None:
        if self.behind:
            self.behind = False
            self.scrollTo(self.currentIndex())

    def _go_to(self, index: QModelIndex) -> None:
        """The column of this row gets the view's selection model, and the keys."""
        chosen, columns = self.selectionModel(), self.open_columns()
        column = next((k for k in columns if index.isValid() and isinstance(k, Column) and k.rootIndex() == index.parent()), None)
        if column is None or column.selectionModel() is chosen:
            return
        for old in columns:
            if old.selectionModel() is chosen:
                old.setSelectionModel(QItemSelectionModel(self.model(), old))
                old.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        own = column.selectionModel()
        column.show()   # (the last column comes on screen when Qt's slide is over)
        column.setSelectionModel(chosen)
        own.deleteLater()

    def has_keys(self) -> bool:
        """Is what you type for this view? With another window in front: when you come back to this one."""
        now = self.window().focusWidget()
        return now is self or isinstance(now, Column) and now.view is self

    def give_keys(self, column: Column) -> None:
        """This column has the keys as long as the view has them, and for Tab it stands in the place of the view."""
        column.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if self.has_keys():
            self.move_keys(column)   # (first: a new focus proxy takes them too, without the ring)
        elif self.focusWidget() not in (None, column):
            self.focusWidget().clearFocus()   # else this one gets them when the view comes back in the place of an empty folder
        self.setFocusProxy(column)
        QWidget.setTabOrder(self, column)

    def move_keys(self, to: QWidget) -> None:
        """Another part of this view gets the keys. Qt takes the ring away then, unless you say that a shortcut did it."""
        ring = self.window().testAttribute(Qt.WidgetAttribute.WA_KeyboardFocusChange)
        to.setFocus(Qt.FocusReason.ShortcutFocusReason if ring else Qt.FocusReason.OtherFocusReason)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        # What a column does not do itself comes here: Left and Right. And Enter, after the column opened the row: not once more.
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and QApplication.focusWidget() is not self:
            e.ignore()
            return
        super().keyPressEvent(e)

    def moveCursor(self, action, modifiers):  # noqa: N802
        current, to = self.currentIndex(), super().moveCursor(action, modifiers)
        if action == QAbstractItemView.CursorAction.MoveRight and not to.isValid():
            self.going_in.start(10_000)
        # With Right Qt goes down on a file, and when you are on no row to the first one of the whole computer, "/".
        return current if to.parent() == current.parent() else to

    def folder_read(self) -> None:
        """The files of a folder are there."""
        current = self.currentIndex()
        if self.going_in.isActive() and current.isValid() and self.model().rowCount(current):
            self.setCurrentIndex(self.model().index(0, 0, current))

    def createColumn(self, index: QModelIndex):  # noqa: N802
        # QColumnView::createColumn, with our own list.
        kolom = Column(self)
        kolom.setAccessibleName(self.tekenaar.namen.get(index.data(PAD_ROL) or "") or index.data() or "")
        self.initializeColumn(kolom)
        kolom.setRootIndex(index)
        if self.model() is not None and self.model().canFetchMore(index):
            self.model().fetchMore(index)
        kolom.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        kolom.customContextMenuRequested.connect(
            lambda punt, k=kolom: self.menu_gevraagd.emit(k.viewport().mapTo(self.viewport(), punt)))
        kolom.setItemDelegate(self.tekenaar)
        # A fixed width: Qt sizes a new column from a list that setColumnWidths() only ever appends to, so after a
        # zoom a deeper column still got the old width. Fixed, Qt's own resize cannot make it narrower or wider.
        kolom.setFixedWidth(self.column_px)
        kolom.setUniformItemSizes(True)
        kolom.setMouseTracking(True)
        kolom.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        kolom.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        kolom.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        if self.wiel_filter is not None:
            kolom.viewport().installEventFilter(self.wiel_filter)
        return kolom

    def kolom_lijsten(self) -> list[QAbstractItemView]:
        """The columns there are now (Qt makes them as you click into folders)."""
        return [k for k in self.findChildren(QAbstractItemView) if k is not self]

    def column_width(self) -> int:
        """The width of a column at this zoom: 210 at the normal size, wider as the icons grow, and always room for
        the icon, a readable bit of the name and the arrow. Never so wide that the folder you chose and what is in
        it (another column, or the preview with its own minimum width: 360 with large letters) do not fit side by
        side, and never wider than the view itself: a column wider than the window was scrolled to its end, with its
        icons cut off on the left (large letters, zoomed in)."""
        z = self.tekenaar.zoom
        needed = self.tekenaar.min_width() + px(24)
        width = px(210 * (1 + (z - 1) * 0.6))
        room = self.viewport().width() if self.isVisible() else 0
        if room <= 0:
            return max(width, needed)
        with_preview = min(room // 2, room - self.voorbeeld.minimumWidth())
        if with_preview >= needed:
            cap = with_preview
        elif room // 2 >= needed:
            cap = room // 2   # two folders still fit; the preview scrolls in at the end
        else:
            cap = room        # a very narrow window: one column at a time
        return max(min(width, cap), min(needed, room))

    def apply_column_width(self) -> bool:
        """Give the folders' columns the width of column_width(); True when it changed."""
        width = self.column_width()
        if width == self.column_px:
            return False
        self.column_px = width
        for kolom in self.open_columns():
            if kolom.maximumWidth() == kolom.minimumWidth():   # a folder's column (the preview keeps its own width)
                kolom.setFixedWidth(width)
        self.setColumnWidths([width] * 32)
        return True

    def zet_zoom(self, zoom: float) -> None:
        """Taller rows and wider columns (bugos_files_zoom); the columns that are open now follow at once."""
        if self.tekenaar.zoom == zoom:
            return
        self.tekenaar.zoom = zoom
        self.apply_column_width()
        for kolom in self.kolom_lijsten():
            kolom.doItemsLayout()
            kolom.viewport().update()
        self.relayout_columns(rows=True)

    def resizeEvent(self, e) -> None:  # noqa: N802
        bar = self.horizontalScrollBar()
        at_end = bar.value() >= bar.maximum()   # the deepest column was in sight: keep it there
        super().resizeEvent(e)
        if self.apply_column_width() or at_end:   # a narrower window: no column wider than the view
            self.relayout_columns()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        if self.apply_column_width():
            self.relayout_columns()

    def folder_at(self, point: QPoint) -> str:
        """The folder of the column at this place in the view. "": there is no column."""
        return next((k.rootIndex().data(PAD_ROL) or "" for k in self.open_columns() if isinstance(k, Column) and k.geometry().contains(point)), "")

    def open_columns(self) -> list[QAbstractItemView]:
        """The columns Qt shows now, from left to right (with the preview at the end). Not the ones Qt has closed
        (hidden, deleted later) or the preview when it is not in use."""
        columns = [k for k in self.viewport().children()
                   if isinstance(k, QAbstractItemView)
                   and not (k.isHidden() and k.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide))]
        return sorted(columns, key=lambda k: k.x())

    def relayout_columns(self, rows: bool = False) -> None:
        """Put the columns side by side again after their width changed. Qt's setColumnWidths() only resizes them:
        every column kept its old place, so a wider column ran under the next one (its names, its highlight and
        its arrows over the next column's icons). Then the horizontal scroll range follows, scrolled to the end
        so the deepest column stays in sight. rows (after a zoom: the rows got taller): every column shows its
        chosen row again. Once more when Qt's slide to a new column (see after_slide) is over."""
        self._place_columns()
        for kolom in self.open_columns() if rows else ():
            current = kolom.currentIndex()
            if current.isValid() and current.parent() == kolom.rootIndex():
                kolom.scrollTo(current)
        duration = self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration, None, self)
        if duration > 0:
            self.after_slide.start(duration + 60)

    def _place_columns(self) -> None:
        columns = self.open_columns()
        if not columns:
            return
        bar = self.horizontalScrollBar()
        x = -bar.value()   # QColumnView keeps the first column at minus the scroll position
        for kolom in columns:
            kolom.setGeometry(x, 0, kolom.width(), self.viewport().height())
            x += kolom.width()
        hidden = max(0, x + bar.value() - self.viewport().width())
        bar.setRange(0, hidden)
        bar.setPageStep(columns[0].width())
        bar.setValue(min(hidden, self._chosen_left(columns, bar.value())))

    def _chosen_left(self, columns: list[QAbstractItemView], offset: int) -> int:
        """Where the column of the chosen row starts, in scroll bar terms. When that column and the one after it do
        not both fit (a very narrow window, large letters with the preview), the chosen row's column stays in sight
        as a whole, like Qt's own scrollTo(): its left edge at the left of the view, the next one cut off."""
        parent = self.currentIndex().parent() if self.currentIndex().isValid() else None
        for kolom in columns:
            if parent is not None and kolom.minimumWidth() == kolom.maximumWidth() and kolom.rootIndex() == parent:
                return kolom.x() + offset
        return 1 << 30

    def icon_size(self) -> float:
        """The longest side of the biggest picture a row draws now, in points (for the size of thumbnails)."""
        return 20 * self.tekenaar.zoom

    def _ververs_kolommen(self) -> None:
        """A photo's thumbnail is ready: draw the columns again."""
        for kolom in self.findChildren(QAbstractItemView):
            kolom.viewport().update()

    def _voorbeeld(self, index: QModelIndex) -> None:
        pad = index.data(PAD_ROL)
        if pad:
            self.voorbeeld.toon(Path(pad), item_kind(index))


def kolom_uitleg() -> tuple[str, str]:
    """The tooltips of the two buttons."""
    return t("Tegels", "Tiles"), t("Kolommen: elke map naast de vorige", "Columns: every folder next to the last")
