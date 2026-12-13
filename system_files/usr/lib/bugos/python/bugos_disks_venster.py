"""BugOS Disks: the window (started by /usr/bin/bugos-disks; the model and the safety rules are in bugos_disks.py).

Every drive is a card: its name, model, size, kind (NVMe SSD, hard disk, USB stick), health and what is on it; a bar
with its partitions and free space, like Disk Management in Windows; and per partition its name, filesystem, how full it
is and where it is open. The '…' buttons hold the actions. Every action that removes something asks first, in plain
words, and checks again right before it starts. The drive BugOS runs from can only be looked at.
"""

from __future__ import annotations

import os
import pwd
import shutil
import subprocess
import threading

import bugos_disks as bd
import bugos_games_drive as gd
from bugos_drives import (LINUX_FS, MAX_NAAM, Schijf, games_mounts, mooie_maat, niet_automatisch, udisks_reden,
                          zet_automatisch)
from bugos_files_schijven import EIGEN_HULP, kan_eigen_maken
from bugos_ui import (
    K, TINTEN, Chip, Kaart, Knop, Melding, label, lijn_icoon, menu_knop, pagina, px, ronde_knop, schuifbaar, start, t,
    vraag_ja, vraag_tekst,
)
from PySide6.QtCore import QObject, QPointF, QProcess, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QRadioButton, QVBoxLayout, QWidget,
)

# A colour per kind of partition (the bar and the dot in front of each row).
KLEUR_ROL = {
    "systeem": TINTEN["rood"], "boot": TINTEN["grijs"], "efi": TINTEN["grijs"], "msr": TINTEN["grijs"],
    "herstel": TINTEN["grijs"], "swap": TINTEN["grijs"], "windows": TINTEN["blauw"], "data": TINTEN["turkoois"],
    "lvm": TINTEN["paars"], "oud": TINTEN["paars"], "slot": TINTEN["oranje"], "leeg": TINTEN["geel"],
}


def kleur_van(d: bd.Deel | None, station: bd.Station | None = None) -> QColor:
    if d is None:
        return QColor(K["rand"])
    if d.rol == "data" and station is not None and station.inhoud == "oud_systeem":
        return QColor(TINTEN["paars"])
    return QColor(KLEUR_ROL.get(d.rol, TINTEN["turkoois"]))


def stip(kleur_: QColor, hol: bool = False) -> QIcon:
    beeld = QPixmap(48, 48)
    beeld.fill(Qt.GlobalColor.transparent)
    p = QPainter(beeld)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if hol:
        p.setPen(QPen(QColor(K["tekst3"]), 4))
        p.setBrush(Qt.BrushStyle.NoBrush)
    else:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(kleur_)
    p.drawRoundedRect(QRectF(10, 10, 28, 28), 7, 7)
    p.end()
    beeld.setDevicePixelRatio(2)
    return QIcon(beeld)


# ===================================================================== the bar ===

class Balk(QWidget):
    """The partitions of one drive side by side, each as wide as its share (at least a sliver, so a 600 MB EFI part
    next to 2 TB is still visible). Inside an open partition, the used part is darker. Click a piece to pick its row."""

    gekozen = Signal(int)

    def __init__(self, station: bd.Station):
        super().__init__()
        self.station = station
        self.stukken = bd.stukken(station)
        self.keuze = -1
        self.setMinimumHeight(px(40))
        self.setMaximumHeight(px(40))
        self.setMinimumWidth(px(200))
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(t(f"Indeling van {station.naam}", f"Partitions of {station.naam}"))

    def vakken(self) -> list[QRectF]:
        """The rectangle of each piece: proportional, with a minimum width (taken from the biggest pieces)."""
        if not self.stukken:
            return []
        breed = max(1.0, self.width() - 2.0)
        tussen = 3.0
        beschikbaar = breed - tussen * (len(self.stukken) - 1)
        totaal = sum(max(1, s[2]) for s in self.stukken) or 1
        minimum = min(px(14), beschikbaar / len(self.stukken))
        maten = [max(minimum, beschikbaar * max(1, s[2]) / totaal) for s in self.stukken]
        te_veel = sum(maten) - beschikbaar
        if te_veel > 0:
            groot = [i for i, m in enumerate(maten) if m > minimum]
            ruimte = sum(maten[i] - minimum for i in groot) or 1
            for i in groot:
                maten[i] -= te_veel * (maten[i] - minimum) / ruimte
        uit, x = [], 1.0
        for m in maten:
            uit.append(QRectF(x, 1, m, self.height() - 2))
            x += m + tussen
        return uit

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i, (vak, (soort, _begin, _maat, d)) in enumerate(zip(self.vakken(), self.stukken)):
            pad = QPainterPath()
            pad.addRoundedRect(vak, 7, 7)
            if soort == "vrij":
                p.setPen(QPen(QColor(K["tekst3"]), 1.4, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(pad)
            else:
                kleur_ = kleur_van(d, self.station)
                licht = QColor(kleur_)
                licht.setAlpha(90)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(licht)
                p.drawPath(pad)
                if d is not None and d.gebruikt is not None and d.grootte:
                    deel = min(1.0, d.gebruikt / max(1, (d.gebruikt + (d.vrij or 0)) or d.grootte))
                    p.save()
                    p.setClipPath(pad)
                    p.setBrush(kleur_)
                    p.drawRect(QRectF(vak.left(), vak.top(), vak.width() * deel, vak.height()))
                    p.restore()
                elif d is not None and not d.wortel:
                    p.setBrush(kleur_)
                    p.drawRect(QRectF(vak.left(), vak.bottom() - 4, vak.width(), 4).intersected(vak))
            if i == self.keuze:
                p.setPen(QPen(QColor(K["tekst"]), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(vak.adjusted(1, 1, -1, -1), 6, 6)
        p.end()

    def _bij(self, punt: QPointF) -> int:
        return next((i for i, v in enumerate(self.vakken()) if v.contains(punt)), -1)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        i = self._bij(e.position())
        if i >= 0:
            soort, _b, maat, d = self.stukken[i]
            tekst = t(f"Vrije ruimte · {mooie_maat(maat)}", f"Free space · {mooie_maat(maat)}") if soort == "vrij" \
                else f"{d.naam} · {d.fs_naam} · {mooie_maat(maat)}"
            self.setToolTip(tekst)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        i = self._bij(e.position())
        if i >= 0:
            self.keuze = i
            self.update()
            self.gekozen.emit(i)


# ===================================================================== a question with a format ===

class FormaatVraag(QDialog):
    """Choose a format and a name (format a partition, a new partition, erase a whole drive)."""

    def __init__(self, ouder: QWidget, titel_tekst: str, uitleg_tekst: str, ja: str, standaard_fs: str,
                 naam: str, gevaarlijk: bool = True):
        super().__init__(ouder)
        self.setWindowTitle(titel_tekst)
        self.setModal(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(12)
        lay.addWidget(label(titel_tekst, "kop3"))
        uitleg = label(uitleg_tekst, "sub")
        uitleg.setMaximumWidth(px(460))
        lay.addWidget(uitleg)
        self.groep = QButtonGroup(self)
        self.keuzes: dict[str, QRadioButton] = {}
        for fs, tekst in bd.formaten():
            knop = QRadioButton(tekst)
            self.groep.addButton(knop)
            self.keuzes[fs] = knop
            lay.addWidget(knop)
        (self.keuzes.get(standaard_fs) or next(iter(self.keuzes.values()), QRadioButton())).setChecked(True)
        lay.addWidget(label(t("Naam", "Name"), "klein"))
        self.naam = QLineEdit(naam)
        lay.addWidget(self.naam)
        self.fout = label("", "klein")
        self.fout.setStyleSheet(f"color: {K['fout']};")
        lay.addWidget(self.fout)
        knoppen = QHBoxLayout()
        knoppen.addStretch(1)
        nee = Knop(t("Annuleren", "Cancel"), "stil")
        nee.clicked.connect(self.reject)
        self.ja = Knop(ja, "hoofd")
        self.ja.clicked.connect(self._ok)
        knoppen.addWidget(nee)
        knoppen.addWidget(self.ja)
        lay.addLayout(knoppen)
        # Something you cannot undo: Enter by habit does nothing (like vraag_ja(enter_is_nee=True)).
        (nee if gevaarlijk else self.ja).setDefault(True)

    @property
    def fs(self) -> str:
        return next((fs for fs, k in self.keuzes.items() if k.isChecked()), "")

    def _ok(self) -> None:
        if not self.fs:
            self.fout.setText(t("Deze computer kan geen schijf formatteren.", "This computer cannot format a drive."))
            return
        if not bd.label_goed(self.fs, self.naam.text().strip()):
            self.fout.setText(t(f"Een naam van hoogstens {MAX_NAAM.get(self.fs, 11)} tekens, zonder /.",
                                f"A name of at most {MAX_NAAM.get(self.fs, 11)} characters, without /."))
            return
        self.accept()


def vraag_formaat(ouder, titel_tekst, uitleg_tekst, ja, standaard_fs, naam, gevaarlijk=True) -> tuple[str, str] | None:
    d = FormaatVraag(ouder, titel_tekst, uitleg_tekst, ja, standaard_fs, naam, gevaarlijk)
    if d.exec() != QDialog.DialogCode.Accepted:
        return None
    return d.fs, d.naam.text().strip()


# ===================================================================== health in the background ===

class GezondheidSein(QObject):
    klaar = Signal(str, object)   # the drive's path, bugos_disks.Gezondheid


# ===================================================================== the window ===

class Schijven(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("venster")
        self.setWindowTitle(t("Schijven", "Disks"))
        self.resize(px(900), px(760))
        self.lijst: list[bd.Station] = []
        self.gezondheid: dict[str, bd.Gezondheid] = {}
        self.bezig = False
        self.sein = GezondheidSein()
        self.sein.klaar.connect(self._gezondheid_binnen)

        buiten = QVBoxLayout(self)
        buiten.setContentsMargins(0, 0, 0, 0)
        buiten.setSpacing(0)
        self.menu = QMenu(self)
        self.menu.aboutToShow.connect(self.vul_menu)
        kop = QHBoxLayout()
        kop.setContentsMargins(14, 12, 14, 0)
        kop.setSpacing(8)
        kop.addWidget(menu_knop(self.menu))
        kop.addWidget(label(t("Schijven", "Disks"), "appnaam", wrap=False))
        kop.addStretch(1)
        ververs = ronde_knop("verversen", t("Opnieuw kijken", "Refresh"))
        ververs.clicked.connect(lambda _c=False: self.vul())
        kop.addWidget(ververs)
        buiten.addLayout(kop)
        self.melding = Melding()
        buiten.addWidget(self.melding)
        w, self.lay = pagina()
        buiten.addWidget(schuifbaar(w), 1)
        self.vul()

    # ------------------------------------------------------------------ menu
    def vul_menu(self) -> None:
        self.menu.clear()
        self.menu.addAction(lijn_icoon("verversen", "tekst", 18, gekozen=None), t("Opnieuw kijken", "Refresh"),
                            self.vul)
        self.menu.addAction(lijn_icoon("map", "tekst", 18, gekozen=None), t("Bestanden openen", "Open Files"),
                            lambda: start("bugos-files"))

    # ------------------------------------------------------------------ the page
    def vul(self) -> None:
        while self.lay.count():
            item = self.lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.lijst = bd.stations()
        self.lay.addWidget(label(t("Alle schijven in en aan je computer: hoe ze zijn ingedeeld, hoe gezond ze zijn, en "
                                   "wat je ermee kunt. De schijf waar BugOS op staat, kun je alleen bekijken.",
                                   "All drives in and on your computer: how they are split up, how healthy they are, "
                                   "and what you can do with them. The drive BugOS is on can only be looked at."),
                             "sub"))
        if not self.lijst:
            self.lay.addWidget(label(t("BugOS ziet geen schijven.", "BugOS sees no drives."), "sub"))
        for s in self.lijst:
            self.lay.addWidget(self.kaart(s))
        self.lay.addStretch(1)
        self.lees_gezondheid()

    def kaart(self, s: bd.Station) -> QWidget:
        kaart = Kaart(marge=18, ruimte=10)
        kaart.setObjectName(f"schijf:{s.pad}")
        boven = QHBoxLayout()
        boven.setSpacing(12)
        ic = QLabel()
        ic.setPixmap(lijn_icoon(s.icoon, "tekst", 28, gekozen=None).pixmap(28, 28))
        boven.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        tekst = QVBoxLayout()
        tekst.setSpacing(2)
        tekst.addWidget(label(s.naam, "kop3", wrap=False))
        regel = [mooie_maat(s.grootte), bd.soort_naam(s.soort)]
        if s.model and s.model != s.naam:
            regel.insert(0, s.model)
        if s.wat_erop:
            regel.append(s.wat_erop)
        tekst.addWidget(label(" · ".join(r for r in regel if r), "klein"))
        g = self.gezondheid.get(s.pad)
        gezond = label(g.regel if g else t("Gezondheid: even kijken…", "Health: checking…"), "klein")
        gezond.setObjectName("gezondheid")
        if g and g.uitleg:
            gezond.setToolTip(g.uitleg)
        tekst.addWidget(gezond)
        boven.addLayout(tekst, 1)
        if g and g.staat != "onbekend":
            boven.addWidget(Chip(g.woord, {"goed": "goed", "let_op": "let_op"}.get(g.staat, "fout")), 0,
                            Qt.AlignmentFlag.AlignTop)
        meer = ronde_knop("meer", t("Meer: wissen, gezondheid, veilig verwijderen…",
                                    "More: erase, health, safely remove…"))
        meer.clicked.connect(lambda _c=False, st=s, k=meer: self.station_menu(st).exec(
            k.mapToGlobal(k.rect().bottomLeft())))
        boven.addWidget(meer, 0, Qt.AlignmentFlag.AlignTop)
        kaart.lay.addLayout(boven)
        if s.inhoud == "oud_systeem":
            uitleg = label(t("Op deze schijf staat een oud systeem. Haal je oude bestanden eraf via 'Openen', of wis de "
                             "hele schijf met '…' en gebruik hem als extra opslag.",
                             "An old system is on this drive. Get your old files off it with 'Open', or erase the "
                             "whole drive with '…' and use it as extra storage."), "klein")
            kaart.lay.addWidget(uitleg)
        balk = Balk(s)
        kaart.lay.addWidget(balk)
        rijen: list[QWidget] = []
        for i, (soort, begin, maat, d) in enumerate(balk.stukken):
            rij = self.vrij_rij(s, begin, maat) if soort == "vrij" else self.deel_rij(s, d)
            rijen.append(rij)
            kaart.lay.addWidget(rij)
        balk.gekozen.connect(lambda i, r=rijen: r[i].setFocus() if 0 <= i < len(r) else None)
        return kaart

    def _rij(self, icoon: QIcon, titel: str, uitleg: str, rechts: list[QWidget]) -> QFrame:
        rij = QFrame()
        rij.setObjectName("deelrij")
        rij.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        rij.setAccessibleName(f"{titel}. {uitleg}")
        lay = QHBoxLayout(rij)
        lay.setContentsMargins(4, 2, 0, 2)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icoon.pixmap(QSize(18, 18)))
        lay.addWidget(ic)
        blok = QVBoxLayout()
        blok.setSpacing(0)
        blok.addWidget(label(titel, "rij", wrap=False))
        blok.addWidget(label(uitleg, "klein", wrap=False))
        lay.addLayout(blok, 1)
        for w in rechts:
            lay.addWidget(w)
        return rij

    def deel_rij(self, s: bd.Station, d: bd.Deel) -> QFrame:
        delen = [d.fs_naam, mooie_maat(d.grootte)]
        if d.wortel:
            if d.vrij is not None:
                delen.append(t(f"{mooie_maat(d.vrij)} vrij", f"{mooie_maat(d.vrij)} free"))
            delen.append(t(f"open in {d.wortel}", f"open in {d.wortel}"))
        elif d.op_slot:
            delen.append(t("op slot", "locked"))
        elif d.fs and d.rol not in ("swap", "lvm", "msr"):
            delen.append(t("dicht", "closed"))
        if d.games is not None:
            delen.append(gd.state_text())
        meer = ronde_knop("meer", t(f"Meer voor {d.naam}", f"More for {d.naam}"), klein=True)
        meer.clicked.connect(lambda _c=False, st=s, dl=d, k=meer: self.deel_menu(st, dl).exec(
            k.mapToGlobal(k.rect().bottomLeft())))
        rechts: list[QWidget] = []
        # A button for what holds files; start-up parts and BugOS itself only in the menu (nothing there for you).
        if d.rol not in ("efi", "boot", "systeem") and (
                d.wortel or (d.fs and not s.systeem and d.rol in ("data", "windows", "slot", "oud"))):
            open_knop = Knop(t("Openen", "Open"), "stil")
            open_knop.clicked.connect(lambda _c=False, st=s, dl=d: self.open_deel(st, dl))
            rechts.append(open_knop)
        rechts.append(meer)
        rij = self._rij(stip(kleur_van(d, s)), d.naam, " · ".join(delen), rechts)
        rij.setObjectName(f"deel:{d.pad}")
        return rij

    def vrij_rij(self, s: bd.Station, begin: int, maat: int) -> QFrame:
        knoppen: list[QWidget] = []
        if not s.systeem:
            nieuw = Knop(t("Nieuw deel…", "New partition…"), "stil")
            nieuw.clicked.connect(lambda _c=False, st=s, b=begin, m=maat: self.nieuw_deel(st, b, m))
            knoppen.append(nieuw)
        rij = self._rij(stip(QColor(), hol=True), t("Vrije ruimte", "Free space"),
                        t(f"{mooie_maat(maat)} nog niet in gebruik", f"{mooie_maat(maat)} not in use yet"), knoppen)
        rij.setObjectName(f"vrij:{s.pad}:{begin}")
        return rij

    # ------------------------------------------------------------------ health
    def lees_gezondheid(self) -> None:
        for s in self.lijst:
            if s.pad in self.gezondheid:
                continue

            def werk(st=s) -> None:
                try:
                    g = bd.lees_gezondheid(st)
                except Exception:  # noqa: BLE001  without udisks: unknown
                    g = bd.Gezondheid()
                try:
                    self.sein.klaar.emit(st.pad, g)
                except RuntimeError:
                    pass   # the window is already gone

            threading.Thread(target=werk, daemon=True).start()

    def _gezondheid_binnen(self, pad: str, g) -> None:
        self.gezondheid[pad] = g
        kaart = self.findChild(Kaart, f"schijf:{pad}")
        if kaart is not None:
            for lab in kaart.findChildren(QLabel, "gezondheid"):
                lab.setText(g.regel if g.staat != "onbekend" else t("Gezondheid: niet bekend", "Health: not known"))
                lab.setToolTip(g.uitleg)
            if g.staat != "onbekend" and not getattr(kaart, "_chip", None):
                boven = kaart.lay.itemAt(0).layout()
                chip = Chip(g.woord, {"goed": "goed", "let_op": "let_op"}.get(g.staat, "fout"))
                boven.insertWidget(boven.count() - 1, chip, 0, Qt.AlignmentFlag.AlignTop)
                kaart._chip = chip

    def volledig_rapport(self, s: bd.Station) -> None:
        if not shutil.which("pkexec") or not os.path.exists(bd.GEZONDHEID_HULP):
            self.melding.toon(t("Dat kan hier niet.", "That is not possible here."), "fout")
            return
        self.melding.toon(t("Het gezondheidsrapport lezen…", "Reading the health report…"), seconden=0)

        def klaar(_ok: bool, uitvoer: str) -> None:
            import json
            try:
                begin = uitvoer.index("{")
                g = bd.gezondheid_smartctl(json.loads(uitvoer[begin:uitvoer.rindex("}") + 1]))
            except ValueError:
                self.melding.toon(t("Het rapport kon niet gelezen worden.", "The report could not be read."), "fout")
                return
            self.gezondheid[s.pad] = g
            self.melding.toon(f"{s.naam}: {g.regel}" + (f". {g.uitleg}" if g.uitleg else ""),
                              {"goed": "goed", "let_op": "let_op"}.get(g.staat, "fout"), seconden=15)
            self._gezondheid_binnen(s.pad, g)

        self.draai([bd.rapport_opdracht(s)], klaar)

    # ------------------------------------------------------------------ menus
    def _actie(self, m: QMenu, ic: str, tekst: str, doe, aan: bool = True, kleur_: str = "tekst", tip: str = ""):
        a = m.addAction(lijn_icoon(ic, kleur_, 18, gekozen=None), tekst)
        a.triggered.connect(lambda _c=False, f=doe: f())
        a.setEnabled(aan and not self.bezig)
        if tip:
            a.setToolTip(tip)
        return a

    def station_menu(self, s: bd.Station) -> QMenu:
        m = QMenu(self)
        m.setToolTipsVisible(True)
        reden, oud = bd.wis_station_bezwaar(s.ruw)
        if not s.systeem and s.soort != "cd":
            tekst = t("Wissen en als extra opslag gebruiken…", "Erase and use as extra storage…") if oud else \
                t("Hele schijf wissen…", "Erase the whole drive…")
            self._actie(m, "prullenbak", tekst, lambda: self.wis_station(s), not reden or "nog dicht" in reden, "fout",
                        bd.bezwaar_uitleg(reden) if reden else "")
        if s.soort not in ("cd", "usb", "kaart"):
            self._actie(m, "hart", t("Volledig gezondheidsrapport…", "Full health report…"),
                        lambda: self.volledig_rapport(s), os.path.exists(bd.GEZONDHEID_HULP))
        if s.los and not s.systeem:
            m.addSeparator()
            self._actie(m, "uitwerpen", t("Veilig verwijderen", "Safely remove"), lambda: self.uitwerpen(s))
        return m

    def deel_menu(self, s: bd.Station, d: bd.Deel) -> QMenu:
        m = QMenu(self)
        m.setToolTipsVisible(True)
        beheer = bd.beheer_bezwaar(s.ruw, d.ruw)
        if d.wortel or d.fs:
            self._actie(m, "openen", t("Openen", "Open"), lambda: self.open_deel(s, d),
                        bool(d.wortel) or (not s.systeem and d.rol in ("data", "windows", "slot", "oud")))
        if d.wortel:
            self._actie(m, "uitwerpen", t("Sluiten", "Close"), lambda: self.sluit_deel(s, d), not beheer)
        if s.systeem:
            m.addSeparator()
            uitleg = m.addAction(t("BugOS draait van deze schijf: alleen bekijken", "BugOS runs from this drive: "
                                   "look only"))
            uitleg.setEnabled(False)
            return m
        m.addSeparator()
        gewoon = d.fs in MAX_NAAM and not d.op_slot and d.rol not in ("efi", "msr", "herstel")
        if gewoon:
            self._actie(m, "potlood", t("Naam wijzigen…", "Rename…"), lambda: self.hernoem(s, d), not beheer)
        if gewoon:
            self._actie(m, "vink", t("Controleren en repareren", "Check and repair"), lambda: self.repareer(s, d),
                        not beheer)
        schijf = Schijf(d.pad, d.naam, "intern", s.pad, d.fs_pad, wortel=d.wortel, fs=d.fs)
        if kan_eigen_maken(schijf):
            self._actie(m, "persoon", t("Van mij maken", "Make it mine"), lambda: self.maak_eigen(s, d), not beheer)
        if not s.los and d.uuid and d.fs and d.rol in ("data", "windows") and d.games is None:
            a = self._actie(m, "aan", t("Openen bij het inloggen", "Open at sign-in"),
                            lambda: self.wissel_automatisch(d), not beheer)
            a.setCheckable(True)
            a.setChecked(d.uuid not in niet_automatisch())
        # 'Use for games': a second drive inside the computer opens at startup and Steam may use it.
        if d.games is not None:
            m.addSeparator()
            uitleg = m.addAction(gd.state_text())
            uitleg.setEnabled(False)
            self._actie(m, "spel", t("Niet meer gebruiken voor games", "Stop using for games"),
                        lambda: self.stop_games(s, d))
        elif d.fs and d.rol == "data" and s.soort != "cd":
            reden = bd.games_bezwaar(s.ruw, d.ruw)
            self._actie(m, "spel", t("Gebruiken voor games…", "Use for games…"),
                        lambda: self.gebruik_voor_games(s, d), reden in ("", gd.NOT_LINUX),
                        tip=gd.refusal_text(reden) if reden else "")
        m.addSeparator()
        reden = bd.deel_bezwaar(s.ruw, d.ruw)
        mag = not reden or "nog dicht" in reden
        tip = bd.bezwaar_uitleg(reden) if reden and not mag else ""
        self._actie(m, "prullenbak", t("Formatteren…", "Format…"), lambda: self.formatteer(s, d), mag, "fout", tip)
        if s.tabel:
            self._actie(m, "kruis", t("Deel verwijderen…", "Delete partition…"), lambda: self.verwijder(s, d), mag,
                        "fout", tip)
        return m

    # ------------------------------------------------------------------ running commands
    def draai(self, stappen: list, klaar) -> None:
        """Run commands one after the other without freezing the window. A step can also be a check (a function
        without arguments): False stops the row there, like a command that fails. klaar(ok, output)."""
        rij = [x if callable(x) else list(x) for x in stappen]
        uitvoer: list[str] = []

        def volgende(ok: bool = True) -> None:
            if not ok:
                klaar(False, "".join(uitvoer))
                return
            if not rij:
                klaar(True, "".join(uitvoer))
                return
            stap = rij.pop(0)
            if callable(stap):
                try:
                    goed = bool(stap())
                except Exception:  # noqa: BLE001  a check that goes wrong is a 'no'
                    goed = False
                volgende(goed)
                return
            proces = QProcess(self)
            gedaan: list[bool] = []

            def af(code: int, status) -> None:
                if gedaan:
                    return
                gedaan.append(True)
                uitvoer.append(bytes(proces.readAllStandardOutput()).decode(errors="ignore")
                               + bytes(proces.readAllStandardError()).decode(errors="ignore"))
                proces.deleteLater()
                volgende(code == 0 and status == QProcess.ExitStatus.NormalExit)

            def fout(soort) -> None:
                if soort == QProcess.ProcessError.FailedToStart and not gedaan:
                    gedaan.append(True)
                    proces.deleteLater()
                    volgende(False)

            proces.finished.connect(af)
            proces.errorOccurred.connect(fout)
            proces.start(stap[0], stap[1:])

        volgende()

    def klus(self, stappen: list, bezig: str, gelukt: str, mislukt: str, na=None) -> None:
        """One action at a time, with a message before and after; afterwards the page is read again."""
        if self.bezig:
            return
        if not shutil.which("udisksctl") or not shutil.which("gdbus"):
            self.melding.toon(t("Dat kan hier niet.", "That is not possible here."), "fout")
            return
        self.bezig = True
        self.melding.toon(bezig, seconden=0)

        def klaar(ok: bool, uitvoer: str) -> None:
            self.bezig = False
            if not ok and "NotAuthorized" in uitvoer:
                tekst = t("Er is niets veranderd: daarvoor is het beheerderswachtwoord nodig.",
                          "Nothing was changed: this needs the administrator password.")
            else:
                tekst = gelukt if ok else mislukt
                reden = "" if ok else udisks_reden(uitvoer)
                if reden:
                    # The real reason as well (in udisks' own words): 'did not work' alone helps nobody.
                    tekst += "\n" + t(f"Reden: {reden}", f"Reason: {reden}")
            self.melding.toon(tekst, "goed" if ok else "fout", seconden=20 if not ok else 12)
            QTimer.singleShot(300, self.vul)
            if na is not None:
                na(ok)

        self.draai(stappen, klaar)

    def _nu(self, s: bd.Station, d: bd.Deel | None = None) -> tuple[dict | None, dict | None]:
        st = bd.lsblk_station(s.pad)
        return st, (bd.lsblk_deel(st, d.pad) if st is not None and d is not None else None)

    def _eerst_open(self, s: bd.Station, d: bd.Deel | None, daarna) -> bool:
        """A part inside the computer is still closed: BugOS first opens it (to see what is on it), then asks again.
        True if it started opening."""
        dicht = [x for x in ([d] if d is not None else s.delen)
                 if x is not None and not x.wortel and not x.op_slot and x.fs in LINUX_FS | {"ntfs", "vfat", "exfat"}
                 and x.rol not in ("boot", "efi", "swap")]
        if not dicht:
            return False
        self.klus([bd.open_stap(x) for x in dicht], t("Eerst openen, om te zien wat erop staat…",
                                                      "Opening it first, to see what is on it…"),
                  "", t("Openen lukte niet, dus er is niets veranderd.", "Opening did not work, so nothing was changed."),
                  na=lambda ok: QTimer.singleShot(400, daarna) if ok else None)
        return True

    # ------------------------------------------------------------------ actions
    def open_deel(self, s: bd.Station, d: bd.Deel) -> None:
        if d.wortel:
            start("bugos-files", d.wortel)
            return
        if self.bezig:
            return
        self.klus([bd.open_stap(d)], t(f"'{d.naam}' openen…", f"Opening '{d.naam}'…"),
                  t(f"'{d.naam}' is open.", f"'{d.naam}' is open."),
                  t(f"'{d.naam}' kon niet open.", f"'{d.naam}' could not be opened."),
                  na=lambda ok, st=s, dl=d: self._open_na(st, dl) if ok else None)

    def _open_na(self, s: bd.Station, d: bd.Deel) -> None:
        nu = bd.vind(bd.stations(), d.pad)[1]
        if nu is not None and nu.wortel:
            start("bugos-files", nu.wortel)

    def sluit_deel(self, s: bd.Station, d: bd.Deel) -> None:
        if bd.beheer_bezwaar(s.ruw, d.ruw):
            return
        self.klus(bd.dicht_stappen(d), t(f"'{d.naam}' sluiten…", f"Closing '{d.naam}'…"),
                  t(f"'{d.naam}' is dicht.", f"'{d.naam}' is closed."),
                  t(f"'{d.naam}' is nog bezig. Sluit wat erop openstaat en probeer het opnieuw.",
                    f"'{d.naam}' is still busy. Close what is open on it and try again."))

    def hernoem(self, s: bd.Station, d: bd.Deel) -> None:
        st, a = self._nu(s, d)
        if st is None or a is None or bd.beheer_bezwaar(st, a):
            return
        maximum = MAX_NAAM.get(d.fs, 11)
        naam = vraag_tekst(self, t("Naam wijzigen", "Rename"),
                           t(f"Nieuwe naam (hoogstens {maximum} tekens):", f"New name (at most {maximum} characters):"),
                           d.label)
        if not naam or not bd.label_goed(d.fs, naam.strip()):
            if naam:
                self.melding.toon(t(f"Hoogstens {maximum} tekens, zonder /.", f"At most {maximum} characters, "
                                    "without /."), "fout")
            return
        stappen = bd.dicht_stappen(d) + [bd.hernoem_stap(d, naam.strip())] + ([bd.open_stap(d)] if d.wortel else [])
        self.klus(stappen, t("Naam wijzigen…", "Renaming…"), t(f"De naam is nu '{naam.strip()}'.",
                                                               f"The name is now '{naam.strip()}'."),
                  t("Naam wijzigen lukte niet.", "Renaming did not work."))

    def repareer(self, s: bd.Station, d: bd.Deel) -> None:
        st, a = self._nu(s, d)
        if st is None or a is None or bd.beheer_bezwaar(st, a):
            return
        stappen = bd.dicht_stappen(d) + [bd.repareer_stap(d)] + ([bd.open_stap(d)] if d.wortel else [])
        self.klus(stappen, t(f"'{d.naam}' controleren en repareren…", f"Checking and repairing '{d.naam}'…"),
                  t(f"Klaar: '{d.naam}' is gecontroleerd en zo nodig gerepareerd.",
                    f"Done: '{d.naam}' was checked and repaired where needed."),
                  t(f"'{d.naam}' kon niet gecontroleerd worden. Je bestanden staan er nog.",
                    f"'{d.naam}' could not be checked. Your files are still on it."))

    def maak_eigen(self, s: bd.Station, d: bd.Deel) -> None:
        if not d.wortel or not shutil.which("pkexec") or not os.path.exists(EIGEN_HULP):
            self.melding.toon(t("Dat kan hier niet.", "That is not possible here."), "fout")
            return
        if not vraag_ja(self, t("Deze schijf van jou maken?", "Make this drive yours?"),
                        t(f"Dan kun je bestanden op '{d.naam}' zetten. Alleen de bovenste map wordt van jou; wat er al "
                          "op staat, blijft zoals het is. BugOS vraagt het beheerderswachtwoord.",
                          f"Then you can put files on '{d.naam}'. Only the top folder becomes yours; what is already "
                          "on it stays as it is. BugOS asks for the administrator password."),
                        t("Van mij maken", "Make it mine")):
            return
        self.klus([["pkexec", EIGEN_HULP, d.wortel]], t("Van jou maken…", "Making it yours…"),
                  t(f"Klaar: '{d.naam}' is van jou.", f"Done: '{d.naam}' is yours."),
                  t("Dat lukte niet: er is niets veranderd.", "That did not work: nothing was changed."))

    def wissel_automatisch(self, d: bd.Deel) -> None:
        aan = d.uuid in niet_automatisch()
        if zet_automatisch(d.uuid, aan):
            self.melding.toon(t(f"'{d.naam}' gaat voortaan vanzelf open als je inlogt.",
                                f"'{d.naam}' now opens by itself when you sign in.") if aan else
                              t(f"'{d.naam}' gaat niet meer vanzelf open als je inlogt.",
                                f"'{d.naam}' no longer opens by itself when you sign in."), "goed")
        else:
            self.melding.toon(t("Dat kon niet bewaard worden.", "That could not be saved."), "fout")

    # -------------------------------------------------- 'Use for games' (bugos_games_drive, bugos-drive-games)
    def _games_klus(self, stappen: list, bezig: str, na) -> None:
        """Like klus, but the message afterwards comes from na(ok, output) -> (text, kind): it needs the helper's
        output (the mount point, or why it said no)."""
        if self.bezig:
            return
        self.bezig = True
        self.melding.toon(bezig, seconden=0)

        def klaar(ok: bool, uitvoer: str) -> None:
            self.bezig = False
            try:
                tekst, soort = na(ok, uitvoer)
            except Exception:  # noqa: BLE001  working out the message must never leave the window 'busy'
                tekst, soort = gd.failed_text(uitvoer), "fout"
            self.melding.toon(tekst, soort, seconden=25)
            QTimer.singleShot(300, self.vul)

        self.draai(stappen, klaar)

    def gebruik_voor_games(self, s: bd.Station, d: bd.Deel) -> None:
        """'Use for games': opens at startup at /var/mnt/<name>, the top folder becomes yours (bugos-drive-games
        through pkexec), then Steam, Heroic and Lutris may use it (flatpak override, as you)."""
        if self.bezig:
            return
        st, a = self._nu(s, d)
        reden = gd.UNSUPPORTED if st is None or a is None else bd.games_bezwaar(st, a)
        if reden == gd.NOT_LINUX:
            # NTFS, exFAT or FAT: Steam needs a Linux format. Offer the format question (ext4 is the default there).
            if vraag_ja(self, t("Eerst wissen als Linux-schijf?", "Erase it as a Linux drive first?"),
                        gd.not_linux_text() + "\n\n" + t("Daarna kies je nog een keer 'Gebruiken voor games'.",
                                                         "Afterwards, choose 'Use for games' again."),
                        t("Wissen als Linux-schijf…", "Erase as a Linux drive…"), enter_is_nee=True):
                self.formatteer(s, d)
            return
        if reden:
            self.melding.toon(gd.refusal_text(reden), "fout", seconden=15)
            return
        if not shutil.which("pkexec") or not os.path.exists(gd.HELPER):
            self.melding.toon(t("Dat kan hier niet.", "That is not possible here."), "fout")
            return
        if not vraag_ja(self, *gd.use_question(d.naam)):
            return
        gebruiker = pwd.getpwuid(os.getuid()).pw_name

        def na(ok: bool, uitvoer: str) -> tuple[str, str]:
            if not ok:
                return gd.failed_text(uitvoer), "fout"
            regel = games_mounts().get(d.uuid)
            plek = gd.helper_mountpoint(uitvoer) or (regel.mountpoint if regel else "")
            return gd.done_text(plek, gd.grant(plek), gd.steam_running()), "goed"

        self._games_klus([["pkexec", gd.HELPER, "on", d.fs_pad or d.pad, gebruiker]],
                         t("Klaarzetten voor games…", "Getting it ready for games…"), na)

    def stop_games(self, s: bd.Station, d: bd.Deel) -> None:
        """'Stop using for games': the drive no longer opens at startup, the launchers lose the folder; the games stay
        on the drive, and it opens again for you (/run/media) like any other drive."""
        regel = d.games
        if self.bezig or regel is None:
            return
        if not regel.removable:
            self.melding.toon(gd.refusal_text(gd.NOT_OURS), "let_op", seconden=20)
            return
        if not shutil.which("pkexec") or not os.path.exists(gd.HELPER):
            self.melding.toon(t("Dat kan hier niet.", "That is not possible here."), "fout")
            return
        if not vraag_ja(self, *gd.stop_question()):
            return

        def na(ok: bool, uitvoer: str) -> tuple[str, str]:
            if not ok:
                return gd.failed_text(uitvoer), "fout"
            gd.grant(regel.mountpoint, aan=False)
            try:   # open it again for you, like any other drive (it may fail: then it is closed, and Open opens it)
                subprocess.run(["udisksctl", "mount", "-b", d.fs_pad or d.pad, "--no-user-interaction"],
                               capture_output=True, timeout=20)
            except (OSError, subprocess.SubprocessError):
                pass
            return gd.stopped_text(), "goed"

        self._games_klus([["pkexec", gd.HELPER, "off", regel.mountpoint]],
                         t("Stoppen met games op deze schijf…", "Stopping games on this drive…"), na)

    def uitwerpen(self, s: bd.Station) -> None:
        if not s.los or s.systeem:
            return
        self.klus(bd.uitwerp_stappen(s), t(f"'{s.naam}' veilig verwijderen…", f"Safely removing '{s.naam}'…"),
                  t(f"Je kunt '{s.naam}' er nu veilig uithalen.", f"You can now safely remove '{s.naam}'."),
                  t(f"'{s.naam}' is nog bezig. Sluit wat erop openstaat en probeer het opnieuw.",
                    f"'{s.naam}' is still busy. Close what is open on it and try again."))

    # -------------------------------------------------- what removes something (always asks, checks twice)
    def formatteer(self, s: bd.Station, d: bd.Deel, opnieuw: bool = False) -> None:
        self._deel_wissen(s, d, "formatteren", opnieuw)

    def verwijder(self, s: bd.Station, d: bd.Deel, opnieuw: bool = False) -> None:
        self._deel_wissen(s, d, "verwijderen", opnieuw)

    def _deel_wissen(self, s: bd.Station, d: bd.Deel, wat: str, opnieuw: bool) -> None:
        if self.bezig:
            return
        st, a = self._nu(s, d)
        reden = "niet (meer) gevonden" if st is None or a is None else bd.deel_bezwaar(st, a)
        if "nog dicht" in reden and not opnieuw:
            def nog_eens() -> None:
                nu_s, nu_d = bd.vind(bd.stations(), d.pad)
                if nu_s is not None and nu_d is not None:
                    self._deel_wissen(nu_s, nu_d, wat, True)
            if self._eerst_open(s, d, nog_eens):
                return
        if reden:
            self.melding.toon(bezwaar_tekst(reden), "fout", seconden=12)
            return
        voor = bd.identiteit(st)
        inhoud = t(f"'{d.naam}' ({mooie_maat(d.grootte)}, {d.fs_naam}) op {s.naam}",
                   f"'{d.naam}' ({mooie_maat(d.grootte)}, {d.fs_naam}) on {s.naam}")
        if wat == "formatteren":
            keuze = vraag_formaat(self, t("Formatteren?", "Format?"),
                                  t(f"Alles op {inhoud} wordt gewist. Dit kan niet ongedaan worden.",
                                    f"Everything on {inhoud} will be erased. This cannot be undone."),
                                  t("Alles wissen", "Erase everything"), "exfat" if s.los else "ext4",
                                  d.label[:11] or (t("USB-stick", "USB stick") if s.los else "Data"))
            if keuze is None:
                return
            fs, naam = keuze
            werk = bd.formatteer_stappen(d, fs, naam)
            gelukt = t(f"Klaar: '{naam}' is leeg.", f"Done: '{naam}' is empty.")
        else:
            if not vraag_ja(self, t("Deel verwijderen?", "Delete partition?"),
                            t(f"{inhoud} wordt verwijderd, met alles erop. Dit kan niet ongedaan worden. Daarna is het "
                              "vrije ruimte.", f"{inhoud} will be deleted, with everything on it. This cannot be "
                              "undone. Afterwards it is free space."),
                            t("Verwijderen", "Delete"), enter_is_nee=True):
                return
            werk = bd.verwijder_stappen(d)
            gelukt = t("Klaar: het deel is verwijderd.", "Done: the partition was deleted.")
            naam = ""
        # Asked: is it still the same drive, and may it still? Then close it, check once more, and only then the work.
        st2, a2 = self._nu(s, d)
        if st2 is None or a2 is None or bd.identiteit(st2) != voor or bd.deel_bezwaar(st2, a2):
            self.melding.toon(t("De schijf is veranderd. Er is niets gewist.", "The drive has changed. Nothing was "
                                "erased."), "fout")
            self.vul()
            return

        def laatste_controle() -> bool:
            nu, deel_nu = self._nu(s, d)
            return nu is not None and deel_nu is not None and bd.identiteit(nu) == voor and \
                not bd.deel_bezwaar(nu, deel_nu, na_dicht=True)

        self.klus(bd.dicht_stappen(d) + [laatste_controle] + werk,
                  t("Bezig… Dit duurt even.", "Working… This takes a moment."), gelukt,
                  t("Dat lukte niet. Er kan nog iets open zijn: sluit dat en probeer het opnieuw.",
                    "That did not work. Something may still be open: close it and try again."))

    def nieuw_deel(self, s: bd.Station, begin: int, maat: int) -> None:
        if self.bezig:
            return
        st, _ = self._nu(s)
        reden = "niet (meer) gevonden" if st is None else bd.nieuw_deel_bezwaar(st)
        if reden:
            self.melding.toon(bezwaar_tekst(reden), "fout")
            return
        voor = bd.identiteit(st)
        keuze = vraag_formaat(self, t("Nieuw deel", "New partition"),
                              t(f"BugOS maakt een nieuw deel van {mooie_maat(maat)} in de vrije ruimte van {s.naam}. "
                                "Wat er al op de schijf staat, blijft staan.",
                                f"BugOS makes a new partition of {mooie_maat(maat)} in the free space of {s.naam}. What "
                                "is already on the drive stays."), t("Maken", "Make"),
                              "exfat" if s.los else "ext4", t("USB-stick", "USB stick") if s.los else "Data",
                              gevaarlijk=False)
        if keuze is None:
            return
        fs, naam = keuze

        def controle() -> bool:
            nu, _ = self._nu(s)
            return nu is not None and bd.identiteit(nu) == voor and not bd.nieuw_deel_bezwaar(nu)

        self.klus([controle] + bd.nieuw_deel_stappen(s, begin, maat, fs, naam),
                  t("Een nieuw deel maken…", "Making a new partition…"),
                  t(f"Klaar: '{naam}' staat erop.", f"Done: '{naam}' is on it."),
                  t("Een nieuw deel maken lukte niet.", "Making a new partition did not work."))

    def wis_station(self, s: bd.Station, opnieuw: bool = False) -> None:
        if self.bezig:
            return
        st, _ = self._nu(s)
        reden, oud = ("niet (meer) gevonden", False) if st is None else bd.wis_station_bezwaar(st)
        if "nog dicht" in reden and not opnieuw:
            def nog_eens() -> None:
                nu_s = bd.vind(bd.stations(), s.pad)[0]
                if nu_s is not None:
                    self.wis_station(nu_s, True)
            if self._eerst_open(s, None, nog_eens):
                return
        if reden:
            self.melding.toon(bezwaar_tekst(reden), "fout", seconden=12)
            return
        voor = bd.identiteit(st)
        namen = ", ".join(f"'{d.naam}'" for d in s.delen) or t("niets", "nothing")
        if oud:
            titel_ = t("Het oude systeem wissen?", "Erase the old system?")
            uitleg = t(f"Op {s.naam} ({mooie_maat(s.grootte)}) staat een oud systeem ({s.systeem_naam or 'Linux'}). "
                       "Alles erop wordt gewist, ook de oude thuismap. Dit kan niet ongedaan worden. Daarna is het één "
                       "lege schijf voor je eigen bestanden, die vanzelf opengaat als je inlogt.",
                       f"An old system ({s.systeem_naam or 'Linux'}) is on {s.naam} ({mooie_maat(s.grootte)}). "
                       "Everything on it will be erased, also the old home folder. This cannot be undone. Afterwards "
                       "it is one empty drive for your own files, which opens by itself when you sign in.")
        else:
            titel_ = t("De hele schijf wissen?", "Erase the whole drive?")
            uitleg = t(f"Alles op {s.naam} ({mooie_maat(s.grootte)}) wordt gewist: {namen}. Dit kan niet ongedaan "
                       "worden.", f"Everything on {s.naam} ({mooie_maat(s.grootte)}) will be erased: {namen}. This "
                       "cannot be undone.")
        keuze = vraag_formaat(self, titel_, uitleg, t("Alles wissen", "Erase everything"),
                              "exfat" if s.los else "ext4", t("USB-stick", "USB stick") if s.los else "Data")
        if keuze is None:
            return
        fs, naam = keuze
        st2, _ = self._nu(s)
        if st2 is None or bd.identiteit(st2) != voor or bd.wis_station_bezwaar(st2)[0]:
            self.melding.toon(t("De schijf is veranderd. Er is niets gewist.", "The drive has changed. Nothing was "
                                "erased."), "fout")
            self.vul()
            return

        def laatste_controle() -> bool:
            nu, _ = self._nu(s)
            return nu is not None and bd.identiteit(nu) == voor and not bd.wis_station_bezwaar(nu, na_dicht=True)[0]

        dicht = [stap for d in s.delen for stap in bd.dicht_stappen(d)]
        self.klus(dicht + [laatste_controle] + bd.wis_station_stappen(s, fs, naam),
                  t("De schijf wissen… Dit duurt even.", "Erasing the drive… This takes a moment."),
                  t(f"Klaar: '{naam}' is leeg en klaar voor gebruik.", f"Done: '{naam}' is empty and ready to use."),
                  t("Wissen lukte niet. Er kan nog iets open zijn op de schijf: sluit dat en probeer het opnieuw.",
                    "Erasing did not work. Something may still be open on the drive: close it and try again."))


def bezwaar_tekst(reden: str) -> str:
    """A reason in plain words; for 'not found' too."""
    if "gevonden" in reden:
        return t("Die schijf is er niet meer. Er is niets veranderd.", "That drive is no longer there. Nothing was "
                 "changed.")
    if "besturingssysteem" in reden:
        return t("Op dit deel staat een systeem. Wis de hele schijf als je hem niet meer nodig hebt.",
                 "A system is on this partition. Erase the whole drive if you no longer need it.")
    if "opstart" in reden:
        return t("Dit deel is nodig om een systeem te starten. BugOS verandert het niet.",
                 "This partition is needed to start a system. BugOS does not change it.")
    if "cd" in reden:
        return t("Een cd of dvd kun je hier niet veranderen.", "You cannot change a CD or DVD here.")
    if "indeling" in reden:
        return t("Deze schijf heeft geen indeling. Wis de hele schijf om hem in gebruik te nemen.",
                 "This drive has no partition table. Erase the whole drive to start using it.")
    return bd.bezwaar_uitleg(reden)


def maak_venster() -> Schijven:
    return Schijven()


__all__ = ["Schijven", "Balk", "FormaatVraag", "maak_venster", "bezwaar_tekst", "kleur_van"]
