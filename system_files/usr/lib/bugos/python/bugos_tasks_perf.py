"""BugOS Task Manager: the Performance details (the advanced view), like Windows 11.

On the left a column of small tiles (processor, memory, every disk, every network adapter, every graphics card we can
measure), each with a little graph; on the right the chosen one large: a 60-second graph, the numbers that change
(utilisation, speed, read and write) and the facts that do not (cores, model, type of disk ...).

The graphs are drawn with QPainter, antialiased, straight on the widget: Qt draws them at the screen's device pixel
ratio, so they stay sharp at 125 %, 150 % or 200 %. The thin grid lines are cosmetic one-device-pixel lines placed on
the pixel grid. The line between two measurements is a smooth curve that never overshoots (no dips below zero).

Everything comes from the measurement dictionary of bugos_tasks.Meter.meet (keys cores, disks, nets, gpus, memory).
"""

from __future__ import annotations

import collections
import math
import time

import bugos_tasks as bt
from bugos_tasks_ui import meter_kleur
from bugos_ui import K, Knop, Schuif, label, px, schaal_css, t
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

VENSTER_S = 60.0   # every graph shows the last 60 seconds


def per_second(n: float) -> str:
    """'1.2 MB/s', '512 bytes/s' (numbers, also when it is quiet: this is the advanced view)."""
    return bt.maat(max(n, 0.0)) + "/s"


def percent(n: float | None) -> str:
    return "–" if n is None else f"{n:.0f}%"


def nice_ceiling(waarde: float, minimum: float) -> float:
    """The next 'round' scale above a value: 1, 2 or 5 times a power of ten (at least minimum)."""
    waarde = max(waarde, minimum)
    macht = 10 ** math.floor(math.log10(waarde))
    for stap in (1, 2, 5, 10):
        if waarde <= stap * macht:
            return stap * macht
    return 10 * macht


def stijl() -> str:
    return schaal_css(f"""
QFrame#perftegel {{ background: transparent; border: 1px solid transparent; border-radius: 10px; }}
QFrame#perftegel:hover {{ background: {K['knop']}; }}
QFrame#perftegel[ring="true"] {{ border: 2px solid {K['accent']}; }}
QFrame#perftegel[gekozen="true"] {{ background: {K['vlak']}; border: 1px solid {K['rand']}; }}
QLabel#perftitel {{ font-size: 24px; font-weight: 600; letter-spacing: -0.3px; }}
QLabel#perfgetal {{ font-size: 20px; font-weight: 400; }}
QWidget#perfpaneel {{ background: transparent; }}
""")


# ================================================================ the graph ===

TILE_ORDER = ("cpu", "memory", "disk:", "net:", "gpu:")


def tile_rank(sleutel: str) -> int:
    """Where a tile goes in the list on the left (see TILE_ORDER)."""
    return next((i for i, begin in enumerate(TILE_ORDER) if sleutel.startswith(begin)), len(TILE_ORDER))


class DetailGraph(QWidget):
    """A graph of the last 60 seconds: one or two lines (the second dashed, like 'write' and 'send' in Windows), a
    soft fill under the first, and a grid of 10 x 4. maximum None: the scale follows the values (in round steps)."""

    schaal_veranderd = Signal(float)

    def __init__(self, kleur: str, maximum: float | None = 100.0, lijnen: int = 1, minimum_schaal: float = 1.0,
                 klein: bool = False):
        super().__init__()
        self.kleur = kleur                 # a name of a meter colour (meter_kleur) or a colour itself
        self.maximum = maximum
        self.minimum_schaal = minimum_schaal
        self.klein = klein                 # a tile's little graph: no grid, thinner line
        self.schaal = maximum or minimum_schaal
        self.reeksen: list[collections.deque] = [collections.deque() for _ in range(lijnen)]
        self.setMinimumHeight(px(36) if klein else px(140))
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
        dpr = self.devicePixelRatioF() or 1.0

        def pixel(v: float) -> float:
            """On the middle of a device pixel: a one-pixel line stays one sharp pixel at every scale."""
            return (math.floor(v * dpr) + 0.5) / dpr

        kleur = self.kleur_()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self.klein:
            vlak, rand = QColor(kleur), QColor(kleur)
            vlak.setAlphaF(0.05)
            rand.setAlphaF(0.75)
            p.fillRect(r, vlak)
            p.setPen(QPen(rand, 0))
            p.drawRect(QRectF(pixel(r.left()), pixel(r.top()), pixel(r.right()) - pixel(r.left()),
                              pixel(r.bottom()) - pixel(r.top())))
        else:
            vlak = QColor(kleur)
            vlak.setAlphaF(0.025)
            p.fillRect(r, vlak)
            rooster = QPen(QColor(K["rand"]), 0)   # width 0: a cosmetic line of exactly one device pixel
            p.setPen(rooster)
            for i in range(1, 10):
                x = pixel(r.left() + r.width() * i / 10)
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            for i in range(1, 4):
                y = pixel(r.top() + r.height() * i / 4)
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            rand = QPen(kleur, 0)
            p.setPen(rand)
            p.drawRect(QRectF(pixel(r.left()), pixel(r.top()), pixel(r.right()) - pixel(r.left()),
                              pixel(r.bottom()) - pixel(r.top())))
        p.setClipRect(r)
        nu = max((reeks[-1][0] for reeks in self.reeksen if reeks), default=time.monotonic())
        hoogste = self.maximum or self.schaal or 1.0
        for nummer, reeks in enumerate(self.reeksen):
            if len(reeks) < 2:
                continue
            punten = [QPointF(r.right() - (nu - moment) / VENSTER_S * r.width(),
                              r.bottom() - min(waarde / hoogste, 1.0) * r.height()) for moment, waarde in reeks]
            lijn = QPainterPath(punten[0])
            for a, b in zip(punten, punten[1:]):
                midden = (a.x() + b.x()) / 2   # control points at the same height: smooth, never past a value
                lijn.cubicTo(QPointF(midden, a.y()), QPointF(midden, b.y()), b)
            if nummer == 0:
                vlak = QPainterPath(lijn)
                vlak.lineTo(punten[-1].x(), r.bottom())
                vlak.lineTo(punten[0].x(), r.bottom())
                vlak.closeSubpath()
                verloop = QLinearGradient(0, r.top(), 0, r.bottom())
                boven, onder = QColor(kleur), QColor(kleur)
                boven.setAlphaF(0.30 if self.klein else 0.22)
                onder.setAlphaF(0.04)
                verloop.setColorAt(0, boven)
                verloop.setColorAt(1, onder)
                p.fillPath(vlak, verloop)
            pen = QPen(kleur, 1.4 if self.klein else 1.8)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            if nummer:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawPath(lijn)


class CompositionBar(QWidget):
    """The memory in parts, like Windows: in use, modified, standby (cache) and free, side by side."""

    DELEN = ("in_use", "modified", "standby", "free")

    def __init__(self):
        super().__init__()
        self.waarden = {d: 0 for d in self.DELEN}
        self.setFixedHeight(px(30))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def zet(self, samenstelling: dict) -> None:
        self.waarden = {d: max(int(samenstelling.get(d, 0)), 0) for d in self.DELEN}
        self.setToolTip("\n".join(f"{CompositionBar.naam(d)}: {bt.maat(self.waarden[d])}" for d in self.DELEN))
        self.update()

    @staticmethod
    def naam(deel: str) -> str:
        return {"in_use": t("In gebruik", "In use"), "modified": t("Gewijzigd", "Modified"),
                "standby": t("Stand-by (cache)", "Standby (cache)"), "free": t("Vrij", "Free")}[deel]

    @staticmethod
    def kleur(deel: str) -> QColor:
        basis = meter_kleur("geheugen")
        kleur = QColor(basis)
        kleur.setAlphaF({"in_use": 0.85, "modified": 0.55, "standby": 0.25, "free": 0.0}[deel])
        return kleur

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        totaal = sum(self.waarden.values()) or 1
        x = r.left()
        for deel in self.DELEN:
            breed = r.width() * self.waarden[deel] / totaal
            if breed > 0:
                p.fillRect(QRectF(x, r.top(), breed, r.height()), self.kleur(deel))
                x += breed
                if deel != self.DELEN[-1]:
                    p.setPen(QPen(meter_kleur("geheugen"), 0))
                    p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
        p.setPen(QPen(meter_kleur("geheugen"), 0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r)


# ================================================================ the tiles on the left ===

class PerfTile(QFrame):
    """One part in the left column: a little graph, the name and the number of now."""

    gekozen = Signal(str)

    def __init__(self, sleutel: str, naam: str, kleur: str, maximum: float | None = 100.0, lijnen: int = 1,
                 minimum_schaal: float = 1.0):
        super().__init__()
        self.sleutel = sleutel
        self.setObjectName("perftegel")
        self.setProperty("gekozen", "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(naam)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 10, 6)
        lay.setSpacing(10)
        self.grafiek = DetailGraph(kleur, maximum, lijnen, minimum_schaal, klein=True)
        self.grafiek.setFixedSize(px(64), px(42))
        self.grafiek.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.grafiek)
        tekst = QVBoxLayout()
        tekst.setSpacing(0)
        self.naam = label(naam, "kop3", wrap=False)
        self.waarde = label("–", "klein", wrap=False)
        for w in (self.naam, self.waarde):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            tekst.addWidget(w)
        lay.addLayout(tekst, 1)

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
        return QSize(px(210), px(58))


# ================================================================ the panels on the right ===

class Panel(QWidget):
    """The large view of one part: a title with the device name, graphs, numbers that change and fixed facts."""

    def __init__(self, titel: str):
        super().__init__()
        self.setObjectName("perfpaneel")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(4, 0, 4, 12)
        self.lay.setSpacing(8)
        kop = QHBoxLayout()
        self.titel = label(titel, "", wrap=False)
        self.titel.setObjectName("perftitel")
        kop.addWidget(self.titel)
        kop.addStretch(1)
        self.apparaat = label("", "kop3", wrap=False)
        self.apparaat.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        kop.addWidget(self.apparaat, 0, Qt.AlignmentFlag.AlignBottom)
        self.lay.addLayout(kop)
        self.getallen = QGridLayout()
        self.getallen.setHorizontalSpacing(px(28))
        self.getallen.setVerticalSpacing(px(8))
        self.feiten = QGridLayout()
        self.feiten.setHorizontalSpacing(px(16))
        self.feiten.setVerticalSpacing(px(3))
        self._getal: dict[str, object] = {}
        self._feit: dict[str, object] = {}

    def graaf(self, grafiek: DetailGraph, links: str, rechts: str, stretch: int = 1) -> tuple:
        """A graph with its labels: what it shows (top left), the scale (top right), '60 seconds' and '0' under it."""
        boven = QHBoxLayout()
        a = label(links, "klein", wrap=False)
        b = label(rechts, "klein", wrap=False)
        boven.addWidget(a)
        boven.addStretch(1)
        boven.addWidget(b)
        self.lay.addLayout(boven)
        self.lay.addWidget(grafiek, stretch)
        onder = QHBoxLayout()
        onder.addWidget(label(t("60 seconden", "60 seconds"), "klein", wrap=False))
        onder.addStretch(1)
        onder.addWidget(label("0", "klein", wrap=False))
        self.lay.addLayout(onder)
        return a, b

    def onderaan(self) -> None:
        """After the graphs: the numbers that change and the facts, side by side."""
        rij = QHBoxLayout()
        rij.setSpacing(px(36))
        rij.setContentsMargins(0, px(8), 0, 0)
        rij.addLayout(self.getallen)
        rij.addLayout(self.feiten)
        rij.addStretch(1)
        self.lay.addLayout(rij)

    def getal(self, sleutel: str, naam: str, waarde: str) -> None:
        """A number that changes (shown large), in a grid of two wide."""
        if sleutel not in self._getal:
            n = len(self._getal)
            vak = QVBoxLayout()
            vak.setSpacing(0)
            vak.addWidget(label(naam, "klein", wrap=False))
            w = label("", "", wrap=False)
            w.setObjectName("perfgetal")
            w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            vak.addWidget(w)
            self.getallen.addLayout(vak, n // 2, n % 2)
            self._getal[sleutel] = w
        w = self._getal[sleutel]
        if w.text() != waarde:
            w.setText(waarde)

    def feit(self, sleutel: str, naam: str, waarde: str) -> None:
        """A fact (small, name and value). Without a value it is left out."""
        if not waarde and sleutel not in self._feit:
            return
        if sleutel not in self._feit:
            n = len(self._feit)
            self.feiten.addWidget(label(naam, "klein", wrap=False), n, 0)
            w = label("", "klein", wrap=False)
            w.setProperty("sterk", True)
            w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.feiten.addWidget(w, n, 1)
            self._feit[sleutel] = w
        w = self._feit[sleutel]
        if w.text() != waarde:
            w.setText(waarde)


class CpuPanel(Panel):
    def __init__(self):
        super().__init__(t("Processor", "CPU"))
        wissel = QHBoxLayout()
        wissel.addStretch(1)
        wissel.addWidget(label(t("Elke logische processor apart", "Each logical processor"), "klein", wrap=False))
        self.per_kern = Schuif(False)
        self.per_kern.setAccessibleName(t("Elke logische processor apart", "Each logical processor"))
        self.per_kern.toggled.connect(self.wissel_kernen)
        wissel.addWidget(self.per_kern)
        self.lay.addLayout(wissel)
        self.grafiek = DetailGraph("processor", 100.0)
        self.graaf(self.grafiek, t("% gebruik", "% Utilization"), "100%")
        self.kernen_vak = QWidget()
        self.kernen_rooster = QGridLayout(self.kernen_vak)
        self.kernen_rooster.setContentsMargins(0, 0, 0, 0)
        self.kernen_rooster.setSpacing(px(4))
        self.kernen_vak.hide()
        self.lay.insertWidget(self.lay.indexOf(self.grafiek) + 1, self.kernen_vak, 1)
        self.kern_grafieken: list[DetailGraph] = []
        self.onderaan()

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
                g.setMinimumHeight(px(48))
                g.setToolTip(t(f"Logische processor {i}", f"Logical processor {i}"))
                self.kernen_rooster.addWidget(g, i // kolommen, i % kolommen)
                self.kern_grafieken.append(g)
        for g, w in zip(self.kern_grafieken, waarden):
            g.voeg_toe(w, moment=moment)


class MemoryPanel(Panel):
    def __init__(self):
        super().__init__(t("Geheugen", "Memory"))
        self.grafiek = DetailGraph("geheugen", 1.0)
        _a, self.schaal_label = self.graaf(self.grafiek, t("Geheugen in gebruik", "Memory usage"), "")
        self.lay.addWidget(label(t("Samenstelling van het geheugen", "Memory composition"), "klein", wrap=False))
        self.balk = CompositionBar()
        self.lay.addWidget(self.balk)
        legenda = QHBoxLayout()
        legenda.setSpacing(px(14))
        for deel in CompositionBar.DELEN:
            stip = QWidget()
            stip.setFixedSize(px(10), px(10))
            kleur = CompositionBar.kleur(deel)
            rand = meter_kleur("geheugen").name()
            stip.setStyleSheet(f"background: rgba({kleur.red()},{kleur.green()},{kleur.blue()},{kleur.alphaF():.2f});"
                               f" border: 1px solid {rand}; border-radius: 2px;")
            legenda.addWidget(stip)
            legenda.addWidget(label(CompositionBar.naam(deel), "klein", wrap=False))
        legenda.addStretch(1)
        self.lay.addLayout(legenda)
        self.onderaan()


class DiskPanel(Panel):
    def __init__(self, nummer: int, apparaat: bt.DiskDevice, systeem: bool):
        super().__init__(t(f"Schijf {nummer}", f"Disk {nummer}") + f" ({apparaat.name})")
        self.apparaat.setText(apparaat.model)
        self.bezig = DetailGraph("schijf", 100.0)
        self.graaf(self.bezig, t("Actieve tijd", "Active time"), "100%")
        self.snelheid = DetailGraph("schijf", None, lijnen=2, minimum_schaal=100e3)
        _a, self.schaal_label = self.graaf(self.snelheid, t("Overdrachtssnelheid (lezen — schrijven - -)",
                                                            "Transfer rate (read — write - -)"), "")
        self.snelheid.schaal_veranderd.connect(lambda s: self.schaal_label.setText(per_second(s)))
        self.schaal_label.setText(per_second(self.snelheid.schaal))
        self.onderaan()
        soort = {"nvme": "SSD (NVMe)", "ssd": "SSD", "hdd": t("Harde schijf (HDD)", "Hard disk (HDD)"), "usb": "USB",
                 "mmc": "eMMC"}.get(apparaat.kind, "")
        self.feit("capaciteit", t("Capaciteit", "Capacity"), bt.maat(apparaat.size) if apparaat.size else "")
        self.feit("soort", t("Soort", "Type"), soort)
        self.feit("model", t("Model", "Model"), apparaat.model)
        self.feit("systeem", t("Systeemschijf", "System disk"), t("Ja", "Yes") if systeem else t("Nee", "No"))


class NetPanel(Panel):
    def __init__(self, naam: str, wifi: bool):
        super().__init__(t("Wifi", "Wi-Fi") if wifi else "Ethernet")
        self.apparaat.setText(naam)
        self.grafiek = DetailGraph("internet", None, lijnen=2, minimum_schaal=100e3)
        _a, self.schaal_label = self.graaf(self.grafiek, t("Doorvoer (ontvangen — verzenden - -)",
                                                           "Throughput (receive — send - -)"), "")
        self.grafiek.schaal_veranderd.connect(lambda s: self.schaal_label.setText(per_second(s)))
        self.schaal_label.setText(per_second(self.grafiek.schaal))
        self.onderaan()
        self.feit("adapter", t("Adapter", "Adapter name"), naam)
        self.feit("soort", t("Verbinding", "Connection type"), t("Wifi", "Wi-Fi") if wifi else "Ethernet")


class GpuPanel(Panel):
    def __init__(self, nummer: int, naam: str):
        super().__init__(t(f"Videokaart {nummer}", f"GPU {nummer}"))
        self.apparaat.setText(naam)
        self.grafiek = DetailGraph("videokaart", 100.0)
        self.graaf(self.grafiek, t("% gebruik", "% Utilization"), "100%")
        self.geheugen = DetailGraph("videokaart", 1.0)
        _a, self.schaal_label = self.graaf(self.geheugen, t("Eigen videogeheugen", "Dedicated GPU memory"), "")
        self.onderaan()


# ================================================================ the whole view ===

class PerformanceView(QWidget):
    """The Performance details: the column of tiles on the left, the chosen panel on the right."""

    def __init__(self):
        super().__init__()
        self.setObjectName("pagina")
        self.setStyleSheet(stijl())
        hoofd = QVBoxLayout(self)
        hoofd.setContentsMargins(px(20), px(10), px(20), px(14))
        hoofd.setSpacing(px(8))
        # Back to the simple cards (only shown in the simple view; the window decides).
        self.terug = Knop(t("Terug naar het overzicht", "Back to the overview"), "stil", "lijn:terug")
        hoofd.addWidget(self.terug, 0, Qt.AlignmentFlag.AlignLeft)
        rij = QHBoxLayout()
        rij.setSpacing(px(16))
        hoofd.addLayout(rij, 1)
        self.links = QWidget()
        self.links.setObjectName("pagina")
        self.tegels_lay = QVBoxLayout(self.links)
        self.tegels_lay.setContentsMargins(0, 0, 0, 0)
        self.tegels_lay.setSpacing(px(2))
        self.tegels_lay.addStretch(1)
        links_rol = QScrollArea()
        links_rol.setWidget(self.links)
        links_rol.setWidgetResizable(True)
        links_rol.setFrameShape(QFrame.Shape.NoFrame)
        links_rol.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        links_rol.setFixedWidth(px(224))
        rij.addWidget(links_rol)
        self.stapel = QStackedWidget()
        rechts_rol = QScrollArea()
        rechts_rol.setWidget(self.stapel)
        rechts_rol.setWidgetResizable(True)
        rechts_rol.setFrameShape(QFrame.Shape.NoFrame)
        rij.addWidget(rechts_rol, 1)
        self.tegels: dict[str, PerfTile] = {}
        self.panelen: dict[str, Panel] = {}
        self.gekozen = ""
        self.hw = None   # bugos_hardware.Hardware (set by the window)
        self.systeem_schijf = ""
        self.cpu = CpuPanel()
        self.voeg_toe("cpu", t("Processor", "CPU"), "processor", self.cpu)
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
            self.geheugen.schaal_label.setText(bt.maat(totaal))
        self.geheugen.grafiek.voeg_toe(gebruikt, moment=nu)
        self.tegels["memory"].grafiek.voeg_toe(gebruikt, moment=nu)
        deel = gebruikt / totaal * 100 if totaal else 0
        self.tegels["memory"].waarde.setText(f"{bt.maat(gebruikt)} / {bt.maat(totaal)} ({deel:.0f}%)")
        self.geheugen.apparaat.setText(bt.maat(totaal) if totaal else "")
        if g:
            self.geheugen.balk.zet(g)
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
                tegel = self.voeg_toe(sleutel, t(f"Videokaart {nummer}", f"GPU {nummer}"), "videokaart", paneel)
                tegel.setToolTip(naam)
            paneel, tegel = self.panelen[sleutel], self.tegels[sleutel]
            paneel.grafiek.voeg_toe(g.busy or 0.0, moment=nu)
            tegel.grafiek.voeg_toe(g.busy or 0.0, moment=nu)
            if g.vram_total:
                paneel.geheugen.maximum = float(g.vram_total)
                paneel.schaal_label.setText(bt.maat(g.vram_total))
            paneel.geheugen.voeg_toe(g.vram_used, moment=nu)
            tegel.waarde.setText(percent(g.busy))
            paneel.getal("gebruik", t("Gebruik", "Utilization"), percent(g.busy))
            paneel.getal("geheugen", t("Eigen videogeheugen", "Dedicated GPU memory"),
                         f"{bt.maat(g.vram_used)} / {bt.maat(g.vram_total)}" if g.vram_total else "–")
            paneel.feit("stuur", t("Stuurprogramma", "Driver"), stuur)
            paneel.feit("slot", t("PCI-plek", "PCI location"), g.slot)
