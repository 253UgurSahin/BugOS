"""BugOS Instellingen: de pagina's Toetsenbord, Opstart-apps, Privacy en beveiliging, and Privacy details.

Wat je hiervoor eerst in de (grote) KDE-instellingen moest zoeken, staat nu hier, in gewone woorden. De echte knoppen
staan in bugos_config_meer.
"""

from __future__ import annotations

import bugos_config as bi
import bugos_settings_dependencies as deps
from bugos_ui import TAAL, Chip, Knop, Rij, label, leeg_groep, name_clear_button, px, t, vraag_ja
from bugos_settings_onderdelen import Blad, Keuzes, KiesDialoog, in_order, log_hidden, op_achtergrond, schuifje, tegelijk
from bugos_settings_onderdelen import run_dialog
from bugos_settings_shortcuts import ShortcutChip, show_keys
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QLineEdit


# ============================================================== toetsenbord ===

class ToetsenbordPagina(Blad):
    sleutel, icoon = "toetsenbord", "toetsenbord"
    titel_nl, titel_en = "Toetsenbord", "Keyboard"
    uitleg_nl = "Wat een toets doet als je hem ingedrukt houdt, NumLock, en de sneltoetsen van BugOS."
    uitleg_en = "What a key does when you hold it down, Num Lock, and the shortcuts of BugOS."
    zoekwoorden = ("toetsenbord toets toetsen ingedrukt houden herhalen herhaling vertraging snelheid typen numlock "
                   "num lock cijferblok cijfers sneltoetsen sneltoets windows-toets win toetscombinatie "
                   "keyboard key keys hold repeat repeat delay repeat rate typing numlock number pad shortcuts "
                   "shortcut hotkeys windows key")
    kde = "kcm_keyboard"

    def bouw(self) -> None:
        g = self.kaart(t("Typen", "Typing"))
        self.herhalen = schuifje(True, lambda aan: self.zet("herhalen", aan))
        g.voeg(Rij("toetsenbord", t("Toets ingedrukt houden herhaalt hem", "Holding a key repeats it"),
                   t("Houd je de a ingedrukt, dan komt er aaaaa", "Hold down the a and you get aaaaa"), self.herhalen))
        self.wachten = Keuzes([("kort", t("Kort", "Short")), ("gewoon", t("Gewoon", "Normal")),
                               ("lang", t("Lang", "Long"))])
        self.wachten.gekozen.connect(lambda w: self.zet("wachten", w))
        self.wachten_rij = Rij("klok", t("Wachten voor het herhalen begint", "Wait before repeating starts"),
                               t("Lang: minder kans op per ongeluk dubbele letters",
                                 "Long: less chance of accidental double letters"), self.wachten)
        g.voeg(self.wachten_rij)
        self.snelheid = Keuzes([("langzaam", t("Langzaam", "Slow")), ("gewoon", t("Gewoon", "Normal")),
                                ("snel", t("Snel", "Fast"))])
        self.snelheid.gekozen.connect(lambda w: self.zet("snelheid", w))
        self.snelheid_rij = Rij("herhaal", t("Snelheid van herhalen", "Repeat speed"), "", self.snelheid)
        g.voeg(self.snelheid_rij)
        # Delay and speed do nothing while key repeat is off: disabled, and the row says why.
        self.deps = deps.Notes(self)
        self.deps.attach("keyboard-repeat", self.wachten_rij)
        self.deps.block_also("keyboard-repeat", self.snelheid_rij)
        self.proef = QLineEdit()
        self.proef.setPlaceholderText(t("Houd hier een toets ingedrukt", "Hold down a key here"))
        self.proef.setAccessibleName(t("Uitproberen", "Try it"))
        self.proef.setClearButtonEnabled(True)
        name_clear_button(self.proef)
        self.proef.setMinimumWidth(px(150))
        g.voeg(Rij("potlood", t("Uitproberen", "Try it"), "", self.proef))
        self.numlock = schuifje(False, lambda aan: self.zet("numlock", aan))
        g.voeg(Rij("getal", t("NumLock aan bij het opstarten", "Num Lock on at startup"),
                   t("Het cijferblok rechts typt dan meteen cijfers", "The number pad on the right then types numbers "
                     "straight away"), self.numlock))

        g2 = self.kaart(t("Sneltoetsen (Win = de Windows-toets)", "Shortcuts (Win = the Windows key)"))
        self.chips = {}
        for icoon, (nl, en), toetsen in bi.sneltoetsen():
            self.chips[toetsen] = chip = ShortcutChip(toetsen)
            rij = Rij(icoon, t(nl, en), "", chip, hoogte=48)
            rij.titel.setWordWrap(True)   # a long name ('Opnemen starten of stoppen') wraps on a half screen
            g2.voeg(rij)
        meer = Rij("toetsenbord", t("Sneltoetsen", "Keyboard shortcuts"),
                   t("Alle sneltoetsen bekijken en veranderen", "View and change all shortcuts"), klikbaar=True)
        meer.geklikt.connect(lambda: self.venster.ga_naar("shortcuts"))
        g2.voeg(meer)

    def ververs(self) -> None:
        op_achtergrond(self, bi.typen, self.toon)
        show_keys(self, {standard: chip.show_keys for standard, chip in self.chips.items()})

    def toon(self, ty) -> None:
        if ty is None:
            return
        self.herhalen.zet_stil(ty.herhalen)
        self.wachten.zet(ty.wachten)
        self.snelheid.zet(ty.snelheid)
        self.numlock.zet_stil(ty.numlock)
        self.deps.update(repeat=bool(ty.herhalen))

    def zet(self, wat: str, waarde) -> None:
        if wat == "herhalen":
            self.deps.update(repeat=bool(waarde))

        def klaar(ok) -> None:
            if not ok:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
                self.ververs()
        in_order(self, lambda: bi.zet_typen(wat, waarde), klaar)


# ================================================================ opstarten ===

class OpstartenPagina(Blad):
    sleutel, icoon = "opstarten", "aan"
    titel_nl, titel_en = "Opstart-apps", "Startup apps"
    uitleg_nl = "Apps die vanzelf starten als je inlogt. Hoe minder, hoe sneller je computer klaar is."
    uitleg_en = "Apps that start by themselves when you log in. The fewer, the sooner your computer is ready."
    zoekwoorden = ("opstarten opstart-apps opstartapps opstart automatisch starten vanzelf starten inloggen autostart "
                   "trage start sneller opstarten startup startup apps autostart start automatically login slow boot")
    kde = "kcm_autostart"

    def bouw(self) -> None:
        self.lijst = self.kaart()
        toevoegen = Knop(t("App toevoegen", "Add app"), "gewoon", "lijn:plus")
        toevoegen.clicked.connect(self.toevoegen)
        self.lay.addWidget(toevoegen, 0, Qt.AlignmentFlag.AlignLeft)

    def ververs(self) -> None:
        op_achtergrond(self, lambda: bi.opstart_apps(TAAL), self.toon)

    def toon(self, apps) -> None:
        if apps is None:
            return
        leeg_groep(self.lijst)
        for a in apps:
            ic = QIcon.fromTheme(a.icoon) if a.icoon else QIcon()
            rij = Rij(ic if not ic.isNull() else "apps", a.naam,
                      t("Start vanzelf als je inlogt", "Starts when you log in") if a.aan else
                      t("Start niet vanzelf", "Does not start by itself"),
                      schuifje(a.aan, lambda aan, x=a: self.zet(x, aan)))
            rij.setProperty("app_id", a.id)
            self.lijst.voeg(rij)
        if not apps:
            self.lijst.voeg(Rij("aan", t("Geen apps die vanzelf starten", "No apps start by themselves"),
                                t("Met 'App toevoegen' zet je er een bij.", "Use 'Add app' to add one.")))

    def zet(self, a, aan: bool) -> None:
        def klaar(ok) -> None:
            if not ok:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
            else:
                self.melding.toon(t(f"{a.naam} start voortaan vanzelf als je inlogt.",
                                    f"{a.naam} will now start when you log in.") if aan else
                                  t(f"{a.naam} start niet meer vanzelf. Je kunt hem gewoon zelf openen.",
                                    f"{a.naam} no longer starts by itself. You can still open it yourself."), "goed")
            self.ververs()
        in_order(self, lambda: bi.zet_opstart(a.id, aan), klaar)

    def toevoegen(self) -> None:
        op_achtergrond(self, lambda: tegelijk(lambda: bi.startmenu_apps(TAAL), lambda: bi.opstart_apps(TAAL)),
                       self._kies)

    def _kies(self, uitkomst) -> None:
        if not uitkomst:
            return
        apps, al = uitkomst
        al_ids = {a.id for a in al if a.aan}
        keuzes = [(i, n) for i, n in apps if i not in al_ids]
        d = KiesDialoog(self, t("Welke app moet vanzelf starten?", "Which app should start by itself?"), keuzes,
                        zoek_hint=t("Zoek een app", "Search for an app"))
        if run_dialog(d) != KiesDialoog.DialogCode.Accepted or not d.gekozen:
            return
        gekozen = d.gekozen
        naam = dict(keuzes).get(gekozen, gekozen)

        def klaar(ok) -> None:
            if ok:
                self.melding.toon(t(f"{naam} start voortaan vanzelf als je inlogt.",
                                    f"{naam} will now start when you log in."), "goed")
            else:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
            self.ververs()
        # Stond hij er al (maar uit), dan gaat hij aan; anders komt hij erbij.
        bestond = any(a.id == gekozen for a in al)
        op_achtergrond(self, lambda: bi.zet_opstart(gekozen, True) if bestond else bi.voeg_opstart_toe(gekozen),
                       klaar)


# ===================================================== privacy and security ===
# Like Windows 11 "Privacy & security" and macOS "Privacy & Security": every row is a real setting or a state read from
# the system, no explanations. What BugOS connects to is one click away (Privacy details). The Permissions card (camera,
# location, apps in the background) comes with App permissions.

def _state_chip(tekst: str, goed: bool | None) -> Chip:
    """A state on the right of a row: green when it protects, grey otherwise."""
    chip = Chip(tekst, "goed" if goed else "grijs")
    chip.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    return chip


class PrivacyPagina(Blad):
    sleutel, icoon = "privacy", "slot"
    titel_nl, titel_en = "Privacy en beveiliging", "Privacy and security"
    uitleg_nl = "Diagnostische gegevens, activiteit, netwerk en beveiliging."
    uitleg_en = "Diagnostic data, activity, network and security."
    zoekwoorden = ("privacy beveiliging veiligheid geschiedenis recent recente bestanden onthouden wissen vergeten "
                   "klembord kopiëren plakken windows-toets v firewall beveiligen verbindingen poorten telemetrie "
                   "diagnostische gegevens versleuteling apparaatversleuteling secure boot beveiligd opstarten "
                   "connectiviteit internetcontrole ondertekend "
                   "privacy security history recent files remember clear forget clipboard copy paste firewall ports "
                   "telemetry diagnostics diagnostic data encryption device encryption bitlocker luks secure boot "
                   "connectivity connectivity check captive portal signed updates connections")
    # Extra words for single settings in Settings search (tools/build-settings-index.py), by anchor.
    setting_keywords = {"connectivity-checks": "captive portal network check netwerkcontrole"}
    kde = "kcm_activities"

    def bouw(self) -> None:
        g = self.kaart(t("Diagnostiek", "Diagnostics"))
        g.voeg(Rij("grafiek", t("Diagnosegegevens", "Diagnostic data"),
                   t("Crash- en hulprapporten blijven op deze computer",
                     "Crash and help reports stay on this computer"),
                   _state_chip(t("Niet verstuurd", "Not sent"), True)))
        self.verbindingen_rij = Rij("wereld", t("Verbindingen", "Connections"),
                                    t("Waarmee deze computer verbinding maakt, en wanneer",
                                      "What this computer connects to, and when"), klikbaar=True)
        self.verbindingen_rij.geklikt.connect(lambda: self.venster.ga_naar("privacydetails"))
        g.voeg(self.verbindingen_rij)

        # App permissions (bugos_settings_permissions): camera, microphone, location and files, per Flatpak app.
        g = self.kaart(t("App-machtigingen", "App permissions"))
        self.machtigingen_rij = Rij("apps", t("App-machtigingen", "App permissions"),
                                    t("Camera, microfoon, locatie, meldingen en bestanden",
                                      "Camera, microphone, location, notifications and files"), klikbaar=True)
        self.machtigingen_rij.geklikt.connect(lambda: self.venster.ga_naar("app-permissions"))
        g.voeg(self.machtigingen_rij)

        g = self.kaart(t("Activiteit", "Activity"))
        self.recent = schuifje(True, lambda aan: self.zet(bi.zet_onthoud_recent, aan, t(
            "BugOS onthoudt weer welke bestanden je opent." if aan else
            "BugOS onthoudt niet meer welke bestanden je opent.",
            "BugOS remembers the files you open again." if aan else
            "BugOS no longer remembers the files you open.")))
        g.voeg(Rij("klok", t("Onthoud welke bestanden je opende", "Remember the files you opened"),
                   t("Voor Aanbevolen en Onlangs gebruikt in Start, en in je apps",
                     "For Recommended and Recently used in Start, and in your apps"),
                   self.recent))
        wis = Knop(t("Wissen", "Clear"), "gewoon")
        wis.clicked.connect(lambda: self.doe(bi.wis_geschiedenis, t(
            "Gewist. De lijst met recente bestanden is leeg; de bestanden zelf staan er nog gewoon.",
            "Cleared. The list of recent files is empty; the files themselves are still there.")))
        g.voeg(Rij("prullenbak", t("Recente bestanden wissen", "Clear recent files"),
                   t("Alleen de lijsten, ook Onlangs gebruikt in Start", "Only the lists, Recently used in Start too"),
                   wis))

        # Clipboard history is Klipper's, which only runs in plasmashell: not shown in the BugOS shell.
        self.klembord = schuifje(True, lambda aan: self.zet(bi.zet_klembord_bewaren, aan))
        if bi.klembordgeschiedenis_hier():
            g2 = self.kaart(t("Klembord", "Clipboard"))
            g2.voeg(Rij("plak", t("Bewaren na opnieuw opstarten", "Keep after restarting"),
                        t("Win + V laat zien wat je eerder kopieerde", "Win + V shows what you copied earlier"),
                        self.klembord))
            wis2 = Knop(t("Wissen", "Clear"), "gewoon")
            wis2.clicked.connect(lambda: self.doe(bi.wis_klembord, t("Gewist. Het klembord is leeg.",
                                                                     "Cleared. The clipboard is empty.")))
            g2.voeg(Rij("gum", t("Klembordgeschiedenis wissen", "Clear clipboard history"), "", wis2))

        # Network: NetworkManager's connectivity check (hidden when it has none).
        self.net_kaart = self.kaart(t("Netwerk", "Network"))
        self.net_kop = self.lay.itemAt(self.lay.indexOf(self.net_kaart) - 1).widget()
        self.check = schuifje(True, self.toggle_connectivity_check)
        self.check.setEnabled(False)
        self.check_rij = Rij("wifi", t("Connectiviteitscontrole", "Connectivity checks"),
                             t("Herkent inlogpagina's van wifi-netwerken", "Detects Wi-Fi sign-in pages"), self.check)
        self.net_kaart.voeg(self.check_rij)

        # Security: the firewall (a switch), and states read from the system.
        self.fw_kaart = self.kaart(t("Beveiliging", "Security"))
        self.fw = schuifje(True, self.zet_firewall)
        # The switch, and a click on the rest of the row opens the Firewall sub-page (bugos_settings_firewall).
        self.fw_rij = Rij("slot", t("Firewall", "Firewall"),
                          t("Houdt inkomende verbindingen tegen waar je niet om vroeg",
                            "Blocks incoming connections you did not ask for"), self.fw, klikbaar=True, pijl=True)
        self.fw_rij.geklikt.connect(lambda: self.venster.ga_naar("firewall"))
        self.fw_kaart.voeg(self.fw_rij)
        self.fw.setEnabled(False)   # tot we weten hoe hij staat
        self.fw_rij.hide()
        self.updates_rij = Rij("verversen", t("Updates", "Updates"), "", _state_chip("…", None))
        self.secure_rij = Rij("aan", t("Beveiligd opstarten", "Secure Boot"), "", _state_chip("…", None))
        self.versleuteld_rij = Rij("opslag", t("Apparaatversleuteling", "Device encryption"), "",
                                   _state_chip("…", None))
        for rij in (self.updates_rij, self.secure_rij, self.versleuteld_rij):
            self.fw_kaart.voeg(rij)

    def ververs(self) -> None:
        op_achtergrond(self, lambda: tegelijk(bi.onthoud_recent, bi.klembord_bewaren, bi.firewall,
                                              bi.connectivity_check, bi.updates_signed, bi.secure_boot,
                                              bi.device_encryption), self.toon)

    @staticmethod
    def _set_chip(rij: Rij, tekst: str, goed: bool | None) -> None:
        oud = rij.findChild(Chip)
        if oud is not None:
            oud.setText(tekst)
            oud.soort = "goed" if goed else "grijs"
            oud.thema_veranderd()

    def toon(self, uitkomst) -> None:
        if not uitkomst:
            return
        recent, klembord, fw, check, signed, secure, versleuteld = uitkomst
        self.recent.zet_stil(bool(recent))
        self.klembord.zet_stil(bool(klembord))
        self.net_kaart.setVisible(check is not None)
        self.net_kop.setVisible(check is not None)
        if check is not None:
            self.check.zet_stil(bool(check))
            self.check.setEnabled(True)
        self.fw_rij.setVisible(fw is not None)
        if fw is not None:
            self.fw.zet_stil(bool(fw))
            self.fw.setEnabled(True)
            self.fw_rij.zet_uitleg(t("Houdt inkomende verbindingen tegen waar je niet om vroeg",
                                     "Blocks incoming connections you did not ask for") if fw else
                                   t("Uit · andere apparaten op het netwerk kunnen deze computer bereiken",
                                     "Off · other devices on the network can reach this computer"))
        self.updates_rij.setVisible(signed in ("signed", "unverified"))
        self._set_chip(self.updates_rij, t("Ondertekend door BugOS", "Signed by BugOS") if signed == "signed" else
                       t("Niet geverifieerd", "Not verified"), signed == "signed")
        # Legacy BIOS or UEFI without Secure Boot: no row (bugos_config_meer.secure_boot logs the raw state).
        self.secure_rij.setVisible(secure in ("on", "off"))
        if secure == "unsupported":
            log_hidden("Privacy and security > Secure Boot", "the firmware has no Secure Boot (legacy BIOS or no "
                                                             "SecureBoot EFI variable)")
        self._set_chip(self.secure_rij, t("Aan", "On") if secure == "on" else t("Uit", "Off"), secure == "on")
        self.versleuteld_rij.setVisible(versleuteld != "unknown")
        self._set_chip(self.versleuteld_rij, t("Aan", "On") if versleuteld == "on" else t("Uit", "Off"),
                       versleuteld == "on")
        self.versleuteld_rij.zet_uitleg("" if versleuteld == "on" else
                                        t("Gekozen tijdens de installatie", "Chosen during installation"))

    def zet(self, werk, aan: bool, tekst: str = "") -> None:
        def klaar(ok) -> None:
            if ok is False:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
                self.ververs()
            elif tekst:
                self.melding.toon(tekst, "goed")
        in_order(self, lambda: werk(aan), klaar)

    def doe(self, werk, tekst: str) -> None:
        op_achtergrond(self, werk, lambda ok: self.melding.toon(
            tekst if ok else t("Dat lukte niet helemaal.", "That did not fully work."), "goed" if ok else "fout"))

    def toggle_connectivity_check(self, aan: bool) -> None:
        self.check.setEnabled(False)

        def klaar(ok) -> None:
            self.check.setEnabled(True)
            if not ok:
                self.melding.toon(t("De connectiviteitscontrole kon niet worden gewijzigd.",
                                    "Couldn't change connectivity checks."), "fout")
                self.ververs()
        op_achtergrond(self, lambda: bi.set_connectivity_check(aan), klaar)

    def zet_firewall(self, aan: bool) -> None:
        if not aan and not vraag_ja(
                self, t("Firewall uitzetten?", "Turn off the firewall?"),
                t("Andere apparaten op het netwerk kunnen deze computer dan bereiken.",
                  "Other devices on the network can then reach this computer."),
                t("Uitzetten", "Turn off"), enter_is_nee=True):
            self.fw.zet_stil(True)
            return
        self.fw.setEnabled(False)

        def klaar(ok) -> None:
            if not ok:
                self.melding.toon(t("Dat lukte niet (of je koos Annuleren).", "That did not work (or you cancelled)."),
                                  "fout")
            else:
                self.melding.toon(t("De firewall staat aan." if aan else "De firewall staat uit.",
                                    "The firewall is on." if aan else "The firewall is off."), "goed")
            self.ververs()
        op_achtergrond(self, lambda: bi.zet_firewall(aan), klaar)


# ============================================================ privacy details ===

def connection_text(sleutel: str) -> tuple[str, str]:
    """(name, when) of an entry of connections.json, for the row on Privacy details. ('', '') for an unknown id."""
    teksten = {
        "updates": (t("Systeemupdates", "System updates"),
                    t("Dagelijks, en als je zoekt naar updates", "Daily, and when you check for updates")),
        "apps": (t("Apps en de Winkel", "Apps and the Store"),
                 t("Dagelijks voor app-updates, en als je de Winkel opent",
                   "Daily for app updates, and when you open the Store")),
        "firmware": (t("Firmware-updates", "Firmware updates"),
                     t("Als je Stuurprogramma's opent in de Winkel", "When you open Drivers in the Store")),
        "time": (t("Tijd", "Time"),
                 t("Als de tijd automatisch wordt ingesteld", "While the time is set automatically")),
        "connectivity": (t("Connectiviteitscontrole", "Connectivity checks"),
                         t("Elke 5 minuten zolang je verbonden bent", "Every 5 minutes while connected")),
        "location": (t("Locatie opzoeken", "Location lookups"),
                     t("Als een app om je locatie vraagt", "When an app asks for your location")),
        "direct-apps": (t("Apps van hun makers", "Apps from their makers"),
                        t("Dagelijks, voor apps die de Winkel bij hun maker haalde",
                          "Daily, for apps the Store installed from their makers")),
        "android": (t("Android-apps", "Android apps"),
                    t("Alleen als je Android-apps instelt of installeert",
                      "Only when you set up or install Android apps")),
        "developer": (t("Ontwikkelaarsmodus", "Developer mode"),
                      t("Alleen als je hem aanzet of een .rpm- of .deb-programma installeert",
                        "Only when you turn it on or install a .rpm or .deb program")),
        "cloud-backup": (t("Cloudback-up", "Cloud backup"),
                         t("Dagelijks, alleen als Cloudback-up aan staat", "Daily, only when Cloud backup is on")),
        "microsoft-365": (t("Microsoft 365", "Microsoft 365"),
                          t("Alleen als je een Microsoft 365-app opent", "Only when you open a Microsoft 365 app")),
        "radio": (t("Radiozenders", "Radio stations"),
                  t("Alleen als je zenders zoekt in Muziek", "Only when you search for stations in Music")),
        "family-dns": (t("Gezinsveilige DNS", "Family-safe DNS"),
                       t("Elke DNS-opzoeking, alleen als Gezinsveilige DNS aan staat (de gekozen dienst)",
                         "Every DNS lookup, only when Family-safe DNS is on (the chosen service)")),
        "fsr4": (t("FSR 4-upgrade", "FSR 4 upgrade"),
                 t("Proton haalt het bestand van AMD als de schakelaar aan staat",
                   "Proton downloads AMD's file when the switch is on")),
        "dlss": (t("DLSS-upgrade", "DLSS upgrade"),
                 t("Proton haalt de bestanden van Nvidia als de schakelaar aan staat",
                   "Proton downloads Nvidia's files when the switch is on")),
        "mods": (t("Modmanagers", "Mod managers"), t("Alleen als je er een gebruikt", "Only when you use one")),
        "firefox": (t("Diagnostische gegevens van Firefox", "Firefox diagnostic data"),
                    t("Standaard uit · aan te zetten in Firefox", "Off by default · can be turned on in Firefox")),
    }
    return teksten.get(sleutel, ("", ""))


CONNECTION_ICONS = {"updates": "verversen", "apps": "apps", "firmware": "videokaart", "time": "klok", "connectivity": "wifi",
                    "location": "punaise", "direct-apps": "download", "android": "telefoon", "developer": "code",
                    "cloud-backup": "wolk", "microsoft-365": "document", "radio": "radio", "family-dns": "gezin", "fsr4": "videokaart",
                    "dlss": "videokaart", "mods": "spel", "firefox": "wereld"}


class PrivacyDetailsPage(Blad):
    """A sub-page of Privacy and security: every connection BugOS makes, from /usr/share/bugos/privacy/
    connections.json, with when, and a click to the page that turns it off."""

    sleutel, icoon = "privacydetails", "wereld"
    titel_nl, titel_en = "Privacydetails", "Privacy details"
    uitleg_nl = "Waarmee BugOS verbinding maakt, en wanneer."
    uitleg_en = "What BugOS connects to, and when."
    zoekwoorden = ("privacydetails verbindingen servers telemetrie wat stuurt bugos netwerkverkeer "
                   "privacy details connections servers hosts telemetry what does bugos send network traffic")

    def bouw(self) -> None:
        self.bugos_kaart = self.kaart(t("Verbindingen die BugOS maakt", "Connections BugOS makes"))
        self.apps_kaart = self.kaart(t("Apps", "Apps"))
        self.rijen: dict[str, Rij] = {}
        self.voetregel = label(t("Apps uit de Winkel volgen hun eigen privacybeleid.",
                                 "Apps from the Store follow their own privacy policies."), "klein")
        self.voetregel.setContentsMargins(4, 0, 0, 0)
        self.lay.addWidget(self.voetregel)

    def ververs(self) -> None:
        op_achtergrond(self, bi.connections, self.toon)

    def toon(self, lijst) -> None:
        if lijst is None:
            return
        leeg_groep(self.bugos_kaart)
        leeg_groep(self.apps_kaart)
        self.rijen = {}
        for c in lijst:
            naam, wanneer = connection_text(c.id)
            if not naam:
                continue
            uitleg = " · ".join(x for x in (c.to, wanneer) if x)
            rij = Rij(CONNECTION_ICONS.get(c.id, "wereld"), naam, uitleg, klikbaar=bool(c.page))
            if c.page:
                rij.geklikt.connect(lambda p=c.page: self.venster.ga_naar(p))
            (self.apps_kaart if c.group == "apps" else self.bugos_kaart).voeg(rij)
            self.rijen[c.id] = rij
        if not self.rijen:
            self.bugos_kaart.voeg(Rij("kruis", t("De lijst kon niet worden gelezen", "Couldn't read the list"), ""))
