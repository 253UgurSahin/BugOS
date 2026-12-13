"""Onderdelen van BugOS Taakbeheer: het meten op de achtergrond, grafiekjes, de regels in de lijsten en de tabel
van de pagina Details (ProcesModel, ProcesFilter, ProcesTabel).

Hoort bij /usr/bin/bugos-task-manager (daar staat het venster zelf).
"""

from __future__ import annotations

import collections
import os
import threading
from pathlib import Path

import bugos_tasks as bt
import bugos_ui  # DONKER via the module: maak_app sets it when the app starts
from bugos_ui import TAAL, K, Kaart, Knop, Rij, Schuif, label, lijn_icoon, px, schaal_css, t

# De breedte van de kolommen Processor en Geheugen (kop en regels gelijk), bij gewone letters.
KOLOM_PROCESSOR, KOLOM_GEHEUGEN = 90, 96
# Details: de breedte van de kolommen Nummer, Van, Hoort bij, Processor en Geheugen (Naam krijgt de rest).
# Advanced view, columns 6-12: status, threads, priority, resident memory, private memory, disk, command line.
KOLOM_DETAILS = (None, 70, 96, 160, 84, 90, 120, 74, 130, 90, 90, 90, 360)
DETAILS_BASIS = (0, 1, 2, 3, 4, 5)                        # the simple view: always these six
DETAILS_ADVANCED = (0, 1, 2, 4, 5, 6, 7, 11, 12)          # the advanced view, until you choose yourself
KOLOM_COMMAND = 12
from PySide6.QtCore import (  # noqa: E402
    QAbstractTableModel, QModelIndex, QRectF, QSize, QSortFilterProxyModel, Qt, QThread, Signal,
)
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLayout, QMenu, QSizePolicy,
    QStyledItemDelegate, QTreeView, QVBoxLayout, QWidget,
)

TOTAAL = {"geheugen": 0}   # the memory of the whole computer (set by every measurement; for the memory bars)
GESCHIEDENIS = 60      # hoeveel metingen de grafiekjes laten zien (2 minuten)
TUSSENPOOS_MS = 2000   # elke 2 seconden meten


class Klusdraad(QThread):
    """Eén traag klusje op de achtergrond; 'klaar' komt terug in het venster (de hoofddraad)."""

    klaar = Signal(object)

    def __init__(self, werk):
        super().__init__()
        self.werk = werk

    def run(self) -> None:
        try:
            uitkomst = self.werk()
        except Exception as e:  # noqa: BLE001  (nooit het venster laten vastlopen)
            uitkomst = e
        self.klaar.emit(uitkomst)


# =============================================================== metingen ===

class Meetdraad(QThread):
    """Meet op de achtergrond, zodat het venster nooit hapert."""

    meting = Signal(object)

    def __init__(self):
        super().__init__()
        self.meter = bt.Meter()
        self.stoppen = False
        self.voorbeeld = bool(os.environ.get("BUGOS_TAKEN_VOORBEELD"))
        self.stap = 0
        self.zichtbaar = True
        self.tussenpoos_ms = TUSSENPOOS_MS
        self._wek = threading.Event()

    def zet_tempo(self, ms: int) -> None:
        """Measure more often while the Performance details are in view (1 s, like Windows), otherwise every 2 s."""
        if ms != self.tussenpoos_ms:
            self.tussenpoos_ms = ms
            self._wek.set()

    def stop(self) -> None:
        self.stoppen = True
        self._wek.set()

    def zet_zichtbaar(self, ja: bool) -> None:
        """Geminimaliseerd of verborgen: niet meten (dat kostte op een laptop steeds een paar procent van een kern).
        Weer in beeld: meteen een nieuwe meting (U311)."""
        self.zichtbaar = ja
        if ja:
            self._wek.set()

    def run(self) -> None:
        while not self.stoppen:
            if not self.zichtbaar:
                # Wachten tot het venster weer in beeld is (geen tikken van 10 keer per seconde meer) (U311).
                self._wek.wait()
                self._wek.clear()
                continue
            try:
                data = voorbeeld_meting(self.stap) if self.voorbeeld else self.meter.meet()
            except Exception:  # noqa: BLE001  een rare meting mag het venster nooit laten vallen
                data = None
            self.stap += 1
            if data is not None and not self.stoppen:
                self.meting.emit(data)
            self._wek.wait(self.tussenpoos_ms / 1000)
            self._wek.clear()


def voorbeeld_meting(stap: int) -> dict:
    """Voorbeeldgetallen voor foto's en demo's (BUGOS_TAKEN_VOORBEELD=1)."""
    import math
    import random

    def golf(basis: float, slag: float, snel: float = 0.35) -> float:
        """Een beetje grillig, zoals echte metingen: twee golfjes en wat ruis, af en toe een piekje."""
        r = random.Random(stap * 7919 + int(basis * 1000) + int(snel * 100))
        piek = slag * 1.6 if r.random() < 0.08 else 0.0
        waarde = basis + slag * (0.55 * math.sin(stap * snel) + 0.3 * math.sin(stap * snel * 2.7 + 1.3)
                                 + 0.35 * (r.random() - 0.5)) + piek
        return max(0.0, waarde)

    gb = 10**9
    taken = [
        bt.Taak("org.mozilla.firefox", "Firefox", "firefox", "app", "app-org.mozilla.firefox-1.scope",
                [101, 102, 103], golf(9, 4), int(2.1 * gb), True),
        bt.Taak("libreoffice-writer", "LibreOffice Writer", "libreoffice-writer", "app", "app-libreoffice-2.scope",
                [201], golf(1.2, 0.8), int(0.38 * gb), True),
        bt.Taak("com.spotify.Client", "Spotify", "com.spotify.Client", "app", "app-flatpak-com.spotify.Client-3.scope",
                [301, 302], golf(2.5, 1), int(0.46 * gb), True),
        bt.Taak("steam", "Steam", "steam", "app", "app-steam-4.scope", [401, 402], golf(1.5, 1, 0.5),
                int(0.61 * gb), True),
        bt.Taak("bugos-files", t("Bestanden", "Files"), "system-file-manager", "app", "app-bugos\\x2dbestanden-5.scope",
                [501], golf(0.3, 0.3), int(0.09 * gb), True),
        bt.Taak("achtergrond:plasma-plasmashell.service:plasmashell", t("Bureaublad (Plasma)", "Desktop (Plasma)"), "",
                "achtergrond", "plasma-plasmashell.service", [601], golf(1.0, 0.6), int(0.31 * gb), True, True),
        bt.Taak("achtergrond:plasma-kwin_wayland.service:kwin_wayland", t("Vensters (KWin)", "Windows (KWin)"), "",
                "achtergrond", "plasma-kwin_wayland.service", [602], golf(1.4, 0.8), int(0.18 * gb), True, True),
        bt.Taak("achtergrond:baloo.service:baloo_file", t("Zoeken in je bestanden", "Searching your files"), "",
                "achtergrond", "plasma-baloorunner.service", [603], golf(0.6, 0.4), int(0.12 * gb), True),
        bt.Taak("systeem:NetworkManager.service", t("Netwerk", "Network"), "", "systeem", "NetworkManager.service",
                [701], 0.1, int(0.02 * gb), False, True),
    ]
    processor = sum(x.processor for x in taken) + golf(3, 2, 0.9)
    gebruikt = int(golf(5.4, 0.15, 0.2) * gb)
    for i, taak in enumerate(taken):
        taak.disk = golf(0.4e6, 0.3e6, 0.5 + i / 10) if taak.soort == "app" else 0.0
        taak.threads = 12 * len(taak.pids)
        taak.cpu_time = 60.0 * (len(taken) - i) + stap
        taak.disk_total = int(80e6 * (len(taken) - i))
    videokaart = golf(8, 6, 0.4)
    return {
        "processor": processor, "geheugen_totaal": 16 * gb,
        "geheugen_gebruikt": gebruikt, "schijf": golf(2.2e6, 2.0e6, 0.8),
        "schijf_bezig": golf(4, 3, 0.8), "binnen": golf(1.4e6, 1.2e6, 0.6), "buiten": golf(1.2e5, 0.8e5, 0.7),
        "temperatuur": golf(52, 3, 0.25), "videokaart": videokaart, "taken": taken,
        "processen": voorbeeld_processen(taken),
        # The advanced views (sample computer: 12 logical processors, one NVMe disk, Wi-Fi, an Intel/AMD card).
        "cores": [min(golf(processor, 6, 0.3 + k / 7), 100.0) for k in range(12)],
        "disks": {"nvme0n1": {"read": golf(1.6e6, 1.4e6, 0.8), "write": golf(0.6e6, 0.5e6, 0.6),
                              "active": golf(4, 3, 0.8)}},
        "nets": {"wlp2s0": {"rx": golf(1.4e6, 1.2e6, 0.6), "tx": golf(1.2e5, 0.8e5, 0.7)}},
        "gpus": [bt.GpuStat("card0", "amd", videokaart, int(golf(1.1, 0.1, 0.2) * gb), 4 * gb, "", "0000:00:02.0")],
        "memory": {"total": 16 * gb, "in_use": gebruikt - int(0.3 * gb), "modified": int(0.3 * gb),
                   "standby": int(5.1 * gb), "free": 16 * gb - gebruikt - int(5.1 * gb), "available": 16 * gb - gebruikt,
                   "cached": int(5.4 * gb), "committed": int(9.2 * gb), "commit_limit": int(24 * gb),
                   "swap_total": 8 * gb, "swap_used": int(0.2 * gb), "shared": int(0.6 * gb)},
        "threads": 1460,
        "history": [bt.HistoryRow(x.sleutel, x.naam, x.icoon, x.cpu_time, x.disk_total, True)
                    for x in taken if x.soort == "app"],
    }


def voorbeeld_processen(taken: list[bt.Taak]) -> list[bt.ProcesRegel]:
    """De pagina Details in de voorbeeldstand: de processen van de voorbeeldtaken, en een paar van de computer zelf.
    Van wie en of hij beschermd is, staat vast (niet afhankelijk van wie de foto maakt, ook niet als root)."""
    namen = {101: "firefox", 102: "Isolated Web Co", 103: "Isolated Web Co", 201: "soffice.bin", 301: "spotify",
             302: "spotify", 401: "steam", 402: "steamwebhelper", 501: "bugos-files", 601: "plasmashell",
             602: "kwin_wayland", 603: "baloo_file", 701: "NetworkManager"}
    jij, systeem = t("jij", "you"), t("systeem", "system")
    regels = []
    for taak in taken:
        for pid in taak.pids:
            n = len(taak.pids)
            eigen = taak.soort != "systeem"
            regels.append(bt.ProcesRegel(pid, namen.get(pid, taak.naam), 1000 if eigen else 0, jij if eigen else systeem,
                                         taak.naam, taak.processor / n, taak.geheugen // n, eigen,
                                         taak.beschermd or not eigen, 1000 + pid,
                                         taak.soort == "app" and pid == taak.pids[0], "S",
                                         taak.pids[0] if pid != taak.pids[0] else 1, 8, 0, taak.geheugen // n * 2,
                                         taak.geheugen // n if eigen else -1, taak.disk / n if eigen else -1.0,
                                         f"/usr/bin/{namen.get(pid, taak.naam)}", "", taak.sleutel))
    mb = 10**6
    for pid, naam, uid, eigenaar, hoort_bij, procent, geheugen_ in (
            (1, "systemd", 0, systeem, "", 0.0, 17 * mb),
            (1530, "cupsd", 0, systeem, t("Printers", "Printers"), 0.0, int(9.8 * mb)),
            (1188, "polkitd", 999, "polkitd", "", 0.0, 12 * mb),
            (900, "bugos-task-manager", 1000, jij, t("Taakbeheer", "Task Manager"), 0.8, 64 * mb)):
        regels.append(bt.ProcesRegel(pid, naam, uid, eigenaar, hoort_bij, procent, geheugen_, uid == 1000, True,
                                     1000 + pid))
    return regels


# ============================================================== onderdelen ===

def stijl() -> str:
    return schaal_css(f"""
QFrame#rij[gekozen="true"], QFrame#rij[gekozen="true"]:hover {{ background: {K['knop_hover']}; }}
QFrame#taakrij {{ background: transparent; border: 1px solid transparent; border-radius: 12px; }}
QFrame#taakrij[klikbaar="true"]:hover {{ background: {K['knop']}; }}
QFrame#taakrij:focus {{ border: 2px solid {K['accent']}; }}
QFrame#taakrij[gekozen="true"], QFrame#taakrij[gekozen="true"]:hover {{ background: {K['vlak']};
  border: 1px solid {K['rand']}; }}
QLabel#taakicoon {{ background: {"#F1EEEE" if not bugos_ui.DONKER else "#E9E7E6"}; border-radius: 7px; }}
QLabel#taaknaam {{ font-size: 13px; font-weight: 600; }}
QLabel#taakgetal {{ font-size: 13px; }}
QFrame#held, QFrame#ringkaart {{ background: {K['vlak']}; border: 1px solid {K['rand']}; border-radius: 16px; }}
QLabel#statusgroot {{ font-size: 20px; font-weight: 600; letter-spacing: -0.2px; color: {K['tekst']}; }}
QLabel#heldgetal {{ font-size: 32px; font-weight: 300; letter-spacing: -1px; }}
QLabel#heldteken {{ font-size: 15px; color: {K['tekst2']}; padding-bottom: 5px; }}
QLabel#ringwaarde {{ font-size: 15px; font-weight: 600; }}
QLabel#stip {{ border-radius: 6px; min-width: 12px; max-width: 12px; min-height: 12px; max-height: 12px; }}
QLabel#stip[soort="goed"] {{ background: {K['goed']}; }}
QLabel#stip[soort="let_op"] {{ background: {K['let_op']}; }}
QLabel#stip[soort="druk"] {{ background: {K['let_op']}; }}
QTreeView#processen {{ background: {K['vlak']}; border: 1px solid {K['rand']}; border-radius: 12px; padding: 4px;
  font-size: 14px; selection-background-color: {K['knop_hover']}; selection-color: {K['tekst']}; outline: 0; }}
QTreeView#processen:focus {{ border: 1px solid {K['accent']}; }}
QTreeView#processen::item {{ height: 34px; padding: 0 8px; border: none; }}
QTreeView#processen::item:hover {{ background: {K['knop']}; }}
QTreeView#processen::item:selected {{ background: {K['knop_hover']}; color: {K['tekst']}; }}
QTreeView#processen QHeaderView {{ background: transparent; }}
QTreeView#processen QHeaderView::section {{ background: {K['vlak']}; color: {K['tekst2']}; border: none;
  border-bottom: 1px solid {K['rand']}; padding: 8px 8px; font-size: 13px; font-weight: 600; }}
QTreeView#processen QHeaderView::section:hover {{ color: {K['tekst']}; }}
QPushButton#balkknop:disabled {{ color: {K['tekst3']}; }}
QLabel[sterk="true"] {{ color: {K['tekst']}; }}
""")


def app_icoon(naam: str, soort: str) -> QIcon:
    if naam and Path(naam).is_absolute():
        return QIcon(naam)
    ic = QIcon.fromTheme(naam) if naam else QIcon()
    if ic.isNull():
        ic = lijn_icoon("apps" if soort == "app" else "schakelaar", "tekst3", 22, gekozen=None)
    return ic


class Grafiek(QWidget):
    """Een rustig lijntje met een zachte tint eronder: hoe het de laatste twee minuten ging."""

    def __init__(self, maximum: float | None = 100.0, kleur: str = "tekst2", rooster: bool = True):
        super().__init__()
        self.maximum = maximum  # None = past zich aan (voor schijf en internet)
        self.kleur, self.rooster = kleur, rooster   # kleur: a name in K, or a fixed colour
        self.hoek = 0   # > 0: the bottom corners are round (the line runs along the bottom of a card)
        self.waarden: collections.deque[float] = collections.deque(maxlen=GESCHIEDENIS)
        self.setMinimumHeight(84)

    def voeg_toe(self, waarde: float) -> None:
        self.waarden.append(max(0.0, waarde))
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.hoek:
            vorm = QPainterPath()
            vorm.addRoundedRect(QRectF(self.rect()).adjusted(1, -self.hoek, -1, -1), self.hoek, self.hoek)
            p.setClipPath(vorm)
        r = QRectF(self.rect()).adjusted(1, 4, -1, -2) if self.rooster else QRectF(self.rect()).adjusted(0, 8, 0, 0)
        if self.rooster:
            p.setPen(QPen(QColor(K["rand"]), 1))
            for i in range(1, 4):  # drie dunne hulplijntjes
                y = r.top() + r.height() * i / 4
                p.drawLine(r.left(), y, r.right(), y)
        if len(self.waarden) < 2:
            return
        hoogste = self.maximum or max(max(self.waarden) * 1.25, 1.0)
        stap = r.width() / (GESCHIEDENIS - 1)
        start = r.right() - stap * (len(self.waarden) - 1)
        punten = [(start + i * stap, r.bottom() - min(w / hoogste, 1.0) * r.height())
                  for i, w in enumerate(self.waarden)]
        lijn_ = QPainterPath()
        lijn_.moveTo(*punten[0])
        for (x0, y0), (x1, y1) in zip(punten, punten[1:]):
            midden = (x0 + x1) / 2
            lijn_.cubicTo(midden, y0, midden, y1, x1, y1)
        vlak = QPainterPath(lijn_)
        vlak.lineTo(punten[-1][0], r.bottom())
        vlak.lineTo(punten[0][0], r.bottom())
        vlak.closeSubpath()
        kleur_ = QColor(K.get(self.kleur, self.kleur))
        verloop = QLinearGradient(0, r.top(), 0, r.bottom())
        boven = QColor(kleur_)
        boven.setAlphaF(0.16 if self.rooster else 0.30)
        onder = QColor(kleur_)
        onder.setAlphaF(0.0)
        verloop.setColorAt(0, boven)
        verloop.setColorAt(1, onder)
        p.fillPath(vlak, verloop)
        p.setPen(QPen(kleur_, 2.0))
        p.drawPath(lijn_)


class MeetKaart(Kaart):
    """Een kaart op 'Prestaties': naam, groot getal, uitleg en een grafiekje. Daaronder, zoals in Windows, wat er in
    de computer zit: het onderdeel (apparaat, bv. 'AMD Ryzen 7 5800X') en een paar gegevens (zet_gegevens).
    A click on the card opens the large view of that part (the Performance details)."""

    geklikt = Signal()

    def __init__(self, naam: str, maximum: float | None = 100.0):
        super().__init__(marge=22, ruimte=4)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(t("Klik voor een grote grafiek en meer gegevens", "Click for a large graph and more details"))
        self.lay.addWidget(label(naam, "kop3", wrap=False))
        self.apparaat = label("", "klein")   # the name of the part; wraps, a long processor name never widens the card
        self.apparaat.hide()
        self.lay.addWidget(self.apparaat)
        self.waarde = label("–", "kop2", wrap=False)
        self.uitleg = label("", "klein", wrap=False)
        self.lay.addWidget(self.waarde)
        self.lay.addWidget(self.uitleg)
        self.lay.addSpacing(8)
        self.grafiek = Grafiek(maximum)
        self.lay.addWidget(self.grafiek)
        self.gegevens = QGridLayout()
        self.gegevens.setContentsMargins(0, 10, 0, 0)
        self.gegevens.setHorizontalSpacing(16)
        self.gegevens.setVerticalSpacing(4)
        self.gegevens.setColumnStretch(1, 1)
        self.lay.addLayout(self.gegevens)
        self.lay.addStretch(1)   # cards in one row are equally tall: everything stays at the top
        self._regels: dict[str, QLabel] = {}

    def zet(self, waarde: str, uitleg: str, punt: float) -> None:
        self.waarde.setText(waarde)
        self.uitleg.setText(uitleg)
        self.grafiek.voeg_toe(punt)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.geklikt.emit()
            return
        super().mouseReleaseEvent(e)

    def zet_apparaat(self, naam: str) -> None:
        self.apparaat.setText(naam)
        self.apparaat.setVisible(bool(naam))

    def zet_gegevens(self, regels: list[tuple[str, str]]) -> None:
        """Name and value per line, like the facts under a graph in Windows ('Cores 8', 'Speed 3.80 GHz'). Lines
        without a value are left out. Existing lines only change their text (this runs every second)."""
        regels = [(n, w) for n, w in regels if w]
        if list(self._regels) != [n for n, _ in regels]:
            while self.gegevens.count():
                w = self.gegevens.takeAt(0).widget()
                if w is not None:
                    w.deleteLater()
            self._regels = {}
            for i, (naam, _w) in enumerate(regels):
                links = label(naam, "klein", wrap=False)
                rechts = label("", "klein")
                rechts.setProperty("sterk", True)
                self.gegevens.addWidget(links, i, 0, Qt.AlignmentFlag.AlignTop)
                self.gegevens.addWidget(rechts, i, 1)
                self._regels[naam] = rechts
        for naam, waarde in regels:
            if self._regels[naam].text() != waarde:
                self._regels[naam].setText(waarde)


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


class RingKaart(Kaart):
    """A small card on the overview: a ring, a name and one number in plain words ('6.1 of 16 GB')."""

    def __init__(self, soort: str, naam: str):
        super().__init__(marge=16, ruimte=12, richting="h")
        self.setObjectName("ringkaart")
        self.ring = Ring(soort)
        self.lay.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignVCenter)
        tekst = QVBoxLayout()
        tekst.setSpacing(1)
        self.naam = label(naam, "klein", wrap=False)
        self.waarde = label("–", "", wrap=False)
        self.waarde.setObjectName("ringwaarde")
        tekst.addWidget(self.naam)
        tekst.addWidget(self.waarde)
        self.lay.addLayout(tekst, 1)

    def zet(self, waarde: str, deel: float, naam: str | None = None) -> None:
        self.waarde.setText(waarde)
        self.ring.zet(deel)
        if naam is not None:
            self.naam.setText(naam)


class HeldKaart(Kaart):
    """The big card on top of the overview: one sentence (is it going well or not?), the processor as a big thin
    number, and a smooth line of the last two minutes along the bottom (step 9 design)."""

    def __init__(self):
        super().__init__(marge=0, ruimte=0)
        self.setObjectName("held")
        boven = QHBoxLayout()
        boven.setContentsMargins(20, 18, 20, 0)
        boven.setSpacing(14)
        self.status = Status(groot=True)
        boven.addWidget(self.status, 1, Qt.AlignmentFlag.AlignTop)
        getal = QVBoxLayout()
        getal.setSpacing(0)
        cijfers = QHBoxLayout()
        cijfers.setSpacing(0)
        cijfers.addStretch(1)
        self.procent = label("–", "", wrap=False)
        self.procent.setObjectName("heldgetal")
        teken = label("%", "", wrap=False)
        teken.setObjectName("heldteken")
        cijfers.addWidget(self.procent, 0, Qt.AlignmentFlag.AlignBottom)
        cijfers.addWidget(teken, 0, Qt.AlignmentFlag.AlignBottom)
        onder = label(t("processor", "processor"), "klein", wrap=False)
        onder.setAlignment(Qt.AlignmentFlag.AlignRight)
        getal.addLayout(cijfers)
        getal.addWidget(onder)
        boven.addLayout(getal)
        self.lay.addLayout(boven)
        self.grafiek = Grafiek(100.0, meter_kleur("processor").name(), rooster=False)
        self.grafiek.setMinimumHeight(px(96))
        self.grafiek.hoek = 15
        self.lay.addWidget(self.grafiek, 1)

    def zet(self, procent: float) -> None:
        self.procent.setText(f"{procent:.0f}")
        self.grafiek.kleur = meter_kleur("processor").name()
        self.grafiek.voeg_toe(procent)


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
        r = QRectF(self.rect())
        hoek = r.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(K["knop"]))
        p.drawRoundedRect(r, hoek, hoek)
        if self.deel > 0:
            vol = QRectF(r.left(), r.top(), max(r.height(), r.width() * self.deel), r.height())
            p.setBrush(meter_kleur(self.soort))
            p.drawRoundedRect(vol, hoek, hoek)


class Plooi(QWidget):
    """Kaarten of blokjes naast elkaar, net zoveel als er passen (hoogstens 'hoogstens' per rij). Bij 150 % of met
    'Grote letters' gaan ze naar een volgende rij in plaats van dat de pagina opzij schuift (R13).
    bij_kolom(deel, kolom) hoort na elke nieuwe indeling (bijv. om een scheidingsstreep links te verbergen).
    keuzes: welke aantallen per rij mogen (bijv. (4, 2, 1): vier getallen worden twee rijen van twee, nooit 3 + 1)."""

    def __init__(self, delen: list[QWidget], hoogstens: int, ruimte: int = 14, bij_kolom=None,
                 keuzes: tuple[int, ...] | None = None):
        super().__init__()
        self.delen, self.hoogstens, self.ruimte, self.bij_kolom = list(delen), hoogstens, ruimte, bij_kolom
        self.keuzes = tuple(sorted(set(keuzes or range(1, hoogstens + 1)) | {1}, reverse=True))
        self.rooster = QGridLayout(self)
        self.rooster.setContentsMargins(0, 0, 0, 0)
        self.rooster.setSpacing(ruimte)
        # De breedte bepaalt dit vlak zelf (minimumSizeHint): anders hield de indeling van nu de pagina breed.
        self.rooster.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.kolommen = 0
        self.deel_in(self.keuzes[0])

    @staticmethod
    def verstopt(d: QWidget) -> bool:
        """Is dit deel echt verborgen (iemand riep hide(), zoals bij de videokaart)? Niet: 'nog nergens geplaatst'.
        Een widget zonder ouder zegt isHidden() tot een layout hem opneemt; dan kreeg het eerste blokje bij het
        bouwen nooit zijn indeling (de streep links bleef staan)."""
        return d.isHidden() and d.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)

    def nodig(self, n: int) -> int:
        """Hoe breed het minstens is met n naast elkaar: per kolom het breedste deel, plus de ruimte ertussen."""
        breed = [max(d.minimumSizeHint().width(), d.minimumWidth()) for d in self.delen if not self.verstopt(d)]
        return sum(max(breed[k::n], default=0) for k in range(n)) + (n - 1) * self.ruimte

    def past(self) -> int:
        """Hoeveel er naast elkaar passen. Naar méér per rij pas met wat speling: de getallen veranderen elke twee
        seconden een beetje van breedte, en dan moet de indeling niet heen en weer springen."""
        return next((k for k in self.keuzes
                     if self.nodig(k) + (12 if k > self.kolommen else 0) <= self.width()), 1)

    def deel_in(self, n: int, opnieuw: bool = False) -> None:
        if n == self.kolommen and not opnieuw:
            return
        while self.rooster.count():
            self.rooster.takeAt(0)
        zichtbaar = [d for d in self.delen if not self.verstopt(d)]
        for i, d in enumerate(zichtbaar + [d for d in self.delen if self.verstopt(d)]):   # verborgen achteraan
            self.rooster.addWidget(d, i // n, i % n)
            if self.bij_kolom and i < len(zichtbaar):
                self.bij_kolom(d, i % n)
        for k in range(self.hoogstens):
            self.rooster.setColumnStretch(k, 1 if k < n else 0)
        self.kolommen = n
        self.updateGeometry()

    def herschik(self) -> None:
        """Opnieuw indelen, na het tonen of verbergen van een deel."""
        self.deel_in(self.past() if self.width() > 1 else self.keuzes[0], opnieuw=True)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.nodig(1), self.rooster.minimumSize().height())

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.nodig(self.kolommen or 1), self.rooster.sizeHint().height())

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.deel_in(self.past())

    def bijwerken(self) -> None:
        """Na nieuwe getallen (ze kunnen breder zijn geworden)."""
        if self.width() > 1:
            self.deel_in(self.past())


class Getallen(QWidget):
    """Processor and memory of one program: a small word, a bar and the number, the same columns in every row."""

    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.balk_processor = Balkje("processor")
        self.balk_geheugen = Balkje("geheugen")
        self.processor = label("", "", wrap=False)
        self.geheugen = label("", "", wrap=False)
        for woord, balk, getal, breedte in ((t("Processor", "Processor"), self.balk_processor, self.processor,
                                             KOLOM_PROCESSOR),
                                            (t("Geheugen", "Memory"), self.balk_geheugen, self.geheugen, KOLOM_GEHEUGEN)):
            w = label(woord, "klein", wrap=False)
            lay.addWidget(w)
            lay.addWidget(balk, 1)
            getal.setObjectName("taakgetal")
            getal.setFixedWidth(px(breedte) // 2 + px(24))
            getal.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            lay.addWidget(getal)
            if balk is self.balk_processor:
                lay.addSpacing(px(24))

    def zet(self, processor: float, geheugen: int) -> None:
        self.processor.setText(f"{processor:.0f}%" if processor >= 0.5 else "0%")
        drukte = processor >= 20
        self.processor.setStyleSheet(f"color: {K['let_op']}; font-weight: 600;" if drukte else "")
        self.balk_processor.zet(processor / 100)
        self.geheugen.setText(bt.maat(geheugen))
        totaal = TOTAAL["geheugen"]
        self.balk_geheugen.zet(geheugen / totaal if totaal else min(geheugen / (4 << 30), 1.0))


class TaakRij(QFrame):
    """One program (or background task): icon, name, and a bar each for processor and memory instead of bare
    numbers (step 9 design). Click it and it opens up: a line about what it is, with the buttons right there."""

    geklikt = Signal()
    sluiten = Signal()       # the red button
    forceren = Signal()
    details = Signal()

    def __init__(self, taak: bt.Taak):
        super().__init__()
        self.setObjectName("taakrij")
        kiesbaar = not taak.beschermd and taak.eigen
        self.setProperty("klikbaar", "true" if kiesbaar else "false")
        self.setProperty("gekozen", "false")
        if kiesbaar:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.sleutel = taak.sleutel
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(8)
        rij = QHBoxLayout()
        rij.setSpacing(12)
        self.icoon = QLabel()
        self.icoon.setObjectName("taakicoon")
        self.icoon.setFixedSize(px(28), px(28))
        self.icoon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icoon.setPixmap(app_icoon(taak.icoon, taak.soort).pixmap(px(18), px(18)))
        rij.addWidget(self.icoon, 0, Qt.AlignmentFlag.AlignVCenter)
        naam = QVBoxLayout()
        naam.setContentsMargins(0, 0, 0, 0)
        naam.setSpacing(0)
        naam.addStretch(1)
        self.titel = label(taak.naam, "", wrap=False)
        self.titel.setObjectName("taaknaam")
        self.uitleg = label("", "klein", wrap=False)
        naam.addWidget(self.titel)
        naam.addWidget(self.uitleg)
        naam.addStretch(1)
        naam_vak = QWidget()
        naam_vak.setLayout(naam)
        naam_vak.setFixedWidth(px(190))
        naam_vak.setFixedHeight(px(36))   # every row the same height, with or without a second line
        rij.addWidget(naam_vak)
        self.getallen = Getallen()
        rij.addWidget(self.getallen, 1)
        lay.addLayout(rij)
        # Opened up: what it is, and the buttons (no bar floating somewhere else on the screen).
        self.open_deel = QWidget()
        ol = QHBoxLayout(self.open_deel)
        ol.setContentsMargins(px(28) + 12, 0, 0, 2)
        ol.setSpacing(8)
        self.info = label("", "klein", wrap=False)
        ol.addWidget(self.info, 1)
        self.k_details = Knop(t("Details", "Details"), "rand")
        self.k_details.clicked.connect(lambda _c=False: self.details.emit())
        self.k_forceren = Knop(t("Geforceerd sluiten", "Force close"), "rand")
        self.k_forceren.clicked.connect(lambda _c=False: self.forceren.emit())
        self.k_sluiten = Knop(t("Sluiten", "Close"), "hoofd")
        self.k_sluiten.clicked.connect(lambda _c=False: self.sluiten.emit())
        for k in (self.k_details, self.k_forceren, self.k_sluiten):
            ol.addWidget(k)
        self.open_deel.hide()
        lay.addWidget(self.open_deel)
        self.zet(taak)

    def zet(self, taak: bt.Taak) -> None:
        self.taak = taak
        self.titel.setText(taak.naam)
        n = len(taak.pids)
        if taak.beschermd or not taak.eigen:
            sub = t("Hoort bij BugOS", "Part of BugOS")
        elif n > 1:
            sub = t(f"{n} processen", f"{n} processes")
        else:
            sub = ""
        self.uitleg.setText(sub)
        self.uitleg.setVisible(bool(sub))
        self.getallen.zet(taak.processor, taak.geheugen)
        self.info.setText(" · ".join(x for x in (
            t(f"{n} processen", f"{n} processes") if n != 1 else t("1 proces", "1 process"),
            t(f"{bt.maat(taak.geheugen)} geheugen", f"{bt.maat(taak.geheugen)} memory")) if x))
        self.k_sluiten.setText(t("Sluiten", "Close") if taak.soort == "app" else t("Beëindigen", "End"))

    def kies(self, aan: bool) -> None:
        self.setProperty("gekozen", "true" if aan else "false")
        self.open_deel.setVisible(aan)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.property("klikbaar") == "true":
            # A click on a button in the opened part is for that button, not for the row.
            if not self.open_deel.isVisible() or e.position().y() < self.open_deel.y():
                self.geklikt.emit()
                return
        super().mousePressEvent(e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self.property("klikbaar") == "true":
            self.geklikt.emit()
            return
        super().keyPressEvent(e)


class OpstartRij(Rij):
    """Een programma dat vanzelf meestart, met een schuifje."""

    def __init__(self, item: bt.Opstart, omzetten):
        rechts = QWidget()
        rl = QHBoxLayout(rechts)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(14)
        self.stand = label("", "klein", wrap=False)
        self.schuif = Schuif(item.aan)
        self.schuif.setAccessibleName(item.naam)
        rl.addWidget(self.stand)
        rl.addWidget(self.schuif)
        super().__init__(app_icoon(item.icoon, "app"), item.naam, "", rechts)
        self.schuif.toggled.connect(lambda aan: self._omgezet(aan, omzetten(item, aan)))
        self._tekst(item.aan)

    def _omgezet(self, aan: bool, gelukt) -> None:
        """Lukte het niet (False), dan springt het schuifje terug (U186)."""
        if gelukt is False:
            self.schuif.zet_stil(not aan)
            aan = not aan
        self._tekst(aan)

    def _tekst(self, aan: bool) -> None:
        self.stand.setText(t("Start mee", "Starts") if aan else t("Start niet mee", "Does not start"))


class Status(QWidget):
    """Het stipje met de zin 'Alles loopt soepel.' bovenaan een pagina.

    groot=True (the overview card): the first sentence as a heading, the rest as a line under it."""

    def __init__(self, groot: bool = False):
        super().__init__()
        self.groot = groot
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 0, 0, 0)
        lay.setSpacing(10)
        self.stip = QLabel()
        self.stip.setObjectName("stip")
        self.stip.setProperty("soort", "goed")
        if groot:
            stip_kolom = QVBoxLayout()
            stip_kolom.setContentsMargins(0, px(8), 0, 0)
            stip_kolom.addWidget(self.stip)
            stip_kolom.addStretch(1)
            lay.addLayout(stip_kolom)
        else:
            lay.addWidget(self.stip, 0, Qt.AlignmentFlag.AlignVCenter)
        # Afbreken mag: de zin zegt nu ook wat er druk is (C-15), en mag de pagina dan niet breder maken.
        self.tekst = label(t("Even kijken…", "Taking a look…"), "sub")
        self.extra = label("", "sub")
        if groot:
            self.tekst.setObjectName("statusgroot")
            self.stip.setContentsMargins(0, 0, 0, 0)
            kolom = QVBoxLayout()
            kolom.setSpacing(2)
            kolom.addWidget(self.tekst)
            kolom.addWidget(self.extra)
            lay.addLayout(kolom, 1)
        else:
            self.extra.hide()
            lay.addWidget(self.tekst, 1)

    def zet(self, soort: str, zin: str, extra: str = "") -> None:
        if self.groot:
            # "Alles loopt soepel. Firefox gebruikt het meeste." -> heading + the rest under it.
            kop, _, rest = zin.partition(". ")
            self.tekst.setText(kop.rstrip("."))
            self.extra.setText(" ".join(x for x in (rest, extra) if x).strip())
            self.extra.setVisible(bool(self.extra.text()))
        else:
            self.tekst.setText(zin)
        if self.stip.property("soort") != soort:
            self.stip.setProperty("soort", soort)
            self.stip.style().unpolish(self.stip)
            self.stip.style().polish(self.stip)


# ================================================================ details ===
# De pagina Details: één tabel met elk proces. Het model wordt elke twee seconden bijgewerkt OP ZIJN PLEK (op pid en
# starttijd), nooit opnieuw opgebouwd: anders sprong je keuze elke twee seconden weg.

REGEL_ROL = int(Qt.ItemDataRole.UserRole) + 1     # de bt.ProcesRegel zelf
SORTEER_ROL = int(Qt.ItemDataRole.UserRole) + 2   # waarop een kolom sorteert
HEAT_ROLE = int(Qt.ItemDataRole.UserRole) + 3     # 0..1: how busy this cell is (the heat-map shading)

# When a cell is fully shaded: a fifth of the processor, a tenth of the memory, 20 MB per second on the disk.
HEAT_CPU, HEAT_MEMORY, HEAT_DISK = 20.0, 0.10, 20e6


def procent_tekst(p: float) -> str:
    """0,7% in het Nederlands, 0.7% in het Engels (zoals de maten: 9,8 MB)."""
    if p < 0.05:
        return "0%"
    tekst = f"{p:.1f}%" if p < 10 else f"{p:.0f}%"
    return tekst.replace(".", ",") if TAAL == "nl" else tekst


def rate_text(n: float) -> str:
    """Disk use per second like Windows: '0 MB/s', '0,3 MB/s', '12 MB/s'; '–' when it cannot be seen (-1)."""
    if n < 0:
        return "–"
    mb = n / 1e6
    if mb < 0.05:
        return "0 MB/s"
    tekst = f"{mb:.1f} MB/s" if mb < 10 else f"{mb:.0f} MB/s"
    return tekst.replace(".", ",") if TAAL == "nl" else tekst


def heat(kolom_soort: str, waarde: float) -> float:
    """How busy a cell is, 0..1 (see HEAT_*)."""
    if kolom_soort == "cpu":
        deel = waarde / HEAT_CPU
    elif kolom_soort == "memory":
        totaal = TOTAAL["geheugen"] or (16 << 30)
        deel = waarde / (totaal * HEAT_MEMORY)
    elif kolom_soort == "disk":
        deel = waarde / HEAT_DISK
    else:
        deel = 0.0
    return min(max(deel, 0.0), 1.0)


class HeatDelegate(QStyledItemDelegate):
    """Shades busy cells like the heat map in Windows Task Manager: the busier, the deeper the tint (amber, the colour
    BugOS uses for 'busy'). A cell without HEAT_ROLE is drawn as usual."""

    def paint(self, painter, option, index) -> None:  # noqa: D102
        deel = index.data(HEAT_ROLE)
        if isinstance(deel, (int, float)) and deel >= 0.02:
            kleur = QColor(K["let_op"])
            kleur.setAlphaF(0.07 + 0.38 * float(deel))
            painter.save()
            painter.fillRect(option.rect, kleur)
            painter.restore()
        super().paint(painter, option, index)


class ProcesModel(QAbstractTableModel):
    """Alle processen (bt.ProcesRegel). De eerste zes kolommen zijn de gewone weergave; 6-12 zijn er voor de
    geavanceerde weergave (status, threads, prioriteit, geheugen, schijf, opdrachtregel)."""

    KOLOMMEN = 13
    RECHTS = (1, 4, 5, 7, 9, 10, 11)

    @staticmethod
    def koppen() -> tuple[str, ...]:
        """De kolomkoppen. Elk als eigen t("..", "..") met twee vaste teksten: alleen zo vindt
        tools/collect-translations.py ze voor de vertalingen (t(*een_lijst) ziet hij niet)."""
        return (t("Naam", "Name"), t("Nummer", "Number"), t("Van", "Owner"), t("Hoort bij", "Part of"),
                t("Processor", "Processor"), t("Geheugen", "Memory"), t("Status", "Status"), t("Threads", "Threads"),
                t("Prioriteit", "Priority"), t("Geheugen (RSS)", "Memory (RSS)"), t("Eigen geheugen", "Private memory"),
                t("Schijf", "Disk"), t("Opdrachtregel", "Command line"))

    def __init__(self):
        super().__init__()
        self.regels: list[bt.ProcesRegel] = []
        self.heat = False   # shade busy cells (the advanced view)

    def rowCount(self, ouder=QModelIndex()) -> int:  # noqa: N802
        return 0 if ouder.isValid() else len(self.regels)

    def columnCount(self, ouder=QModelIndex()) -> int:  # noqa: N802
        return 0 if ouder.isValid() else self.KOLOMMEN

    def headerData(self, kolom, richting, rol=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if richting != Qt.Orientation.Horizontal or not 0 <= kolom < self.KOLOMMEN:
            return None
        if rol == Qt.ItemDataRole.DisplayRole:
            return self.koppen()[kolom]
        if rol == Qt.ItemDataRole.TextAlignmentRole:
            rechts = kolom in self.RECHTS
            return int((Qt.AlignmentFlag.AlignRight if rechts else Qt.AlignmentFlag.AlignLeft)
                       | Qt.AlignmentFlag.AlignVCenter)
        if rol == Qt.ItemDataRole.ToolTipRole:
            if kolom == 1:
                return t("Procesnummer (PID)", "Process number (PID)")
            if kolom == 5:
                return t("Bij je eigen processen: wat ze echt gebruiken. Bij andere: inclusief gedeeld geheugen.",
                         "For your own processes: what they really use. For others: including shared memory.")
            if kolom == 9:
                return t("Alles wat in het geheugen staat, ook wat gedeeld wordt met andere processen.",
                         "Everything in memory, including what is shared with other processes.")
            if kolom == 10:
                return t("Geheugen dat alleen dit proces gebruikt (alleen te zien bij je eigen processen).",
                         "Memory only this process uses (only visible for your own processes).")
            if kolom == 11:
                return t("Lezen en schrijven per seconde (alleen te zien bij je eigen processen).",
                         "Reading and writing per second (only visible for your own processes).")
        return None

    def tekst(self, r: bt.ProcesRegel, kolom: int) -> str:
        if kolom == 0:
            return r.naam
        if kolom == 1:
            return str(r.pid)
        if kolom == 2:
            return r.eigenaar
        if kolom == 3:
            return r.hoort_bij
        if kolom == 4:
            return procent_tekst(r.processor)
        if kolom == 5:
            return bt.maat(r.geheugen)
        if kolom == 6:
            return bt.state_text(r.staat)
        if kolom == 7:
            return str(r.threads) if r.threads else ""
        if kolom == 8:
            return bt.priority_text(bt.priority_level(r.nice))
        if kolom == 9:
            return bt.maat(r.rss) if r.rss else ""
        if kolom == 10:
            return bt.maat(r.private) if r.private >= 0 else "–"
        if kolom == 11:
            return rate_text(r.disk)
        return r.cmdline

    @staticmethod
    def sorteer(r: bt.ProcesRegel, kolom: int):
        return (r.naam.lower(), r.pid, r.eigenaar.lower(), r.hoort_bij.lower(), r.processor, r.geheugen,
                bt.state_text(r.staat).lower(), r.threads, r.nice, r.rss, r.private, r.disk, r.cmdline.lower())[kolom]

    def data(self, index, rol=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.regels):
            return None
        r, kolom = self.regels[index.row()], index.column()
        if rol == Qt.ItemDataRole.DisplayRole:
            return self.tekst(r, kolom)
        if rol == SORTEER_ROL:
            return self.sorteer(r, kolom)
        if rol == REGEL_ROL:
            return r
        if rol == HEAT_ROLE and self.heat:
            if kolom == 4:
                return heat("cpu", r.processor)
            if kolom == 5:
                return heat("memory", r.geheugen)
            if kolom == 11:
                return heat("disk", r.disk)
            return None
        if rol == Qt.ItemDataRole.TextAlignmentRole and kolom in self.RECHTS:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if rol == Qt.ItemDataRole.ForegroundRole:
            if kolom == 4 and r.processor >= 20:
                return QColor(K["let_op"])
            if r.beschermd:
                return QColor(K["tekst2"])
        if rol == Qt.ItemDataRole.FontRole and kolom == 4 and r.processor >= 20:
            f = QFont()
            f.setWeight(QFont.Weight.DemiBold)
            return f
        if rol == Qt.ItemDataRole.ToolTipRole:
            if kolom == KOLOM_COMMAND and r.cmdline:
                return r.cmdline
            # Op elke kolom (niet alleen de naam): waarom deze regel grijs is (C-17).
            extra = ""
            if r.beschermd:
                extra = (t(" · hoort bij BugOS: hier niet te beëindigen", " · part of BugOS: cannot be ended here")
                         if r.eigen else t(" · niet van jou: hier niet te beëindigen",
                                           " · not yours: cannot be ended here"))
            return f"{r.naam} · {r.pid}{extra}"
        return None

    def zet(self, regels: list[bt.ProcesRegel]) -> None:
        """Bijwerken op hun plek: weg wat weg is, de rest nieuwe getallen, nieuw achteraan. Een nummer met een
        andere starttijd is een ander proces (dan springt je keuze niet naar een ander programma)."""
        nieuw = {(r.pid, r.start): r for r in regels}
        i = len(self.regels) - 1
        while i >= 0:                                   # van achteren, in stukjes die aan elkaar zitten
            if (self.regels[i].pid, self.regels[i].start) in nieuw:
                i -= 1
                continue
            eind = i
            while i >= 0 and (self.regels[i].pid, self.regels[i].start) not in nieuw:
                i -= 1
            self.beginRemoveRows(QModelIndex(), i + 1, eind)
            del self.regels[i + 1:eind + 1]
            self.endRemoveRows()
        gezien = set()
        for j, r in enumerate(self.regels):
            sleutel = (r.pid, r.start)
            self.regels[j] = nieuw[sleutel]
            gezien.add(sleutel)
        if self.regels:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.regels) - 1, self.KOLOMMEN - 1))
        erbij = [r for sleutel, r in nieuw.items() if sleutel not in gezien]
        if erbij:
            self.beginInsertRows(QModelIndex(), len(self.regels), len(self.regels) + len(erbij) - 1)
            self.regels.extend(erbij)
            self.endInsertRows()


class ProcesFilter(QSortFilterProxyModel):
    """Zoeken (op naam, 'hoort bij' of het begin van het nummer) en 'Alleen van jou'."""

    def __init__(self):
        super().__init__()
        self.zoek = ""
        self.alleen_eigen = False
        self.in_command = False   # advanced view: also search the command line
        self.setSortRole(SORTEER_ROL)
        self.setSortCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setDynamicSortFilter(True)

    def zet_zoek(self, tekst: str) -> None:
        self.zoek = tekst.strip().lower()
        self.invalidateFilter()

    def zet_eigen(self, aan: bool) -> None:
        self.alleen_eigen = aan
        self.invalidateFilter()

    def filterAcceptsRow(self, rij: int, ouder) -> bool:  # noqa: N802
        bron = self.sourceModel()
        if not isinstance(bron, ProcesModel) or not 0 <= rij < len(bron.regels):
            return False
        r = bron.regels[rij]
        if self.alleen_eigen and not r.eigen:
            return False
        z = self.zoek
        return (not z or z in r.naam.lower() or z in r.hoort_bij.lower() or str(r.pid).startswith(z)
                or (self.in_command and len(z) >= 3 and z in r.cmdline.lower()))


class ProcesTabel(QTreeView):
    """De tabel van Details. Smal venster (of 150 %): eerst 'Hoort bij' weg, dan ook 'Van', zodat Processor en
    Geheugen altijd te zien zijn. In the advanced view more columns can be chosen (right-click the header) and busy
    cells are shaded."""

    def __init__(self, model: QSortFilterProxyModel):
        super().__init__()
        self.setObjectName("processen")
        self.setModel(model)
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setAlternatingRowColors(False)
        self.setSortingEnabled(True)
        self.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setItemDelegate(HeatDelegate(self))
        # D-16: een lange naam in het midden inkorten ('polkit-kde-…tion-agent-1'), niet aan het eind: het eind zegt
        # vaak juist welk ding het is ('-agent-1', '-helper'). De hele naam staat in de tooltip.
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.setAccessibleName(t("Alles wat draait", "Everything that is running"))
        kop = self.header()
        kop.setStretchLastSection(False)
        kop.setSectionsMovable(False)
        kop.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for kolom, breedte in enumerate(KOLOM_DETAILS):
            if breedte:
                kop.setSectionResizeMode(kolom, QHeaderView.ResizeMode.Fixed)
                kop.resizeSection(kolom, px(breedte))
        kop.setSectionResizeMode(KOLOM_COMMAND, QHeaderView.ResizeMode.Interactive)
        kop.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        kop.customContextMenuRequested.connect(self.kolom_menu)
        self.kolommen: tuple[int, ...] = DETAILS_BASIS   # which columns are switched on
        self.kiesbaar = False                            # the advanced view: columns can be chosen
        self.kolommen_gekozen = None                     # called with the new tuple after a choice (to remember it)
        self.setMinimumHeight(px(150))   # 1280x800 bij 150 %: dan past de pagina nog zonder te schuiven
        self.verberg_kolommen()

    def zet_kolommen(self, kolommen, kiesbaar: bool) -> None:
        """Which columns show (always with Name), and whether you can choose them (the advanced view)."""
        self.kolommen = tuple(sorted({0, *kolommen}))
        self.kiesbaar = kiesbaar
        kop = self.header()
        # The command line is long: when it shows, it gets the rest of the width, and Name a fixed width.
        if KOLOM_COMMAND in self.kolommen:
            kop.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
            kop.resizeSection(0, px(220))
            kop.setStretchLastSection(True)
        else:
            kop.setStretchLastSection(False)
            kop.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.verberg_kolommen()

    def kolom_menu(self, plek) -> None:
        """Right-click on the header (advanced view): switch columns on or off, like Windows."""
        if not self.kiesbaar:
            return
        menu = QMenu(self)
        koppen = ProcesModel.koppen()
        for kolom in range(1, ProcesModel.KOLOMMEN):
            actie = menu.addAction(koppen[kolom])
            actie.setCheckable(True)
            actie.setChecked(kolom in self.kolommen)
            actie.toggled.connect(lambda aan, k=kolom: self.wissel_kolom(k, aan))
        menu.popup(self.header().mapToGlobal(plek))

    def wissel_kolom(self, kolom: int, aan: bool) -> None:
        nieuw = set(self.kolommen) | {kolom} if aan else set(self.kolommen) - {kolom}
        self.zet_kolommen(nieuw, self.kiesbaar)
        if self.kolommen_gekozen is not None:
            self.kolommen_gekozen(self.kolommen)

    def verberg_kolommen(self) -> None:
        breed = self.viewport().width()
        for kolom in range(ProcesModel.KOLOMMEN):
            weg = kolom not in self.kolommen
            if kolom == 3 and not self.kiesbaar:
                weg = weg or breed < px(650)
            if kolom == 2 and not self.kiesbaar:
                weg = weg or breed < px(490)
            self.setColumnHidden(kolom, weg)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.verberg_kolommen()

    def sizeHint(self) -> QSize:  # noqa: N802
        """Niet hoger willen dan het minimum: de pagina geeft de tabel zelf alle ruimte die over is. (Een grotere
        wens liet de pagina op een klein scherm net een paar pixels schuiven.)"""
        return QSize(super().sizeHint().width(), self.minimumHeight())
