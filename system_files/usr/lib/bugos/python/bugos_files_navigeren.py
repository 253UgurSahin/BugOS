"""BugOS Bestanden: de zijbalk en het rondlopen door je mappen.

Jip-en-Janneke: links de vaste plekken en schijven, bovenin het pad (kruimels),
en de knoppen Terug, Vooruit en Omhoog. Dit is een stukje van het venster
(Bestanden in bugos_files_venster.py erft het). Het pad zelf (kruimel_delen en
vul_kruimels) deelt Bestanden met de BugOS-bestandskiezer (bugos_kiezer).
"""

from __future__ import annotations

import getpass

import os
from pathlib import Path

from bugos_base import button_text, is_damaged, visible_name
from bugos_ui import for_once, lijn_icoon, platte_tip, px, t, zet_label_icoon
from bugos_drives import NoAnswer, Schijf, andere_plekken, mooie_maat, schijven
from bugos_files_onderdelen import EXTRA_ROL
from bugos_files_plekken import (PAD_ROL, eigen_ruimte, plek_namen, plekken, schijf_van, thuis, vastgezet, zet_vast,
                                 zit_in)
from bugos_files_links import gone_text
from bugos_files_rows import WaitsForDrives
from bugos_files_silent import allowed, is_file, is_folder, is_there, real
from bugos_files_acties import prullenbak_inhoud
from bugos_files_drive import (DRIVE, beta_chip, drive_anchor, drive_folders, drive_name, drive_parent, drive_title,
                               is_drive, is_drive_level)
import bugos_files_programs as programs
import bugos_files_appdata as appdata
from bugos_files_appdata import APPDATA, appdata_folder_of, appdata_name, appdata_title, is_appdata
from PySide6.QtCore import QEvent, QModelIndex, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QFontMetrics, QPainter, QPen, QStandardItem
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget


# ================================================================ het pad (kruimels) ===
# Het pad bovenin ('Thuis › Documenten › Werk'): uitgerekend en passend gemaakt op één plek. Bestanden
# (Navigeren.bouw_pad hieronder) en de BugOS-bestandskiezer (bugos_kiezer) gebruiken allebei deze twee functies, zodat
# het inkorten (U272) en de namen voor de schermlezer (U281) overal hetzelfde werken. Dit stond eerst in bouw_pad zelf;
# het is precies zo hierheen verhuisd, zonder iets aan het gedrag van Bestanden te veranderen.

def kruimel_delen(huidig: Path, hier, drive: bool = False, kort: bool = True) -> list[tuple[str, Path]]:
    """De stukjes van het pad naar 'huidig': (naam, map) van links naar rechts.

    Van waar tellen we? Een open schijf ('hier', een bugos_drives.Schijf, of None), anders Thuis als de map daarin
    ligt, anders de hele computer. Meer dan vijf stukjes: de middelste worden één '…' (die opent de map ervoor).
    drive=True (Files): the rest of the system drive starts at 'System drive' and its folder there ('System drive /
    System / usr', 'System drive / Users'), see bugos_files_drive. A place in Programs reads from there, also in Home
    (a Steam game: 'System drive / Programs / Games / Portal 2'). Any other place in App data reads from Home:
    ~/.config is 'Home / App data / Settings' (bugos_files_appdata). The file chooser keeps 'Computer' and the real
    names. kort=False: every piece, never '…' (Up uses that: one piece back)."""
    delen: list[tuple[str, Path]] = []
    wortel_naam, wortel = t("Computer", "Computer"), Path("/")
    doel = None   # where the first piece of the rest goes when it is not the folder itself (a level of Programs)
    if hier:
        wortel_naam, wortel = hier.naam, Path(hier.wortel)
    if wortel == Path("/") and (huidig == thuis() or zit_in(huidig, thuis())):
        wortel_naam, wortel = t("Thuis", "Home"), thuis()
    if drive and not hier:
        anker = drive_anchor(huidig, programs_only=wortel != Path("/"))
        if anker is not None:
            stukken, wortel = anker
            delen = list(stukken[:-1])
            wortel_naam, doel = stukken[-1]
        elif wortel == thuis():
            f = appdata_folder_of(huidig)
            if f is not None:
                delen = [(wortel_naam, wortel), (appdata_name(), APPDATA)]
                wortel_naam, wortel = f.name, f.path
    delen.append((wortel_naam, doel or wortel))
    try:
        rest = real(huidig).relative_to(real(wortel)).parts
    except ValueError:
        rest = huidig.parts[1:]
    p = wortel
    namen = plek_namen()   # 'Pictures' heet in het pad 'Afbeeldingen', net als in de zijbalk
    for deel in rest:
        p = p / deel
        delen.append((namen.get(str(p)) or visible_name(deel), p))
    if kort and len(delen) > 5:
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
    proef.hide()                            # alleen om te meten, nooit in beeld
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
            zet_label_icoon(pijl, lijn_icoon("rechts", "tekst3", 14, gekozen=None), 14)
            lay.addWidget(pijl)
            nodig += 14
        if i == len(delen) - 1:   # de laatste krijgt wat er over is
            maxw = max(ruimte - sum(min(fm.horizontalAdvance(n), kort) + rand for n, _d in delen[:-1]) - rand,
                       px(60))
        else:
            maxw = kort
        zichtbaar = fm.elidedText(naam, Qt.TextElideMode.ElideMiddle, maxw)
        k = QPushButton(button_text(zichtbaar))   # een & in een mapnaam is geen sneltoets (U210)
        if zichtbaar != naam:
            k.setToolTip(platte_tip(naam))
        # Een schermlezer hoort de hele naam, ook als hij ingekort is; '…' zegt welke map hij opent (U281).
        k.setAccessibleName((doel.name or str(doel)) if naam == "…" else naam)   # the root has no name: '/'
        if naam == "…":
            k.setToolTip(platte_tip(str(doel)))
        k.setObjectName("kruimel")
        k.setProperty("laatste", "true" if i == len(delen) - 1 else "false")
        k.setProperty("pad", str(doel))   # the folder it opens: Files also drops dragged files there
        k.setCursor(Qt.CursorShape.PointingHandCursor)
        k.clicked.connect(lambda _=False, d=doel: ga_naar(d))
        lay.addWidget(k)        # (de layout hangt de knop meteen in het vak: dan geldt de stijl van #kruimel)
        k.ensurePolished()      # de stijl nu al toepassen, anders klopt sizeHint hieronder nog niet
        nodig += k.sizeHint().width()
    lay.addStretch(1)
    marge = lay.contentsMargins()
    return nodig + marge.left() + marge.right() + lay.spacing() * max(0, 2 * len(delen) - 2)


# ======================================================================= the path in the title bar (step 3) ===
# Files shows its path in the window's title bar (canvas step 3): 'Thuis / Documenten' at 12.5 px, the folders before
# the last in tekst3, a dim '/' between them, the folder you are in medium in tekst. Each piece is still a button (a
# click opens it, a drop puts files there); it shows a tile only under the mouse. The file chooser keeps the
# buttons of vul_kruimels above.

def _bar_kleur(naam: str):
    from PySide6.QtGui import QColor
    from bugos_ui import K
    return QColor(K[naam])


class TitleCrumb(QPushButton):
    """One folder of the path in the title bar, painted at the bar's 12.5 px (bugos_titlebar.draw_text)."""

    PAD = 4   # px on each side of the name: room for the tile under the mouse

    def __init__(self, tekst: str):
        super().__init__(tekst)
        self.setObjectName("kruimel")
        self.setFlat(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def laatste(self) -> bool:
        return self.property("laatste") == "true"

    def weight(self) -> int:
        from bugos_ui import TITLE_BAR
        return TITLE_BAR["title_weight"] if self.laatste() else 400

    def text_width(self) -> float:
        from bugos_titlebar import text_width
        return text_width(self.text().replace("&&", "&"), self.weight())

    def overshoot(self) -> float:
        """How much wider than its name (plus padding) the button is: it is rounded up to whole pixels."""
        return self.sizeHint().width() - 2 * px(self.PAD) - self.text_width()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(int(self.text_width() + 0.999) + 2 * px(self.PAD), px(26))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def event(self, e) -> bool:
        if e.type() in (QEvent.Type.DynamicPropertyChange, QEvent.Type.HoverEnter, QEvent.Type.HoverLeave):
            self.update()
        return super().event(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        from bugos_titlebar import draw_text
        from bugos_ui import ring_zichtbaar
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        onder = self.underMouse() or self.isDown()
        tegel = "accent_zacht" if self.property("drop") == "true" else ("knop" if onder else None)
        if tegel:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_bar_kleur(tegel))
            p.drawRoundedRect(r, px(6), px(6))
        if ring_zichtbaar(self):
            p.setPen(QPen(_bar_kleur("accent"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), px(5), px(5))
        kleur = "tekst" if self.laatste() or onder or tegel else "tekst3"
        draw_text(p, r.adjusted(px(self.PAD), 0, -px(self.PAD), 0), self.text().replace("&&", "&"), kleur,
                  self.weight())
        p.end()


class CrumbSlash(QWidget):
    """The '/' between two folders of the path in the title bar: 6 px from each name, dimmed (canvas step 3).

    overshoot: how much the folder before it was rounded up to whole pixels; the '/' moves back by that much, so the
    names land where the canvas has them (within a fraction of a pixel)."""

    def __init__(self, overshoot: float = 0.0):
        super().__init__()
        from bugos_titlebar import text_width
        self.links = px(6) - px(TitleCrumb.PAD) - overshoot
        self.breed = text_width("/", 400)
        self.setObjectName("kruimel_streep")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(round(self.links + self.breed + px(6) - px(TitleCrumb.PAD)), px(26))

    def paintEvent(self, _e) -> None:  # noqa: N802
        from bugos_titlebar import _meng, draw_text
        p = QPainter(self)
        # Halfway between tekst3 and the bar, like a button that is off (the canvas: #4A4F5B on dark).
        draw_text(p, QRectF(self.links, 0, self.breed + 1, self.height()), "/",
                  _meng(_bar_kleur("tekst3"), _bar_kleur("achter"), 0.5), 400)
        p.end()


def vul_balk_kruimels(lay: QHBoxLayout, delen: list[tuple[str, Path]], ga_naar, ruimte: int) -> None:
    """The path in the title bar: TitleCrumb pieces with a '/' between them in `lay`, together at most `ruimte` px
    wide. Too long: long names in the middle are shortened ('Geschie…stuk', the whole name as a tip) and more
    folders go behind '…', the last (where you are) stays whole as long as possible (U272), as in vul_kruimels."""
    from bugos_titlebar import text_width
    while lay.count():
        w = lay.takeAt(0).widget()
        if w:
            w.deleteLater()
    pad = 2 * px(TitleCrumb.PAD)
    streep = px(6) * 2 - pad + text_width("/", 400)
    kort, lang = px(110), max(ruimte // 2, px(140))

    def breed(naam: str, laatste: bool) -> float:
        from bugos_ui import TITLE_BAR
        return text_width(naam, TITLE_BAR["title_weight"] if laatste else 400)

    def breedte(lijst) -> float:
        return sum(min(breed(n, j == len(lijst) - 1), lang if j == len(lijst) - 1 else kort) + pad
                   for j, (n, _d) in enumerate(lijst)) + streep * (len(lijst) - 1)

    while breedte(delen) > ruimte and len(delen) > 2:
        if delen[1][0] == "…":
            if len(delen) <= 3:
                break
            delen = delen[:2] + delen[3:]
            delen[1] = ("…", delen[2][1].parent)
        else:
            delen = delen[:1] + [("…", delen[1][1])] + delen[2:]
    # A very narrow window: when even 'first / … / last' leaves the last name less than px(60) (and less than it
    # needs), only the last stays.
    while len(delen) > 1 and (ruimte - sum(min(breed(n, False), kort) + pad for n, _d in delen[:-1])
                              - streep * (len(delen) - 1) - pad - 2 * len(delen)) < min(px(60),
                                                                                         breed(delen[-1][0], True)):
        delen = delen[-1:]
    from bugos_titlebar import bar_font, TEXT_SCALE
    vorige: TitleCrumb | None = None
    for i, (naam, doel) in enumerate(delen):
        laatste = i == len(delen) - 1
        if vorige is not None:
            lay.addWidget(CrumbSlash(vorige.overshoot()))
        if laatste:   # the last one gets what is left (less 1 px per piece: each widget rounds its width up)
            maxw = max(ruimte - sum(min(breed(n, False), kort) + pad for n, _d in delen[:-1])
                       - streep * (len(delen) - 1) - pad - 2 * len(delen), px(30))
        else:
            maxw = kort
        from bugos_ui import TITLE_BAR
        fm = QFontMetrics(bar_font(TITLE_BAR["title_weight"] if laatste else 400))
        zichtbaar = fm.elidedText(naam, Qt.TextElideMode.ElideMiddle, int(maxw * TEXT_SCALE))
        k = TitleCrumb(button_text(zichtbaar))   # an & in a folder name is no shortcut (U210)
        if zichtbaar != naam:
            k.setToolTip(platte_tip(naam))
        # A screen reader hears the whole name, also when it is shortened; '…' says which folder it opens (U281).
        # The root has no name ('/'); a level of the System drive says its own ('Store apps').
        verborgen = (drive_name() if is_drive(doel) else appdata_name() if is_appdata(doel)
                     else programs.level_name(doel)) or doel.name or str(doel)
        k.setAccessibleName(verborgen if naam == "…" else naam)
        if naam == "…":
            k.setToolTip(platte_tip(verborgen if is_drive_level(doel) or is_appdata(doel) else str(doel)))
        k.setProperty("laatste", "true" if laatste else "false")
        k.setProperty("pad", str(doel))   # the folder it opens: Files also drops dragged files there
        k.setCursor(Qt.CursorShape.PointingHandCursor)
        k.clicked.connect(lambda _=False, d=doel: ga_naar(d))
        lay.addWidget(k)
        vorige = k
    lay.addStretch(1)   # the room after the names: a click there types a path


class Navigeren(WaitsForDrives):
    """Zijbalk en navigeren: een stukje van het venster Bestanden."""

    # ------------------------------------------------------------ zijbalk
    def vul_zijbalk(self, drives: list[Schijf] | None = None) -> None:
        """Vaste plekken, then 'Quick access' (folders you pinned), and 'Drives': the system drive, then USB sticks and
        other drives, each with its free space at the right (its size while it is not open).

        drives: what DriveWatch read in the background; without it they are read now."""
        self.look_if_there()
        if self.in_folder and self.model.folders.not_for_qt(str(self.huidig)):
            self.ga_naar(self.huidig, geschiedenis=False)
        if drives is None:
            self.apparaten.skip()
            drives = schijven()
        if isinstance(drives, NoAnswer):
            drives = [x for x in self.lijst_schijven if x.station]
        # Drives, then cloud and network drives that are mounted for you ('Cloud: OneDrive', 'Network: photos').
        oud, lijst = self.lijst_schijven, drives + andere_plekken()
        self.lijst_schijven = lijst
        vast = vastgezet()
        totaal, vrij = eigen_ruimte()
        sleutels = ([f"plek:{p[0]}:{p[1]}" for p in plekken()] + [f"vast:{p}" for p in vast] + [f"systeem|{totaal}"]
                    + [f"{x.apparaat}|{x.naam}|{x.wortel}|{x.op_slot}|{x.grootte}|{x.identity}" for x in lijst])
        if getattr(self, "_zijbalk_sleutels", None) == sleutels:
            self.show_free_space(totaal, vrij)
            return
        self._zijbalk_sleutels = sleutels
        # Stond je in een schijf die nu dicht is of eruit is gehaald? Dan terug naar Thuis.
        weg = None if not self.in_folder else schijf_van(self.huidig, oud)
        if weg and not any(x.wortel == weg.wortel for x in lijst):
            nog_er = any(x.apparaat == weg.apparaat for x in lijst)
            self.ga_naar(thuis(), geschiedenis=False)
            self.melding.toon(t(f"'{weg.naam}' is dichtgegaan.", f"'{weg.naam}' was closed.") if nog_er else
                              t(f"'{weg.naam}' is eruit gehaald.", f"'{weg.naam}' was removed."))
        self.zijbalk.clear()
        for sleutel, naam, ic, _pad in plekken():
            self.zijbalk.voeg_toe(f"lijn:{ic}", naam, f"plek:{sleutel}")
        if vast:
            self.zijbalk.voeg_kop(t("Snelle toegang", "Quick access"))
            for pad in vast:
                item = self.zijbalk.voeg_toe("lijn:map", visible_name(pad.name or str(pad)), f"vast:{pad}")
                item.setToolTip(platte_tip(str(pad)))
        self.zijbalk.voeg_kop(t("Schijven", "Drives"))
        # The drive BugOS itself is on (C: in Windows). 'This computer' (how the space is used) is now 'Storage', at
        # the bottom of the sidebar next to the trash: here are only the drives themselves.
        item = self.zijbalk.voeg_toe("lijn:systeemschijf", t("Systeemschijf", "System drive"), "systeem")
        for x in lijst:
            item = self.zijbalk.voeg_toe(f"lijn:{'slot' if x.op_slot else x.icoon}", x.naam, f"schijf:{x.apparaat}")
            item.setToolTip(platte_tip(self.schijf_uitleg(x)))
        self.show_free_space(totaal, vrij)
        self.markeer_zijbalk()
        if self.in_computer:
            self.vul_computer()
        elif not self.in_prullenbak:
            self.bouw_pad()

    def show_free_space(self, totaal: int, vrij: int) -> None:
        """At the right of each drive in the sidebar: how much is free, or its size while it is not open. Also without
        a new sidebar: the free space changes while you copy."""
        drives = {f"schijf:{x.apparaat}": x for x in self.lijst_schijven}
        for i in range(self.zijbalk.count()):
            item = self.zijbalk.item(i)
            key = item.data(Qt.ItemDataRole.UserRole)
            if key == "systeem" and totaal:
                words = t(f"{mooie_maat(vrij)} vrij", f"{mooie_maat(vrij)} free")
                item.setToolTip(platte_tip(t(f"BugOS, je apps en je eigen bestanden. {mooie_maat(vrij)} vrij van "
                                             f"{mooie_maat(totaal)}.", f"BugOS, your apps and your own files. "
                                             f"{mooie_maat(vrij)} free of {mooie_maat(totaal)}.")))
            elif x := drives.get(key):
                if x.vrij is not None:
                    words = t(f"{mooie_maat(x.vrij)} vrij", f"{mooie_maat(x.vrij)} free")
                else:   # ('USB stick (16 GB)' already says its size)
                    size = mooie_maat(x.grootte) if x.grootte else ""
                    words = "" if size in x.naam else size
            else:
                continue
            if (item.data(EXTRA_ROL) or "") != words:
                item.setData(EXTRA_ROL, words)

    @property
    def in_folder(self) -> bool:
        """Is a real folder open (not the trash, Storage or the System drive level)? Only there you can paste, make a
        new folder, search or drop into the open folder itself."""
        return not (self.in_prullenbak or self.in_computer or getattr(self, "in_drive", False))

    @property
    def here(self) -> Path:
        """The folder in the path at the top: what you make or paste goes there. In the columns that is the folder you are in, and not always the
        one of the first column (huidig)."""
        return getattr(self, "_kolom_pad", None) or self.huidig

    def markeer_zijbalk(self) -> None:
        self.zijbalk.clearSelection()
        self.bak_lijst.clearSelection()
        if self.in_prullenbak:
            self.bak_lijst.kies("prullenbak")
            return
        if self.in_computer:
            self.bak_lijst.kies("computer")
            return
        if self.in_drive:
            self.zijbalk.kies("plek:thuis" if is_appdata(self.drive_level) else "systeem")
            return
        beste, lengte = "", -1
        for sleutel, _n, _i, pad in plekken():
            if (self.huidig == pad or zit_in(self.huidig, pad)) and len(str(pad)) > lengte:
                beste, lengte = f"plek:{sleutel}", len(str(pad))
        hier = schijf_van(self.huidig, self.lijst_schijven)
        if hier and len(hier.wortel) > lengte:
            beste, lengte = f"schijf:{hier.apparaat}", len(hier.wortel)
        for pad in vastgezet():   # a pinned folder (or a folder in it): that one lights up, like in Windows
            if (self.huidig == pad or zit_in(self.huidig, pad)) and len(str(pad)) > lengte:
                beste, lengte = f"vast:{pad}", len(str(pad))
        if not beste:
            beste = "systeem"   # somewhere else on the system drive (/usr, /etc, the top)
        if beste:
            self.zijbalk.kies(beste)

    def schijf(self, apparaat: str) -> Schijf | None:
        return next((x for x in self.lijst_schijven if x.apparaat == apparaat), None)

    def zijbalk_klik(self, item) -> None:
        sleutel = item.data(Qt.ItemDataRole.UserRole) or ""
        if sleutel.startswith("plek:"):
            for s, _n, _i, pad in plekken():
                if f"plek:{s}" == sleutel:
                    if not is_there(pad):
                        pad.mkdir(parents=True, exist_ok=True)
                    self.ga_naar(pad)
        elif sleutel.startswith("vast:"):
            self.ga_naar(Path(sleutel[5:]))
        elif sleutel == "computer":
            self.open_computer()
        elif sleutel == "systeem":
            self.open_drive()   # the top of the system drive: Users, Programs, System (like C: in Windows)
        elif sleutel.startswith("schijf:"):
            gevonden = self.schijf(sleutel[7:])
            if gevonden:
                self.open_schijf(gevonden)

    def zijbalk_menu(self, punt) -> None:
        item = self.zijbalk.itemAt(punt)
        sleutel = (item.data(Qt.ItemDataRole.UserRole) or "") if item else ""
        if sleutel.startswith("vast:"):
            self.vast_menu(Path(sleutel[5:])).exec(self.zijbalk.mapToGlobal(punt))
            return
        gevonden = self.schijf(sleutel[7:]) if sleutel.startswith("schijf:") else None
        m = self.schijf_menu(gevonden) if gevonden is not None else for_once(self.new_menu())
        place = self.sidebar_place(item)
        if place is not None:
            if not m.isEmpty():
                m.addSeparator()
            self.tab_actions(lambda *a: self.add_action(m, *a), [place])
        if not m.isEmpty():
            m.exec(self.zijbalk.mapToGlobal(punt))

    def new_menu(self):
        from PySide6.QtWidgets import QMenu
        return QMenu(self)

    @staticmethod
    def add_action(m, icon: str, name: str, do) -> None:
        m.addAction(lijn_icoon(icon, "tekst", 18, gekozen=None), name).triggered.connect(lambda _c=False: do())

    def sidebar_place(self, item) -> Path | None:
        """What this row of the sidebar opens; None for a drive that is not open yet."""
        key = (item.data(Qt.ItemDataRole.UserRole) or "") if item is not None else ""
        if key in ("systeem", "computer", "prullenbak"):
            return {"systeem": DRIVE, "computer": Path("::computer"), "prullenbak": Path("::prullenbak")}[key]
        return self.sidebar_folder(item)

    def vast_menu(self, pad: Path):
        """Right-click on a pinned folder in the sidebar: open it, or unpin it."""
        from PySide6.QtWidgets import QMenu
        m = for_once(QMenu(self))
        a = m.addAction(lijn_icoon("map_open", "tekst", 18, gekozen=None), t("Openen", "Open"))
        a.triggered.connect(lambda _c=False, p=pad: self.ga_naar(p))
        self.tab_actions(lambda *a: self.add_action(m, *a), [pad])
        a = m.addAction(lijn_icoon("punaise", "tekst", 18, gekozen=None),
                        t("Losmaken uit Snelle toegang", "Unpin from Quick access"))
        a.triggered.connect(lambda _c=False, p=pad: self.zet_snel(p, False))
        return m

    def zet_snel(self, pad: Path, vast: bool = True) -> None:
        """Pin or unpin a folder (Quick access), and show it in the sidebar straight away."""
        if not zet_vast(pad, vast):
            self.melding.toon(t("Dat lukte niet: de lijst kon niet bewaard worden (is je computer vol?).",
                                "That did not work: the list could not be saved (is your computer full?)."), "fout")
            return
        self._zijbalk_sleutels = None
        self.vul_zijbalk()
        self.markeer_zijbalk()
        naam = pad.name or str(pad)
        self.melding.toon(t(f"'{naam}' staat nu in Snelle toegang, links in de zijbalk.",
                            f"'{naam}' is now in Quick access, in the sidebar on the left.") if vast else
                          t(f"'{naam}' is uit Snelle toegang gehaald. De map zelf blijft gewoon staan.",
                            f"'{naam}' was removed from Quick access. The folder itself stays."))

    # -------------------------------------------------------- navigeren
    def ga_naar(self, pad: Path, geschiedenis: bool = True) -> None:
        if is_drive_level(pad):   # System drive or a level of Programs: not a folder on disk (bugos_files_drive)
            self.open_drive(geschiedenis, Path(str(pad)))
            return
        if is_appdata(pad):   # App data in the home folder: not a folder on disk either (bugos_files_appdata)
            self.open_appdata(geschiedenis)
            return
        pad = Path(pad)
        if self.not_answering([pad], lambda _late: self.ga_naar(pad, geschiedenis)):
            return
        if is_file(pad):   # (Files was started with a file on a drive that was asleep: nothing could say yet what it is)
            self.ga_naar(pad.parent, geschiedenis)
            QTimer.singleShot(400, lambda: self.choose_soon(pad))
            return
        if not is_folder(pad):
            # Open voor een ander account (snel wisselen: de schijf hangt onder /run/media/<die naam>) (U387).
            delen = pad.parts
            if len(delen) > 3 and delen[1:3] in (("run", "media"),) and delen[3] != getpass.getuser():
                self.melding.toon(t(f"'{pad.name}' is geopend door {delen[3]}. Vraag die om hem veilig te verwijderen, "
                                    "en steek hem er dan opnieuw in.",
                                    f"'{pad.name}' was opened by {delen[3]}. Ask them to remove it safely, then plug it "
                                    "in again."), "let_op")
                return
            self.melding.toon(gone_text(pad), "fout")
            return
        if not allowed(pad, os.R_OK | os.X_OK):
            # Bijv. de thuismap van een ander account: niet 'deze map is leeg' laten zien (U510).
            self.melding.toon(t(f"In '{pad.name or pad}' mag je niet kijken.", f"You may not look in '{pad.name or pad}'."),
                              "let_op")
            return
        if is_damaged(str(pad)):
            # Qt cannot show what is in there. The folder above it says that, and has a button to repair the name (B479).
            self.ga_naar(next(p for p in pad.parents if not is_damaged(str(p))), geschiedenis)
            return
        andere_plek = not self.in_folder or pad != self.huidig
        if geschiedenis and andere_plek:
            self.terug_lijst.append(self.plek_nu())
            self.vooruit_lijst.clear()
        if andere_plek:
            self.wis_melding()   # (C-04) verversen (F5) in dezelfde map laat de melding wel staan
        self.in_prullenbak = self.in_computer = self.in_drive = False
        self.huidig = pad
        self.zoek.blockSignals(True)
        self.zoek.clear()
        self.zoek.blockSignals(False)
        self.sorteer.opens(str(pad))
        self.sort_for(pad)
        if self.lijst.model() is not self.sorteer:
            self.lijst.setModel(self.sorteer)
            self.lijst.selectionModel().selectionChanged.connect(lambda *_: self.ververs_staat())
        else:
            self.lijst.selectionModel().clear()  # niets uit de vorige map blijft gekozen
        bron = self.model.setRootPath(str(pad))
        self.lijst.setRootIndex(self.sorteer.mapFromSource(bron))
        self.lijst.scrollToTop()
        # The columns start at this folder too (a click in a column opens the next one beside it).
        self.kolommen.selectionModel().clear()
        self.kolommen.setRootIndex(self.sorteer.mapFromSource(bron))
        self.details.selectionModel().clear()
        self.details.setRootIndex(self.sorteer.mapFromSource(bron))
        self.details.scrollToTop()
        self.sorteer.leads_to(str(pad))
        self.voorbeelden.vergeet()
        self._kolom_pad = None
        self.bouw_pad()
        self.markeer_zijbalk()
        self.look_names()
        self.count_kinds()
        self.ververs_staat()
        self.look_if_there()

    def plek_nu(self) -> Path:
        """Waar zijn we? (voor de terug- en vooruitknop)"""
        if self.in_prullenbak:
            return Path("::prullenbak")
        if self.in_drive:
            return self.drive_level   # System drive, a level of Programs or App data
        return Path("::computer") if self.in_computer else self.huidig

    def open_drive(self, geschiedenis: bool = True, level: Path = DRIVE) -> None:
        """The top of the system drive, like C: in Windows: Users, Programs and System (the real root). Only a view
        in Files: each tile is the real folder behind it (bugos_files_drive). Tiles, like the trash.

        level: a level of Programs instead (Store apps, System apps, Games, Windows programs; bugos_files_programs),
        read again on every visit. Apps show their own name and icon; their tile opens the app's real folder."""
        level = Path(str(level))
        if not is_drive_level(level):
            level = DRIVE
        anders = not self.in_drive or str(self.drive_level) != str(level)
        if geschiedenis and anders:
            self.terug_lijst.append(self.plek_nu())
            self.vooruit_lijst.clear()
        if anders:
            self.wis_melding()   # (C-04)
        self.in_prullenbak = self.in_computer = False
        self.in_drive = True
        self.drive_level = level
        self.drive_model.clear()
        self.drive_apps = {}
        if is_drive(level):
            rijen = [programs.ProgramItem(f.key, f.name, f.path, sign=f.icon) for f in drive_folders()]
        else:
            programs.forget()   # the path at the top reads the places again too
            rijen = programs.level_items(level, fresh=True)
        for f in rijen:
            it = QStandardItem(f.name)
            it.setData(str(f.tile), PAD_ROL)
            it.setData(f.name, Qt.ItemDataRole.AccessibleTextRole)
            it.setData(f.sign, programs.TEKEN_ROL)
            if f.is_app:
                it.setData(programs.app_icon(f), programs.APP_ICON_ROL)
                self.drive_apps[str(f.tile)] = f
            if not is_drive_level(f.path):
                it.setToolTip(platte_tip(str(f.path)))
            it.setEditable(False)
            it.setDragEnabled(False)   # a view of the drive: nothing to drag away from here
            self.drive_model.appendRow(it)
        if self.lijst.model() is not self.drive_model:
            self.lijst.setModel(self.drive_model)
            self.lijst.selectionModel().selectionChanged.connect(lambda *_: self.ververs_staat())
        else:
            self.lijst.selectionModel().clear()
        self.lijst.setRootIndex(QModelIndex())
        self.lijst.scrollToTop()
        self.bouw_pad()
        self.markeer_zijbalk()
        self.ververs_staat()

    def open_appdata(self, geschiedenis: bool = True) -> None:
        """App data, the folder in your home folder with Settings, Data, Cache and Flatpak apps: the hidden folders
        where apps keep their things (bugos_files_appdata). A level like System drive: each tile is the real folder
        behind it, and the same rules hold (open it; nothing to copy, rename or delete here)."""
        anders = not self.in_drive or not is_appdata(self.drive_level)
        if geschiedenis and anders:
            self.terug_lijst.append(self.plek_nu())
            self.vooruit_lijst.clear()
        if anders:
            self.wis_melding()   # (C-04)
        self.in_prullenbak = self.in_computer = False
        self.in_drive, self.drive_level = True, APPDATA
        self.drive_model.clear()
        self.drive_apps = {}
        for f in appdata.appdata_folders():
            it = QStandardItem(f.name)
            it.setData(str(f.path), PAD_ROL)
            it.setData(f.name, Qt.ItemDataRole.AccessibleTextRole)
            it.setToolTip(platte_tip(str(f.path)))
            it.setEditable(False)
            it.setDragEnabled(False)
            self.drive_model.appendRow(it)
        if self.lijst.model() is not self.drive_model:
            self.lijst.setModel(self.drive_model)
            self.lijst.selectionModel().selectionChanged.connect(lambda *_: self.ververs_staat())
        else:
            self.lijst.selectionModel().clear()
        self.lijst.setRootIndex(QModelIndex())
        self.lijst.scrollToTop()
        self.bouw_pad()
        self.markeer_zijbalk()
        self.ververs_staat()

    def drive_app(self, pad) -> "programs.ProgramItem | None":
        """The app behind this tile of Store apps or System apps (None for a folder)."""
        if not self.in_drive:
            return None
        return getattr(self, "drive_apps", {}).get(str(pad))

    def open_program(self, app) -> None:
        """'Open app': start it, like the start menu."""
        if not programs.launch(app):
            self.melding.toon(t("Deze app openen lukte niet.", "Could not open this app."), "fout")

    def open_location(self, app) -> None:
        """'Open file location' (and a double-click): the app's real folder; for a system app with its program
        chosen, like Windows."""
        self.ga_naar(app.path)
        if app.select is not None and self.in_folder and self.huidig == app.path:
            for wacht in (300, 1200):   # the folder may still be loading (/usr/bin is big)
                QTimer.singleShot(wacht, lambda p=app.select: self.selecteer(p))

    def open_prullenbak(self, geschiedenis: bool = True) -> None:
        if geschiedenis and not self.in_prullenbak:
            self.terug_lijst.append(self.plek_nu())
            self.vooruit_lijst.clear()
        if not self.in_prullenbak:
            self.wis_melding()   # (C-04)
        self.in_prullenbak, self.in_computer, self.in_drive = True, False, False
        self.bak_model.clear()
        self.trash_items = prullenbak_inhoud()   # (one for each row; Qt cannot keep a damaged name in the row itself)
        for bestand, _info, herkomst in self.trash_items:
            # De echte naam (zoals Dolphin), niet die in de prullenbak ('Foto (2).jpg', of ingekort) (U086).
            it = QStandardItem(visible_name(herkomst.name if herkomst and herkomst.name else bestand.name))
            it.setData(str(bestand), PAD_ROL)
            it.setToolTip(platte_tip(t(f"Kwam uit: {herkomst.parent if herkomst else '?'}",
                                       f"Came from: {herkomst.parent if herkomst else '?'}")))
            it.setEditable(False)
            self.bak_model.appendRow(it)
        self.lijst.setModel(self.bak_model)
        self.lijst.setRootIndex(QModelIndex())
        self.lijst.selectionModel().selectionChanged.connect(lambda *_: self.ververs_staat())
        self.bouw_pad()
        self.markeer_zijbalk()
        self.ververs_staat()

    def terug(self) -> None:
        if not self.terug_lijst:
            return
        vorige = self.terug_lijst.pop()
        self.vooruit_lijst.append(self.plek_nu())
        self._spring(vorige)

    def vooruit(self) -> None:
        if not self.vooruit_lijst:
            return
        volgende = self.vooruit_lijst.pop()
        self.terug_lijst.append(self.plek_nu())
        self._spring(volgende)

    def _spring(self, doel: Path) -> None:
        if str(doel) == "::prullenbak":
            self.open_prullenbak(geschiedenis=False)
        elif str(doel) == "::computer":
            self.open_computer(geschiedenis=False)
        else:
            self.ga_naar(doel, geschiedenis=False)   # a folder, or the System drive level

    def omhoog(self) -> None:
        """Alt+Up: the piece of the path before this one, as the path at the top shows it. From the top of System or
        Users that is the System drive level, from an app's folder its level in Programs (Store apps), from Store
        apps Programs, from ~/.config (Settings) App data, and from App data your home folder; System drive itself is
        the top."""
        if self.in_drive:
            if is_appdata(self.drive_level):
                self.ga_naar(thuis())
            elif not is_drive(self.drive_level):
                self.ga_naar(programs.level_parent(self.drive_level))
            return
        if not self.in_folder:
            return
        delen = kruimel_delen(self.huidig, schijf_van(self.huidig, self.lijst_schijven), drive=True, kort=False)
        boven = delen[-2][1] if len(delen) > 1 else drive_parent(self.huidig)
        if str(boven) != str(self.huidig):
            self.ga_naar(boven)

    def plek_naam(self) -> str:
        """De naam die bovenin staat: het laatste stukje van het pad, of (zonder pad) de naam in de balk.

        Er is geen aparte grote titel meer; dit is dus wat de gebruiker ziet als 'waar ben ik'."""
        if not self.pad_vak.isHidden():
            # Uit de layout lezen (niet findChildren): oude kruimels staan dan al niet meer
            # in de layout, ook al heeft Qt ze nog niet echt opgeruimd (deleteLater).
            for i in range(self.pad_lay.count() - 1, -1, -1):
                w = self.pad_lay.itemAt(i).widget()
                if isinstance(w, QPushButton):
                    return w.accessibleName() or w.text()   # de hele naam, ook als hij ingekort is (U281)
            return ""
        return self.titel.text()

    def venster_titel(self) -> str:
        """place_title() of the place that is open."""
        return self.place_title(self.plek_nu())

    def place_title(self, place: Path) -> str:
        """The window title (title bar, Alt+Tab, the taskbar preview): the place alone, like File Explorer in
        Windows 11 (C-06). A fixed place has its name from the sidebar ('Home', 'Documents'), a USB stick its own
        name, anything else the name of the folder. The app's name does not follow it: the app icon on the left of
        the title bar says it is Files (and the taskbar shows the app's name from bugos-files.desktop)."""
        if str(place) == "::prullenbak":
            return t("Prullenbak", "Trash")
        if str(place) == "::computer":
            return t("Opslag", "Storage")
        if is_appdata(place):
            return appdata_name()
        if is_drive_level(place):
            return programs.level_name(place) or drive_name()
        naam = next((n for _s, n, _i, pad in plekken() if pad == place), None)
        if naam is None:
            hier = schijf_van(place, self.lijst_schijven)
            if hier is not None and Path(hier.wortel) == place:
                naam = hier.naam
        if naam is None and place != thuis():
            naam = appdata_title(place) or drive_title(place)   # 'Settings', 'System', 'Users'
        return naam or visible_name(place.name) or "/"

    def wis_melding(self) -> None:
        """Naar een andere plek: de melding van de vorige plek weg ('2 items gekopieerd' hoort niet bij een andere
        map, C-04). Behalve als er nog iets loopt (kopiëren met een knop 'Stoppen', een schijf die bezig is): die
        melding moet je blijven zien."""
        if (self.klus is not None and self.klus.isRunning()) or self.bezig:
            return
        self.melding.klok.stop()
        self.melding.hide()

    # ------------------------------------------------------ typing a path
    def start_path_edit(self) -> None:
        """Ctrl+L, Alt+D or a click next to the folder names: the path becomes a text field with the whole path,
        selected, like the address bar of the Windows Explorer. Not in the trash or Storage (they have no path); on the
        System drive level the field starts empty (it is not a folder on disk)."""
        if self.in_prullenbak or self.in_computer:
            return
        self.pad_invoer.setText("" if self.in_drive else str(self.here))
        self.pad_vak.hide()
        self.pad_invoer.show()
        self.pad_invoer.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.pad_invoer.selectAll()

    def cancel_path_edit(self) -> None:
        """Esc, or clicking elsewhere: the folder names come back."""
        if self.pad_invoer.isHidden():
            return
        had_focus = self.pad_invoer.hasFocus()
        self.pad_invoer.hide()
        self.pad_vak.setVisible(not self.in_prullenbak and not self.in_computer)
        self.bouw_pad()
        if had_focus:
            self.weergave().setFocus()

    def finish_path_edit(self) -> None:
        """Enter in the path field: go to that folder (~ is your home folder). A file: its folder, with the file
        chosen. A Windows path (C:\\Users, %APPDATA%, shell:downloads) goes to the same place on BugOS
        (bugos_files_windows_paths). Something that does not exist: say so, and leave the text so you can fix it."""
        from bugos_files_windows_paths import TRASH, UNKNOWN, windows_target
        tekst = self.pad_invoer.text()
        if tekst.strip().startswith("file://"):
            tekst = QUrl(tekst.strip()).toLocalFile() or tekst
        basis = self.here if not self.in_drive else thuis() if is_appdata(self.drive_level) else Path("/")
        if not is_there(basis / os.path.expanduser(tekst)):   # (a name can begin or end with a space)
            tekst = tekst.strip()
        if not tekst:
            self.cancel_path_edit()
            return
        doel = windows_target(tekst, basis)
        if doel is not None and not doel.is_absolute() and doel != UNKNOWN:
            # A level of Files (System drive, App data, ...) or the trash: no folder on disk.
            self.pad_invoer.hide()
            if doel == TRASH:
                self.open_prullenbak()
            else:
                self.ga_naar(doel)
            self.bouw_pad()
            self.weergave().setFocus()
            return
        if doel is not None:
            pad = doel   # (an unknown %NAME% or shell:name is no path: it does not exist, below)
        else:
            pad = basis / os.path.expanduser(tekst)
        def again(_late) -> None:
            if not self.pad_invoer.isHidden():
                self.finish_path_edit()

        if pad.is_absolute() and self.not_answering([pad], again):
            return
        is_map = pad.is_absolute() and is_folder(pad)
        if not is_map and not (pad.is_absolute() and is_there(pad)):
            self.melding.toon(t(f"'{tekst}' bestaat niet. Kijk of het goed getypt is.",
                                f"'{tekst}' does not exist. Check how it is typed."), "fout")
            self.pad_invoer.setFocus()
            return
        self.pad_invoer.hide()
        pad = Path(os.path.normpath(pad))
        if is_map:
            self.ga_naar(pad)
        else:
            self.ga_naar(pad.parent)
            QTimer.singleShot(300, lambda: self.choose_soon(pad))
        self.bouw_pad()
        self.weergave().setFocus()

    def pad_passend(self) -> None:
        """Na een andere breedte: het pad opnieuw passend maken (U272)."""
        if self.pad_vak.isVisible() and self.titlebar.left_zone.width() != getattr(self, "_pad_breedte", -1):
            self.bouw_pad()

    def pad_ruimte(self) -> int:
        """How wide the path in the title bar may be: from its start up to 8 px before the search field, minus the
        room to click next to it (PadVak) and the spacing the bar keeps after it for the (hidden) path field and
        title. vul_balk_kruimels shortens the names to fit."""
        zone = self.titlebar.left_zone
        lay = zone.layout()
        x = self.pad_vak.x() if self.pad_vak.x() > 0 else lay.contentsRect().x() + px(68)
        na = 0
        voorbij = False
        for i in range(lay.count()):
            item = lay.itemAt(i)
            if item.widget() is self.pad_vak:
                voorbij = True
            elif voorbij and item.spacerItem() is not None:
                na += item.spacerItem().sizeHint().width()
        return max(zone.width() - x - na - px(24), px(40))

    def bouw_pad(self) -> None:
        while self.pad_lay.count():
            w = self.pad_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        in_map = self.in_folder
        met_pad = in_map or self.in_drive   # the System drive level has a path too: 'System drive'
        bewerken = met_pad and not self.pad_invoer.isHidden()   # typing a path: the folder names stay away
        if not met_pad:
            self.pad_invoer.hide()
        self.pad_vak.setVisible(met_pad and not bewerken)
        self.titel.setVisible(not met_pad)
        self.zoek.setVisible(in_map)   # (search filters the open folder; the drive level has three folders)
        self.ververs_plak()
        toon = self.here if in_map else self.huidig
        hier = schijf_van(toon, self.lijst_schijven) if in_map else None
        self.uitwerp_knop.setVisible(bool(hier and hier.los))
        self.terug_knop.setEnabled(bool(self.terug_lijst))
        self.vooruit_knop.setEnabled(bool(self.vooruit_lijst))
        if not met_pad:
            # Geen pad hier (Prullenbak, Deze computer): de naam staat dan in de balk zelf,
            # op de plek van het pad, zodat je altijd bovenin ziet waar je bent.
            titel = t("Prullenbak", "Trash") if self.in_prullenbak else t("Opslag", "Storage")
            self.titel.setText(titel)
            self.setWindowTitle(self.venster_titel())
            self.tab_follows()
            self.pas_knoppen()   # andere knoppen bovenin: opnieuw kijken welke woorden passen (C-03)
            return
        self.setWindowTitle(self.venster_titel())
        self.tab_follows()
        self.zoek.setPlaceholderText(t("Zoeken in {map}", "Search {map}").format(map=self.venster_titel()))
        self.pas_knoppen()
        # Van waar tellen we (Thuis, een schijf of de hele computer), en de kruimels passend in de balk (U272/U281).
        # Dat staat bovenin dit bestand (kruimel_delen, vul_kruimels), zodat de BugOS-bestandskiezer (bugos_kiezer)
        # precies hetzelfde pad bouwt. De breedte onthouden we hier: pad_passend bouwt het pad alleen opnieuw als die
        # verandert.
        self._pad_breedte = self.titlebar.left_zone.width()
        if self.in_drive and is_appdata(self.drive_level):
            delen = [(t("Thuis", "Home"), thuis()), (appdata_name(), APPDATA)]
        elif self.in_drive:
            delen = programs.level_crumbs(self.drive_level)
        else:
            delen = kruimel_delen(toon, hier, drive=True)
        ruimte = self.pad_ruimte()
        chip = None
        if self.in_drive:
            # Beta while the System drive level, Programs and App data are new: a pill after the path on these
            # levels (only there, so a long path below them keeps all its room).
            chip = appdata.beta_chip() if is_appdata(self.drive_level) else beta_chip()
            ruimte = max(ruimte - chip.sizeHint().width() - px(8), px(40))
        vul_balk_kruimels(self.pad_lay, delen, self.ga_naar, ruimte)
        if chip is not None:
            self.pad_lay.insertSpacing(self.pad_lay.count() - 1, px(8))
            self.pad_lay.insertWidget(self.pad_lay.count() - 1, chip, 0, Qt.AlignmentFlag.AlignVCenter)
        self.crumbs_as_targets()   # drop files on a piece of the path, like Windows (bugos_files_move)
