"""Tabs in Files, like the File Explorer of Windows 11: Ctrl+T (or the + after the tabs), Ctrl+W, Ctrl+Tab, Ctrl+1 to 9, Ctrl+Shift+T
for the one that you closed last, a middle click on a folder.

There is one view and one model in a window. A tab is what that view has to show: the place, its own Back and Forward, what you searched
for, the filter, what was chosen and how far you had scrolled. The row of tabs is always there, also with one.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import bugos_ui
from bugos_base import start
from bugos_files_appdata import is_appdata
from bugos_files_drive import is_drive_level
from bugos_files_links import gone_text
from bugos_files_plekken import plekken, schijf_van, thuis
from bugos_files_programs import level_signs
from bugos_files_silent import ask, is_folder, silent
from bugos_titlebar import BarButton, TitleTabBar, draw_text
from bugos_ui import for_once, lijn_icoon, platte_tip, px, ring_zichtbaar, t
from PySide6.QtCore import QEvent, QItemSelectionModel, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QMenu, QSizePolicy, QWidget

TRASH, STORAGE = "::prullenbak", "::computer"     # (Navigeren.plek_nu)
CLOSED = 10      # tabs that Ctrl+Shift+T can bring back
MOST = 20        # tabs that one action opens
HOLD = 600       # ms that you hold files over a tab before it opens


@dataclass
class Tab:
    place: Path
    back: list[Path] = field(default_factory=list)
    forward: list[Path] = field(default_factory=list)
    search: str = ""
    group: str = ""
    chosen: list[Path] = field(default_factory=list)
    scroll: int = 0


class FilesTabBar(TitleTabBar):
    """The tabs above the files: all of the same width, with the icon of the place and an x of their own. The open one is a part of
    the folder under it, with an accent line on top."""

    X_GLYPH = 8
    X_BUTTON = 22
    TAB = 200        # the width of a tab; with many tabs they get narrower, down to MIN_TAB, and then they scroll
    MIN_TAB = 120
    ICON = 16

    def __init__(self) -> None:
        super().__init__(height=32, radius=8, spacing=0, close="active", close_alone=False)
        self.setObjectName("files_tabs")
        self.ink_inactive = "tekst2"
        self.icons: list[str] = []      # the line icon of each tab
        self.tabMoved.connect(lambda a, b: self.icons.insert(b, self.icons.pop(a)))
        self.setMovable(True)
        self.setAcceptDrops(True)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def tabInserted(self, i: int) -> None:  # noqa: N802
        self.icons.insert(i, "map")
        super().tabInserted(i)

    def tabRemoved(self, i: int) -> None:  # noqa: N802
        del self.icons[i]
        super().tabRemoved(i)

    def set_icon(self, i: int, name: str) -> None:
        if self.icons[i] != name:
            self.icons[i] = name
            self.update()

    def reserves_x(self, i: int) -> bool:
        return self.count() > 1

    def _knoppen(self) -> None:
        super()._knoppen()
        for i in range(self.count()):
            x = self.tabButton(i, self.ButtonPosition.RightSide)
            if x is not None:
                x.soft_on = "knop" if i == self.currentIndex() and bugos_ui.CONTRAST else None

    def tabSizeHint(self, i: int) -> QSize:  # noqa: N802
        return QSize(px(self.TAB), self.tab_h)

    def minimumTabSizeHint(self, i: int) -> QSize:  # noqa: N802
        return QSize(px(self.MIN_TAB), self.tab_h)

    def minimumSizeHint(self) -> QSize:  # noqa: N802  (many tabs scroll: they are never what makes the window wide)
        hint = super().minimumSizeHint()
        hint.setWidth(0)
        return hint

    def _paint_scroll_button(self, k) -> None:
        super()._paint_scroll_button(k)     # (it covers the tabs that go on under it, and the line under them)
        p = QPainter(k)
        p.fillRect(QRect(0, k.height() - 1, k.width(), 1), QColor(bugos_ui.K["rand_sterk"]))
        p.end()

    def icon_rect(self, i: int, rect: QRectF | None = None) -> QRectF:
        r = self.tile_rect(i, rect)
        return QRectF(r.x() + px(12), r.y() + (r.height() - px(self.ICON)) / 2, px(self.ICON), px(self.ICON))

    def label_rect(self, i: int, rect: QRectF | None = None) -> QRectF:
        r = self.tile_rect(i, rect)
        left = self.icon_rect(i, rect).right() + px(8)
        right = self.close_rect(QRectF(self.tabRect(i)) if rect is None else rect).x() - px(4) if self.reserves_x(i) else r.right() - px(12)
        return QRectF(left, r.y(), max(0.0, right - left), r.height())

    def close_rect(self, rect: QRectF) -> QRectF:
        k = px(self.X_BUTTON)
        return QRectF(round(rect.right() - px(6) - k), round(rect.center().y() - k / 2), k, k)

    def paint_tab(self, p, opt) -> None:
        i = opt.tabIndex if opt.tabIndex >= 0 else self.currentIndex()
        open_ = i == self.currentIndex()
        k, r = bugos_ui.row_colors(open_), self.tile_rect(i, QRectF(opt.rect))
        p.save()
        p.setRenderHint(p.RenderHint.Antialiasing)
        shape = QPainterPath()      # round at the top; the bottom goes on into the folder
        shape.addRoundedRect(r.adjusted(0.5, 0.5, -0.5, 2 * self.radius), self.radius, self.radius)
        p.setClipRect(r)
        if open_:
            p.setPen(QPen(QColor(bugos_ui.K["rand_sterk"]), 1))
            p.setBrush(QColor(k["knop" if bugos_ui.CONTRAST else "achter"]))
            p.drawPath(shape)
            if not bugos_ui.CONTRAST:
                p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
                p.fillRect(QRectF(r.x(), r.y(), r.width(), px(3)), QColor(k["accent"]))
                p.setClipRect(r)
        elif i == self._onder:
            p.fillPath(shape, QColor(k["knop_hover"]))
            p.fillRect(QRectF(r.x(), r.bottom() - 1, r.width(), 1), QColor(k["rand_sterk"]))
        elif i > 0 and i - 1 not in (self.currentIndex(), self._onder):
            p.fillRect(QRectF(r.x(), r.y() + px(8), 1, r.height() - 2 * px(8)), QColor(k["rand_sterk"]))
        if open_ and ring_zichtbaar(self):
            bugos_ui.paint_ring(p, r.adjusted(px(3), px(5), -px(3), -px(2)), self.radius - px(2), QColor(k["accent"]))
        ink = "tekst" if open_ else self.ink_inactive
        lijn_icoon(self.icons[i], QColor(k[ink]), self.ICON, gekozen=None).paint(p, self.icon_rect(i, QRectF(opt.rect)).toRect())
        draw_text(p, self.label_rect(i, QRectF(opt.rect)), self.tabText(i), QColor(k[ink]), 600 if open_ else 400)
        p.restore()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        i = self.tile_at(e.position().toPoint())
        if e.button() == Qt.MouseButton.MiddleButton and i >= 0:
            self.tabCloseRequested.emit(i)
            return
        super().mouseReleaseEvent(e)


class FilesTabRow(QWidget):
    """The strip with the tabs and the + after them, as wide as the folder under it."""

    def __init__(self, bar: FilesTabBar, new_tab: Callable[[], None]) -> None:
        super().__init__()
        self.setFixedHeight(bar.tab_h + px(6))
        self.new = BarButton("plus", t("Nieuw tabblad (Ctrl+T)", "New tab (Ctrl+T)"), "tab")
        self.new.setObjectName("new_tab")
        self.new.rest_ink = "tekst"
        self.new.clicked.connect(lambda _c=False: new_tab())
        self.bar = bar
        lay = QHBoxLayout(self)
        lay.setContentsMargins(px(12), 0, px(12), 0)
        lay.setSpacing(px(6))
        lay.addWidget(bar, 0, Qt.AlignmentFlag.AlignBottom)
        self.new.setFixedHeight(bar.tab_h)
        lay.addWidget(self.new, 0, Qt.AlignmentFlag.AlignBottom)
        lay.addStretch(1)

    def paintEvent(self, _e) -> None:  # noqa: N802
        self.bar.under = "achter" if bugos_ui.CONTRAST else "vlak_hover" if bugos_ui.DONKER else "knop"
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(bugos_ui.K[self.bar.under]))
        p.fillRect(QRect(0, self.height() - 1, self.width(), 1), QColor(bugos_ui.K["rand_sterk"]))


class Tabs:
    """The part of the window that has the tabs."""

    # ------------------------------------------------------------------------------------------------- building
    def tabs_setup(self) -> QWidget:
        self.open_tabs: list[Tab] = [Tab(self.huidig)]
        self.closed_tabs: list[tuple[int, Tab]] = []
        self._shown: Tab | None = self.open_tabs[0]
        self._changing = False      # the window goes to another tab: what it shows is not of that one yet
        self._waits_for: Path | None = None     # the place of this tab is on a drive that did not answer yet
        self.tab_bar = FilesTabBar()
        self.tab_bar.addTab("")
        self.tab_bar.currentChanged.connect(self._tab_chosen)
        self.tab_bar.tabMoved.connect(lambda a, b: self.open_tabs.insert(b, self.open_tabs.pop(a)))
        self.tab_bar.tabCloseRequested.connect(self.close_tab)
        self.tab_bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tab_bar.customContextMenuRequested.connect(self._tab_menu)
        self.tab_bar.installEventFilter(self)
        self._tab_hold = QTimer(self, singleShot=True, interval=HOLD)
        self._tab_hold.timeout.connect(self._held)
        self._held_tab: Tab | None = None
        self.tab_row = FilesTabRow(self.tab_bar, self.new_tab)
        self.new_tab_button = self.tab_row.new
        for keys, action in (("Ctrl+T", self.new_tab), ("Ctrl+W", self.close_tab), ("Ctrl+F4", self.close_tab),
                             ("Ctrl+Shift+T", self.reopen_tab),
                             ("Ctrl+Tab", lambda: self.step_tab(1)), ("Ctrl+PgDown", lambda: self.step_tab(1)),
                             ("Ctrl+Shift+Tab", lambda: self.step_tab(-1)), ("Ctrl+PgUp", lambda: self.step_tab(-1)),
                             *((f"Ctrl+{n}", lambda n=n: self.number_tab(n)) for n in range(1, 10))):
            QShortcut(QKeySequence(keys), self).activated.connect(lambda f=action: f())
        return self.tab_row

    def tab_follows(self) -> None:
        """Another place is open: the name of the tab."""
        i = self.tab_bar.currentIndex()
        if self._changing or not 0 <= i < len(self.open_tabs):
            return
        self.open_tabs[i].place = self.plek_nu()
        self._name_tab(i)

    def _name_tab(self, i: int) -> None:
        place = self.open_tabs[i].place
        name = self.place_title(place)
        if self.tab_bar.tabText(i) != name:
            self.tab_bar.setTabText(i, name)
        self.tab_bar.set_icon(i, self.place_icon(place))
        self.tab_bar.setTabToolTip(i, "" if self._is_level(place) else platte_tip(str(place)))

    def place_icon(self, place: Path) -> str:
        """The line icon of this place: the one that it has in the sidebar."""
        fixed = {TRASH: "prullenbak", STORAGE: "taart", **level_signs(), **{str(p): icon for _k, _n, icon, p in plekken()}}
        if str(place) in fixed:
            return fixed[str(place)]
        if is_drive_level(place):
            return "systeemschijf"
        drive = schijf_van(place, self.lijst_schijven)
        return drive.icoon if drive is not None and Path(drive.wortel) == place else "map"

    @staticmethod
    def _is_level(place: Path) -> bool:
        """Trash, Storage, System drive, ...: no folder on disk."""
        return str(place) in (TRASH, STORAGE) or is_drive_level(place) or is_appdata(place)

    # ------------------------------------------------------------------------------------------ from tab to tab
    def _remember(self) -> None:
        """What the window shows now goes into its tab."""
        tab = self._shown
        if tab is None:
            return
        tab.place = self._waits_for if self._waits_for and self.plek_nu() == thuis() else self.plek_nu()
        tab.back, tab.forward = self.terug_lijst, self.vooruit_lijst
        tab.search, tab.group = self.zoek.text(), self.kinds.group
        tab.chosen = self.gekozen()
        tab.scroll = self.weergave().verticalScrollBar().value()

    def _tab_chosen(self, i: int) -> None:
        if not 0 <= i < len(self.open_tabs) or self.open_tabs[i] is self._shown:
            return
        self._remember()
        self._show(self.open_tabs[i])

    def _show(self, tab: Tab) -> None:
        in_the_tabs = self.tab_bar.hasFocus()     # (the arrow keys go along the tabs)
        self._changing = True
        try:
            self._go_to(tab)
        finally:
            self._changing = False
        self.tab_follows()
        if not in_the_tabs:
            self.weergave().setFocus()

    def _go_to(self, tab: Tab) -> None:
        self._shown, self._waits_for = tab, None
        self.stop_waiting()
        self.cancel_path_edit()
        self.zoek.blockSignals(True)
        self.zoek.clear()
        self.zoek.blockSignals(False)
        self.sorteer.zet_zoek("")
        self.kinds.choose("")
        place, gone, chosen, scroll, search, group = tab.place, None, tab.chosen, tab.scroll, tab.search, tab.group
        self.terug_lijst, self.vooruit_lijst = tab.back, tab.forward
        if not self._is_level(place):
            if silent([place]):     # (Home until that drive answers, like a window that starts there)
                self.ga_naar(thuis(), geschiedenis=False)
                self._waits_for = place
            while isinstance(ask(place), (FileNotFoundError, NotADirectoryError)) and place != place.parent:
                gone, place = gone or place, place.parent
        self._spring(place)
        if self.plek_nu() != place and self._waits_for is None:     # (you may not look in there any more)
            self.ga_naar(thuis(), geschiedenis=False)
        if gone is not None:
            self.melding.toon(gone_text(gone))
        elif self.in_folder and self.plek_nu() == place:
            if group:
                self.kinds.choose(group)
            if search:
                self.zoek.setText(search)
        if self.plek_nu() == place:
            QTimer.singleShot(0, self, lambda: self._as_it_was(tab, chosen, scroll))

    def _as_it_was(self, tab: Tab, chosen: list[Path], scroll: int) -> None:
        """What was chosen in this tab, and how far you had scrolled. (Qt still has the rows of a folder that it read.)"""
        if self._shown is not tab:
            return
        view = self.weergave()
        if self.in_folder and chosen:
            rows = [self.sorteer.mapFromSource(self.model.index(str(p))) for p in chosen
                    if p.parent == self.huidig or view is self.kolommen]
            rows = [r for r in rows if r.isValid()]
            flags = QItemSelectionModel.SelectionFlag.Select
            if view is self.details:
                flags |= QItemSelectionModel.SelectionFlag.Rows
            if rows:
                view.setCurrentIndex(rows[0])
            for row in rows[1:]:
                view.selectionModel().select(row, flags)
        view.verticalScrollBar().setValue(scroll)

    # --------------------------------------------------------------------------------------- opening and closing
    def new_tab(self, place: Path | None = None, show: bool = True) -> None:
        """A tab after the open one. Without a place: Home, like Windows. show=False: you stay where you are."""
        i = self.tab_bar.currentIndex() + 1
        if not show:     # (after those that you opened the same way)
            i = max(i, min(self._next, self.tab_bar.count()) if self._next_of is self._shown else 0)
            self._next, self._next_of = i + 1, self._shown
        self._put_tab(i, Tab(place or thuis()))
        if show:
            self.tab_bar.setCurrentIndex(i)

    _next, _next_of = 0, None

    def _put_tab(self, i: int, tab: Tab) -> None:
        self.open_tabs.insert(i, tab)
        self.tab_bar.insertTab(i, " ")
        self._name_tab(i)

    def open_in_tabs(self, places: list[Path]) -> None:
        for place in places[:MOST]:
            self.new_tab(place, show=False)

    def open_in_windows(self, places: list[Path]) -> None:
        for place in places[:MOST]:
            if not start("bugos-files", str(place)):
                self.melding.toon(t("Een nieuw venster openen lukte niet.", "Could not open a new window."), "fout")
                return

    def close_tab(self, i: int | None = None) -> None:
        """The last one closes the window."""
        i = self.tab_bar.currentIndex() if i is None else i
        if len(self.open_tabs) < 2:
            self.close()
            return
        tab = self.open_tabs[i]
        if tab is self._shown:
            self._remember()
            self._shown = None
        self.closed_tabs = [*self.closed_tabs, (i, tab)][-CLOSED:]
        del self.open_tabs[i]
        self.tab_bar.blockSignals(True)     # (it says that another one is open before that one has its number)
        self.tab_bar.removeTab(i)
        self.tab_bar.blockSignals(False)
        self.tab_bar._gekozen(self.tab_bar.currentIndex())
        if self._shown is None:
            self._show(self.open_tabs[self.tab_bar.currentIndex()])

    def close_other_tabs(self, i: int) -> None:
        keep = self.open_tabs[i]
        self.tab_bar.setCurrentIndex(i)
        for tab in [x for x in self.open_tabs if x is not keep]:
            self.close_tab(self.open_tabs.index(tab))

    def reopen_tab(self) -> None:
        if self.closed_tabs:
            i, tab = self.closed_tabs.pop()
            i = min(i, len(self.open_tabs))
            self._put_tab(i, tab)
            self.tab_bar.setCurrentIndex(i)

    def duplicate_tab(self, i: int) -> None:
        self._remember()
        tab = self.open_tabs[i]
        self._put_tab(i + 1, Tab(tab.place, list(tab.back), list(tab.forward), tab.search, tab.group))
        self.tab_bar.setCurrentIndex(i + 1)

    def step_tab(self, step: int) -> None:
        self.tab_bar.setCurrentIndex((self.tab_bar.currentIndex() + step) % len(self.open_tabs))

    def number_tab(self, n: int) -> None:
        """Ctrl+1 to 8, and Ctrl+9 for the last one."""
        i = len(self.open_tabs) - 1 if n == 9 else n - 1
        if i < len(self.open_tabs):
            self.tab_bar.setCurrentIndex(i)

    # -------------------------------------------------------------------------------------------------- menus
    def _tab_menu(self, spot: QPoint) -> None:
        i = self.tab_bar.tabAt(spot)
        if i >= 0:
            self.tab_menu(i).exec(self.tab_bar.mapToGlobal(spot))

    def tab_menu(self, i: int) -> QMenu:
        m = for_once(QMenu(self))

        def action(icon: str, name: str, do: Callable[[], None], keys: str = "") -> None:
            a = m.addAction(lijn_icoon(icon, "tekst", 18, gekozen=None), name)
            a.triggered.connect(lambda _c=False: do())
            if keys:
                a.setShortcut(QKeySequence(keys))
                a.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)     # (the window has these keys itself)

        action("plus", t("Nieuw tabblad", "New tab"), self.new_tab, "Ctrl+T")
        action("kopieer", t("Tabblad dupliceren", "Duplicate tab"), lambda: self.duplicate_tab(i))
        if self.closed_tabs:
            action("ongedaan", t("Gesloten tabblad openen", "Reopen closed tab"), self.reopen_tab, "Ctrl+Shift+T")
        m.addSeparator()
        action("kruis", t("Tabblad sluiten", "Close tab"), lambda: self.close_tab(i), "Ctrl+W")
        action("kruis", t("Andere tabbladen sluiten", "Close other tabs"), lambda: self.close_other_tabs(i))
        return m

    def tab_actions(self, action: Callable, places: list[Path]) -> None:
        """'Open in new tab' and 'Open in new window' in the menu of folders."""
        if places:
            action("plus", t("Openen in nieuw tabblad", "Open in new tab"), lambda: self.open_in_tabs(places))
            action("openen", t("Openen in nieuw venster", "Open in new window"), lambda: self.open_in_windows(places))

    # ------------------------------------------------------------------------------- files that you hold over a tab
    def drag_over_tabs(self, e) -> bool:
        """Hold files over a tab and it opens; drop them on it and they go into its folder."""
        if e.type() == QEvent.Type.DragLeave:
            self._tab_hold.stop()
            self.tab_bar._zet_onder(-1)
            return True
        info = self.dragged_sources(e)
        if info is None:
            e.ignore()
            return True
        if e.type() == QEvent.Type.DragEnter:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
            return True
        i = self.tab_bar.tile_at(e.position().toPoint())
        tab = self.open_tabs[i] if i >= 0 else None
        if e.type() == QEvent.Type.Drop or tab is None:
            self._tab_hold.stop()
        elif tab is not self._held_tab or not self._tab_hold.isActive():
            self._held_tab = tab
            self._tab_hold.start()
        folder = tab.place if tab is not None and not self._is_level(tab.place) and is_folder(tab.place) else None
        return self.drop_on(e, *info, folder, lambda on: self.tab_bar._zet_onder(i if on else -1))

    def _held(self) -> None:
        if self._held_tab in self.open_tabs:
            self.tab_bar.setCurrentIndex(self.open_tabs.index(self._held_tab))

    # --------------------------------------------------------------------------------------- asked by another program
    def tab_with(self, folder: str) -> int:
        """The tab that shows this folder, the open one first; -1: none."""
        there = ask(folder)

        def same(place: Path) -> bool:
            if self._is_level(place):
                return False
            if os.path.normpath(place) == os.path.normpath(folder):
                return True
            here = ask(place)
            return isinstance(here, os.stat_result) and isinstance(there, os.stat_result) and os.path.samestat(here, there)

        now = self.tab_bar.currentIndex()
        if self.in_folder and same(self.here):     # (the column that you are in)
            return now
        order = [now, *(i for i in range(len(self.open_tabs)) if i != now)]
        return next((i for i in order if same(self.open_tabs[i].place)), -1)

    def open_result(self, folder: Path, source: str, way: str, busy: bool) -> str:
        """Archives extracted something into this folder, or made an archive in it. source: the folder where you started; "": any window
        will do. busy: a question of this window is open. "": not in this window; "here": the folder is open now; "later": you went on
        with something else, so it waits in a tab and the window says so."""
        i = self.tab_with(source) if source else -1
        if source and i < 0 or not source and busy:
            return ""
        if source and (busy or i != self.tab_bar.currentIndex()):
            there = self.tab_with(str(folder))
            if there < 0:
                self.new_tab(folder, show=False)
                there = self._next - 1
            tab = self.open_tabs[there]
            self.melding.toon(t("'{name}' is klaar.", "'{name}' is ready.").format(name=folder.name), "goed", t("Openen", "Open"),
                              lambda: tab in self.open_tabs and self.tab_bar.setCurrentIndex(self.open_tabs.index(tab)))
            return "later"
        if self.tab_with(str(folder)) == self.tab_bar.currentIndex():
            return "here"     # (it is in the folder that you see)
        if source and way == "window":
            self.ga_naar(folder)
        else:
            self.new_tab(folder)
        return "here"
