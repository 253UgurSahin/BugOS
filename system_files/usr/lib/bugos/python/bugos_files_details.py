"""The list view of Files, like the details view of the Windows Explorer: one row per file or folder, with its name,
when it was last changed, its type and its size. A click on a column heading sorts on that column; a second click on
the same heading turns the order around. Folders always stay in front, like in Windows.

The third option next to the tiles and the columns (the buttons at the top right of the window). It shows the same
model as the tiles (the Sorteerder over a QFileSystemModel, in bugos_files_tegels), so searching and every action
(open, copy, rename, delete, drag and drop, the right-click menu) go through the window's own code via gekozen() and
weergave() in bugos_files_venster. The Sorteerder gives the texts of the other columns (Date modified, Type, Size)."""

from __future__ import annotations

from pathlib import Path

from bugos_files_plekken import AFBEELDING, PAD_ROL, plek_namen, toon_naam
from bugos_files_kolommen import teken_blaadje
from bugos_files_drive import system_locked
from bugos_files_links import FILE, folder_look, item_kind
from bugos_files_tegels import FileList, Voorbeelden, is_drop_target, paint_drop_target, paint_mark, teken_map, teken_slot
from bugos_ui import K, paint_item_ring, px, row_colors, schaal_css, t
from PySide6.QtCore import QModelIndex, QRectF, QSize, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QTreeView

# QFileSystemModel's columns (logical), and the order Windows shows them in: Name, Date modified, Type, Size.
NAAM, GROOTTE, SOORT, DATUM = 0, 1, 2, 3
VOLGORDE = (NAAM, DATUM, SOORT, GROOTTE)
# Which column sorts on which key of the Sorteerder ('Sort by' in the right-click menu uses the same keys).
SLEUTELS = {NAAM: "naam", DATUM: "datum", SOORT: "soort", GROOTTE: "grootte"}


def stijl() -> str:
    """One calm surface like the tiles; the column headings small and grey, with a thin line under them."""
    return schaal_css(f"""
QTreeView#details {{ background: transparent; border: none; outline: 0; }}
QTreeView#details::item {{ background: transparent; border: none; }}
QTreeView#details QHeaderView {{ background: transparent; border: none; }}
QTreeView#details QHeaderView::section {{ background: transparent; border: none; border-bottom: 1px solid {K['rand']};
    border-right: 1px solid {K['rand']}; padding: 4px 10px; color: {K['tekst2']}; font-size: 12px; }}
QTreeView#details QHeaderView::section:last {{ border-right: none; }}
QTreeView#details QHeaderView::section:hover {{ background: {K['knop']}; color: {K['tekst']}; }}
""")


class DetailTekenaar(QStyledItemDelegate):
    """One cell of a row. The whole row gets one rounded surface when it is chosen (the same calm grey as a chosen
    tile) or under the mouse: the first and last column on screen round off its ends. The name column has a small
    folder, paper or photo in front of the name; the other columns are grey text."""

    HOOGTE = 32

    def __init__(self, view: QTreeView, voorbeelden: Voorbeelden) -> None:
        super().__init__(view)
        self.view = view
        self.voorbeelden = voorbeelden
        self.namen = plek_namen()   # 'Pictures' is called 'Afbeeldingen' here too, like in the sidebar
        self.zoom = 1.0   # bugos_files_zoom: taller rows with a bigger icon (the text keeps its size)

    def sizeHint(self, _optie, _index) -> QSize:  # noqa: N802
        return QSize(px(80), px(self.HOOGTE * self.zoom))

    def icoon_maat(self) -> QSizeF:
        """The icon in front of the name: 20 x 18 at the normal size, growing with the zoom."""
        return QSizeF(20 * self.zoom, 18 * self.zoom)

    def paint(self, p: QPainter, optie, index: QModelIndex) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        cel = QRectF(optie.rect)
        kop = self.view.header()
        plek = kop.visualIndex(index.column())
        zichtbaar = [kop.visualIndex(k) for k in range(kop.count()) if not kop.isSectionHidden(k)]
        eerste, laatste = plek == min(zichtbaar, default=0), plek == max(zichtbaar, default=0)
        gekozen = bool(optie.state & QStyle.StateFlag.State_Selected)
        boven = bool(optie.state & QStyle.StateFlag.State_MouseOver)
        drop = is_drop_target(optie, index.siblingAtColumn(0).data(PAD_ROL) or "")   # the folder that receives a drag
        k = row_colors(gekozen and not drop)
        if gekozen or boven or drop:
            r = cel.adjusted(2 if eerste else -12, 1, -2 if laatste else 12, -1)
            p.setClipRect(cel)
            if drop:
                paint_drop_target(p, r, 8)
            else:
                vak = QPainterPath()
                vak.addRoundedRect(r, 8, 8)
                p.fillPath(vak, QColor(k["knop_hover"] if gekozen else K["knop"]))
            p.setClipping(False)
        f = QFont(optie.font)
        f.setPixelSize(px(13))
        p.setFont(f)
        fm = QFontMetrics(f)
        pad = index.data(PAD_ROL) or ""
        if index.column() == NAAM:
            kind = item_kind(index)
            is_map = folder_look(kind)
            z = self.zoom
            im = self.icoon_maat()
            icoon = QRectF(cel.left() + 12, cel.center().y() - im.height() / 2, im.width(), im.height())
            if is_map:
                folder = QRectF(icoon.left(), icoon.top() + 1.5 * z, im.width(), 15.5 * z)
                teken_map(p, folder, k=k)
                if system_locked(pad):
                    teken_slot(p, folder)
                paint_mark(p, folder, kind)
            else:
                # Photos always; zoomed in, also the first page of a PDF or a frame of a video, like Windows.
                ext = Path(pad).suffix.lower()
                voorbeeld = self.voorbeelden.pixmap(pad) if kind == FILE and \
                    (ext in AFBEELDING or (z >= 1.5 and self.voorbeelden.heeft_voorbeeld(pad))) else None
                if voorbeeld is not None and not voorbeeld.isNull():
                    maat = QSizeF(voorbeeld.size()).scaled(im, Qt.AspectRatioMode.KeepAspectRatio)
                    doel = QRectF(0, 0, maat.width(), maat.height())
                    doel.moveCenter(icoon.center())
                    rond = QPainterPath()
                    rond.addRoundedRect(doel, 3 * min(z, 2), 3 * min(z, 2))
                    p.setClipPath(rond)
                    p.drawPixmap(doel, voorbeeld, QRectF(voorbeeld.rect()))
                    p.setClipping(False)
                else:
                    papier = QRectF(0, 0, 14 * z, 18 * z)
                    papier.moveCenter(icoon.center())
                    teken_blaadje(p, papier, ext.lstrip("."))
                    paint_mark(p, papier, kind)
            naam = self.namen.get(pad) if is_map else None
            naam = naam or toon_naam(index.data(Qt.ItemDataRole.DisplayRole) or Path(pad).name, is_map)
            tekst_r = QRectF(icoon.right() + 10, cel.top(), cel.right() - icoon.right() - 18, cel.height())
            p.setPen(QColor(k["tekst"]))
            p.drawText(tekst_r, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       fm.elidedText(naam, Qt.TextElideMode.ElideMiddle, int(tekst_r.width())))
        else:
            tekst = index.data(Qt.ItemDataRole.DisplayRole) or ""
            rechts = index.column() == GROOTTE
            tekst_r = cel.adjusted(10, 0, -12 if rechts else -8, 0)
            p.setPen(QColor(k["tekst2"]))
            p.drawText(tekst_r, Qt.AlignmentFlag.AlignVCenter |
                       (Qt.AlignmentFlag.AlignRight if rechts else Qt.AlignmentFlag.AlignLeft),
                       fm.elidedText(str(tekst), Qt.TextElideMode.ElideRight, int(tekst_r.width())))
        p.restore()


class Details(FileList, QTreeView):
    """The list view. sorteer_gevraagd: a click on a column heading, with the Sorteerder key of that column.
    menu_gevraagd is not needed: the window follows this view's viewport with RechtsKlik, like the tiles."""

    sorteer_gevraagd = Signal(str)

    def startDrag(self, supported) -> None:  # noqa: N802
        # One icon and the number of items, not a picture of every selected row (bugos_files_drag).
        from bugos_files_drag import start_drag
        start_drag(self, supported)

    def __init__(self, voorbeelden: Voorbeelden | None = None) -> None:
        super().__init__()
        self.setObjectName("details")
        self.setAccessibleName(t("Bestanden en mappen", "Files and folders"))
        self.setStyleSheet(stijl())
        self.voorbeelden = voorbeelden or Voorbeelden()
        self.setItemDelegate(DetailTekenaar(self, self.voorbeelden))
        self.voorbeelden.bijgewerkt.connect(self.viewport().update)
        self.setRootIsDecorated(False)
        self.setItemsExpandable(False)
        self.setExpandsOnDoubleClick(False)
        self.setUniformRowHeights(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.viewport().setAcceptDrops(True)   # the window catches the drop itself (see its eventFilter)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setSortingEnabled(False)   # the Sorteerder sorts (folders in front): the headings only ask for it
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.onder = 0   # room at the bottom for the floating bar with buttons (see updateGeometries)
        kop = self.header()
        kop.setSectionsClickable(True)
        kop.setSectionsMovable(False)
        kop.setHighlightSections(False)
        kop.setSortIndicatorShown(True)
        kop.setStretchLastSection(False)
        kop.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        kop.sectionClicked.connect(self._kop_geklikt)
        kop.sectionResized.connect(lambda section, _old, _new: section != NAAM and self.fit_name_column())

    def thema_veranderd(self) -> None:
        self.setStyleSheet(stijl())   # (a new one: the headings and the lines between the columns; the rows draw themselves with K)

    def drawRow(self, p: QPainter, option, index: QModelIndex) -> None:  # noqa: N802
        """The ring of the keyboard is around the whole row. (Qt's own for that, setAllColumnsShowFocus, is always there: also after a click,
        and around the first row when nothing is chosen.)"""
        super().drawRow(p, option, index)
        if not self.hasFocus() or index.siblingAtColumn(NAAM) != self.currentIndex().siblingAtColumn(NAAM):
            return
        here = QStyleOptionViewItem(option)
        here.state |= QStyle.StateFlag.State_HasFocus
        kop = self.header()
        left = min((kop.sectionViewportPosition(k) for k in range(kop.count()) if not kop.isSectionHidden(k)), default=0)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_item_ring(p, here, QRectF(left + 2, option.rect.top() + 1, kop.length() - 4, option.rect.height() - 2), 8,
                        chosen=self.selectionModel().isRowSelected(index.row(), index.parent()))
        p.restore()

    def currentChanged(self, current: QModelIndex, previous: QModelIndex) -> None:  # noqa: N802
        super().currentChanged(current, previous)
        for index in (current, previous):      # the ring is around the whole row, and Qt paints one cell again
            at = self.visualRect(index)
            self.viewport().update(0, at.top(), self.viewport().width(), at.height())

    def setModel(self, model) -> None:  # noqa: N802
        super().setModel(model)
        kop = self.header()
        # Windows' order: Name, Date modified, Type, Size. The name gets what is left; the others a fixed start
        # width that you can still drag wider.
        for plek, kolom in enumerate(VOLGORDE):
            nu = kop.visualIndex(kolom)
            if nu != plek and nu >= 0:
                kop.moveSection(nu, plek)
        kop.setSectionResizeMode(NAAM, QHeaderView.ResizeMode.Stretch)
        for kolom, breed in ((DATUM, 150), (SOORT, 170), (GROOTTE, 96)):
            kop.setSectionResizeMode(kolom, QHeaderView.ResizeMode.Interactive)
            kop.resizeSection(kolom, px(breed))
        kop.setMinimumSectionSize(px(60))
        self.toon_sortering("naam", False)
        self.fit_name_column()

    def zet_zoom(self, zoom: float) -> None:
        """Taller or lower rows (bugos_files_zoom). The rows all have one height (uniformRowHeights): Qt measures it
        again when the items are laid out again."""
        tekenaar = self.itemDelegate()
        if tekenaar.zoom == zoom:
            return
        tekenaar.zoom = zoom
        self.doItemsLayout()
        self.fit_name_column()
        self.viewport().update()

    def name_min_width(self) -> int:
        """The narrowest the Name column may be: its icon (growing with the zoom) and a readable bit of the name."""
        return round(12 + self.itemDelegate().icoon_maat().width() + 10 + px(90) + 18)

    def fit_name_column(self) -> None:
        """The Name column takes what the other columns leave, but never less than name_min_width(): in a narrow
        window (large letters, zoomed in) it was squeezed to the smallest column, and the big icon left no room for
        the name. Then it keeps its width and the list scrolls sideways, like the Windows Explorer."""
        kop = self.header()
        if kop.count() <= NAAM:
            return
        others = sum(kop.sectionSize(k) for k in range(kop.count()) if k != NAAM and not kop.isSectionHidden(k))
        needed = self.name_min_width()
        if self.viewport().width() - others >= needed:
            if kop.sectionResizeMode(NAAM) != QHeaderView.ResizeMode.Stretch:
                kop.setSectionResizeMode(NAAM, QHeaderView.ResizeMode.Stretch)
            return
        width = kop.sectionSize(NAAM)
        if kop.sectionResizeMode(NAAM) != QHeaderView.ResizeMode.Interactive:
            kop.setSectionResizeMode(NAAM, QHeaderView.ResizeMode.Interactive)
            width = 0   # it was stretched to what was left: too little
        if width < needed:
            kop.resizeSection(NAAM, needed)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.fit_name_column()

    def icon_size(self) -> float:
        """The longest side of the biggest picture this view draws now, in points (for the size of thumbnails)."""
        maat = self.itemDelegate().icoon_maat()
        return max(maat.width(), maat.height())

    def _kop_geklikt(self, kolom: int) -> None:
        sleutel = SLEUTELS.get(kolom)
        if sleutel:
            self.sorteer_gevraagd.emit(sleutel)

    def toon_sortering(self, sleutel: str, omgekeerd: bool) -> None:
        """The little arrow in the heading of the column the files are sorted on. Name and Type start A to Z; Date
        modified and Size start with the newest and the biggest (like the Sorteerder), so their arrow points down."""
        kolom = next((k for k, s in SLEUTELS.items() if s == sleutel), NAAM)
        oplopend = sleutel in ("naam", "soort")
        if omgekeerd:
            oplopend = not oplopend
        self.header().setSortIndicator(kolom, Qt.SortOrder.AscendingOrder if oplopend
                                       else Qt.SortOrder.DescendingOrder)

    def zet_onder(self, onder: int) -> None:
        """Room at the bottom for the floating bar of buttons, so that it never covers the last row."""
        if onder != self.onder:
            self.onder = onder
            self.updateGeometries()

    def updateGeometries(self) -> None:  # noqa: N802
        # QTreeView puts its heading in the top margin here; keep that and add the room at the bottom.
        super().updateGeometries()
        onder = getattr(self, "onder", 0)   # (Qt already calls this while the view is being made)
        marges = self.viewportMargins()
        if marges.bottom() != onder:
            self.setViewportMargins(marges.left(), marges.top(), marges.right(), onder)


def details_uitleg() -> str:
    """The tooltip of the button for this view."""
    return t("Lijst: naam, datum, soort en grootte", "List: name, date, type and size")
