"""BugOS Instellingen: de pagina's Toetsenbord, Opstart-apps en Privacy en beveiliging.

Wat je hiervoor eerst in de (grote) KDE-instellingen moest zoeken, staat nu hier, in gewone woorden. De echte knoppen
staan in bugos_config_meer.
"""

from __future__ import annotations

import bugos_config as bi
from bugos_ui import TAAL, Chip, Knop, Rij, kde_instelling, leeg_groep, px, t, vraag_ja
from bugos_settings_onderdelen import Blad, Keuzes, KiesDialoog, op_achtergrond, schuifje, tegelijk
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
        self.proef = QLineEdit()
        self.proef.setPlaceholderText(t("Houd hier een toets ingedrukt", "Hold down a key here"))
        self.proef.setClearButtonEnabled(True)
        self.proef.setMinimumWidth(px(150))
        g.voeg(Rij("potlood", t("Uitproberen", "Try it"), "", self.proef))
        self.numlock = schuifje(False, lambda aan: self.zet("numlock", aan))
        g.voeg(Rij("getal", t("NumLock aan bij het opstarten", "Num Lock on at startup"),
                   t("Het cijferblok rechts typt dan meteen cijfers", "The number pad on the right then types numbers "
                     "straight away"), self.numlock))

        g2 = self.kaart(t("Sneltoetsen (Win = de Windows-toets)", "Shortcuts (Win = the Windows key)"))
        for icoon, (nl, en), toetsen in bi.SNELTOETSEN:
            chip = Chip(toetsen, "grijs")
            chip.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
            rij = Rij(icoon, t(nl, en), "", chip, hoogte=48)
            rij.titel.setWordWrap(True)   # a long name ('Opnemen starten of stoppen') wraps on a half screen
            g2.voeg(rij)
        meer = Rij("code", t("Sneltoetsen veranderen", "Change shortcuts"),
                   t("Voor gevorderden: opent de sneltoetsen van KDE, het onderdeel waar BugOS op draait",
                     "For advanced users: opens the shortcuts of KDE, the part BugOS runs on"), klikbaar=True)
        meer.geklikt.connect(lambda: None if bi.VOORBEELD else kde_instelling("kcm_keys"))
        g2.voeg(meer)

    def ververs(self) -> None:
        op_achtergrond(self, bi.typen, self.toon)

    def toon(self, ty) -> None:
        if ty is None:
            return
        self.herhalen.zet_stil(ty.herhalen)
        self.wachten.zet(ty.wachten)
        self.snelheid.zet(ty.snelheid)
        self.numlock.zet_stil(ty.numlock)
        for rij in (self.wachten_rij, self.snelheid_rij):
            rij.setEnabled(ty.herhalen)

    def zet(self, wat: str, waarde) -> None:
        if wat == "herhalen":
            for rij in (self.wachten_rij, self.snelheid_rij):
                rij.setEnabled(bool(waarde))

        def klaar(ok) -> None:
            if not ok:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
                self.ververs()
        op_achtergrond(self, lambda: bi.zet_typen(wat, waarde), klaar)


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
        op_achtergrond(self, lambda: bi.zet_opstart(a.id, aan), klaar)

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
        if d.exec() != KiesDialoog.DialogCode.Accepted or not d.gekozen:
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


# ================================================================== privacy ===

class PrivacyPagina(Blad):
    sleutel, icoon = "privacy", "slot"
    titel_nl, titel_en = "Privacy", "Privacy"
    uitleg_nl = "Wat BugOS onthoudt (recente bestanden, het klembord) en de firewall."
    uitleg_en = "What BugOS remembers (recent files, the clipboard) and the firewall."
    zoekwoorden = ("privacy beveiliging veiligheid geschiedenis recent recente bestanden onthouden wissen vergeten "
                   "klembord kopiëren plakken windows-toets v firewall beveiligen verbindingen poorten "
                   "privacy security history recent files remember clear forget clipboard copy paste firewall ports")
    kde = "kcm_activities"

    def bouw(self) -> None:
        g = self.kaart(t("Wat BugOS onthoudt", "What BugOS remembers"))
        self.recent = schuifje(True, lambda aan: self.zet(bi.zet_onthoud_recent, aan, t(
            "Klaar. BugOS onthoudt weer welke bestanden je opent." if aan else
            "Klaar. BugOS onthoudt niet meer welke bestanden je opent.",
            "Done. BugOS remembers the files you open again." if aan else
            "Done. BugOS no longer remembers the files you open.")))
        g.voeg(Rij("klok", t("Onthoud welke bestanden je opende", "Remember the files you opened"),
                   t("Voor 'Aanbevolen' en 'Onlangs gebruikt' in Start, en in je apps",
                     "For Recommended and Recently used in Start, and in your apps"),
                   self.recent))
        wis = Knop(t("Wissen", "Clear"), "gewoon")
        wis.clicked.connect(lambda: self.doe(bi.wis_geschiedenis, t(
            "Gewist. De lijst met recente bestanden is leeg; de bestanden zelf staan er nog gewoon.",
            "Cleared. The list of recent files is empty; the files themselves are still there.")))
        g.voeg(Rij("prullenbak", t("Lijst met recente bestanden wissen", "Clear the list of recent files"),
                   t("Alleen de lijsten, ook 'Onlangs gebruikt' in Start: je bestanden blijven staan",
                     "Only the lists, Recently used in Start too: your files stay"), wis))

        g2 = self.kaart(t("Klembord", "Clipboard"))
        self.klembord = schuifje(True, lambda aan: self.zet(bi.zet_klembord_bewaren, aan))
        g2.voeg(Rij("plak", t("Bewaren na opnieuw opstarten", "Keep after restarting"),
                    t("Win + V laat zien wat je eerder kopieerde", "Win + V shows what you copied earlier"),
                    self.klembord))
        wis2 = Knop(t("Wissen", "Clear"), "gewoon")
        wis2.clicked.connect(lambda: self.doe(bi.wis_klembord, t("Gewist. Het klembord is leeg.",
                                                                 "Cleared. The clipboard is empty.")))
        g2.voeg(Rij("gum", t("Klembordgeschiedenis wissen", "Clear clipboard history"),
                    t("Handig na het kopiëren van een wachtwoord", "Handy after copying a password"), wis2))

        self.fw_kaart = self.kaart(t("Firewall", "Firewall"))
        self.fw = schuifje(True, self.zet_firewall)
        self.fw_rij = Rij("slot", t("Firewall aan", "Firewall on"),
                          t("Houdt verbindingen van buitenaf tegen waar je niet om vroeg. Laat hem aan.",
                            "Blocks connections from outside that you did not ask for. Leave it on."), self.fw)
        self.fw_kaart.voeg(self.fw_rij)
        self.fw.setEnabled(False)   # tot we weten hoe hij staat

    def ververs(self) -> None:
        op_achtergrond(self, lambda: tegelijk(bi.onthoud_recent, bi.klembord_bewaren, bi.firewall), self.toon)

    def toon(self, uitkomst) -> None:
        if not uitkomst:
            return
        recent, klembord, fw = uitkomst
        self.recent.zet_stil(bool(recent))
        self.klembord.zet_stil(bool(klembord))
        self.fw_kaart.setVisible(fw is not None)
        if fw is not None:
            self.fw.zet_stil(bool(fw))
            self.fw.setEnabled(True)
            self.fw_rij.uitleg.setText(
                t("Houdt verbindingen van buitenaf tegen waar je niet om vroeg.",
                  "Blocks connections from outside that you did not ask for.") if fw else
                t("Uit. Zet hem aan: dan kan niemand van buitenaf ongevraagd bij je computer.",
                  "Off. Turn it on: then nobody from outside can reach your computer uninvited."))

    def zet(self, werk, aan: bool, tekst: str = "") -> None:
        def klaar(ok) -> None:
            if ok is False:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
                self.ververs()
            elif tekst:
                self.melding.toon(tekst, "goed")
        op_achtergrond(self, lambda: werk(aan), klaar)

    def doe(self, werk, tekst: str) -> None:
        op_achtergrond(self, werk, lambda ok: self.melding.toon(
            tekst if ok else t("Dat lukte niet helemaal.", "That did not fully work."), "goed" if ok else "fout"))

    def zet_firewall(self, aan: bool) -> None:
        if not aan and not vraag_ja(
                self, t("Firewall uitzetten?", "Turn off the firewall?"),
                t("Zonder firewall kunnen andere computers op hetzelfde netwerk (in een café, op school) ongevraagd "
                  "proberen bij je computer te komen. Zet hem alleen uit als een programma dat echt nodig heeft.",
                  "Without a firewall, other computers on the same network (in a café, at school) can try to reach "
                  "your computer uninvited. Only turn it off if a program really needs that."),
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
