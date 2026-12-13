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

from bugos_ui import lijn_icoon, platte_tip, px, t
from bugos_drives import Schijf, andere_plekken, mooie_maat, schijven
from bugos_files_onderdelen import EXTRA_ROL
from bugos_files_plekken import (HERKOMST_ROL, INFO_ROL, PAD_ROL, eigen_ruimte, plek_namen, plekken, schijf_van, thuis,
                                 vastgezet, zet_vast, zit_in)
from bugos_files_acties import prullenbak_inhoud
from PySide6.QtCore import QModelIndex, Qt, QTimer, QUrl
from PySide6.QtGui import QFontMetrics, QStandardItem
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton


# ================================================================ het pad (kruimels) ===
# Het pad bovenin ('Thuis › Documenten › Werk'): uitgerekend en passend gemaakt op één plek. Bestanden
# (Navigeren.bouw_pad hieronder) en de BugOS-bestandskiezer (bugos_kiezer) gebruiken allebei deze twee functies, zodat
# het inkorten (U272) en de namen voor de schermlezer (U281) overal hetzelfde werken. Dit stond eerst in bouw_pad zelf;
# het is precies zo hierheen verhuisd, zonder iets aan het gedrag van Bestanden te veranderen.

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
    namen = plek_namen()   # 'Pictures' heet in het pad 'Afbeeldingen', net als in de zijbalk
    for deel in rest:
        p = p / deel
        delen.append((namen.get(str(p), deel), p))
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
        k.setProperty("pad", str(doel))   # the folder it opens: Files also drops dragged files there
        k.setCursor(Qt.CursorShape.PointingHandCursor)
        k.clicked.connect(lambda _=False, d=doel: ga_naar(d))
        lay.addWidget(k)        # (de layout hangt de knop meteen in het vak: dan geldt de stijl van #kruimel)
        k.ensurePolished()      # de stijl nu al toepassen, anders klopt sizeHint hieronder nog niet
        nodig += k.sizeHint().width()
    lay.addStretch(1)
    marge = lay.contentsMargins()
    return nodig + marge.left() + marge.right() + lay.spacing() * max(0, 2 * len(delen) - 2)


class Navigeren:
    """Zijbalk en navigeren: een stukje van het venster Bestanden."""

    # ------------------------------------------------------------ zijbalk
    def vul_zijbalk(self) -> None:
        """Vaste plekken, then 'Quick access' (folders you pinned), and 'Drives': the system drive, then USB sticks and
        other drives, each with its size at the right (so two drives with almost the same name can be told apart)."""
        # Drives, then cloud and network drives that are mounted for you ('Cloud: OneDrive', 'Network: photos').
        oud, lijst = self.lijst_schijven, schijven() + andere_plekken()
        self.lijst_schijven = lijst
        vast = vastgezet()
        totaal, vrij = eigen_ruimte()
        sleutels = ([f"plek:{p[0]}:{p[1]}" for p in plekken()] + [f"vast:{p}" for p in vast] + [f"systeem|{totaal}"]
                    + [f"{x.apparaat}|{x.naam}|{x.wortel}|{x.op_slot}|{x.grootte}" for x in lijst])
        if getattr(self, "_zijbalk_sleutels", None) == sleutels:
            return
        self._zijbalk_sleutels = sleutels
        # Stond je in een schijf die nu dicht is of eruit is gehaald? Dan terug naar Thuis.
        weg = None if self.in_prullenbak or self.in_computer else schijf_van(self.huidig, oud)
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
                item = self.zijbalk.voeg_toe("lijn:map", pad.name or str(pad), f"vast:{pad}")
                item.setToolTip(str(pad))
        self.zijbalk.voeg_kop(t("Schijven", "Drives"))
        # The drive BugOS itself is on (C: in Windows). 'This computer' (how the space is used) is now 'Storage', at
        # the bottom of the sidebar next to the trash: here are only the drives themselves.
        item = self.zijbalk.voeg_toe("lijn:systeemschijf", t("Systeemschijf", "System drive"), "systeem")
        if totaal:
            item.setData(EXTRA_ROL, mooie_maat(totaal))
            item.setToolTip(platte_tip(t(f"BugOS, je apps en je eigen bestanden. {mooie_maat(vrij)} vrij van "
                                         f"{mooie_maat(totaal)}.", f"BugOS, your apps and your own files. "
                                         f"{mooie_maat(vrij)} free of {mooie_maat(totaal)}.")))
        for x in lijst:
            item = self.zijbalk.voeg_toe(f"lijn:{'slot' if x.op_slot else x.icoon}", x.naam, f"schijf:{x.apparaat}")
            item.setToolTip(platte_tip(self.schijf_uitleg(x)))
            maat = mooie_maat(x.grootte) if x.grootte else ""
            if maat and maat not in x.naam:   # 'USB stick (16 GB)' already says it
                item.setData(EXTRA_ROL, maat)
        self.markeer_zijbalk()
        if self.in_computer:
            self.vul_computer()
        elif not self.in_prullenbak:
            self.bouw_pad()

    def markeer_zijbalk(self) -> None:
        self.zijbalk.clearSelection()
        self.bak_lijst.clearSelection()
        if self.in_prullenbak:
            self.bak_lijst.kies("prullenbak")
            return
        if self.in_computer:
            self.bak_lijst.kies("computer")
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
                    pad.mkdir(parents=True, exist_ok=True)
                    self.ga_naar(pad)
        elif sleutel.startswith("vast:"):
            self.ga_naar(Path(sleutel[5:]))
        elif sleutel == "computer":
            self.open_computer()
        elif sleutel == "systeem":
            self.ga_naar(Path("/"))   # the whole system drive, from the top (like C: in Windows)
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
        if gevonden is None:
            return
        self.schijf_menu(gevonden).exec(self.zijbalk.mapToGlobal(punt))

    def vast_menu(self, pad: Path):
        """Right-click on a pinned folder in the sidebar: open it, or unpin it."""
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        a = m.addAction(lijn_icoon("map_open", "tekst", 18, gekozen=None), t("Openen", "Open"))
        a.triggered.connect(lambda _c=False, p=pad: self.ga_naar(p))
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
        pad = Path(pad)
        try:
            is_map = pad.is_dir()
        except PermissionError:
            is_map = False
        if not is_map:
            # Open voor een ander account (snel wisselen: de schijf hangt onder /run/media/<die naam>) (U387).
            delen = pad.parts
            if len(delen) > 3 and delen[1:3] in (("run", "media"),) and delen[3] != getpass.getuser():
                self.melding.toon(t(f"'{pad.name}' is geopend door {delen[3]}. Vraag die om hem veilig te verwijderen, "
                                    "en steek hem er dan opnieuw in.",
                                    f"'{pad.name}' was opened by {delen[3]}. Ask them to remove it safely, then plug it "
                                    "in again."), "let_op")
                return
            self.melding.toon(t(f"De map '{pad.name}' bestaat niet (meer).", f"The folder '{pad.name}' does not exist."), "fout")
            return
        if not os.access(pad, os.R_OK | os.X_OK):
            # Bijv. de thuismap van een ander account: niet 'deze map is leeg' laten zien (U510).
            self.melding.toon(t(f"In '{pad.name or pad}' mag je niet kijken.", f"You may not look in '{pad.name or pad}'."),
                              "let_op")
            return
        andere_plek = self.in_prullenbak or self.in_computer or pad != self.huidig
        if geschiedenis and andere_plek:
            self.terug_lijst.append(self.plek_nu())
            self.vooruit_lijst.clear()
        if andere_plek:
            self.wis_melding()   # (C-04) verversen (F5) in dezelfde map laat de melding wel staan
        self.in_prullenbak = self.in_computer = False
        self.huidig = pad
        self.zoek.blockSignals(True)
        self.zoek.clear()
        self.zoek.blockSignals(False)
        self.sorteer.zet_zoek("")
        self.sorteer.wortel = str(pad)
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
        self.voorbeelden.vergeet()
        self._kolom_pad = None
        self.bouw_pad()
        self.markeer_zijbalk()
        self.ververs_staat()

    def plek_nu(self) -> Path:
        """Waar zijn we? (voor de terug- en vooruitknop)"""
        if self.in_prullenbak:
            return Path("::prullenbak")
        return Path("::computer") if self.in_computer else self.huidig

    def open_prullenbak(self, geschiedenis: bool = True) -> None:
        if geschiedenis and not self.in_prullenbak:
            self.terug_lijst.append(self.plek_nu())
            self.vooruit_lijst.clear()
        if not self.in_prullenbak:
            self.wis_melding()   # (C-04)
        self.in_prullenbak, self.in_computer = True, False
        self.bak_model.clear()
        for bestand, info, herkomst in prullenbak_inhoud():
            # De echte naam (zoals Dolphin), niet die in de prullenbak ('Foto (2).jpg', of ingekort) (U086).
            it = QStandardItem(herkomst.name if herkomst and herkomst.name else bestand.name)
            it.setData(str(bestand), PAD_ROL)
            it.setData(str(info), INFO_ROL)
            it.setData(str(herkomst or ""), HERKOMST_ROL)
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
            self.ga_naar(doel, geschiedenis=False)

    def omhoog(self) -> None:
        if not self.in_prullenbak and not self.in_computer and self.huidig.parent != self.huidig:
            self.ga_naar(self.huidig.parent)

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
        """De titel van het venster (in de taakbalk en Alt+Tab), altijd '<plek> - Bestanden' (C-06).

        Vroeger heette je thuismap naar je loginnaam ('test - Bestanden') en de Prullenbak en Deze computer zonder
        '- Bestanden'. Nu: een vaste plek met de naam uit de zijbalk ('Thuis', 'Documenten'), een USB-stick met
        zijn eigen naam, en anders de naam van de map."""
        app = t("Bestanden", "Files")
        if self.in_prullenbak:
            return f"{t('Prullenbak', 'Trash')} - {app}"
        if self.in_computer:
            return f"{t('Opslag', 'Storage')} - {app}"
        naam = next((n for _s, n, _i, pad in plekken() if pad == self.huidig), None)
        if naam is None:
            hier = schijf_van(self.huidig, self.lijst_schijven)
            if hier is not None and Path(hier.wortel) == self.huidig:
                naam = hier.naam
        return f"{naam or self.huidig.name or '/'} - {app}"

    def wis_melding(self) -> None:
        """Naar een andere plek: de melding van de vorige plek weg ('2 dingen gekopieerd' hoort niet bij een andere
        map, C-04). Behalve als er nog iets loopt (kopiëren met een knop 'Stoppen', een schijf die bezig is): die
        melding moet je blijven zien."""
        if (self.klus is not None and self.klus.isRunning()) or self.bezig:
            return
        self.melding.klok.stop()
        self.melding.hide()

    # ------------------------------------------------------ typing a path
    def start_path_edit(self) -> None:
        """Ctrl+L, Alt+D or a click next to the folder names: the path becomes a text field with the whole path,
        selected, like the address bar of the Windows Explorer. Not in the trash or Storage (they have no path)."""
        if self.in_prullenbak or self.in_computer:
            return
        self.pad_invoer.setText(str(self.huidig))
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
        chosen. Something that does not exist: say so, and leave the text so you can fix it."""
        tekst = self.pad_invoer.text().strip()
        if not tekst:
            self.cancel_path_edit()
            return
        if tekst.startswith("file://"):
            tekst = QUrl(tekst).toLocalFile() or tekst
        pad = Path(os.path.expanduser(tekst))
        if not pad.is_absolute():
            pad = self.huidig / pad
        try:
            is_map, is_bestand = pad.is_dir(), pad.exists()
        except OSError:
            is_map = is_bestand = False
        if not is_bestand:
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
            QTimer.singleShot(300, lambda: self.selecteer(pad))
        self.bouw_pad()
        self.weergave().setFocus()

    def pad_passend(self) -> None:
        """Na een andere breedte: het pad opnieuw passend maken (U272)."""
        if self.pad_vak.isVisible() and self.pad_vak.width() != getattr(self, "_pad_breedte", -1):
            self.bouw_pad()

    def bouw_pad(self) -> None:
        while self.pad_lay.count():
            w = self.pad_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        in_map = not self.in_prullenbak and not self.in_computer
        bewerken = in_map and not self.pad_invoer.isHidden()   # typing a path: the folder names stay away
        if not in_map:
            self.pad_invoer.hide()
        self.pad_vak.setVisible(in_map and not bewerken)
        self.titel.setVisible(not in_map)
        self.zoek.setVisible(in_map)
        self.nieuw_knop.setVisible(in_map)
        self.tekst_knop.setVisible(in_map)
        self.ververs_plak()
        self.leeg_knop.setVisible(self.in_prullenbak)
        # In the columns: the folder you clicked into (kolom_map), otherwise the folder that is open.
        toon = getattr(self, "_kolom_pad", None) if in_map and self.weergave() is self.kolommen else None
        toon = toon or self.huidig
        hier = schijf_van(toon, self.lijst_schijven) if in_map else None
        self.uitwerp_knop.setVisible(bool(hier and hier.los))
        self.terug_knop.setEnabled(bool(self.terug_lijst))
        self.vooruit_knop.setEnabled(bool(self.vooruit_lijst))
        if not in_map:
            # Geen pad hier (Prullenbak, Deze computer): de naam staat dan in de balk zelf,
            # op de plek van het pad, zodat je altijd bovenin ziet waar je bent.
            titel = t("Prullenbak", "Trash") if self.in_prullenbak else t("Opslag", "Storage")
            self.titel.setText(titel)
            self.setWindowTitle(self.venster_titel())
            self.pas_knoppen()   # andere knoppen bovenin: opnieuw kijken welke woorden passen (C-03)
            return
        self.setWindowTitle(self.venster_titel())
        self.pas_knoppen()
        # Van waar tellen we (Thuis, een schijf of de hele computer), en de kruimels passend in de balk (U272/U281).
        # Dat staat bovenin dit bestand (kruimel_delen, vul_kruimels), zodat de BugOS-bestandskiezer (bugos_kiezer)
        # precies hetzelfde pad bouwt. De breedte onthouden we hier: pad_passend bouwt het pad alleen opnieuw als die
        # verandert.
        self._pad_breedte = self.pad_vak.width()
        vul_kruimels(self.pad_vak, self.pad_lay, kruimel_delen(toon, hier), self.ga_naar)
        self.crumbs_as_targets()   # drop files on a piece of the path, like Windows (bugos_files_move)
