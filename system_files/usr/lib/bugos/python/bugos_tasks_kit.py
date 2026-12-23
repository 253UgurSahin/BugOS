"""The Task Manager design kit: the parts of the Overview page (step 9 design), shared by every page.

The owner liked the Overview, so its parts are the standard for every other page of Task Manager, in the simple and
the advanced view:

- one page frame: tm_page() gives every page the same width (1400) and margins (28, 12, 28, 24);
- cards: TmCard (the surface colour, a 1 px edge, 16 px corners), with StatCard (a ring or not, a name over one
  number, an optional small line) and HeroCard (a sentence or a title on the left, a big thin number on the right and
  a smooth line along the bottom);
- SectionHeader: 'Open programs  5 programs ........ Show background', with an optional line of explanation;
- MetricRow: a row like an open program on the Overview (a 28 px icon tile, the name in semibold with a small line
  under it, thin bars in the meter colours, a switch or buttons on the right); a chosen row becomes a card;
- ListToolbar: search on the left, filters, and the buttons on the right;
- TmTable and TableDelegate: the tables (Processes, Details, App history, Services) look like the Overview list: rows
  on the page background, the chosen row a card, an icon tile and two lines in the first column, and a thin bar in
  the meter colour next to the processor, memory and disk numbers (instead of an amber heat map);
- one painter for every graph (draw_graph): a smooth line with a soft fill, at most three quiet grid lines, a
  second series as a lighter dashed line;
- meter_kleur: one colour per meter (processor red, memory purple, storage and disk blue, internet green, graphics
  card amber).

Every size in the style sheet goes through schaal_css or px(), so it all grows with 'Large letters'.
"""

from __future__ import annotations

import collections
import re

import bugos_ui  # DONKER via the module: maak_app sets it when the app starts
from bugos_ui import K, Kaart, Knop, Pagina, Plooi, Zoekveld, label, platte_tip, px, schaal_css
from PySide6.QtCore import QEvent, QModelIndex, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QSizePolicy, QStyle, QStyledItemDelegate, QTreeView, QVBoxLayout,
    QWidget,
)

# Every page: as wide as the Overview, with the same margins (so the content edge never jumps between pages).
PAGE_WIDTH = 1400
PAGE_MARGINS = (28, 12, 28, 24)
GESCHIEDENIS = 60      # how many measurements the small graphs show (2 minutes)

# Roles the tables share (TableDelegate reads them).
FRACTION_ROLE = int(Qt.ItemDataRole.UserRole) + 3     # 0..1: how full the bar in a meter cell is
GROUP_HEADER_ROLE = int(Qt.ItemDataRole.UserRole) + 5      # set on a group row (drawn as a section header)
SUB_ROLE = int(Qt.ItemDataRole.UserRole) + 7      # the small second line under a name
DOT_ROLE = int(Qt.ItemDataRole.UserRole) + 8     # a state dot before the text: 'goed', 'uit', 'fout', 'let_op'

# The right padding of a table header: room for the sort arrow, so it never runs into the next column. Numbers in
# the cells end at the same place, under their heading.
HEADER_RIGHT_PAD = 18

TOTAAL = {"geheugen": 0}   # the memory of the whole computer (set by every measurement; for the memory bars)
# A disk bar is full at this many bytes per second (reading and writing together).
DISK_FULL = 20e6
# In the fit_order of a table: from here on the columns make do with their tight_widths.
TIGHT = -1


def meter_fraction(meter: str, value: float) -> float:
    """How full the bar of a meter is (0..1), the same on every page: the processor out of 100 %, memory out of the
    whole computer's memory, the disk out of DISK_FULL. A program's processor bar on the Overview, on Processes, on
    Details and on Users is the same length for the same number."""
    if meter == "processor":
        fraction = value / 100.0
    elif meter == "geheugen":
        fraction = value / (TOTAAL["geheugen"] or (16 << 30))
    elif meter == "schijf":
        fraction = value / DISK_FULL
    else:
        fraction = 0.0
    return min(max(fraction, 0.0), 1.0)


def meter_kleur(naam: str) -> QColor:
    """The colour of a meter (step 9 design): processor red, memory purple, storage blue, internet green,
    graphics card amber. A little deeper on light, so the thin rings and bars stay visible."""
    donker = bugos_ui.DONKER
    kleuren = {"processor": K["accent_gekozen"] if donker else K["accent"],
               "geheugen": "#8E86F0" if donker else "#6E63E6",
               "opslag": "#57B6E0" if donker else "#2C8FC4",
               "internet": "#3FD17F" if donker else "#14995A",
               "videokaart": "#F2B544" if donker else "#C98A12",
               "schijf": "#57B6E0" if donker else "#2C8FC4"}
    return QColor(kleuren.get(naam, K["tekst2"]))


def stijl() -> str:
    """The style sheet of the kit (the window sets it, together with the rest of bugos_tasks_ui.stijl)."""
    rij = px(44)
    return schaal_css(f"""
QFrame#held, QFrame#ringkaart, QFrame#tmkaart {{ background: {K['vlak']}; border: 1px solid {K['rand']};
  border-radius: 16px; }}
QFrame#tmkaart[klikbaar="true"]:hover {{ border: 1px solid {K['rand_sterk']}; }}
QFrame#tmkaart[ring="true"] {{ border: 2px solid {K['accent']}; }}
QFrame#tegel {{ background: transparent; border: 1px solid transparent; border-radius: 16px; }}
QFrame#tegel:hover {{ background: {K['knop']}; }}
QFrame#tegel[gekozen="true"], QFrame#tegel[gekozen="true"]:hover {{ background: {K['vlak']};
  border: 1px solid {K['rand']}; }}
QFrame#tegel[ring="true"] {{ border: 2px solid {K['accent']}; }}
QFrame#taakrij {{ background: transparent; border: 1px solid transparent; border-radius: 12px; }}
QFrame#taakrij[klikbaar="true"]:hover {{ background: {K['knop']}; }}
QFrame#taakrij[ring="true"] {{ border: 2px solid {K['accent']}; }}
QFrame#taakrij[gekozen="true"], QFrame#taakrij[gekozen="true"]:hover {{ background: {K['vlak']};
  border: 1px solid {K['rand']}; }}
QLabel#taakicoon {{ background: {K['knop']}; border-radius: 7px; }}
QLabel#avatar {{ background: {K['knop']}; border-radius: {px(14)}px; color: {K['tekst']}; font-size: 13px;
  font-weight: 600; }}
QLabel#taaknaam {{ font-size: 13px; font-weight: 600; }}
QLabel#taakgetal {{ font-size: 13px; }}
QLabel#statusgroot, QLabel#herotitel {{ font-size: 20px; font-weight: 600; letter-spacing: -0.2px;
  color: {K['tekst']}; }}
QLabel#heldgetal {{ font-size: 32px; font-weight: 300; letter-spacing: -1px; }}
QLabel#heldteken {{ font-size: 15px; color: {K['tekst2']}; padding-bottom: 5px; }}
QLabel#ringwaarde {{ font-size: 15px; font-weight: 600; }}
QLabel#stip {{ border-radius: 6px; min-width: 12px; max-width: 12px; min-height: 12px; max-height: 12px; }}
QLabel#stip[soort="goed"] {{ background: {K['goed']}; }}
QLabel#stip[soort="let_op"], QLabel#stip[soort="druk"] {{ background: {K['let_op']}; }}
QLabel#stip[soort="fout"] {{ background: {K['fout']}; }}
QLabel#stip[soort="uit"] {{ background: {K['tekst3']}; }}
QLabel[sterk="true"] {{ color: {K['tekst']}; }}
QTreeView#processen {{ background: transparent; border: 2px solid transparent; border-radius: 12px; padding: 0;
  font-size: 13px; selection-background-color: transparent; selection-color: {K['tekst']}; outline: 0;
  show-decoration-selected: 1; }}
QTreeView#processen[ring="true"] {{ border: 2px solid {K['accent']}; }}
QTreeView#processen::item {{ height: {rij}px; padding: 0; border: none; background: transparent; }}
QTreeView#processen::item:hover, QTreeView#processen::item:selected {{ background: transparent;
  color: {K['tekst']}; }}
QTreeView#processen::branch, QTreeView#processen::branch:selected, QTreeView#processen::branch:hover {{
  background: transparent; }}
QTreeView#processen[dicht="true"]::item {{ height: {px(38)}px; }}
QTreeView#processen QHeaderView {{ background: transparent; border: none; }}
QTreeView#processen QHeaderView::section {{ background: transparent; color: {K['tekst2']}; border: none;
  border-bottom: 1px solid {K['rand']}; padding: 6px {HEADER_RIGHT_PAD}px 8px 8px; font-size: 12px; font-weight: 600; }}
QTreeView#processen QHeaderView::section:hover {{ color: {K['tekst']}; }}
QTreeView#processen QAbstractScrollArea::corner, QTreeView#processen::corner {{ background: transparent;
  border: none; }}
QTreeView#processen QHeaderView::down-arrow, QTreeView#processen QHeaderView::up-arrow {{ image: none; width: 0;
  height: 0; }}
""")


def tm_page(titel: str = "", aantal: str = "", sub: str = "", actie: QWidget | None = None) -> Pagina:
    """A page in the frame of the Overview: 1400 wide, margins 28/12/28/24. With a title it opens with a
    SectionHeader (title, count, optional explanation and one quiet action), never with a loose grey sentence.
    The header is at page.kop."""
    p = Pagina(breedte=PAGE_WIDTH)
    p.lay.setContentsMargins(*PAGE_MARGINS)
    p.kop = None
    if titel:
        p.kop = SectionHeader(titel, aantal, actie=actie, sub=sub, boven=4)
        p.lay.insertWidget(0, p.kop)
    return p


def whole_percent(p: float) -> str:
    """The whole computer's processor (or a disk's active time, a graphics card), the same on every page: '8%'.
    A single program's share uses procent_tekst instead ('0.7%'), which keeps a decimal under 10 %."""
    return f"{p:.0f}%"


def split_number(tekst: str) -> tuple[str, str]:
    """'23%' -> ('23', '%'), '5.4 GB' -> ('5.4', 'GB'), '↓ 1.7 MB/s' -> ('↓ 1.7', 'MB/s'): the number for the big
    thin figure, the unit small next to it."""
    m = re.match(r"^(.*?\d[\d.,:]*)\s*([^\d\s].*)?$", tekst.strip())
    if not m:
        return tekst, ""
    return m.group(1), (m.group(2) or "").strip()


def tabular_figures(f: QFont) -> QFont:
    """Numbers that line up (tabular figures), where the font has them."""
    try:
        f.setFeature(QFont.Tag("tnum"), 1)
    except (AttributeError, TypeError, ValueError):
        pass
    return f


# ================================================================ the graph ===

def draw_graph(p: QPainter, r: QRectF, reeksen: list[list[tuple[float, float]]], kleur: QColor,
               rooster: int = 0, dik: float = 2.0) -> None:
    """The one way Task Manager draws a graph (the Overview's line): a smooth curve that never overshoots, a soft
    fill under the first series (0.30 to nothing), at most 'rooster' quiet grid lines in the edge colour, and a second
    series (write, send) as a lighter dashed line in the same colour. reeksen: per series its points (x, y) in r."""
    if rooster:
        dpr = p.device().devicePixelRatioF() if p.device() is not None else 1.0
        p.setPen(QPen(QColor(K["rand"]), 0))
        for i in range(1, rooster + 1):
            y = (int((r.top() + r.height() * i / (rooster + 1)) * dpr) + 0.5) / dpr
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
    for nummer, punten in enumerate(reeksen):
        if len(punten) < 2:
            continue
        lijn = QPainterPath(QPointF(*punten[0]))
        for (x0, y0), (x1, y1) in zip(punten, punten[1:]):
            midden = (x0 + x1) / 2   # control points at the same height: smooth, never past a value
            lijn.cubicTo(QPointF(midden, y0), QPointF(midden, y1), QPointF(x1, y1))
        if nummer == 0:
            vlak = QPainterPath(lijn)
            vlak.lineTo(punten[-1][0], r.bottom())
            vlak.lineTo(punten[0][0], r.bottom())
            vlak.closeSubpath()
            verloop = QLinearGradient(0, r.top(), 0, r.bottom())
            boven, onder = QColor(kleur), QColor(kleur)
            boven.setAlphaF(0.30)
            onder.setAlphaF(0.0)
            verloop.setColorAt(0, boven)
            verloop.setColorAt(1, onder)
            p.fillPath(vlak, verloop)
        pen_kleur = QColor(kleur)
        if nummer:
            pen_kleur.setAlphaF(0.7)
        pen = QPen(pen_kleur, dik if not nummer else max(dik - 0.4, 1.2))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        if nummer:
            pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawPath(lijn)


def clip_corners(p: QPainter, w: QWidget, hoek: int) -> None:
    """A graph along the bottom of a card: clip it to the card's round bottom corners."""
    if hoek:
        vorm = QPainterPath()
        vorm.addRoundedRect(QRectF(w.rect()).adjusted(1, -hoek, -1, -1), hoek, hoek)
        p.setClipPath(vorm)


class Grafiek(QWidget):
    """A calm line with a soft tint under it: how it went the last two minutes (one point per measurement)."""

    def __init__(self, maximum: float | None = 100.0, kleur: str = "tekst2", rooster: bool = True):
        super().__init__()
        self.maximum = maximum  # None = follows the values (disk and internet)
        self.kleur, self.rooster = kleur, rooster   # kleur: a meter name, a name in K, or a fixed colour
        self.hoek = 0   # > 0: the bottom corners are round (the line runs along the bottom of a card)
        self.onder = 0  # room under the line (a small line in a card: never on the card's bottom edge)
        self.waarden: collections.deque[float] = collections.deque(maxlen=GESCHIEDENIS)
        self.setMinimumHeight(84)

    def voeg_toe(self, waarde: float) -> None:
        self.waarden.append(max(0.0, waarde))
        if self.isVisible():
            self.update()

    def kleur_(self) -> QColor:
        if self.kleur in ("processor", "geheugen", "opslag", "internet", "videokaart", "schijf"):
            return meter_kleur(self.kleur)
        return QColor(K.get(self.kleur, self.kleur))

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip_corners(p, self, self.hoek)
        r = QRectF(self.rect()).adjusted(0, 8, 0, -self.onder)
        if len(self.waarden) < 2:
            if self.rooster:
                draw_graph(p, r, [], self.kleur_(), rooster=3)
            return
        hoogste = self.maximum or max(max(self.waarden) * 1.25, 1.0)
        stap = r.width() / (GESCHIEDENIS - 1)
        start = r.right() - stap * (len(self.waarden) - 1)
        punten = [(start + i * stap, r.bottom() - min(w / hoogste, 1.0) * r.height())
                  for i, w in enumerate(self.waarden)]
        draw_graph(p, r, [punten], self.kleur_(), rooster=3 if self.rooster else 0)


# ================================================================ meters ===

class Ring(QWidget):
    """A thin ring that fills up: how full the memory is, how busy the internet."""

    def __init__(self, soort: str, maat: int = 40):
        super().__init__()
        self.soort, self.deel = soort, 0.0
        self.setFixedSize(px(maat), px(maat))

    def zet(self, deel: float) -> None:
        deel = min(max(deel, 0.0), 1.0)
        if abs(deel - self.deel) > 0.001:
            self.deel = deel
            self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dik = px(4)
        r = QRectF(self.rect()).adjusted(dik / 2 + 1, dik / 2 + 1, -dik / 2 - 1, -dik / 2 - 1)
        p.setPen(QPen(QColor(K["rand"]), dik, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawEllipse(r)
        if self.deel > 0.005:
            p.setPen(QPen(meter_kleur(self.soort), dik, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(r, 90 * 16, -round(self.deel * 360 * 16))


def draw_bar(p: QPainter, r: QRectF, deel: float, kleur: QColor, k: dict[str, str] = K) -> None:
    """A thin pill: the track in the control colour, the fill in the meter colour (at least a dot). k: the colours of its row."""
    hoek = r.height() / 2
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(k["knop"]))
    p.drawRoundedRect(r, hoek, hoek)
    if deel > 0:
        vol = QRectF(r.left(), r.top(), max(r.height(), r.width() * min(deel, 1.0)), r.height())
        p.setBrush(kleur)
        p.drawRoundedRect(vol, hoek, hoek)


class Balkje(QWidget):
    """A thin bar instead of a bare number: how much of the computer a program uses."""

    def __init__(self, soort: str):
        super().__init__()
        self.soort, self.deel = soort, 0.0
        self.setFixedHeight(px(6))
        self.setMinimumWidth(px(40))   # narrow enough for the advanced view with large letters
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def zet(self, deel: float) -> None:
        deel = min(max(deel, 0.0), 1.0)
        if abs(deel - self.deel) > 0.001:
            self.deel = deel
            self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_bar(p, QRectF(self.rect()), self.deel, meter_kleur(self.soort))


class Stip(QLabel):
    """The round dot of the Overview's sentence, as a small state sign ('Running' green, 'Stopped' grey)."""

    def __init__(self, soort: str = "goed"):
        super().__init__()
        self.setObjectName("stip")
        self.zet(soort)

    def zet(self, soort: str) -> None:
        if self.property("soort") != soort:
            self.setProperty("soort", soort)
            self.style().unpolish(self)
            self.style().polish(self)


# ================================================================ cards ===

class TmCard(Kaart):
    """A card like the ones on the Overview: the surface colour, a 1 px edge and 16 px corners."""

    def __init__(self, marge: int = 20, ruimte: int = 12, richting: str = "v"):
        super().__init__(marge=marge, ruimte=ruimte, richting=richting)
        self.setObjectName("tmkaart")


class StatCard(TmCard):
    """A small card with one number (the four rings on the Overview): a ring (or not), a name over the value, and
    optionally a small line of the last two minutes along the bottom."""

    def __init__(self, soort: str, naam: str, ring: bool = True, lijn: bool = False, maximum: float | None = 100.0):
        super().__init__(marge=0, ruimte=0)
        self.soort = soort
        boven = QHBoxLayout()
        boven.setContentsMargins(16, 16, 16, 6 if lijn else 16)
        boven.setSpacing(12)
        self.ring = Ring(soort) if ring else None
        if self.ring is not None:
            boven.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignVCenter)
        tekst = QVBoxLayout()
        tekst.setSpacing(1)
        self.naam = label(naam, "klein", wrap=False)
        self.waarde = label("–", "", wrap=False)
        self.waarde.setObjectName("ringwaarde")
        self.waarde.setFont(tabular_figures(self.waarde.font()))
        tekst.addWidget(self.naam)
        tekst.addWidget(self.waarde)
        boven.addLayout(tekst, 1)
        self.lay.addLayout(boven)
        self.grafiek = None
        if lijn:
            self.grafiek = Grafiek(maximum, soort, rooster=False)
            self.grafiek.hoek = 15
            self.grafiek.onder = px(7)
            self.grafiek.setFixedHeight(px(38))
            self.grafiek.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.lay.addWidget(self.grafiek)

    def zet(self, waarde: str, deel: float | None = None, naam: str | None = None) -> None:
        if self.waarde.text() != waarde:
            self.waarde.setText(waarde)
        if self.ring is not None and deel is not None:
            self.ring.zet(deel)
        if naam is not None and self.naam.text() != naam:
            self.naam.setText(naam)


class HeroCard(TmCard):
    """The big card of the Overview: on the left a sentence or a title (with a line under it), on the right one big
    thin number with its unit and a word under it, and a smooth line along the whole bottom of the card.

    kop: a widget for the left (the Overview's Status); otherwise titel and sub. grafiek: any graph widget with a
    'hoek' (Grafiek, or the time-based graph of the Performance details)."""

    def __init__(self, kop: QWidget | None = None, titel: str = "", sub: str = "", eenheid: str = "",
                 onderschrift: str = "", grafiek: QWidget | None = None, hoogte: int = 96):
        super().__init__(marge=0, ruimte=0)
        boven = QHBoxLayout()
        boven.setContentsMargins(20, 18, 20, 0)
        boven.setSpacing(14)
        self.titel = self.sub = None
        if kop is None:
            kop = QWidget()
            kolom = QVBoxLayout(kop)
            kolom.setContentsMargins(0, 0, 0, 0)
            kolom.setSpacing(2)
            self.titel = label(titel, "", wrap=False)
            self.titel.setObjectName("herotitel")
            self.sub = label(sub, "sub")
            self.sub.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            kolom.addWidget(self.titel)
            kolom.addWidget(self.sub)
            self.sub.setVisible(bool(sub))
        boven.addWidget(kop, 1, Qt.AlignmentFlag.AlignTop)
        getal = QVBoxLayout()
        getal.setSpacing(0)
        cijfers = QHBoxLayout()
        cijfers.setSpacing(px(3))
        cijfers.addStretch(1)
        self.getal = label("–", "", wrap=False)
        self.getal.setObjectName("heldgetal")
        self.getal.setFont(tabular_figures(self.getal.font()))
        self.teken = label(eenheid, "", wrap=False)
        self.teken.setObjectName("heldteken")
        cijfers.addWidget(self.getal, 0, Qt.AlignmentFlag.AlignBottom)
        cijfers.addWidget(self.teken, 0, Qt.AlignmentFlag.AlignBottom)
        # It may wrap (large letters in a narrow window): 'read · 1.2 MB/s written' then takes two lines.
        self.onderschrift = label(onderschrift, "klein", wrap=True)
        self.onderschrift.setAlignment(Qt.AlignmentFlag.AlignRight)
        getal.addLayout(cijfers)
        getal.addWidget(self.onderschrift)
        boven.addLayout(getal)
        self.lay.addLayout(boven)
        # Between the top and the line: a legend, a switch, the per-core graphs ... (the Performance details).
        self.midden = QVBoxLayout()
        self.midden.setContentsMargins(20, 0, 20, 0)   # empty on the Overview: no extra height there
        self.midden.setSpacing(8)
        self.lay.addLayout(self.midden)
        self.grafiek = grafiek
        if grafiek is not None:
            grafiek.hoek = 15
            grafiek.setMinimumHeight(px(hoogte))
            self.lay.addWidget(grafiek, 1)

    def zet_getal(self, tekst: str, onderschrift: str | None = None) -> None:
        """A value like '23%' or '5.4 GB': the number big and thin, the unit small next to it."""
        getal, eenheid = split_number(tekst)
        if self.getal.text() != getal:
            self.getal.setText(getal)
        if self.teken.text() != eenheid:
            self.teken.setText(eenheid)
        if onderschrift is not None and self.onderschrift.text() != onderschrift:
            self.onderschrift.setText(onderschrift)


class FactList(QWidget):
    """The facts of a part ('Cores 10', 'Base speed 1.30 GHz'): small grey names, the values in the text colour,
    selectable. zet() only changes text when the names stay the same (it runs on every measurement); a new set of
    names builds the grid again and says so (True), so the page can lay out again."""

    def __init__(self, kolommen: int = 1):
        super().__init__()
        self.kolommen = kolommen
        self.rooster = QGridLayout(self)
        self.rooster.setContentsMargins(0, 0, 0, 0)
        self.rooster.setHorizontalSpacing(16)
        self.rooster.setVerticalSpacing(4)
        self.regels: dict[str, QLabel] = {}

    def zet(self, regels: list[tuple[str, str]]) -> bool:
        regels = [(n, w) for n, w in regels if w]
        nieuw = list(self.regels) != [n for n, _ in regels]
        if nieuw:
            while self.rooster.count():
                w = self.rooster.takeAt(0).widget()
                if w is not None:
                    w.deleteLater()
            self.regels = {}
            per = max(1, -(-len(regels) // self.kolommen))
            for i, (naam, _w) in enumerate(regels):
                rij, kolom = i % per, (i // per) * 2
                self.rooster.addWidget(label(naam, "klein", wrap=False), rij, kolom, Qt.AlignmentFlag.AlignTop)
                rechts = label("", "klein")
                rechts.setProperty("sterk", True)
                rechts.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                self.rooster.addWidget(rechts, rij, kolom + 1)
                self.regels[naam] = rechts
            for k in range(self.kolommen):
                self.rooster.setColumnStretch(k * 2 + 1, 1)
            self.setVisible(bool(regels))
        for naam, waarde in regels:
            if self.regels[naam].text() != waarde:
                self.regels[naam].setText(waarde)
        return nieuw


# ================================================================ headers and bars ===

class SectionHeader(QWidget):
    """'Open programs  5 programs ........ Show background (4)': a heading (14 px semibold), a small count, and one
    quiet action on the right; optionally a line of explanation under it (instead of a loose grey sentence). No room
    for all three (large letters in a narrow window): the count goes."""

    def __init__(self, titel: str, aantal: str = "", actie: QWidget | None = None, sub: str = "", boven: int = 10):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        rij = QHBoxLayout()
        rij.setContentsMargins(2, boven, 2, 0)
        rij.setSpacing(10)
        self.titel = label(titel, "kop3", wrap=False)
        self.aantal = label(aantal, "klein", wrap=False)
        rij.addWidget(self.titel)
        rij.addWidget(self.aantal)
        rij.addStretch(1)
        self.rechts = rij
        self.actie = actie
        if actie is not None:
            rij.addWidget(actie)
        lay.addLayout(rij)
        self.sub = label(sub, "sub")
        self.sub.setContentsMargins(2, 0, 2, 0)
        lay.addWidget(self.sub)
        self.sub.setVisible(bool(sub))

    def zet_aantal(self, tekst: str) -> None:
        if self.aantal.text() != tekst:
            self.aantal.setText(tekst)
            self.fit()

    def _count_width(self) -> int:
        return self.aantal.sizeHint().width() + self.rechts.spacing()

    def _line_width(self) -> int:
        """What the heading and the action need, without the count."""
        return self.rechts.minimumSize().width() - (0 if self.aantal.isHidden() else self._count_width())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        sub = 0 if self.sub.isHidden() else self.sub.minimumSizeHint().width()
        return QSize(max(self._line_width(), sub), super().minimumSizeHint().height())

    def fit(self) -> None:
        if self.width() > 1:
            self.aantal.setVisible(self._line_width() + self._count_width() <= self.width())

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.fit()


class ListToolbar(QWidget):
    """Above a list: search on the left (8 px field, at most 320 px), then filters, and the buttons on the right,
    all in the same quiet outlined style (one treatment for every action).

    When that does not fit on one line (longer Dutch words, large letters, a narrow window), the buttons go on a line
    of their own, on the right, instead of squeezing the search field to 'Sea…' and making the page slide sideways.
    Narrower still, the filters go under the search field and the buttons take more lines. Wide enough again, they
    come back up."""

    SEARCH_MIN = 200   # the narrowest the search field may get before the buttons go to the next line
    GAP = 12

    def __init__(self, hint: str, tip: str = "", naam: str = "", filters: list[QWidget] | None = None):
        super().__init__()
        buiten = QVBoxLayout(self)
        buiten.setContentsMargins(0, 0, 0, 0)
        buiten.setSpacing(px(8))
        self.zoek = Zoekveld(hint)
        if tip:
            self.zoek.setToolTip(platte_tip(tip))
        self.zoek.setAccessibleName(naam or tip or hint)
        self.zoek.setMaximumWidth(px(320))
        self.filters = list(filters or [])
        self.knoppen: list[Knop] = []
        self.rows: list[QHBoxLayout] = []           # each: what is on the left, a stretch, the buttons
        self.lines: list[list[QWidget]] = []        # what is on each line now
        self._place([[self.zoek, *self.filters]])

    @property
    def two_lines(self) -> bool:
        return len(self.lines) > 1

    def knop(self, tekst: str, icoon: str = "") -> Knop:
        k = Knop(tekst, "rand", f"lijn:{icoon}" if icoon else None)
        self.knoppen.append(k)
        self._place([*self.lines[:-1], [*self.lines[-1], k]])
        return k

    def _row(self, i: int) -> QHBoxLayout:
        while len(self.rows) <= i:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(self.GAP)
            row.addStretch(0)
            self.layout().addLayout(row)
            self.rows.append(row)
        return self.rows[i]

    def _place(self, lines: list[list[QWidget]]) -> None:
        if lines == self.lines:
            return
        for row, line in zip(self.rows, self.lines):
            for w in line:
                row.removeWidget(w)
        self.lines = lines
        for i, line in enumerate(lines):
            row, left = self._row(i), 0
            for w in line:
                if w in self.knoppen:
                    row.addWidget(w)
                else:
                    row.insertWidget(left, w, 1 if w is self.zoek else 0)
                    left += 1
        self.updateGeometry()

    def _width(self, parts: list[QWidget]) -> int:
        """The least width of these parts next to each other."""
        return sum(max(w.minimumSizeHint().width(), px(self.SEARCH_MIN)) if w is self.zoek else w.sizeHint().width()
                   for w in parts) + self.GAP * max(len(parts) - 1, 0)

    @staticmethod
    def _shown(parts: list[QWidget]) -> list[QWidget]:
        return [w for w in parts if not Plooi.verstopt(w)]

    def one_line_width(self) -> int:
        return self._width([self.zoek, *self._shown(self.filters), *self._shown(self.knoppen)])

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        filters = self._shown(self.filters)
        return QSize(max(self.zoek.minimumSizeHint().width(), self._width(filters),
                         *(self._width([k]) for k in self._shown(self.knoppen))), super().minimumSizeHint().height())

    def _share(self, width: int) -> list[list[QWidget]]:
        """The parts over as few lines as they need in this width."""
        filters, buttons = self._shown(self.filters), self._shown(self.knoppen)
        top = [self.zoek, *filters]
        if self._width(top + buttons) <= width:
            return [top + buttons]
        above = [top] if self._width(top) <= width else [[self.zoek], filters]
        for lines in range(1, len(buttons) + 1):
            each = -(-len(buttons) // lines)   # as many on every line
            below = [buttons[i:i + each] for i in range(0, len(buttons), each)]
            if all(self._width(line) <= width for line in below):
                break
        return [*above, *(below if buttons else [])]

    def fit(self) -> None:
        if self.width() > 1:
            self._place(self._share(self.width()))

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.fit()


# ================================================================ rows ===

def icon_chip(ic: QIcon | None = None, tekst: str = "") -> QLabel:
    """The 28 px tile with an 18 px app icon (or a letter, for a person) of the Overview's rows."""
    chip = QLabel()
    chip.setTextFormat(Qt.TextFormat.PlainText)
    chip.setFixedSize(px(28), px(28))
    chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
    if tekst:
        chip.setObjectName("avatar")
        chip.setText(tekst)
    else:
        chip.setObjectName("taakicoon")
        if ic is not None:
            chip.setPixmap(ic.pixmap(px(18), px(18)))
    return chip


class Meters(QWidget):
    """Thin bars with their number, the same columns in every row: [word] [bar] [number], [word] [bar] [number] ...
    soorten: (word, meter, width of the number at normal letters).

    On one line by default. Stacked (set_stacked), each meter gets a line of its own, with the words, the bars and
    the numbers in the same columns: for a row that is too narrow even for one line of bars under the name (large
    letters in a narrow window), instead of making the page slide sideways."""

    GAP = 24   # between two meters on one line, at normal letters (plus the grid's own spacing)

    def __init__(self, soorten: list[tuple[str, str, int]]):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(px(6))
        self.woorden: list[QLabel] = []
        self.balken: list[Balkje] = []
        self.getallen: list[QLabel] = []
        for woord, soort, breedte in soorten:
            self.woorden.append(label(woord, "klein", wrap=False))
            self.balken.append(Balkje(soort))
            getal = label("", "", wrap=False)
            getal.setObjectName("taakgetal")
            getal.setFont(tabular_figures(getal.font()))
            getal.setFixedWidth(px(breedte) // 2 + px(24))
            getal.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.getallen.append(getal)
        self.stacked = False
        self._place()

    def _gap(self) -> int:
        """The room in front of the word of every meter but the first, on one line."""
        return px(self.GAP)

    def _place(self) -> None:
        for w in self.woorden + self.balken + self.getallen:
            self.grid.removeWidget(w)
        for kolom in range(self.grid.columnCount()):
            self.grid.setColumnStretch(kolom, 0)
        for i, (woord, balk, getal) in enumerate(zip(self.woorden, self.balken, self.getallen)):
            rij, kolom = (i, 0) if self.stacked else (0, 3 * i)
            woord.setContentsMargins(self._gap() if i and not self.stacked else 0, 0, 0, 0)
            self.grid.addWidget(woord, rij, kolom)
            self.grid.addWidget(balk, rij, kolom + 1)
            self.grid.addWidget(getal, rij, kolom + 2)
            self.grid.setColumnStretch(kolom + 1, 1)

    def set_stacked(self, aan: bool) -> None:
        if aan != self.stacked:
            self.stacked = aan
            self._place()
            self.updateGeometry()

    def _word_width(self, woord: QLabel) -> int:
        return woord.sizeHint().width() - woord.contentsMargins().left()

    def line_width(self) -> int:
        """The least width of all meters on one line (whether they are stacked now or not)."""
        ruimte = self.grid.horizontalSpacing()
        breed = sum(self._word_width(w) + 2 * ruimte + b.minimumWidth() + g.minimumWidth()
                    for w, b, g in zip(self.woorden, self.balken, self.getallen))
        return breed + max(len(self.woorden) - 1, 0) * (ruimte + self._gap())

    def stacked_width(self) -> int:
        """The least width with every meter on a line of its own."""
        if not self.woorden:
            return 0
        ruimte = self.grid.horizontalSpacing()
        return (max(self._word_width(w) for w in self.woorden) + 2 * ruimte
                + max(b.minimumWidth() for b in self.balken) + max(g.minimumWidth() for g in self.getallen))

    def zet_meter(self, i: int, deel: float, tekst: str, druk: bool = False) -> None:
        """A busy number (like a program over 20% of the processor) turns amber and semibold, as on the Overview."""
        self.balken[i].zet(deel)
        getal = self.getallen[i]
        if getal.text() != tekst:
            getal.setText(tekst)
        stijl_ = f"color: {K['let_op']}; font-weight: 600;" if druk else ""
        if getal.styleSheet() != stijl_:
            getal.setStyleSheet(stijl_)


class MetricRow(QFrame):
    """One row like an open program on the Overview: the icon tile, the name (semibold) with a small line under it,
    then thin bars (Meters) or anything else, and a switch or buttons on the right. klikbaar: the whole row is a
    button (mouse, Enter, space) and says 'geklikt'; chosen (kies) it becomes a card with its open part under it.

    When the bars do not fit next to the name (large letters, a narrow window), they go on a second line under the
    name instead of making the page slide sideways (wrapped); wide enough again, they come back next to it."""

    geklikt = Signal()

    def __init__(self, ic: QIcon | None, naam: str, sub: str = "", klikbaar: bool = False,
                 meters: list[tuple[str, str, int]] | None = None, rechts: QWidget | None = None,
                 naam_breedte: int = 190, letter: str = ""):
        super().__init__()
        self.setObjectName("taakrij")
        self.setAccessibleName(naam)   # a clickable row: Orca reads the program's name
        self.setProperty("klikbaar", "true" if klikbaar else "false")
        self.setProperty("gekozen", "false")
        if klikbaar:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(8)
        self.rij = QHBoxLayout()
        self.rij.setSpacing(12)
        self.icoon = icon_chip(ic, letter)
        self.rij.addWidget(self.icoon, 0, Qt.AlignmentFlag.AlignVCenter)
        naam_lay = QVBoxLayout()
        naam_lay.setContentsMargins(0, 0, 0, 0)
        naam_lay.setSpacing(0)
        naam_lay.addStretch(1)
        self.titel = label(naam, "", wrap=False)
        self.titel.setObjectName("taaknaam")
        self.uitleg = label(sub, "klein", wrap=False)
        naam_lay.addWidget(self.titel)
        naam_lay.addWidget(self.uitleg)
        naam_lay.addStretch(1)
        self.naam_vak = QWidget()
        self.naam_vak.setLayout(naam_lay)
        self.uitleg.setVisible(bool(sub))
        self.naam_vak.setFixedHeight(px(36))   # every row the same height, with or without a second line
        self.naam_breedte = naam_breedte
        self.rechts = rechts
        self.meters: Meters | None = None
        self.wrapped = False
        self.rij.addWidget(self.naam_vak, 1)
        if rechts is not None:
            self.rij.addWidget(rechts, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(self.rij)
        # The second line for the bars when they do not fit next to the name: under the name, past the tile.
        self.onder = QHBoxLayout()
        self.onder.setContentsMargins(px(28) + 12, 0, 0, 0)
        lay.addLayout(self.onder)
        if meters:
            self.add_meters(Meters(meters))
        self.open_deel: QWidget | None = None

    def add_meters(self, meters: QWidget) -> None:
        """The bars of this row (a Meters), next to the name: the name gets its fixed width."""
        self.meters = meters
        self.naam_vak.setFixedWidth(px(self.naam_breedte))
        self.rij.setStretchFactor(self.naam_vak, 0)
        self.rij.insertWidget(self.rij.indexOf(self.naam_vak) + 1, meters, 1)

    def _meters_line(self) -> int:
        lijn = getattr(self.meters, "line_width", None)
        return lijn() if lijn else self.meters.minimumSizeHint().width()

    def _meters_stacked(self) -> int:
        stapel = getattr(self.meters, "stacked_width", None)
        return stapel() if stapel else self._meters_line()

    def _right_width(self) -> int:
        if self.rechts is not None and not self.rechts.isHidden():
            return self.rij.spacing() + self.rechts.sizeHint().width()
        return 0

    def _inline_width(self) -> int:
        """How wide the row must be for the bars to fit next to the name."""
        m = self.layout().contentsMargins()
        ruimte = self.rij.spacing()
        breed = m.left() + m.right() + px(28) + ruimte + px(self.naam_breedte) + ruimte + self._meters_line()
        return breed + self._right_width()

    def _wrapped_width(self, stacked: bool = False) -> int:
        """How wide the row must be with the bars on the second line (stacked: each bar on a line of its own). The
        name then needs only its own text, not its fixed width."""
        m = self.layout().contentsMargins()
        boven = px(28) + self.rij.spacing() + self.naam_vak.layout().minimumSize().width() + self._right_width()
        onder = self.onder.contentsMargins().left() + (self._meters_stacked() if stacked else self._meters_line())
        return m.left() + m.right() + max(boven, onder)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        hint = super().minimumSizeHint()
        if self.meters is None:
            return hint
        # Narrower than with the bars next to the name: the row can wrap, and the bars stack (see fit_meters).
        return QSize(min(hint.width(), self._wrapped_width(stacked=True)), hint.height())

    def fit_meters(self) -> None:
        """The bars next to the name when they fit; otherwise on the second line, and when even that line is too
        narrow, one bar under the other."""
        if self.meters is None or self.width() <= 1:
            return
        wrap = self.width() < self._inline_width()
        stack = wrap and self.width() < self._wrapped_width()
        zet_stapel = getattr(self.meters, "set_stacked", None)
        if zet_stapel is not None and stack != getattr(self.meters, "stacked", False):
            zet_stapel(stack)
            self.updateGeometry()
        if wrap == self.wrapped:
            return
        self.wrapped = wrap
        if wrap:
            self.rij.removeWidget(self.meters)
            self.onder.addWidget(self.meters, 1)
        else:
            self.onder.removeWidget(self.meters)
            self.rij.insertWidget(self.rij.indexOf(self.naam_vak) + 1, self.meters, 1)
        # Wrapped, the name takes the rest of the first line (the tile and the name stay together on the left).
        if wrap:
            self.naam_vak.setMinimumWidth(0)
            self.naam_vak.setMaximumWidth(16777215)
        else:
            self.naam_vak.setFixedWidth(px(self.naam_breedte))
        self.rij.setStretchFactor(self.naam_vak, 1 if wrap else 0)
        self.updateGeometry()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.fit_meters()

    def zet_sub(self, tekst: str) -> None:
        if self.uitleg.text() != tekst:
            self.uitleg.setText(tekst)
        self.uitleg.setVisible(bool(tekst))

    def kies(self, aan: bool) -> None:
        self.setProperty("gekozen", "true" if aan else "false")
        if self.open_deel is not None:
            self.open_deel.setVisible(aan)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.property("klikbaar") == "true":
            # A click on a button in the opened part is for that button, not for the row.
            if self.open_deel is None or not self.open_deel.isVisible() or e.position().y() < self.open_deel.y():
                self.geklikt.emit()
                return
        super().mousePressEvent(e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self.property("klikbaar") == "true":
            self.geklikt.emit()
            return
        super().keyPressEvent(e)


# ================================================================ tables ===

class TmHeader(QHeaderView):
    """The column headers of a TmTable. The sort arrow is drawn here, in the room on the right of the column (the
    style sheet's own arrow sat on top of the last letters of a right-aligned title, like 'Processor time')."""

    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        # What QTreeView does for its own header.
        self.setSectionsMovable(True)
        self.setStretchLastSection(True)
        self.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setHighlightSections(False)

    def paintSection(self, p, rect, kolom) -> None:  # noqa: N802
        super().paintSection(p, rect, kolom)
        if not self.isSortIndicatorShown() or kolom != self.sortIndicatorSection():
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(K["tekst2"]), 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        x = rect.right() - HEADER_RIGHT_PAD / 2 - 1
        y = rect.center().y() - 1
        h = 3.0 if self.sortIndicatorOrder() == Qt.SortOrder.DescendingOrder else -3.0
        p.drawPolyline([QPointF(x - 3.5, y - h / 2), QPointF(x, y + h / 2), QPointF(x + 3.5, y - h / 2)])
        p.restore()


class TmTable(QTreeView):
    """A table in the look of the Overview list: rows on the page background, a calm grey under the mouse, the
    chosen row a card (the surface colour, a 1 px edge, 12 px corners), and an empty state inside the list area.
    The cells are drawn by TableDelegate."""

    def __init__(self, meters: dict[int, str] | None = None, naam_kolom: int = 0):
        super().__init__()
        self.setObjectName("processen")
        self.setHeader(TmHeader())
        self.setMouseTracking(True)
        self._hover = QModelIndex()
        self.delegate = TableDelegate(self, meters or {}, naam_kolom)
        self.setItemDelegate(self.delegate)
        self.setFont(tabular_figures(self.font()))
        self.leeg = label("", "sub")
        self.leeg.setParent(self.viewport())
        self.leeg.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.leeg.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.leeg.hide()
        self.viewport().installEventFilter(self)
        # Never a scroll bar to slide sideways: when the columns do not fit, the least important go (fit_order), the
        # flexible ones (Name, Command line) take what is left and elide. At TIGHT in fit_order nothing goes: the
        # columns that are left get their tight width (a number without its bar), before the ones after it go too.
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.fixed_widths: dict[int, int] = {}   # column -> width at normal letters
        self.flex_min: dict[int, int] = {}       # a flexible column -> the least it needs (normal letters)
        self.tight_widths: dict[int, int] = {}   # what a column can do with (a flexible one: the least it needs)
        self.fit_order: tuple[int, ...] = ()     # the columns that go first when it is narrow, in this order
        self.always_hidden: set[int] = set()     # columns that never show (Services: the description)

    def set_widths(self, widths: dict[int, int], flex_min: dict[int, int] | None = None) -> None:
        """Fixed widths (at normal letters) for these columns; every other column is flexible (Stretch)."""
        self.fixed_widths = dict(widths)
        self.flex_min = dict(flex_min or {})
        kop = self.header()
        for kolom in range(self.model().columnCount()):
            if kolom in self.fixed_widths:
                kop.setSectionResizeMode(kolom, QHeaderView.ResizeMode.Fixed)
                kop.resizeSection(kolom, px(self.fixed_widths[kolom]))
            else:
                kop.setSectionResizeMode(kolom, QHeaderView.ResizeMode.Stretch)
        self.fit_columns()

    def column_chosen(self, kolom: int) -> bool:
        """Whether a column is switched on (Details: the columns you chose)."""
        return kolom not in self.always_hidden

    def needed_width(self, kolommen, tight: bool = False) -> int:
        widths = {**self.flex_min, **self.fixed_widths, **(self.tight_widths if tight else {})}
        return sum(px(widths.get(k, 160)) for k in kolommen)

    def fit_columns(self) -> None:
        """Hide the columns in fit_order (first to last) until the rest fits the width of the list."""
        model = self.model()
        if model is None:
            return
        # Not on screen yet: its width means nothing, so only what was chosen counts (showEvent fits it again).
        breed = self.viewport().width() if self.isVisible() else 1 << 20
        aan = [k for k in range(model.columnCount()) if self.column_chosen(k)]
        weg: set[int] = set()
        tight = False
        for kolom in self.fit_order:
            if self.needed_width([k for k in aan if k not in weg], tight) <= breed:
                break
            if kolom == TIGHT:
                tight = True
            elif kolom in aan:
                weg.add(kolom)
        for kolom in range(model.columnCount()):
            verborgen = kolom not in aan or kolom in weg
            if self.isColumnHidden(kolom) != verborgen:
                self.setColumnHidden(kolom, verborgen)
            if kolom in self.fixed_widths and not verborgen:
                width = self.needed_width([kolom], tight)
                if self.header().sectionSize(kolom) != width:
                    self.header().resizeSection(kolom, width)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.fit_columns()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.fit_columns()

    def set_empty(self, tekst: str | None) -> None:
        """The empty state ('Nothing found. Search for part of the name ...'), centred in the list; None hides it."""
        if tekst:
            self.leeg.setText(tekst)
            self._plaats_leeg()
            self.leeg.show()
        else:
            self.leeg.hide()

    def _plaats_leeg(self) -> None:
        v = self.viewport().rect()
        self.leeg.setGeometry(v.adjusted(px(24), px(28), -px(24), 0))

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        if obj is self.viewport():
            if e.type() == QEvent.Type.Resize:
                self._plaats_leeg()
                self.fit_columns()   # also when only the vertical scroll bar came or went
            elif e.type() == QEvent.Type.Leave and self._hover.isValid():
                self._hover = QModelIndex()
                self.viewport().update()
        return super().eventFilter(obj, e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        index = self.indexAt(e.position().toPoint())
        index = index.siblingAtColumn(0) if index.isValid() else QModelIndex()
        if index != self._hover:
            self._hover = index
            self.viewport().update()
        super().mouseMoveEvent(e)

    def drawBranches(self, p, rect, index) -> None:  # noqa: N802
        """No tree lines: only a small chevron before a row that has rows under it (a program with its processes),
        pointing down when it is open. A group (a section header) has none."""
        if index.data(GROUP_HEADER_ROLE) is not None or not self.model().hasChildren(index):
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(bugos_ui.row_colors(self.is_chosen(index))["tekst2"]), 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        x = rect.right() - self.indentation() / 2 + 2
        y = rect.center().y() + 0.5
        if self.isExpanded(index):
            p.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])
        else:
            p.drawPolyline([QPointF(x - 2, y - 4), QPointF(x + 2, y), QPointF(x - 2, y + 4)])
        p.restore()

    def is_chosen(self, index) -> bool:
        sel = self.selectionModel()
        return sel is not None and sel.isRowSelected(index.row(), index.parent())

    def drawRow(self, p, option, index) -> None:  # noqa: N802
        eerste = index.siblingAtColumn(0)
        if eerste.data(GROUP_HEADER_ROLE) is None:
            gekozen = self.is_chosen(index)
            onder_muis = self._hover.isValid() and self._hover == eerste
            if gekozen or onder_muis:
                r = QRectF(0.5, option.rect.top() + 1.5, self.viewport().width() - 1.0, option.rect.height() - 3.0)
                p.save()
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                if gekozen:
                    k = bugos_ui.row_colors(True)
                    p.setPen(QPen(QColor(k["rand"]), 1))
                    p.setBrush(QColor(k["vlak"]))
                else:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(K["knop"]))
                p.drawRoundedRect(r, 12, 12)
                p.restore()
        super().drawRow(p, option, index)


class TableDelegate(QStyledItemDelegate):
    """Draws the cells of a TmTable like the Overview's rows:

    - the name column: the 28 px icon tile (when the row has an icon), the name (semibold when it has a tile or a
      second line) and the second line (SUB_ROLE) in small grey; a row under a program (one of its processes) starts
      past the program's tile, so it sits to the right of the program's name, never left of it;
    - a group row (GROUP_HEADER_ROLE): a section header, 'Apps  5 programs';
    - a meter column (meters: column -> meter): a thin bar in the meter colour, then the number on the right
      (FRACTION_ROLE is how full the bar is; without it only the number);
    - a cell with DOT_ROLE: a small state dot before the word ('Running');
    - anything else: the text, elided in the middle, with the alignment of the model.

    Fonts and their metrics are made once per size and weight (paint runs for every cell, every second)."""

    def __init__(self, view: QTreeView, meters: dict[int, str], naam_kolom: int = 0):
        super().__init__(view)
        self.view, self.meters, self.naam_kolom = view, meters, naam_kolom
        self._fonts: dict[tuple, tuple[QFont, QFontMetrics]] = {}
        self.k = K   # the colours of the row that is painted now

    def _font(self, grootte: int, gewicht=QFont.Weight.Normal, basis: QFont | None = None) -> tuple[QFont, QFontMetrics]:
        """The font of a size and weight (from the view's font, or from a model's FontRole), with its metrics."""
        sleutel = (grootte, gewicht, px(grootte), self.view.font().key(), basis.key() if basis is not None else "")
        gevonden = self._fonts.get(sleutel)
        if gevonden is None:
            f = QFont(basis if basis is not None else self.view.font())
            f.setPixelSize(px(grootte))
            if basis is None:
                f.setWeight(gewicht)
            gevonden = self._fonts[sleutel] = (f, QFontMetrics(f))
            if len(self._fonts) > 64:   # a theme or letter size change: start again
                self._fonts = {sleutel: gevonden}
        return gevonden

    def _rol_font(self, index) -> tuple[QFont, QFontMetrics]:
        """13 px, or the model's own font (semibold for a busy number) at 13 px."""
        eigen = index.data(Qt.ItemDataRole.FontRole)
        return self._font(13, basis=eigen) if isinstance(eigen, QFont) else self._font(13)

    def _kleur(self, index) -> QColor:
        k = index.data(Qt.ItemDataRole.ForegroundRole) if self.k is K else None
        if isinstance(k, QColor):
            return k
        if k is not None and hasattr(k, "color"):
            return k.color()
        return QColor(self.k["tekst"])

    def paint(self, p, option, index) -> None:  # noqa: D102
        self.k = bugos_ui.row_colors(bool(option.state & QStyle.StateFlag.State_Selected))
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        try:
            if index.siblingAtColumn(0).data(GROUP_HEADER_ROLE) is not None:
                if index.column() == 0:
                    self._kop(p, QRectF(option.rect), index)
            elif index.column() == self.naam_kolom:
                self._naam(p, QRectF(option.rect), index)
            elif index.column() in self.meters:
                self._meter(p, QRectF(option.rect), index)
            else:
                self._tekst(p, QRectF(option.rect), index)
        finally:
            p.restore()

    def _kop(self, p, r: QRectF, index) -> None:
        titel = index.data(Qt.ItemDataRole.DisplayRole) or ""
        aantal = index.data(SUB_ROLE) or ""
        f, fm = self._font(14, QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(K["tekst"]))
        basis = r.bottom() - px(10)
        x = r.left() + 4
        p.drawText(QPointF(x, basis), titel)
        if aantal:
            p.setFont(self._font(12)[0])
            p.setPen(QColor(K["tekst2"]))
            p.drawText(QPointF(x + fm.horizontalAdvance(titel) + 10, basis), aantal)

    @staticmethod
    def is_child(index) -> bool:
        """A row under a program (one of its processes), not a program under a group header."""
        ouder = index.siblingAtColumn(0).parent()
        return ouder.isValid() and ouder.data(GROUP_HEADER_ROLE) is None

    def name_left(self, r: QRectF, index) -> float:
        """Where the name starts in the name cell r (after the tile, a dot, or the room of the parent's tile)."""
        x = r.left() + 8
        ic = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(ic, QIcon) and not ic.isNull():
            return x + px(28) + 12
        if self.is_child(index):
            x += px(28) + 12   # past the program's tile: the process names sit right of the program's name
        if index.data(DOT_ROLE):
            x += px(16)
        return x

    def _naam(self, p, r: QRectF, index) -> None:
        x = r.left() + 8
        ic = index.data(Qt.ItemDataRole.DecorationRole)
        sub = index.data(SUB_ROLE) or ""
        chip = isinstance(ic, QIcon) and not ic.isNull()
        if chip:
            maat = px(28)
            tegel = QRectF(x, r.center().y() - maat / 2, maat, maat)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(K["knop"]))
            p.drawRoundedRect(tegel, 7, 7)
            klein = px(18)
            ic.paint(p, int(tegel.center().x() - klein / 2), int(tegel.center().y() - klein / 2), klein, klein)
        else:
            if self.is_child(index):
                x += px(28) + 12
            self._stip(p, r, index, x)
        x = self.name_left(r, index)
        breed = max(r.right() - x - 8, 10)
        vet = chip or (bool(sub) and not self.is_child(index))
        f, fm = self._font(13, QFont.Weight.DemiBold if vet else QFont.Weight.Normal)
        naam = fm.elidedText(index.data(Qt.ItemDataRole.DisplayRole) or "", self.view.textElideMode(), int(breed))
        p.setFont(f)
        p.setPen(self._kleur(index))
        if sub:
            klein, kfm = self._font(12)
            hoog = fm.height() + kfm.height()
            boven = r.center().y() - hoog / 2
            p.drawText(QPointF(x, boven + fm.ascent()), naam)
            p.setFont(klein)
            p.setPen(QColor(self.k["tekst2"]))
            p.drawText(QPointF(x, boven + fm.height() + kfm.ascent()),
                       kfm.elidedText(sub, Qt.TextElideMode.ElideRight, int(breed)))
        else:
            p.drawText(QRectF(x, r.top(), breed, r.height()), int(Qt.AlignmentFlag.AlignVCenter), naam)

    def _stip(self, p, r: QRectF, index, x: float) -> bool:
        soort = index.data(DOT_ROLE)
        if not soort:
            return False
        kleur = self.k[soort if soort in ("goed", "fout", "let_op") else "tekst3"]
        d = px(8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(kleur))
        p.drawEllipse(QRectF(x + 1, r.center().y() - d / 2, d, d))
        return True

    def _meter(self, p, r: QRectF, index) -> None:
        tekst = index.data(Qt.ItemDataRole.DisplayRole) or ""
        f, fm = self._rol_font(index)
        p.setFont(f)
        rechts = r.right() - HEADER_RIGHT_PAD
        breed = fm.horizontalAdvance(tekst)
        p.setPen(self._kleur(index))
        p.drawText(QRectF(rechts - breed - 2, r.top(), breed + 2, r.height()),
                   int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), tekst)
        deel = index.data(FRACTION_ROLE)
        if isinstance(deel, (int, float)) and deel >= 0:
            links = r.left() + 10
            eind = rechts - max(breed, fm.horizontalAdvance("100%")) - 10
            if eind - links >= px(20):
                h = px(6)
                draw_bar(p, QRectF(links, r.center().y() - h / 2, eind - links, h), float(deel),
                         meter_kleur(self.meters[index.column()]) if self.k is K else QColor(self.k["tekst"]), self.k)

    def _tekst(self, p, r: QRectF, index) -> None:
        tekst = index.data(Qt.ItemDataRole.DisplayRole)
        if tekst is None:
            return
        tekst = " ".join(str(tekst).splitlines())   # one line, from its beginning (a script in a command line has more)
        uitlijning = index.data(Qt.ItemDataRole.TextAlignmentRole)
        rechts = uitlijning is not None and int(uitlijning) & int(Qt.AlignmentFlag.AlignRight)
        x = r.left() + 8
        if not rechts and self._stip(p, r, index, x):
            x += px(16)
        f, fm = self._rol_font(index)
        p.setFont(f)
        eind = r.right() - (HEADER_RIGHT_PAD if rechts else 10)
        tekst = fm.elidedText(tekst, self.view.textElideMode(), int(max(eind - x, 10)))
        p.setPen(self._kleur(index))
        p.drawText(QRectF(x, r.top(), eind - x, r.height()),
                   int((Qt.AlignmentFlag.AlignRight if rechts else Qt.AlignmentFlag.AlignLeft)
                       | Qt.AlignmentFlag.AlignVCenter), tekst)


__all__ = [
    "DISK_FULL", "DOT_ROLE", "FRACTION_ROLE", "GESCHIEDENIS", "GROUP_HEADER_ROLE", "PAGE_MARGINS", "PAGE_WIDTH",
    "SUB_ROLE", "TOTAAL", "Balkje", "FactList", "Grafiek", "HeroCard", "ListToolbar", "Meters", "MetricRow", "Ring",
    "SectionHeader", "StatCard", "Stip", "TableDelegate", "TmCard", "TmHeader", "TmTable", "draw_bar", "draw_graph",
    "icon_chip", "meter_fraction", "meter_kleur", "split_number", "stijl", "tm_page",
    "whole_percent",
]
