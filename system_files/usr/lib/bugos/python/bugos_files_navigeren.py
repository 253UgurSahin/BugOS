"""BugOS Bestanden: de zijbalk en het rondlopen door je mappen.

Jip-en-Janneke: links de vaste plekken en schijven, bovenin het pad (kruimels),
en de knoppen Terug, Vooruit en Omhoog. Dit is een stukje van het venster
(Bestanden in bugos_files_venster.py erft het).
"""

from __future__ import annotations

import getpass

import os
from pathlib import Path

from bugos_ui import platte_tip, t
from bugos_drives import Schijf, schijven
from bugos_files_plekken import HERKOMST_ROL, INFO_ROL, PAD_ROL, plekken, schijf_van, thuis, zit_in
from bugos_files_acties import prullenbak_inhoud
from bugos_files_onderdelen import kruimel_delen, vul_kruimels
from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QStandardItem
from PySide6.QtWidgets import QPushButton


class Navigeren:
    """Zijbalk en navigeren: een stukje van het venster Bestanden."""

    # ------------------------------------------------------------ zijbalk
    def vul_zijbalk(self) -> None:
        """Vaste plekken, en daaronder 'Schijven': Deze computer, USB-sticks en andere schijven."""
        oud, lijst = self.lijst_schijven, schijven()
        self.lijst_schijven = lijst
        sleutels = ([f"plek:{p[0]}:{p[1]}" for p in plekken()]
                    + [f"{x.apparaat}|{x.naam}|{x.wortel}|{x.op_slot}" for x in lijst])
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
        self.zijbalk.voeg_kop(t("Schijven", "Drives"))
        self.zijbalk.voeg_toe("lijn:laptop", t("Deze computer", "This computer"), "computer")
        for x in lijst:
            item = self.zijbalk.voeg_toe(f"lijn:{'slot' if x.op_slot else x.icoon}", x.naam, f"schijf:{x.apparaat}")
            item.setToolTip(platte_tip(self.schijf_uitleg(x)))
        self.markeer_zijbalk()
        if self.in_computer:
            self.vul_computer()
        elif not self.in_prullenbak:
            self.bouw_pad()

    def markeer_zijbalk(self) -> None:
        self.zijbalk.clearSelection()
        self.bak_lijst.clearSelection()
        if self.in_prullenbak:
            self.bak_lijst.setCurrentRow(0)
            return
        if self.in_computer:
            self.zijbalk.kies("computer")
            return
        beste, lengte = "", -1
        for sleutel, _n, _i, pad in plekken():
            if (self.huidig == pad or zit_in(self.huidig, pad)) and len(str(pad)) > lengte:
                beste, lengte = f"plek:{sleutel}", len(str(pad))
        hier = schijf_van(self.huidig, self.lijst_schijven)
        if hier and len(hier.wortel) > lengte:
            beste = f"schijf:{hier.apparaat}"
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
        elif sleutel == "computer":
            self.open_computer()
        elif sleutel.startswith("schijf:"):
            gevonden = self.schijf(sleutel[7:])
            if gevonden:
                self.open_schijf(gevonden)

    def zijbalk_menu(self, punt) -> None:
        item = self.zijbalk.itemAt(punt)
        sleutel = (item.data(Qt.ItemDataRole.UserRole) or "") if item else ""
        gevonden = self.schijf(sleutel[7:]) if sleutel.startswith("schijf:") else None
        if gevonden is None:
            return
        self.schijf_menu(gevonden).exec(self.zijbalk.mapToGlobal(punt))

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
        self.voorbeelden.vergeet()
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
            return f"{t('Deze computer', 'This computer')} - {app}"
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
        self.pad_vak.setVisible(in_map)
        self.titel.setVisible(not in_map)
        self.zoek.setVisible(in_map)
        self.nieuw_knop.setVisible(in_map)
        self.tekst_knop.setVisible(in_map)
        self.ververs_plak()
        self.leeg_knop.setVisible(self.in_prullenbak)
        hier = schijf_van(self.huidig, self.lijst_schijven) if in_map else None
        self.uitwerp_knop.setVisible(bool(hier and hier.los))
        self.terug_knop.setEnabled(bool(self.terug_lijst))
        self.vooruit_knop.setEnabled(bool(self.vooruit_lijst))
        if not in_map:
            # Geen pad hier (Prullenbak, Deze computer): de naam staat dan in de balk zelf,
            # op de plek van het pad, zodat je altijd bovenin ziet waar je bent.
            titel = t("Prullenbak", "Trash") if self.in_prullenbak else t("Deze computer", "This computer")
            self.titel.setText(titel)
            self.setWindowTitle(self.venster_titel())
            self.pas_knoppen()   # andere knoppen bovenin: opnieuw kijken welke woorden passen (C-03)
            return
        self.setWindowTitle(self.venster_titel())
        self.pas_knoppen()
        # Van waar tellen we (Thuis, een schijf of de hele computer), en de kruimels passend in de balk (U272/U281).
        # Dat staat in bugos_files_onderdelen, zodat de BugOS-bestandskiezer (bugos_kiezer) precies hetzelfde pad
        # bouwt. De breedte onthouden we hier: pad_passend bouwt het pad alleen opnieuw als die verandert.
        self._pad_breedte = self.pad_vak.width()
        vul_kruimels(self.pad_vak, self.pad_lay, kruimel_delen(self.huidig, hier), self.ga_naar)
