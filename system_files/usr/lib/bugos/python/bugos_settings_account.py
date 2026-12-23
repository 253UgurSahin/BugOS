"""BugOS Instellingen: de pagina's Tijd en taal, en Inloggen en wachtwoord."""

from __future__ import annotations

import os
import tempfile
import time
from datetime import datetime

import bugos_config as bi
import bugos_family as fam
import bugos_settings_dependencies as deps
from bugos_base import RICHTING
from bugos_ui import TAAL, Banner, Knop, Rij, label, leeg_groep, ronde_pixmap, t, vraag_ja, vraag_tekst
from bugos_settings_onderdelen import (
    Blad, Doorloop, Keuzes, KiesDialoog, WachtwoordDialoog, in_order, meer_knop, op_achtergrond, schuifje, show_choice,
    tegelijk, run_dialog)
from PySide6.QtCore import QDate, QDateTime, QLocale, Qt, QTime, QTimer
from PySide6.QtGui import QIcon, QImage, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QDateEdit, QDialog, QGridLayout, QHBoxLayout, QLineEdit, QTimeEdit, QVBoxLayout, QWidget,
)
import bugos_kiezer as kiezer   # de BugOS-bestandskiezer (in de stijl van Bestanden), niet die van KDE
from bugos_settings_shortcuts import in_words, show_keys


# ============================================================ tijd en taal ===

DAGEN = (("maandag", "Monday"), ("dinsdag", "Tuesday"), ("woensdag", "Wednesday"), ("donderdag", "Thursday"),
         ("vrijdag", "Friday"), ("zaterdag", "Saturday"), ("zondag", "Sunday"))
MAANDEN = (("januari", "January"), ("februari", "February"), ("maart", "March"), ("april", "April"), ("mei", "May"),
           ("juni", "June"), ("juli", "July"), ("augustus", "August"), ("september", "September"),
           ("oktober", "October"), ("november", "November"), ("december", "December"))


def _klok(d: datetime) -> str:
    """De tijd zoals de klok op de taakbalk hem schrijft: 14:58, of 2:58 PM als je notatie Amerikaans is (LC_TIME)."""
    return QLocale.system().toString(QTime(d.hour, d.minute), QLocale.FormatType.ShortFormat)


def nu_tekst() -> str:
    d = datetime.now().astimezone()
    dag, maand = DAGEN[d.weekday()], MAANDEN[d.month - 1]
    return t(f"{dag[0].capitalize()} {d.day} {maand[0]} {d.year} · {_klok(d)}", _engels_nu(d))


def _engels_nu(d: datetime) -> str:
    """In het Engels zoals je regio het schrijft: 9 November 2026 (Ierland, VK) of November 9, 2026, en 14:05 of
    2:05 PM zoals de klok op de taakbalk (U445). Ook voor Duits, Frans, Turks…: die krijgen de Engelse tekst van
    BugOS, maar de datum zoals hun eigen taal hem schrijft (Montag, 9. November 2026) (U452).
    Alleen zonder regio (C/POSIX): de Amerikaanse volgorde, 24 uur."""
    loc = QLocale.system()
    if loc.language() in (QLocale.Language.C, QLocale.Language.Dutch):
        dag, maand = DAGEN[d.weekday()], MAANDEN[d.month - 1]
        klok = f"{d:%H:%M}" if loc.language() == QLocale.Language.C else _klok(d)
        return f"{dag[1]} {maand[1]} {d.day}, {d.year} · {klok}"
    datum = loc.toString(QDate(d.year, d.month, d.day), QLocale.FormatType.LongFormat)
    tijd = loc.toString(QTime(d.hour, d.minute), QLocale.FormatType.ShortFormat)
    return f"{datum} · {tijd}"


def _met_heel_jaar(formaat: str) -> str:
    """'M/d/yy' -> 'M/d/yyyy': in een datumveld liever het hele jaartal (26 kan ook 1926 zijn)."""
    return formaat if "yyyy" in formaat else formaat.replace("yy", "yyyy")


def regio_naam(code: str) -> str:
    """'nl_BE' -> 'België (Nederlands)'; een regio die niet in de lijst staat, heet zoals Qt hem noemt."""
    for c, nl, en in bi.REGIOS:
        if c == code:
            return t(nl, en)
    return QLocale(code).nativeTerritoryName() or code


def regio_voorbeeld(code: str, met_week: bool = True) -> str:
    """Zo ziet het eruit in die regio: '11-11-2026 14:58 · week begint op maandag'."""
    loc = QLocale(code)
    voorbeeld = loc.toString(QDateTime.currentDateTime(), QLocale.FormatType.ShortFormat)
    # Arabische notaties hebben tekens voor rechts-naar-links; in een lijst van links naar rechts gooien die de
    # volgorde door elkaar ('1113:27 2026/11/'). Zonder die tekens staat er gewoon 11/11/2026 13:27.
    voorbeeld = "".join(c for c in voorbeeld if c not in RICHTING)
    if met_week:
        dag = DAGEN[loc.firstDayOfWeek().value - 1]
        voorbeeld += " · " + t("week begint op {dag}", "week starts on {dag}").format(dag=t(dag[0], dag[1]))
    return voorbeeld


class KlokDialoog(QDialog):
    """De klok zelf zetten (geen internet): een datum en een tijd, zoals je regio ze schrijft (ook AM/PM)."""

    def __init__(self, ouder: QWidget):
        super().__init__(ouder)
        self.setModal(True)   # shown with exec(); said here too, for KWin's bar (own-title-bar, test_kwin_bugos)
        self.setWindowTitle(t("Klok zelf instellen", "Set the clock yourself"))
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(t("Klok zelf instellen", "Set the clock yourself"), "kop2"))
        lay.addWidget(label(t("Kies de datum en de tijd.", "Choose the date and time."), "klein"))
        loc = QLocale.system()
        rooster = QGridLayout()
        rooster.setHorizontalSpacing(12)
        rooster.setVerticalSpacing(4)
        self.datum = QDateEdit(QDate.currentDate())
        self.datum.setCalendarPopup(True)
        self.datum.setDateRange(QDate(2020, 1, 1), QDate(2099, 12, 31))
        self.datum.setDisplayFormat(_met_heel_jaar(loc.dateFormat(QLocale.FormatType.ShortFormat)))
        self.datum.setAccessibleName(t("Datum", "Date"))
        nu = QTime.currentTime()
        self.tijd = QTimeEdit(QTime(nu.hour(), nu.minute()))
        self.tijd.setDisplayFormat(loc.timeFormat(QLocale.FormatType.ShortFormat))
        self.tijd.setAccessibleName(t("Tijd", "Time"))
        for veld in (self.datum, self.tijd):
            veld.setMinimumHeight(32)  # VELD_HOOGTE in bugos_pages.py
        rooster.addWidget(label(t("Datum", "Date"), "klein"), 0, 0)
        rooster.addWidget(label(t("Tijd", "Time"), "klein"), 0, 1)
        rooster.addWidget(self.datum, 1, 0)
        rooster.addWidget(self.tijd, 1, 1)
        rooster.setColumnStretch(0, 3)
        rooster.setColumnStretch(1, 2)
        lay.addLayout(rooster)
        lay.addSpacing(4)
        knoppen = QHBoxLayout()
        knoppen.setSpacing(8)
        knoppen.addStretch(1)
        weg = Knop(t("Annuleren", "Cancel"), "stil")
        weg.clicked.connect(self.reject)
        ok = Knop(t("Klok zetten", "Set clock"), "hoofd")
        ok.clicked.connect(self.accept)
        ok.setDefault(True)
        knoppen.addWidget(weg)
        knoppen.addWidget(ok)
        lay.addLayout(knoppen)
        self.datum.setFocus()

    @property
    def wanneer(self) -> datetime:
        d, u = self.datum.date(), self.tijd.time()
        return datetime(d.year(), d.month(), d.day(), u.hour(), u.minute())


class TijdPagina(Blad):
    sleutel, icoon = "tijd", "klok"
    titel_nl, titel_en = "Tijd en taal", "Time and language"
    uitleg_nl = "Klok, tijdzone, taal en toetsenbord."
    uitleg_en = "Clock, time zone, language and keyboard."
    zoekwoorden = ("tijd klok datum tijdzone zomertijd wintertijd taal nederlands engels language land time clock "
                   "date time zone timezone daylight saving language english dutch region "
                   "notatie datum tijd 12 24 uur am pm eerste dag week maandag zondag regio land formaat format "
                   "region country first day week monday sunday keyboard toetsenbord toetsenbordindeling indeling "
                   "azerty qwerty qwertz layout keyboard layout accenten accents")
    # Extra words for single settings in Settings search (tools/build-settings-index.py), by anchor.
    setting_keywords = {"sign-in-screen": "login screen log in"}
    kde = "kcm_regionandlang"

    def bouw(self) -> None:
        g = self.kaart()
        self.auto = schuifje(True, self.zet_auto)
        # De regel toont de klok; het schuifje zelf zet de tijd vanzelf goed (anders noemt een schermlezer de tijd).
        self.auto.setAccessibleName(t("Tijd vanzelf instellen", "Set the time automatically"))
        self.klok_rij = Rij("klok", nu_tekst(), "", self.auto)
        g.voeg(self.klok_rij)
        # Zelf de klok gelijkzetten: een eigen venster van BugOS (vroeger KDE's Datum en tijd) (U474).
        self.zelf_rij = Rij("klok", t("Klok zelf instellen…", "Set the clock yourself…"),
                            t("Datum en tijd met de hand", "Date and time by hand"), klikbaar=True)
        self.zelf_rij.geklikt.connect(self.klok_zetten)
        g.voeg(self.zelf_rij)
        self.tik = QTimer(self)
        self.tik.setInterval(20000)
        self.tik.timeout.connect(lambda: self.klok_rij.zet_titel(nu_tekst()))
        self.tik.start()
        zone_knop = Knop(t("Andere tijdzone…", "Other time zone…"), "gewoon")
        zone_knop.clicked.connect(self.kies_zone)
        self.zone_rij = Rij("wereld", t("Tijdzone", "Time zone"), "", zone_knop)
        g.voeg(self.zone_rij)
        g2 = self.kaart(t("Taal", "Language"))
        taal_knop = Knop(t("Andere taal…", "Other language…"), "gewoon")
        taal_knop.clicked.connect(self.kies_taal)
        self.taal_rij = Rij("praten", t("Taal van BugOS", "Language of BugOS"), "", taal_knop)
        g2.voeg(self.taal_rij)
        self.taal_kaart = g2
        self.taal_banner = None   # 'Sign out to apply the new language', made when needed (show_language_notice)
        # Hoe je de datum en de tijd schrijft (12 of 24 uur, de eerste dag van de week): los van de taal.
        regio_knop = Knop(t("Andere notatie…", "Other format…"), "gewoon")
        regio_knop.clicked.connect(self.kies_regio)
        self.regio = ""
        self.regio_rij = Rij("klok", t("Notatie", "Formats"), t("Even kijken…", "Checking…"), regio_knop)
        g2.voeg(self.regio_rij)
        self.lay.addWidget(label(t("De apps van BugOS zijn er in het Nederlands en Engels. KDE en andere apps "
                                   "gebruiken de taal die je kiest.",
                                   "The apps of BugOS are in English and Dutch. KDE and other apps use the "
                                   "language you choose."), "klein"))
        # Toetsenborden: eerst 'even kijken', tot ze gelezen zijn (I16).
        self.g3 = self.kaart(t("Toetsenbord", "Keyboard"))
        self.toetsenbord_lijst: list[bi.Indeling] = []
        self.toetsenbord_rijen: list[Rij] = []
        self.toetsenbord_namen: dict = {}
        self.inlog_rij: Rij | None = None
        self.vul_toetsenborden(None, bi.Indeling("us"), False, {})

    def ververs(self) -> None:
        op_achtergrond(self, lambda: tegelijk(bi.tijd, bi.taal), self.toon)
        # Wat er verder op de pagina staat in een tweede klusje: toon() blijft zoals het was (tests roepen het aan).
        # (Alles tegelijk, niet na elkaar: zie tegelijk.)
        op_achtergrond(self, lambda: tegelijk(bi.toetsenborden, bi.systeem_toetsenbord,
                                              lambda: bi.gebruiker().beheerder, lambda: dict(bi.alle_toetsenborden()),
                                              bi.regio), self.toon_rest)

    def toon_rest(self, uitkomst) -> None:
        if not isinstance(uitkomst, tuple):   # niet te lezen: dan wat we weten, nooit eeuwig 'even kijken'
            uitkomst = (self.toetsenbord_lijst or [bi.Indeling("us")], bi.Indeling("us"), False, {}, self.regio)
        lijst, systeem, beheerder, beschrijvingen, regio = uitkomst
        self.vul_toetsenborden(lijst, systeem, beheerder, beschrijvingen)
        if regio:
            self.regio = regio
            self.regio_rij.zet_uitleg(f"{regio_naam(regio)} · {regio_voorbeeld(regio)}")

    def kies_regio(self) -> None:
        huidig = self.regio
        items = [(c, f"{t(nl, en)} — {regio_voorbeeld(c, met_week=False)}") for c, nl, en in bi.REGIOS]
        items.sort(key=lambda x: x[1].casefold())
        d = KiesDialoog(self, t("Kies een notatie", "Choose a format"), items,
                        huidig, t("Zoek een land", "Search a country"))
        if not run_dialog(d) or d.gekozen in (None, huidig):
            return
        code = d.gekozen

        def klaar(ok) -> None:
            if ok is True:
                self.melding.toon(t("Meld je af om de nieuwe notatie overal te gebruiken.",
                                    "Sign out to use the new format everywhere."), "goed",
                                  t("Nu afmelden", "Sign out now"), bi.afmelden, seconden=0)
            else:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
            self.ververs()

        op_achtergrond(self, lambda: bi.zet_regio(code), klaar)

    # ------------------------------------------------------------ toetsenbord ---

    def vul_toetsenborden(self, lijst: list[bi.Indeling] | None, systeem: bi.Indeling, beheerder: bool,
                          beschrijvingen: dict) -> None:
        """De kaart Toetsenbord: je toetsenborden (de eerste wordt eerst gebruikt), 'Toetsenbord toevoegen…' en,
        voor een beheerder, het inlogscherm als dat een ander toetsenbord heeft."""
        leeg_groep(self.g3)
        self.toetsenbord_rijen, self.inlog_rij = [], None
        if lijst is None:
            self.g3.voeg(Rij("toetsenbord", t("Even kijken…", "Checking…")))
            return
        self.toetsenbord_lijst = list(lijst)
        self.toetsenbord_namen = {ind: bi.toetsenbord_naam(ind, beschrijvingen.get(ind, "")) for ind in lijst}
        for i, ind in enumerate(lijst):
            # (Wat VS-Internationaal doet, staat al in de naam: "accenten met ' en \"".)
            uitleg = t("Wordt eerst gebruikt", "Used first") if i == 0 and len(lijst) > 1 else ""
            rechts = meer_knop(lambda ind=ind: self.menu_toetsenbord(ind)) if len(lijst) > 1 else None
            rij = Rij("toetsenbord", self.toetsenbord_namen[ind], uitleg, rechts)
            rij.indeling = ind
            self.g3.voeg(rij)
            self.toetsenbord_rijen.append(rij)
        if len(lijst) >= bi.MAX_TOETSENBORDEN:
            self.voeg_toetsenbord = Rij("toetsenbord", t("Toetsenbord toevoegen…", "Add a keyboard…"),
                                        t("Hooguit 4 toetsenborden", "At most 4 keyboards"))
        else:
            self.voeg_toetsenbord = Rij("toetsenbord", t("Toetsenbord toevoegen…", "Add a keyboard…"),
                                        t("Wisselen: Windows-toets + spatie", "Switch: Windows key + Space")
                                        if len(lijst) > 1 else
                                        t("Bijvoorbeeld AZERTY of US-Internationaal",
                                          "For example AZERTY or US-International"), klikbaar=True)
            self.voeg_toetsenbord.geklikt.connect(self.toetsenbord_toevoegen)
        self.g3.voeg(self.voeg_toetsenbord)
        if beheerder and lijst and systeem != lijst[0]:
            knop = Knop(t("Ook daar gebruiken", "Use it there too"), "gewoon")
            knop.clicked.connect(lambda _c=False, ind=lijst[0]: self.zet_inlogscherm(ind))
            naam = self.toetsenbord_namen.get(systeem) or bi.toetsenbord_naam(systeem, beschrijvingen.get(systeem, ""))
            self.inlog_rij = Rij("slot", t("Inlogscherm", "Sign-in screen"),
                                 t("Gebruikt nu {naam}", "Uses {naam} now").format(naam=naam), knop)
            self.g3.voeg(self.inlog_rij)

    def menu_toetsenbord(self, ind: bi.Indeling) -> list:
        lijst = self.toetsenbord_lijst
        items = []
        if lijst and lijst[0] != ind:
            items.append(("vink", t("Als eerste gebruiken", "Use first"),
                          lambda: self.zet_toetsenborden([ind] + [x for x in lijst if x != ind])))
        if len(lijst) > 1:
            items.append(("prullenbak", t("Weghalen", "Remove"),
                          lambda: self.zet_toetsenborden([x for x in lijst if x != ind], weg=ind)))
        return items

    def zet_toetsenborden(self, nieuw: list[bi.Indeling], weg: bi.Indeling | None = None) -> None:
        naam = self.toetsenbord_namen.get(weg, "") if weg else ""

        def klaar(ok) -> None:
            if ok is True and weg:
                self.melding.toon(t("{naam} is weggehaald.", "{naam} has been removed.").format(naam=naam), "goed")
            elif ok is True:
                self.melding.toon(t("Klaar.", "Done."), "goed")
            else:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
            self.ververs()

        op_achtergrond(self, lambda: bi.zet_toetsenborden(nieuw), klaar)

    def toetsenbord_toevoegen(self) -> None:
        # Honderden toetsenborden met hun naam in jouw taal: eerst op de achtergrond, dan pas de keuzelijst.
        gekozen = set(self.toetsenbord_lijst)

        def werk():
            bekend = [(bi.Indeling(lay, var), t(naam_nl, naam_en)) for lay, var, naam_nl, naam_en in bi.BEKEND]
            al = {ind for ind, _n in bekend}
            rest = sorted(((ind, bi.toetsenbord_naam(ind, b)) for ind, b in bi.alle_toetsenborden()
                           if ind not in al), key=lambda x: x[1].casefold())
            return [(ind, naam) for ind, naam in bekend + rest if ind not in gekozen]

        op_achtergrond(self, werk, self.toetsenbord_kiezen)

    def toetsenbord_kiezen(self, items) -> None:
        if not isinstance(items, list) or not items:
            self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
            return
        d = KiesDialoog(self, t("Kies een toetsenbord", "Choose a keyboard"), items, None,
                        t("Zoek, bijvoorbeeld Belgisch of AZERTY", "Search, for example Belgian or AZERTY"))
        if not run_dialog(d) or d.gekozen is None:
            return
        self.zet_toetsenborden(self.toetsenbord_lijst + [d.gekozen])

    def zet_inlogscherm(self, ind: bi.Indeling) -> None:
        self.melding.toon(t(*BEZIG), seconden=120)

        def klaar(ok) -> None:
            self.melding.toon(t("Het inlogscherm gebruikt nu ook dit toetsenbord.",
                                "The sign-in screen now uses this keyboard too.") if ok is True else
                              t("Dat lukte niet.", "That did not work."), "goed" if ok is True else "fout")
            self.ververs()

        op_achtergrond(self, lambda: bi.zet_systeem_toetsenbord(ind), klaar)

    def toon(self, uitkomst) -> None:
        if not uitkomst:
            return
        tijd, code = uitkomst
        self.auto.zet_stil(tijd.auto)
        self.klok_rij.zet_titel(nu_tekst())
        if not tijd.auto:
            uitleg = t("Zelf ingesteld", "Set manually")
        elif tijd.gelijk:
            uitleg = t("Wordt vanzelf gelijkgezet via internet", "Set automatically over the internet")
        else:
            uitleg = t("Wacht op internet om de klok gelijk te zetten", "Waiting for the internet to set the clock")
        self.klok_rij.zet_uitleg(uitleg)
        self.zelf_rij.setVisible(not tijd.auto)
        self.zone_rij.zet_uitleg(bi.mooie_zone(tijd.zone))
        self.taal_rij.zet_uitleg(next((n for c, _l, n in bi.TALEN if c == code), code))
        self.show_language_notice(bi.language_pending(code, TAAL))

    def show_language_notice(self, shown: bool) -> None:
        """Like Windows: after a language change, one line above the Language card with Sign out now, until you sign
        out (bi.language_pending survives closing Settings). No popup."""
        if not shown:
            if self.taal_banner is not None:
                self.taal_banner.hide()
            return
        if self.taal_banner is None:
            self.taal_banner = Banner()
            self.taal_afmelden = Knop(t("Nu afmelden", "Sign out now"), "hoofd")
            # The same sign-out as the Start menu (bugos-start-data --aan-uit uitloggen: KDE's LogoutPrompt).
            self.taal_afmelden.clicked.connect(lambda _c=False: bi.afmelden())
            self.taal_banner.layout().addWidget(self.taal_afmelden, 0, Qt.AlignmentFlag.AlignVCenter)
            self.lay.insertWidget(self.lay.indexOf(self.taal_kaart), self.taal_banner)
        self.taal_banner.zet(t("Meld je af om de nieuwe taal te gebruiken.", "Sign out to apply the new language."), "info")

    def zet_auto(self, aan: bool) -> None:
        # Ook als het niet lukte (bijv. Annuleren bij het wachtwoord) opnieuw lezen: dan springt het schuifje terug.
        # Zolang het wachtwoord gevraagd wordt, staat het schuifje op slot en zegt de regel wat er gebeurt: eerst stond
        # het al op 'uit' terwijl de vraag nog open was (B-04).
        self.auto.setEnabled(False)
        self.klok_rij.zet_uitleg(t("Even geduld… BugOS vraagt misschien je wachtwoord.",
                                   "One moment… BugOS may ask for your password."))

        def klaar(ok) -> None:
            self.auto.setEnabled(True)
            self.ververs()
            if not ok:
                self.melding.toon(t("Dat lukte niet. Er is niets veranderd.", "That did not work. Nothing changed."),
                                  "fout")
        op_achtergrond(self, lambda: bi.zet_tijd_auto(aan), klaar)

    def klok_zetten(self) -> None:
        d = KlokDialoog(self)
        if not run_dialog(d):
            return
        wanneer = d.wanneer
        self.melding.toon(t("Klok wordt gezet… BugOS vraagt je wachtwoord.",
                            "Setting the clock… BugOS asks for your password."), seconden=120)

        def klaar(uitkomst) -> None:
            ok, reden = uitkomst if isinstance(uitkomst, tuple) else (False, "fout")
            if ok:
                self.melding.toon(t("De klok is gezet.", "The clock has been set."), "goed")
                self.klok_rij.zet_titel(nu_tekst())
            elif reden == "auto":
                self.melding.toon(t("Zet eerst 'Tijd vanzelf instellen' uit.",
                                    "Turn off 'Set the time automatically' first."), "fout")
            else:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
            self.ververs()

        op_achtergrond(self, lambda: bi.zet_klok(wanneer), klaar)

    def kies_zone(self) -> None:
        # timedatectl kan even duren: eerst op de achtergrond ophalen, dan pas de keuzelijst.
        op_achtergrond(self, lambda: (bi.tijd().zone, bi.tijdzones()), self.kies_zone_uit)

    def kies_zone_uit(self, uitkomst) -> None:
        if not isinstance(uitkomst, tuple):
            self.melding.toon(t("De tijdzones konden niet geladen worden.", "Could not load the time zones."), "fout")
            return
        huidig, zones = uitkomst
        # Op de naam in jouw taal, en ook op de Engelse naam (Athene en Athens) (B-17).
        d = KiesDialoog(self, t("Kies een tijdzone", "Choose a time zone"),
                        [(z, bi.mooie_zone(z)) for z in zones], huidig,
                        t("Zoek een stad, bijvoorbeeld Amsterdam", "Search a city, for example London"),
                        zoekwoorden=bi.zone_zoekwoorden)
        if not run_dialog(d) or d.gekozen == huidig:
            return
        zone = d.gekozen
        self.melding.toon(t("Tijdzone wordt gezet… BugOS vraagt misschien je wachtwoord.",
                            "Setting the time zone… BugOS may ask for your password."), seconden=60)

        def klaar(ok) -> None:
            if ok:
                time.tzset()   # anders blijft dit programma de oude tijdzone gebruiken (en de klok bovenaan de oude tijd)
            self.melding.toon(t("De klok staat nu op {zone}.", "The clock is now set to {zone}.").format(
                zone=bi.mooie_zone(zone)) if ok else
                              t("Dat lukte niet.", "That did not work."), "goed" if ok else "fout")
            self.ververs()

        op_achtergrond(self, lambda: bi.zet_tijdzone(zone), klaar)

    def kies_taal(self) -> None:
        huidig = bi.taal()
        d = KiesDialoog(self, t("Kies een taal", "Choose a language"), [(c, n) for c, _l, n in bi.TALEN], huidig)
        if not run_dialog(d) or d.gekozen == huidig:
            return
        code = d.gekozen

        def klaar(ok) -> None:
            if ok:
                # The notice above the Language card says what to do, and stays until you sign out.
                bi.set_language_pending(code, TAAL)
                self.show_language_notice(code != TAAL)
            else:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
            self.ververs()

        op_achtergrond(self, lambda: bi.zet_taal(code), klaar)


# ================================================== inloggen en wachtwoord ===

def square_photo(path: str, side: int, limit: int = 256) -> QImage:
    """The middle of a photo, as a square of `side` pixels, upright: a phone saves a photo as the sensor saw it and writes in
    the file which way to turn it (B635). A JPEG is read small at once, so one of 100 megapixels takes a few MB. Empty when it
    is no picture, or when all its pixels take more than `limit` MB: a file of a few kB can unpack to gigabytes, and Qt's own
    limit counts only the small picture of a JPEG. A drawing (SVG, PDF, EPS) is no photo, whatever its name: Qt, or the
    Ghostscript that it starts for an EPS, can be busy with a small one for hours."""
    qt_limit = QImageReader.allocationLimit()   # of this whole program: only higher for as long as this takes
    QImageReader.setAllocationLimit(max(qt_limit, limit))
    try:
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        if bytes(reader.format().data()) in (b"svg", b"svgz", b"pdf", b"eps", b"epsf", b"epsi"):
            return QImage()
        size = reader.size()
        if size.width() * size.height() * 4 > limit * 2**20:
            return QImage()
        if min(size.width(), size.height()) > side:
            reader.setScaledSize(size.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
        image = reader.read()
    finally:
        QImageReader.setAllocationLimit(qt_limit)
    if image.isNull():
        return image
    part = min(image.width(), image.height())
    image = image.copy((image.width() - part) // 2, (image.height() - part) // 2, part, part)
    return image.scaled(side, side, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


def _foto_icoon(pad: str, maat: int = 22) -> QIcon | None:
    """Een foto als rond icoontje (scherp op elk scherm), of None als het plaatje niet te openen is."""
    beeld = square_photo(pad, maat * 3) if pad else QImage()
    if beeld.isNull():
        return None
    pix = QPixmap.fromImage(beeld)
    pix.setDevicePixelRatio(3)
    return QIcon(ronde_pixmap(pix, maat / 2))


class WachtwoordVoorDialoog(WachtwoordDialoog):
    """Een nieuw wachtwoord voor iemand anders: het venster zegt van wie, en welk wachtwoord BugOS daarna vraagt."""

    def __init__(self, ouder: QWidget, naam: str, beheerder: bool = True):
        super().__init__(ouder, huidig=False)
        titel = t("Nieuw wachtwoord voor {naam}", "New password for {naam}").format(naam=naam)
        self.setWindowTitle(titel)
        lay = self.layout()
        lay.itemAt(0).widget().setText(titel)
        uitleg = t("Minstens {n} tekens.", "At least {n} characters.").format(n=self.MINIMUM)
        uitleg += " " + (t("BugOS vraagt eerst nog één keer jouw eigen wachtwoord.",
                           "BugOS first asks for your own password once more.") if beheerder else
                         t("BugOS vraagt eerst het wachtwoord van een beheerder.",
                           "BugOS first asks for the password of an administrator."))
        lay.itemAt(1).widget().setText(uitleg)


def naam_reden(naam: str) -> str:
    """Why somebody cannot have this name, or ''."""
    return {"leeg": t("Typ een naam.", "Type a name."),
            "teken": t("Een naam mag geen : of , bevatten.", "A name cannot contain : or ,."),
            "lang": t("Te lang: hooguit 64 tekens.", "Too long: at most 64 characters."),
            }.get(bi.volledige_naam_fout(naam), "")


class PersoonDialoog(QDialog):
    """Iemand toevoegen: een naam, een inlognaam (vult zichzelf in), twee keer een wachtwoord en de soort account.
    Compact (twee wachtwoordvelden naast elkaar, uitleg op één regel): op 1280x800 bij 150 % is er maar
    485 - 40 (titelbalk) px hoog vrij, en dan moet 'Standaard / Beheerder' er nog heel op staan."""

    def __init__(self, ouder: QWidget, volledig: str = "", inlog: str = "", child: bool = False):
        """child: Settings > Family's 'Add a child': always a standard account, no choice of kind."""
        super().__init__(ouder)
        self.setModal(True)   # shown with exec(); said here too, for KWin's bar (own-title-bar, test_kwin_bugos)
        kop = t("Een kind toevoegen", "Add a child") if child else t("Iemand toevoegen", "Add someone")
        self.setWindowTitle(kop)
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(8)
        lay.addWidget(label(kop, "kop2"))
        lay.addWidget(label(t("Met eigen bestanden, eigen instellingen en een eigen wachtwoord.",
                              "With their own files, their own settings and their own password."), "klein"))
        self.vol = QLineEdit(volledig)
        self.vol.setPlaceholderText(t("Volledige naam", "Full name"))
        self.vol.setAccessibleName(t("Naam", "Name"))
        self.vol.setMaxLength(64)
        lay.addWidget(self.vol)
        self.inlog = QLineEdit(inlog)
        self.inlog.setPlaceholderText(t("Gebruikersnaam", "User name"))
        self.inlog.setAccessibleName(t("Gebruikersnaam", "User name"))
        self.inlog.setMaxLength(32)
        lay.addWidget(self.inlog)
        lay.addWidget(label(t("Kleine letters en cijfers. Voor het inlogscherm.",
                              "Lowercase letters and numbers. For the sign-in screen."), "klein"))
        ww = QHBoxLayout()
        ww.setSpacing(8)
        self.een = QLineEdit()
        self.een.setPlaceholderText(t("Wachtwoord", "Password"))
        self.een.setAccessibleName(t("Wachtwoord", "Password"))
        self.twee = QLineEdit()
        self.twee.setPlaceholderText(t("Nog een keer", "Once more"))
        self.twee.setAccessibleName(t("Nog een keer", "Once more"))
        for veld in (self.een, self.twee):
            veld.setEchoMode(QLineEdit.EchoMode.Password)
            ww.addWidget(veld, 1)
        self.oog = Knop(t("Laten zien", "Show"), "stil", "lijn:oog")
        self.oog.setCheckable(True)
        self.oog.setAutoDefault(False)
        self.oog.toggled.connect(self.laat_zien)
        ww.addWidget(self.oog)
        lay.addLayout(ww)
        soort = QHBoxLayout()
        soort.addWidget(label(t("Accounttype", "Account type"), "rij"))
        soort.addStretch(1)
        self.soort = Keuzes([("standaard", t("Standaard", "Standard")), ("beheerder", t("Beheerder", "Administrator"))])
        self.soort.zet("standaard")
        self._soort = "standaard"
        self.soort.gekozen.connect(lambda w: setattr(self, "_soort", w))
        soort.addWidget(self.soort)
        lay.addLayout(soort)
        uitleg_soort = label(t("Een beheerder kan ook apps installeren en alles veranderen.",
                               "An administrator can also install apps and change everything."), "klein")
        lay.addWidget(uitleg_soort)
        if child:   # a child's account is a standard account
            for i in range(soort.count()):
                w = soort.itemAt(i).widget()
                if w is not None:
                    w.hide()
            uitleg_soort.hide()
        self.fout = label("", "fout")
        lay.addWidget(self.fout)
        knoppen = QHBoxLayout()
        knoppen.setSpacing(8)
        knoppen.addStretch(1)
        weg = Knop(t("Annuleren", "Cancel"), "stil")
        weg.clicked.connect(self.reject)
        self.ok = Knop(t("Toevoegen", "Add"), "hoofd")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        knoppen.addWidget(weg)
        knoppen.addWidget(self.ok)
        lay.addLayout(knoppen)
        self._zelf_getypt = bool(inlog)   # de inlognaam volgt de naam, tot je hem zelf verandert
        self._getypt = bool(volledig)     # pas iets 'fout' noemen als je begonnen bent
        self.vol.textEdited.connect(self.naam_getypt)
        self.inlog.textEdited.connect(self.inlog_getypt)
        for veld in (self.vol, self.inlog, self.een, self.twee):
            veld.textChanged.connect(self.controleer)
        self.controleer()
        (self.een if volledig else self.vol).setFocus()

    def naam_getypt(self, tekst: str) -> None:
        self._getypt = True
        if not self._zelf_getypt:
            self.inlog.setText(bi.inlognaam_voor(tekst))

    def inlog_getypt(self, tekst: str) -> None:
        self._getypt = True
        self._zelf_getypt = bool(tekst)   # helemaal leeg gemaakt: dan volgt hij de naam weer
        nieuw = tekst.lower().replace(" ", ".")
        if nieuw != tekst:
            plek = self.inlog.cursorPosition()
            self.inlog.setText(nieuw)
            self.inlog.setCursorPosition(plek)

    def laat_zien(self, aan: bool) -> None:
        for veld in (self.een, self.twee):
            veld.setEchoMode(QLineEdit.EchoMode.Normal if aan else QLineEdit.EchoMode.Password)

    def reden(self) -> str:
        """Wat er nog niet klopt (de eerste regel die niet klopt), of '' als alles kan."""
        r = naam_reden(self.vol.text())
        if r:
            return r
        r = bi.inlognaam_fout(self.inlog.text())
        if r == "leeg":
            return t("Kies een gebruikersnaam.", "Choose a user name.")
        if r == "teken":
            return t("Alleen kleine letters, cijfers, een punt of een streepje. Begin met een letter.",
                     "Only lowercase letters, numbers, a dot or a dash. Start with a letter.")
        if r == "lang":
            return t("Te lang: hooguit 32 tekens.", "Too long: at most 32 characters.")
        if r == "bestaat":
            return t("Die gebruikersnaam bestaat al. Kies een andere.",
                     "That user name already exists. Choose another one.")
        a, b = self.een.text(), self.twee.text()
        if a and len(a) < WachtwoordDialoog.MINIMUM:
            return t("Nog te kort.", "Still too short.")
        if a and b and a != b:
            return t("De twee wachtwoorden zijn niet hetzelfde.", "The two passwords are not the same.")
        return ""

    def controleer(self) -> None:
        reden = self.reden()
        a = self.een.text()
        self.ok.setEnabled(not reden and len(a) >= WachtwoordDialoog.MINIMUM and a == self.twee.text())
        self.fout.setText(reden if self._getypt else "")

    def wis(self) -> None:
        """De wachtwoorden niet langer dan nodig in het geheugen van het venster."""
        self.een.setText("")
        self.twee.setText("")

    @property
    def volledige_naam(self) -> str:
        return self.vol.text().strip()

    @property
    def inlognaam(self) -> str:
        return self.inlog.text()

    @property
    def wachtwoord(self) -> str:
        return self.een.text()

    @property
    def beheerder(self) -> bool:
        return self._soort == "beheerder"


BEZIG = ("Even geduld… BugOS vraagt je wachtwoord.", "One moment… BugOS asks for your password.")


def reden_tekst(reden: str, naam: str = "") -> str:
    """Waarom iets met een account niet lukte, in gewone woorden (nooit de foutmelding van het systeem)."""
    if reden == "geweigerd":
        return t("Er is niets veranderd: daarvoor is het wachtwoord van een beheerder nodig.",
                 "Nothing changed: this needs the password of an administrator.")
    if reden == "later":
        return t("Start de computer opnieuw op en probeer het nog eens.", "Restart the computer and try again.")
    if reden == "laatste":
        return t("Er moet altijd minstens één beheerder zijn.", "There must always be at least one administrator.")
    if reden == "ingelogd":
        return t("{naam} is nog ingelogd. Laat {naam} eerst afmelden, of start de computer opnieuw.",
                 "{naam} is still signed in. Ask {naam} to sign out first, or restart the computer.").format(naam=naam)
    return t("Dat lukte niet.", "That did not work.")


class InloggenPagina(Blad):
    sleutel, icoon = "inloggen", "persoon"
    titel_nl, titel_en = "Inloggen en wachtwoord", "Sign-in options"
    uitleg_nl = "Je account, andere mensen en schermvergrendeling."
    uitleg_en = "Your account, other people and screen lock."
    zoekwoorden = ("inloggen aanmelden wachtwoord account gebruiker naam beheerder op slot vergrendelen automatisch "
                   "inloggen zonder wachtwoord login log in sign in password account user name administrator admin "
                   "lock screen lock automatic login "
                   "mensen persoon toevoegen verwijderen kind kinderen gezin gast foto profielfoto plaatje "
                   "people person add remove family guest picture photo avatar account type standard "
                   "vingerafdruk vinger aanmeldopties fingerprint finger reader sign-in options windows hello touch id")
    setting_keywords = {"sign-in-automatically": "log in login without a password automatic login autologin "
                                                 "inloggen zonder wachtwoord",
                        "lock-automatically": "lock by itself when you step away screen timeout "
                                              "vanzelf op slot als je even weg bent",
                        "lock-the-screen": "stepping away even weg op slot"}
    kde = "kcm_users"

    def bouw(self) -> None:
        self.gebruiker: bi.Gebruiker | None = None
        self.mensen: list[bi.Persoon] = []
        self.mensen_rijen: list[Rij] = []
        g = self.kaart()
        rechts = QWidget()
        # Doorloop: op een half scherm (640 px) komt '…' onder 'Wachtwoord wijzigen' in plaats van dat de knop
        # afgeknipt wordt (B-02).
        rl = Doorloop(8)
        rechts.setLayout(rl)
        rl.setContentsMargins(0, 0, 0, 0)
        ww = Knop(t("Wachtwoord wijzigen…", "Change password…"), "gewoon", "lijn:slot")
        ww.clicked.connect(self.wijzig_wachtwoord)
        rl.addWidget(ww)
        rl.addWidget(meer_knop(self.menu_ik))
        self.ik = Rij("persoon", "…", "", rechts)
        g.voeg(self.ik)
        self.auto = schuifje(False, self.zet_auto)
        self.auto_rij = Rij("aan", t("Automatisch inloggen", "Sign in automatically"),
                            t("Iedereen die de computer aanzet, kan bij je bestanden.",
                              "Anyone who turns on the computer can open your files."),
                            self.auto)
        g.voeg(self.auto_rij)
        # Sign-in options: Fingerprint (Beta; bugos_settings_fingerprint, fprintd). Hidden without a reader.
        from bugos_settings_fingerprint import FingerprintSection
        self.fingerprint = FingerprintSection(self)
        g2 = self.kaart(t("Scherm op slot", "Screen lock"))
        self.slot = Keuzes([(5, t("5 min", "5 min")), (15, t("15 min", "15 min")), (30, t("30 min", "30 min")),
                            (0, t("Nooit", "Never"))])
        self.slot.gekozen.connect(lambda m: self.save_setting(lambda: bi.zet_slot_na(m)))
        self.slot_rij = Rij("slot", t("Automatisch vergrendelen", "Lock automatically"),
                            t("Als je de computer niet gebruikt", "When you don't use the computer"), self.slot)
        g2.voeg(self.slot_rij)
        # Settings that affect these (bugos_settings_dependencies): Start in Console mode signs in without a password;
        # game mode and Keep awake keep the screen from locking.
        self.deps = deps.Notes(self)
        self.deps.attach("signin-autologin-console", self.auto_rij)
        self.deps.attach("signin-lock-game-mode", self.slot_rij)
        self.deps.attach("signin-lock-keep-awake", self.slot_rij)
        self.slot.gekozen.connect(lambda m: self.deps.update(lock=m))
        self.slot_slaap = schuifje(True, lambda aan: self.save_setting(lambda: bi.zet_slot_na_slapen(aan)))
        g2.voeg(Rij("maan", t("Wachtwoord vragen na de slaapstand", "Ask for the password after sleep"), "",
                    self.slot_slaap))
        nu = Knop(t("Nu op slot", "Lock now"), "gewoon", "lijn:slot")
        nu.clicked.connect(lambda _c=False: bi.vergrendel())
        self.lock_row = Rij("computer", t("Scherm vergrendelen", "Lock the screen"), in_words("Win + L"), nu)
        g2.voeg(self.lock_row)
        self.g3 = self.kaart(t("Andere mensen", "Other people"))
        self.vul_mensen([])
        # Wie geen beheerder is, mag het ook proberen: dan vraagt BugOS het wachtwoord van een beheerder (zoals Windows).
        self.alleen_beheerder = label(t("Iemand toevoegen of weghalen kan alleen met het wachtwoord van een beheerder.",
                                        "Adding or removing someone needs the password of an administrator."), "klein")
        self.alleen_beheerder.hide()
        self.lay.addWidget(self.alleen_beheerder)

    def vul_mensen(self, lijst: list[bi.Persoon]) -> None:
        """De kaart Andere mensen opnieuw vullen: iedereen behalve jij, op naam, en onderaan 'Iemand toevoegen'."""
        self.mensen = list(lijst)
        leeg_groep(self.g3)
        self.mensen_rijen = []
        for p in sorted((p for p in lijst if not p.ik), key=lambda p: (p.volledige_naam.casefold(), p.naam)):
            uitleg = (t("Beheerder", "Administrator") if p.beheerder else t("Standaard", "Standard"))
            uitleg += t(" · gebruikersnaam {naam}", " · user name {naam}").format(naam=p.naam)
            if p.ingelogd:
                uitleg += t(" · nu ingelogd", " · signed in now")
            rij = Rij(_foto_icoon(p.foto) or "persoon", p.volledige_naam, uitleg,
                      meer_knop(lambda p=p: self.menu_voor(p)))
            rij.persoon = p
            self.g3.voeg(rij)
            self.mensen_rijen.append(rij)
        self.voeg_rij = Rij("persoon", t("Iemand toevoegen", "Add someone"),
                            t("Een account met eigen bestanden en instellingen",
                              "An account with their own files and settings"), klikbaar=True)
        self.voeg_rij.geklikt.connect(lambda: self.iemand_toevoegen())
        self.g3.voeg(self.voeg_rij)

    def ververs(self) -> None:
        op_achtergrond(self, lambda: tegelijk(bi.gebruiker, bi.slot_na, bi.slot_na_slapen, bi.mensen), self.toon)
        show_keys(self, {"Win + L": lambda keys: self.lock_row.zet_uitleg(in_words(keys))})
        self.fingerprint.refresh()

    def toon(self, uitkomst) -> None:
        if not uitkomst:
            return
        g, slot, slaap = uitkomst[:3]
        self.gebruiker = g
        self.ik.zet_titel(g.volledige_naam)
        self.ik.zet_uitleg(t("Gebruikersnaam: {naam}", "User name: {naam}").format(naam=g.naam) +
                           (t(" · beheerder", " · administrator") if g.beheerder else ""))
        self.ik.zet_icoon(_foto_icoon(getattr(g, "foto", "")) or "persoon")
        self.auto.zet_stil(g.auto_inloggen)
        show_choice(self.slot_rij, self.slot, slot, bi.minutes_text(slot),
                    t("Als je de computer niet gebruikt", "When you don't use the computer"))
        self.deps.update(lock=slot)
        self.slot_slaap.zet_stil(bool(slaap))
        self.alleen_beheerder.setVisible(not g.beheerder)
        if len(uitkomst) > 3 and uitkomst[3] is not None:   # (een oude aanroeper geeft er drie: mensen dan laten)
            self.vul_mensen(uitkomst[3])

    # ------------------------------------------------------------------ jij ---

    def menu_ik(self) -> list:
        items = [("foto", t("Foto kiezen…", "Choose a picture…"), self.kies_foto)]
        if self.gebruiker is not None and getattr(self.gebruiker, "foto", ""):
            items.append(("kruis", t("Foto weghalen", "Remove picture"), self.weg_foto))
        items.append(("potlood", t("Naam wijzigen…", "Change name…"), self.wijzig_naam))
        return items

    def kies_foto(self) -> None:
        # De echte map Afbeeldingen (ook als je later een andere taal koos) (U114), zoals bij de achtergrond.
        from bugos_files_plekken import xdg_map
        map_ = xdg_map("PICTURES", "Pictures")
        pad = kiezer.kies_bestand(self, t("Kies een foto", "Choose a photo"),
                                  str(map_ if map_.exists() else map_.parent),
                                  t("Afbeeldingen (*.png *.jpg *.jpeg *.webp *.bmp)",
                                    "Images (*.png *.jpg *.jpeg *.webp *.bmp)"))
        if pad:
            self.zet_foto(pad)

    def zet_foto(self, pad: str) -> None:
        """The middle of the photo, square and 256 px (AccountsService takes no file of more than 1 MB), as a temporary copy that
        only you can read (mkstemp, no fixed name). Without a path your photo goes away. In the background, one at a time: a
        photo of 100 megapixels takes a moment."""
        def save() -> str:
            copy = ""
            if pad:
                photo = square_photo(pad, 256, 1024)   # MB, as in Photos: 200 megapixels still go
                if photo.isNull():
                    return "no picture"
                try:
                    fd, copy = tempfile.mkstemp(prefix="bugos-foto-", suffix=".png", dir=os.environ.get("XDG_RUNTIME_DIR") or None)
                    os.close(fd)
                except OSError:
                    return "failed"
                if not photo.save(copy, "PNG"):
                    os.unlink(copy)
                    return "failed"
            return "saved" if bi.zet_foto(copy) else "failed"

        def done(outcome) -> None:
            if outcome == "no picture":
                self.melding.toon(t("Dat plaatje kan BugOS niet openen.", "BugOS cannot open that picture."), "fout")
                return
            if outcome == "saved":
                self.melding.toon(t("Je foto is veranderd.", "Your picture has been changed.") if pad else
                                  t("Je foto is weggehaald.", "Your picture has been removed."), "goed")
            else:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
            self.ververs()

        in_order(self, save, done)

    def weg_foto(self) -> None:
        self.zet_foto("")

    def wijzig_naam(self) -> None:
        nieuw = self.gebruiker.volledige_naam if self.gebruiker else ""
        vraag = t("Je naam op het inlogscherm", "Your name on the sign-in screen")
        while vraag:   # a name that cannot be saved: ask again, with the reason and with what you typed
            nieuw = (vraag_tekst(self, t("Je naam", "Your name"), vraag, nieuw, t("Opslaan", "Save")) or "").strip()
            if not nieuw:
                return
            vraag = naam_reden(nieuw)
        op_achtergrond(self, lambda: bi.zet_volledige_naam(nieuw), lambda goed: (
            self.melding.toon(t("Je naam is veranderd in {naam}.",
                                "Your name has been changed to {naam}.").format(naam=nieuw) if goed else
                              t("Dat lukte niet.", "That did not work."), "goed" if goed else "fout"),
            self.ververs()))

    def wijzig_wachtwoord(self) -> None:
        # Een beheerder mag het via AccountsService (KDE vraagt dan je wachtwoord). Wie geen beheerder is, zou
        # daar het wachtwoord van een beheerder moeten typen; dan gaat het zoals in een terminal (passwd).
        eigen = self.gebruiker is not None and not self.gebruiker.beheerder
        d = WachtwoordDialoog(self, huidig=eigen)
        if not run_dialog(d):
            return
        nieuw, huidig = d.wachtwoord, d.huidig_wachtwoord
        if eigen:
            self.melding.toon(t("Even geduld…", "One moment…"), seconden=90)
        else:
            self.melding.toon(t("Even geduld… BugOS vraagt eerst je huidige wachtwoord.",
                                "One moment… BugOS first asks for your current password."), seconden=90)

        def klaar(uitkomst) -> None:
            goed = bool(uitkomst and uitkomst[0])
            if goed:
                self.melding.toon(t("Je wachtwoord is veranderd.", "Your password has been changed."), "goed")
            elif uitkomst and uitkomst[1] == "simpel":
                self.melding.toon(t("Dat wachtwoord is te makkelijk te raden. Kies een langer wachtwoord, "
                                    "met verschillende soorten tekens.",
                                    "That password is too easy to guess. Choose a longer one, "
                                    "with different kinds of characters."), "fout", seconden=12)
            else:
                self.melding.toon(t("Dat lukte niet. Controleer je huidige wachtwoord.",
                                    "That did not work. Check your current password."), "fout")

        if eigen:
            op_achtergrond(self, lambda: bi.zet_eigen_wachtwoord(huidig, nieuw), klaar)
        else:
            op_achtergrond(self, lambda: bi.zet_wachtwoord(nieuw), klaar)

    def zet_auto(self, aan: bool) -> None:
        naam = self.gebruiker.naam if self.gebruiker else ""
        self.melding.toon(t("BugOS vraagt je wachtwoord…", "BugOS asks for your password…"), seconden=90)

        def klaar(ok) -> None:
            if ok:
                self.melding.toon(t("Automatisch inloggen staat aan.", "Signing in automatically is on.") if aan else
                                  t("Automatisch inloggen staat uit.", "Signing in automatically is off."), "goed")
            else:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
            self.ververs()

        op_achtergrond(self, lambda: bi.zet_auto_inloggen(aan, naam), klaar)

    # -------------------------------------------------------- andere mensen ---

    def menu_voor(self, p: bi.Persoon) -> list:
        items = [("slot", t("Nieuw wachtwoord…", "Set a new password…"), lambda: self.nieuw_wachtwoord_voor(p))]
        if p.beheerder:
            # Hetzelfde woord als in de lijst en bij Iemand toevoegen: "Standaard" (B-22).
            items.append(("persoon", t("Standaardgebruiker maken", "Make standard user"),
                          lambda: self.zet_soort(p, False)))
        else:
            items.append(("persoon", t("Beheerder maken", "Make administrator"), lambda: self.zet_soort(p, True)))
        if not bi.laatste_beheerder(p, self.mensen):
            items.append(("prullenbak", t("Verwijderen…", "Remove…"), lambda: self.verwijder(p)))
        return items

    def _bezig(self) -> None:
        self.melding.toon(t(*BEZIG), seconden=120)

    def iemand_toevoegen(self, volledig: str = "", inlog: str = "") -> None:
        d = PersoonDialoog(self, volledig, inlog)
        if not run_dialog(d):
            return
        vol, naam, ww, beheerder = d.volledige_naam, d.inlognaam, d.wachtwoord, d.beheerder
        d.wis()
        self._bezig()

        def klaar(uitkomst) -> None:
            ok, reden = uitkomst if isinstance(uitkomst, tuple) else (False, "fout")
            if ok:
                self.melding.toon(t("{naam} kan nu inloggen.", "{naam} can sign in now.").format(naam=vol), "goed")
            elif reden == "bestaat":
                self.melding.toon(t("Die gebruikersnaam bestaat al. Kies een andere.",
                                    "That user name already exists. Choose another one."), "fout")
                QTimer.singleShot(0, lambda: self.iemand_toevoegen(vol, naam))   # weer open, de namen staan er nog
            elif reden == "wachtwoord":
                self.melding.toon(t("{naam} is toegevoegd, maar het wachtwoord kon niet worden ingesteld. Start de "
                                    "computer opnieuw en kies dan 'Nieuw wachtwoord…' bij {naam}.",
                                    "{naam} was added, but the password could not be set. Restart the computer, "
                                    "then choose 'Set a new password…' next to {naam}.").format(naam=vol),
                                  "fout", seconden=0)
            else:
                self.melding.toon(reden_tekst(reden, vol), "fout")
            self.ververs()

        op_achtergrond(self, lambda: bi.maak_persoon(naam, vol, beheerder, ww), klaar)

    def zet_soort(self, p: bi.Persoon, beheerder: bool) -> None:
        naam = p.volledige_naam
        gevolg = t("{naam} kan dan apps installeren, andere mensen toevoegen en alles op deze computer veranderen.",
                   "{naam} can then install apps, add other people and change everything on this computer."
                   ).format(naam=naam)
        if p.naam in fam.load_policy():   # a child: an administrator is never one (bugos_family.tick)
            gevolg += t(" De schermtijdlimieten vervallen.", " The screen time limits are removed.")
        if beheerder and not vraag_ja(self, t("Beheerder maken?", "Make administrator?"), gevolg,
                                      t("Beheerder maken", "Make administrator")):
            return
        self._bezig()

        def klaar(uitkomst) -> None:
            ok, reden = uitkomst if isinstance(uitkomst, tuple) else (False, "fout")
            if ok:
                tekst = (t("{naam} is nu beheerder.", "{naam} is now an administrator.") if beheerder else
                         t("{naam} is nu een standaardgebruiker.", "{naam} is now a standard user.")).format(naam=naam)
                if p.ingelogd:
                    tekst += t(" Dat geldt vanaf de volgende keer inloggen.",
                               " It applies from the next time they sign in.")
                self.melding.toon(tekst, "goed")
            else:
                self.melding.toon(reden_tekst(reden, naam), "fout")
            self.ververs()

        op_achtergrond(self, lambda: bi.zet_soort(p, beheerder), klaar)

    def verwijder(self, p: bi.Persoon) -> None:
        naam = p.volledige_naam
        if p.ingelogd:   # meteen zeggen, niet eerst een wachtwoord vragen
            self.melding.toon(reden_tekst("ingelogd", naam), "fout", seconden=12)
            return
        if not vraag_ja(self, t("{naam} verwijderen?", "Remove {naam}?").format(naam=naam),
                        t("Het account en alle bestanden van {naam} (documenten, foto's, downloads) worden "
                          "verwijderd. Dit kan niet ongedaan worden gemaakt.",
                          "The account and all files of {naam} (documents, photos, downloads) are "
                          "deleted. This can't be undone.").format(naam=naam),
                        t("Verwijderen", "Remove"), enter_is_nee=True):
            return
        self._bezig()

        def klaar(uitkomst) -> None:
            ok, reden = uitkomst if isinstance(uitkomst, tuple) else (False, "fout")
            if ok:
                self.melding.toon(t("{naam} is verwijderd.", "{naam} has been removed.").format(naam=naam), "goed")
            else:
                self.melding.toon(reden_tekst(reden, naam), "fout", seconden=12 if reden == "ingelogd" else 7)
            self.ververs()

        op_achtergrond(self, lambda: bi.verwijder_persoon(p), klaar)

    def nieuw_wachtwoord_voor(self, p: bi.Persoon) -> None:
        naam = p.volledige_naam
        d = WachtwoordVoorDialoog(self, naam, self.gebruiker is None or self.gebruiker.beheerder)
        if not run_dialog(d):
            return
        nieuw = d.wachtwoord
        d.een.setText("")
        d.twee.setText("")
        self._bezig()

        def klaar(uitkomst) -> None:
            ok, reden = uitkomst if isinstance(uitkomst, tuple) else (False, "fout")
            self.melding.toon(t("Het wachtwoord van {naam} is veranderd.", "{naam}'s password has been changed."
                                ).format(naam=naam) if ok else reden_tekst(reden, naam), "goed" if ok else "fout")

        op_achtergrond(self, lambda: bi.zet_wachtwoord_van(p.uid, nieuw), klaar)
