"""Grotere onderdelen van bugos_ui: schijfkiezer, zoekveld, zijbalk, logo, held en hulpjes voor een pagina.

Apps halen ze uit bugos_ui (from bugos_ui import Zijbalk, pagina ...); dit bestand hoort daarbij.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QAccessible, QActionGroup, QColor, QFont, QIcon, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout, QLineEdit,
    QListWidgetItem, QMenu, QProgressBar, QPushButton, QScrollArea, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QVBoxLayout, QWidget,
)

import bugos_ui  # DONKER via de module lezen: maak_app zet hem pas als de app start
from bugos_base import button_text, platte_tip
from bugos_ui import DISPLAY, K, icoon, lijn_icoon, name_clear_button, t
from bugos_widgets import FilterList, IcoonChip, Kaart, KeuzeKaart, announce, for_once, label


class SchijfKiezer(QWidget):
    """Laat aangesloten schijven zien als kaarten om aan te klikken."""

    gewijzigd = Signal()

    def __init__(self, leeg_tekst: str):
        super().__init__()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(10)
        self.leeg_tekst = leeg_tekst
        self.kaarten: dict[str, KeuzeKaart] = {}
        from PySide6.QtWidgets import QButtonGroup
        self.groep = QButtonGroup(self)
        self.groep.buttonClicked.connect(lambda _: (setattr(self, "_kwijt", False), self.gewijzigd.emit()))
        self.leeg = Kaart(marge=22, ruimte=16, richting="h")
        # The same line icon as the drive cards below: it follows the text colour, so it also reads in dark mode.
        self.leeg.lay.addWidget(IcoonChip("lijn:usb", "neutraal", 48, vol=False))
        blok = QVBoxLayout()
        blok.setSpacing(2)
        blok.addWidget(label(leeg_tekst, "kop3"))
        blok.addWidget(label(t("BugOS ziet hem vanzelf verschijnen.", "BugOS will notice it automatically."), "klein"))
        self.leeg.lay.addLayout(blok, 1)
        self.lay.addWidget(self.leeg)

    def zet(self, items: list[tuple[str, str, str]]) -> None:
        """items: (sleutel, naam, extra uitleg)"""
        huidig = self.gekozen()
        # Niet alleen de sleutels vergelijken: ook de tekst (bijv. 'heeft al een back-up', de vrije ruimte) (U080).
        if [tuple(i) for i in items] == getattr(self, "_items", None):
            return
        # Zelfde schijven, alleen een andere tekst (bijv. de vrije ruimte): de tekst bijwerken, niet alles opnieuw
        # bouwen, anders raakt wie met het toetsenbord of een schermlezer op een kaart staat de focus kwijt (U102).
        if [i[0] for i in items] == list(self.kaarten) and all(hasattr(k, "_teksten") for k in self.kaarten.values()):
            for sleutel, naam, extra in items:
                k = self.kaarten[sleutel]
                k._teksten[0].setText(naam)
                k._teksten[1].setText(extra)
                k.setAccessibleName(naam)
                k.setAccessibleDescription(extra)
            self._items = [tuple(i) for i in items]
            return
        self._items = [tuple(i) for i in items]
        for k in self.kaarten.values():
            self.groep.removeButton(k)
            self.lay.removeWidget(k)
            k.deleteLater()
        self.kaarten = {}
        for sleutel, naam, extra in items:
            binnen = QWidget()
            r = QHBoxLayout(binnen)
            r.setContentsMargins(4, 2, 4, 2)
            r.setSpacing(14)
            # Een lijnicoon op een rustig grijs tegeltje, zoals overal (BRAND: geen gekleurde tegeltjes meer). Ons
            # eigen lijnicoon volgt de tekstkleur, ook in het donker (het thema-icoon is altijd donker getekend).
            r.addWidget(IcoonChip("lijn:usb", "neutraal", 44, vol=False))
            b = QVBoxLayout()
            b.setSpacing(2)
            naam_l, extra_l = label(naam, "kop3"), label(extra, "klein")
            b.addWidget(naam_l)
            b.addWidget(extra_l)
            r.addLayout(b, 1)
            k = KeuzeKaart(binnen)
            k._teksten = (naam_l, extra_l)
            k.setEnabled(getattr(self, "_aan", True))   # tijdens een klus blijven nieuwe kaarten ook op slot
            self.groep.addButton(k)
            self.lay.addWidget(k)
            self.kaarten[sleutel] = k
        self.leeg.setVisible(not items)
        if items:
            if huidig in self.kaarten:
                self.kaarten[huidig].setChecked(True)
            elif huidig is None and not getattr(self, "_kwijt", False):   # ook niet als er nog maar één over is (U534)
                next(iter(self.kaarten.values())).setChecked(True)
            else:
                self._kwijt = True   # ook bij de volgende verversing niet vanzelf een andere kiezen
            # De gekozen schijf is eruit en er zijn er nog meer: niet stil een andere kiezen (dan ging de back-up naar
            # een schijf die je niet koos); je kiest zelf opnieuw (U533).
        self.gewijzigd.emit()

    def gekozen(self) -> str | None:
        for sleutel, k in self.kaarten.items():
            if k.isChecked():
                return sleutel
        return None

    def setEnabled(self, aan: bool) -> None:  # noqa: N802
        self._aan = aan
        for k in self.kaarten.values():
            k.setEnabled(aan)


def schijf_info(pad: Path) -> str:
    """'32 GB vrij van 64 GB' voor een schijf."""
    try:
        g = shutil.disk_usage(str(pad))
        # Zoals Bestanden (1000, met een komma): niet '0 GB vrij' op een kleine stick met 450 MB vrij (U185).
        from bugos_drives import mooie_maat
        return t(f"{mooie_maat(g.free)} vrij van {mooie_maat(g.total)}", f"{mooie_maat(g.free)} free of {mooie_maat(g.total)}")
    except OSError:
        return ""


def kop_met_icoon(icoon: str, tint: str, titel_tekst: str, sub: str) -> QWidget:
    """Paginakop met een rustig icoontegeltje ervoor (de tint doet niet meer mee: overal dezelfde stijl)."""
    del tint
    w = QWidget()
    r = QHBoxLayout(w)
    r.setContentsMargins(0, 0, 0, 0)
    r.setSpacing(20)
    r.addWidget(IcoonChip(icoon, "neutraal", 64, vol=False), 0, Qt.AlignmentFlag.AlignTop)
    b = QVBoxLayout()
    b.setSpacing(6)
    b.addWidget(label(titel_tekst, "titel"))
    b.addWidget(label(sub, "sub"))
    r.addLayout(b, 1)
    return w


VELD_HOOGTE = 32        # a search or input field (redesign 2026-12)
ZIJBALK_REGEL = 34      # a row in the sidebar (redesign 2026-12)
ZIJBALK_DEEL = 32       # a sub-page row under its section in the sidebar (Settings, 2026-12)
ZIJBALK_PIJL = 14       # the small chevron on the right of a section that has sub-pages
ZIJBALK_FOLDED = 64     # the whole sidebar with only its icons (they do not grow with Large text)

# Data on the rows of a sidebar with sub-pages (UserRole itself holds the key of the row).
_OUDER = Qt.ItemDataRole.UserRole + 1        # a sub-page row: the key of its section
_DELEN = Qt.ItemDataRole.UserRole + 2        # a section row: the keys of its sub-pages
_OPEN_ICOON = Qt.ItemDataRole.UserRole + 3   # a section row: its icon in the text colour, for when it is open
_PART_ICON = Qt.ItemDataRole.UserRole + 4     # a sub-page row: the name of its line icon


PART_INDENT = 14        # how much further to the right the icon of a sub-page is than that of its section
PART_ICON = 16


def _leeg_icoon(maat: int) -> QIcon:
    """The room for the icon of a sub-page: _ZijbalkTekenaar draws it there, further to the right than that of a section."""
    pm = QPixmap(maat + PART_INDENT, maat)
    pm.fill(Qt.GlobalColor.transparent)
    return QIcon(pm)


class _ZijbalkTekenaar(QStyledItemDelegate):
    """Draws the rows of a sidebar with sub-pages. The colours come from the style sheet (bugos_ui: hover and the
    chosen row on the calm grey 'knop'); this adds what a style sheet cannot do: the chosen row is bold (Qt ignores
    font-weight on an ::item), the section of the open sub-page is marked (bold, ':checked' in the style sheet: the
    full text colour, without the grey tile), and a section with sub-pages has a small chevron on the right (down when
    open). A folded sidebar shows only the icons, and the section of the open sub-page is the chosen one."""

    def paint(self, painter, option, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        lijst = self.parent()
        delen = index.data(_DELEN)
        open_ = bool(delen) and index.data(Qt.ItemDataRole.UserRole) == getattr(lijst, "open_groep", "")
        if open_:
            opt.state |= QStyle.StateFlag.State_On
            ic = index.data(_OPEN_ICOON)
            if isinstance(ic, QIcon):
                opt.icon = ic
        if lijst.folded:
            opt.text = ""
            if open_:
                opt.state |= QStyle.StateFlag.State_Selected
                if lijst.hasFocus():
                    opt.state |= QStyle.StateFlag.State_HasFocus
        elif lijst.has_parts() and (open_ or opt.state & QStyle.StateFlag.State_Selected):
            vet = QFont(opt.font)
            vet.setWeight(QFont.Weight.DemiBold)
            opt.font = vet
        part = index.data(_PART_ICON)
        if part:
            opt.decorationSize = QSize(opt.decorationSize.width() + PART_INDENT, opt.decorationSize.height())
        stijl = opt.widget.style() if opt.widget is not None else QApplication.style()
        stijl.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        if part:
            room = stijl.subElementRect(QStyle.SubElement.SE_ItemViewItemDecoration, opt, opt.widget)
            chosen = bool(opt.state & (QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_MouseOver))
            lijn_icoon(part, "tekst" if chosen else "tekst2", PART_ICON, gekozen=None).paint(
                painter, QRect(room.right() + 1 - PART_ICON, room.center().y() + 1 - PART_ICON // 2, PART_ICON, PART_ICON))
        if delen and not lijst.folded:
            maat = bugos_ui.px(ZIJBALK_PIJL)
            r = opt.rect
            plek = QRect(r.right() - maat - 10, r.top() + (r.height() - maat) // 2, maat, maat)
            mode = QIcon.Mode.Selected if opt.state & QStyle.StateFlag.State_Selected else QIcon.Mode.Normal
            lijn_icoon("onder" if open_ else "rechts", "tekst3", maat, gekozen=None).paint(painter, plek, mode=mode)


class Zoekveld(QLineEdit):
    def __init__(self, hint: str):
        super().__init__()
        self.setPlaceholderText(hint)
        self.setAccessibleName(hint)   # Orca reads the name, not the placeholder
        self.setClearButtonEnabled(True)
        zoek = self.addAction(lijn_icoon("zoek", "tekst3", 18, gekozen=None), QLineEdit.ActionPosition.LeadingPosition)
        zoek.setText(t("Zoeken", "Search"))   # the magnifier: its button is named after this text
        name_clear_button(self)
        self.setMinimumHeight(bugos_ui.px(VELD_HOOGTE))


class Zijbalk(FilterList):
    """Navigatie aan de linkerkant (zoals bij Instellingen in Windows).

    Sub-pages (Settings, 2026-12): voeg_deel() puts a page under a section. Only the sub-pages of the open section
    show, indented under it (zet_open); a click on a section opens its first sub-page, and the arrow keys walk over
    the sub-pages (moveCursor). Without sub-pages the sidebar works as it always did.

    Folded (fold; Venster.fold_sidebar) it shows only the icons. Every row keeps its name, for the screen reader and for
    typing the first letters; you see it as a tooltip. A section with sub-pages then opens a menu with them."""

    # Je klikt op het onderdeel dat al gekozen is. (currentRowChanged komt dan niet: er verandert niets.) Instellingen
    # kijkt dan opnieuw hoe het ervoor staat, zoals je zou verwachten (B-07: de kabel bleef 'Verbonden' zeggen).
    opnieuw_gekozen = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("zijbalk")
        self.setAccessibleName(t("Navigatie", "Navigation"))
        self._was_gekozen = -1
        self.folded = False
        self.open_groep = ""   # the section whose sub-pages show
        self._delen: dict[str, list[str]] = {}   # section key -> keys of its sub-pages, in order
        self.setIconSize(QSize(18, 18))
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def voeg_toe(self, icoon_naam: str, tekst: str, sleutel: str) -> QListWidgetItem:
        # Step 7: a calm sidebar. The chosen row is bold on a soft tile; its line icon turns the text colour, not red.
        ic = lijn_icoon(icoon_naam[5:], gekozen="tekst") if icoon_naam.startswith("lijn:") else icoon(icoon_naam)
        it = QListWidgetItem(ic, tekst)
        it.setData(Qt.ItemDataRole.UserRole, sleutel)
        it.setSizeHint(QSize(0, bugos_ui.px(ZIJBALK_REGEL)))   # groeit mee met grote letters
        if icoon_naam.startswith("lijn:"):
            it.setData(_OPEN_ICOON, lijn_icoon(icoon_naam[5:], "tekst", gekozen="tekst"))
        if self.folded:
            it.setToolTip(platte_tip(tekst))
        self.addItem(it)
        return it

    # ------------------------------------------------------------------------------ only the icons (B669) ---
    def fold(self, on: bool) -> None:
        self.folded = on
        if on and not isinstance(self.itemDelegate(), _ZijbalkTekenaar):
            self.setItemDelegate(_ZijbalkTekenaar(self))
        for r in range(self.count()):
            it = self.item(r)
            it.setToolTip(platte_tip(it.text()) if on else "")
        self.zet_open(self.open_groep)
        self.viewport().update()

    def section_menu(self, rij: int) -> QMenu:
        """Folded: the sub-pages of the section on this row, in a menu next to its icon."""
        menu = for_once(QMenu(self))
        menu.setAccessibleName(self.item(rij).text())
        one = QActionGroup(menu)
        for key in self.delen(self.sleutel(rij)):
            a = one.addAction(button_text(self._item(key).text()))
            a.setCheckable(True)
            a.setChecked(key == self.sleutel(self.currentRow()))
            a.triggered.connect(lambda _on=False, k=key: self.kies(k))
            menu.addAction(a)
        menu.popup(self.viewport().mapToGlobal(self.visualItemRect(self.item(rij)).topRight() + QPoint(8, 0)))
        return menu

    def keyPressEvent(self, e) -> None:  # noqa: N802
        """Folded, with sub-pages: the arrow keys go from icon to icon (a section opens its first sub-page), and Enter, Space
        and the right arrow open the menu of the section you are in. Qt's own way does not work here: after a key it chooses
        what is on the screen where the new row is, and the row of a sub-page is not on the screen."""
        key, here = e.key(), self._shown_row()
        icons = [r for r in range(self.count()) if not self.item(r).isHidden()]
        if self._no_row() and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.setCurrentRow(icons[0])
            return
        if not (self.folded and self._delen and here in icons):
            super().keyPressEvent(e)
            return
        at, k = icons.index(here), Qt.Key
        to = {k.Key_Up: max(at - 1, 0), k.Key_Down: min(at + 1, len(icons) - 1),
              k.Key_Home: 0, k.Key_PageUp: 0, k.Key_End: -1, k.Key_PageDown: -1}.get(key)
        if to is not None:
            if icons[to] != here:
                self.setCurrentRow(self._doel(icons[to]))
        elif here != self.currentRow() and key in (k.Key_Return, k.Key_Enter, k.Key_Space, k.Key_Right):
            menu = self.section_menu(here)
            menu.setActiveAction(next((a for a in menu.actions() if a.isChecked()), menu.actions()[0]))
        elif key not in (k.Key_Left, k.Key_Right):
            super().keyPressEvent(e)

    def _no_row(self) -> bool:
        """The page that is open has no row here (a subject of the Store that you opened with its tile). The keyboard is on the first row
        then: every key goes there."""
        page = self.currentItem()
        return page is not None and page.isHidden() and not page.data(_OUDER)

    def paintEvent(self, e) -> None:  # noqa: N802
        super().paintEvent(e)
        if self._no_row() and bugos_ui.ring_zichtbaar(self):
            p = QPainter(self.viewport())
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            first = next(self.item(r) for r in range(self.count()) if not self.item(r).isHidden())
            bugos_ui.paint_ring(p, QRectF(self.visualItemRect(first)).adjusted(0, 1, 0, -1), 8, QColor(K["accent"]))
            p.end()

    def _shown_row(self) -> int:
        """The row you see for the page that is open: folded, that of its section."""
        section = self.ouder(self.sleutel(self.currentRow())) if self.folded else ""
        return self.row(self._item(section)) if section else self.currentRow()

    def _tell(self, kind, index) -> None:
        """Folded: the row of a sub-page is not on the screen, and a screen reader says nothing about such a row."""
        page = self.item(index.row())
        if not (self.folded and page.data(_OUDER)):
            super()._tell(kind, index)
        elif kind == QAccessible.Event.Focus:
            announce(self, f"{self._item(page.data(_OUDER)).text()}, {page.text()}")

    # ------------------------------------------------------------------------------------- sub-pages ---
    def voeg_deel(self, tekst: str, sleutel: str, ouder: str, plek: int | None = None, icon: str = "") -> QListWidgetItem:
        """A sub-page under the section 'ouder', with a line icon (add it right after that section and its earlier sub-pages), or later as
        number 'plek' of its sub-pages (B332)."""
        if not self._delen:
            self.setItemDelegate(_ZijbalkTekenaar(self))
        delen = self._delen.setdefault(ouder, [])
        delen.insert(len(delen) if plek is None else plek, sleutel)
        sectie_ = self._item(ouder)
        if sectie_ is not None:
            sectie_.setData(_DELEN, list(self._delen[ouder]))
        it = QListWidgetItem(_leeg_icoon(self.iconSize().width()), tekst)
        it.setData(Qt.ItemDataRole.UserRole, sleutel)
        it.setData(_OUDER, ouder)
        it.setData(_PART_ICON, icon)
        it.setSizeHint(QSize(0, bugos_ui.px(ZIJBALK_DEEL)))
        self.insertItem(self.count() if plek is None else self.row(sectie_) + 1 + plek, it)
        it.setHidden(self.folded or ouder != self.open_groep)
        return it

    def has_parts(self) -> bool:
        return bool(self._delen)

    def delen(self, sleutel: str) -> list[str]:
        """The sub-pages of this section (empty: a page of its own, or a sub-page)."""
        return list(self._delen.get(sleutel, []))

    def ouder(self, sleutel: str) -> str:
        """The section of this sub-page ('' for a row that is not a sub-page)."""
        it = self._item(sleutel)
        return (it.data(_OUDER) or "") if it is not None else ""

    def zichtbare_delen(self) -> list[str]:
        """The sub-pages that show now, top to bottom."""
        return [self.sleutel(r) for r in range(self.count())
                if self.item(r).data(_OUDER) and not self.item(r).isHidden()]

    def zet_open(self, groep: str) -> None:
        """Show the sub-pages of this section under it, and fold away those of every other section."""
        if not self._delen:
            return
        self.open_groep = groep
        for r in range(self.count()):
            it = self.item(r)
            ouder = it.data(_OUDER)
            if ouder:
                it.setHidden(self.folded or ouder != groep)
        self.viewport().update()

    def _item(self, sleutel: str) -> QListWidgetItem | None:
        for r in range(self.count()):
            if self.sleutel(r) == sleutel:
                return self.item(r)
        return None

    def _doel(self, rij: int, laatste: bool = False) -> int:
        """The row a click or an arrow key on this row really opens: a section with sub-pages opens its first one
        (or its last one, coming from below)."""
        delen = self._delen.get(self.sleutel(rij))
        if not delen:
            return rij
        it = self._item(delen[-1] if laatste else delen[0])
        return self.row(it) if it is not None else rij

    def moveCursor(self, actie, mods):  # noqa: N802
        """Up and down walk over the pages: a section with sub-pages is never a stop of its own. Down onto a section
        goes to its first sub-page; up onto one to its last; up from a first sub-page passes its own section."""
        doel = super().moveCursor(actie, mods)
        if not self._delen or not doel.isValid():
            return doel
        knop = QAbstractItemView.CursorAction
        omhoog = actie in (knop.MoveUp, knop.MovePrevious, knop.MovePageUp, knop.MoveEnd)
        rij, nu = doel.row(), self.currentRow()
        if omhoog and nu >= 0 and self.sleutel(rij) == self.ouder(self.sleutel(nu)):
            boven = next((r for r in range(rij - 1, -1, -1) if not self.item(r).isHidden()), -1)
            if boven < 0:
                return self.currentIndex()
            rij = boven
        return self.model().index(self._doel(rij, laatste=omhoog), 0)

    def voeg_kop(self, tekst: str) -> QListWidgetItem:
        """Een klein kopje (niet aan te klikken), bijvoorbeeld 'USB-STICKS'."""
        it = QListWidgetItem(tekst)
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        f = it.font()
        f.setPointSizeF(max(8.0, f.pointSizeF() * 0.9))
        f.setWeight(QFont.Weight.DemiBold)
        it.setFont(f)
        it.setForeground(QColor(K["tekst3"]))
        it.setSizeHint(QSize(0, 36))
        self.addItem(it)
        return it

    def thema_veranderd(self) -> None:
        # De kopjes (niet aan te klikken) kregen een vaste grijze kleur: zet die bij het nieuwe thema (A-03).
        for rij in range(self.count()):
            it = self.item(rij)
            if it.flags() == Qt.ItemFlag.NoItemFlags:
                it.setForeground(QColor(K["tekst3"]))

    def mousePressEvent(self, e) -> None:  # noqa: N802
        # Vóór de klik: was dit onderdeel al gekozen? (Na de klik is hij dat altijd.)
        rij = self.indexAt(e.position().toPoint()).row()
        self._was_gekozen = rij if rij >= 0 and rij == self.currentRow() else -1
        if self._delen and e.button() == Qt.MouseButton.LeftButton:
            # With sub-pages the rows move when a section opens or folds: choose exactly the row that was clicked
            # (a section: its first sub-page), not what Qt's drag selection finds under the mouse afterwards.
            if rij >= 0 and self.folded and self.delen(self.sleutel(rij)):
                self.section_menu(rij)
            elif rij >= 0:
                self.setCurrentRow(self._doel(rij))
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._delen and e.buttons() != Qt.MouseButton.NoButton:
            e.accept()   # no drag selection: the row under a held button may have moved there just now
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        super().mouseReleaseEvent(e)
        rij = self.indexAt(e.position().toPoint()).row()
        if rij >= 0 and rij == self._was_gekozen == self.currentRow():
            self.opnieuw_gekozen.emit(rij)
        self._was_gekozen = -1

    def sleutel(self, rij: int) -> str:
        it = self.item(rij)
        return it.data(Qt.ItemDataRole.UserRole) if it else ""

    def kies(self, sleutel: str) -> None:
        for rij in range(self.count()):
            if self.sleutel(rij) == sleutel:
                self.setCurrentRow(self._doel(rij))   # a section with sub-pages: its first sub-page
                return


def logo_icoon() -> QIcon:
    """Het beestje voor het huidige thema: in donker met een licht kopje (anders verdwijnt het kopje)."""
    pad = Path("/usr/share/bugos/logo-dark.svg" if bugos_ui.DONKER else "/usr/share/bugos/logo.svg")
    return QIcon(str(pad)) if pad.exists() else QIcon.fromTheme("bugos-logo")


def merk_label(maat: int = 28, met_tekst: bool = True) -> QWidget:
    """Het BugOS-logo (lieveheersbeestje) met eventueel het woord 'BugOS'."""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(10)
    logo = QLabel()
    bugos_ui.zet_label_icoon(logo, logo_icoon, maat)   # in donker een ander logo, ook na een wissel (A-03)
    lay.addWidget(logo)
    if met_tekst:
        tekst = QLabel("BugOS")
        tekst.setStyleSheet(f'font-family:"{DISPLAY}";font-size:{int(maat * 0.78)}px;font-weight:600;letter-spacing:-0.4px;')
        lay.addWidget(tekst)
    lay.addStretch(1)
    return w


def achtergrond_pad(donker: bool | None = None) -> str:
    """Pad naar de BugOS-achtergrond 'Stip' (licht of donker).

    Without `donker` (the theme that is on now) and with true black on: the true-black Dot (images_black), when it is
    there. A light or dark preview (donker given) keeps the light or dark one."""
    d = bugos_ui.DONKER if donker is None else donker
    mappen = ["images_dark" if d else "images"]
    if donker is None and d and bugos_ui.ZWART_AAN:
        mappen.insert(0, "images_black")
    eigen = os.environ.get("BUGOS_ACHTERGROND")
    paden = [eigen.replace("{thema}", m) if eigen else f"/usr/share/wallpapers/bugos/contents/{m}/3840x2160.jpg"
             for m in mappen]
    return next((p for p in paden[:-1] if os.path.isfile(p)), paden[-1])


_ACHTERGROND: dict[tuple[str, int], QImage] = {}


def achtergrond_beeld(donker: bool | None = None, breedte: int = 960) -> QImage:
    """The wallpaper at most `breedte` pixels wide, for previews and the blurred background of Welcome.

    The wallpaper is 3840 x 2160: decoding it takes some 140 ms on a fast computer. Kept per wallpaper and width, so
    the light and dark preview and a window that is being resized do not decode it again and again. A null image when
    the wallpaper is not there."""
    pad = achtergrond_pad(donker)
    sleutel = (pad, breedte)
    if sleutel not in _ACHTERGROND:
        lezer = QImageReader(pad)
        maat = lezer.size()
        if maat.isValid() and maat.width() > breedte:
            lezer.setScaledSize(QSize(breedte, max(1, round(maat.height() * breedte / maat.width()))))
        _ACHTERGROND[sleutel] = lezer.read()
    return _ACHTERGROND[sleutel]


class Held(QFrame):
    """Een brede kaart met een stukje van de BugOS-achtergrond erachter."""

    def __init__(self, hoogte: int = 150, marge: int = 28):
        super().__init__()
        self.setMinimumHeight(hoogte)
        self.beeld = QPixmap(achtergrond_pad())
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(marge, marge, marge, marge)
        self.lay.setSpacing(18)

    def thema_veranderd(self) -> None:
        # De lichte of de donkere Stip, bij het thema van nu (A-03).
        self.beeld = QPixmap(achtergrond_pad())

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        pad = QPainterPath()
        pad.addRoundedRect(r, 18, 18)
        p.setClipPath(pad)
        p.fillRect(r, QColor(K["vlak"]))
        if not self.beeld.isNull():
            # 'cover': vul de kaart, rechtsonder uitgelijnd (daar zit de stip)
            bw, bh = self.beeld.width(), self.beeld.height()
            schaal = max(r.width() / bw, r.height() / bh) * 1.25
            dw, dh = bw * schaal, bh * schaal
            p.drawPixmap(QRectF(r.right() - dw, r.bottom() - dh * 0.82, dw, dh), self.beeld, QRectF(0, 0, bw, bh))
            overgang = QLinearGradient(r.left(), 0, r.right(), 0)
            basis = QColor(K["vlak"])
            for pos, alfa in ((0.0, 0.97), (0.40, 0.9), (0.62, 0.15), (0.8, 0.0)):
                c = QColor(basis)
                c.setAlphaF(alfa)
                overgang.setColorAt(pos, c)
            p.fillRect(r, overgang)
        p.setClipping(False)
        p.setPen(QPen(QColor(K["rand"]), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(pad)


class Voortgang(QProgressBar):
    def __init__(self):
        super().__init__()
        self.setRange(0, 100)
        self.setTextVisible(False)


def sectie(tekst: str, wrap: bool = False) -> QLabel:
    """Een klein kopje boven een kaart, in een gewone zin (geen hoofdletters).
    wrap=True: een lang kopje ('Waar komt het geluid uit? Klik om te kiezen.') breekt af op een smalle pagina, in
    plaats van de pagina breder te maken dan het venster (Instellingen op een half scherm, B-02). Alleen in een
    kolom onder elkaar: naast een knop (sectie_met_knop) blijft het één regel."""
    lab = label(tekst, "sectie", wrap=wrap)
    lab.setContentsMargins(4, 6, 0, 0)
    return lab


KOP_KNOP = 32   # de stille knop naast een kopje: even hoog als het kopje, niet als een gewone knop


def sectie_met_knop(tekst: str, knop: QPushButton) -> QWidget:
    """Een kopje boven een kaart met rechts één stille knop ('Opnieuw zoeken', 'Printer toevoegen').
    Even hoog als een gewoon kopje, en de knoptekst eindigt recht boven de rand van de kaart.

        self.lay.addWidget(sectie_met_knop(t("Netwerken in de buurt", "Networks nearby"), self.zoek_knop))
    """
    w = QWidget()
    w.setObjectName("sectie_met_knop")
    r = QHBoxLayout(w)
    r.setContentsMargins(0, 0, 0, 0)
    r.setSpacing(8)
    r.addWidget(sectie(tekst), 1, Qt.AlignmentFlag.AlignBottom)
    knop.setProperty("klein", "true")
    if not knop.property("soort"):
        knop.setProperty("soort", "stil")
    knop.style().unpolish(knop)
    knop.style().polish(knop)
    hoogte = bugos_ui.px(KOP_KNOP)   # met 'Grote letters' groeit hij mee, anders zat de tekst klem
    knop.setMinimumHeight(hoogte)
    knop.setMaximumHeight(hoogte)
    r.addWidget(knop, 0, Qt.AlignmentFlag.AlignBottom)
    w.setFixedHeight(hoogte)
    return w


def kop(titel_tekst: str, sub: str = "") -> QWidget:
    """Paginakop: grote titel met een regel uitleg eronder."""
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    lay.addWidget(label(titel_tekst, "titel"))
    if sub:
        lay.addWidget(label(sub, "sub"))
    return w


def pagina(marge: tuple[int, int, int, int] = (40, 34, 40, 30), ruimte: int = 18) -> tuple[QWidget, QVBoxLayout]:
    """Een lege pagina met de juiste achtergrond en marges."""
    w = QWidget()
    w.setObjectName("pagina")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(*marge)
    lay.setSpacing(ruimte)
    return w, lay


def schuifbaar(w: QWidget) -> QScrollArea:
    """Zet een pagina in een schuifvlak: op een klein scherm (of met grote letters) kun je naar de knoppen onderaan
    schuiven, in plaats van dat ze buiten het venster vallen (U401)."""
    vlak = QScrollArea()
    vlak.setFrameShape(QFrame.Shape.NoFrame)
    vlak.setWidgetResizable(True)
    vlak.viewport().setAutoFillBackground(False)
    # Geen eigen Tab-stop (een naamloos 'schuifvlak' voor de schermlezer); naar een knop onderaan tabben schuift
    # hem toch in beeld (U481).
    vlak.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    vlak.setWidget(w)
    return vlak


def raster(kolommen: int = 3, ruimte: int = 12) -> tuple[QWidget, QGridLayout]:
    w = QWidget()
    g = QGridLayout(w)
    g.setContentsMargins(0, 0, 0, 0)
    g.setHorizontalSpacing(ruimte)
    g.setVerticalSpacing(ruimte)
    return w, g


class Plooi(QWidget):
    """Cards next to each other, as many as fit (at most 'hoogstens' on a row). At 150 % or with Large text they go to
    the next row, instead of a page that slides sideways (R13).
    bij_kolom(deel, kolom) is called after every new arrangement (to hide a dividing line at the left, for example).
    keuzes: how many there may be on a row (with (4, 2, 1) four numbers become two rows of two, never 3 + 1)."""

    def __init__(self, delen: list[QWidget], hoogstens: int, ruimte: int = 14, bij_kolom=None,
                 keuzes: tuple[int, ...] | None = None):
        super().__init__()
        self.delen, self.hoogstens, self.ruimte, self.bij_kolom = list(delen), hoogstens, ruimte, bij_kolom
        self.keuzes = tuple(sorted(set(keuzes or range(1, hoogstens + 1)) | {1}, reverse=True))
        self.rooster = QGridLayout(self)
        self.rooster.setContentsMargins(0, 0, 0, 0)
        self.rooster.setSpacing(ruimte)
        # This widget tells its own width (minimumSizeHint): otherwise the arrangement of now kept the page wide.
        self.rooster.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.kolommen = 0
        self.deel_in(self.keuzes[0])

    @staticmethod
    def verstopt(d: QWidget) -> bool:
        """Is this card really hidden (somebody called hide(), as for the graphics card)? Not: 'has no place yet'. A
        widget without a parent says isHidden() until a layout takes it; the first card then never got its arrangement
        while it was built (the line at its left stayed)."""
        return d.isHidden() and d.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)

    def nodig(self, n: int) -> int:
        """The least width with n next to each other: the widest card of every column, and the space between them."""
        breed = [max(d.minimumSizeHint().width(), d.minimumWidth()) for d in self.delen if not self.verstopt(d)]
        return sum(max(breed[k::n], default=0) for k in range(n)) + (n - 1) * self.ruimte

    def past(self) -> int:
        """How many fit next to each other. More on a row only with some room to spare: the numbers change a little in
        width every two seconds, and then the arrangement must not jump back and forth."""
        return next((k for k in self.keuzes
                     if self.nodig(k) + (12 if k > self.kolommen else 0) <= self.width()), 1)

    def deel_in(self, n: int, opnieuw: bool = False) -> None:
        if n == self.kolommen and not opnieuw:
            return
        for d in self.delen:
            # Not takeAt: from Python the old layout item stays alive then, and Qt keeps telling that one that a card
            # got taller, so the grid never heard it.
            self.rooster.removeWidget(d)
        zichtbaar = [d for d in self.delen if not self.verstopt(d)]
        for i, d in enumerate(zichtbaar + [d for d in self.delen if self.verstopt(d)]):   # the hidden ones last
            self.rooster.addWidget(d, i // n, i % n)
            if self.bij_kolom and i < len(zichtbaar):
                self.bij_kolom(d, i % n)
        for k in range(self.hoogstens):
            self.rooster.setColumnStretch(k, 1 if k < n else 0)
        self.kolommen = n
        self.updateGeometry()

    def herschik(self) -> None:
        """Arrange again, after a card was shown or hidden."""
        self.deel_in(self.past() if self.width() > 1 else self.keuzes[0], opnieuw=True)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.nodig(1), self.rooster.minimumSize().height())

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.nodig(self.kolommen or 1), self.rooster.sizeHint().height())

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.deel_in(self.past())

    def bijwerken(self) -> None:
        """After new numbers (they can be wider now)."""
        if self.width() > 1:
            self.deel_in(self.past())

    def event(self, e) -> bool:  # noqa: D102
        # A card's text changed (a longer number): its new minimum width is known only once the layouts have been
        # recalculated, which is when this widget gets its LayoutRequest. Check the number per row again then;
        # otherwise four cards stayed side by side, with their numbers cut off, until the window was resized.
        klaar = super().event(e)
        if e.type() == QEvent.Type.LayoutRequest:
            self.bijwerken()
        return klaar


def kader(*widgets: QWidget) -> QWidget:
    """Zet widgets onder elkaar met ruime marges (oude hulp)."""
    w, lay = pagina()
    for x in widgets:
        lay.addWidget(x)
    return w


def ronde_pixmap(pix: QPixmap, straal: int) -> QPixmap:
    """Maak de hoeken van een plaatje rond (scherp op elk scherm)."""
    dpr = pix.devicePixelRatio()
    uit = QPixmap(pix.size())
    uit.setDevicePixelRatio(dpr)
    uit.fill(Qt.GlobalColor.transparent)
    p = QPainter(uit)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    b, h = pix.width() / dpr, pix.height() / dpr
    pad = QPainterPath()
    pad.addRoundedRect(QRectF(0, 0, b, h), straal, straal)
    p.setClipPath(pad)
    p.drawPixmap(QRectF(0, 0, b, h), pix, QRectF(pix.rect()))
    p.end()
    return uit
