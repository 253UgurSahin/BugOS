"""BugOS Task Manager: the Performance details (the advanced view), in the look of the Overview.

On the left a column of tiles (processor, memory, every disk, every network adapter, every graphics card we can
measure), each with its number and a small line in its meter colour; the chosen tile becomes a card, like a chosen
program on the Overview. On the right the chosen part in the Overview's big card (HeroCard): its name with the device
under it, the number of now big and thin, and a 60-second line along the bottom. Under it the numbers that change as
small cards (StatCard) and the facts that do not (cores, model, type of disk ...) in one card.

The graphs are drawn with the shared painter of the design kit (bugos_tasks_kit.draw_graph), antialiased,
straight on the widget: Qt draws them at the screen's device pixel ratio, so they stay sharp at 125 %, 150 % or
200 %. The quiet grid lines are cosmetic one-device-pixel lines placed on the pixel grid. The line between two
measurements is a smooth curve that never overshoots (no dips below zero).

Everything comes from the measurement dictionary of bugos_tasks.Meter.meet (keys cores, disks, nets, gpus, memory).
"""

from __future__ import annotations

import collections
import math
import time

import bugos_tasks as bt
from bugos_tasks_kit import (
    PAGE_WIDTH, PAGE_MARGINS, HeroCard, StatCard, TmCard, clip_corners, meter_kleur, tabular_figures,
    draw_graph, whole_percent,
)
from bugos_ui import K, Knop, Schuif, label, px, t
from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

VENSTER_S = 60.0   # every graph shows the last 60 seconds


def per_second(n: float) -> str:
    """'1.2 MB/s', '512 bytes/s' (numbers, also when it is quiet: this is the advanced view)."""
    return bt.maat(max(n, 0.0)) + "/s"


def percent(n: float | None) -> str:
    return "–" if n is None else whole_percent(n)


def nice_ceiling(waarde: float, minimum: float) -> float:
    """The next 'round' scale above a value: 1, 2 or 5 times a power of ten (at least minimum)."""
    waarde = max(waarde, minimum)
    macht = 10 ** math.floor(math.log10(waarde))
    for stap in (1, 2, 5, 10):
        if waarde <= stap * macht:
            return stap * macht
    return 10 * macht


def stijl() -> str:
    """Nothing of its own any more: the window's style sheet (the design kit) has the tiles and cards."""
    return ""


# ================================================================ the graph ===

TILE_ORDER = ("cpu", "memory", "disk:", "net:", "gpu:")
TILE_GRAPH_HEIGHT = 38   # the small line in a tile (at normal letters)
TILE_GRAPH_INSET = 7     # room under it, above the tile's bottom edge


def tile_rank(sleutel: str) -> int:
    """Where a tile goes in the list on the left (see TILE_ORDER)."""
    return next((i for i, begin in enumerate(TILE_ORDER) if sleutel.startswith(begin)), len(TILE_ORDER))


class DetailGraph(QWidget):
    """A graph of the last 60 seconds in the Overview's style: one or two lines (the second lighter and dashed, like
    'write' and 'send'), a soft fill under the first and three quiet grid lines (none in a tile's small line).
    maximum None: the scale follows the values (in round steps). hoek: round bottom corners along a card's edge."""

    schaal_veranderd = Signal(float)

    def __init__(self, kleur: str, maximum: float | None = 100.0, lijnen: int = 1, minimum_schaal: float = 1.0,
                 klein: bool = False):
        super().__init__()
        self.kleur = kleur                 # a name of a meter colour (meter_kleur) or a colour itself
        self.maximum = maximum
        self.minimum_schaal = minimum_schaal
        self.klein = klein                 # a tile's little graph: no grid, thinner line
        self.hoek = 0
        self.vlak = False                  # a small graph of its own (one logical processor): a soft tile under it
        self.schaal = maximum or minimum_schaal
        self.reeksen: list[collections.deque] = [collections.deque() for _ in range(lijnen)]
        self.setMinimumHeight(px(TILE_GRAPH_HEIGHT) if klein else px(140))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def voeg_toe(self, *waarden: float, moment: float | None = None) -> None:
        nu = time.monotonic() if moment is None else moment
        for reeks, waarde in zip(self.reeksen, waarden):
            reeks.append((nu, max(float(waarde or 0.0), 0.0)))
            # Keep one point older than the window: the line then runs in from the left edge.
            while len(reeks) > 2 and nu - reeks[1][0] > VENSTER_S:
                reeks.popleft()
        if self.maximum is None:
            hoogste = max((w for reeks in self.reeksen for _, w in reeks), default=0.0)
            schaal = nice_ceiling(hoogste * 1.1, self.minimum_schaal)
            if schaal != self.schaal:
                self.schaal = schaal
                self.schaal_veranderd.emit(schaal)
        if self.isVisible():
            self.update()

    def laatste(self, lijn: int = 0) -> float:
        reeks = self.reeksen[lijn]
        return reeks[-1][1] if reeks else 0.0

    def kleur_(self) -> QColor:
        return QColor(self.kleur) if self.kleur.startswith("#") else meter_kleur(self.kleur)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip_corners(p, self, self.hoek)
        r = QRectF(self.rect())
        if self.vlak:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(K["knop"]))
            p.drawRoundedRect(r, 8, 8)
            pad = QPainterPath()
            pad.addRoundedRect(r, 8, 8)
            p.setClipPath(pad)
            r = r.adjusted(0, 6, 0, 0)
        elif not self.klein:
            r = r.adjusted(0, 10, 0, 0)
        else:
            # A tile's small line: room above and below, so a quiet line never lies on the card's bottom edge.
            r = r.adjusted(1, px(6), -1, -px(TILE_GRAPH_INSET))
        nu = max((reeks[-1][0] for reeks in self.reeksen if reeks), default=time.monotonic())
        hoogste = self.maximum or self.schaal or 1.0
        reeksen = [[(r.right() - (nu - moment) / VENSTER_S * r.width(),
                     r.bottom() - min(waarde / hoogste, 1.0) * r.height()) for moment, waarde in reeks]
                   for reeks in self.reeksen]
        draw_graph(p, r, reeksen, self.kleur_(), rooster=0 if (self.klein or self.vlak) else 3,
                   dik=1.6 if (self.klein or self.vlak) else 2.0)


class DotLegend(QWidget):
    """Round dots with plain words ('Read', 'Written'), like the dot of the Overview's sentence. On one line when
    there is room; in a narrow card the words go in as many columns as fit, on more lines."""

    def __init__(self, delen: list[tuple[str, QColor]]):
        super().__init__()
        buiten = QHBoxLayout(self)
        buiten.setContentsMargins(0, 0, 0, 0)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(px(22))
        self.grid.setVerticalSpacing(px(4))
        buiten.addLayout(self.grid)
        buiten.addStretch(1)
        self.delen: list[QWidget] = []
        for naam, kleur in delen:
            deel = QWidget()
            lay = QHBoxLayout(deel)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(px(6))
            stip = QWidget()
            d = px(8)
            stip.setFixedSize(d, d)
            stip.setStyleSheet(f"background: rgba({kleur.red()},{kleur.green()},{kleur.blue()},"
                               f"{kleur.alphaF():.2f}); border-radius: {d // 2}px;")
            lay.addWidget(stip)
            lay.addWidget(label(naam, "klein", wrap=False))
            self.delen.append(deel)
        self.kolommen = 0
        self._place(len(self.delen))

    def width_for(self, kolommen: int) -> int:
        breed = [d.sizeHint().width() for d in self.delen]
        return sum(max(breed[c::kolommen], default=0) for c in range(kolommen)) \
            + self.grid.horizontalSpacing() * (max(min(kolommen, len(breed)), 1) - 1)

    def _place(self, kolommen: int) -> None:
        kolommen = max(kolommen, 1)
        if kolommen == self.kolommen:
            return
        self.kolommen = kolommen
        for d in self.delen:
            self.grid.removeWidget(d)
        for i, d in enumerate(self.delen):
            self.grid.addWidget(d, i // kolommen, i % kolommen)
        self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.width_for(len(self.delen)), super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.width_for(1), super().minimumSizeHint().height())

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        if self.width() > 1:
            self._place(next((k for k in range(len(self.delen), 1, -1) if self.width_for(k) <= self.width()), 1))


def stip_legenda(delen: list[tuple[str, QColor]]) -> QWidget:
    return DotLegend(delen)


class LegendRow(QWidget):
    """Under a big card's heading: what the line shows (dots with words, a switch) on the left and its scale on the
    right ('Last 60 seconds'). When the card is too narrow for both (large letters in a narrow window), the scale
    goes on a line of its own under it, instead of making the page slide sideways. Add to the left part with
    links_lay (insertWidget, insertLayout)."""

    def __init__(self, schaal_label: QWidget):
        super().__init__()
        self.links = QWidget()
        self.links_lay = QHBoxLayout(self.links)
        self.links_lay.setContentsMargins(0, 0, 0, 0)
        self.links_lay.setSpacing(px(12))
        self.links_lay.addStretch(1)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(px(12))
        self.grid.setVerticalSpacing(px(4))
        self.grid.addWidget(self.links, 0, 0)
        self.grid.setColumnStretch(0, 1)
        self.schaal = schaal_label
        self.apart = True
        self._place(False)

    def _place(self, apart: bool) -> None:
        if apart == self.apart:
            return
        self.apart = apart
        self.grid.removeWidget(self.schaal)
        if apart:
            self.grid.addWidget(self.schaal, 1, 0, Qt.AlignmentFlag.AlignLeft)
        else:
            self.grid.addWidget(self.schaal, 0, 1, Qt.AlignmentFlag.AlignRight)
        self.updateGeometry()

    def _left_width(self) -> int:
        return self.links.minimumSizeHint().width()

    def together_width(self) -> int:
        """The least width with the scale on the same line (and the left part on one line too)."""
        links = self.links.sizeHint().width()
        return links + (self.grid.horizontalSpacing() if links > 0 else 0) + self.schaal.sizeHint().width()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        hint = super().minimumSizeHint()
        return QSize(max(self._left_width(), self.schaal.sizeHint().width()), hint.height())

    def fit(self) -> None:
        if self.width() > 1:
            self._place(self.width() < self.together_width())

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.fit()


def lichter(kleur: QColor, alfa: float) -> QColor:
    c = QColor(kleur)
    c.setAlphaF(alfa)
    return c


class CompositionBar(QWidget):
    """The memory in parts, like Windows: in use, modified, standby (cache) and free, as one thin pill in shades of
    the memory colour (the Overview's bars, a little thicker)."""

    DELEN = ("in_use", "modified", "standby", "free")

    def __init__(self):
        super().__init__()
        self.waarden = {d: 0 for d in self.DELEN}
        self.setFixedHeight(px(10))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def zet(self, samenstelling: dict) -> None:
        waarden = {d: max(int(samenstelling.get(d, 0)), 0) for d in self.DELEN}
        if waarden == self.waarden:
            return
        self.waarden = waarden
        self.setToolTip("\n".join(f"{self.naam(d)}: {bt.maat(self.waarden[d])}" for d in self.DELEN))
        self.update()

    @staticmethod
    def naam(deel: str) -> str:
        return {"in_use": t("In gebruik", "In use"), "modified": t("Gewijzigd", "Modified"),
                "standby": t("Stand-by (cache)", "Standby (cache)"), "free": t("Vrij", "Free")}[deel]

    @staticmethod
    def kleur(deel: str) -> QColor:
        if deel == "free":
            return QColor(K["knop"])
        return lichter(meter_kleur("geheugen"), {"in_use": 1.0, "modified": 0.6, "standby": 0.3}[deel])

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        hoek = r.height() / 2
        vorm = QPainterPath()
        vorm.addRoundedRect(r, hoek, hoek)
        p.setClipPath(vorm)
        p.fillRect(r, QColor(K["knop"]))
        totaal = sum(self.waarden.values()) or 1
        x = r.left()
        for deel in self.DELEN:
            breed = r.width() * self.waarden[deel] / totaal
            if breed > 0:
                p.fillRect(QRectF(x, r.top(), breed, r.height()), self.kleur(deel))
                x += breed


class BreakdownBar(CompositionBar):
    """Where the memory in use goes (bugos_tasks.memory_breakdown): the programs, files in memory, compressed swap,
    huge pages, the kernel, the graphics card and what belongs to none of them. Only the memory in use, so free is
    not in it. Each part has a colour of its own (not shades of one colour): next to each other in the bar they must
    stay apart, and every dot reaches 3:1 on the card in both themes."""

    DELEN = bt.BREAKDOWN_PARTS

    @staticmethod
    def naam(deel: str) -> str:
        return {"programs": t("Programma's", "Programs"),
                "files": t("Bestanden in het geheugen", "Files in memory"),
                "zram": t("Gecomprimeerd wisselgeheugen", "Compressed swap"),
                "hugepages": t("Gereserveerde grote pagina's", "Reserved huge pages"),
                "kernel": t("Systeem (kernel)", "System (kernel)"),
                "gpu": t("Videokaart", "Graphics card"),
                "unaccounted": t("Niet toe te wijzen", "Not accounted for")}[deel]

    @staticmethod
    def uitleg(deel: str) -> str:
        return {"programs": t("Wat de programma's zelf gebruiken.", "What the programs use themselves."),
                "files": t("Tijdelijke bestanden in /tmp en /dev/shm, en geheugen dat programma's delen.",
                           "Temporary files in /tmp and /dev/shm, and memory programs share."),
                "zram": t("Stukken van programma's die gecomprimeerd in het werkgeheugen staan.",
                          "Parts of programs kept compressed in memory."),
                "hugepages": t("Vastgehouden voor bijvoorbeeld een virtuele machine, ook als die niet draait.",
                               "Held for a virtual machine, for example, also when it is not running."),
                "kernel": t("Het eigen geheugen van Linux en zijn stuurprogramma's.",
                            "The memory of Linux itself and its drivers."),
                "gpu": t("Werkgeheugen dat de videokaart leent. Het staat bij geen enkel programma.",
                         "System memory the graphics card borrows. It is in no program's numbers."),
                "unaccounted": t("In gebruik, maar bij geen van de delen hierboven, zoals de reserve van Linux zelf. "
                                 "Groeit het steeds terwijl je werkt, dan houdt een stuurprogramma geheugen vast.",
                                 "In use, but in none of the parts above, like Linux's own reserve. If it keeps "
                                 "growing while you work, a driver is holding on to memory.")}[deel]

    @staticmethod
    def kleur(deel: str) -> QColor:
        if deel == "unaccounted":
            return QColor(K["tekst2"])
        if deel == "hugepages":
            return meng(meter_kleur("geheugen"), QColor(K["tekst"]), 0.5)
        return meter_kleur({"programs": "geheugen", "files": "internet", "zram": "opslag", "kernel": "processor",
                            "gpu": "videokaart"}[deel])


def meng(a: QColor, b: QColor, f: float) -> QColor:
    """a mixed with b (f = 0: a, 1: b), opaque."""
    return QColor(round(a.red() + (b.red() - a.red()) * f), round(a.green() + (b.green() - a.green()) * f),
                  round(a.blue() + (b.blue() - a.blue()) * f))


def breakdown_tooltip(delen: dict) -> str:
    """The memory cards' tooltip on the Overview and Processes: how much belongs to no program, then every part."""
    if not delen:
        return ""
    return (t("Hoort bij geen enkel programma: {n}", "Belongs to no program: {n}").format(
                n=bt.maat(max(int(delen.get("outside_programs", 0)), 0)))
            + "\n\n" + "\n".join(f"{BreakdownBar.naam(d)}: {bt.maat(max(int(delen.get(d, 0)), 0))}"
                                   for d in BreakdownBar.DELEN)
            + "\n\n" + t("Meer bij Prestaties › Geheugen.", "More at Performance › Memory."))


class BreakdownCard(TmCard):
    """Performance > Memory: what the memory in use is made of, one line per part with its size and a few words, and
    on top how much of it belongs to no program. That is the number to watch when memory fills up while the list of
    programs stays small (a leak in the kernel or a driver, or files piling up in /tmp)."""

    def __init__(self):
        super().__init__(marge=20, ruimte=10)
        self.setObjectName("tmkaart")
        # The heading wraps: with large letters in a narrow window it may not make the panel wider (reflow).
        self.lay.addWidget(label(t("Waar het geheugen in gebruik naartoe gaat", "Where the memory in use goes"),
                                 "kop3"))
        self.zin = label("", "klein")
        self.lay.addWidget(self.zin)
        self.balk = BreakdownBar()
        self.lay.addWidget(self.balk)
        self.rooster = QGridLayout()
        self.rooster.setHorizontalSpacing(px(10))
        self.rooster.setVerticalSpacing(px(8))
        self.rooster.setColumnStretch(1, 1)
        self.waarden: dict[str, QWidget] = {}
        self.rijen: dict[str, list[QWidget]] = {}
        for i, deel in enumerate(BreakdownBar.DELEN):
            kleur = BreakdownBar.kleur(deel)
            stip = QWidget()
            d = px(8)
            stip.setFixedSize(d, d)
            stip.setStyleSheet(f"background: rgba({kleur.red()},{kleur.green()},{kleur.blue()},"
                               f"{kleur.alphaF():.2f}); border-radius: {d // 2}px;")
            tekst = QVBoxLayout()
            tekst.setContentsMargins(0, 0, 0, 0)
            tekst.setSpacing(px(1))
            naam = label(BreakdownBar.naam(deel), "klein")
            naam.setProperty("sterk", True)
            tekst.addWidget(naam)
            tekst.addWidget(label(BreakdownBar.uitleg(deel), "klein"))
            waarde = label("", "klein", wrap=False)
            waarde.setProperty("sterk", True)
            waarde.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            waarde.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            waarde.setFont(tabular_figures(waarde.font()))
            self.rooster.addWidget(stip, i, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
            self.rooster.addLayout(tekst, i, 1)
            self.rooster.addWidget(waarde, i, 2)
            self.waarden[deel] = waarde
            self.rijen[deel] = [stip, naam, tekst.itemAt(1).widget(), waarde]
        # The dot sits on the first line of the name, not above it.
        self.rooster.setColumnMinimumWidth(0, px(8))
        self.lay.addLayout(self.rooster)

    def zet(self, delen: dict) -> None:
        if not delen:
            return
        self.balk.zet(delen)
        for deel, w in self.waarden.items():
            w.setText(bt.maat(max(int(delen.get(deel, 0)), 0)))
        # Huge pages are only reserved on purpose (a virtual machine): without them the line is left out.
        heeft = int(delen.get("hugepages", 0)) > 0
        for w in self.rijen["hugepages"]:
            if w.isHidden() == heeft:
                w.setVisible(heeft)
        self.zin.setText(t("{buiten} van de {gebruikt} in gebruik hoort bij geen enkel programma: sluiten van "
                           "programma's geeft dat niet terug.",
                           "{buiten} of the {gebruikt} in use belongs to no program: closing programs does not give "
                           "it back.").format(buiten=bt.maat(max(int(delen.get("outside_programs", 0)), 0)),
                                              gebruikt=bt.maat(max(int(delen.get("in_use", 0)), 0))))


# ================================================================ the tiles on the left ===

class PerfTile(QFrame):
    """One part in the left column, like a row on the Overview: the name, the number of now (15 px semibold) and a
    small line in the meter colour along the bottom. The chosen tile becomes a card."""

    gekozen = Signal(str)

    def __init__(self, sleutel: str, naam: str, kleur: str, maximum: float | None = 100.0, lijnen: int = 1,
                 minimum_schaal: float = 1.0):
        super().__init__()
        self.sleutel = sleutel
        self.setObjectName("tegel")
        self.setProperty("gekozen", "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(naam)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        tekst = QVBoxLayout()
        tekst.setContentsMargins(16, 12, 16, 4)
        tekst.setSpacing(1)
        self.naam = label(naam, "klein", wrap=False)
        self.waarde = label("–", "", wrap=False)
        self.waarde.setObjectName("ringwaarde")
        self.waarde.setFont(tabular_figures(self.waarde.font()))
        for w in (self.naam, self.waarde):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            tekst.addWidget(w)
        lay.addLayout(tekst)
        self.grafiek = DetailGraph(kleur, maximum, lijnen, minimum_schaal, klein=True)
        self.grafiek.hoek = 15
        self.grafiek.setFixedHeight(px(TILE_GRAPH_HEIGHT))
        self.grafiek.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.grafiek)

    def kies(self, aan: bool) -> None:
        self.setProperty("gekozen", "true" if aan else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self.gekozen.emit(self.sleutel)
            return
        super().mousePressEvent(e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.gekozen.emit(self.sleutel)
            return
        super().keyPressEvent(e)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(px(210), px(92))


# ================================================================ the panels on the right ===

class Panel(QWidget):
    """The large view of one part: the Overview's big card (name, device, the number of now and its line), the
    numbers that change as small cards, and the fixed facts in one card."""

    def __init__(self, titel: str, grafiek: DetailGraph, eenheid_tekst: str = "", hoogte: int = 180):
        super().__init__()
        self.setObjectName("perfpaneel")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(16)
        self.grafiek = grafiek
        self.held = HeroCard(titel=titel, sub=" ", onderschrift=eenheid_tekst, grafiek=grafiek, hoogte=hoogte)
        self.titel, self.apparaat = self.held.titel, self.held.sub
        self.apparaat.setText("")
        self.apparaat.show()
        self.lay.addWidget(self.held)
        # Under the card's heading: what the line shows (dots with plain words) and its scale, '60 seconds' on the right.
        self.schaal_label = label("", "klein", wrap=False)
        self.legenda_rij = LegendRow(self.schaal_label)
        self.legenda = self.legenda_rij.links_lay
        self.held.midden.setContentsMargins(20, 10, 20, 0)
        self.held.midden.addWidget(self.legenda_rij)
        self.getallen = QGridLayout()
        self.getallen.setHorizontalSpacing(16)
        self.getallen.setVerticalSpacing(16)
        self.lay.addLayout(self.getallen)
        self.feiten_kaart = TmCard(marge=20, ruimte=10)
        self.feiten_kaart.lay.addWidget(label(t("Over dit onderdeel", "About this part"), "kop3", wrap=False))
        self.feiten = QGridLayout()
        self.feiten.setHorizontalSpacing(px(16))
        self.feiten.setVerticalSpacing(px(4))
        self.feiten.setColumnStretch(1, 1)
        self.feiten.setColumnStretch(3, 1)
        self.feiten_kaart.lay.addLayout(self.feiten)
        self.feiten_kaart.hide()
        self.lay.addWidget(self.feiten_kaart)
        self.lay.addStretch(1)
        self._getal: dict[str, StatCard] = {}
        self._feit: dict[str, object] = {}
        self._feit_rijen: list[tuple[QWidget, QWidget]] = []   # (name, value) in the order they came
        self._schaal_tekst = ""
        # Three small cards in a row and two facts side by side when there is room; in a narrow window with large
        # letters two (or one) cards and one fact per line, instead of a page that slides sideways (see reflow).
        self.kolommen = 0
        self.paren = 0
        self._zet_kolommen(3)
        self._zet_paren(2)

    # ------------------------------------------------------------ reflow in a narrow window
    def _stats_width(self, kolommen: int) -> int:
        """The least width of the small cards in this many columns."""
        kaarten = list(self._getal.values())
        if not kaarten:
            return 0
        breed = [k.minimumSizeHint().width() for k in kaarten]
        kolom = [max(breed[c::kolommen], default=0) for c in range(kolommen)]
        return sum(kolom) + self.getallen.horizontalSpacing() * (max(min(kolommen, len(kaarten)), 1) - 1)

    def _facts_width(self, paren: int) -> int:
        """The least width of the facts card with this many facts side by side."""
        if not self._feit_rijen:
            return 0
        m = self.feiten_kaart.lay.contentsMargins()
        breed = 0
        for c in range(paren):
            rijen = self._feit_rijen[c::paren]
            if rijen:
                breed += max(n.sizeHint().width() for n, _ in rijen) + max(w.sizeHint().width() for _, w in rijen)
        gebruikt = min(paren, len(self._feit_rijen))
        breed += self.feiten.horizontalSpacing() * (2 * gebruikt - 1)
        kop = self.feiten_kaart.lay.itemAt(0).widget()
        return m.left() + m.right() + max(breed, kop.sizeHint().width() if kop is not None else 0)

    def _rest_width(self) -> int:
        """The least width of everything else in the panel (the big cards, the memory composition ...)."""
        breed = 0
        for i in range(self.lay.count()):
            item = self.lay.itemAt(i)
            if item.layout() is self.getallen or item.widget() is self.feiten_kaart:
                continue
            breed = max(breed, item.minimumSize().width())
        return breed

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        hint = super().minimumSizeHint()
        smal = max(self._rest_width(), self._stats_width(1), self._facts_width(1))
        return QSize(min(hint.width(), smal), hint.height())

    def _zet_kolommen(self, kolommen: int) -> None:
        if kolommen == self.kolommen:
            return
        self.kolommen = kolommen
        kaarten = list(self._getal.values())
        for k in kaarten:
            self.getallen.removeWidget(k)
        for c in range(max(self.getallen.columnCount(), 3)):
            self.getallen.setColumnStretch(c, 1 if c < kolommen else 0)
        for n, k in enumerate(kaarten):
            self.getallen.addWidget(k, n // kolommen, n % kolommen)

    def _zet_paren(self, paren: int) -> None:
        if paren == self.paren:
            return
        self.paren = paren
        for naam, waarde in self._feit_rijen:
            self.feiten.removeWidget(naam)
            self.feiten.removeWidget(waarde)
        for c in range(max(self.feiten.columnCount(), 4)):
            self.feiten.setColumnStretch(c, 1 if c % 2 and c < 2 * paren else 0)
        for n, (naam, waarde) in enumerate(self._feit_rijen):
            rij, kolom = n // paren, (n % paren) * 2
            self.feiten.addWidget(naam, rij, kolom)
            self.feiten.addWidget(waarde, rij, kolom + 1)

    def reflow(self) -> None:
        """As many small cards in a row (3, 2 or 1) and facts side by side (2 or 1) as fit in the panel's width."""
        breed = self.width()
        if breed <= 1:
            return
        voor = (self.kolommen, self.paren)
        self._zet_kolommen(next((k for k in (3, 2) if self._stats_width(k) <= breed), 1))
        self._zet_paren(2 if self._facts_width(2) <= breed else 1)
        if (self.kolommen, self.paren) != voor:
            self.updateGeometry()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.reflow()

    def zet_schaal(self, tekst: str) -> None:
        """The scale of the line ('up to 2 MB/s'), always with the time it covers."""
        self._schaal_tekst = tekst
        tijd = t("laatste 60 seconden", "last 60 seconds")
        self.schaal_label.setText(f"{tekst} · {tijd}" if tekst else tijd[:1].upper() + tijd[1:])

    def legenda_toe(self, delen: list[tuple[str, QColor]]) -> None:
        self.legenda.insertWidget(0, stip_legenda(delen))

    def tweede_kaart(self, titel: str, grafiek: DetailGraph, eenheid_tekst: str = "") -> HeroCard:
        """A second graph (write speed, video memory): a smaller big card under the first."""
        kaart = HeroCard(titel=titel, onderschrift=eenheid_tekst, grafiek=grafiek, hoogte=110)
        kaart.midden.setContentsMargins(20, 10, 20, 0)
        kaart.titel.setObjectName("")
        kaart.titel.setProperty("rol", "kop3")
        self.lay.insertWidget(self.lay.indexOf(self.held) + 1, kaart)
        return kaart

    def getal(self, sleutel: str, naam: str, waarde: str) -> None:
        """A number that changes, as a small card (a name over the value), three in a row."""
        if sleutel not in self._getal:
            n = len(self._getal)
            kaart = StatCard("", naam, ring=False)
            kaart.waarde.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.getallen.addWidget(kaart, n // self.kolommen, n % self.kolommen)
            self._getal[sleutel] = kaart
            self.reflow()
        self._getal[sleutel].zet(waarde)

    def feit(self, sleutel: str, naam: str, waarde: str) -> None:
        """A fact (small, name and value), two columns in the facts card. Without a value it is left out."""
        if not waarde and sleutel not in self._feit:
            return
        if sleutel not in self._feit:
            n = len(self._feit)
            rij, kolom = n // self.paren, (n % self.paren) * 2
            naam_label = label(naam, "klein", wrap=False)
            self.feiten.addWidget(naam_label, rij, kolom)
            w = label("", "klein", wrap=False)
            w.setProperty("sterk", True)
            w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.feiten.addWidget(w, rij, kolom + 1)
            self._feit[sleutel] = w
            self._feit_rijen.append((naam_label, w))
            self.feiten_kaart.show()
        w = self._feit[sleutel]
        if w.text() != waarde:
            w.setText(waarde)
            self.reflow()


class CpuPanel(Panel):
    def __init__(self):
        super().__init__(t("Processor", "Processor"), DetailGraph("processor", 100.0), t("in gebruik", "in use"))
        self.zet_schaal("")
        wissel = QHBoxLayout()
        wissel.setSpacing(px(10))
        wissel.addWidget(label(t("Elke logische processor apart", "Each logical processor"), "klein", wrap=False))
        self.per_kern = Schuif(False)
        self.per_kern.setAccessibleName(t("Elke logische processor apart", "Each logical processor"))
        self.per_kern.toggled.connect(self.wissel_kernen)
        wissel.addWidget(self.per_kern)
        self.legenda.insertLayout(0, wissel)
        self.kernen_vak = QWidget()
        self.kernen_rooster = QGridLayout(self.kernen_vak)
        self.kernen_rooster.setContentsMargins(20, 4, 20, 20)
        self.kernen_rooster.setSpacing(px(6))
        self.kernen_vak.hide()
        self.held.lay.addWidget(self.kernen_vak, 1)
        self.kern_grafieken: list[DetailGraph] = []

    def wissel_kernen(self, aan: bool) -> None:
        """One graph for the whole processor, or a small one per logical processor (like Windows)."""
        self.grafiek.setVisible(not aan)
        self.kernen_vak.setVisible(aan)

    def zet_kernen(self, waarden: list[float], moment: float) -> None:
        if len(waarden) != len(self.kern_grafieken):
            while self.kernen_rooster.count():
                w = self.kernen_rooster.takeAt(0).widget()
                if w is not None:
                    w.deleteLater()
            self.kern_grafieken = []
            kolommen = max(1, math.ceil(math.sqrt(len(waarden) * 1.5)))
            for i in range(len(waarden)):
                g = DetailGraph("processor", 100.0)
                g.vlak = True
                g.setMinimumHeight(px(48))
                g.setToolTip(t(f"Logische processor {i}", f"Logical processor {i}"))
                self.kernen_rooster.addWidget(g, i // kolommen, i % kolommen)
                self.kern_grafieken.append(g)
        for g, w in zip(self.kern_grafieken, waarden):
            g.voeg_toe(w, moment=moment)


class MemoryPanel(Panel):
    def __init__(self):
        super().__init__(t("Geheugen", "Memory"), DetailGraph("geheugen", 1.0), t("in gebruik", "in use"))
        self.zet_schaal("")
        kaart = TmCard(marge=20, ruimte=10)
        kaart.lay.addWidget(label(t("Samenstelling van het geheugen", "Memory composition"), "kop3"))
        self.balk = CompositionBar()
        kaart.lay.addWidget(self.balk)
        legenda = stip_legenda([(CompositionBar.naam(d), CompositionBar.kleur(d)) for d in CompositionBar.DELEN])
        kaart.lay.addWidget(legenda)
        self.lay.insertWidget(self.lay.indexOf(self.held) + 1, kaart)
        self.uitsplitsing = BreakdownCard()
        self.lay.insertWidget(self.lay.indexOf(kaart) + 1, self.uitsplitsing)


class DiskPanel(Panel):
    def __init__(self, nummer: int, apparaat: bt.DiskDevice, systeem: bool):
        self.bezig = DetailGraph("schijf", 100.0)
        super().__init__(t(f"Schijf {nummer}", f"Disk {nummer}") + f" ({apparaat.name})", self.bezig,
                         t("actieve tijd", "active time"))
        self.apparaat.setText(apparaat.model)
        self.zet_schaal("")
        self.snelheid = DetailGraph("schijf", None, lijnen=2, minimum_schaal=100e3)
        self.snelheid_kaart = self.tweede_kaart(t("Lezen en schrijven", "Reading and writing"), self.snelheid,
                                                t("gelezen", "read"))
        kleur = meter_kleur("schijf")
        self.schaal_label = label("", "klein", wrap=False)
        rij = LegendRow(self.schaal_label)
        rij.links_lay.insertWidget(0, stip_legenda([(t("Lezen", "Read"), kleur),
                                                    (t("Schrijven", "Write"), lichter(kleur, 0.6))]))
        self.snelheid_kaart.midden.addWidget(rij)
        self.snelheid.schaal_veranderd.connect(lambda s: self.schaal_label.setText(self._tot(s)))
        self.schaal_label.setText(self._tot(self.snelheid.schaal))
        soort = {"nvme": "SSD (NVMe)", "ssd": "SSD", "hdd": t("Harde schijf (HDD)", "Hard disk (HDD)"), "usb": "USB",
                 "mmc": "eMMC"}.get(apparaat.kind, "")
        self.feit("capaciteit", t("Capaciteit", "Capacity"), bt.maat(apparaat.size) if apparaat.size else "")
        self.feit("soort", t("Soort", "Type"), soort)
        self.feit("model", t("Model", "Model"), apparaat.model)
        self.feit("systeem", t("Systeemschijf", "System disk"), t("Ja", "Yes") if systeem else t("Nee", "No"))

    @staticmethod
    def _tot(schaal: float) -> str:
        return t(f"tot {per_second(schaal)} · laatste 60 seconden", f"up to {per_second(schaal)} · last 60 seconds")


class NetPanel(Panel):
    def __init__(self, naam: str, wifi: bool):
        super().__init__(t("Wifi", "Wi-Fi") if wifi else "Ethernet",
                         DetailGraph("internet", None, lijnen=2, minimum_schaal=100e3), t("ontvangen", "received"))
        self.apparaat.setText(naam)
        kleur = meter_kleur("internet")
        self.legenda_toe([(t("Ontvangen", "Received"), kleur), (t("Verzonden", "Sent"), lichter(kleur, 0.6))])
        self.grafiek.schaal_veranderd.connect(lambda s: self.zet_schaal(t(f"tot {per_second(s)}",
                                                                          f"up to {per_second(s)}")))
        self.zet_schaal(t(f"tot {per_second(self.grafiek.schaal)}", f"up to {per_second(self.grafiek.schaal)}"))
        self.feit("adapter", t("Adapter", "Adapter name"), naam)
        self.feit("soort", t("Verbinding", "Connection type"), t("Wifi", "Wi-Fi") if wifi else "Ethernet")


class GpuPanel(Panel):
    def __init__(self, nummer: int, naam: str):
        super().__init__(t(f"Videokaart {nummer}", f"Graphics card {nummer}"), DetailGraph("videokaart", 100.0),
                         t("bezig", "busy"))
        self.apparaat.setText(naam)
        self.zet_schaal("")
        self.geheugen = DetailGraph("videokaart", 1.0)
        self.geheugen_kaart = self.tweede_kaart(t("Eigen videogeheugen", "Dedicated video memory"), self.geheugen,
                                                t("in gebruik", "in use"))
        self.schaal_label = label(t("Laatste 60 seconden", "Last 60 seconds"), "klein", wrap=False)
        self.geheugen_kaart.midden.addWidget(LegendRow(self.schaal_label))


# ================================================================ the whole view ===

class Stapel(QWidget):
    """The panels on top of each other, one shown. Not a QStackedWidget: that is as tall as its tallest panel (also
    for the height a width needs), so the processor got a scroll bar because the disk has two graphs."""

    def __init__(self):
        super().__init__()
        self.setObjectName("pagina")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.huidig: QWidget | None = None

    def addWidget(self, w: QWidget) -> None:  # noqa: N802
        w.setVisible(self.huidig is None)
        if self.huidig is None:
            self.huidig = w
        self.lay.addWidget(w)

    def setCurrentWidget(self, w: QWidget) -> None:  # noqa: N802
        for i in range(self.lay.count()):
            ander = self.lay.itemAt(i).widget()
            if ander is not None and ander is not w:
                ander.hide()
        w.show()
        self.huidig = w

    def currentWidget(self) -> QWidget | None:  # noqa: N802
        return self.huidig


class PerformanceView(QWidget):
    """The Performance details: the column of tiles on the left, the chosen part's cards on the right, with the
    margins and the greatest width of the Overview."""

    def __init__(self):
        super().__init__()
        self.setObjectName("pagina")
        buiten = QHBoxLayout(self)
        buiten.setContentsMargins(0, 0, 0, 0)
        midden = QWidget()
        midden.setMaximumWidth(PAGE_WIDTH)   # like the Overview (a Pagina): left, at most this wide
        buiten.addWidget(midden, 1)
        buiten.addStretch(0)
        hoofd = QVBoxLayout(midden)
        links_m, boven_m, rechts_m, onder_m = PAGE_MARGINS
        hoofd.setContentsMargins(links_m, boven_m, rechts_m, 0)
        hoofd.setSpacing(px(8))
        # Back to the simple cards (only shown in the simple view; the window decides).
        self.terug = Knop(t("Terug naar het overzicht", "Back to the overview"), "stil", "lijn:terug")
        hoofd.addWidget(self.terug, 0, Qt.AlignmentFlag.AlignLeft)
        rij = QHBoxLayout()
        rij.setSpacing(px(20))
        hoofd.addLayout(rij, 1)
        self.links = QWidget()
        self.links.setObjectName("pagina")
        self.tegels_lay = QVBoxLayout(self.links)
        self.tegels_lay.setContentsMargins(0, 0, 0, onder_m)
        self.tegels_lay.setSpacing(px(4))
        self.tegels_lay.addStretch(1)
        links_rol = QScrollArea()
        links_rol.setWidget(self.links)
        links_rol.setWidgetResizable(True)
        links_rol.setFrameShape(QFrame.Shape.NoFrame)
        links_rol.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        links_rol.setFixedWidth(px(232))
        rij.addWidget(links_rol)
        self.stapel = Stapel()
        rechts = QWidget()
        rechts.setObjectName("pagina")
        rechts_lay = QVBoxLayout(rechts)
        rechts_lay.setContentsMargins(0, 0, 0, onder_m)
        rechts_lay.addWidget(self.stapel)
        rechts_rol = QScrollArea()
        rechts_rol.setWidget(rechts)
        rechts_rol.setWidgetResizable(True)
        rechts_rol.setFrameShape(QFrame.Shape.NoFrame)
        rechts_rol.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        rij.addWidget(rechts_rol, 1)
        self.tegels: dict[str, PerfTile] = {}
        self.panelen: dict[str, Panel] = {}
        self.gekozen = ""
        self.hw = None   # bugos_hardware.Hardware (set by the window)
        self.systeem_schijf = ""
        self.cpu = CpuPanel()
        self.voeg_toe("cpu", t("Processor", "Processor"), "processor", self.cpu)
        self.geheugen = MemoryPanel()
        self.voeg_toe("memory", t("Geheugen", "Memory"), "geheugen", self.geheugen, maximum=1.0)
        self.kies("cpu")

    def voeg_toe(self, sleutel: str, naam: str, kleur: str, paneel: Panel, maximum: float | None = 100.0,
                 lijnen: int = 1, minimum_schaal: float = 1.0) -> PerfTile:
        tegel = PerfTile(sleutel, naam, kleur, maximum, lijnen, minimum_schaal)
        tegel.gekozen.connect(self.kies)
        # Always in the order of Windows (processor, memory, disks, adapters, graphics cards), also for a part that
        # appears later (a USB disk plugged in).
        plek = sum(1 for s in self.tegels if tile_rank(s) <= tile_rank(sleutel))
        self.tegels_lay.insertWidget(plek, tegel)
        self.tegels[sleutel] = tegel
        self.stapel.addWidget(paneel)
        self.panelen[sleutel] = paneel
        return tegel

    def weg(self, sleutel: str) -> None:
        """A part that is gone (a USB disk pulled out, an adapter switched off)."""
        tegel, paneel = self.tegels.pop(sleutel, None), self.panelen.pop(sleutel, None)
        for w in (tegel, paneel):
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        if self.gekozen == sleutel:
            self.kies("cpu")

    def kies(self, sleutel: str) -> None:
        if sleutel not in self.panelen:
            return
        self.gekozen = sleutel
        self.stapel.setCurrentWidget(self.panelen[sleutel])
        for s, tegel in self.tegels.items():
            tegel.kies(s == sleutel)

    def volgorde(self) -> list[str]:
        """The keys of the tiles, top to bottom."""
        return sorted(self.tegels, key=lambda s: self.tegels_lay.indexOf(self.tegels[s]))

    # ------------------------------------------------------------ measurements
    def bijwerken(self, m: dict, extra: dict | None = None) -> None:
        """A new measurement. extra: what the window knows that does not change (speed, uptime, hardware ...)."""
        extra = extra or {}
        nu = time.monotonic()
        self._cpu(m, extra, nu)
        self._geheugen(m, nu)
        self._schijven(m, nu)
        self._netwerk(m, extra, nu)
        self._videokaarten(m, nu)

    def _cpu(self, m: dict, extra: dict, nu: float) -> None:
        procent = float(m.get("processor", 0.0))
        self.cpu.grafiek.voeg_toe(procent, moment=nu)
        self.tegels["cpu"].grafiek.voeg_toe(procent, moment=nu)
        snelheid = extra.get("speed", "")
        self.tegels["cpu"].waarde.setText(" · ".join(x for x in (percent(procent), snelheid) if x))
        self.cpu.held.zet_getal(percent(procent), " · ".join(x for x in (t("in gebruik", "in use"), snelheid) if x))
        if m.get("cores"):
            self.cpu.zet_kernen(m["cores"], nu)
        cpu = getattr(self.hw, "cpu", None)
        self.cpu.apparaat.setText(getattr(cpu, "name", "") or "")
        self.cpu.getal("gebruik", t("Gebruik", "Utilization"), percent(procent))
        self.cpu.getal("snelheid", t("Snelheid", "Speed"), snelheid or "–")
        self.cpu.getal("processen", t("Processen", "Processes"), str(len(m.get("processen", []))))
        self.cpu.getal("threads", t("Threads", "Threads"), str(m.get("threads", 0) or "–"))
        self.cpu.getal("actief", t("Actief sinds", "Up time"), extra.get("uptime", "–"))
        temp = m.get("temperatuur")
        self.cpu.getal("temperatuur", t("Temperatuur", "Temperature"), f"{temp:.0f} °C" if temp else "–")
        if cpu is not None:
            self.cpu.feit("basis", t("Basissnelheid", "Base speed"), extra.get("base_speed", ""))
            self.cpu.feit("hoogste", t("Hoogste snelheid", "Maximum speed"), extra.get("max_speed", ""))
            self.cpu.feit("voeten", t("Processorvoeten", "Sockets"), str(cpu.sockets) if cpu.sockets else "")
            self.cpu.feit("kernen", t("Kernen", "Cores"), str(cpu.cores) if cpu.cores else "")
            self.cpu.feit("logisch", t("Logische processors", "Logical processors"),
                          str(cpu.threads or len(m.get("cores", [])) or ""))
            self.cpu.feit("virtualisatie", t("Virtualisatie", "Virtualization"),
                          t("Aan", "Enabled") if cpu.virtualization else t("Uit", "Disabled"))
            self.cpu.feit("l3", t("L3-cache", "L3 cache"), bt.maat(cpu.cache_l3) if cpu.cache_l3 else "")

    def _geheugen(self, m: dict, nu: float) -> None:
        g = m.get("memory") or {}
        totaal = g.get("total") or m.get("geheugen_totaal", 0)
        gebruikt = m.get("geheugen_gebruikt", 0)
        if totaal:
            self.geheugen.grafiek.maximum = float(totaal)
            self.tegels["memory"].grafiek.maximum = float(totaal)
        self.geheugen.grafiek.voeg_toe(gebruikt, moment=nu)
        self.tegels["memory"].grafiek.voeg_toe(gebruikt, moment=nu)
        deel = gebruikt / totaal * 100 if totaal else 0
        self.tegels["memory"].waarde.setText(f"{bt.maat(gebruikt)} · {deel:.0f}%")
        self.geheugen.held.zet_getal(bt.maat(gebruikt), t(f"van {bt.maat(totaal)} in gebruik",
                                                          f"of {bt.maat(totaal)} in use") if totaal else "")
        self.geheugen.apparaat.setText(bt.maat(totaal) if totaal else "")
        if g:
            self.geheugen.balk.zet(g)
            self.geheugen.uitsplitsing.zet(g.get("breakdown") or {})
        self.geheugen.getal("gebruik", t("In gebruik", "In use"), bt.maat(gebruikt))
        self.geheugen.getal("beschikbaar", t("Beschikbaar", "Available"), bt.maat(g.get("available", totaal - gebruikt)))
        self.geheugen.getal("vastgelegd", t("Vastgelegd", "Committed"),
                            f"{bt.maat(g.get('committed', 0))} / {bt.maat(g.get('commit_limit', 0))}"
                            if g.get("commit_limit") else "–")
        self.geheugen.getal("cache", t("In cache", "Cached"), bt.maat(g.get("cached", 0)))
        self.geheugen.getal("wissel", t("Wisselgeheugen", "Swap"),
                            f"{bt.maat(g.get('swap_used', 0))} / {bt.maat(g.get('swap_total', 0))}"
                            if g.get("swap_total") else t("Geen", "None"))
        self.geheugen.getal("gedeeld", t("Gedeeld", "Shared"), bt.maat(g.get("shared", 0)))
        self.geheugen.feit("totaal", t("Totaal", "Total"), bt.maat(totaal) if totaal else "")
        self.geheugen.feit("gewijzigd", t("Gewijzigd", "Modified"), bt.maat(g.get("modified", 0)))
        self.geheugen.feit("standby", t("Stand-by", "Standby"), bt.maat(g.get("standby", 0)))
        self.geheugen.feit("vrij", t("Vrij", "Free"), bt.maat(g.get("free", 0)))

    def _schijven(self, m: dict, nu: float) -> None:
        schijven = m.get("disks") or {}
        for sleutel in [s for s in self.panelen if s.startswith("disk:") and s[5:] not in schijven]:
            self.weg(sleutel)
        for naam in sorted(schijven):
            sleutel = f"disk:{naam}"
            if sleutel not in self.panelen:
                apparaat = bt.disk_device(naam)
                eigen = getattr(self.hw, "disk", None)
                if eigen is not None and eigen.device == naam and not (apparaat.model and apparaat.size):
                    apparaat = bt.DiskDevice(naam, apparaat.model or eigen.model, apparaat.kind or eigen.kind,
                                             apparaat.size or eigen.size)
                if not apparaat.size and (bt.sys_map() / "block" / naam / "size").exists():
                    continue   # an empty card reader or a drive without a disk in it
                nummer = len([s for s in self.panelen if s.startswith("disk:")])
                paneel = DiskPanel(nummer, apparaat, naam == self.systeem_schijf)
                soort = {"nvme": "SSD (NVMe)", "ssd": "SSD", "hdd": "HDD", "usb": "USB", "mmc": "eMMC"}.get(
                    apparaat.kind, "")
                tegel = self.voeg_toe(sleutel, t(f"Schijf {nummer}", f"Disk {nummer}") + f" ({naam})", "schijf", paneel)
                tegel.setToolTip(" · ".join(x for x in (apparaat.model, soort) if x))
            s = schijven[naam]
            paneel = self.panelen[sleutel]
            paneel.bezig.voeg_toe(s.get("active", 0.0), moment=nu)
            paneel.snelheid.voeg_toe(s.get("read", 0.0), s.get("write", 0.0), moment=nu)
            tegel = self.tegels[sleutel]
            tegel.grafiek.voeg_toe(s.get("active", 0.0), moment=nu)
            tegel.waarde.setText(f"{percent(s.get('active', 0.0))}")
            paneel.held.zet_getal(percent(s.get("active", 0.0)))
            paneel.snelheid_kaart.zet_getal(per_second(s.get("read", 0.0)),
                                            t(f"gelezen · {per_second(s.get('write', 0.0))} geschreven",
                                              f"read · {per_second(s.get('write', 0.0))} written"))
            paneel.getal("actief", t("Actieve tijd", "Active time"), percent(s.get("active", 0.0)))
            paneel.getal("lezen", t("Leessnelheid", "Read speed"), per_second(s.get("read", 0.0)))
            paneel.getal("schrijven", t("Schrijfsnelheid", "Write speed"), per_second(s.get("write", 0.0)))

    def _netwerk(self, m: dict, extra: dict, nu: float) -> None:
        adapters = m.get("nets") or {}
        for sleutel in [s for s in self.panelen if s.startswith("net:") and s[4:] not in adapters]:
            self.weg(sleutel)
        for naam in sorted(adapters):
            sleutel = f"net:{naam}"
            if sleutel not in self.panelen:
                wifi = bt.net_wireless(naam) or naam == extra.get("wifi_adapter")
                paneel = NetPanel(naam, wifi)
                self.voeg_toe(sleutel, (t("Wifi", "Wi-Fi") if wifi else "Ethernet") + f" ({naam})", "internet", paneel,
                              maximum=None, lijnen=2, minimum_schaal=100e3)
            a = adapters[naam]
            paneel, tegel = self.panelen[sleutel], self.tegels[sleutel]
            paneel.grafiek.voeg_toe(a.get("rx", 0.0), a.get("tx", 0.0), moment=nu)
            tegel.grafiek.voeg_toe(a.get("rx", 0.0), a.get("tx", 0.0), moment=nu)
            tegel.waarde.setText(f"↓ {per_second(a.get('rx', 0.0))}  ↑ {per_second(a.get('tx', 0.0))}")
            paneel.held.zet_getal(per_second(a.get("rx", 0.0)),
                                  t(f"ontvangen · {per_second(a.get('tx', 0.0))} verzonden",
                                    f"received · {per_second(a.get('tx', 0.0))} sent"))
            paneel.getal("ontvangen", t("Ontvangen", "Receive"), per_second(a.get("rx", 0.0)))
            paneel.getal("verzonden", t("Verzonden", "Send"), per_second(a.get("tx", 0.0)))
            if naam == extra.get("ipv4_adapter"):
                paneel.feit("ipv4", t("IPv4-adres", "IPv4 address"), extra.get("ipv4", ""))

    def _videokaarten(self, m: dict, nu: float) -> None:
        kaarten = m.get("gpus") or []
        sleutels = {f"gpu:{g.card}" for g in kaarten}
        for sleutel in [s for s in self.panelen if s.startswith("gpu:") and s not in sleutels]:
            self.weg(sleutel)
        for nummer, g in enumerate(kaarten):
            sleutel = f"gpu:{g.card}"
            naam, stuur = g.name, ""
            for kaart in getattr(self.hw, "gpus", None) or []:
                if g.slot and getattr(kaart, "slot", "") == g.slot:
                    naam, stuur = naam or kaart.full_name, kaart.driver
            if sleutel not in self.panelen:
                paneel = GpuPanel(nummer, naam)
                tegel = self.voeg_toe(sleutel, t(f"Videokaart {nummer}", f"Graphics card {nummer}"), "videokaart",
                                      paneel)
                tegel.setToolTip(naam)
            paneel, tegel = self.panelen[sleutel], self.tegels[sleutel]
            paneel.grafiek.voeg_toe(g.busy or 0.0, moment=nu)
            tegel.grafiek.voeg_toe(g.busy or 0.0, moment=nu)
            if g.vram_total:
                paneel.geheugen.maximum = float(g.vram_total)
            paneel.geheugen.voeg_toe(g.vram_used, moment=nu)
            tegel.waarde.setText(percent(g.busy))
            paneel.held.zet_getal(percent(g.busy))
            paneel.geheugen_kaart.zet_getal(bt.maat(g.vram_used),
                                            t(f"van {bt.maat(g.vram_total)}", f"of {bt.maat(g.vram_total)}")
                                            if g.vram_total else "")
            paneel.getal("gebruik", t("Gebruik", "Utilization"), percent(g.busy))
            paneel.getal("geheugen", t("Eigen videogeheugen", "Dedicated GPU memory"),
                         f"{bt.maat(g.vram_used)} / {bt.maat(g.vram_total)}" if g.vram_total else "–")
            paneel.feit("stuur", t("Stuurprogramma", "Driver"), stuur)
            paneel.feit("slot", t("PCI-plek", "PCI location"), g.slot)
