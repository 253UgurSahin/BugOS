"""De kleine bouwstenen van bugos_ui: teksten, knoppen, kaarten, tegeltjes, schuifjes en tegels.

Apps halen ze uit bugos_ui (from bugos_ui import Knop, Kaart ...); dit bestand hoort daarbij.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import (
    Property, QCoreApplication, QEasingCurve, QEvent, QModelIndex, QObject, QPersistentModelIndex, QPointF, QPropertyAnimation, QRect, QRectF,
    QSize, Qt, QTextBoundaryFinder, QTimer, Signal,
)
from PySide6.QtGui import (
    QAccessible, QAccessibleAnnouncementEvent, QAccessibleEvent, QClipboard, QColor, QCursor, QFont, QGuiApplication, QIcon, QKeySequence,
    QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QTextLayout, QTextOption,
)
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QLabel, QListWidget, QMenu, QPushButton, QScrollArea,
    QSizePolicy, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QTreeView, QTreeWidget, QVBoxLayout, QWidget,
)

import bugos_pictures
import bugos_ui  # DONKER via de module lezen: maak_app zet hem pas als de app start
from bugos_base import t, visible_name
from bugos_ui import K, TINTEN, lijn_icoon, lijn_pixmap, zoeksleutel


# ============================================================= bouwstenen ===

KNOP_HOOGTE = 32      # a plain button, a pill (redesign 2026-12)
KNOP_GROOT = 40       # de grote hoofdknop van Welkom, Back-up en Overstap
SCHUIF_MAAT = (44, 24)  # the on/off switch: big enough to hit and to see from a distance (Windows 11: 40 x 20)

def lettertype(punten: int, vet: bool = False) -> QFont:
    f = QFont()
    f.setPointSize(punten)
    f.setBold(vet)
    return f


BREAK = "\u200b"   # a line may end here; it takes no room and you do not see it
LONG_WORD = 240      # a message or a banner does not make its window wider than this for one long word


def _units(text: str) -> bytes:
    """The text as Qt counts it: two bytes for each position, and an emoji is two positions."""
    return text.encode("utf-16-le", "surrogatepass")


class LongWordLabel(QLabel):
    """A label for a text with a file name in it. A QLabel breaks a line between words only: of a long name without spaces the end
    (.pdf or .exe) was cut off, or the window became as wide as the name (B408). Here a word that is wider than the label goes on in
    the next line, with a BREAK where the line is full. text(), the screen reader and what you copy have the text without it.

    narrowest: the label never asks for more room than this for one long word."""

    def __init__(self, narrowest: int):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self._text = ""
        self._narrowest = narrowest

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:  # noqa: N802
        self._text = text
        self._fill()

    def _broken(self) -> bool:
        return super().text() != self._text

    def _filled(self, width: int) -> tuple[str, int]:
        """The text with its breaks for a label of this width, and how high it is then."""
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        parts, height = [], 0.0
        for part in self._text.split("\n"):
            units = _units(part)
            normal = QTextBoundaryFinder(QTextBoundaryFinder.BoundaryType.Line, part)
            layout = QTextLayout(part, self.font())
            layout.setTextOption(option)
            layout.beginLayout()
            pieces, start = [], 0
            while (line := layout.createLine()).isValid():
                line.setLineWidth(width)
                height += line.height()
                end = line.textStart() + line.textLength()
                normal.setPosition(end)
                if not normal.isAtBoundary():   # in the middle of a word
                    pieces.append(units[2 * start:2 * end])
                    start = end
            layout.endLayout()
            pieces.append(units[2 * start:])
            parts.append(BREAK.join(piece.decode("utf-16-le", "surrogatepass") for piece in pieces))
        return "\n".join(parts), math.ceil(height)

    def _fill(self) -> None:
        # (before the first time on the screen it has no width and no font of its own yet: resizeEvent comes after that)
        shown = self._filled(self.width())[0] if self.testAttribute(Qt.WidgetAttribute.WA_WState_Polished) else self._text
        if shown != super().text():
            super().setText(shown)
            self.setAccessibleName(self._text if self._broken() else "")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fill()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        hint = super().minimumSizeHint()
        return QSize(self._narrowest if self._broken() else min(hint.width(), self._narrowest), hint.height())

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        self.ensurePolished()
        shown, height = self._filled(width)
        return super().heightForWidth(width) if shown == super().text() else height

    def _copy(self, mode: QClipboard.Mode = QClipboard.Mode.Clipboard) -> None:
        if self.hasSelectedText():
            QGuiApplication.clipboard().setText(self.selectedText().replace(BREAK, "").replace("\u2029", "\n"), mode)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._broken() and event.matches(QKeySequence.StandardKey.Copy):
            self._copy()
        else:
            super().keyPressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        if self._broken() and QGuiApplication.clipboard().supportsSelection():
            self._copy(QClipboard.Mode.Selection)   # what the middle button pastes

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if not self._broken():
            super().contextMenuEvent(event)
            return
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addAction(t("Kopiëren", "Copy"), lambda: self._copy()).setEnabled(self.hasSelectedText())
        menu.addAction(t("Alles selecteren", "Select all"), lambda: self.setSelection(0, len(_units(QLabel.text(self))) // 2))
        menu.popup(event.globalPos())


def label(tekst: str, rol: str = "", wrap: bool = True, kopieerbaar: bool = False, rijk: bool = False, narrowest: int = 0) -> QLabel:
    """narrowest: this text can have a long file name in it; from this width on it is broken (LongWordLabel)."""
    lab = LongWordLabel(narrowest) if narrowest else QLabel()
    # Gewone tekst: een naam van buiten (een wifi-netwerk '<h1>GRATIS</h1>', een bestandsnaam) wordt geen opmaak
    # (U210). Alleen waar BugOS zelf opmaak gebruikt: rijk=True.
    lab.setTextFormat(Qt.TextFormat.RichText if rijk else Qt.TextFormat.PlainText)
    lab.setText(tekst)
    if rol:
        lab.setProperty("rol", rol)
    lab.setWordWrap(wrap)
    if kopieerbaar:
        lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lab


class IconLabel(QLabel):
    """A label with an icon (bugos_ui.zet_label_icoon) that goes grey with the words next to it. The grey picture that Qt makes for
    a label that is off is as light as the icon was on a dark window (B675)."""

    def paintEvent(self, e) -> None:  # noqa: N802
        icon, size = getattr(self, "_bugos_icoon", (None, 0))
        if self.isEnabled() or icon is None:
            super().paintEvent(e)
            return
        size = size if isinstance(size, QSize) else QSize(size, size)
        box = QStyle.alignedRect(self.layoutDirection(), self.alignment(), size, self.contentsRect())
        p = QPainter(self)
        (icon() if callable(icon) else icon).paint(p, box, Qt.AlignmentFlag.AlignCenter, QIcon.Mode.Disabled)
        p.end()


def titel(tekst: str, punten: int = 0) -> QLabel:
    """Grote kop (in de BugOS-letter). 'punten' blijft voor oude code."""
    rol = "titel" if punten == 0 or punten >= 20 else ("kop2" if punten >= 14 else "kop3")
    return label(tekst, rol)


def uitleg(tekst: str, punten: int = 12) -> QLabel:
    return label(tekst, "sub" if punten >= 12 else "klein", kopieerbaar=True)


def wit_icoon(ic: QIcon, maat: int) -> QIcon:
    """The (one-colour) icon in the colour of text on the accent, for on a main button: white, or dark on the light
    accent of a contrast theme."""
    uit = QIcon()
    for schaal in (1, 2):
        bron = ic.pixmap(QSize(maat, maat), schaal)
        if bron.isNull():
            continue
        wit = QPixmap(bron.size())
        wit.setDevicePixelRatio(bron.devicePixelRatio())
        wit.fill(Qt.GlobalColor.transparent)
        q = QPainter(wit)
        q.drawPixmap(0, 0, bron)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        q.fillRect(wit.rect(), QColor(K["accent_tekst"]))
        q.end()
        uit.addPixmap(wit)
    return uit if not uit.isNull() else ic


class GeenDubbel:
    """Een dubbelklik is één klik: de tweede klik doet niets. Anders sloeg 'Volgende' in Welkom een pagina over, ging
    een schakelaar aan én uit, of startte 'Openen' een app twee keer (U530). (Zoals Rij, U332.)"""

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        e.accept()   # niet opnieuw indrukken: dan volgt er bij loslaten ook geen tweede 'clicked'


class Knop(GeenDubbel, QPushButton):
    """Knop in de BugOS-stijl. soort: "hoofd" (rood), "gewoon", "stil" of "rand"."""

    def __init__(self, tekst: str, soort: str = "gewoon", icoon: str | None = None, groot: bool = False):
        super().__init__(tekst)
        self.setProperty("soort", soort)
        if groot:
            self.setProperty("groot", "true")
        if icoon and icoon.startswith("lijn:"):
            self.setIcon(lijn_icoon(icoon[5:], "accent_tekst" if soort == "hoofd" else "tekst", 18, gekozen=None))
            self.setIconSize(QSize(18, 18))
        elif icoon:
            ic = bugos_pictures.icon(icoon)
            self.setIcon(wit_icoon(ic, 18) if soort == "hoofd" else ic)
            self.setIconSize(QSize(18, 18))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Rustig en compact zoals Windows 11, maar ruim boven de 24 px die je minstens moet kunnen raken. Met
        # 'Grote letters' groeit de knop mee (px), anders zat de grote letter klem.
        self.setMinimumHeight(bugos_ui.px(KNOP_GROOT if groot else KNOP_HOOGTE))
        bugos_ui.focus_ring_volgen(self)   # (the keyboard focus ring, once this is a main button)

    def initStyleOption(self, option) -> None:  # noqa: N802 (Qt name)
        super().initStyleOption(option)
        state = QStyle.StateFlag
        if self.property("soort") == "stil" and not option.icon.isNull() and not option.state & state.State_On:
            # Its words are grey, and clearer while you point at it or press it (the style sheet). The icon goes with them.
            option.icon = bugos_ui.icon_like_words(
                option.icon, "tekst" if option.state & (state.State_MouseOver | state.State_Sunken) else "tekst2")


def aligned(button: Knop) -> Knop:
    """A quiet button whose icon lines up with the text above and below it, also with the focus ring ('Website' on an app's page)."""
    button.setStyleSheet("QPushButton { padding-left: 2px; padding-right: 10px; }"
                         "QPushButton[ring=\"true\"] { padding-left: 1px; padding-right: 9px; }")
    return button


class StreepKnop(QPushButton):
    """Een keuze of tabje (checkable). Gekozen: een korte, ronde rode streep onderaan in het midden, zoals de tabjes
    in Windows 11. (Een rand onderaan in CSS buigt bij ronde hoeken mee omhoog, een 'glimlach'.) De streep haalt
    3:1 tegen het zachtrode vlak, dus je ziet de keuze ook zonder kleur te zien."""

    STREEP = (20, 3)   # breedte en hoogte in px

    def __init__(self, tekst: str = "", naam: str = ""):
        super().__init__(tekst)
        if naam:
            self.setObjectName(naam)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, e) -> None:  # noqa: N802
        super().paintEvent(e)
        if not self.isChecked():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(K["accent" if self.isEnabled() else "text_off"]))
        b, h = self.STREEP
        b = min(b, max(8, self.width() - 16))
        p.drawRoundedRect(QRectF((self.width() - b) / 2, self.height() - h - 2, b, h), h / 2, h / 2)
        p.end()


def hoofdknop(tekst: str) -> Knop:
    return Knop(tekst, "hoofd", groot=True)


def gewone_knop(tekst: str) -> Knop:
    return Knop(tekst, "gewoon")


class Segment(QFrame):
    """A small segmented choice ('Standard | Scientific', 'DEG | RAD'): one of a few, the chosen one lifted.

    gekozen(int) fires when the user picks another part; zet(i) chooses without firing."""

    gekozen = Signal(int)

    def __init__(self, teksten: list[str], gekozen_nr: int = 0, uitleg: str = ""):
        super().__init__()
        self.setObjectName("segment")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(0)
        self.uitleg = uitleg
        self.knoppen: list[QPushButton] = []
        for tekst in teksten:
            self.voeg_toe(tekst)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.zet(gekozen_nr)

    def voeg_toe(self, tekst: str) -> QPushButton:
        """One more part at the end (for a window that adds its pages one by one)."""
        n = len(self.knoppen)
        k = QPushButton(tekst)
        k.setCheckable(True)
        k.setAutoExclusive(True)
        k.setCursor(Qt.CursorShape.PointingHandCursor)
        k.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        k.setAccessibleName(f"{self.uitleg}: {tekst}" if self.uitleg else tekst)
        k.clicked.connect(lambda _c=False: self._klik(n))
        self.layout().addWidget(k)
        self.knoppen.append(k)
        return k

    def nummer(self) -> int:
        return next((i for i, k in enumerate(self.knoppen) if k.isChecked()), 0)

    def zet(self, i: int) -> None:
        if 0 <= i < len(self.knoppen):
            self.knoppen[i].setChecked(True)

    def _klik(self, i: int) -> None:
        self.gekozen.emit(i)


def lijn() -> QFrame:
    f = QFrame()
    f.setObjectName("lijn")
    return f


class Kaart(QFrame):
    """Een wit (of donker) vlak met afgeronde hoeken."""

    def __init__(self, soort: str = "true", marge: int = 20, ruimte: int = 12, richting: str = "v"):
        super().__init__()
        self.setProperty("kaart", soort)
        self.lay = QVBoxLayout(self) if richting == "v" else QHBoxLayout(self)
        self.lay.setContentsMargins(marge, marge, marge, marge)
        self.lay.setSpacing(ruimte)


class IcoonChip(QWidget):
    """Pictogram op een afgerond, gekleurd tegeltje (zoals op een telefoon).

    vol=True  -> stevige kleur met een wit symbool (standaard)
    vol=False -> zachte tint met het pictogram in eigen kleuren
    """

    TEKENS = ("vink", "uitroep", "kruis")

    def __init__(self, icoon: str, tint: str = "rood", maat: int = 44, icoon_maat: int | None = None,
                 vol: bool = True):
        super().__init__()
        self.teken = icoon if icoon in self.TEKENS else ""
        self.lijn = icoon[5:] if icoon.startswith("lijn:") else ""
        self.icoon = QIcon() if (self.teken or self.lijn) else bugos_pictures.icon(icoon) or QIcon.fromTheme("application-x-executable")
        self.neutraal = tint == "neutraal"
        self.tint = QColor(K["tekst2"]) if self.neutraal else QColor(TINTEN.get(tint, tint))
        self.vol = vol
        self.icoon_maat = icoon_maat or int(maat * (0.5 if vol else 0.62))
        self.setFixedSize(maat, maat)

    def thema_veranderd(self) -> None:
        # Een neutraal tegeltje heeft de grijze tekstkleur van het thema: die verschilt tussen licht en donker.
        if self.neutraal:
            self.tint = QColor(K["tekst2"])

    def _wit(self, m: int) -> QPixmap:
        dpr = self.devicePixelRatioF()
        bron = self.icoon.pixmap(QSize(m, m), dpr)
        if bron.isNull() or bron.width() == 0:
            return bron
        wit = QPixmap(bron.size())
        wit.setDevicePixelRatio(bron.devicePixelRatio())
        wit.fill(Qt.GlobalColor.transparent)
        q = QPainter(wit)
        q.drawPixmap(0, 0, bron)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        q.fillRect(wit.rect(), QColor("#FFFFFF"))
        q.end()
        return wit

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        pad = QPainterPath()
        pad.addRoundedRect(r, r.width() * 0.3, r.width() * 0.3)
        m = self.icoon_maat
        x = (self.width() - m) / 2
        dpr = self.devicePixelRatioF()
        off = not self.isEnabled()
        if off and not self.neutraal:
            p.setOpacity(0.4)
        if self.vol and not self.neutraal:
            verloop = QLinearGradient(0, 0, 0, r.height())
            verloop.setColorAt(0, self.tint.lighter(118))
            verloop.setColorAt(1, self.tint)
            p.fillPath(pad, verloop)
            if self.teken:
                self._teken(p, r)
                return
            if self.lijn:
                p.drawPixmap(QRectF(x, x, m, m), lijn_pixmap(self.lijn, "#FFFFFF", int(m * dpr), 2.2), QRectF())
                return
            wit = self._wit(m)
            if not wit.isNull():
                p.drawPixmap(QRectF(x, x, m, m), wit, QRectF())
        else:
            if self.neutraal:
                p.fillPath(pad, QColor(K["knop"]))
            else:
                achter = QColor(self.tint)
                achter.setAlphaF(0.22 if bugos_ui.DONKER else 0.13)
                p.fillPath(pad, achter)
            if self.lijn:
                glyph = QColor(K["text_off" if off else "tekst2"]) if self.neutraal else self.tint
                p.drawPixmap(QRectF(x, x, m, m), lijn_pixmap(self.lijn, glyph, int(m * dpr), 2.0), QRectF())
            else:
                self.icoon.paint(p, int(x), int(x), m, m, mode=QIcon.Mode.Disabled if off else QIcon.Mode.Normal)

    def _teken(self, p: QPainter, r: QRectF) -> None:
        """Strakke eigen tekens: vinkje, uitroepteken of kruis (wit)."""
        w = r.width()
        pen = QPen(QColor("#FFFFFF"), max(2.0, w * 0.085))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx, cy = r.center().x(), r.center().y()
        if self.teken == "vink":
            p.drawPolyline([QPointF(cx - w * 0.2, cy + w * 0.01), QPointF(cx - w * 0.05, cy + w * 0.16),
                            QPointF(cx + w * 0.22, cy - w * 0.14)])
        elif self.teken == "kruis":
            d = w * 0.16
            p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            p.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))
        else:
            p.drawLine(QPointF(cx, cy - w * 0.2), QPointF(cx, cy + w * 0.04))
            p.setBrush(QColor("#FFFFFF"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy + w * 0.19), w * 0.055, w * 0.055)


class Chip(QLabel):
    """Klein label met een kleurtje, bijv. 'Aanbevolen' of 'Werkt'."""

    def __init__(self, tekst: str, soort: str = "accent"):
        super().__init__(tekst)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.soort = soort
        self.thema_veranderd()
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def thema_veranderd(self) -> None:
        """Kleuren zetten (bij het maken, en opnieuw bij een wissel van licht/donker: zie bugos_ui.zet_thema)."""
        voor, achter = {
            "accent": (K["accent_gekozen"], K["accent_zacht"]), "goed": (K["goed"], K["goed_zacht"]),
            "let_op": (K["let_op"], K["let_op_zacht"]), "fout": (K["fout"], K["fout_zacht"]),
            "grijs": (K["tekst2"], K["knop"]),
        }.get(self.soort, (K["accent_gekozen"], K["accent_zacht"]))
        self.setStyleSheet(f"background:{achter};color:{voor};border-radius:10px;padding:3px 10px;"
                           f"font-size:{bugos_ui.px(12)}px;font-weight:600;")


def for_once(menu: QMenu) -> QMenu:
    """A menu that is made for one time (a right click, a "…" button) goes away when it closes. Without this a QMenu stays in memory
    for as long as its parent is there (B420). Not for a part of another menu: that closes and opens again."""
    menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    return menu


class _OpenRow(QStyledItemDelegate):
    """A row of an open drop-down list. The one that you are on looks like the entry of a menu, not like the chosen row of a list: its icon
    stays as it is."""

    def initStyleOption(self, option, index) -> None:  # noqa: N802 (Qt name)
        super().initStyleOption(option, index)
        if option.state & QStyle.StateFlag.State_Selected and not option.icon.isNull():
            picture = option.icon.pixmap(option.decorationSize, option.widget.devicePixelRatioF())
            option.icon = QIcon(picture)
            option.icon.addPixmap(picture, QIcon.Mode.Selected)


class DropDown(QComboBox):
    """A drop-down list ("Paper", "File type"). The style sheet gives the place of the arrow a size of its own, and then Qt draws
    no arrow there: without one it looked like a text field, and you did not know that you could choose (B676).

    A screen reader hears what the list is for from the label beside it (setBuddy), or else from setAccessibleName."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # Qt paints the rows of an open list as a menu of its own, which hardly showed the row that you are on. With this delegate the
        # style sheet gives them the look of BugOS's menus (B692).
        self.setItemDelegate(_OpenRow(self))
        self.setIconSize(QSize(bugos_ui.px(16), bugos_ui.px(16)))
        self._name = QLabel("", self)   # heard, never seen
        self._name.hide()

    def setAccessibleName(self, name: str) -> None:  # noqa: N802 (Qt name)
        """On Linux Qt tells a screen reader the value of a list ("A4") in place of this name, and leaves what the list is for to the
        labels that belong to it (B689). So the name goes to a label too, and to the field of a list that you can type in."""
        super().setAccessibleName(name)
        self._name.setAccessibleName(name)
        if self.lineEdit() is not None:
            self.lineEdit().setAccessibleName(name)

    def showEvent(self, e) -> None:  # noqa: N802
        """With a label of its own on the screen the list needs no other one: you would hear the name twice."""
        super().showEvent(e)
        self._name.setBuddy(None)
        if not QAccessible.queryAccessibleInterface(self).relations(QAccessible.RelationFlag.Label):
            self._name.setBuddy(self)
            # In Python (not in Qt) setBuddy makes the label the parent of the list, and this label is inside the list. In that circle
            # PySide 6.12 went around for ever at the next view() or lineEdit().
            self.setParent(self.parentWidget())

    def initStyleOption(self, option) -> None:  # noqa: N802
        """What is painted: a value that does not fit ends in "…". (Qt cuts it off.)"""
        super().initStyleOption(option)
        room = self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxEditField, self).width()
        if not option.currentIcon.isNull():
            room -= option.iconSize.width() + 4
        option.currentText = self.fontMetrics().elidedText(option.currentText, Qt.TextElideMode.ElideRight, room - 2)

    def paintEvent(self, e) -> None:  # noqa: N802
        super().paintEvent(e)
        size = bugos_ui.px(16)
        p = QPainter(self)
        lijn_icoon("onder", "tekst2", gekozen=None).paint(p, self.width() - size - 12, (self.height() - size) // 2, size, size,
                                                          mode=QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled)
        p.end()

    def wheelEvent(self, e) -> None:  # noqa: N802
        """On a page that scrolls the wheel is for the page: it does not choose something else on its way."""
        around = self.parentWidget()
        while around is not None and not isinstance(around, QScrollArea) and not around.isWindow():
            around = around.parentWidget()
        if isinstance(around, QScrollArea):
            e.ignore()
        else:
            super().wheelEvent(e)


def announce(widget: QWidget, text: str) -> None:
    """Let the screen reader say a message that appears by itself, like the result of a button. (Qt on Linux does pass this
    event on, and not an Alert: B405.) After the running code: the message is on the screen by then, or it is not and nobody
    has to hear it, and a change of the focus does not cut it off."""
    if text:
        QTimer.singleShot(0, widget, lambda: widget.isVisible() and QAccessible.updateAccessibility(
            QAccessibleAnnouncementEvent(widget, text)))


class FilterList(QListWidget):
    """A list in which rows can be hidden (what you searched for does not match, a section is folded).

    Qt's own list then tells the screen reader about another row than the one you are on: it counts without the hidden
    rows, and that number is looked up with them (still so in Qt 6.12). So this list tells it itself (B406)."""

    def currentChanged(self, current, previous) -> None:  # noqa: N802
        QAbstractItemView.currentChanged(self, current, previous)   # past QListView, which adds only that event
        if current.isValid() and self.hasFocus():
            self._tell(QAccessible.Event.Focus, current)

    def selectionChanged(self, selected, deselected) -> None:  # noqa: N802
        for event, rows in ((QAccessible.Event.SelectionAdd, selected), (QAccessible.Event.SelectionRemove, deselected)):
            for index in rows.indexes()[:1]:
                self._tell(event, index)
        QAbstractItemView.selectionChanged(self, selected, deselected)

    def _tell(self, kind, index) -> None:
        if QAccessible.isActive():
            event = QAccessibleEvent(self, kind)
            event.setChild(index.row())
            QAccessible.updateAccessibility(event)


class RowRing:
    """For a tree or a list with columns, before QTreeView or QTreeWidget: the keyboard's ring is around the whole row that you are on (B710).
    Qt itself draws a frame around one cell, or around the row, but then also after a click (setAllColumnsShowFocus, B683)."""

    row_corner = 8.0

    def row_place(self, row: QRect) -> QRectF:
        """The surface of a row, with the ring on its edge. row: what drawRow gets."""
        columns = self.header()
        left = min((columns.sectionViewportPosition(k) for k in range(columns.count()) if not columns.isSectionHidden(k)), default=0)
        return QRectF(left + 2, row.top() + 1, columns.length() - 4, row.height() - 2)

    def row_chosen(self, index: QModelIndex) -> bool:
        chosen = self.selectionModel()
        return chosen is not None and chosen.isRowSelected(index.row(), index.parent())

    def drawRow(self, p: QPainter, option, index: QModelIndex) -> None:  # noqa: N802
        super().drawRow(p, option, index)
        if not self.hasFocus() or index.siblingAtColumn(0) != self.currentIndex().siblingAtColumn(0):
            return
        here = QStyleOptionViewItem(option)
        here.state |= QStyle.StateFlag.State_HasFocus
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bugos_ui.paint_item_ring(p, here, self.row_place(option.rect), self.row_corner, chosen=self.row_chosen(index))
        p.restore()

    def currentChanged(self, current: QModelIndex, previous: QModelIndex) -> None:  # noqa: N802
        super().currentChanged(current, previous)
        for index in (current, previous):      # (Qt paints only one cell again)
            self.paint_row_again(index)

    def paint_row_again(self, index: QModelIndex) -> None:
        at = self.visualRect(index)
        self.viewport().update(0, at.top(), self.viewport().width(), at.height())


class Rows(RowRing):
    """The same, and every row has one surface from end to end: a calm one under the mouse, and the one that says it is chosen. (Qt gives the
    arrow in front of a row and each of its cells a surface of its own: round corners then show what lies behind them.)"""

    chosen_surface = "accent_zacht"

    def __init__(self, *args) -> None:
        super().__init__(*args)
        self.setMouseTracking(True)
        self._pointed = QPersistentModelIndex()

    def paint_surface(self, p: QPainter, place: QRectF, index: QModelIndex, chosen: bool) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(bugos_ui.row_colors(chosen)[self.chosen_surface if chosen else "knop"]))
        p.drawRoundedRect(place, self.row_corner, self.row_corner)

    def drawRow(self, p: QPainter, option, index: QModelIndex) -> None:  # noqa: N802
        chosen = self.row_chosen(index)
        if chosen or index.siblingAtColumn(0) == self._pointed:
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.paint_surface(p, self.row_place(option.rect), index, chosen)
            p.restore()
        super().drawRow(p, option, index)

    def viewportEvent(self, e: QEvent) -> bool:  # noqa: N802
        if e.type() == QEvent.Type.MouseMove:
            self._point_at(self.indexAt(e.position().toPoint()))
        elif e.type() == QEvent.Type.Leave:
            self._point_at(QModelIndex())
        return super().viewportEvent(e)

    def scrollContentsBy(self, dx: int, dy: int) -> None:  # noqa: N802
        super().scrollContentsBy(dx, dy)
        if self._pointed.isValid():      # (the wheel: another row under the same mouse)
            self._point_at(self.indexAt(self.viewport().mapFromGlobal(QCursor.pos())))

    def _point_at(self, index: QModelIndex) -> None:
        index = index.siblingAtColumn(0)
        if index != self._pointed:
            before, self._pointed = self._pointed, QPersistentModelIndex(index)
            for row in (before, self._pointed):
                self.paint_row_again(QModelIndex(row))


class Tree(Rows, QTreeView):
    """BugOS's QTreeView: a list with columns, or one with folders that open."""


class TreeList(Rows, QTreeWidget):
    """BugOS's QTreeWidget."""


class Banner(QFrame):
    """Een meldingsbalk: info, goed, let_op of fout."""

    def __init__(self, tekst: str = "", soort: str = "info"):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(12)
        self.teken = QLabel()
        self.tekst = label("", narrowest=bugos_ui.px(LONG_WORD))
        lay.addWidget(self.teken, 0, Qt.AlignmentFlag.AlignTop)
        lay.addWidget(self.tekst, 1)
        self.zet(tekst, soort, say=False)   # (a text that is there from the start belongs to the page)

    def _kleuren(self) -> None:
        """Kleuren en teken bij self.soort (ook opnieuw bij een wissel van licht/donker)."""
        voor, achter, icoon = {
            "info": (K["tekst"], K["knop"], "dialog-information"),
            "goed": (K["goed"], K["goed_zacht"], "emblem-success"),
            "let_op": (K["let_op"], K["let_op_zacht"], "dialog-warning"),
            "fout": (K["fout"], K["fout_zacht"], "dialog-error"),
            # Bezig is geen fout: rustig grijs, zoals 'info' (C-11). Het rood-roze van de accentkleur las als een
            # foutmelding ('VLC wordt geïnstalleerd' in een rode balk). Gewone tekst op 'knop' haalt ruim 4,5:1 (U282).
            "bezig": (K["tekst"], K["knop"], "view-refresh"),
        }.get(self.soort, (K["tekst"], K["knop"], "dialog-information"))
        self.setStyleSheet(f"QFrame{{background:{achter};border-radius:12px;}} QLabel{{color:{voor};font-size:{bugos_ui.px(14)}px;}}")
        self.teken.setPixmap(QIcon.fromTheme(icoon).pixmap(20, 20))

    def thema_veranderd(self) -> None:
        # Alleen de kleuren: de tekst blijft, en de schermlezer hoeft het niet nog eens te zeggen.
        self._kleuren()

    def zet(self, tekst: str, soort: str = "info", say: bool = True) -> None:
        self.soort = soort
        self._kleuren()
        tekst = visible_name(tekst)   # it can have a file name in it (B128)
        # De schermlezer zegt het ook ('VLC is verwijderd', 'lukte niet'): anders bleef Orca stil (U482). Not again when a
        # page only refreshes, and not each step of something that is busy.
        if say and soort != "bezig" and not (self.isVisible() and tekst == self.tekst.text()):
            announce(self, tekst)
        self.tekst.setText(tekst)
        self.setVisible(bool(tekst))
        self.setAccessibleName(tekst)


class Schuif(GeenDubbel, QAbstractButton):
    """Een echte aan/uit-schuifschakelaar (met een vloeiende beweging)."""

    def __init__(self, aan: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(aan)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(*SCHUIF_MAAT)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        bugos_ui.ring_around(self, bugos_ui.RING_PILL)   # (on its edge you do not see it when the switch is on)
        self._stand = 1.0 if aan else 0.0
        self._anim = QPropertyAnimation(self, b"stand", self)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._beweeg)

    def _beweeg(self, aan: bool) -> None:
        self._anim.stop()
        self._anim.setDuration(bugos_ui.motion_time(170))
        self._anim.setStartValue(self._stand)
        self._anim.setEndValue(1.0 if aan else 0.0)
        self._anim.start()

    def _get(self) -> float:
        return self._stand

    def _set(self, w: float) -> None:
        self._stand = w
        self.update()

    stand = Property(float, _get, _set)

    def showEvent(self, e) -> None:  # noqa: N802
        # Een schermlezer moet weten wát je aan- of uitzet. Heeft niemand een naam gegeven, neem dan
        # de eerste tekst die ernaast staat (de titel van de regel of het tegeltje).
        ouder = self.parentWidget()
        if not self.accessibleName() and ouder is not None:
            naast = ouder.findChildren(QLabel, "", Qt.FindChildOption.FindDirectChildrenOnly)
            tekst = next((x.text() for x in naast if x.text()), "")
            if tekst:
                self.setAccessibleName(tekst)
        super().showEvent(e)

    def zet_stil(self, aan: bool) -> None:
        """Zet de stand zonder signaal (bijv. bij het inlezen)."""
        self._anim.stop()   # een lopende schuif-animatie zou anders de oude stand tekenen (U184)
        self.blockSignals(True)
        self.setChecked(aan)
        self.blockSignals(False)
        self._set(1.0 if aan else 0.0)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(*SCHUIF_MAAT)

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        uit, aan = QColor(K["schuif_uit"]), QColor(K["accent"])
        s = self._stand
        baan = QColor(int(uit.red() + (aan.red() - uit.red()) * s), int(uit.green() + (aan.green() - uit.green()) * s),
                      int(uit.blue() + (aan.blue() - uit.blue()) * s))
        if not self.isEnabled():
            baan.setAlphaF(0.45)
        r = QRectF(1, 1, w - 2, h - 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(baan)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = h - 6
        x = 3 + (w - 6 - d) * s
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawEllipse(QRectF(x, 3.6, d, d))
        p.setBrush(QColor(K["accent_tekst"]))   # (white was hardly to be seen on the light accent of a contrast theme, B397)
        p.drawEllipse(QRectF(x, 3, d, d))


class SchakelRij(QFrame):
    """Een regel met titel, uitleg en rechts een schuifschakelaar."""

    omgezet = Signal(bool)

    def __init__(self, naam: str, tekst: str, aan: bool, icoon: str | None = None, tint: str = "rood"):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(14)
        if icoon:
            lay.addWidget(IcoonChip(icoon, tint, 40), 0, Qt.AlignmentFlag.AlignTop)
        blok = QVBoxLayout()
        blok.setSpacing(3)
        blok.addWidget(label(naam, "kop3"))
        blok.addWidget(label(tekst, "klein"))
        lay.addLayout(blok, 1)
        self.schuif = Schuif(aan)
        self.schuif.setAccessibleName(naam)
        self.schuif.toggled.connect(self.omgezet.emit)
        lay.addWidget(self.schuif, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        e.accept()   # one click, as on the switch itself

    def mousePressEvent(self, e) -> None:  # noqa: N802
        e.accept()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        """A click anywhere on the row flips the switch."""
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()) and self.schuif.isEnabled():
            self.schuif.click()
        e.accept()


class Schakelaar(SchakelRij):
    """Oude naam (voor bestaande code): een kaart met uitleg en een schuif."""

    def __init__(self, naam: str, tekst: str, aan: bool):
        super().__init__(naam, tekst, aan)
        self.setProperty("kaart", "true")

    def zet(self, aan: bool) -> None:
        self.schuif.zet_stil(aan)


class _LijnWacht(QObject):
    """Ziet een regel in een Groep verschijnen of verdwijnen, en zet dan de lijntjes goed."""

    def eventFilter(self, obj, e):  # noqa: N802
        if e.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            groep = obj.parentWidget()
            if isinstance(groep, Groep):
                groep.lijnen_bijwerken()
        return False


_WACHT: _LijnWacht | None = None


class Groep(Kaart):
    """Een kaart met regels onder elkaar, gescheiden door dunne lijntjes. Een lijntje staat er alleen tussen twee
    regels die je ziet: een verborgen regel (bijv. 'Kabel' zonder kabel) laat geen lege strook met een streep achter.
    Without a row to see (the page still waits for its data) there is no card yet: it was a thin line (B698)."""

    def __init__(self):
        super().__init__("", marge=0, ruimte=0)

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.LayoutRequest:   # something came, went, or was hidden
            row = any(not w.isHidden() for i in range(self.lay.count()) if (w := self.lay.itemAt(i).widget()) is not None)
            if row != (self.property("kaart") == "true"):
                self.setProperty("kaart", "true" if row else "")
                self.style().unpolish(self)
                self.style().polish(self)
                # Room for the border, as every card has. Without this Qt gives it at the first change of theme: the open page jumped (B741).
                QCoreApplication.sendEvent(self, QEvent(QEvent.Type.StyleChange))
        return super().event(e)

    def voeg(self, w: QWidget) -> QWidget:
        if self.lay.count():
            self.lay.addWidget(lijn())
        self.lay.addWidget(w)
        self.watch(w)
        return w

    def watch(self, w: QWidget) -> None:
        """Keep the separators right when 'w' shows or hides (a row, or a line of text put in the card's layout)."""
        global _WACHT
        if _WACHT is None:
            _WACHT = _LijnWacht()
        w.installEventFilter(_WACHT)
        self.lijnen_bijwerken()

    def lijnen_bijwerken(self) -> None:
        eerder = False          # staat er boven dit punt al een zichtbare regel?
        wachtend = None         # het laatste lijntje sinds die regel
        for i in range(self.lay.count()):
            w = self.lay.itemAt(i).widget()
            if w is None:
                continue
            if w.objectName() == "lijn":
                w.setVisible(False)
                wachtend = w
                continue
            if w.isHidden():
                continue
            if eerder and wachtend is not None:
                wachtend.setVisible(True)
            eerder, wachtend = True, None


class Tegel(GeenDubbel, QPushButton):
    """Een grote klikbare tegel: pictogram (op een gekleurd tegeltje), naam en uitleg."""

    def __init__(self, icoon: str, naam: str, tekst: str, actie: Callable[[], None],
                 zoekwoorden: str = "", tint: str = "rood"):
        super().__init__()
        self.setObjectName("tegel")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Vaste hoogte: ruimte voor de naam en twee regels uitleg (niets wordt afgeknipt).
        self.setFixedHeight(bugos_ui.px(102))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.zoektekst = zoeksleutel(f"{naam} {tekst} {zoekwoorden}")
        self.setAccessibleName(naam)
        self.setAccessibleDescription(tekst)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(14)
        chip = IcoonChip(icoon, "neutraal", 44, vol=False)
        lay.addWidget(chip, 0, Qt.AlignmentFlag.AlignTop)
        blok = QVBoxLayout()
        blok.setSpacing(2)
        kop = label(naam, "kop3", wrap=False)
        sub = label(tekst, "klein")
        blok.addWidget(kop)
        blok.addWidget(sub)
        blok.addStretch(1)
        lay.addLayout(blok, 1)
        for w in (chip, kop, sub):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.clicked.connect(actie)

    def past_bij(self, zoek: str) -> bool:
        return all(woord in self.zoektekst for woord in zoeksleutel(zoek).split())


class KeuzeKaart(GeenDubbel, QPushButton):
    """Een grote kaart die je kunt aanklikken om iets te kiezen."""

    def __init__(self, inhoud: QWidget):
        super().__init__()
        self.setObjectName("keuze")
        bugos_ui.ring_around(self, 12)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Kaarten naast elkaar worden even hoog (de hoogste wint).
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinimumSize)
        lay.addWidget(inhoud)
        inhoud.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        # Een schermlezer ziet alleen de knop, niet de tekst erin: geef hem de eerste tekst als naam
        # (bijv. "Donker" of de naam van de USB-stick) en de rest als uitleg.
        teksten = [x.text() for x in inhoud.findChildren(QLabel) if x.text()]
        if teksten:
            self.setAccessibleName(teksten[0])
            self.setAccessibleDescription(" · ".join(teksten[1:]))

    def resizeEvent(self, e) -> None:  # noqa: N802
        """De hoogte volgt de breedte: een uitleg van twee of drie regels past er altijd in (ook bij 150 %).
        (Een QPushButton geeft de hoogte van een afgebroken tekst niet door aan zijn ouder.)"""
        super().resizeEvent(e)
        lay = self.layout()
        if lay is None or not lay.hasHeightForWidth():
            return
        if not hasattr(self, "_eigen_min"):
            self._eigen_min = self.minimumHeight()          # bijv. 112 uit keuze_kaart()
            lay.setSizeConstraint(QVBoxLayout.SizeConstraint.SetNoConstraint)
        nodig = max(self._eigen_min, lay.totalHeightForWidth(self.width()))
        if nodig != self.minimumHeight():
            self.setMinimumHeight(nodig)
