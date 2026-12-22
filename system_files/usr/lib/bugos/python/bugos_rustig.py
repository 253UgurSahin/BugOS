"""The quiet pattern of the small BugOS apps (redesign 2026-12, steps 11 and 12).

One thing per screen: a small line on top, a big thin title, a list with hairlines instead of cards, and at the
bottom right one red button. Lesser choices ('Somewhere else…', 'Undo everything') are plain text next to it.
Used by Overstap (bugos-switch), Uitpakken, Quarantaine, Tekens and Knippen.

Add stijl() to the style sheet of the window (in thema_veranderd), so the colours follow light and dark.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

import bugos_ui  # DONKER through the module: maak_app sets it only when the app starts
from bugos_ui import K, announce, label, lijn_icoon, px


def lijn_kleur() -> str:
    """The hairline between rows: the palette's own hairline (K['rand']), as everywhere else."""
    return K["rand"]


def achter() -> str:
    """The background of a quiet window: the window colour, the same as the title bar above it (one surface per
    window, docs/BRAND.md). It used to be white on light, which put a grey title bar on a white window."""
    return K["achter"]


def stijl() -> str:
    """Style sheet rules for the parts below (in pixels of now, so after a change of letter size call it again)."""
    lijn = lijn_kleur()
    return f"""
        QLabel#bovenregel {{ font-size: {px(13)}px; color: {K['tekst3']}; }}
        QLabel#grotetitel {{ font-size: {px(32)}px; font-weight: 300; letter-spacing: -{px(1)}px; color: {K['tekst']}; }}
        QLabel#onderregel {{ font-size: {px(14)}px; color: {K['tekst2']}; }}
        QLabel#voettekst {{ font-size: {px(12)}px; color: {K['tekst3']}; }}
        QFrame#lijnlijst {{ background: transparent; border: none; border-top: 1px solid {lijn}; }}
        QFrame#lijnrij {{ background: transparent; border: none; border-bottom: 1px solid {lijn}; }}
        QLabel#rijnaam {{ font-size: {px(13)}px; color: {K['tekst']}; }}
        QLabel#rijsub {{ font-size: {px(12)}px; color: {K['tekst3']}; }}
        QPushButton#tekstknop {{ background: transparent; border: none; padding: 4px 2px; min-height: 0;
            font-size: {px(13)}px; font-weight: 500; color: {K['tekst2']}; }}
        QPushButton#tekstknop:hover {{ color: {K['tekst']}; text-decoration: underline; }}
        QPushButton#tekstknop:disabled {{ color: {K['tekst3']}; }}
        QPushButton#tekstknop[rood="true"] {{ color: {K['accent_gekozen']}; }}
        QPushButton#tekstknop[ring="true"] {{ border: none; text-decoration: underline; color: {K['tekst']}; }}
        QFrame#toast {{ background: #16171C; border-radius: {px(17)}px; }}
        QLabel#toasttekst {{ color: #FFFFFF; font-size: {px(12)}px; background: transparent; }}
    """ + TekstTabs.stijl()


def kopbalk(naam: str = "", menu: QMenu | None = None,
            buttons: tuple[str, ...] = ("close",)) -> tuple[QWidget, QHBoxLayout]:
    """The window's own title bar of a quiet app (design step 12): the ≡ menu and the name 6 px after it, or with no
    menu only the name at 14 px (Switch), and the window buttons (close only, by default, as on the canvas). No
    hairline. Returns the bar (bugos_titlebar.TitleBar, with .menu_knop and .naam as before) and its left layout."""
    from bugos_titlebar import TitleBar
    bar = TitleBar(line=False, buttons=buttons, title_only=menu is None)
    bar.menu_knop = bar.add_menu(menu) if menu is not None else None
    bar.naam = bar.set_title(naam, gap=6) if naam else None
    return bar, bar.left_layout


def bovenregel(tekst: str = "") -> QLabel:
    lab = label(tekst, wrap=False)
    lab.setObjectName("bovenregel")
    return lab


def grote_titel(tekst: str = "") -> QLabel:
    """The big, thin title: a file name, 'Everything is on BugOS'."""
    lab = label(tekst, wrap=False)
    lab.setObjectName("grotetitel")
    lab.setMinimumWidth(px(120))
    return lab


def onderregel(tekst: str = "") -> QLabel:
    lab = label(tekst, wrap=True)
    lab.setObjectName("onderregel")
    return lab


def tekst_knop(tekst: str, tip: str = "", rood: bool = False) -> QPushButton:
    """A lesser choice as plain text ('Somewhere else…', 'Undo everything'), next to the one red button."""
    k = QPushButton(tekst)
    k.setObjectName("tekstknop")
    k.setProperty("rood", "true" if rood else "false")
    k.setCursor(Qt.CursorShape.PointingHandCursor)
    if tip:
        k.setToolTip(tip)
    return k


class LijnLijst(QFrame):
    """A list with hairlines between the rows, instead of a card."""

    def __init__(self):
        super().__init__()
        self.setObjectName("lijnlijst")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(0)

    def voeg(self, rij: QWidget) -> QWidget:
        self.lay.addWidget(rij)
        return rij

    def leeg(self) -> None:
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()

    def rijen(self) -> list[QWidget]:
        return [self.lay.itemAt(i).widget() for i in range(self.lay.count()) if self.lay.itemAt(i).widget()]


def lijn_rij(icoon: str | None, naam: str, sub: str = "", rechts: QWidget | None = None, hoogte: int = 56,
             icoon_kleur: str = "tekst2") -> QFrame:
    """One row: a small line icon, a name with a small line under it, and on the right a word or a switch."""
    rij = QFrame()
    rij.setObjectName("lijnrij")
    rij.setMinimumHeight(px(hoogte))
    lay = QHBoxLayout(rij)
    lay.setContentsMargins(px(4), px(6), 0, px(6))
    lay.setSpacing(px(14))
    if icoon:
        ic = QLabel()
        bugos_ui.zet_label_icoon(ic, lijn_icoon(icoon, icoon_kleur, 16, gekozen=None), px(16))
        ic.setFixedWidth(px(18))
        lay.addWidget(ic)
        rij.icoon = ic
    kol = QVBoxLayout()
    kol.setSpacing(2)
    rij.naam = label(naam, wrap=True)
    rij.naam.setObjectName("rijnaam")
    kol.addWidget(rij.naam)
    rij.sub = label(sub, wrap=True)
    rij.sub.setObjectName("rijsub")
    kol.addWidget(rij.sub)
    lay.addLayout(kol, 1)
    rij.sub.setVisible(bool(sub))
    if rechts is not None:
        lay.addWidget(rechts, 0, Qt.AlignmentFlag.AlignVCenter)
    return rij


class Toast(QFrame):
    """The small black label at the bottom ('Copied. Paste it wherever you like.'), above the content."""

    def __init__(self, ouder: QWidget):
        super().__init__(ouder)
        self.setObjectName("toast")
        self.setFixedHeight(px(36))   # the radius is half of it: a pill
        lay = QHBoxLayout(self)
        lay.setContentsMargins(px(14), 0, px(16), 0)
        lay.setSpacing(px(8))
        self.vink = QLabel()
        bugos_ui.zet_label_icoon(self.vink, lijn_icoon("vink", "#3FD17F", 14, gekozen=None), px(14))
        lay.addWidget(self.vink)
        self.tekst = QLabel()
        self.tekst.setObjectName("toasttekst")
        lay.addWidget(self.tekst)
        self.klok = QTimer(self)
        self.klok.setSingleShot(True)
        self.klok.timeout.connect(self.hide)
        self.hide()

    def toon(self, tekst: str, seconden: float = 3.0, vink: bool = True) -> None:
        self.tekst.setText(tekst)
        self.vink.setVisible(vink)
        self.adjustSize()
        self.plaats()
        self.show()
        self.raise_()
        announce(self, tekst)
        self.klok.start(int(seconden * 1000))

    def plaats(self) -> None:
        ouder = self.parentWidget()
        if ouder is not None:
            self.move(QPoint((ouder.width() - self.width()) // 2, ouder.height() - self.height() - px(16)))


class TekstTabs(QWidget):
    """Tabs as plain text ('Recent | Special characters | Emoji'): the chosen one bold with a red line under it.

    gekozen(int) fires when the user clicks another tab; zet(i) chooses without firing (zet(-1): none)."""

    gekozen = Signal(int)

    def __init__(self, teksten: list[str]):
        super().__init__()
        self.setObjectName("teksttabs")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(18))
        self.knoppen: list[QPushButton] = []
        for i, tekst in enumerate(teksten):
            k = QPushButton(tekst)
            k.setObjectName("teksttab")
            k.setCheckable(True)
            k.setCursor(Qt.CursorShape.PointingHandCursor)
            k.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            k.clicked.connect(lambda _c=False, n=i: self._klik(n))
            lay.addWidget(k)
            self.knoppen.append(k)
        self.nr = -1

    def _klik(self, n: int) -> None:
        self.zet(n)
        self.gekozen.emit(n)

    def zet(self, n: int) -> None:
        self.nr = n
        for i, k in enumerate(self.knoppen):
            k.setChecked(i == n)

    @staticmethod
    def stijl() -> str:
        return f"""
            QPushButton#teksttab {{ background: transparent; border: none; border-bottom: 2px solid transparent;
                border-radius: 0; padding: {px(9)}px 0 {px(8)}px 0; min-height: 0; font-size: {px(13)}px;
                font-weight: 400; color: {K['tekst3']}; }}
            QPushButton#teksttab:hover {{ color: {K['tekst']}; }}
            QPushButton#teksttab:checked {{ color: {K['tekst']}; font-weight: 600;
                border-bottom: 2px solid {K['accent_gekozen']}; }}
            QPushButton#teksttab[ring="true"] {{ text-decoration: underline; }}
        """
