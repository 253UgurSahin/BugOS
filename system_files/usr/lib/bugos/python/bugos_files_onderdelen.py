"""BugOS Bestanden: losse onderdelen van het venster.

Jip-en-Janneke: de stijl, het zoekveld, de gekleurde ruimtebalk, één regel per
USB-stick of schijf, en de gekleurde stipjes bij de ruimtebalk.
"""

from __future__ import annotations

import threading

from bugos_ui import K, Knop, Zoekveld, label, lijn_icoon, px, ronde_knop, row_colors, schaal_css, t, zet_label_icoon
from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QStyle, QStyledItemDelegate, QWidget

# A second, small text at the right of a sidebar row: the size of a drive ('83 GB'), so two drives with almost the
# same name can be told apart at a glance.
EXTRA_ROL = int(Qt.ItemDataRole.UserRole) + 20
# True on the place in the sidebar that will receive what is being dragged (bugos_files_move): it lights up.
DROP_ROL = int(Qt.ItemDataRole.UserRole) + 21


class ZijbalkTekenaar(QStyledItemDelegate):
    """Draws a sidebar row the normal way (the style of the sidebar), plus its EXTRA_ROL text in grey at the right.
    A long name is shortened first, so it never runs into that text."""

    def _extra_font(self, basis: QFont) -> QFont:
        f = QFont(basis)
        f.setPixelSize(px(12))
        f.setWeight(QFont.Weight.Normal)
        return f

    def initStyleOption(self, optie, index) -> None:  # noqa: N802
        super().initStyleOption(optie, index)
        extra = index.data(EXTRA_ROL)
        if not extra:
            return
        ruimte_extra = QFontMetrics(self._extra_font(optie.font)).horizontalAdvance(extra) + px(14)
        # the row's padding (10 px on both sides), the icon (18) and the gap after it
        beschikbaar = optie.rect.width() - 20 - 18 - 8 - ruimte_extra
        if beschikbaar > 20:
            f = QFont(optie.font)
            f.setWeight(QFont.Weight.DemiBold)   # measured bold: the chosen row is drawn bold
            optie.text = QFontMetrics(f).elidedText(optie.text, Qt.TextElideMode.ElideRight, beschikbaar)

    def paint(self, p: QPainter, optie, index) -> None:
        if index.data(DROP_ROL):
            # The place that receives what you drag: a soft accent surface under the row, an accent edge around it.
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            vak = QPainterPath()
            vak.addRoundedRect(QRectF(optie.rect).adjusted(2, 1, -2, -1), 8, 8)
            p.fillPath(vak, QColor(K["accent_zacht"]))
            pen = QPen(QColor(K["accent"]))
            pen.setWidthF(2.0)
            p.setPen(pen)
            p.drawPath(vak)
            p.restore()
        super().paint(p, optie, index)
        extra = index.data(EXTRA_ROL)
        if not extra:
            return
        p.save()
        p.setFont(self._extra_font(optie.font))
        p.setPen(QColor(row_colors(bool(optie.state & QStyle.StateFlag.State_Selected))["tekst3"]))
        p.drawText(QRectF(optie.rect).adjusted(0, 0, -12, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   extra)
        p.restore()


class RechtsKlik(QObject):
    """Het menu onder de rechtermuisknop pas bij het LOSLATEN van de knop, zoals in Windows (C-01).

    Waarom: Qt maakt op Linux het 'contextmenu' al bij het indrukken van de rechterknop. In de VM (KWin op
    Wayland) ging dat menu meteen weer dicht: het verscheen pas nadat de knop al los was (een klik duurt zo'n 60 ms,
    en het eerste menu opbouwen duurt langer), en KWin sluit een pop-up die hoort bij een knop die niet meer
    ingedrukt is. Een menu dat bij het loslaten opent (zoals 'Ruimte maken', dat opent na een gewone klik) bleef wel
    staan. Daarom: het muis-contextmenu van Qt slikken we in, en bij het loslaten van de rechterknop roepen we zelf
    het menu op. Het contextmenu via het toetsenbord (de Menu-toets, Shift+F10) gaat gewoon zijn eigen gang.

    doe(punt) krijgt het punt in de coördinaten van het onderdeel waarop geklikt werd."""

    def __init__(self, ouder: QObject, doe):
        super().__init__(ouder)
        self.doe = doe
        self._ingedrukt: QObject | None = None   # op welk onderdeel de rechterknop werd ingedrukt

    def volg(self, onderdeel: QWidget) -> None:
        """Dit onderdeel (bijvoorbeeld de viewport van de tegels) krijgt een menu bij rechtsklikken."""
        onderdeel.installEventFilter(self)

    def eventFilter(self, ding, e) -> bool:  # noqa: N802
        soort = e.type()
        if soort == QEvent.Type.ContextMenu and e.reason() == e.Reason.Mouse:
            return True   # niet nu (bij het indrukken), maar zo meteen bij het loslaten
        if soort == QEvent.Type.MouseButtonPress and e.button() == Qt.MouseButton.RightButton:
            self._ingedrukt = ding
            return False  # het indrukken zelf doet gewoon wat het deed (de tegel eronder kiezen)
        if soort == QEvent.Type.MouseButtonRelease and e.button() == Qt.MouseButton.RightButton:
            if self._ingedrukt is ding:
                self._ingedrukt = None
                punt = e.position().toPoint()
                # Pas na dit loslaten (de lijst is dan helemaal klaar met de klik), en dan meteen.
                QTimer.singleShot(0, lambda d=ding, p=QPoint(punt): self._open(d, p))
                return True
        return False

    def _open(self, ding, punt: QPoint) -> None:
        try:
            self.doe(ding, punt)
        except RuntimeError:   # het venster ging intussen dicht
            pass


class _Drives(QObject):
    """Brings the drives from the thread that read them to the window."""
    read = Signal(int, object)


class DriveWatch(QTimer):
    """Which drives are there? Every 3 seconds, so the sidebar follows a USB stick. In the background: lsblk can take seconds
    (a disk that wakes up, a big stick whose free space is counted), and the window would stand still for that long.

    look() reads the drives and runs in a thread, so it must not know the window; show(drives) puts them in the window."""

    def __init__(self, ouder: QWidget, look, show):
        super().__init__(ouder)
        self._look, self._show = look, show
        self._busy, self._turn = False, 0
        self._drives = _Drives()
        self._drives.read.connect(self._ready)
        self.timeout.connect(self._ask)
        self.start(3000)

    def skip(self) -> None:
        """The window reads the drives itself, right now: an answer that is still on its way is older than that."""
        self._turn += 1

    def _ask(self) -> None:
        if self._busy:
            return
        self._busy = True

        def work(look=self._look, answer=self._drives, turn=self._turn) -> None:
            drives = None
            try:
                drives = look()
            finally:
                try:
                    answer.read.emit(turn, drives)
                except RuntimeError:   # the app is closing
                    pass

        threading.Thread(target=work, daemon=True, name="bugos-drives").start()

    def _ready(self, turn: int, drives) -> None:
        self._busy = False
        if turn == self._turn and drives is not None and self.isActive():
            self._show(drives)


def stijl() -> str:
    return schaal_css(f"""
QFrame#pad {{ background: transparent; border: none; }}
QPushButton#kruimel {{ background: transparent; border: none; border-radius: 8px; padding: 4px 6px;
    font-size: 13px; color: {K['tekst2']}; }}
QPushButton#kruimel:hover {{ background: {K['knop']}; color: {K['tekst']}; }}
QPushButton#kruimel[laatste="true"] {{ color: {K['tekst']}; font-weight: 600; }}
QPushButton#kruimel[drop="true"] {{ background: {K['accent_zacht']}; color: {K['tekst']}; }}
QPushButton#kruimel[ring="true"] {{ border: 2px solid {K['accent']}; padding: 2px 4px; }}
QListView#tegels {{ background: transparent; border: none; outline: 0; }}
QWidget#computer_binnen {{ background: transparent; }}
QFrame#kaart {{ background: {K['vlak']}; border: 1px solid {K['rand']}; border-radius: 12px; }}
QFrame#kaart[uitgelicht="true"] {{ border: 2px solid {K['accent']}; }}
QFrame#schijfrij {{ background: transparent; border-radius: 8px; }}
QFrame#schijfrij:hover {{ background: {K['knop']}; }}
QFrame#schijfrij[ring="true"] {{ border: 2px solid {K['accent']}; }}
QFrame#schijfrij[leeg="true"]:hover {{ background: transparent; }}
QPushButton#legenda {{ background: transparent; border: none; border-radius: 10px; padding: 5px 10px 5px 6px;
    text-align: left; font-size: 14px; font-weight: 400; color: {K['tekst']}; }}
QPushButton#legenda:hover {{ background: {K['knop']}; }}
QPushButton#legenda:disabled {{ color: {K['tekst2']}; }}
QPushButton#legenda[ring="true"] {{ border: 2px solid {K['accent']}; padding: 3px 8px 3px 4px; }}
""")


class Zoekbalk(Zoekveld):
    """Het zoekveld bovenin: liefst 240 breed, maar het mag krimpen in een smal venster."""

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(240, super().sizeHint().height())


class RuimteBalk(QWidget):
    """Eén brede balk: elk stukje kleur is een soort bestanden; het lichte deel is nog vrij."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(16)
        self.delen: list[tuple[float, QColor]] = []

    def zet(self, delen: list[tuple[float, QColor]]) -> None:
        self.delen = delen
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        spoor = QPainterPath()
        spoor.addRoundedRect(r, r.height() / 2, r.height() / 2)
        p.fillPath(spoor, QColor(K["knop"]))
        p.setClipPath(spoor)
        x = r.left()
        for deel, kleur_ in self.delen:
            breedte = r.width() * max(0.0, deel)
            if breedte < 0.5:
                continue
            p.fillRect(QRectF(x, r.top(), breedte, r.height()), kleur_)
            x += breedte
            p.fillRect(QRectF(x - 1, r.top(), 2, r.height()), QColor(K["vlak"]))  # een dun naadje
        p.end()


class SchijfRij(QFrame):
    """Eén regel in de lijst: icoontje, naam, hoeveel ruimte er vrij is, en één knop."""

    geklikt = Signal()

    def __init__(self, icoon_naam: str, naam: str, uitleg: str, gebruikt: float | None = None,
                 knop: str = "", uitwerpen: bool = False, leeg: bool = False, soort_knop: str = "gewoon",
                 meer: bool = True):
        super().__init__()
        self.setObjectName("schijfrij")
        if leeg:
            self.setProperty("leeg", "true")
        else:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            # Ook met het toetsenbord: Tab erheen, Enter of spatie opent hem. Schermlezers lezen de naam voor.
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setAccessibleName(naam)
            self.setAccessibleDescription(uitleg)
            self.setProperty("knop_voor_schermlezer", True)   # een knop, geen 'paneel' (U274)
        self.setMinimumHeight(60)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 10, 8)
        lay.setSpacing(14)
        ic = QLabel()
        zet_label_icoon(ic, lijn_icoon(icoon_naam, "tekst3" if leeg else "tekst2", 22, gekozen=None), 22)
        lay.addWidget(ic)
        lay.addWidget(label(naam, "sub" if leeg else "rij", wrap=False), 1)
        lay.addWidget(label(uitleg, "klein", wrap=False))
        self.balk = None
        if gebruikt is not None:
            balk = QProgressBar()
            balk.setObjectName("dun")
            balk.setTextVisible(False)
            balk.setRange(0, 1000)
            balk.setValue(int(max(0.0, min(1.0, gebruikt)) * 1000))
            balk.setProperty("vol", "true" if gebruikt >= 0.9 else "false")
            balk.setFixedWidth(110)
            lay.addWidget(balk)
            self.balk = balk
        self.knop = None
        if knop:
            self.knop = Knop(knop, soort_knop)
            self.knop.setMinimumHeight(38)
            lay.addWidget(self.knop)
        elif uitwerpen:
            self.knop = ronde_knop("uitwerpen", t("Veilig verwijderen", "Safely remove"), klein=True)
            self.knop.setProperty("uitwerpen", True)
            lay.addWidget(self.knop)
        self.meer = None
        if not leeg and meer:
            self.meer = ronde_knop("meer", t("Meer: naam wijzigen, repareren, leegmaken…", "More: rename, repair, erase…"),
                                   klein=True)
            lay.addWidget(self.meer)

    @property
    def uitwerp_knop(self):
        return self.knop if self.knop is not None and self.knop.property("uitwerpen") else None

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.geklikt.emit()
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self.focusPolicy() != Qt.FocusPolicy.NoFocus:
            self.geklikt.emit()
            return
        super().keyPressEvent(e)


def stip_icoon(kleur_: QColor, hol: bool = False) -> QIcon:
    """Een rond gekleurd stipje voor de uitleg bij de ruimtebalk (hol = een rondje, voor 'Vrij')."""
    beeld = QPixmap(36, 36)
    beeld.fill(Qt.GlobalColor.transparent)
    p = QPainter(beeld)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if hol:
        p.setPen(QPen(QColor(K["tekst3"]), 4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(8, 8, 20, 20))
    else:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(kleur_)
        p.drawEllipse(QRectF(6, 6, 24, 24))
    p.end()
    beeld.setDevicePixelRatio(3)
    return QIcon(beeld)
