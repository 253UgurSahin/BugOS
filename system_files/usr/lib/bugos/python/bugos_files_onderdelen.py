"""BugOS Bestanden: losse onderdelen van het venster.

Jip-en-Janneke: de stijl, het zoekveld, de gekleurde ruimtebalk, één regel per
USB-stick of schijf, de gekleurde stipjes bij de ruimtebalk, en het pad bovenin
(de kruimels; die deelt Bestanden met de BugOS-bestandskiezer, bugos_kiezer).
"""

from __future__ import annotations

from pathlib import Path

from bugos_ui import K, Knop, Zoekveld, label, lijn_icoon, platte_tip, px, ronde_knop, schaal_css, t
from bugos_files_plekken import thuis, zit_in
from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QWidget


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


def stijl() -> str:
    return schaal_css(f"""
QFrame#pad {{ background: {K['vlak']}; border: 1px solid {K['rand']}; border-radius: 12px; }}
QPushButton#kruimel {{ background: transparent; border: none; border-radius: 8px; padding: 6px 8px;
    font-size: 14px; color: {K['tekst2']}; }}
QPushButton#kruimel:hover {{ background: {K['knop']}; color: {K['tekst']}; }}
QPushButton#kruimel[laatste="true"] {{ color: {K['tekst']}; font-weight: 600; }}
QPushButton#kruimel:focus {{ border: 2px solid {K['accent']}; padding: 4px 6px; }}
QListView#tegels {{ background: transparent; border: none; outline: 0; }}
QWidget#computer_binnen {{ background: transparent; }}
QFrame#kaart {{ background: {K['vlak']}; border: 1px solid {K['rand']}; border-radius: 16px; }}
QFrame#kaart[uitgelicht="true"] {{ border: 2px solid {K['accent']}; }}
QFrame#schijfrij {{ background: transparent; border-radius: 12px; }}
QFrame#schijfrij:hover {{ background: {K['knop']}; }}
QFrame#schijfrij:focus {{ border: 2px solid {K['accent']}; }}
QFrame#schijfrij[leeg="true"]:hover {{ background: transparent; }}
QPushButton#legenda {{ background: transparent; border: none; border-radius: 10px; padding: 5px 10px 5px 6px;
    text-align: left; font-size: 14px; font-weight: 400; color: {K['tekst']}; }}
QPushButton#legenda:hover {{ background: {K['knop']}; }}
QPushButton#legenda:disabled {{ color: {K['tekst2']}; }}
QPushButton#legenda:focus {{ border: 2px solid {K['accent']}; padding: 3px 8px 3px 4px; }}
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
                 knop: str = "", uitwerpen: bool = False, leeg: bool = False, soort_knop: str = "gewoon"):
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
        ic.setPixmap(lijn_icoon(icoon_naam, "tekst3" if leeg else "tekst2", 22, gekozen=None).pixmap(22, 22))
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
        if not leeg:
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


# ================================================================ het pad (kruimels) ===
# Het pad bovenin ('Thuis › Documenten › Werk'): uitgerekend en passend gemaakt op één plek. Bestanden
# (Navigeren.bouw_pad) en de BugOS-bestandskiezer (bugos_kiezer) gebruiken allebei deze twee functies, zodat het
# inkorten (U272) en de namen voor de schermlezer (U281) overal hetzelfde werken. Dit stond eerst in
# bugos_files_navigeren; het is precies zo verhuisd, zonder iets aan het gedrag van Bestanden te veranderen.

def kruimel_delen(huidig: Path, hier) -> list[tuple[str, Path]]:
    """De stukjes van het pad naar 'huidig': (naam, map) van links naar rechts.

    Van waar tellen we? Een open schijf ('hier', een bugos_drives.Schijf, of None), anders Thuis als de map daarin
    ligt, anders de hele computer. Meer dan vijf stukjes: de middelste worden één '…' (die opent de map ervoor)."""
    delen: list[tuple[str, Path]] = []
    wortel_naam, wortel = t("Computer", "Computer"), Path("/")
    if hier:
        wortel_naam, wortel = hier.naam, Path(hier.wortel)
    if wortel == Path("/") and (huidig == thuis() or zit_in(huidig, thuis())):
        wortel_naam, wortel = t("Thuis", "Home"), thuis()
    delen.append((wortel_naam, wortel))
    try:
        rest = huidig.resolve().relative_to(wortel.resolve()).parts
    except ValueError:
        rest = huidig.parts[1:]
    p = wortel
    for deel in rest:
        p = p / deel
        delen.append((deel, p))
    if len(delen) > 5:
        delen = delen[:1] + [("…", delen[-4][1])] + delen[-3:]
    return delen


def vul_kruimels(vak: QFrame, lay: QHBoxLayout, delen: list[tuple[str, Path]], ga_naar,
                 minimum: int | None = None) -> int:
    """Zet de kruimelknoppen voor 'delen' in 'lay' (de layout van het vak QFrame#pad), passend in de breedte van 'vak'.

    Een klik op een kruimel roept ga_naar(map) aan. minimum: met minder ruimte dan dit wordt toch gerekend (Bestanden:
    px(200), zijn pad is nooit smaller); de bestandskiezer geeft een kleinere waarde, want zijn pad kan op 150 % met
    grote letters smaller zijn. Geeft terug hoeveel breedte de knoppen samen echt willen (sizeHint, met de marges van
    de layout): de kiezer kijkt daarmee of het past, en probeert het anders met minder stukjes."""
    # Wat er nog stond (de kruimels van de vorige map) eerst weg.
    while lay.count():
        w = lay.takeAt(0).widget()
        if w:
            w.deleteLater()
    # Past het niet in de balk? Lange namen in het midden inkorten ('Geschie…stuk', de hele naam als tip), en
    # zo nodig meer mappen achter '…' zetten. De laatste (waar je nu bent) blijft zo lang mogelijk heel (U272).
    # Meten met een echte knop in de stijl van het pad: de letter en wat een knop om zijn tekst heen nodig heeft.
    proef = QPushButton("x", vak)
    proef.setObjectName("kruimel")
    proef.setProperty("laatste", "true")   # vet: reken ruim
    proef.ensurePolished()
    fm = QFontMetrics(proef.font())
    rand = proef.sizeHint().width() - fm.horizontalAdvance("x") + 16   # plus het pijltje ervoor
    proef.deleteLater()
    ruimte = max(vak.width() - 20, px(200) if minimum is None else minimum)
    kort, lang = px(110), max(ruimte // 2, px(140))

    def breedte(lijst) -> int:
        return sum(min(fm.horizontalAdvance(n), lang if j == len(lijst) - 1 else kort) + rand
                   for j, (n, _d) in enumerate(lijst))

    while breedte(delen) > ruimte and len(delen) > 2:
        if delen[1][0] == "…":
            if len(delen) <= 3:
                break
            delen = delen[:2] + delen[3:]
            delen[1] = ("…", delen[2][1].parent)
        else:
            delen = delen[:1] + [("…", delen[1][1])] + delen[2:]
    nodig = 0
    for i, (naam, doel) in enumerate(delen):
        if i:
            pijl = QLabel()
            pijl.setPixmap(lijn_icoon("rechts", "tekst3", 14, gekozen=None).pixmap(14, 14))
            lay.addWidget(pijl)
            nodig += 14
        if i == len(delen) - 1:   # de laatste krijgt wat er over is
            maxw = max(ruimte - sum(min(fm.horizontalAdvance(n), kort) + rand for n, _d in delen[:-1]) - rand,
                       px(60))
        else:
            maxw = kort
        zichtbaar = fm.elidedText(naam, Qt.TextElideMode.ElideMiddle, maxw)
        k = QPushButton(zichtbaar.replace("&", "&&"))   # een & in een mapnaam is geen sneltoets (U210)
        if zichtbaar != naam:
            k.setToolTip(platte_tip(naam))
        # Een schermlezer hoort de hele naam, ook als hij ingekort is; '…' zegt welke map hij opent (U281).
        k.setAccessibleName(doel.name if naam == "…" else naam)
        if naam == "…":
            k.setToolTip(platte_tip(str(doel)))
        k.setObjectName("kruimel")
        k.setProperty("laatste", "true" if i == len(delen) - 1 else "false")
        k.setCursor(Qt.CursorShape.PointingHandCursor)
        k.clicked.connect(lambda _=False, d=doel: ga_naar(d))
        lay.addWidget(k)        # (de layout hangt de knop meteen in het vak: dan geldt de stijl van #kruimel)
        k.ensurePolished()      # de stijl nu al toepassen, anders klopt sizeHint hieronder nog niet
        nodig += k.sizeHint().width()
    lay.addStretch(1)
    marge = lay.contentsMargins()
    return nodig + marge.left() + marge.right() + lay.spacing() * max(0, 2 * len(delen) - 2)
