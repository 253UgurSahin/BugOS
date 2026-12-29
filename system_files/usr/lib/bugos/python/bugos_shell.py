"""De schil van bugos_ui: het venster van een BugOS-app met zijbalk, pagina's, regels, meldingen en knoppenbalk.

Apps halen dit uit bugos_ui (from bugos_ui import Venster, Pagina, Rij ...); dit bestand hoort daarbij.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAccessible, QColor, QIcon
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractSlider, QAccessibleWidget, QBoxLayout, QComboBox, QDialog, QFrame, QGraphicsDropShadowEffect,
    QGridLayout, QHBoxLayout, QLabel, QLayout, QLineEdit, QMenu, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout,
    QWidget,
)

import bugos_pictures
import bugos_ui  # DONKER via de module lezen: maak_app zet hem pas als de app start
from bugos_base import platte_tip, visible_name
from bugos_pages import ZIJBALK_FOLDED, Zijbalk, Zoekveld, logo_icoon, sectie
from bugos_ui import LIJN, lijn_icoon, schermmaat, t
from bugos_widgets import LONG_WORD, Groep, IconLabel, Knop, Schuif, Segment, announce, label


# ================================================================== schil ===
# Eén schil voor alle BugOS-apps: links de naam van de app en de onderdelen,
# rechts pagina's met een vaste leesbreedte, overal dezelfde regels, meldingen
# en knoppenbalk. Zo zien Bestanden, Instellingen en Taakbeheer er hetzelfde uit.

LEESBREEDTE = 880      # breder wordt de inhoud van een pagina niet: dat leest rustiger
ZIJBALK_BREEDTE = 248
RIJ_SPELING = 24        # px: een gestapelde Rij gaat pas weer naast elkaar met zoveel ruimte over (tegen schommelen)


def app_kop(naam: str) -> QWidget:
    """De naam van de app bovenin de zijbalk, met het beestje er klein voor."""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(8, 0, 0, 6)
    lay.setSpacing(10)
    beeld = QLabel()
    bugos_ui.zet_label_icoon(beeld, logo_icoon, 22)   # volgt licht/donker, ook na een wissel (A-03)
    beeld.setFixedSize(22, 22)
    lay.addWidget(beeld)
    lay.addWidget(label(naam, "appnaam", wrap=False), 1)
    return w


def app_naam_label(naam: str = "") -> QLabel:
    """The app's name next to the ≡ menu, top left: the same letters in every app (docs/BRAND.md). Without a name, the
    name from the app's .desktop file (maak_app keeps it), so it is the same as in the start menu."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    naam = naam or (str(app.property("bugos_app_name") or "") if app is not None else "")
    lab = label(naam, "appnaam", wrap=False)
    lab.setObjectName("appnaam")
    return lab


def ronde_knop(icoon_naam: str, tip: str, klein: bool = False) -> QPushButton:
    """Een rond knopje met alleen een icoontje (terug, vooruit, meer…)."""
    k = QPushButton()
    k.setObjectName("rond_klein" if klein else "rond")
    k.setIcon(lijn_icoon(icoon_naam, "tekst2" if klein else "tekst", 20, row_button=True))     # (red while it is on)
    k.setIconSize(QSize(20, 20))
    k.setToolTip(platte_tip(tip))
    k.setAccessibleName(tip)
    k.setCursor(Qt.CursorShape.PointingHandCursor)
    return k


class _MenuKnop(QPushButton):
    """The ≡ button. Like every button it shows its focus ring only when you reach it with the keyboard, not when the
    window opens and Qt hands it the focus because it is the first thing in the window (bugos_ui, 'focus ring')."""


def menu_knop(menu: QMenu, tip: str = "") -> QPushButton:
    """The menu button with three lines: top left in every own BugOS app, the same place each time (step 3).

    Everything an app does that has no button of its own lives in this menu, with its shortcut."""
    k = _MenuKnop()
    k.setObjectName("appmenu")
    k.setIcon(lijn_icoon("menu", "tekst", 18, gekozen=None))
    k.setIconSize(QSize(18, 18))
    tip = tip or t("Menu", "Menu")
    k.setToolTip(platte_tip(tip))
    k.setAccessibleName(tip)
    k.setCursor(Qt.CursorShape.PointingHandCursor)
    k.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    k.menu_ = menu

    def open_menu() -> None:
        menu.popup(k.mapToGlobal(k.rect().bottomLeft()))

    k.clicked.connect(open_menu)
    return k


class Rij(QFrame):
    """Eén regel in een kaart: icoontje, naam, een regel uitleg, en rechts een schuifje, knop of pijltje.

    klikbaar=True: de hele regel is een knop (muis, Enter of spatie) en geeft 'geklikt'.
    Otherwise a click anywhere on the row is for the one thing on the right that it is about: it flips the switch, opens the
    list or opens the '…' menu (row_target). Not for the keyboard: Tab already goes to that switch or button.
    Is de regel te smal (klein venster, 150 %, grote letters), dan gaan de knoppen of keuzes rechts onder de tekst,
    zoals een instellingenkaart in Windows 11. Getallen (Taakbeheer) blijven altijd rechts staan, onder hun kopjes."""

    geklikt = Signal()
    STAPELBAAR = True   # False: wat rechts staat, gaat nooit onder de tekst

    def __init__(self, icoon_naam: str | QIcon, titel_tekst: str, uitleg_tekst: str = "",
                 rechts: QWidget | None = None, klikbaar: bool = False, pijl: bool | None = None, hoogte: int = 60):
        super().__init__()
        self.setObjectName("rij")
        self.setProperty("klikbaar", "true" if klikbaar else "false")
        if klikbaar:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(hoogte)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 12, 8)
        lay.setSpacing(14)
        self.icoon = IconLabel()
        self.icoon.setFixedSize(24, 24)
        self.icoon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zet_icoon(icoon_naam)
        lay.addWidget(self.icoon, 0, Qt.AlignmentFlag.AlignVCenter)
        blok = QVBoxLayout()
        blok.setSpacing(1)
        self.titel = label(titel_tekst, "rij", wrap=False)
        self.uitleg = label(uitleg_tekst, "klein")
        blok.addWidget(self.titel)
        blok.addWidget(self.uitleg)
        lay.addLayout(blok, 1)
        self.uitleg.setVisible(bool(uitleg_tekst))
        self.rechts = rechts
        if rechts is not None:
            lay.addWidget(rechts, 0, Qt.AlignmentFlag.AlignVCenter)
            self._name_right()
            if getattr(rechts, "knoppen", None):
                rechts.setAccessibleDescription(uitleg_tekst)
        self.rechts = rechts
        self.pijl = None
        if pijl is None:
            pijl = klikbaar and rechts is None
        if pijl:
            self.pijl = IconLabel()
            bugos_ui.zet_label_icoon(self.pijl, lijn_icoon("rechts", "tekst3", 16, gekozen=None), 16)
            lay.addWidget(self.pijl, 0, Qt.AlignmentFlag.AlignVCenter)
        self._gestapeld = False
        self.badge = None   # a small label after the title (Settings: Beta), see add_badge
        # True: what is on the right always goes under the text, also on a wide page. For wide choices (five long
        # labels) that would otherwise squeeze the explanation into a narrow column of many short lines.
        self.always_below = False
        if self._kan_stapelen():
            # Anders legt de layout de breedte van één regel vast als minimum, en wordt de regel nooit smaller.
            lay.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)

    def row_target(self) -> QWidget | None:
        """What a click on the row itself is for: the only switch, drop-down list or button that opens a menu (property
        'row_opens') on the right. Two of them, a button that does something at once ("Remove"), or something that is
        off or hidden: a click on the row does nothing."""
        r = self.rechts
        if r is None or r.isHidden() or self.property("klikbaar") == "true":
            return None
        around = [w for w in (r, *r.findChildren(QWidget)) if isinstance(w, (QAbstractButton, QComboBox, QAbstractSlider))
                  and w.isVisibleTo(self) and not isinstance(w.parentWidget(), QComboBox)]
        if len(around) != 1 or not around[0].isEnabled():
            return None
        w = around[0]
        return w if isinstance(w, (Schuif, QComboBox)) or w.property("row_opens") is True else None

    def enterEvent(self, e) -> None:  # noqa: N802
        self._row_hover(self.row_target() is not None)
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._row_hover(False)
        super().leaveEvent(e)

    def _row_hover(self, on: bool) -> None:
        """The row lights up under the mouse when a click on it does something."""
        if self.property("klikbaar") == "true" or on == (self.property("rowtarget") == "true"):
            return
        self.setProperty("rowtarget", "true" if on else "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor) if on else self.unsetCursor()
        self.style().unpolish(self)
        self.style().polish(self)

    def _kan_stapelen(self) -> bool:
        """Alleen iets om te bedienen (keuzes, knoppen, een schuifbalk) mag onder de tekst; getallen niet."""
        r = getattr(self, "rechts", None)
        if r is None or not self.STAPELBAAR:
            return False
        bediening = (QAbstractButton, QAbstractSlider)
        return isinstance(r, bediening) or any(r.findChildren(b) for b in bediening)

    def _titel_breedte(self) -> int:
        """Hoe breed de titel op één regel is. Gemeten met de letter zelf, dus hetzelfde of hij nu afbreekt of niet
        (anders springt de regel heen en weer)."""
        self.titel.ensurePolished()
        breed = self.titel.fontMetrics().horizontalAdvance(self.titel.text()) + 2
        if getattr(self, "badge", None) is not None and not self.badge.isHidden():
            breed += self.badge.sizeHint().width() + 8   # the badge shares the title's line
        return breed

    def _text_width(self, title_most: int) -> int:
        """The least width of the text: its title up to title_most (a longer one breaks), and the longest word of the
        line under it (that one never breaks)."""
        line = 0 if self.uitleg.isHidden() else self.uitleg.minimumSizeHint().width()
        return max(min(self._titel_breedte(), bugos_ui.px(title_most)), line)

    def add_badge(self, badge: QWidget) -> QWidget:
        """A small label right after the title, on the same line (Settings puts 'Beta' there)."""
        blok = self.layout().itemAt(1).layout()
        i = blok.indexOf(self.titel)
        blok.removeWidget(self.titel)
        regel = QHBoxLayout()
        regel.setContentsMargins(0, 0, 0, 0)
        regel.setSpacing(8)
        regel.addWidget(self.titel, 0, Qt.AlignmentFlag.AlignVCenter)
        regel.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        regel.addStretch(1)
        blok.insertLayout(max(i, 0), regel)
        self.badge = badge
        return badge

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """Zo smal kan de regel: het schuifje, de knoppen of de keuzes kunnen onder de tekst, en een lange titel
        breekt af (zie resizeEvent)."""
        if not self._kan_stapelen():
            return super().minimumSizeHint()
        m = self.layout().contentsMargins()
        breed = m.left() + m.right() + 24 + 14 + max(self._text_width(200), self.rechts.minimumSizeHint().width())
        return QSize(breed, super().minimumSizeHint().height())

    def resizeEvent(self, e) -> None:  # noqa: N802
        """Te smal? Dan gaat wat rechts staat onder de tekst, zoals in Windows 11. Weer breed genoeg: terug naar
        rechts. Het blijft hetzelfde onderdeel van de regel, dus de Tab-volgorde en de schermlezer veranderen niet.
        Is zelfs de titel te lang voor de regel, dan breekt hij af (nooit afgeknipt)."""
        super().resizeEvent(e)
        if not hasattr(self, "_gestapeld") or not self._kan_stapelen():
            return
        lay = self.layout()
        m = lay.contentsMargins()
        titel = self._titel_breedte()
        vast = m.left() + m.right() + 24 + 14
        rechts = 14 + self.rechts.sizeHint().width() + (30 if self.pijl else 0)
        nodig = vast + self._text_width(240) + rechts
        # Weer naast elkaar pas als er duidelijk ruimte is (een schuifbalk breed extra). Zonder die marge schommelde
        # een pagina op sommige maten (Scherm bij 840 x 700): naast elkaar -> past -> geen schuifbalk -> breder ...
        # en met de schuifbalk 10 px smaller -> onder elkaar -> te hoog -> schuifbalk: de regels sprongen steeds.
        stapel = self.always_below or self.width() < (nodig + bugos_ui.px(RIJ_SPELING) if self._gestapeld else nodig)
        # De titel breekt af als hij niet op één regel past: naast wat rechts staat, of (gestapeld) over de hele regel.
        afbreken = self.width() < vast + titel + (0 if stapel else rechts)
        if afbreken != self.titel.wordWrap():
            self.titel.setWordWrap(afbreken)
        if stapel == self._gestapeld:
            return
        self._gestapeld = stapel
        blok = lay.itemAt(1).layout()       # titel + uitleg
        if stapel:
            lay.removeWidget(self.rechts)
            blok.addSpacing(6)
            blok.addWidget(self.rechts, 0, Qt.AlignmentFlag.AlignLeft)
        else:
            blok.removeWidget(self.rechts)
            laatste = blok.itemAt(blok.count() - 1)
            if laatste is not None and laatste.spacerItem() is not None:
                blok.removeItem(laatste)
            lay.insertWidget(2, self.rechts, 0, Qt.AlignmentFlag.AlignVCenter)
        self.updateGeometry()

    def zet_icoon(self, naam: str | QIcon) -> None:
        if isinstance(naam, QIcon):
            ic = naam
        else:
            naam = naam[5:] if naam.startswith("lijn:") else naam
            ic = lijn_icoon(naam, "tekst2", 22, gekozen=None) if naam in LIJN else bugos_pictures.icon(naam)
        # Via zet_label_icoon: bij een wissel van licht/donker tekent bugos_ui het opnieuw (A-03).
        bugos_ui.zet_label_icoon(self.icoon, ic, 22)

    def zet_titel(self, tekst: str) -> None:
        was = self.titel.text()
        self.titel.setText(tekst)
        self._name_right(was)

    def _name_right(self, was: str = "") -> None:
        """For a screen reader: a switch or a slider on the right is called after the row, and a button ("More", "30 min")
        says of which row it is. was: the title until now. What a page says itself stays."""
        titel, rechts = self.titel.text(), self.rechts
        if rechts is None:
            return
        switch = rechts if isinstance(rechts, QAbstractButton) and not rechts.text().strip() else None
        for w in (switch, getattr(rechts, "balk", None)):
            if w is not None and w.accessibleName() in ("", was):
                w.setAccessibleName(titel)
        for knop in (rechts, *rechts.findChildren(QAbstractButton)):
            if isinstance(knop, QAbstractButton) and not isinstance(knop, Schuif) \
                    and knop.accessibleDescription() in ("", was) and titel not in (knop.accessibleName() or knop.text()):
                knop.setAccessibleDescription(titel)

    def zet_uitleg(self, tekst: str) -> None:
        self.uitleg.setText(tekst)
        self.uitleg.setVisible(bool(tekst))
        # Ook voor de schermlezer: de keuzeknoppen ('5 min', 'Nooit') horen de nieuwe uitleg (U483).
        rechts = getattr(self, "rechts", None)
        if rechts is not None and getattr(rechts, "knoppen", None):
            rechts.setAccessibleDescription(tekst)
            titel = self.titel.text()
            for knop in rechts.knoppen.values():
                knop.setAccessibleDescription(f"{titel}. {tekst}" if tekst else titel)

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        # Een dubbelklik is één klik: de tweede keer loslaten doet niets (anders twee keer verbinden,
        # twee wachtwoordvragen) (U332).
        self._dubbel = True
        super().mouseDoubleClickEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if getattr(self, "_dubbel", False):
            self._dubbel = False
        elif self.property("klikbaar") == "true" and e.button() == Qt.MouseButton.LeftButton \
                and self.rect().contains(e.position().toPoint()):
            self.geklikt.emit()
        elif e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()) \
                and (target := self.row_target()) is not None:
            # (After this event: a menu that opens in it would keep the mouse.)
            QTimer.singleShot(0, target, target.showPopup if isinstance(target, QComboBox) else target.click)
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if self.property("klikbaar") == "true" and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if not e.isAutoRepeat():   # Enter vasthouden is één keer (geen stapel wachtwoordvragen) (U531)
                self.geklikt.emit()
            e.accept()
            return
        super().keyPressEvent(e)


class _RijVoorSchermlezer(QAccessibleWidget):
    """Wat een schermlezer hoort bij een regel waar je op kunt klikken: 'knop', met de titel als naam
    en de uitleg erbij. Hij leest ze elke keer opnieuw, dus ook als de titel later verandert."""

    def __init__(self, rij: Rij):
        super().__init__(rij, QAccessible.Role.Button)
        self.rij = rij

    def text(self, soort):
        if soort == QAccessible.Text.Name:
            return self.rij.accessibleName() or self.rij.titel.text()
        if soort == QAccessible.Text.Description:
            return self.rij.accessibleDescription() or self.rij.uitleg.text()
        return super().text(soort)

    def state(self):
        """An expander row (property 'uitklapbaar') says whether it is expanded or collapsed."""
        st = super().state()
        if self.rij.property("uitklapbaar"):
            open_ = bool(self.rij.property("uitgeklapt"))
            st.expandable, st.expanded, st.collapsed = True, open_, not open_
        return st


class _KnopVoorSchermlezer(QAccessibleWidget):
    """Een eigen vlak dat je kunt aanklikken (bijv. een schijf in Bestanden): voor een schermlezer een knop,
    niet 'paneel' (U274). De naam en uitleg komen uit accessibleName/-Description."""

    def __init__(self, ding):
        super().__init__(ding, QAccessible.Role.Button)


def _schermlezer(_soort: str, ding):
    if isinstance(ding, Rij) and ding.property("klikbaar") == "true":
        return _RijVoorSchermlezer(ding)
    if isinstance(ding, QWidget) and ding.property("knop_voor_schermlezer") is True:
        return _KnopVoorSchermlezer(ding)
    return None


# Not in a program with Qt's web view (Network sign-in): Qt asks the factories about the web page itself too, and PySide
# crashes when it makes a Python object of that. Such a program has no rows and cards of BugOS in its window.
if "PySide6.QtWebEngineCore" not in sys.modules:
    QAccessible.installFactory(_schermlezer)


class Melding(QFrame):
    """Een korte melding bovenin een pagina, eventueel met een knop ('Ongedaan maken'). Verdwijnt vanzelf. When there is
    too little room next to the button for the text, the button goes under it."""

    TEXT_LEAST = 180   # the room the text gets next to the button (or its whole length, when that is less)

    def __init__(self):
        super().__init__()
        self.setObjectName("melding")
        lay = self.lay = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        lay.setContentsMargins(16, 9, 8, 9)
        lay.setSpacing(12)
        self.tekst = label("", narrowest=bugos_ui.px(LONG_WORD))
        self.knop = Knop("", "stil")
        self.knop.setMinimumHeight(bugos_ui.px(32))
        lay.addWidget(self.tekst, 1)
        lay.addWidget(self.knop)
        self.actie = None
        self.knop.clicked.connect(self._klik)
        self.klok = QTimer(self)
        self.klok.setSingleShot(True)
        self.klok.timeout.connect(self.hide)
        self.hide()

    def _margins(self) -> int:
        m = self.lay.contentsMargins()
        return m.left() + m.right()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        button = 0 if self.knop.isHidden() else self.knop.sizeHint().width()
        return QSize(max(self.tekst.minimumSizeHint().width(), button) + self._margins(),
                     super().minimumSizeHint().height())

    def fit(self) -> None:
        room = self.width() - self._margins() - self.lay.spacing() - self.knop.sizeHint().width()
        text = min(self.tekst.fontMetrics().horizontalAdvance(self.tekst.text()), bugos_ui.px(self.TEXT_LEAST))
        below = not self.knop.isHidden() and room < text
        ways = QBoxLayout.Direction
        self.lay.setDirection(ways.TopToBottom if below else ways.LeftToRight)
        self.lay.setAlignment(self.knop, Qt.AlignmentFlag.AlignRight if below else Qt.AlignmentFlag(0))

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.fit()

    def toon(self, tekst: str, soort: str = "info", knop: str = "", actie=None, seconden: int = 7) -> None:
        self.setProperty("soort", soort)
        self.style().unpolish(self)
        self.style().polish(self)
        self.tekst.setText(visible_name(tekst))
        self.knop.setText(knop)
        self.knop.setVisible(bool(knop))
        self.fit()
        self.actie = actie
        self.show()
        announce(self, self.tekst.text())
        if seconden:
            self.klok.start(seconden * 1000)
        else:
            self.klok.stop()

    def _klik(self) -> None:
        actie, self.actie = self.actie, None
        self.hide()
        if actie:
            actie()


class ActieBalk(QFrame):
    """Zweeft onderin zodra je iets kiest: '2 gekozen · Openen · Kopiëren · …' met een kruisje."""

    gesloten = Signal()

    def __init__(self, ouder: QWidget):
        super().__init__(ouder)
        self.setObjectName("actiebalk")
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(20, 7, 7, 7)
        self.lay.setSpacing(2)
        self.aantal = label("", "kop3", wrap=False)
        self.lay.addWidget(self.aantal)
        self.lay.addSpacing(10)
        streep = QFrame()
        streep.setObjectName("streep")
        streep.setFixedHeight(26)
        self.lay.addWidget(streep)
        self.lay.addSpacing(6)
        self.knoppen: dict[str, QPushButton] = {}
        self.sluit = ronde_knop("kruis", t("Niets meer kiezen", "Clear selection"))
        self.sluit.clicked.connect(self.gesloten.emit)
        schaduw = QGraphicsDropShadowEffect(self)
        schaduw.setBlurRadius(36)
        schaduw.setOffset(0, 10)
        schaduw.setColor(QColor(0, 0, 0, 150 if bugos_ui.DONKER else 46))
        self.setGraphicsEffect(schaduw)
        self._schaduw = schaduw
        self.hide()

    def thema_veranderd(self) -> None:
        # In donker een zwaardere schaduw (anders zie je hem niet), ook na een wissel van licht/donker (A-03).
        self._schaduw.setColor(QColor(0, 0, 0, 150 if bugos_ui.DONKER else 46))

    def knop(self, sleutel: str, icoon_naam: str, tekst: str, actie) -> QPushButton:
        k = QPushButton(tekst)
        k.setObjectName("balkknop")
        k.setIcon(lijn_icoon(icoon_naam, "tekst", 18, gekozen=None))
        k.setIconSize(QSize(18, 18))
        k.setCursor(Qt.CursorShape.PointingHandCursor)
        k.clicked.connect(lambda _c=False, f=actie: f())
        self.lay.addWidget(k)
        self.knoppen[sleutel] = k
        return k

    def klaar(self) -> None:
        """Na de laatste knop: ruimte en het kruisje."""
        self.lay.addSpacing(6)
        self.lay.addWidget(self.sluit)

    def toon(self, n: int, zichtbaar: set[str] | None = None) -> None:
        if not n:
            self.hide()
            return
        self.aantal.setText(f"{n} {t('gekozen', 'selected')}")
        for sleutel, k in self.knoppen.items():
            k.setVisible(zichtbaar is None or sleutel in zichtbaar)
        self.adjustSize()
        self.show()
        self.raise_()

    def plaats(self, gebied: QRect) -> None:
        """Midden onderin 'gebied' (in de coördinaten van het venster). Passen de woorden niet (smal venster, 150 %),
        dan alleen de icoontjes, met de naam als tip en voor de schermlezer, zoals de knoppenbalk van Verkenner."""
        if self.isHidden():
            return
        self.setMaximumWidth(max(200, gebied.width() - 24))
        for k in self.knoppen.values():                 # eerst met woorden proberen
            volle = k.property("volle_tekst")
            if volle and not k.text():                  # een nieuwe tekst van de app gaat voor
                k.setText(volle)
        self.adjustSize()
        alleen_icoon = self.sizeHint().width() > self.maximumWidth()
        for k in self.knoppen.values():
            if alleen_icoon:
                # Het woord als tip en voor de schermlezer. Steeds opnieuw: de app kan het woord veranderen
                # (Taakbeheer: 'Sluiten' of 'Stoppen').
                naam = k.text() or k.property("volle_tekst") or ""
                k.setProperty("volle_tekst", naam)
                k.setToolTip(platte_tip(naam))
                k.setAccessibleName(naam)
                k.setText("")
            else:
                # Met woorden: geen vaste naam, dan leest de schermlezer altijd het woord dat er nu staat.
                k.setToolTip("")
                k.setAccessibleName("")
        if alleen_icoon:
            self.adjustSize()
        self.move(gebied.center().x() - self.width() // 2, gebied.bottom() - self.height() - 14)
        self.raise_()


class Pagina(QScrollArea):
    """Een pagina in een BugOS-app: grote titel, een regel uitleg, en kaarten met een vaste leesbreedte."""

    def __init__(self, titel_tekst: str = "", uitleg_tekst: str = "", breedte: int = LEESBREEDTE):
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)   # not a place where Tab stops: what is on it is (B400)
        self.setWidgetResizable(True)
        # Past een rij niet (smal venster, grote letters), dan kun je opzij schuiven: niets valt buiten bereik (U133).
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.viewport().setAutoFillBackground(False)
        buiten = QWidget()
        buiten.setObjectName("pagina")
        rij = QHBoxLayout(buiten)
        rij.setContentsMargins(0, 0, 0, 0)
        rij.setSpacing(0)
        inhoud = QWidget()
        inhoud.setObjectName("pagina")
        inhoud.setMaximumWidth(breedte)
        self.lay = QVBoxLayout(inhoud)
        self.lay.setContentsMargins(40, 32, 40, 28)
        self.lay.setSpacing(14)
        rij.addWidget(inhoud, 1)
        rij.addStretch(0)
        self.titel = self.sub = None
        if titel_tekst:
            self.titel = label(titel_tekst, "titel")
            self.lay.addWidget(self.titel)
        if uitleg_tekst:
            self.sub = label(uitleg_tekst, "sub")
            self.lay.addWidget(self.sub)
        self.melding = Melding()
        self.lay.addWidget(self.melding)
        self.setWidget(buiten)

    def kaart(self, kopje: str = "") -> Groep:
        """Een kaart met regels, eventueel met een kopje erboven."""
        if kopje:
            self.lay.addWidget(sectie(kopje, wrap=True))   # breekt af op een smalle pagina (B-02)
        g = Groep()
        g.lay.setContentsMargins(4, 4, 4, 4)
        self.lay.addWidget(g)
        return g

    def klaar(self) -> None:
        """Na de laatste kaart: de rest van de ruimte leeg laten."""
        self.lay.addStretch(1)

    def ververs(self) -> None:
        """Wordt aangeroepen als de pagina opent (voor apps die iets willen bijwerken)."""


def leeg_groep(g: Groep) -> None:
    """Haal alle regels uit een kaart (om hem opnieuw te vullen)."""
    while g.lay.count():
        item = g.lay.takeAt(0)
        if item.widget():
            item.widget().deleteLater()


class Venster(QWidget):
    """Het venster van een BugOS-app: links de naam van de app en de onderdelen, rechts de pagina's.

    inhoud=None: rechts komt een stapel pagina's (voeg_pagina). Anders komt die widget rechts."""

    pagina_gekozen = Signal(str)

    # The width that every page needs, at normal letters. Is there less next to the sidebar (the window against the side of a
    # laptop screen, Large text), then the sidebar folds to its icons, as in Windows (B669). 0: it never folds.
    page_least = 0

    def __init__(self, naam: str, titel_tekst: str = "", zoeken: str = "", inhoud: QWidget | None = None,
                 maat: tuple[int, int] = (1120, 760), minimum: tuple[int, int] = (920, 600), tabs: bool = False,
                 kopbalk: bool = False, titlebar: bool = False, menu: bool = False):
        """tabs=True: the pages as tabs in a top row, no sidebar. kopbalk=True (step 3, Files): one top row over
        the whole width (≡, then kop_links, kop_midden in the middle, rechts), the sidebar under it without the app
        name, and a thin status line at the bottom (status_lay).

        titlebar=True (design step 2 and 7): the window's own title bar (bugos_titlebar.TitleBar, self.titlebar) over
        the whole width, with the window buttons in it, the sidebar under it. Its left zone is as wide as the sidebar,
        so a title sits over the sidebar; the search field goes in the middle. No ≡ unless menu=True: then the bar's
        ≡ opens self.app_menu. kop_links, kop_midden and rechts are the bar's left, centre and right layouts, and
        app_menu (always a QMenu) and k_menu (the ≡ button, None without menu=True) are kept, so an app written for
        kopbalk=True changes little; the status line is 26 px with a hairline on top.

        tabs=True with titlebar=True (design step 9, Task Manager): the title bar with ≡ (app_menu) and the name in a
        232 px left zone, the tabs (self.tabs, a Segment) in its centre, no hairline and no sidebar."""
        super().__init__()
        self.titlebar = None
        self.tabs: Segment | None = None
        self.app_menu: QMenu | None = None   # the ≡ menu (tabs mode); not 'menu': some apps have a method by that name
        self.k_menu = None                   # the ≡ button that opens app_menu
        self.setObjectName("venster")
        self.setWindowTitle(titel_tekst or naam)
        # Nooit groter dan het scherm (bijv. 1920x1080 op 200 %, of 1280x800 op 150 %), met de taakbalk en de
        # titelbalk erbij: anders valt de onderkant eraf (U133). Dezelfde maat als bugos_ui.uitvoeren gebruikt.
        maat, minimum = schermmaat(maat, minimum)
        self.resize(*maat)
        self.setMinimumSize(*minimum)
        hoofd = QHBoxLayout(self)
        hoofd.setContentsMargins(0, 0, 0, 0)
        hoofd.setSpacing(0)
        self.zij = QWidget()
        self.zij.setObjectName("zijkant")
        self.zij.setFixedWidth(bugos_ui.px(ZIJBALK_BREEDTE))   # groeit mee met grote letters (U136)
        self.zij_lay = QVBoxLayout(self.zij)
        self.zij_lay.setSpacing(10)
        if kopbalk or titlebar:
            self.zij_lay.setContentsMargins(10, 12, 10, 10)
        else:
            self.zij_lay.setContentsMargins(14, 22, 14, 14)
            self.zij_lay.addWidget(app_kop(naam))
        self.zoekveld = None
        if zoeken:
            self.zoekveld = Zoekveld(zoeken)   # 36 px, zoals elk invoerveld (groeit mee met grote letters)
            self.zij_lay.addWidget(self.zoekveld)
        self.nav = Zijbalk()
        self.zij_lay.addWidget(self.nav, 1)
        self.onder = QVBoxLayout()
        self.onder.setSpacing(4)
        self.zij_lay.addLayout(self.onder)
        self.stapel = QStackedWidget() if inhoud is None else None
        self.inhoud = self.stapel if inhoud is None else inhoud
        self.paginas: dict[str, QWidget] = {}
        self._tab_sleutels: list[str] = []
        if tabs and titlebar:
            # Tabs in the window's own title bar (design step 9, Task Manager): ≡ and the name in a left zone of
            # TITLE_BAR side_zone (232 px), the pages as a segmented choice truly centred, actions and the window
            # buttons on the right; no hairline. The sidebar stays (hidden), as in the tabs mode below.
            from bugos_titlebar import TitleBar
            self.zij.hide()
            kolom = QVBoxLayout()
            kolom.setContentsMargins(0, 0, 0, 0)
            kolom.setSpacing(0)
            self.titlebar = TitleBar(side_width=bugos_ui.TITLE_BAR["side_zone"], line=False)
            self.app_menu = QMenu(self)
            self.k_menu = self.titlebar.add_menu(self.app_menu, ink="tekst")
            self.naam_label = self.titlebar.set_title(naam)
            self.tabs = Segment([], 0, t("Onderdeel", "Section"))
            self.tabs.setProperty("titlebar", True)   # the segment of the bar: 24 px items, 12 px apart (style sheet)
            self.tabs.gekozen.connect(lambda i: self.ga_naar(self._tab_sleutels[i]))
            self.titlebar.set_segment(self.tabs)
            self.kop_links = self.titlebar.left_layout
            self.kop_midden = self.titlebar.centre_layout
            self.rechts = self.titlebar.right_layout
            kolom.addWidget(self.titlebar)
            kolom.addWidget(self.inhoud, 1)
            hoofd.addLayout(kolom, 1)
        elif tabs:
            # Top tabs (step 3 / 9 design): ≡ menu and the app name on the left, the pages as a segmented choice
            # in the middle, room for a search button on the right. The sidebar stays (hidden) so that nav,
            # ga_naar and huidige keep working the same way for every app.
            self.zij.hide()
            kolom = QVBoxLayout()
            kolom.setContentsMargins(0, 0, 0, 0)
            kolom.setSpacing(0)
            balk = QWidget()
            balk.setObjectName("tabbalk")
            rooster = QGridLayout(balk)
            rooster.setContentsMargins(8, 6, 10, 6)
            rooster.setHorizontalSpacing(8)
            links = QHBoxLayout()
            links.setSpacing(8)
            self.app_menu = QMenu(self)
            self.k_menu = menu_knop(self.app_menu)
            links.addWidget(self.k_menu)
            self.naam_label = label(naam, "appnaam", wrap=False)
            links.addWidget(self.naam_label)
            links.addStretch(1)
            rooster.addLayout(links, 0, 0)
            self.tabs = Segment([], 0, t("Onderdeel", "Section"))
            self.tabs.gekozen.connect(lambda i: self.ga_naar(self._tab_sleutels[i]))
            rooster.addWidget(self.tabs, 0, 1, Qt.AlignmentFlag.AlignCenter)
            self.rechts = QHBoxLayout()
            self.rechts.setSpacing(4)
            self.rechts.addStretch(1)
            rooster.addLayout(self.rechts, 0, 2)
            rooster.setColumnStretch(0, 1)
            rooster.setColumnStretch(2, 1)
            kolom.addWidget(balk)
            kolom.addWidget(self.inhoud, 1)
            hoofd.addLayout(kolom, 1)
        elif titlebar:
            from bugos_titlebar import TitleBar
            kolom = QVBoxLayout()
            kolom.setContentsMargins(0, 0, 0, 0)
            kolom.setSpacing(0)
            # The left zone ends where the sidebar ends (the bar's 8 px padding is part of the sidebar width).
            self.titlebar = TitleBar(side_width=ZIJBALK_BREEDTE - 8)
            # The aliases of kopbalk=True. Without menu=True the menu exists but no button opens it, so an app that
            # fills it (app_menu.aboutToShow) still runs; the ≡ is then simply not there, as in Settings.
            self.app_menu = QMenu(self)
            self.k_menu = self.titlebar.add_menu(self.app_menu) if menu else None
            self.kop_links = self.titlebar.left_layout
            self.kop_midden = self.titlebar.centre_layout
            self.rechts = self.titlebar.right_layout
            kolom.addWidget(self.titlebar)
            midden = QHBoxLayout()
            midden.setSpacing(0)
            midden.addWidget(self.zij)
            midden.addWidget(self.inhoud, 1)
            kolom.addLayout(midden, 1)
            self.statusregel = QWidget()
            self.statusregel.setObjectName("statusregel")
            self.statusregel.setProperty("titlebar", True)
            self.statusregel.setFixedHeight(bugos_ui.px(32))
            self.status_lay = QHBoxLayout(self.statusregel)
            self.status_lay.setContentsMargins(14, 1, 14, 0)   # 1: the hairline on top
            self.status_lay.setSpacing(16)
            kolom.addWidget(self.statusregel)
            hoofd.addLayout(kolom, 1)
        elif kopbalk:
            kolom = QVBoxLayout()
            kolom.setContentsMargins(0, 0, 0, 0)
            kolom.setSpacing(0)
            balk = QWidget()
            balk.setObjectName("vensterkop")
            rooster = QGridLayout(balk)
            rooster.setContentsMargins(8, 5, 10, 5)
            rooster.setHorizontalSpacing(12)
            self.kop_links = QHBoxLayout()
            self.kop_links.setSpacing(2)
            self.app_menu = QMenu(self)
            self.k_menu = menu_knop(self.app_menu)
            self.kop_links.addWidget(self.k_menu)
            self.kop_links.addSpacing(6)
            rooster.addLayout(self.kop_links, 0, 0)
            self.kop_midden = QHBoxLayout()
            rooster.addLayout(self.kop_midden, 0, 1, Qt.AlignmentFlag.AlignCenter)
            self.rechts = QHBoxLayout()
            self.rechts.setSpacing(4)
            self.rechts.addStretch(1)
            rooster.addLayout(self.rechts, 0, 2)
            rooster.setColumnStretch(0, 1)
            rooster.setColumnStretch(2, 1)
            kolom.addWidget(balk)
            midden = QHBoxLayout()
            midden.setSpacing(0)
            midden.addWidget(self.zij)
            midden.addWidget(self.inhoud, 1)
            kolom.addLayout(midden, 1)
            self.statusregel = QWidget()
            self.statusregel.setObjectName("statusregel")
            self.status_lay = QHBoxLayout(self.statusregel)
            self.status_lay.setContentsMargins(14, 4, 14, 4)
            self.status_lay.setSpacing(16)
            kolom.addWidget(self.statusregel)
            hoofd.addLayout(kolom, 1)
        else:
            hoofd.addWidget(self.zij)
            hoofd.addWidget(self.inhoud, 1)
        self.nav.currentRowChanged.connect(self._kies)

    def voeg_pagina(self, sleutel: str, icoon_naam: str, naam: str, pagina: QWidget) -> QWidget:
        self.nav.voeg_toe(icoon_naam if icoon_naam.startswith("lijn:") or ":" in icoon_naam else f"lijn:{icoon_naam}",
                          naam, sleutel)
        if self.stapel is not None:
            self.stapel.addWidget(pagina)
        self.paginas[sleutel] = pagina
        if self.tabs is not None:
            self.tabs.voeg_toe(naam)
            self._tab_sleutels.append(sleutel)
        return pagina

    def fold_sidebar(self, on: bool, full: int = ZIJBALK_BREEDTE) -> None:
        """Only the icons of the sidebar, or its full width again."""
        if on != self.nav.folded:
            self.nav.fold(on)
            self.zij.setFixedWidth(ZIJBALK_FOLDED if on else bugos_ui.px(full))

    def resizeEvent(self, e) -> None:  # noqa: N802
        if self.page_least:
            self.fold_sidebar(self.width() < bugos_ui.px(ZIJBALK_BREEDTE) + bugos_ui.px(self.page_least))
        super().resizeEvent(e)

    def onder_knop(self, tekst: str, icoon_naam: str, actie, tip: str = "") -> Knop:
        """Een stille knop onderin de zijbalk, bijvoorbeeld 'Meer instellingen (voor gevorderden)'."""
        k = Knop(tekst, "stil", f"lijn:{icoon_naam}" if icoon_naam else None)
        if tip:
            k.setToolTip(platte_tip(tip))
        k.clicked.connect(lambda _c=False: actie())
        self.onder.addWidget(k)
        return k

    def huidige(self) -> str:
        return self.nav.sleutel(self.nav.currentRow())

    def ga_naar(self, sleutel: str) -> None:
        if self.huidige() == sleutel:
            self._kies(self.nav.currentRow())
        else:
            self.nav.kies(sleutel)

    def _kies(self, rij: int) -> None:
        sleutel = self.nav.sleutel(rij)
        pagina = self.paginas.get(sleutel)
        if pagina is None:
            return
        if self.stapel is not None:
            self.stapel.setCurrentWidget(pagina)
        if self.tabs is not None and sleutel in self._tab_sleutels:
            self.tabs.zet(self._tab_sleutels.index(sleutel))
        ververs = getattr(pagina, "ververs", None)
        if callable(ververs):
            ververs()
        self.pagina_gekozen.emit(sleutel)


# =============================================================== vragen ===
# Eén look voor elke vraag, zoals KiesDialoog: een kop, ruime marges, rechts 'Annuleren' (stil) en de rode knop.
# Niet QMessageBox (met Qt's blauwe '?') of QInputDialog (geen kop, de knoppen verkeerd om).

def als_dialoog(d: QDialog) -> None:
    """Een klein BugOS-venstertje (een vraag, een naam) is een dialoog, geen gewoon venster (C-07): in de titelbalk
    alleen het kruisje, geen 'minimaliseren' en 'maximaliseren' (een vraag van drie regels schermvullend maken of
    in de taakbalk wegstoppen heeft geen zin, en dan raak je hem kwijt terwijl het venster erachter wacht).

    Zo werkt het: de vlaggen hieronder zeggen het tegen X11/XWayland (Qt zet dan de Motif-hints), en op Wayland
    beslist KWin zelf: een venster dat niet van grootte kan veranderen, krijgt geen knop 'maximaliseren'. Daarom
    zet de dialoog zichzelf bij het tonen op een vaste maat (zie VraagDialoog.showEvent)."""
    d.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.CustomizeWindowHint | Qt.WindowType.WindowTitleHint
                     | Qt.WindowType.WindowCloseButtonHint)


class VraagDialoog(QDialog):
    """Een vraag met een kop, een uitleg, eventueel een invoerveld, en twee knoppen: stil 'nee', rood 'ja'."""

    def __init__(self, ouder: QWidget | None, titel_tekst: str, tekst: str, ja: str, nee: str = "",
                 veld: bool = False, waarde: str = "", wachtwoord: bool = False, enter_is_nee: bool = False,
                 may_be_empty: bool = False):
        super().__init__(ouder)
        titel_tekst, tekst = visible_name(titel_tekst), visible_name(tekst)   # both can have a file name in them (B128)
        self.setModal(True)   # shown with exec(); said here too, for KWin's bar (own-title-bar, test_kwin_bugos)
        als_dialoog(self)   # alleen een kruisje in de titelbalk (C-07)
        self.setWindowTitle(titel_tekst)
        breed = schermmaat((bugos_ui.px(440), 0))[0][0]   # op een smal scherm (150 %) niet breder dan het scherm
        self.setMinimumWidth(breed)
        self.setMaximumWidth(max(breed, bugos_ui.px(560)))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        room = self.maximumWidth() - 2 * 24
        self.kop = label(titel_tekst, "kop2", narrowest=room)
        lay.addWidget(self.kop)
        self.uitleg = label(tekst, "klein" if veld else "sub", kopieerbaar=True, narrowest=room)
        lay.addWidget(self.uitleg)
        self.uitleg.setVisible(bool(tekst))
        self.veld: QLineEdit | None = None
        self.oog: Knop | None = None
        if veld:
            self.veld = QLineEdit(waarde)
            self.veld.setMinimumHeight(bugos_ui.px(36))
            self.veld.setAccessibleName(titel_tekst)
            lay.addWidget(self.veld)
            if wachtwoord:
                # Bolletjes; 'Laten zien' zoals bij WachtwoordDialoog. De tekst staat nergens anders (geen tip, geen log).
                self.veld.setEchoMode(QLineEdit.EchoMode.Password)
                self.oog = Knop(t("Laten zien", "Show"), "stil", "lijn:oog")
                self.oog.setCheckable(True)
                # Een aan/uit-knopje zoals een vinkje: spatie zet het om, Enter verstuurt nog steeds de vraag.
                self.oog.setAutoDefault(False)
                self.oog.toggled.connect(lambda aan: self.veld.setEchoMode(
                    QLineEdit.EchoMode.Normal if aan else QLineEdit.EchoMode.Password))
                lay.addWidget(self.oog, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addSpacing(4)
        knoppen = QHBoxLayout()
        knoppen.setSpacing(8)
        knoppen.addStretch(1)
        self.nee = Knop(nee or t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        self.nee.clicked.connect(self.reject)
        self.ja = Knop(ja, "hoofd")
        self.ja.clicked.connect(self.accept)
        knoppen.addWidget(self.nee)
        knoppen.addWidget(self.ja)
        lay.addLayout(knoppen)
        # Enter uit gewoonte: bij iets dat je niet ongedaan maakt (teruggaan, weggooien) doet dat niets (U380).
        # Sta je met Tab op een knop, dan doet Enter (net als spatie) die knop, zoals overal in Windows en KDE: beide
        # knoppen blijven 'autoDefault'. De standaardknop telt alleen als er geen knop gekozen is (in het tekstveld).
        standaard = self.nee if enter_is_nee else self.ja
        standaard.setDefault(True)
        if self.veld is not None:
            # (no empty names, unless the question says so; an empty password, for an open network, is up to the page)
            if not wachtwoord and not may_be_empty:
                self.veld.textChanged.connect(lambda tekst_: self.ja.setEnabled(bool(tekst_.strip())))
                self.ja.setEnabled(bool(waarde.strip()))
            self.veld.setFocus()
        else:
            standaard.setFocus()

    def sizeHint(self) -> QSize:  # noqa: N802
        """Precies zo hoog als de inhoud bij de echte breedte: geen lege strook boven de knoppen. (Qt rekende de hoogte
        van een afgebroken uitleg uit bij een smallere breedte dan de minimale 440 px, en hield die ruimte dan over.)"""
        lay = self.layout()
        if lay is None:
            return super().sizeHint()
        breed = max(self.minimumWidth(), min(self.maximumWidth(), lay.totalSizeHint().width()))
        hoog = lay.totalHeightForWidth(breed) if lay.hasHeightForWidth() else lay.totalSizeHint().height()
        return QSize(breed, hoog)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        maat = self.sizeHint()
        # Een vaste maat: precies de inhoud. Dan kan het venster niet van grootte veranderen, en geeft KWin het geen
        # knop 'maximaliseren' (C-07, zie als_dialoog). De breedte blijft binnen de grenzen van __init__.
        self.setFixedSize(maat)

    @property
    def standaard(self) -> str:
        """De tekst van de knop die Enter kiest (voor de tests)."""
        return self.nee.text() if self.nee.isDefault() else self.ja.text()


def vraag_ja(ouder: QWidget | None, titel_tekst: str, tekst: str, ja: str, nee: str = "",
             enter_is_nee: bool = False) -> bool:
    """Vraag iets met ja of nee, in de BugOS-stijl. True als je op 'ja' klikt.

        if vraag_ja(self, t("Printer verwijderen?", "Remove printer?"), t("...", "..."), t("Verwijderen", "Remove"),
                    enter_is_nee=True): ...

    nee: standaard 'Annuleren'. enter_is_nee=True: Enter doet het veilige (niets), voor iets dat je niet ongedaan
    kunt maken."""
    d = VraagDialoog(ouder, titel_tekst, tekst, ja, nee, enter_is_nee=enter_is_nee)
    try:
        return d.exec() == QDialog.DialogCode.Accepted
    finally:
        d.deleteLater()   # with a parent it would stay in memory for as long as that window is open


def qt_len(text: str) -> int:
    """How long a text is for Qt (setSelection, a cursor position): UTF-16, so an emoji counts twice."""
    return len(text) + sum(c > "\uffff" for c in text)


def vraag_tekst(ouder: QWidget | None, titel_tekst: str, vraag: str, tekst: str = "", ok: str = "",
                wachtwoord: bool = False, kies_tot: int | None = None, may_be_empty: bool = False) -> str | None:
    """Vraag een tekst (een naam, een wifi-wachtwoord). None bij Annuleren.

    wachtwoord=True: je ziet bolletjes, met 'Laten zien' eronder. Geef het antwoord nooit door op een opdrachtregel
    (gebruik stdin) en zet het nergens in een log. kies_tot: alleen dat stuk is gekozen (een bestandsnaam zonder
    '.odt'), zodat je meteen een nieuwe naam typt. may_be_empty: nothing is an answer too."""
    d = VraagDialoog(ouder, titel_tekst, vraag, ok or t("OK", "OK"), veld=True, waarde=tekst, wachtwoord=wachtwoord,
                     may_be_empty=may_be_empty)
    if d.veld is not None and tekst:
        if kies_tot is not None and 0 < kies_tot <= len(tekst):
            d.veld.setSelection(0, qt_len(tekst[:kies_tot]))
        else:
            d.veld.selectAll()
    try:
        if d.exec() != QDialog.DialogCode.Accepted or d.veld is None:
            return None
        return d.veld.text()
    finally:
        d.deleteLater()   # with a parent it would stay in memory for as long as that window is open
