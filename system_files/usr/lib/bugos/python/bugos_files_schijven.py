"""BugOS Bestanden: USB-sticks en schijven openen, beheren en veilig verwijderen.

Jip-en-Janneke: één regel per schijf, het menu '…' (naam wijzigen, repareren,
leegmaken), een nieuwe schijf in gebruik nemen, en de opdrachten die dat op de
achtergrond doen zonder dat het venster vastloopt. Dit is een stukje van het
venster (Bestanden in bugos_files_venster.py erft het).
"""

from __future__ import annotations

import os
import pwd
import shutil
from pathlib import Path

import bugos_games_drive as gd
from bugos_ui import lijn_icoon, platte_tip, start, t
from bugos_drives import (
    ESP_TYPES, LINUX_BOOT_TYPES, LINUX_FS, LINUX_SYSTEM_TYPES, MAX_NAAM, VERBORGEN_FS, VERBORGEN_TYPES, WINDOWS_TYPES,
    Schijf, _alle, _is_boot_deel, _plekken_van, dicht_stappen, efi_computer, fstab_noemt, fstab_sleutels, games_mounts,
    hernoem_stappen, klaarmaak_stappen, leegmaak_stappen, lees_lsblk, linux_teken, mooie_maat, op_media_plek,
    openen_stappen, opstart_partuuids, oude_thuismappen, repareer_stappen, schijven, stations_in_gebruik, systeem_plek,
    udisks_reden, uitwerp_stappen, windows_teken,
)
from bugos_files_plekken import schijf_van, thuis, zit_in
from bugos_files_onderdelen import SchijfRij
from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtWidgets import QMenu


class Schijven:
    """Schijven en USB-sticks: een stukje van het venster Bestanden."""

    # --------------------------------------------- schijven en USB-sticks
    def schijf_uitleg(self, x: Schijf) -> str:
        """Een zin over een schijf, voor de uitleg en de tooltip."""
        if x.nieuw:
            return t("Nog niet in gebruik. Klik op 'In gebruik nemen' om hem klaar te maken.",
                     "Not in use yet. Click 'Set up' to get it ready.")
        if x.soort in ("wolk", "netwerk"):
            return t(f"Open in {x.wortel}", f"Open in {x.wortel}")
        maat = f"{mooie_maat(x.grootte)} · " if x.grootte else ""
        if x.oud_systeem:
            wat = x.systeem_naam or "Linux"
            return maat + t(f"Hierop staat een oud systeem ({wat}). Klik om je oude bestanden te openen; via '…' kun "
                            "je de schijf ook wissen en als extra opslag gebruiken.",
                            f"An old system ({wat}) is on this drive. Click to open your old files; with '…' you can "
                            "also erase the drive and use it as extra storage.")
        if x.op_slot:
            return maat + t("Op slot. Klik erop, dan vraagt BugOS om het wachtwoord.",
                            "Locked. Click it and BugOS asks for the password.")
        games = gd.state_text() + " · " if x.games else ""   # 'Ready for games (opens at startup)'
        if not x.wortel:
            return maat + games + t("Nog dicht. Klik om te openen.", "Closed. Click to open.")
        if x.vrij is not None and x.grootte:
            return games + t(f"{mooie_maat(x.vrij)} vrij van {mooie_maat(x.grootte)}",
                             f"{mooie_maat(x.vrij)} free of {mooie_maat(x.grootte)}")
        return games + t("Open", "Open")

    def schijf_rij(self, x: Schijf) -> SchijfRij:
        """Eén regel: open = hoeveel vrij + 'Veilig verwijderen'; dicht of op slot = 'Openen'."""
        if x.wortel:
            gebruikt = 1 - x.vrij / x.grootte if x.vrij is not None and x.grootte else None
            uitleg = self.schijf_uitleg(x)
            rij = SchijfRij(x.icoon, x.naam, uitleg, gebruikt, uitwerpen=x.los)
            if rij.knop is not None:
                rij.knop.clicked.connect(lambda _c=False, g=x: self.uitwerpen(g.station))
        elif x.nieuw:
            rij = SchijfRij(x.icoon, x.naam, t("Nog niet in gebruik", "Not in use yet"), None,
                            t("In gebruik nemen", "Set up"), soort_knop="hoofd")
            rij.knop.clicked.connect(lambda _c=False, g=x: self.neem_in_gebruik(g))
        else:
            uitleg = (t("Op slot · klik om te openen", "Locked · click to open") if x.op_slot
                      else t("Nog dicht · klik om te openen", "Closed · click to open"))
            if x.grootte:
                uitleg = f"{mooie_maat(x.grootte)} · " + uitleg
            rij = SchijfRij("slot" if x.op_slot else x.icoon, x.naam, uitleg, None)
        rij.setToolTip(platte_tip(self.schijf_uitleg(x)))
        rij.geklikt.connect(lambda g=x: self.open_schijf(g))
        rij.meer.clicked.connect(lambda _c=False, g=x, k=rij.meer: self.schijf_menu(g).exec(
            k.mapToGlobal(k.rect().bottomLeft())))
        rij.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        rij.customContextMenuRequested.connect(lambda punt, g=x, r=rij: self.schijf_menu(g).exec(r.mapToGlobal(punt)))
        return rij

    def schijf_menu(self, x: Schijf) -> QMenu:
        """Alles wat je met een stick of schijf kunt doen, in één rustig menu."""
        m = QMenu(self)

        def actie(ic: str, tekst: str, doe, aan: bool = True, kleur_: str = "tekst") -> None:
            a = m.addAction(lijn_icoon(ic, kleur_, 18, gekozen=None), tekst)
            a.triggered.connect(lambda _c=False, f=doe: f())
            a.setEnabled(aan)

        vrij_spel = x.apparaat not in self.bezig and x.station not in self.bezig
        if x.soort in ("wolk", "netwerk"):
            actie("openen", t("Openen", "Open"), lambda: self.open_schijf(x))
            return m
        if x.oud_systeem:
            # One drive with an old system on it (the owner's disk 2): get your old files, or make it extra storage.
            actie("map_open", t("Je oude bestanden openen", "Open your old files"), lambda: self.open_schijf(x),
                  vrij_spel)
            actie("openen", t("De hele schijf openen", "Open the whole drive"),
                  lambda: self.open_schijf(x, hele=True), vrij_spel)
            m.addSeparator()
            actie("prullenbak", t("Wissen en als extra opslag gebruiken…", "Erase and use as extra storage…"),
                  lambda: self.wis_oud_systeem(x), vrij_spel and not self._station_bezig(x.station), "fout")
            self._schijven_actie(m, actie)
            return m
        if x.nieuw:
            actie("vink", t("In gebruik nemen…", "Set up…"), lambda: self.neem_in_gebruik(x), vrij_spel)
            if x.los:
                m.addSeparator()
                actie("uitwerpen", t("Veilig verwijderen", "Safely remove"), lambda: self.uitwerpen(x.station),
                      vrij_spel)
            return m
        actie("openen", t("Openen", "Open"), lambda: self.open_schijf(x), vrij_spel)
        if x.soort != "cd":
            m.addSeparator()
            # A games drive is open at /var/mnt for the system: renaming and repairing close it first, which only the
            # administrator may do (and Steam may be using it). 'Stop using for games' first.
            actie("potlood", t("Naam wijzigen…", "Rename…"), lambda: self.hernoem_schijf(x),
                  vrij_spel and not x.op_slot and x.fs in MAX_NAAM and not x.games)
            actie("vink", t("Controleren en repareren", "Check and repair"), lambda: self.repareer_schijf(x),
                  vrij_spel and not x.op_slot and not x.games)
            if kan_eigen_maken(x):
                actie("persoon", t("Van mij maken", "Make it mine"), lambda: self.maak_eigen(x), vrij_spel)
            if x.soort == "intern" and x.fs:
                self._games_actie(x, actie, vrij_spel)
            # Een stick of externe schijf: leegmaken (exFAT, werkt overal), behalve als het systeem hem zelf gebruikt
            # (BugOS draait ervan). Een tweede schijf in de computer alleen als hij nergens van opstart (geen
            # Windows, geen BugOS, geen ander systeem): dan helemaal wissen en opnieuw in gebruik nemen, zoals
            # 'Schijven en volumes' in Windows 11 (zie wis_bezwaar). Nooit de schijf van Windows.
            if x.los:
                if not los_in_gebruik(x):
                    actie("prullenbak", t("Leegmaken (alles wissen)…", "Erase (delete everything)…"),
                          lambda: self.leegmaak_schijf(x), vrij_spel, "fout")
            elif wisbare_interne_schijf(x):
                # De hele schijf wordt gewist: dus alleen als er op geen enkel stuk van die schijf iets bezig is (een
                # ander stuk dat net opengaat, hernoemd of gerepareerd wordt), niet alleen op dit stuk.
                actie("prullenbak", t("Leegmaken (alles wissen)…", "Erase (delete everything)…"),
                      lambda: self.wis_interne_schijf(x), vrij_spel and not self._station_bezig(x.station), "fout")
        if x.los:
            m.addSeparator()
            # Grijs zolang er op een stuk van deze stick iets bezig is (uitwerpen weigert dat ook, zie uitwerpen).
            actie("uitwerpen", t("Veilig verwijderen", "Safely remove"), lambda: self.uitwerpen(x.station),
                  vrij_spel and not self._station_bezig(x.station))
        self._schijven_actie(m, actie)
        return m

    def _games_actie(self, x: Schijf, actie, vrij_spel: bool) -> None:
        """'Use for games…' for a drive inside the computer that may become one (or that is NTFS/exFAT/FAT: then it
        explains and offers Disks to format it), 'Stop using for games' for a games drive."""
        if x.games or (x.uuid and x.uuid in games_mounts()):
            actie("spel", t("Niet meer gebruiken voor games", "Stop using for games"), lambda: self.stop_games(x),
                  vrij_spel)
        elif x.inhoud != "windows" and games_reden(x) in ("", gd.NOT_LINUX):
            actie("spel", t("Gebruiken voor games…", "Use for games…"), lambda: self.gebruik_voor_games(x),
                  vrij_spel)

    def gebruik_voor_games(self, x: Schijf) -> None:
        """'Use for games' (bugos_games_drive): the drive opens at startup at /var/mnt/<name> and its top folder
        becomes yours (pkexec bugos-drive-games, administrator password), then Steam, Heroic and Lutris may use it."""
        if self._bezig_met(x):
            return
        reden = games_reden(x)
        if reden == gd.NOT_LINUX:
            if self.vraag_ja(t("Eerst wissen als Linux-schijf?", "Erase it as a Linux drive first?"),
                             gd.not_linux_text() + "\n\n" + t(
                                 "Dat doe je in Schijven: kies daar 'Formatteren…' bij deze schijf, en daarna nog een "
                                 "keer 'Gebruiken voor games'.",
                                 "You do that in Disks: choose 'Format…' for this drive there, and afterwards 'Use "
                                 "for games' again."), t("Schijven openen", "Open Disks")):
                start("bugos-disks")
            return
        if reden:
            self.melding.toon(gd.refusal_text(reden), "fout", seconden=15)
            return
        if not shutil.which("pkexec") or not os.path.exists(gd.HELPER):
            self.melding.toon(t("Dat kan hier niet.", "That is not possible here."), "fout")
            return
        if not self.vraag_ja(*gd.use_question(x.naam)):
            return

        def na(ok: bool, uitvoer: str) -> str:
            if not ok:
                return gd.failed_text(uitvoer)
            regel = games_mounts().get(x.uuid)
            plek = gd.helper_mountpoint(uitvoer) or (regel.mountpoint if regel else "")
            return gd.done_text(plek, gd.grant(plek), gd.steam_running())

        self.beheer(x, [["pkexec", gd.HELPER, "on", x.fs_apparaat or x.apparaat, pwd.getpwuid(os.getuid()).pw_name]],
                    t("Klaarzetten voor games…", "Getting it ready for games…"), "", "", na=na)

    def stop_games(self, x: Schijf) -> None:
        """'Stop using for games': no longer opened at startup, the launchers lose the folder, the games stay on it;
        afterwards it opens for you again like any other drive."""
        regel = games_mounts().get(x.uuid) if x.uuid else None
        if self._bezig_met(x) or regel is None:
            return
        if not regel.removable:
            self.melding.toon(gd.refusal_text(gd.NOT_OURS), "let_op", seconden=20)
            return
        if not shutil.which("pkexec") or not os.path.exists(gd.HELPER):
            self.melding.toon(t("Dat kan hier niet.", "That is not possible here."), "fout")
            return
        if not self.vraag_ja(*gd.stop_question()):
            return

        def na(ok: bool, uitvoer: str) -> str:
            if not ok:
                return gd.failed_text(uitvoer)
            gd.grant(regel.mountpoint, aan=False)
            return gd.stopped_text()

        self.beheer(x, [["pkexec", gd.HELPER, "off", regel.mountpoint]],
                    t("Stoppen met games op deze schijf…", "Stopping games on this drive…"), "", "",
                    laatste=["udisksctl", "mount", "-b", x.fs_apparaat or x.apparaat, "--no-user-interaction"], na=na)

    def _schijven_actie(self, m: QMenu, actie) -> None:
        """At the bottom of a drive's menu: the Disks app, for everything else (partitions, health, formats)."""
        if shutil.which("bugos-disks"):
            m.addSeparator()
            actie("schijven", t("Schijven (meer mogelijkheden)…", "Disks (more options)…"), lambda: start("bugos-disks"))

    def _na_schijfklus(self, ok: bool) -> None:
        """Wilde je het venster al sluiten tijdens een schijfklus? Dan nu (als alles klaar is en lukte) (U207)."""
        if getattr(self, "sluit_na_klus", False) and not self.bezig and not (self.klus and self.klus.isRunning()):
            if ok:
                self.close()
            else:
                self.sluit_na_klus = False   # mislukt: open laten, zodat je de melding ziet

    # ------------------------------------------------ wat er nu bezig is
    def _klus_loopt(self) -> bool:
        """Loopt er in dit venster nog een kopie, verplaatsing of weggooi-klus (Klus of Weggooien)?"""
        return self.klus is not None and self.klus.isRunning()

    def _wacht_op_klus(self) -> None:
        """De melding van U386: eerst moet het kopiëren of weggooien klaar zijn. Tussen twee bestanden is een schijf
        even 'vrij' (niets open), dus dichtzetten kan dan lukken terwijl de klus er nog van leest of op schrijft."""
        self.melding.toon(t("Even wachten: er loopt nog iets (kopiëren of weggooien).",
                            "One moment: something is still busy (copying or deleting)."), "let_op")

    def _bezig_met(self, x: Schijf) -> bool:
        """Is dit stuk, of de hele schijf eronder (wissen, veilig verwijderen), nu bezig? Dan begint dit venster er
        niets nieuws aan: ook niet via een klik in de zijbalk of op Deze computer, want een stuk dat tijdens het
        wissen weer opengaat, zou anders open staan op een schijf die net gewist wordt."""
        return x.apparaat in self.bezig or (bool(x.station) and x.station in self.bezig)

    def _station_bezig(self, station: str) -> bool:
        """Is er op deze hele schijf iets bezig: de schijf zelf, of één van haar stukken (openen, naam wijzigen,
        repareren)? Voor wissen telt de hele schijf, niet alleen het stuk waarop je klikte."""
        return bool(station) and (station in self.bezig or any(
            s.apparaat in self.bezig for s in self.lijst_schijven if s.station == station))

    def draai_elk(self, opdrachten: list, klaar) -> None:
        """Voer elke opdracht na elkaar uit, ook als er één mislukt (zoveel mogelijk weer openzetten), en roep daarna
        klaar() aan. Anders dan draai(), dat bij de eerste fout stopt."""
        rest = [list(o) for o in opdrachten]

        def volgende(_ok: bool = True, _uitvoer: str = "") -> None:
            if rest:
                self.draai([rest.pop(0)], volgende)
            else:
                klaar()

        volgende()

    def beheer(self, x: Schijf, stappen: list, bezig: str, gelukt: str, mislukt: str,
               weer_open: bool = False, ook_bezig: tuple | list = (), laatste: list[str] | None = None,
               bij_fout=None, na=None) -> None:
        """Voer een beheer-klus uit op de achtergrond, met een melding voor en na. Een stap is een opdracht
        (['udisksctl', ...]) of een controle (een functie die True of False geeft, zie draai).

        ook_bezig: nog meer sleutels die zolang 'bezig' zijn (bij wissen: de hele schijf en elk stuk ervan), zodat dit
        venster er intussen niets anders aan begint. laatste: een slotstap die mag mislukken (zie draai).
        bij_fout: wat er gebeurt als het mislukt, een functie(uitvoer) die (opdrachten, melding) geeft: die opdrachten
        draaien eerst (elk mag mislukken, zie draai_elk; bijvoorbeeld weer openzetten wat dicht ging), daarna komt die
        melding in plaats van 'mislukt'.
        na: a function(ok, output) that gives the message afterwards instead of gelukt/mislukt (it needs the output,
        for instance the mount point that 'Use for games' printed)."""
        sleutels = {x.apparaat, *ook_bezig}
        if self._bezig_met(x) or sleutels & self.bezig:
            return
        if not shutil.which("gdbus") or not shutil.which("udisksctl"):
            self.melding.toon(t("Dat kan hier niet.", "That is not possible here."), "fout")
            return
        # Zelf niet meer 'in' de schijf staan; bij wissen in geen enkel stuk van die schijf (ook niet in een ander
        # stuk dan waarop je klikte).
        plekken_ = [s.wortel for s in [x, *self.lijst_schijven] if s.wortel and (s is x or s.apparaat in sleutels)]
        if not self.in_prullenbak and not self.in_computer and any(zit_in(self.huidig, Path(p)) for p in plekken_):
            self.ga_naar(thuis())
        self.bezig.update(sleutels)
        self.melding.toon(bezig, seconden=0)

        def af(ok: bool, tekst: str, seconden: int = 10) -> None:
            self.bezig.difference_update(sleutels)
            self._zijbalk_sleutels = None
            QTimer.singleShot(0, lambda ok=ok: self._na_schijfklus(ok))
            self.vul_zijbalk()
            self.melding.toon(tekst, "goed" if ok else "fout", seconden=seconden)

        def klaar(ok: bool, uitvoer: str) -> None:
            if na is not None:
                try:
                    tekst = na(ok, uitvoer)
                except Exception:  # noqa: BLE001  working out the message must never leave the drive 'busy'
                    tekst = gelukt if ok else mislukt
                af(ok, tekst or (gelukt if ok else mislukt), 25)
                return
            if ok or bij_fout is None:
                af(ok, gelukt if ok else mislukt)
                return
            try:
                terug, tekst = bij_fout(uitvoer)
            except Exception:  # noqa: BLE001  gaat het uitzoeken zelf mis, dan gewoon de gewone melding
                terug, tekst = [], mislukt
            # Pas als ook het weer openzetten klaar is, is de schijf niet meer 'bezig' (en mag het venster dicht).
            self.draai_elk(terug, lambda: af(False, tekst))

        # Naam wijzigen en repareren: de laatste stap zet hem weer open. Ook als het mislukte, anders blijft de
        # stick 'dicht' staan (U141).
        if weer_open and stappen and isinstance(stappen[-1], list) and stappen[-1][:2] == ["udisksctl", "mount"]:
            self.draai(stappen[:-1], klaar, altijd=stappen[-1])
        else:
            self.draai(stappen, klaar, laatste)

    def hernoem_schijf(self, x: Schijf) -> None:
        if self._bezig_met(x):
            return   # dit stuk of de schijf eronder is bezig (zie _bezig_met): eerst niet om een naam vragen
        maximum = MAX_NAAM.get(x.fs, 15)
        naam = self.vraag_tekst(t("Naam wijzigen", "Rename"),
                                t(f"Nieuwe naam voor '{x.naam}' (hoogstens {maximum} tekens):",
                                  f"New name for '{x.naam}' (at most {maximum} characters):"), x.naam)
        if not naam or naam == x.naam:
            return
        if len(naam) > maximum or "/" in naam:
            self.melding.toon(t(f"Die naam is te lang of heeft een /. Hoogstens {maximum} tekens.",
                                f"That name is too long or has a /. At most {maximum} characters."), "fout")
            return
        self.beheer(x, hernoem_stappen(x, naam), t(f"Naam wijzigen naar '{naam}'…", f"Renaming to '{naam}'…"),
                    t(f"De naam is nu '{naam}'.", f"The name is now '{naam}'."),
                    t("Naam wijzigen lukte niet. Probeer het nog eens.", "Renaming did not work. Try again."),
                    weer_open=True)

    def repareer_schijf(self, x: Schijf) -> None:
        if self._bezig_met(x):
            return   # dit stuk of de schijf eronder is bezig (zie _bezig_met)
        self.beheer(x, repareer_stappen(x),
                    t(f"'{x.naam}' controleren en repareren… Haal hem er niet uit.",
                      f"Checking and repairing '{x.naam}'… Do not unplug it."),
                    t(f"Klaar: '{x.naam}' is gecontroleerd en zo nodig gerepareerd.",
                      f"Done: '{x.naam}' was checked and repaired where needed."),
                    # Niet meteen 'maak hem leeg' zeggen: vaak kon het controleren hier alleen niet (U141).
                    t(f"'{x.naam}' kon hier niet gecontroleerd worden. Je bestanden staan er nog. Doet hij raar? "
                      "Zet je bestanden dan eerst veilig.",
                      f"'{x.naam}' could not be checked here. Your files are still on it. Does it act strangely? "
                      "Then save your files first."),
                    weer_open=True)

    def leegmaak_schijf(self, x: Schijf) -> None:
        # Loopt er in dit venster nog een kopie of weggooi-klus (misschien van of naar deze stick)? Dan niet, net als
        # bij Veilig verwijderen (U386): tussen twee bestanden is de stick even 'vrij', dan lukt dichtzetten en wist
        # BugOS de stick terwijl het kopiëren er nog van leest. Wat nog niet over was, is dan weg.
        if self._klus_loopt():
            self._wacht_op_klus()
            return
        if self._bezig_met(x):
            return   # dit stuk of de stick is al bezig (zie _bezig_met)
        if not self.vraag_ja(t("Alles wissen?", "Erase everything?"),
                             t(f"Alles op '{x.naam}' wordt gewist. Dit kan niet ongedaan worden.\n\n"
                               "Daarna is hij leeg en werkt hij op elke computer (ook Windows en Mac).",
                               f"Everything on '{x.naam}' will be erased. This cannot be undone.\n\n"
                               "Afterwards it is empty and works on any computer (Windows and Mac too)."),
                             t("Alles wissen", "Erase everything")):
            return
        # Zit precies dezelfde schijf er nog in? (Er kan intussen een andere stick in zitten.) En gebruikt het
        # systeem hem niet zelf (BugOS draait ervan)?
        nu = next((s for s in schijven() if s.apparaat == x.apparaat), None)
        if not x.los or nu is None or los_in_gebruik(x) or (nu.station, nu.grootte, nu.naam, nu.udisks_deel) != (
                x.station, x.grootte, x.naam, x.udisks_deel):
            self.melding.toon(t(f"'{x.naam}' zit er niet meer in. Er is niets gewist.",
                                f"'{x.naam}' is no longer there. Nothing was erased."), "fout")
            self._zijbalk_sleutels = None
            self.vul_zijbalk()
            return
        naam = x.naam if len(x.naam) <= MAX_NAAM["exfat"] and "(" not in x.naam else \
            (t("SD-kaart", "SD card") if x.soort == "kaart" else t("USB-stick", "USB stick"))   # (U151)
        stappen: list = leegmaak_stappen(x, naam)
        # Vlak vóór het formatteren (na het dichtzetten) nog één keer: is er intussen toch een kopie of weggooi-klus
        # begonnen? Dan stopt de rij hier en wordt er niets gewist (draai behandelt een 'nee' als een fout).
        # leegmaak_stappen = de stappen van dicht_stappen, dan formatteren, dan openen.
        voor_wissen = len(dicht_stappen(x))
        stappen[voor_wissen:voor_wissen] = [lambda: not self._klus_loopt()]
        self.beheer(x, stappen,
                    t(f"'{x.naam}' leegmaken… Haal hem er niet uit.", f"Erasing '{x.naam}'… Do not unplug it."),
                    t(f"Klaar: '{naam}' is leeg.", f"Done: '{naam}' is empty."),
                    t("Leegmaken lukte niet. Haal de stick eruit, steek hem er opnieuw in en probeer het nog eens.",
                      "Erasing did not work. Unplug the stick, plug it in again and try again."))

    def wis_interne_schijf(self, x: Schijf, oud_systeem: bool = False) -> None:
        """Een tweede schijf in de computer (bijvoorbeeld de oude D: van Windows) helemaal wissen en opnieuw in
        gebruik nemen. Eerst een duidelijke vraag met de naam en de grootte; Enter uit gewoonte doet niets.

        Vier sloten, elk apart genoeg om niets te wissen: (1) wis_bezwaar vóór de vraag (zie de regels daar),
        (2) na de vraag opnieuw, en het moet nog precies dezelfde schijf zijn, (3) na het dichtzetten, vlak vóór het
        wissen, wis_controle (alles echt dicht, nog steeds dezelfde schijf, en er loopt geen kopie in dit venster), en
        (4) udisks vraagt zelf het beheerderswachtwoord voor een schijf in de computer.

        Zolang het duurt, is de hele schijf 'bezig' (de schijf en elk stuk ervan): klik je intussen op een ander stuk
        van dezelfde schijf, dan gaat dat niet open. Stopt het voordat er iets gewist is (je annuleert het wachtwoord,
        iets gaat niet dicht, de laatste controle zegt nee), dan gaat weer open wat BugOS dichtzette, en zegt de
        melding dat er niets gewist is."""
        # Loopt er in dit venster nog een kopie of weggooi-klus? Dan niet, net als bij Veilig verwijderen (U386).
        # De vraag zegt 'zet eerst over wat je wilt houden': dat kopiëren moet dan wel eerst klaar zijn. Tussen twee
        # bestanden is de schijf even 'vrij', dan lukt dichtzetten en is wat nog niet over was, weg.
        if self._klus_loopt():
            self._wacht_op_klus()
            return
        if self._station_bezig(x.station):
            return   # er is al iets bezig op deze schijf (een stuk gaat open, of wordt hernoemd of gerepareerd)
        bezwaar = oud_systeem_bezwaar if oud_systeem else wis_bezwaar
        st = _station_lsblk(x.station) if x.station else None
        if st is None or bezwaar(x):
            self.melding.toon(t("Deze schijf kun je hier niet wissen.", "You cannot erase this drive here."), "fout")
            return
        voor = _identiteit(st)
        delen = [s for s in self.lijst_schijven if s.station == x.station]
        namen = ", ".join(f"'{s.naam}'" for s in delen) or f"'{x.naam}'"
        maat = mooie_maat(int(st.get("size") or 0) or x.grootte)
        if oud_systeem:
            vraag = (t("Het oude systeem wissen?", "Erase the old system?"),
                     t("Op deze schijf ({maat}) staat een oud systeem ({wat}). Alles erop wordt gewist, ook je oude "
                       "thuismap met de bestanden erin. Dit kan niet ongedaan worden.\n\nZet eerst over wat je wilt "
                       "houden ('Je oude bestanden openen'). Daarna is het één lege schijf, 'Data', voor je eigen "
                       "bestanden, en hij gaat vanzelf open als je inlogt. BugOS vraagt het beheerderswachtwoord.",
                       "An old system ({wat}) is on this drive ({maat}). Everything on it will be erased, also your old "
                       "home folder with the files in it. This cannot be undone.\n\nCopy what you want to keep first "
                       "('Open your old files'). Afterwards it is one empty drive, 'Data', for your own files, and it "
                       "opens by itself when you sign in. BugOS asks for the administrator password.").replace(
                           "{maat}", maat).replace("{wat}", x.systeem_naam or "Linux"))
        else:
            vraag = (t("Deze schijf helemaal wissen?", "Erase this whole drive?"),
                     t("Alles op deze schijf in je computer ({maat}) wordt gewist: {namen}, met alle bestanden "
                       "erop. Dit kan niet ongedaan worden.\n\nZet eerst over wat je wilt houden. Daarna is "
                       "de schijf leeg en klaar voor gebruik in deze computer. BugOS vraagt het "
                       "beheerderswachtwoord.",
                       "Everything on this drive in your computer ({maat}) will be erased: {namen}, with all "
                       "the files on it. This cannot be undone.\n\nCopy what you want to keep first. "
                       "Afterwards the drive is empty and ready to use in this computer. BugOS asks for the "
                       "administrator password.").replace("{maat}", maat).replace("{namen}", namen))
        if not self.vraag_ja(vraag[0], vraag[1], t("Alles wissen", "Erase everything")):
            return
        # Zit precies dezelfde schijf er nog (zelfde grootte, zelfde indeling, zelfde stukken), en mag het nog steeds?
        # (Terwijl de vraag openstond, kan er van alles veranderd zijn.) Anders niets doen.
        nu = _station_lsblk(x.station)
        if nu is None or _identiteit(nu) != voor or bezwaar(x):
            self.melding.toon(t("De schijf is veranderd. Er is niets gewist.",
                                "The drive has changed. Nothing was erased."), "fout")
            self._zijbalk_sleutels = None
            self.vul_zijbalk()
            return
        if oud_systeem:
            naam = "Data"   # the same word in Dutch and English, like D: in Windows
        else:
            naam = x.naam if len(x.naam) <= MAX_NAAM["ext4"] and "(" not in x.naam else t("Opslag", "Storage")
        # Alles op deze schijf dicht (en een geopend slot weer op slot), uit wat lsblk nú zegt: niet uit de lijst in
        # de zijbalk, die kan een paar seconden oud zijn.
        dicht = [s for s in schijven([nu]) if s.station == x.station]
        stappen: list = [stap for s in dicht for stap in dicht_stappen(s)]
        # Parts that Files does not list (the /boot of an old system) can be open too, for instance from Disks: close
        # those as well, or the last check below finds them open and nothing is erased.
        bekend = {s.fs_apparaat or s.apparaat for s in dicht} | {s.apparaat for s in dicht}
        verborgen_open = [a.get("path") or f"/dev/{a.get('name')}" for a in _alle(nu)
                          if a is not nu and _plekken_van(a) and (a.get("path") or f"/dev/{a.get('name')}") not in bekend
                          and a.get("type") == "part"]
        stappen += [["udisksctl", "unmount", "-b", pad] for pad in verborgen_open]
        # Hoe ver het kwam, voor de melding en het weer openzetten als het misgaat: 'begonnen' = de laatste controle
        # zei ja, dus udisks kreeg de opdracht om te wissen; 'gewist' = de nieuwe indeling staat erop, de oude is weg.
        voortgang: set[str] = set()

        def laatste_controle() -> bool:
            """Vlak vóór het wissen nog één keer: loopt er intussen toch een kopie in dit venster, staat er nog iets
            open, of is het een andere schijf? Dan stopt de rij hier en wordt er niets gewist (draai behandelt een
            'nee' als een opdracht die mislukt)."""
            if self._klus_loopt() or not wis_controle(x.station, voor, oud_systeem):
                return False
            voortgang.add("begonnen")
            return True

        def oude_indeling_weg() -> bool:
            """Een stap direct na de nieuwe indeling (Block.Format lukte): vanaf hier is er niets meer terug te zetten."""
            voortgang.add("gewist")
            return True

        stappen.append(laatste_controle)
        klaarmaken = klaarmaak_stappen(Schijf(apparaat=x.station, naam=naam, soort="intern", station=x.station), naam)
        # klaarmaak_stappen: een nieuwe indeling (Block.Format), één stuk met ext4, en dat stuk openen. Openen is hier
        # de slotstap die mag mislukken (laatste, zie draai): dan is de schijf toch leeg en klaar, en staat hij dicht
        # links bij Schijven.
        for stap in klaarmaken[:-1]:
            stappen.append(stap)
            if "org.freedesktop.UDisks2.Block.Format" in stap:
                stappen.append(oude_indeling_weg)
        openen = klaarmaken[-1]
        # Stopt het voordat er iets gewist is, dan gaat weer open wat BugOS dichtzette (zoals bij naam wijzigen en
        # repareren, U141). Zonder wachtwoordvraag (--no-user-interaction): na een geannuleerde vraag niet meteen
        # weer een. Een versleuteld stuk dat al op slot ging, blijft op slot (dat vraagt zijn eigen wachtwoord): het
        # pad /dev/mapper/luks-... bestaat dan niet meer, en die stap mislukt gewoon.
        weer_open = [["udisksctl", "mount", "-b", s.fs_apparaat or s.apparaat, "--no-user-interaction"]
                     for s in dicht if s.wortel] + [["udisksctl", "mount", "-b", pad, "--no-user-interaction"]
                                                    for pad in verborgen_open]
        mislukt = t("Wissen lukte niet. Er kan nog iets open zijn op de schijf: sluit dat en probeer het opnieuw.",
                    "Erasing did not work. Something may still be open on the drive: close it and try again.")

        def bij_fout(uitvoer: str) -> tuple[list, str]:
            """Het ging mis: wat gaat er weer open, en wat zegt de melding? (zie beheer)"""
            if "gewist" in voortgang:
                # De oude indeling is al weg, er is niets meer om weer open te zetten. De schijf staat nu als nieuwe
                # schijf links bij Schijven, met 'In gebruik nemen'.
                return [], t("De schijf is gewist, maar klaarmaken lukte niet. Klik links bij Schijven op de nieuwe "
                             "schijf en kies 'In gebruik nemen'.",
                             "The drive was erased, but setting it up did not work. Click the new drive under Drives "
                             "and choose 'Set up'.")
            # Alleen weer openzetten als het nog precies dezelfde schijf is, onveranderd: niet een andere schijf die
            # intussen /dev/sdb heet, en niet een schijf waar udisks toch al aan begon.
            nu_ = _station_lsblk(x.station)
            terug = weer_open if nu_ is not None and _identiteit(nu_) == voor else []
            if "begonnen" not in voortgang:
                # Iets ging niet dicht, of de laatste controle zei nee: udisks heeft niets gekregen om te wissen.
                return terug, t("Er is niets gewist: er is nog iets bezig of open op de schijf, of de schijf is "
                                "veranderd. Sluit wat erop openstaat en probeer het opnieuw.",
                                "Nothing was erased: something on the drive is still busy or open, or the drive has "
                                "changed. Close what is open on it and try again.")
            if "Error.NotAuthorized" in uitvoer:
                # udisks kijkt eerst of het mag (het beheerderswachtwoord: weggeklikt, fout of niet toegestaan) en
                # doet pas daarna iets. Dus: niets gewist.
                return terug, t("Er is niets gewist: daarvoor is het beheerderswachtwoord nodig.",
                                "Nothing was erased: this needs the administrator password.")
            # Wissen zelf ging mis: misschien is er al iets weg. Openzetten kan geen kwaad (alleen als de schijf nog
            # onveranderd is, zie hierboven).
            return terug, mislukt

        # De hele schijf is bezig zolang dit duurt: de schijf zelf en elk stuk ervan (ook wat nu in de zijbalk staat).
        delen_ = {x.station, *(s.apparaat for s in dicht),
                  *(s.apparaat for s in self.lijst_schijven if s.station == x.station)}
        self.beheer(x, stappen,
                    t("De schijf wissen en klaarmaken… Dit duurt even.",
                      "Erasing and setting up the drive… This takes a moment."),
                    t("Klaar: '{naam}' is leeg en staat links bij Schijven.",
                      "Done: '{naam}' is empty and listed under Drives.").replace("{naam}", naam),
                    mislukt, ook_bezig=sorted(delen_), laatste=openen, bij_fout=bij_fout)

    def neem_in_gebruik(self, x: Schijf) -> None:
        """Een nieuwe, lege schijf klaarmaken (zoals Schijfbeheer in Windows), met één vraag: de naam."""
        if self._bezig_met(x):
            return   # deze schijf is al bezig (zie _bezig_met): niet eerst nog om een naam vragen
        standaard = t("USB-stick", "USB stick") if x.soort == "stick" else t("Opslag", "Storage")
        maximum = MAX_NAAM["exfat"] if x.los else 16   # een losse schijf wordt exFAT
        naam = self.vraag_tekst(
            t("In gebruik nemen", "Set up"),
            t(f"BugOS maakt '{x.naam}' klaar, zodat je er bestanden op kunt zetten. Er staat nog niets op.\n\n"
              f"Hoe moet hij heten? (hoogstens {maximum} tekens)",
              f"BugOS gets '{x.naam}' ready so you can put files on it. There is nothing on it yet.\n\n"
              f"What should it be called? (at most {maximum} characters)"), standaard,
            ok=t("In gebruik nemen", "Set up"))
        if not naam:
            return
        if len(naam) > maximum or "/" in naam:
            self.melding.toon(t(f"Die naam is te lang of heeft een /. Hoogstens {maximum} tekens.",
                                f"That name is too long or has a /. At most {maximum} characters."), "fout")
            return
        # Zit precies dezelfde lege schijf er nog in? Terwijl je een naam koos, kan er een andere stick op dezelfde
        # plek zijn gekomen: die mag niet gewist worden (zoals bij 'Leegmaken') (U369).
        nu = next((s for s in schijven() if s.station == x.station), None)
        if nu is None or not nu.nieuw or (nu.grootte, nu.udisks_deel) != (x.grootte, x.udisks_deel):
            self.melding.toon(t(f"'{x.naam}' zit er niet meer in. Er is niets veranderd.",
                                f"'{x.naam}' is no longer there. Nothing was changed."), "fout")
            self._zijbalk_sleutels = None
            self.vul_zijbalk()
            return
        self.beheer(x, klaarmaak_stappen(x, naam),
                    t(f"'{naam}' klaarmaken… Dit duurt even.", f"Getting '{naam}' ready… This takes a moment."),
                    t(f"Klaar: '{naam}' staat nu links bij Schijven en is er voortaan altijd.",
                      f"Done: '{naam}' is now listed under Drives and will always be there."),
                    t("Klaarmaken lukte niet. Probeer het nog eens, of vraag hulp.",
                      "Setting up did not work. Try again, or ask for help."))

    def draai(self, stappen: list, klaar, laatste: list[str] | None = None,
              altijd: list[str] | None = None) -> None:
        """Voer opdrachten na elkaar uit, zonder dat het venster vastloopt (ook niet als KDE om een wachtwoord vraagt).

        Een stap kan ook een controle zijn: een functie zonder argumenten. Geeft die False (of gaat hij mis), dan
        stopt de rij daar, net als bij een opdracht die mislukt. Zo kijkt 'wissen' vlak vóór het formatteren nog
        of alles echt dicht is."""
        rij = [x if callable(x) else list(x) for x in stappen]
        uitvoer: list[str] = []

        def start(opdracht: list[str], verder) -> None:
            proces = QProcess(self)
            gedaan = []

            def af(code: int, status) -> None:
                if gedaan:
                    return
                gedaan.append(True)
                uitvoer.append(bytes(proces.readAllStandardOutput()).decode(errors="ignore")
                               + bytes(proces.readAllStandardError()).decode(errors="ignore"))
                proces.deleteLater()
                verder(code == 0 and status == QProcess.ExitStatus.NormalExit)

            def fout(soort) -> None:
                if soort == QProcess.ProcessError.FailedToStart and not gedaan:
                    gedaan.append(True)
                    proces.deleteLater()
                    verder(False)

            proces.finished.connect(af)
            proces.errorOccurred.connect(fout)
            proces.start(opdracht[0], opdracht[1:])

        def volgende(ok: bool = True) -> None:
            if not ok:
                if altijd:   # ook na een fout (bijv. de schijf weer openzetten)
                    start(altijd, lambda _ok: klaar(False, "".join(uitvoer)))
                else:
                    klaar(False, "".join(uitvoer))
            elif rij:
                stap = rij.pop(0)
                if callable(stap):
                    try:
                        goed = bool(stap())
                    except Exception:  # noqa: BLE001  een controle die misgaat, is een 'nee'
                        goed = False
                    volgende(goed)
                else:
                    start(stap, volgende)
            elif altijd:
                start(altijd, lambda ok2: klaar(ok2, "".join(uitvoer)))
            elif laatste:
                start(laatste, lambda _ok: klaar(True, "".join(uitvoer)))
            else:
                klaar(True, "".join(uitvoer))

        volgende()

    def open_schijf(self, x: Schijf, hele: bool = False) -> None:
        """Open a drive and go into it. A drive with an old system: straight to your old home folder on it (hele: the
        whole drive, from the top)."""
        # Is dit stuk, of de hele schijf eronder, bezig (wissen, veilig verwijderen, naam wijzigen, ...)? Dan niets:
        # ook niet openen of erin gaan staan. Anders kon een klik in de zijbalk een ander stuk van een schijf weer
        # openzetten terwijl BugOS die schijf wist (terwijl udisks om het beheerderswachtwoord vroeg).
        if self._bezig_met(x):
            return
        if x.nieuw:
            self.neem_in_gebruik(x)
            return
        if x.wortel:
            self._ga_schijf_in(x, x.wortel, hele)
            return
        opdracht = openen_stappen(x)
        if not shutil.which(opdracht[0]):
            self.melding.toon(t("'{naam}' kan hier niet open. Haal hem eruit en steek hem er opnieuw in.",
                                "'{naam}' cannot be opened here. Unplug it and plug it in again.").replace(
                                    "{naam}", x.naam), "fout")
            return
        self.bezig.add(x.apparaat)
        self.melding.toon(t(f"'{x.naam}' openen…", f"Opening '{x.naam}'…"), seconden=0)

        def klaar(ok: bool, uitvoer: str) -> None:
            self.bezig.discard(x.apparaat)
            self._zijbalk_sleutels = None
            QTimer.singleShot(0, lambda ok=ok: self._na_schijfklus(ok))
            self.vul_zijbalk()
            nu = self.schijf(x.apparaat)
            if nu and nu.wortel:
                self.melding.hide()
                self._ga_schijf_in(nu, nu.wortel, hele)
            elif ok and " at " in uitvoer:
                self.melding.hide()
                self._ga_schijf_in(x, uitvoer.rsplit(" at ", 1)[1].strip().rstrip("."), hele)
            elif x.op_slot:
                self.melding.toon(t("Openen lukte niet. Klopte het wachtwoord?",
                                    "Opening did not work. Was the password right?"), "fout")
            else:
                self.melding.toon(t(f"'{x.naam}' kon niet open. Haal hem eruit en steek hem er opnieuw in.",
                                    f"'{x.naam}' could not be opened. Unplug it and plug it in again.")
                                  if x.los else
                                  t(f"'{x.naam}' kon niet open. Probeer het nog eens, of kijk in Schijven.",
                                    f"'{x.naam}' could not be opened. Try again, or have a look in Disks.")
                                  + ("\n" + t(f"Reden: {udisks_reden(uitvoer)}", f"Reason: {udisks_reden(uitvoer)}")
                                     if udisks_reden(uitvoer) else ""), "fout")

        self.draai([opdracht], klaar)

    def _ga_schijf_in(self, x: Schijf, wortel: str, hele: bool = False) -> None:
        """Go into an open drive. An old system: to your old home folder on it. A drive you may only look at (its top
        folder belongs to the administrator): say so, with 'Make it mine'."""
        if x.oud_systeem and not hele:
            mappen = oude_thuismappen(wortel)
            eigen = [m for m in mappen if os.access(m, os.R_OK | os.X_OK)]
            doel = eigen[0] if len(eigen) == 1 else (eigen[0].parent if eigen else None)
            if doel is not None:
                self.ga_naar(doel)
                self.melding.toon(
                    t("Dit is je oude thuismap van het oude systeem. Kopieer wat je wilt houden naar je eigen mappen.",
                      "This is your old home folder from the old system. Copy what you want to keep to your own "
                      "folders."), "info", t("Hele schijf", "Whole drive"),
                    lambda w=wortel: self.ga_naar(Path(w)), seconden=12)
                return
            self.ga_naar(Path(wortel))
            if mappen:
                self.melding.toon(t("De oude thuismap hoort bij een ander account van het oude systeem. Je ziet hier "
                                    "de hele schijf.", "The old home folder belongs to another account of the old "
                                    "system. You see the whole drive here."), "let_op", seconden=10)
            return
        self.ga_naar(Path(wortel))
        if kan_eigen_maken(x, wortel):
            self.melding.toon(t(f"Je kunt op '{x.naam}' kijken, maar er nog niets op zetten: de schijf is van de "
                                "beheerder.", f"You can look at '{x.naam}', but not put anything on it yet: the "
                                "drive belongs to the administrator."), "let_op", t("Van mij maken", "Make it mine"),
                              lambda g=x: self.maak_eigen(g), seconden=15)

    def maak_eigen(self, x: Schijf) -> None:
        """'Make it mine': the top folder of a drive inside the computer belongs to root (an old system, a drive set up
        elsewhere), so you cannot put anything on it. pkexec bugos-drive-own makes that one folder yours (polkit
        org.bugos.drive-own asks the administrator password); the files already on it stay as they are."""
        if self._bezig_met(x) or not x.wortel:
            return
        if not shutil.which("pkexec") or not os.path.exists(EIGEN_HULP):
            self.melding.toon(t("Dat kan hier niet.", "That is not possible here."), "fout")
            return
        if not self.vraag_ja(t("Deze schijf van jou maken?", "Make this drive yours?"),
                             t(f"Dan kun je bestanden op '{x.naam}' zetten. Alleen de bovenste map wordt van jou; wat er "
                               "al op staat, blijft zoals het is. BugOS vraagt het beheerderswachtwoord.",
                               f"Then you can put files on '{x.naam}'. Only the top folder becomes yours; what is "
                               "already on it stays as it is. BugOS asks for the administrator password."),
                             t("Van mij maken", "Make it mine")):
            return
        self.beheer(x, [["pkexec", EIGEN_HULP, x.wortel]], t(f"'{x.naam}' van jou maken…", f"Making '{x.naam}' yours…"),
                    t(f"Klaar: '{x.naam}' is van jou. Je kunt er nu bestanden op zetten.",
                      f"Done: '{x.naam}' is yours. You can put files on it now."),
                    t("Dat lukte niet: er is niets veranderd.", "That did not work: nothing was changed."))

    def wis_oud_systeem(self, x: Schijf, opnieuw: bool = False) -> None:
        """'Erase and use as extra storage' for a drive with an old system on it. Is a part of it still closed? Then
        BugOS opens it first (it must see the old system before it erases anything), and asks again."""
        if self._klus_loopt():
            self._wacht_op_klus()
            return
        if self._station_bezig(x.station):
            return
        reden = oud_systeem_bezwaar(x)
        if "nog dicht" in reden and not opnieuw:
            dicht = [["udisksctl", "mount", "-b", s.fs_apparaat or s.apparaat] for s in self.lijst_schijven
                     if s.station == x.station and not s.wortel and not s.op_slot and not s.nieuw]
            if dicht:
                self.bezig.add(x.apparaat)

                def open_klaar(_ok: bool, _uitvoer: str) -> None:
                    self.bezig.discard(x.apparaat)
                    self._zijbalk_sleutels = None
                    self.vul_zijbalk()
                    self.wis_oud_systeem(self.schijf(x.apparaat) or x, opnieuw=True)

                self.draai(dicht, open_klaar)
                return
        if reden:
            self.melding.toon(bezwaar_uitleg(reden), "fout", seconden=12)
            return
        self.wis_interne_schijf(x, oud_systeem=True)

    def uitwerpen_hier(self) -> None:
        hier = schijf_van(self.huidig, self.lijst_schijven)
        if hier and hier.los:
            self.uitwerpen(hier.station)

    def uitwerpen(self, station: str) -> None:
        """Veilig verwijderen: alle delen van de stick dicht, dan de stroom eraf."""
        if self._station_bezig(station):
            return   # de stick, of een stuk ervan, is al bezig (openen, naam wijzigen, repareren, leegmaken)
        delen = [x for x in self.lijst_schijven if x.station == station]
        naam = delen[0].naam if delen else t("De schijf", "The drive")
        # Loopt er in dit venster nog een kopie (naar of van deze schijf)? Dan niet: tussen twee bestanden is de stick
        # even 'vrij', en dan zei BugOS 'je mag hem eruit halen' terwijl het kopiëren nog bezig was (U386).
        if self._klus_loopt():
            self._wacht_op_klus()
            return
        stappen, laatste = uitwerp_stappen(self.lijst_schijven, station)
        if not shutil.which("udisksctl"):
            self.melding.toon(t("Veilig verwijderen kan hier niet.", "Safe removal is not available here."), "fout")
            return
        if not self.in_prullenbak and not self.in_computer and any(
                x.wortel and zit_in(self.huidig, Path(x.wortel)) for x in delen):
            self.ga_naar(thuis())  # zelf niet meer 'in' de stick staan
        self.bezig.add(station)
        self.melding.toon(t(f"'{naam}' veilig verwijderen…", f"Safely removing '{naam}'…"), seconden=0)

        def klaar(ok: bool, _uitvoer: str) -> None:
            self.bezig.discard(station)
            self._zijbalk_sleutels = None
            QTimer.singleShot(0, lambda ok=ok: self._na_schijfklus(ok))
            self.vul_zijbalk()
            if ok:
                self.melding.toon(t(f"Je kunt '{naam}' er nu veilig uithalen.", f"You can now safely remove '{naam}'."),
                                  "goed")
            else:
                self.melding.toon(t(f"'{naam}' is nog bezig. Sluit wat erop openstaat en probeer het opnieuw.",
                                    f"'{naam}' is still busy. Close what is open on it and try again."), "fout")

        self.draai(stappen, klaar, laatste)


# ===================================================== een interne schijf wissen ===
# Wissen kan niet ongedaan worden. Daarom is elke regel hieronder een 'nee' die altijd wint: BugOS wist alleen een
# losse dataschijf in de computer (de oude D: van Windows), en alleen als het álles op die schijf heeft kunnen
# bekijken. Nooit de schijf van BugOS zelf, nooit de schijf waar BugOS van draait (ook niet de live-stick), nooit
# een schijf die het systeem gebruikt (iets wat ergens anders open staat dan bij jou, /etc/fstab, swap, een btrfs
# of RAID over meer schijven), en nooit een schijf waar een besturingssysteem op staat of van opstart.
# Liever een keer 'dat kan hier niet' te veel dan één keer de verkeerde schijf leeg.

# Stukken die iets opstarten of bij een systeem horen: EFI, 'gereserveerd voor Microsoft', Windows-herstel en
# BIOS-opstart (VERBORGEN_TYPES), en de vaste soorten van Linux (systemd 'Discoverable Partitions') en macOS.
OPSTART_TYPES = VERBORGEN_TYPES | {
    "4f68bce3-e8cd-4db1-96e7-fbcaf984b709",  # Linux: het systeem zelf (x86-64)
    "b921b045-1df0-41c3-af44-4c6f280d3fae",  # Linux: het systeem zelf (ARM 64)
    "8484680c-9521-48c6-9c11-b0720656f69e",  # Linux: /usr (x86-64)
    "bc13c2ff-59e6-4262-a352-b275fd6f7172",  # Linux: /boot (XBOOTLDR)
    "0657fd6d-a4ab-43c4-84e5-0933c84b4f4f",  # Linux: swap
    "4d21b016-b534-45c2-a9fb-5c16e091fd2d",  # Linux: /var
    "e6d6d379-f507-44c2-a23c-238f2a3df928",  # Linux: LVM
    "a19d880f-05fc-4d3b-a006-743f0f84911e",  # Linux: RAID
    "48465300-0000-11aa-aa11-00306543ecac",  # macOS: HFS+
    "7c3457ef-0000-11aa-aa11-00306543ecac",  # macOS: APFS
    "426f6f74-0000-11aa-aa11-00306543ecac",  # macOS: opstarten
    "0x82", "0x8e", "0xfd", "0xa5", "0xa6", "0xa9", "0xaf",   # oude indeling: swap, LVM, RAID, BSD, macOS
}
# Een opstartmedium dat als schijf in de computer zit (de live-stick als schijf in een virtuele computer).
OPSTART_FS = {"iso9660", "udf"}
# Waaraan BugOS een besturingssysteem herkent op een stuk dat open staat (bovenin dat stuk).
OS_TEKENS = ("Windows/System32", "bootmgr", "EFI", "etc/os-release", "usr/lib/os-release", "ostree", "boot/loader",
             "loader/entries", "grub", "grub2", "boot/grub", "boot/grub2", "root/ostree", "root/etc/os-release",
             "root/usr/lib/os-release", "@/etc/os-release", "@/usr/lib/os-release")


def _station_lsblk(station: str) -> dict | None:
    """Wat lsblk nu over dit hele apparaat zegt (de ruwe regel, met alle stukken eronder); None als het er niet
    (meer) is."""
    for st in lees_lsblk():
        if (st.get("path") or f"/dev/{st.get('name')}") == station and st.get("type") == "disk":
            return st
    return None


def _identiteit(st: dict) -> tuple:
    """Waaraan je deze schijf herkent, los van wat er open staat: grootte, indeling (met haar eigen nummer) en per
    stuk het pad, de soort, het bestandssysteem, de UUID en de grootte. Zo wordt nooit een andere schijf gewist die
    intussen dezelfde naam (/dev/sdb) kreeg."""
    stukken = tuple((a.get("path") or a.get("name") or "", str(a.get("parttype") or "").lower(), a.get("fstype") or "",
                     str(a.get("uuid") or "").lower(), str(a.get("size") or ""))
                    for a in st.get("children") or [] if a.get("type") == "part")
    return (str(st.get("size") or ""), str(st.get("ptuuid") or "").lower(), str(st.get("pttype") or "").lower(),
            st.get("fstype") or "", stukken)


def _opstart_vlag(a: dict, tabel: str) -> bool:
    """Staat de opstart-vlag aan? Oude indeling (MBR): 'actief' (0x80), zo start de BIOS ervan op (Windows, en
    Linux zoals Anaconda het op een oude pc installeert). GPT: 'nodig voor het platform' (bit 0) of 'legacy BIOS
    bootable' (bit 2)."""
    try:
        vlag = int(str(a.get("partflags") or ""), 16)
    except ValueError:
        return False
    return bool(vlag & 0x80) if tabel == "dos" else bool(vlag & 0x5)


def _os_teken(plek: str) -> bool:
    """Staat er bovenin dit open stuk iets van een besturingssysteem (Windows, Linux, een opstartmap)?"""
    return any(os.path.lexists(os.path.join(plek, teken)) for teken in OS_TEKENS)


def _te_bekijken(a: dict) -> bool:
    """Kon BugOS zien wat er op dit stuk staat? Alleen als het open staat (op een plek van udisks voor jou), of een
    geopend slot is met daarin iets dat open staat. Dicht, op slot of zonder herkenbaar bestandssysteem: niet te
    zien, en wat je niet kunt zien, wist BugOS niet."""
    if _plekken_van(a):
        return True
    kinderen = a.get("children") or []
    return (a.get("fstype") or "") == "crypto_LUKS" and bool(kinderen) and all(_te_bekijken(k) for k in kinderen)


# The old-system rules (the owner's second disk, 2026-12-13): a drive with an older Linux or BugOS on it may be erased
# for extra storage, with its own question. Everything above still holds (never the drive BugOS runs from or uses, never
# fstab, never Windows, nothing that is still open elsewhere), plus: BugOS must recognise the old Linux on an open part,
# the parts it cannot look into may only be its EFI part, its /boot, its swap and the BIOS-boot part, and the computer
# must not have started from this drive (UEFI's BootCurrent; with the old BIOS way BugOS cannot tell, so: no).
OUD_SYSTEEM_TYPES = ESP_TYPES | LINUX_BOOT_TYPES | LINUX_SYSTEM_TYPES | {
    "0657fd6d-a4ab-43c4-84e5-0933c84b4f4f",   # Linux swap
    "0x83", "0x82",                          # Linux and Linux swap on the old (MBR) table
}


def _mag_dicht_blijven(a: dict) -> bool:
    """With an old system: may this part stay closed (unseen)? Its EFI part, /boot, swap or BIOS-boot part."""
    soort, fs = str(a.get("parttype") or "").lower(), a.get("fstype") or ""
    if soort in ESP_TYPES and fs in ("vfat", ""):
        return True
    if fs == "swap" or (soort in LINUX_BOOT_TYPES and fs in LINUX_FS | {"vfat", ""}):
        return True
    return _is_boot_deel(a)


def _start_bezwaar(st: dict) -> str:
    """Did the computer start from this drive this time (or can BugOS not tell)? '' if it surely did not."""
    if not efi_computer():
        return "de computer start op de oude manier (BIOS): niet te zien of hij van deze schijf start"
    eigen = {str(a.get("partuuid") or "").lower() for a in _alle(st) if a.get("partuuid")}
    gestart = opstart_partuuids()
    if gestart is not None:
        return "de computer start van deze schijf" if gestart & eigen else ""
    # The firmware does not say which partition it started from. Then only when the drive BugOS runs from has its own
    # EFI part: then BugOS does not need the one on this drive.
    in_gebruik = stations_in_gebruik()
    for ander in lees_lsblk():
        if (ander.get("kname") or ander.get("name") or "") in in_gebruik and any(
                str(a.get("parttype") or "").lower() in ESP_TYPES for a in _alle(ander)):
            return ""
    return "niet te zien van welke schijf de computer start"


def _bezwaar(st: dict, na_dicht: bool = False, oud_systeem: bool = False) -> str:
    """Waarom deze hele schijf (een lsblk-regel) niet gewist mag worden, in een paar woorden; '' als het mag.

    na_dicht: de laatste controle vlak vóór het wissen, nadat BugOS alles heeft dichtgezet. Dan mag er niets meer
    open staan en niets meer 'boven' een stuk hangen (een geopend slot, LVM).
    oud_systeem: the drive has an old Linux/BugOS on it and you chose 'Erase and use as extra storage' (see above)."""
    if st.get("type") != "disk":
        return "geen hele schijf"
    if st.get("rm") or st.get("hotplug") or st.get("tran") == "usb":
        return "een losse schijf"   # sticks en externe schijven: daarvoor is 'Leegmaken' (exFAT)
    if (st.get("kname") or st.get("name") or "") in stations_in_gebruik():
        return "in gebruik door het systeem"
    tabel = str(st.get("pttype") or "").lower()
    if not tabel and any(str(k.get("parttype") or "").startswith("0x") for k in st.get("children") or []):
        tabel = "dos"   # lsblk zonder PTTYPE: een soort als '0x07' bestaat alleen op de oude indeling (MBR)
    sleutels = fstab_sleutels()
    stukken = [k for k in st.get("children") or [] if k.get("type") == "part"] or ([st] if st.get("fstype") else [])
    if not stukken:
        return "er staat niets op"   # een lege schijf neem je in gebruik, die hoeft niet gewist
    if oud_systeem:
        # A copy of the system disk (the same UUID as something BugOS has open) is never 'an old system'.
        systeem_uuids = {str(a.get("uuid")).lower() for ander in lees_lsblk() for a in _alle(ander)
                         if a.get("uuid") and any(systeem_plek(m) for m in _plekken_van(a))}
        if any(str(a.get("uuid") or "").lower() in systeem_uuids for a in _alle(st) if a.get("uuid")):
            return "een kopie van de systeemschijf"
    linux_gezien = False
    for a in _alle(st):
        soort, fs = str(a.get("parttype") or "").lower(), a.get("fstype") or ""
        if oud_systeem and (soort in WINDOWS_TYPES or fs in ("ntfs", "BitLocker")):
            return "er staat Windows op"
        if soort in OPSTART_TYPES and not (oud_systeem and soort in OUD_SYSTEEM_TYPES):
            return "een opstart- of systeemdeel"
        if _opstart_vlag(a, tabel) and not oud_systeem:
            return "de opstart-vlag staat aan"
        if (fs in VERBORGEN_FS or fs in OPSTART_FS or fs == "BitLocker") and not (oud_systeem and fs == "swap"):
            return "een systeemdeel (swap, LVM, RAID, BitLocker of een opstartmedium)"
        if fstab_noemt(a, sleutels):
            return "staat in /etc/fstab of /etc/crypttab"
        if tabel == "dos" and fs == "ntfs":
            return "Windows op de oude indeling"   # niet te zien of Windows ervan opstart
        for m in _plekken_van(a):
            if systeem_plek(m) or not op_media_plek(m):
                return "in gebruik door het systeem"
            if na_dicht:
                return "staat nog open"
            if windows_teken(m):
                return "er staat Windows op" if oud_systeem else "er staat een besturingssysteem op"
            if linux_teken(m):
                linux_gezien = True
                if not oud_systeem:
                    return "er staat een besturingssysteem op"
            elif _os_teken(m) and not oud_systeem:
                return "er staat een besturingssysteem op"
        if na_dicht and a is not st and a.get("type") != "part":
            return "nog in gebruik (een geopend slot of LVM)"
    if oud_systeem:
        reden = _start_bezwaar(st)
        if reden:
            return reden
        if not na_dicht:
            if not all(_te_bekijken(a) or _mag_dicht_blijven(a) for a in stukken):
                return "nog dicht: BugOS kan niet zien wat erop staat"
            if not linux_gezien:
                return "geen oud systeem herkend"
        return ""
    if not na_dicht and not all(_te_bekijken(a) for a in stukken):
        return "nog dicht: BugOS kan niet zien wat erop staat"
    return ""


def wis_bezwaar(x: Schijf) -> str:
    """Waarom de schijf onder dit stuk niet gewist mag worden; '' als het mag (een interne dataschijf)."""
    if x.soort != "intern" or x.nieuw or not x.station:
        return "geen interne dataschijf"
    st = _station_lsblk(x.station)
    return "niet (meer) gevonden" if st is None else _bezwaar(st)


def oud_systeem_bezwaar(x: Schijf) -> str:
    """Why the drive under this entry (an old system) may not be erased for extra storage; '' if it may."""
    if x.soort != "intern" or x.nieuw or not x.station:
        return "geen interne schijf"
    st = _station_lsblk(x.station)
    return "niet (meer) gevonden" if st is None else _bezwaar(st, oud_systeem=True)


def bezwaar_uitleg(reden: str) -> str:
    """A reason from _bezwaar in plain words for the person at the computer."""
    for sleutel, tekst in (
            # Before 'gebruik': 'gebruikt voor games' has that word in it too.
            ("games", t("Deze schijf wordt gebruikt voor games. Kies eerst 'Niet meer gebruiken voor games'.",
                        "This drive is used for games. Choose 'Stop using for games' first.")),
            ("start van deze schijf", t("De computer start van deze schijf. Dan kan BugOS hem niet wissen.",
                                        "The computer starts from this drive, so BugOS cannot erase it.")),
            ("oude manier", t("Deze computer start op de oude manier (BIOS). Dan kan BugOS niet zien of hij van deze "
                              "schijf start, dus wist het hem niet.",
                              "This computer starts the old way (BIOS). BugOS cannot see whether it starts from this "
                              "drive, so it does not erase it.")),
            ("van welke schijf", t("BugOS kan niet zien van welke schijf de computer start, dus wist het deze niet.",
                                   "BugOS cannot see which drive the computer starts from, so it does not erase this "
                                   "one.")),
            ("Windows", t("Er staat Windows op deze schijf. BugOS wist hem niet.",
                          "Windows is on this drive. BugOS does not erase it.")),
            ("dicht", t("Open de schijf eerst, zodat BugOS kan zien wat erop staat.",
                        "Open the drive first, so BugOS can see what is on it.")),
            ("gebruik", t("BugOS gebruikt deze schijf zelf. Die kun je niet wissen.",
                          "BugOS uses this drive itself. You cannot erase it.")),
            ("fstab", t("BugOS opent deze schijf zelf bij het opstarten (/etc/fstab). Die wist het niet.",
                        "BugOS opens this drive itself when it starts (/etc/fstab). It does not erase it.")),
            ("kopie", t("Dit is een kopie van de schijf van BugOS. Die wist het niet.",
                        "This is a copy of BugOS's own drive. It does not erase it.")),
            ("herkend", t("BugOS herkent hier geen oud systeem.", "BugOS does not recognise an old system here."))):
        if sleutel in reden:
            return tekst
    return t("Deze schijf kun je hier niet wissen.", "You cannot erase this drive here.")


def wisbare_interne_schijf(x: Schijf) -> bool:
    """Mag de interne schijf onder dit stuk helemaal gewist worden? (zie wis_bezwaar)"""
    return not wis_bezwaar(x)


def wis_controle(station: str, voor: tuple, oud_systeem: bool = False) -> bool:
    """De laatste controle, vlak vóór het wissen (nadat alles is dichtgezet): is het nog precies dezelfde schijf,
    staat er niets meer open, en zegt elke regel nog steeds dat het mag? Nee: dan wordt er niets gewist."""
    nu = _station_lsblk(station)
    return nu is not None and _identiteit(nu) == voor and not _bezwaar(nu, na_dicht=True, oud_systeem=oud_systeem)


# 'Make it mine' (see Schijven.maak_eigen and /usr/libexec/bugos-drive-own).
EIGEN_HULP = "/usr/libexec/bugos-drive-own"


def kan_eigen_maken(x: Schijf, wortel: str = "") -> bool:
    """Is this an open drive with a Linux filesystem whose top folder you may not write to (it belongs to the
    administrator)? Then 'Make it mine' helps. Not for FAT/exFAT/NTFS: there the owner is set when it opens."""
    wortel = wortel or x.wortel
    if not wortel or x.soort in ("wolk", "netwerk", "cd") or x.fs not in LINUX_FS:
        return False
    try:
        return os.stat(wortel).st_uid != os.getuid() and not os.access(wortel, os.W_OK)
    except OSError:
        return False


def games_reden(x: Schijf) -> str:
    """Why this drive may not become a games drive (bugos_games_drive.games_refusal, from what lsblk says now); ''
    if it may."""
    st = _station_lsblk(x.station) if x.station else None
    a = gd.find([st], x.fs_apparaat or x.apparaat)[1] if st is not None else None
    return gd.UNSUPPORTED if st is None or a is None else gd.games_refusal(st, a)


def los_in_gebruik(x: Schijf) -> bool:
    """Gebruikt het systeem deze stick of externe schijf zelf (BugOS draait ervan, of hij hangt ergens via
    /etc/fstab)? Dan geen 'Leegmaken'. Dezelfde blik in /proc en /sys als bij een interne schijf."""
    return bool(x.station) and os.path.basename(x.station) in stations_in_gebruik()
