"""Files: the buttons at the right of the folder's name: New, Sort and more. Only what you can use now is there.

  - Nothing chosen: New, Sort and "...", with Paste before them when there is something to paste.
  - Something chosen: Rename, Cut, Copy, Delete and "...". What does not belong is not shown, instead of grey.
  - The buttons stand at the right, so "..." never moves. In a window that is too narrow the words go, then the buttons at the end: those are in
    the "more" menu then.

Every action is the same one as in the menu under the right mouse button (bugos_files_bewerken)."""

from __future__ import annotations

from collections.abc import Callable

from bugos_files_plekken import extensions_shown, keep_extensions, read_extensions
from bugos_files_silent import is_file
from bugos_uitpakken import is_archief
from bugos_ui import K, for_once, lijn_icoon, platte_tip, px, ring_around, schaal_css, t
from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QAction, QActionGroup, QIcon, QKeySequence, QPainter
from PySide6.QtWidgets import QHBoxLayout, QMenu, QPushButton, QSizePolicy, QWidget

ICON = 18
ARROW = 14


def style() -> str:
    return schaal_css(f"""
QPushButton#command {{ background: transparent; border: none; border-radius: 8px; padding: 0 9px; color: {K['tekst']}; font-size: 13px;
    font-weight: 500; }}
QPushButton#command[opens="true"] {{ padding-right: 25px; }}
QPushButton#command:hover {{ background: {K['knop']}; }}
QPushButton#command:pressed {{ background: {K['knop_hover']}; }}
QPushButton#command:disabled {{ color: {K['text_off']}; background: transparent; }}
""")


class CommandButton(QPushButton):
    """opens: a button with a menu, and an arrow that says so."""

    def __init__(self, icon: str, words: str, keys: str = "", opens: bool = False) -> None:
        super().__init__(words)
        self.words, self.opens = words, opens
        self.wanted = True      # does it belong here now? (the bar hides it when there is no room)
        self.setObjectName("command")
        self.setProperty("opens", "true" if opens else "false")
        self.setIcon(lijn_icoon(icon, "tekst", ICON, gekozen="tekst", row_button=True))
        self.setIconSize(QSize(ICON, ICON))
        self.setFixedHeight(px(32))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(words)
        self.keys = keys
        self.setToolTip(platte_tip(self.tip()))
        ring_around(self, 8)

    def tip(self) -> str:
        return f"{self.words} ({self.keys})" if self.keys else self.words

    def show_words(self, on: bool) -> None:
        text = self.words if on else ""
        if self.text() != text:
            self.setText(text)

    def paintEvent(self, e) -> None:  # noqa: N802
        super().paintEvent(e)
        if self.opens:
            p, side = QPainter(self), px(ARROW)
            at = QRect(self.width() - side - px(7), (self.height() - side) // 2, side, side)
            lijn_icoon("onder", "tekst2", ARROW, gekozen=None).paint(p, at, mode=self.icon_mode())
            p.end()

    def icon_mode(self):
        return QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled


class CommandBar(QWidget):
    """The buttons, for the keyboard one place: Tab goes to the bar and on, the arrows go from button to button."""

    # When there is no room: these are only an icon first; in the end the last ones go (then they are in "more").
    PLAIN = ("cut", "copy", "paste", "rename", "delete")
    LAST = ("extract", "sort", "delete", "rename", "paste", "copy", "cut")

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("commands")
        self.setAccessibleName(t("Opdrachten", "Commands"))
        # Its width is what the name of the folder leaves, whatever is in it (else showing a button changes the room, while fit() is busy).
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.buttons: dict[str, CommandButton] = {}
        self._fitted: tuple = ()
        self._busy = False
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(px(2))
        self._lay.addStretch(1)     # (the buttons stand at the right)
        self.setStyleSheet(style())

    def add(self, key: str, icon: str, words: str, do: Callable[[], None], keys: str = "", opens: bool = False) -> CommandButton:
        b = CommandButton(icon, words, keys, opens)
        b.clicked.connect(lambda _on=False: do())
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus if self.buttons else Qt.FocusPolicy.TabFocus)   # (a click leaves the keyboard with the files)
        b.installEventFilter(self)
        self._lay.addWidget(b)
        self.buttons[key] = b
        return b

    def show_for(self, there: set[str], possible: set[str]) -> None:
        """there: the buttons that belong here; possible: those that can do something now."""
        for key, b in self.buttons.items():
            b.wanted = key in there
            b.setEnabled(key in possible)
        self.fit()
        self._one_stop()

    # ------------------------------------------------------------------------------------------------------- the room
    def fit(self) -> None:
        if self._busy:
            return      # (showing a button can bring the new width of the bar in the middle of it: the loop below looks again)
        self._busy = True
        try:
            while (now := (self.width(), tuple(key for key, b in self.buttons.items() if b.wanted), px(100))) != self._fitted:
                self._fitted = now
                self._lay_out(now[1])
        finally:
            self._busy = False

    def _lay_out(self, wanted: tuple) -> None:
        most = {*wanted, "extract"} if "cut" in wanted else set(wanted)    # (Extract all comes and goes: the others stay as they are then)
        words = set(most)
        for less in ((), self.PLAIN, ("extract",), wanted):
            words -= set(less)
            if self._needs(most, words) <= self.width():
                break
        shown = list(wanted)
        for key in self.LAST:
            if self._needs(shown, words) <= self.width():
                break
            if key in shown:
                shown.remove(key)
        for key, b in self.buttons.items():
            b.show_words(key in words)
            b.setVisible(key in shown)

    def _needs(self, shown, words: set[str]) -> int:
        width = 0
        for key in shown:
            b = self.buttons[key]
            b.show_words(key in words)
            width += b.sizeHint().width() + self._lay.spacing()
        return width

    def left_out(self) -> list[str]:
        """The buttons that belong here and have no room."""
        return [key for key, b in self.buttons.items() if b.wanted and b.isHidden()]

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.fit()
        self._one_stop()

    def minimumSizeHint(self) -> QSize:  # noqa: N802  (never what makes the window wide)
        return QSize(0, px(32))

    def thema_veranderd(self) -> None:
        self.setStyleSheet(style())
        self._fitted = ()
        self.fit()

    # --------------------------------------------------------------------------------------------------- the keyboard
    def _reachable(self) -> list[CommandButton]:
        return [b for b in self.buttons.values() if not b.isHidden() and b.isEnabled()]

    def _one_stop(self, at: CommandButton | None = None) -> None:
        """Tab stops at one button: the one that you were on, else the first."""
        there = self._reachable()
        stop = at or next((b for b in there if b.focusPolicy() == Qt.FocusPolicy.TabFocus), there[0] if there else None)
        for b in self.buttons.values():
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus if b is stop else Qt.FocusPolicy.NoFocus)

    def eventFilter(self, button, e) -> bool:  # noqa: N802
        if e.type() == QEvent.Type.KeyPress and isinstance(button, CommandButton):
            keys, there = Qt.Key, self._reachable()
            if e.key() in (keys.Key_Left, keys.Key_Right, keys.Key_Home, keys.Key_End) and button in there:
                at, forward = there.index(button), (e.key() == keys.Key_Right) != self.isRightToLeft()
                to = there[0] if e.key() == keys.Key_Home else there[-1] if e.key() == keys.Key_End else there[(at + (1 if forward else -1)) % len(there)]
                self._one_stop(to)
                to.setFocus(Qt.FocusReason.TabFocusReason)
                return True
            if e.key() == keys.Key_Down and button.opens or e.key() in (keys.Key_Return, keys.Key_Enter):
                button.click()
                return True
        return super().eventFilter(button, e)


class Commands:
    """The part of the window with the command bar (like Finding and Tabs)."""

    def commands_setup(self) -> CommandBar:
        bar = self.commands = CommandBar()
        # The buttons that come and go stand at the left, so that the ones beside them stay where they are.
        bar.add("paste", "plak", t("Plakken", "Paste"), self.plak, "Ctrl+V")
        bar.add("extract", "map_open", t("Alles uitpakken", "Extract all"), lambda: self.extract(self._archives()))
        for key, icon, words, do, keys in (
                ("rename", "potlood", t("Naam wijzigen", "Rename"), self.hernoem, "F2"),
                ("cut", "schaar", t("Knippen", "Cut"), self.knip, "Ctrl+X"), ("copy", "kopieer", t("Kopiëren", "Copy"), self.kopieer, "Ctrl+C"),
                ("delete", "prullenbak", t("Weggooien", "Delete"), self.weggooien, "Delete")):
            bar.add(key, icon, words, do, keys)
        bar.add("restore", "terug", t("Zet terug", "Restore"), self.zet_terug)
        self.leeg_knop = bar.add("empty", "prullenbak", t("Prullenbak leegmaken", "Empty trash"), self.leegmaken)
        bar.add("new", "plus", t("Nieuw", "New"), lambda: self._drop_down("new", self.new_file_menu()), opens=True)
        bar.add("sort", "sorteren", t("Sorteren", "Sort"), lambda: self._drop_down("sort", self.sort_menu()), opens=True)
        more = bar.add("more", "meer", t("Meer", "More"), lambda: self._drop_down("more", self.more_menu()))
        more.words = ""     # (three dots say it)
        return bar

    def _drop_down(self, key: str, menu: QMenu) -> None:
        b = self.commands.buttons[key]
        menu.popup(b.mapToGlobal(QPoint(0, b.height() + 2)))

    def _archives(self) -> list:
        """What you chose, when all of it can be extracted."""
        chosen = self.gekozen() if self.in_folder else []
        return chosen if chosen and all(map(is_archief, chosen)) and all(map(is_file, chosen[:20])) else []

    def update_commands(self) -> None:
        """What belongs in the bar here, and what is possible with what you chose."""
        bar = self.commands
        bar.setVisible(not self.in_computer)
        if self.in_computer:
            return
        chosen = len(self.gekozen())
        if self.in_prullenbak:
            there = {"restore", "empty"}
            possible = ({"restore"} if chosen else set()) | ({"empty"} if self.bak_model.rowCount() else set())
        elif not self.in_folder:     # (the levels of the System drive are a view: nothing changes there)
            there, possible = set(), set()
        else:
            if chosen:
                there = {"cut", "copy", "delete", "more"} | ({"rename"} if chosen == 1 else set())
            else:
                there = {"new", "sort", "more"}
            if self.klembord_heeft_bestanden():
                there.add("paste")
            if self._archives():
                there.add("extract")
            possible = set(there)
        focus = self.focusWidget()
        gone = next((key for key, b in bar.buttons.items() if b is focus and key not in there & possible), "")
        bar.show_for(there, possible)
        if gone:
            self.focus_terug()   # (else Qt gives the keyboard to the next button)

    # ------------------------------------------------------------------------------------------------------ the menus
    def _entry(self, menu: QMenu, words: str, do: Callable[[], None], icon: str = "", keys: str = "", on: bool | None = None,
               possible: bool = True) -> QAction:
        """on: this one is on or off (None: it is an action)."""
        a = menu.addAction(lijn_icoon(icon, "tekst", 18, gekozen=None), words) if icon else menu.addAction(words)
        if on is not None:
            a.setCheckable(True)
            a.setChecked(on)
        if keys:
            a.setShortcut(QKeySequence(keys))
            a.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)     # (the window has these keys itself)
        a.setEnabled(possible)
        a.triggered.connect(lambda _c=False: do())
        return a

    def _one_of(self, menu: QMenu, rows, now, choose: Callable) -> None:
        """Entries of which one is on: (key, words) each."""
        group = QActionGroup(menu)
        for key, words in rows:
            group.addAction(self._entry(menu, words, lambda k=key: choose(k), on=key == now))

    def new_file_menu(self) -> QMenu:
        return self.new_file_menu_in(for_once(QMenu(self)))

    def new_file_menu_in(self, m: QMenu) -> QMenu:
        self._entry(m, t("Map", "Folder"), self.nieuwe_map, "map-plus", "Ctrl+Shift+N")
        self._entry(m, t("Tekstbestand", "Text file"), self.nieuw_tekstbestand, "document")
        return m

    def sort_menu(self, menu: QMenu | None = None) -> QMenu:
        """Also 'Sort by' under the right mouse button (menu: that one)."""
        m = menu or for_once(QMenu(self))
        key, reverse = self.sorteer.sleutel, self.sorteer.omgekeerd
        self._one_of(m, (("naam", t("Naam", "Name")), ("datum", t("Gewijzigd", "Date modified")), ("grootte", t("Grootte", "Size")),
                         ("soort", t("Soort", "Type"))), key, self.sorteer_op)
        m.addSeparator()
        up = reverse == (key in ("datum", "grootte"))    # (those two begin with the newest and the biggest)
        self._one_of(m, ((True, t("Oplopend", "Ascending")), (False, t("Aflopend", "Descending"))), up,
                     lambda ascending: self.sort_chosen(key, ascending == (key in ("datum", "grootte"))))
        m.addSeparator()
        self._entry(m, t("Groeperen op datum", "Group by date"), lambda: self.show_groups(not self.grouped()), on=self.grouped())
        return m

    def view_menu(self, menu: QMenu | None = None) -> QMenu:
        """'View' under "...": how the files are shown (menu: that one)."""
        m = menu or for_once(QMenu(self))
        self._one_of(m, (("tegels", t("Tegels", "Tiles")), ("details", t("Lijst", "List")), ("kolommen", t("Kolommen", "Columns"))), self.modus,
                     self.zet_weergave)
        m.addSeparator()
        m.addMenu(self.size_menu)     # (bugos_files_zoom)
        self._preview_entry(m)
        self._entry(m, t("Bestandsextensies", "File name extensions"), lambda: self.show_extensions(not extensions_shown()), on=extensions_shown())
        self._entry(m, t("Verborgen bestanden", "Hidden files"), self.wissel_verborgen, keys="Ctrl+H", on=self.verborgen)
        return m

    def _preview_entry(self, m: QMenu) -> None:
        why_not = self.no_preview()
        a = self._entry(m, t("Voorbeeldvenster", "Preview pane"), lambda: self.show_preview(not self.preview_on), on=self.preview_on and not why_not,
                        possible=not why_not)
        if why_not:
            a.setText(f"{a.text()} ({why_not})")

    def more_menu(self) -> QMenu:
        """First the buttons that have no room in the bar, then what is not a button of its own."""
        m, buttons = for_once(QMenu(self)), self.commands.buttons
        for key in self.commands.left_out():
            b = buttons[key]
            if key == "sort":
                self.sort_menu(m.addMenu(b.icon(), b.words))
            else:
                a = self._entry(m, b.words, b.click, keys=b.keys, possible=b.isEnabled())
                a.setIcon(b.icon())
        if m.actions():
            m.addSeparator()
        chosen = self.gekozen()
        if chosen:      # (New and Sort are not in the bar then)
            self.new_file_menu_in(m.addMenu(lijn_icoon("plus", "tekst", 18, gekozen=None), t("Nieuw", "New")))
            self.sort_menu(m.addMenu(lijn_icoon("sorteren", "tekst", 18, gekozen=None), t("Sorteren", "Sort")))
        self.view_menu(m.addMenu(lijn_icoon("oog", "tekst", 18, gekozen=None), t("Weergave", "View")))
        self._entry(m, t("Nieuw tabblad", "New tab"), self.new_tab, "plus", "Ctrl+T")
        m.addSeparator()
        self._entry(m, t("Ongedaan maken", "Undo"), self.ongedaan, "ongedaan", "Ctrl+Z", possible=bool(self.laatst_weg or self.last_job))
        self._entry(m, t("Alles selecteren", "Select all"), lambda: self.weergave().selectAll(), "vink", "Ctrl+A")
        self._entry(m, t("Pad kopiëren", "Copy as path"), lambda: self.kopieer_pad(chosen or [self.here]), "kopieer")
        m.addSeparator()
        self._entry(m, t("Eigenschappen", "Properties"), self.eigenschappen, "info", "Alt+Enter", possible=len(chosen) <= 1)
        return m

    # ----------------------------------------------------------------------------------------- the extensions of files
    def show_extensions(self, on: bool) -> None:
        """'File name extensions': kept, also for the other windows (they look when you go to them)."""
        keep_extensions(on)
        self._names_changed()

    def look_extensions(self) -> None:
        """Another window switched them on or off."""
        if extensions_shown() != read_extensions():
            self._names_changed()

    def _names_changed(self) -> None:
        for view in (self.lijst, self.details, *self.kolommen.kolom_lijsten()):
            view.viewport().update()
