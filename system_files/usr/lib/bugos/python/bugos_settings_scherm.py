"""BugOS Instellingen: de pagina's Geluid, Scherm, Energie en Uiterlijk."""

from __future__ import annotations

import time
from pathlib import Path

import bugos_battery_usage as bu
import bugos_config as bi
import bugos_display_hdr as hdr
import bugos_pictures
import bugos_settings_dependencies as deps
import bugos_settings_power as bsp
import bugos_ui
from bugos_ui import (Chip, Groep, Kaart, KeuzeKaart, Knop, Rij, Voortgang, label, leeg_groep, lijn_icoon, platte_tip,
                      px, schermmaat, sectie, t, zet_label_icoon)
from bugos_settings_onderdelen import (Blad, Doorloop, Follow, Keuzes, KiesDialoog, Kolommen, Regelaar, beta_next_to,
                                       beta_row, in_order, kaart_zonder_kop, keep_focus, log_hidden, niets_gekozen, op_achtergrond, schuifje, show_choice,
                                       tegelijk, run_dialog)
from bugos_settings_outside import BATTERY, BRIGHTNESS, POWER_MODE, SCREENS, Outside
from bugos_settings_systeem import Schakelaars
from bugos_settings_taakbalk import VOORBEELD_STAND, samenvatting, taakbalk_stand
from PySide6.QtCore import QProcess, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)
import bugos_kiezer as kiezer   # de BugOS-bestandskiezer (in de stijl van Bestanden), niet die van KDE

MIC = "microfoon" if "microfoon" in bugos_ui.LIJN else "geluid"
TEST_SECONDEN = 20              # de microfoontest stopt vanzelf
BASIS_MONSTERS = 4000           # het eerste halve seconde (8000 per seconde): hoe stil de kamer is
HOORDE_BOVEN, HOORDE_MIN = 20, 40   # 'gehoord': zoveel boven de stilte, en minstens zo hard (0..100, review I10)
VB_NIVEAUS = (4, 6, 5, 3, 6, 4, 12, 35, 62, 48, 70, 30, 8, 55)   # voorbeeldstand: eerst stil, dan praten


# ================================================================ geluid ===

class GeluidPagina(Blad):
    sleutel, icoon = "geluid", "geluid"
    titel_nl, titel_en = "Geluid", "Sound"
    uitleg_nl = "Volume, uitvoer en invoer."
    uitleg_en = "Volume, output and input."
    zoekwoorden = ("geluid volume luidspreker speaker koptelefoon hdmi tv stil dempen microfoon sound audio volume "
                   "speaker speakers headphones hdmi tv mute silent microphone mic")
    kde = "kcm_pulseaudio"

    def bouw(self) -> None:
        def lees():
            geluid, mic, apps = tegelijk(bi.geluid, bi.microfoon, bi.apps_geluid)   # at the same time (see tegelijk)
            return (*geluid, mic, apps)
        self.follow = Follow(self, lees, self.toon, lambda: any(
            r.held() for r in (self.regelaar, self.mic_regelaar, *self.app_sliders.values())))
        self.app_sliders: dict[int, Regelaar] = {}   # number of the stream -> its slider
        self.app_names: list = []
        self.outputs = self.inputs = ()   # what the lists show: made again only when that changed
        self.volume_card = g = self.kaart()
        self.regelaar = Regelaar()
        self.regelaar.veranderd.connect(lambda w: self.follow.change(lambda: bi.zet_volume(w)))
        g.voeg(Rij("geluid", t("Volume", "Volume"), "", self.regelaar))
        self.stil = schuifje(False, lambda aan: self.follow.change(lambda: bi.zet_stil(aan)))
        g.voeg(Rij("geluid_uit", t("Geluid uit", "Mute"), "", self.stil))
        self.lijst = self.kaart(t("Uitvoer", "Output"))
        # The apps that play something now, each with its own volume (the volume mixer of Windows).
        self.apps_head = sectie(t("Volume per app", "App volume"))
        self.lay.addWidget(self.apps_head)
        beta_next_to(self.apps_head, "geluid", "section-app-volume")
        self.apps_card = kaart_zonder_kop(self.lay)
        self.apps_head.hide()
        self.apps_card.hide()
        # De microfoon, helemaal in BugOS (niet meer het geluidscherm van KDE). Een eigen kopje 'Microfoon', zodat
        # 'Volume' kort blijft en de regel ook op 150 % past (review I7); zoeken op 'microfoon' komt hier (U166).
        self.lay.addWidget(sectie(t("Microfoon", "Microphone"), wrap=True))
        self.mic_kaart = kaart_zonder_kop(self.lay)
        self.mic_regelaar = Regelaar()
        self.mic_regelaar.veranderd.connect(lambda w: self.follow.change(lambda: bi.zet_microfoon_volume(w)))
        self.mic_kaart.voeg(Rij(MIC, t("Volume", "Volume"), "", self.mic_regelaar))
        self.mic_uit = schuifje(False, self.zet_mic_uit)
        self.mic_kaart.voeg(Rij("microfoon_uit", t("Microfoon uit", "Microphone off"),
                                t("Ook in gesprekken", "Also in calls"), self.mic_uit))
        test = QWidget()
        tl = QHBoxLayout(test)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(12)
        self.meter = Voortgang()
        self.meter.setObjectName("dun")   # dun en grijs: meters zijn grijs (BRAND.md)
        self.meter.setFixedWidth(bugos_ui.px(160))
        self.meter.setAccessibleName(t("Niveau van de microfoon", "Microphone level"))
        self.meter.hide()
        tl.addWidget(self.meter, 0, Qt.AlignmentFlag.AlignVCenter)
        self.test_knop = Knop(t("Testen", "Test"), "gewoon", "lijn:afspelen")
        self.test_knop.clicked.connect(self.test_knop_geklikt)
        tl.addWidget(self.test_knop)
        self.test_rij = Rij(MIC, t("Test je microfoon", "Test your microphone"),
                            t("Toont het niveau van de microfoon", "Shows the microphone level"), test)
        self.mic_kaart.voeg(self.test_rij)
        self._proces = None
        self._test_klok = QTimer(self)        # stopt de test vanzelf
        self._test_klok.setSingleShot(True)
        self._test_klok.timeout.connect(lambda: self.eind_test(True))
        self._vb_klok = QTimer(self)          # voorbeeldstand: een balk die beweegt, zonder microfoon
        self._vb_klok.setInterval(80)
        self._vb_klok.timeout.connect(self._vb_stukje)
        self.mic_lijst_kop = sectie(t("Invoer", "Input"))
        self.lay.addWidget(self.mic_lijst_kop)
        self.mic_lijst = kaart_zonder_kop(self.lay)

    def ververs(self) -> None:
        self.follow.now()

    def toon(self, uitkomst) -> None:
        if not uitkomst:
            return
        volume, stil, uitgangen, *rest = uitkomst
        self.volume_card.setVisible(any(u.standaard for u in uitgangen or []))
        self.regelaar.zet(volume)
        self.stil.zet_stil(stil)
        if uitgangen != self.outputs:
            self.outputs = uitgangen
            with keep_focus(self.lijst):
                self.show_outputs(uitgangen)
        if rest:
            self.toon_microfoon(rest[0])
            self.show_apps(next(iter(rest[1:]), None) or [])

    def show_apps(self, apps: list[tuple[int, str, int, str]]) -> None:
        self.apps_head.setVisible(bool(apps))
        self.apps_card.setVisible(bool(apps))
        names = [(number, name) for number, name, _volume, _icon in apps]
        if names != self.app_names:
            self.app_names = names
            with keep_focus(self.apps_card):
                leeg_groep(self.apps_card)
                self.app_sliders = {}
                for number, name, volume, icon in apps:
                    slider = self.app_sliders[number] = Regelaar(volume)
                    slider.veranderd.connect(lambda v, n=number: self.follow.change(lambda: bi.zet_app_volume(n, v)))
                    picture = bugos_pictures.icon(icon) if icon else QIcon()
                    slider.balk.setAccessibleName(name)
                    self.apps_card.voeg(Rij("apps" if picture.isNull() else picture, name, "", slider))
        for number, _name, volume, _icon in apps:
            self.app_sliders[number].zet(volume)

    @staticmethod
    def no_answer(icoon: str) -> Rij:
        return Rij(icoon, t("Het geluid reageert nu niet", "Sound is not responding right now"),
                   t("Meld je af en log weer in, of start de computer opnieuw op.",
                     "Sign out and back in, or restart the computer."))

    def show_outputs(self, uitgangen: list | None) -> None:
        leeg_groep(self.lijst)
        if uitgangen is None:
            self.lijst.voeg(self.no_answer("geluid"))
            return
        for u in uitgangen:
            if u.standaard:
                self.lijst.voeg(Rij(u.icoon, u.omschrijving, "", Chip(t("In gebruik", "In use"), "goed")))
            else:
                rij = Rij(u.icoon, u.omschrijving, "", klikbaar=True, pijl=False)
                rij.geklikt.connect(lambda x=u: self.follow.change(lambda: bi.kies_uitgang(x.naam)))
                self.lijst.voeg(rij)
        if not uitgangen:
            self.lijst.voeg(Rij("geluid", t("Geen luidsprekers gevonden", "No speakers found"),
                                t("Sluit een koptelefoon of luidspreker aan.", "Connect headphones or a speaker.")))

    def toon_microfoon(self, m) -> None:
        if m is None:   # het lezen ging mis (Klusje gaf None): zoals 'reageert niet'
            m = bi.Microfoon(False, 0, False, [])
        self.mic = m
        if self.inputs != (m.bereikbaar, m.ingangen, m.headsets):
            self.inputs = (m.bereikbaar, m.ingangen, m.headsets)
            with keep_focus(self.mic_lijst):
                self.show_inputs(m)
        self.mic_kaart.setVisible(m.bereikbaar and any(i.standaard for i in m.ingangen))
        self.mic_lijst_kop.setVisible(m.bereikbaar and bool(m.ingangen or m.headsets))
        self.mic_regelaar.zet(m.volume)
        self.mic_uit.zet_stil(m.stil)

    def show_inputs(self, m) -> None:
        leeg_groep(self.mic_lijst)
        if not m.bereikbaar:
            self.mic_lijst.voeg(self.no_answer(MIC))
        else:
            for i in m.ingangen:
                if i.standaard:
                    self.mic_lijst.voeg(Rij(MIC, i.omschrijving, "", Chip(t("In gebruik", "In use"), "goed")))
                else:
                    rij = Rij(MIC, i.omschrijving, "", klikbaar=True, pijl=False)
                    rij.geklikt.connect(lambda x=i: self.kies_microfoon(x))
                    self.mic_lijst.voeg(rij)
            # Een bluetooth-headset op 'muziek' heeft geen microfoon: niet 'Sluit een headset aan' zeggen (die zit er
            # al), maar één knop om hem op 'bellen' te zetten (review I6).
            for h in m.headsets:
                knop = Knop(t("Gebruik voor bellen", "Use for calls"), "gewoon", "lijn:telefoon")
                knop.clicked.connect(lambda _c=False, x=h: self.headset_bellen(x))
                self.mic_lijst.voeg(Rij(MIC, h.omschrijving, t("Nu alleen voor muziek", "Only for music now"), knop))
            if not m.ingangen and not m.headsets:
                self.mic_lijst.voeg(Rij(MIC, t("Geen microfoon gevonden", "No microphone found"),
                                        t("Sluit een headset of microfoon aan.", "Connect a headset or microphone.")))

    def kies_microfoon(self, ingang) -> None:
        self.stop_test()
        def klaar(ok) -> None:
            if ok:
                self.melding.toon(t("Microfoon gekozen.", "Microphone chosen."), "goed")
            else:
                self.melding.toon(t("Dat lukte niet. Controleer of de microfoon is aangesloten.",
                                    "That did not work. Check that the microphone is connected."), "fout")
            self.ververs()
        in_order(self, lambda: bi.kies_ingang(ingang.naam), klaar)

    def headset_bellen(self, h) -> None:
        def klaar(ok) -> None:
            if ok:
                self.melding.toon(t("Je headset staat nu op bellen.", "Your headset is now set for calls."), "goed")
            else:
                self.melding.toon(t("Dat lukte niet. Zet de headset uit en weer aan, en probeer het nog eens.",
                                    "That did not work. Turn the headset off and on, and try again."), "fout")
            self.ververs()
        op_achtergrond(self, lambda: bi.headset_bellen(h.kaart, h.profiel), klaar)

    def zet_mic_uit(self, aan: bool) -> None:
        if aan:
            self.stop_test()
        self.follow.change(lambda: bi.zet_microfoon_stil(aan))

    # ------------------------------------------------------ de microfoon testen ---
    # parec neemt op van de microfoon die gesprekken ook gebruiken (@DEFAULT_SOURCE@); er wordt niets bewaard, alleen
    # hoe hard elk stukje is. Weg van de pagina (ander tabje, venster dicht): de test stopt, BugOS luistert nooit stiekem.

    @property
    def test_bezig(self) -> bool:
        return self._proces is not None or self._vb_klok.isActive()

    def test_knop_geklikt(self) -> None:
        if self.test_bezig:
            self.eind_test(True)
            return
        if self.mic_uit.isChecked():
            self.melding.toon(t("Je microfoon staat uit. Zet hem eerst aan.", "Your microphone is off. Turn it on first."),
                              "let_op")
            return
        self.test_knop.setEnabled(False)

        def klaar(staat) -> None:
            self.test_knop.setEnabled(True)
            if not self.isVisible():
                return
            if staat == "stil":
                self.melding.toon(t("Je microfoon staat uit. Zet hem eerst aan.",
                                    "Your microphone is off. Turn it on first."), "let_op")
                self.ververs()
            elif staat != "ok":   # de gekozen microfoon is er niet meer (dan neemt parec stilletjes een andere: I9)
                self.melding.toon(t("Dat lukte niet. Controleer of de microfoon is aangesloten.",
                                    "That did not work. Check that the microphone is connected."), "fout")
                self.ververs()
            else:
                self.begin_test()
        op_achtergrond(self, bi.microfoon_klaar, klaar)

    def begin_test(self) -> None:
        self._hoogste = self._basis = self._toon_niveau = self._monsters = 0
        self._rest = b""
        self._begon = time.monotonic()
        if bi.VOORBEELD:
            self._vb_i = 0
            self._vb_klok.start()
        else:
            opdracht = bi.microfoon_test_opdracht()
            if not opdracht:
                self.test_mislukt()
                return
            p = QProcess(self)
            p.setProgram(opdracht[0])
            p.setArguments(opdracht[1:])
            p.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
            p.readyReadStandardOutput.connect(self._stukje)
            p.errorOccurred.connect(lambda _f, p=p: self._proces_weg(p))
            p.finished.connect(lambda *_a, p=p: self._proces_weg(p))
            self._proces = p
            p.start()
        self.meter.setValue(0)
        self.meter.show()
        self.test_knop.setText(t("Stoppen", "Stop"))
        self._test_klok.start(int(TEST_SECONDEN * 1000))

    def _verwerk(self, n: int, monsters: int) -> None:
        # Het eerste halve seconde is de stilte van de kamer: 'gehoord' telt pas ruim daarboven (review I10).
        if self._monsters < BASIS_MONSTERS:
            self._basis = max(self._basis, n)
        else:
            self._hoogste = max(self._hoogste, n)
        self._monsters += monsters
        self._toon_niveau = max(n, round(self._toon_niveau * 0.7))
        self.meter.setValue(self._toon_niveau)

    def _stukje(self) -> None:
        if self._proces is None:
            return
        data = self._rest + bytes(self._proces.readAllStandardOutput())
        heel = len(data) - len(data) % 2
        self._rest = data[heel:]
        if heel:
            self._verwerk(bi.niveau(data[:heel]), heel // 2)

    def _vb_stukje(self) -> None:
        self._verwerk(VB_NIVEAUS[self._vb_i % len(VB_NIVEAUS)], 640)   # 80 ms bij 8000 Hz
        self._vb_i += 1

    def _proces_weg(self, p) -> None:
        if p is not self._proces:
            return   # al gestopt door ons
        if self._monsters == 0 and time.monotonic() - self._begon < 1.5:
            self.test_mislukt()   # parec startte niet, of stopte meteen zonder geluid
        else:
            self.eind_test(True)

    def test_mislukt(self) -> None:
        self.stop_test()
        self.melding.toon(t("De test lukte niet. Probeer het nog eens.", "The test did not work. Try again."), "fout")

    def eind_test(self, met_uitslag: bool) -> None:
        if not self.test_bezig:
            return
        gehoord = self._hoogste >= max(self._basis + HOORDE_BOVEN, HOORDE_MIN)
        self.stop_test()
        if not met_uitslag:
            return
        if gehoord:
            self.melding.toon(t("Je microfoon werkt.", "Your microphone works."), "goed")
        else:
            self.melding.toon(t("Geen geluid gehoord. Controleer het volume en de gekozen microfoon.",
                                "No sound heard. Check the volume and the chosen microphone."), "let_op")
        self.ververs()

    def stop_test(self) -> None:
        """Stil stoppen (geen melding)."""
        self._test_klok.stop()
        self._vb_klok.stop()
        p, self._proces = self._proces, None
        if p is not None:
            for sein in (p.readyReadStandardOutput, p.errorOccurred, p.finished):
                try:
                    sein.disconnect()
                except (RuntimeError, TypeError):
                    pass
            p.terminate()
            if not p.waitForFinished(500):
                p.kill()
                p.waitForFinished(500)
            p.deleteLater()
        self.meter.hide()
        self.test_knop.setText(t("Testen", "Test"))

    def hideEvent(self, e) -> None:  # noqa: N802
        self.stop_test()
        super().hideEvent(e)


# ================================================================ scherm ===

TERUG_NA = 15   # s: zo lang wacht 'Beeld houden?' op een klik, dan gaat het vanzelf terug (tests: 1)


class Wissel(QWidget):
    """Een plekje voor één onderdeel dat per scherm anders is (bv. de keuzes voor de verversing)."""

    def __init__(self, inhoud: QWidget):
        super().__init__()
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self.inhoud = inhoud
        self._lay.addWidget(inhoud)

    def zet(self, inhoud: QWidget) -> None:
        oud, self.inhoud = self.inhoud, inhoud
        self._lay.removeWidget(oud)
        oud.hide()
        oud.deleteLater()
        self._lay.addWidget(inhoud)
        self.updateGeometry()


def keuzes_voor(opties: list, titel: str, gekozen) -> Keuzes:
    """Keuzes met de titel van de regel erbij voor de schermlezer (zoals Rij dat bij het bouwen doet)."""
    k = Keuzes(opties)
    for knop in k.knoppen.values():
        knop.setAccessibleDescription(titel)
    k.gekozen.connect(gekozen)
    return k


class HoudenDialoog(QDialog):
    """'Beeld houden?': na een verandering die het scherm zwart kan maken. Klik je niet, dan gaat het vanzelf terug.
    Enter, Esc en het kruisje zijn allemaal 'Terugzetten' (de veilige kant)."""

    def __init__(self, ouder: QWidget):
        super().__init__(ouder)
        self.setWindowTitle(t("Dit beeld houden?", "Keep this display?"))
        self.setModal(True)
        breed = schermmaat((bugos_ui.px(460), 0))[0][0]
        self.setMinimumWidth(breed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(t("Dit beeld houden?", "Keep this display?"), "kop2"))
        self.rest = TERUG_NA
        self.teller = label("", "sub")
        lay.addWidget(self.teller)
        lay.addSpacing(4)
        knoppen = QHBoxLayout()
        knoppen.setSpacing(8)
        knoppen.addStretch(1)
        self.terug = Knop(t("Terugzetten", "Go back"), "stil", "lijn:ongedaan")
        self.terug.clicked.connect(self.reject)
        self.houden = Knop(t("Houden", "Keep"), "hoofd", "lijn:vink")
        self.houden.clicked.connect(self.accept)
        knoppen.addWidget(self.terug)
        knoppen.addWidget(self.houden)
        lay.addLayout(knoppen)
        self.terug.setDefault(True)   # een Enter uit gewoonte gaat terug
        self.terug.setFocus()
        self.klok = QTimer(self)
        self.klok.setInterval(1000)
        self.klok.timeout.connect(self.tik)
        self.zet_teller()
        self.klok.start()

    def zet_teller(self) -> None:
        self.teller.setText(t("Terug over 1 seconde", "Going back in 1 second") if self.rest == 1 else
                            t("Terug over {n} seconden", "Going back in {n} seconds").format(n=self.rest))

    def tik(self) -> None:
        self.rest -= 1
        if self.rest <= 0:
            self.klok.stop()
            self.reject()
            return
        self.zet_teller()

    def done(self, r: int) -> None:
        self.klok.stop()
        super().done(r)

    def closeEvent(self, e) -> None:  # noqa: N802
        e.ignore()
        self.reject()


def scherm_model(naam: str) -> str:
    """Het merk en type dat het scherm zelf zegt (Qt), bv. 'Samsung TV'. Niet als het alleen de aansluiting herhaalt
    (de VM zegt 'Virtual-1-QEMU Monitor')."""
    from PySide6.QtGui import QGuiApplication
    for sc in QGuiApplication.screens():
        if sc.name() == naam:
            model = (sc.model() or "").strip()
            if model and naam not in model:
                return model
    return ""


def scherm_naam(s, lijst) -> str:
    """De naam die je ziet: 'Ingebouwd scherm', 'Scherm of tv (HDMI)', of het merk van het scherm."""
    model = scherm_model(s.naam)
    if model:
        return f"{model} (HDMI)" if s.soort == "hdmi" else model
    if s.soort == "ingebouwd":
        return t("Ingebouwd scherm", "Built-in screen")
    if s.soort == "hdmi":
        return t("Scherm of tv (HDMI)", "Screen or TV (HDMI)")
    return t("Scherm", "Screen") if len(lijst) == 1 else t("Extra scherm", "Extra screen")


class SchermPagina(Blad):
    sleutel, icoon = "scherm", "computer"
    titel_nl, titel_en = "Scherm", "Display"
    uitleg_nl = "Helderheid, nachtlicht, grootte en je schermen."
    uitleg_en = "Brightness, Night light, size and your screens."
    zoekwoorden = ("scherm beeldscherm monitor helderheid nachtlicht nachtlampje groot groter klein schaal tekst "
                   "resolutie verversing hz draaien kantelen staand tweede scherm tv beamer projector uitbreiden "
                   "dupliceren hoofdscherm hdr sdr helderheid vrr adaptieve synchronisatie freesync g-sync gsync "
                   "variabele verversing oled "
                   "display screen monitor brightness night light night color blue light size bigger smaller scale "
                   "scaling text resolution refresh rate rotate rotation portrait second screen tv projector extend "
                   "duplicate mirror main screen high dynamic range sdr brightness vrr variable refresh rate adaptive "
                   "sync freesync g-sync gsync oled")
    # Extra words for single settings in Settings search (tools/build-settings-index.py), by anchor.
    setting_keywords = {"night-light": "night color blue light filter warm nachtkleur blauw licht",
                        "position": "where is this screen arrange waar staat dit scherm",
                        "refresh-rate": "hz hertz fps verversingssnelheid",
                        "scale": "make everything bigger or smaller size dpi zoom alles groter of kleiner grootte"}
    kde = "kcm_kscreen"

    def bouw(self) -> None:
        self.bezig = False
        self._schermen = None
        self._gekozen = None         # het scherm onder 'Instellen voor' (naam van de aansluiting)
        self._stand_opties = self._kies_opties = None
        g = self.kaart()
        self.helder = Regelaar()
        self.helder.veranderd.connect(lambda w: self.light.change(lambda: bi.zet_helderheid(w)))
        self.helder_rij = Rij("zon", t("Helderheid", "Brightness"), "", self.helder)
        g.voeg(self.helder_rij)
        # At once on a laptop (how bright it is follows); a monitor on a PC only when KDE says that it can (B134).
        self.show_brightness(bi.VOORBEELD or bi.backlight() is not None)
        self.nacht = schuifje(False, lambda aan: (self.night.change(lambda: bi.zet_nachtlicht(aan), self.saved),
                                                  self.deps.update(night_light=aan)))
        self.nacht_rij = Rij("maan", t("Nachtlicht", "Night light"),
                             t("Warmere kleuren in de avond", "Warmer colours in the evening"), self.nacht)
        g.voeg(self.nacht_rij)
        # Game mode holds Night light off (bugos_settings_dependencies).
        self.deps = deps.Notes(self)
        self.deps.attach("display-night-light-game-mode", self.nacht_rij)
        # Je schermen: alleen met twee of meer (een laptop met een tv, twee monitoren).
        self.schermen_kop = sectie(t("Je schermen", "Your screens"), wrap=True)
        self.lay.addWidget(self.schermen_kop)
        self.schermen_kaart = kaart_zonder_kop(self.lay)
        titel_stand = t("Meer dan één scherm", "More than one screen")
        self.stand = Wissel(keuzes_voor([], titel_stand, self.zet_stand))
        self.stand_rij = Rij("computer", titel_stand, t("Uitbreiden, of hetzelfde beeld op elk scherm",
                                                        "Extend, or the same picture on every screen"), self.stand)
        self.schermen_kaart.voeg(self.stand_rij)
        titel_kies = t("Instellen voor", "Settings for")
        self.kies = Wissel(keuzes_voor([], titel_kies, self.kies_scherm))
        self.kies_rij = Rij("computer", titel_kies, "", self.kies)
        self.schermen_kaart.voeg(self.kies_rij)
        # Er zijn twee schermen, maar kscreen-doctor gaf niets: zeg dat, in plaats van spiegelen en uitbreiden stil weg
        # te laten (VM-test 2026-11-27).
        opnieuw = Knop(t("Opnieuw proberen", "Try again"), "gewoon", "lijn:verversen")
        opnieuw.clicked.connect(lambda _c=False: self.ververs())
        self.fout_rij = Rij("uitroep", t("Je schermen konden niet gelezen worden", "Your screens could not be read"),
                            t("Probeer het later nog eens.", "Try again later."), opnieuw)
        self.schermen_kaart.voeg(self.fout_rij)
        self.fout_rij.hide()
        self.schermen_kop.hide()
        self.schermen_kaart.hide()
        # Het beeld van (het gekozen) scherm. Zonder gegevens van kscreen-doctor alleen de grootte, zoals vroeger.
        self.beeld_kop = sectie(t("Grootte", "Size"), wrap=True)
        self.lay.addWidget(self.beeld_kop)
        self.beeld_kaart = kaart_zonder_kop(self.lay)
        hoofd = QWidget()
        hl = QHBoxLayout(hoofd)
        hl.setContentsMargins(0, 0, 0, 0)
        self.hoofd_chip = Chip(t("Dit is je hoofdscherm", "This is your main screen"), "goed")
        self.hoofd_knop = Knop(t("Maak hoofdscherm", "Make main screen"), "gewoon", "lijn:computer")
        self.hoofd_knop.clicked.connect(self.maak_hoofd)
        hl.addWidget(self.hoofd_chip)
        hl.addWidget(self.hoofd_knop)
        self.hoofd_rij = Rij("ster", t("Hoofdscherm", "Main screen"),
                             t("Hier komen de taakbalk en nieuwe vensters", "The taskbar and new windows go here"), hoofd)
        self.beeld_kaart.voeg(self.hoofd_rij)
        titel_plek = t("Positie", "Position")
        self.plek = keuzes_voor([("links", t("Links", "Left")), ("rechts", t("Rechts", "Right")),
                                 ("boven", t("Boven", "Above")), ("onder", t("Onder", "Below"))], titel_plek,
                                self.zet_plek)
        self.plek_rij = Rij("kaart", titel_plek, t("Ten opzichte van je hoofdscherm", "Relative to your main screen"),
                            self.plek)
        self.beeld_kaart.voeg(self.plek_rij)
        self.resolutie_rij = Rij("computer", t("Resolutie", "Resolution"), "", klikbaar=True)
        self.resolutie_rij.geklikt.connect(self.kies_resolutie)
        self.beeld_kaart.voeg(self.resolutie_rij)
        titel_hz = t("Verversing", "Refresh rate")
        self.hz = Wissel(keuzes_voor([(60, "60 Hz")], titel_hz, self.zet_hz))
        self.hz_rij = Rij("meter", titel_hz, t("Hoger is vloeiender", "Higher is smoother"), self.hz)
        self.beeld_kaart.voeg(self.hz_rij)
        self.build_color_rows()
        titel_draai = t("Draaien", "Rotation")
        self.draai = keuzes_voor([(1, t("Gewoon", "Normal")), (2, t("Links", "Left")), (8, t("Rechts", "Right")),
                                  (4, t("Omgekeerd", "Upside down"))], titel_draai, self.zet_draai)
        self.draai_rij = Rij("verversen", titel_draai, t("Voor een scherm dat op zijn kant staat",
                                                         "For a screen that stands on its side"), self.draai)
        self.beeld_kaart.voeg(self.draai_rij)
        self.grootte = Keuzes([(w, f"{w:.0%}") for w in bi.SCHALEN])
        self.grootte.gekozen.connect(self.zet_grootte)
        self.grootte_rij = Rij("computer", t("Schaal", "Scale"),
                               t("Tekst, knoppen en vensters", "Text, buttons and windows"), self.grootte)
        self.beeld_kaart.voeg(self.grootte_rij)
        # Advanced scaling (Windows 11: Scale > Advanced scaling): apps that do not scale well by themselves.
        from bugos_settings_app_scaling import AppScaling
        self.app_scaling = AppScaling(self, self.beeld_kaart)
        aanzetten = Knop(t("Aanzetten", "Turn on"), "gewoon", "lijn:aan")
        aanzetten.clicked.connect(self.zet_aan)
        self.uit_rij = Rij("computer", t("Dit scherm staat uit", "This screen is off"),
                           t("Je gebruikt nu alleen het andere scherm", "You only use the other screen now"), aanzetten)
        self.beeld_kaart.voeg(self.uit_rij)
        for r in (self.hoofd_rij, self.plek_rij, self.resolutie_rij, self.hz_rij, self.draai_rij, self.uit_rij):
            r.hide()
        # The quick menu, the keys for brightness (without PowerDevil only the lamp itself tells), and whoever else changes
        # something about the screens.
        lamp = [folder / "brightness" for folder in [bi.backlight()] if folder is not None]
        self.light = Follow(self, bi.helderheid, self.show_light, self.helder.held, Outside(lamp, BRIGHTNESS))
        self.night = Follow(self, bi.nachtlicht, self.show_night_light, wake=Outside(["kwinrc"]))
        self.screens = Follow(self, self.read_screens, self.show_screens,
                              lambda: self.bezig or self._sdr_busy or self.sdr_slider.held(), Outside([SCREENS]))
        # Een tv in- of uitpluggen terwijl de pagina open is: meteen bijwerken.
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        if app is not None:
            app.screenAdded.connect(self.schermen_anders)
            app.screenRemoved.connect(self.schermen_anders)

    def build_color_rows(self) -> None:
        """HDR, SDR brightness and adaptive sync (VRR) for the chosen screen; each row only shows when the screen can
        do it (kscreen-doctor -j only lists what a screen supports, see bugos_display_hdr)."""
        self._color: dict[str, hdr.ScreenColor] = {}
        self._sdr_busy = False
        self._sdr_next: tuple[str, int] | None = None
        self.hdr_switch = schuifje(False, self.set_hdr)
        self.hdr_row = Rij("zon", t("HDR", "HDR"),
                           t("Fellere lichtpunten en rijkere kleuren in games, films en foto's die het ondersteunen.",
                             "Brighter highlights and richer colours in games, videos and photos that support it."),
                           self.hdr_switch)
        self.beeld_kaart.voeg(beta_row(self.hdr_row, "scherm", "hdr"))
        # A game with its own HDR setting (Gaming > Recent games) switches this while it runs.
        self.deps.attach("display-hdr-game-profiles", self.hdr_row)
        self.sdr_slider = Regelaar(hdr.nits_to_percent(hdr.SDR_DEFAULT_NITS))
        self.sdr_slider.veranderd.connect(self.set_sdr)
        self.sdr_row = Rij("foto", t("Helderheid van gewone beelden", "SDR content brightness"),
                           t("Vensters en gewone video's terwijl HDR aan staat. Op de hoogste stand zien games geen "
                             "HDR.",
                             "Windows and ordinary videos while HDR is on. At the highest setting, "
                             "games don't see HDR."), self.sdr_slider)
        self.beeld_kaart.voeg(beta_row(self.sdr_row, "scherm", "sdr-content-brightness"))
        vrr_title = t("Adaptieve synchronisatie (VRR)", "Adaptive sync (VRR)")
        self.vrr_choices = keuzes_voor([("never", t("Nooit", "Never")), ("automatic", t("Automatisch", "Automatic")),
                                ("always", t("Altijd", "Always"))], vrr_title, self.set_vrr)
        self.vrr_row = Rij("videokaart", vrr_title,
                           t("FreeSync en G-Sync: minder haperen en scheuren. Automatisch: alleen op volledig scherm.",
                             "FreeSync and G-Sync: less stutter and tearing. Automatic: only in "
                             "full screen."), self.vrr_choices)
        self.beeld_kaart.voeg(beta_row(self.vrr_row, "scherm", "adaptive-sync-vrr"))
        for r in (self.hdr_row, self.sdr_row, self.vrr_row):
            r.hide()

    def schermen_anders(self, *_a) -> None:
        if self.isVisible():
            self.ververs()

    def ververs(self) -> None:
        self.light.now()
        self.night.now()
        self.screens.now()

    @staticmethod
    def read_screens() -> tuple:
        # één keer kscreen-doctor (de grootte staat erin)
        schermen, kleur = tegelijk(bi.beeldschermen, hdr.read)
        hoofd = next((s for s in schermen or [] if s.hoofd), None)
        return hoofd.schaal if hoofd else bi.schaal(), schermen, kleur

    def show_light(self, percent: int | None) -> None:
        self.show_brightness(percent is not None)
        if percent is not None:
            self.helder.zet(percent)

    def show_night_light(self, on: bool | None) -> None:
        if on is not None:
            self.nacht.zet_stil(on)
            self.deps.update(night_light=on)

    def show_screens(self, answer) -> None:
        if not answer:
            return
        # Zonder schermen (kscreen-doctor werkt niet): de grens van Qt, zoals vroeger (U397, I13).
        schaal, self._schermen, kleur = answer
        self._color = kleur or {}
        self.toon_schermen()
        s = self.gekozen_scherm()
        self.toon_beeld(s, s.schaal if s is not None else schaal)

    def show_brightness(self, there: bool) -> None:
        """Kan dit scherm niet feller of donkerder (een pc met een losse monitor, de VM), dan is de rij er niet, en begint
        ook de uitleg bovenaan niet over 'Helderheid' (B-21)."""
        self.helder_rij.setVisible(there)
        if self.sub is not None:
            self.sub.setText(t(self.uitleg_nl, self.uitleg_en) if there else
                             t("Nachtlicht, grootte en je schermen.", "Night light, size and your screens."))

    def meer_schermen(self) -> bool:
        return len(self._schermen or []) >= 2

    def toon_schermen(self) -> None:
        """De kaart 'Je schermen': uitbreiden, hetzelfde beeld, of maar één aan; en welk scherm je instelt."""
        lijst = self._schermen or []
        meer = self.meer_schermen()
        from PySide6.QtGui import QGuiApplication
        niet_gelezen = self._schermen is None and len(QGuiApplication.screens()) >= 2 and not bi.VOORBEELD
        self.fout_rij.setVisible(niet_gelezen)
        self.stand_rij.setVisible(not niet_gelezen)
        self.kies_rij.setVisible(not niet_gelezen)
        self.schermen_kop.setVisible(meer or niet_gelezen)
        self.schermen_kaart.setVisible(meer or niet_gelezen)
        if not meer:
            self._gekozen = None
            return
        nummers = bi.schermnummers(lijst)
        if self._gekozen not in nummers:
            hoofd = next((s for s in lijst if s.hoofd), lijst[0])
            self._gekozen = hoofd.naam
        op_nummer = sorted(lijst, key=lambda s: nummers[s.naam])
        opties = [("uitbreiden", t("Uitbreiden", "Extend")), ("kopie", t("Hetzelfde beeld", "Duplicate"))]
        if len(lijst) == 2:
            opties += [("alleen:" + s.naam, t("Alleen {n}", "Only {n}").format(n=nummers[s.naam])) for s in op_nummer]
        if opties != self._stand_opties:
            self._stand_opties = opties
            self.stand.zet(keuzes_voor(opties, self.stand_rij.titel.text(), self.zet_stand))
        stand = bi.schermstand(lijst)
        if stand in self.stand.inhoud.knoppen:
            self.stand.inhoud.zet(stand)
        else:
            niets_gekozen(self.stand.inhoud)   # (3 schermen, maar één aan)
        kies = [(s.naam, t("Scherm {n}", "Screen {n}").format(n=nummers[s.naam])) for s in op_nummer]
        if kies != self._kies_opties:
            self._kies_opties = kies
            self.kies.zet(keuzes_voor(kies, self.kies_rij.titel.text(), self.kies_scherm))
        self.kies.inhoud.zet(self._gekozen)
        s = self.gekozen_scherm()
        self.kies_rij.zet_uitleg(scherm_naam(s, lijst) if s is not None else "")

    def toon_beeld(self, s, schaal: float) -> None:
        """Hoofdscherm, plek, resolutie, verversing, draaien en grootte van het gekozen scherm."""
        lijst = self._schermen or []
        self._schaal = schaal   # onthouden: bij een klik niet opnieuw kscreen-doctor vragen (dat houdt het venster op) (U407)
        if s is None:
            self.beeld_kop.setText(t("Grootte", "Size"))
            for r in (self.hoofd_rij, self.plek_rij, self.resolutie_rij, self.hz_rij, self.draai_rij, self.uit_rij):
                r.hide()
            self.grootte_rij.show()
            self.toon_grootte(schaal)
            self.show_color(None)
            return
        if self.meer_schermen():
            self.beeld_kop.setText(t("Scherm {n} · {naam}", "Screen {n} · {naam}").format(
                n=bi.schermnummers(lijst)[s.naam], naam=scherm_naam(s, lijst)))
        else:
            self.beeld_kop.setText(t("Beeld", "Picture"))
        if not s.aan:   # 'Alleen' het andere scherm: dit scherm staat uit
            for r in (self.hoofd_rij, self.plek_rij, self.resolutie_rij, self.hz_rij, self.draai_rij, self.grootte_rij):
                r.hide()
            self.app_scaling.set_visible(False)
            self.uit_rij.show()
            self.show_color(None)
            return
        self.uit_rij.hide()
        stand = bi.schermstand(lijst)
        aan = [x for x in lijst if x.aan]
        self.hoofd_rij.setVisible(len(aan) >= 2 and stand != "kopie")
        self.hoofd_chip.setVisible(s.hoofd)
        self.hoofd_knop.setVisible(not s.hoofd)
        kant = bi.huidige_kant(lijst, s.naam)
        self.plek_rij.setVisible(stand == "uitbreiden" and kant is not None)
        if kant is not None:
            self.plek.zet(kant)
        b, h = bi.huidige_resolutie(s)
        self.resolutie_rij.zet_uitleg(t("Nu {b} × {h}", "Now {b} × {h}").format(b=b, h=h))
        self.resolutie_rij.setVisible(bool(s.standen))
        opties = bi.verversingen(s, b, h)
        if [hz for _i, hz in opties] != list(self.hz.inhoud.knoppen):
            self.hz.zet(keuzes_voor([(hz, f"{hz} Hz") for _i, hz in opties] or [(0, "")],
                                    self.hz_rij.titel.text(), self.zet_hz))
        nu = s.stand()
        if nu is not None and round(nu.hz) in self.hz.inhoud.knoppen:
            self.hz.inhoud.zet(round(nu.hz))
        else:
            niets_gekozen(self.hz.inhoud)
        self.hz_rij.setVisible(len(opties) > 1)
        if s.draai in self.draai.knoppen:
            self.draai.zet(s.draai)
        else:
            niets_gekozen(self.draai)   # gespiegeld (uit KDE): geen van de vier
        self.draai_rij.show()
        self.grootte_rij.show()
        self.toon_grootte(schaal)
        self.show_color(s)

    def color_of(self, s):
        """HDR and VRR of screen s (a bi.Beeldscherm), or None when unknown or the screen is off."""
        if s is None or not s.aan:
            return None
        k = getattr(self, "_color", {}).get(s.naam)
        return k if k is not None and k.enabled else None

    def show_color(self, s) -> None:
        """Show HDR, SDR brightness and adaptive sync only for what this screen can do."""
        k = self.color_of(s)
        self.hdr_row.setVisible(k is not None and k.hdr_capable)
        self.sdr_row.setVisible(k is not None and k.hdr_capable and k.hdr_on)
        self.vrr_row.setVisible(k is not None and k.vrr_capable)
        if k is None:
            return
        if not k.hdr_capable:
            log_hidden(f"Display > HDR ({s.naam})", "the display does not report HDR (kscreen-doctor)")
        if not k.vrr_capable:
            log_hidden(f"Display > Adaptive sync ({s.naam})", "the display does not report VRR (kscreen-doctor)")
        self.hdr_switch.zet_stil(k.hdr_on)
        if not self._sdr_busy:   # not while you drag the slider
            self.sdr_slider.zet(hdr.nits_to_percent(k.sdr_nits))
        if k.vrr in self.vrr_choices.knoppen:
            self.vrr_choices.zet(k.vrr)
        else:
            niets_gekozen(self.vrr_choices)

    def toon_grootte(self, schaal: float) -> None:
        self.app_scaling.set_visible(True)
        self.app_scaling.scale_seen()
        # Op een klein scherm (1366×768) is 200% maar 683×384: dan past niets meer, ook de knop terug niet. Alleen
        # groottes aanbieden waarbij minstens 1024×700 overblijft (de huidige blijft altijd te kiezen) (U397).
        grens = self.grens()
        te_groot = []
        for waarde, knop in self.grootte.knoppen.items():
            mag = waarde <= max(grens, schaal + 0.01)
            knop.setEnabled(mag)
            # Een grijze knop zonder uitleg leek kapot: op een laptop van 1280 x 800 deed 125 % 'niets' (B-03).
            # Nu zegt de knop zelf (tip) en de regel eronder waarom het niet kan.
            knop.setToolTip("" if mag else t("Te groot voor dit scherm.", "Too big for this screen."))
            if not mag:
                te_groot.append(waarde)
        uitleg = t("Tekst, knoppen en vensters", "Text, buttons and windows")
        if te_groot:
            grootste = max(w for w in self.grootte.knoppen if w not in te_groot)
            uitleg += ". " + t("Groter dan {p} past niet op dit scherm.",
                               "Bigger than {p} does not fit on this screen.").format(p=f"{grootste:.0%}")
        # KWin picks the size of a new screen in steps of 5 %, and KDE's own settings have more sizes than the buttons here.
        show_choice(self.grootte_rij, self.grootte, next((w for w in bi.SCHALEN if abs(w - schaal) < 0.005), None),
                    f"{schaal:.0%}", uitleg)

    def gekozen_scherm(self):
        schermen = getattr(self, "_schermen", None)
        if not schermen:
            return None
        return next((s for s in schermen if s.naam == self._gekozen), None) or \
            next((s for s in schermen if s.hoofd), schermen[0])

    def grens(self) -> float:
        """De grootste grootte voor het gekozen scherm: uit de echte beeldpunten als we die weten (P2)."""
        s = self.gekozen_scherm()
        return bi.grootste_schaal(s) if s is not None else groot_genoeg()

    # ------------------------------------------------------------ veranderen ---

    def kies_scherm(self, naam: str) -> None:
        self._gekozen = naam
        self.toon_schermen()
        s = self.gekozen_scherm()
        if s is not None:
            self.toon_beeld(s, s.schaal)

    def zet_stand(self, stand: str) -> None:
        lijst = self._schermen or []
        if not lijst or stand == bi.schermstand(lijst):
            return
        if stand == "uitbreiden":
            stappen = bi.stappen_uitbreiden(lijst)
        elif stand == "kopie":
            stappen = bi.stappen_kopie(lijst)
        else:
            stappen = bi.stappen_alleen(lijst, stand.partition(":")[2])
        self.verander(stappen)

    def maak_hoofd(self) -> None:
        s = self.gekozen_scherm()
        if s is not None and not s.hoofd:
            self.verander(bi.stappen_hoofd(self._schermen, s.naam))

    def zet_plek(self, kant: str) -> None:
        s = self.gekozen_scherm()
        lijst = self._schermen or []
        if s is None or kant == bi.huidige_kant(lijst, s.naam):
            return
        self.verander(bi.stappen_plek(lijst, s.naam, kant))

    def zet_aan(self) -> None:
        if self._schermen:
            self.verander(bi.stappen_uitbreiden(self._schermen))

    def kies_resolutie(self) -> None:
        s = self.gekozen_scherm()
        if s is None or self.bezig:
            return
        nu = bi.huidige_resolutie(s)
        items = [((b, h), t("{b} × {h} (aanbevolen)", "{b} × {h} (recommended)").format(b=b, h=h) if beste
                  else f"{b} × {h}") for b, h, beste in bi.resoluties(s)]
        d = KiesDialoog(self, t("Kies een resolutie", "Choose a resolution"), items, huidig=nu)
        if run_dialog(d) and d.gekozen and tuple(d.gekozen) != nu:
            b, h = d.gekozen
            self.verander(bi.stappen_stand(s.naam, bi.stand_voor(s, b, h)))

    def zet_hz(self, hz: int) -> None:
        s = self.gekozen_scherm()
        nu = s.stand() if s is not None else None
        if s is None or (nu is not None and round(nu.hz) == hz):
            return
        b, h = bi.huidige_resolutie(s)
        self.verander(bi.stappen_stand(s.naam, bi.stand_voor(s, b, h, hz)))

    def zet_draai(self, code: int) -> None:
        s = self.gekozen_scherm()
        if s is None or s.draai == code:
            return
        self.verander(bi.stappen_draai(s.naam, code))

    def zet_grootte(self, waarde: float) -> None:
        if waarde > max(self.grens(), getattr(self, "_schaal", 1.0) + 0.01):   # (U397, U407)
            self.melding.toon(t("Dat is te groot voor dit scherm.", "That is too big for this screen."), "let_op")
            self.ververs()
            return
        s = self.gekozen_scherm()
        per_scherm = s is not None and sum(1 for x in self._schermen or [] if x.aan) >= 2
        self.melding.toon(t("Grootte {p} wordt ingesteld…", "Setting size to {p}…").format(p=f"{waarde:.0%}"))

        def klaar(ok) -> None:
            if ok:
                self._schaal = waarde
                self.app_scaling.scale_seen()
                self.melding.toon(t("Klaar. Open apps die al open staan opnieuw.",
                                    "Done. Reopen apps that are already open."), "goed")
            else:
                self.melding.toon(t("Dat lukte niet. Probeer een andere grootte.",
                                    "That did not work. Try another size."), "fout")
        # Eén scherm: precies zoals vroeger (alle schermen). Meer: alleen het gekozen scherm. Read again after it: the
        # other screens moved along (I4), and after a failure the real size is chosen again.
        self.screens.change((lambda: bi.zet_schaal(waarde, s.naam)) if per_scherm else (lambda: bi.zet_schaal(waarde)), klaar)

    # ---------------------------------------------------------- HDR and adaptive sync ---

    def set_hdr(self, on: bool) -> None:
        s = self.gekozen_scherm()
        k = self.color_of(s)
        if k is None or not k.hdr_capable or self.bezig or k.hdr_on == on:
            self.show_color(s)   # the switch back to how it really is
            return
        if on:   # it can make a screen look wrong (or stay dark): then 'Keep this display?', as for a resolution
            self.change_color(lambda: hdr.turn_on(s.naam), self.after_hdr_on)
        else:
            self.change_color(lambda: hdr.apply([hdr.hdr_step(s.naam, False)]))

    def set_vrr(self, policy: str) -> None:
        s = self.gekozen_scherm()
        k = self.color_of(s)
        if k is None or not k.vrr_capable or self.bezig or k.vrr == policy:
            self.show_color(s)
            return
        self.change_color(lambda: hdr.apply([hdr.vrr_step(s.naam, policy)]))

    def change_color(self, work, done=None) -> None:
        self.zet_slot(True)
        self.melding.toon(t("Even geduld…", "One moment…"), seconden=0)
        op_achtergrond(self, work, done or self.after_color_change)

    def after_color_change(self, r) -> None:
        if r is None or not r.ok:
            self.melding.toon(hdr.failure_text(r.reason if r is not None else ""), "fout")
        else:
            self.melding.toon(t("Klaar.", "Done."), "goed")
        self.klaar_met_wijzigen()

    def after_hdr_on(self, done) -> None:
        r, w = done or (None, None)
        if w is None or (not r.ok and w.terug):
            self.after_color_change(r)   # refused: it says what to look at (the cable, the monitor's own menu)
        else:
            self.na_wijzigen(w)          # 'Keep this display?'

    def set_sdr(self, percent: int) -> None:
        """The slider: applied while you drag, but one kscreen-doctor at a time (it can take seconds); the last value
        always wins."""
        s = self.gekozen_scherm()
        k = self.color_of(s)
        if k is None or not k.hdr_on:
            return
        nits = hdr.percent_to_nits(percent)
        if self._sdr_busy:
            self._sdr_next = (s.naam, nits)
            return
        self._sdr_busy = True
        name = s.naam
        op_achtergrond(self, lambda: hdr.apply([hdr.sdr_step(name, nits)]), lambda r: self.after_sdr(r, name, nits))

    def after_sdr(self, r, name: str, nits: int) -> None:
        self._sdr_busy = False
        if r is not None and r.ok and name in self._color:
            self._color[name].sdr_nits = nits
        nxt, self._sdr_next = self._sdr_next, None
        if nxt is not None and nxt[1] != nits:
            self._sdr_busy = True
            n2, nits2 = nxt
            op_achtergrond(self, lambda: hdr.apply([hdr.sdr_step(n2, nits2)]), lambda r2: self.after_sdr(r2, n2, nits2))
            return
        if r is None or not r.ok:
            self.melding.toon(hdr.failure_text(r.reason if r is not None else ""), "fout")
        self.screens.now()

    def zet_slot(self, dicht: bool) -> None:
        self.bezig = dicht
        self.schermen_kaart.setEnabled(not dicht)
        self.beeld_kaart.setEnabled(not dicht)

    def verander(self, stappen: list[str]) -> None:
        """Iets aan de schermen veranderen. Kan het beeld zwart worden, dan daarna 'Beeld houden?' (C3)."""
        if self.bezig or not stappen:
            self.ververs()   # de knoppen weer zoals het echt staat
            return
        self.zet_slot(True)
        self.melding.toon(t("Even geduld…", "One moment…"), seconden=0)
        op_achtergrond(self, lambda: bi.scherm_wijzigen(stappen), self.na_wijzigen)

    def klaar_met_wijzigen(self) -> None:
        self.zet_slot(False)
        self.ververs()

    def na_wijzigen(self, w) -> None:
        if w is None or not w.gelukt:
            if w is not None and not w.terug:
                self.melding.toon(t("Dat lukte niet. BugOS zet je scherm zo vanzelf terug zoals het was.",
                                    "That did not work. BugOS puts your screen back as it was in a moment."), "fout")
            else:
                self.melding.toon(t("Dat lukte niet. Je scherm staat weer zoals het was.",
                                    "That did not work. Your screen is back as it was."), "fout")
            self.klaar_met_wijzigen()
            return
        if not w.risico:
            self.melding.toon(t("Klaar.", "Done."), "goed")
            self.klaar_met_wijzigen()
            return
        # De vraag gaat open: een verse timer die pas na de vraag afgaat (review I3).
        op_achtergrond(self, lambda: bi.vangnet_opnieuw(w.vangnet, w.herstel, TERUG_NA + 15),
                       lambda nieuw: self.vraag_houden(w, nieuw if nieuw is not None else w.vangnet))

    def vraag_houden(self, w, vangnet) -> None:
        self.melding.hide()
        houden = run_dialog(HoudenDialoog(self)) == QDialog.DialogCode.Accepted
        if houden:
            def gehouden(ok) -> None:
                if ok:
                    self.melding.toon(t("Klaar. Het nieuwe beeld blijft.", "Done. The new display stays."), "goed")
                else:   # de timer liep nog: misschien springt het toch terug (review I3)
                    self.melding.toon(t("Het nieuwe beeld blijft misschien niet. Springt het terug, kies het dan nog "
                                        "een keer.", "The new display may not stay. If it switches back, choose it "
                                        "again."), "let_op")
                self.klaar_met_wijzigen()
            op_achtergrond(self, lambda: bi.vangnet_uit(vangnet), gehouden)
        else:
            def terug(ok) -> None:
                if ok:
                    self.melding.toon(t("Het beeld staat weer zoals het was.", "The display is back as it was."), "info")
                else:
                    self.melding.toon(t("Terugzetten lukte niet. BugOS probeert het zo nog een keer.",
                                        "Going back did not work. BugOS tries again in a moment."), "fout")
                self.klaar_met_wijzigen()
            op_achtergrond(self, lambda: bi.scherm_terug(w.herstel, vangnet), terug)


def groot_genoeg() -> float:
    """De grootste schaal waarbij het scherm nog minstens 1024×700 (logische) beeldpunten heeft (U397)."""
    from PySide6.QtGui import QGuiApplication
    scherm = QGuiApplication.primaryScreen()
    if scherm is None:
        return 2.0
    echt_b = scherm.size().width() * scherm.devicePixelRatio()
    echt_h = scherm.size().height() * scherm.devicePixelRatio()
    beste = 1.0
    for w in (1.0, 1.25, 1.5, 1.75, 2.0):
        if echt_b / w >= 1024 and echt_h / w >= 700:
            beste = w
    return beste


# =============================================================== energie ===

# Power mode: name, one line and icon of each mode, in Windows 11 wording. The quick menu's Power mode button uses
# the same names (QuickMenu.qml powerModeNames; tools/test_power.py keeps them equal).
PROFIEL_TEKST = {
    "power-saver": (t("Beste energie-efficiëntie", "Best power efficiency"),
                    t("Langere batterijduur", "Longer battery life"), "batterij"),
    # Geen vinkje als icoon: dat leek naast de rode rand van een andere keuze een tweede aangevinkte keuze (B-14).
    "balanced": (t("Gebalanceerd", "Balanced"), t("Aanbevolen", "Recommended"), "weegschaal"),
    "performance": (t("Beste prestaties", "Best performance"), t("Gebruikt meer stroom", "Uses more power"), "spel"),
}


def keuze_kaart(icoon_naam: str, naam: str, uitleg_tekst: str) -> KeuzeKaart:
    inhoud = QWidget()
    il = QVBoxLayout(inhoud)
    il.setContentsMargins(4, 4, 4, 4)
    il.setSpacing(6)
    plaatje = QLabel()
    zet_label_icoon(plaatje, lijn_icoon(icoon_naam, "tekst", 24, gekozen=None), 24)
    il.addWidget(plaatje)
    il.addWidget(label(naam, "kop3", wrap=False))
    uitleg_label = label(uitleg_tekst, "klein")
    il.addWidget(uitleg_label)
    kaart = KeuzeKaart(inhoud)
    kaart.uitleg_label = uitleg_label   # (Energie zet een andere uitleg op een pc zonder batterij, B-21)
    kaart.setMinimumHeight(112)
    return kaart


def time_text(seconds: int) -> str:
    """How long before the screen goes off or the computer sleeps, exactly: '2 min', '1 h 30 min', '90 s'."""
    return t("{s} s", "{s} s").format(s=seconds) if seconds % 60 else bi.minutes_text(seconds // 60)


def action_text(action: int) -> str:
    """What the power button or the lid does (PowerDevil's numbers), also what has no button here; '' when unknown."""
    return {bi.KNOP_NIETS: t("Niets", "Nothing"), bi.KNOP_SLAPEN: t("Slapen", "Sleep"), 2: t("Sluimerstand", "Hibernate"),
            bi.KNOP_UIT: t("Uitzetten", "Shut down"), bi.KNOP_VRAGEN: t("Vragen", "Ask"), 32: t("Vergrendelen", "Lock"),
            bi.KNOP_SCHERM_UIT: t("Scherm uit", "Screen off"), 128: t("Scherm aan of uit", "Screen on or off")}.get(action, "")


class EnergiePagina(Blad):
    sleutel, icoon = "energie", "batterij"
    titel_nl, titel_en = "Energie", "Power"
    uitleg_nl = "Energiestand, batterij en slaapstand."
    uitleg_en = "Power mode, battery and sleep."
    zoekwoorden = ("energie batterij accu stroom zuinig snel prestaties slaapstand opladen energiestand "
                   "batterijconditie laadlimiet power battery energy saver performance sleep suspend charging lid "
                   "screen off power mode efficiency battery health charge limit")
    # Extra words for single settings in Settings search (tools/build-settings-index.py), by anchor.
    setting_keywords = {"charge-limit": "battery charge threshold 80% accu laaddrempel",
                        "keep-awake": "prevent sleep caffeine stay on no lock slaapstand tegenhouden aan blijven",
                        "battery-health": "battery wear capacity accu slijtage capaciteit",
                        "sleep-after": "sleep when you do nothing suspend timeout slaapstand als je niets doet",
                        "turn-off-the-screen-after": "screen off when you do nothing display timeout "
                                                     "scherm uit als je niets doet"}
    kde = "kcm_powerdevilprofilesconfig"

    def bouw(self) -> None:
        self.batterij_kaart = self.kaart()
        self.batterij = Rij("batterij", t("Batterij", "Battery"), "")
        self.batterij_kaart.voeg(self.batterij)
        self.profiel_kop = sectie(t("Energiestand", "Power mode"), wrap=True)
        self.lay.addWidget(self.profiel_kop)
        # Kolommen (zonder marge: op één lijn met de titel en de andere kaarten, D06): drie naast elkaar, en op een
        # half scherm (640 px) minder per regel in plaats van dat 'Snel' rechts wegvalt (B-02).
        self.profiel_rij = Kolommen(12)
        self.profielen: dict[str, KeuzeKaart] = {}
        groep = QButtonGroup(self)
        for profiel in bi.PROFIELEN:
            naam, uitleg, ic = PROFIEL_TEKST[profiel]
            kaart = keuze_kaart(ic, naam, uitleg)
            kaart.clicked.connect(lambda _c=False, p=profiel: self.zet_profiel(p))
            groep.addButton(kaart)
            self.profielen[profiel] = kaart
            self.profiel_rij.voeg(kaart)
        self.lay.addWidget(self.profiel_rij)
        # What decides instead of these rows (bugos_settings_dependencies): game mode, Keep awake, and Sleep when it comes
        # before Screen off.
        self.deps = deps.Notes(self)
        self.deps.attach("power-mode-game-mode", layout=self.lay)
        g = self.kaart(t("Scherm uit en slapen", "Screen off and sleep"))
        self.scherm_uit = Keuzes([(300, t("5 min", "5 min")), (600, t("10 min", "10 min")), (1800, t("30 min", "30 min")),
                                  (0, t("Nooit", "Never"))])
        self.scherm_uit.gekozen.connect(lambda s: self.save_setting(lambda: bi.zet_scherm_uit_na(s)))
        self.scherm_rij = Rij("computer", t("Scherm uitschakelen na", "Turn off the screen after"), "",
                              self.scherm_uit)
        g.voeg(self.scherm_rij)
        # 10 min: KDE's own time on the battery (U243)
        self.slaap = Keuzes([(600, t("10 min", "10 min")), (900, t("15 min", "15 min")), (1800, t("30 min", "30 min")), (3600, t("1 uur", "1 hour")),
                             (0, t("Nooit", "Never"))])
        self.slaap.gekozen.connect(lambda s: self.save_setting(lambda: bi.zet_slaap_na(s)))
        self.slaap_rij = Rij("maan", t("Slaapstand na", "Sleep after"), "", self.slaap)
        g.voeg(self.slaap_rij)
        # The same switch as in the quick menu, and what the lines about Keep awake lead to (B717).
        self.awake = schuifje(False, lambda on: self.follow.change(lambda: bi.set_keep_awake(on), self.awake_saved))
        self.awake_row = Rij("oog", t("Wakker houden", "Keep awake"),
                             t("Het scherm blijft aan en deze pc gaat niet slapen", "The screen stays on and this PC doesn't sleep"),
                             self.awake)
        g.voeg(self.awake_row)
        for key in ("power-screen-off-game-mode", "power-screen-off-keep-awake", "power-screen-off-sleep"):
            self.deps.attach(key, self.scherm_rij)
        for key in ("power-sleep-game-mode", "power-sleep-keep-awake"):
            self.deps.attach(key, self.slaap_rij)
        self.scherm_uit.gekozen.connect(lambda s: self.deps.update(screen_off=s))
        self.slaap.gekozen.connect(lambda s: self.deps.update(sleep=s, sleep_time=time_text(s)))
        self.aanuit = Keuzes([(bi.KNOP_VRAGEN, t("Vragen", "Ask")), (bi.KNOP_SLAPEN, t("Slapen", "Sleep")),
                              (bi.KNOP_UIT, t("Uitzetten", "Shut down"))])
        self.aanuit.gekozen.connect(lambda w: self.save_setting(lambda: bi.zet_aanuit_knop(w)))
        self.aanuit_rij = Rij("aan", t("Als je op de aan/uit-knop drukt", "When you press the power button"), "", self.aanuit)
        g.voeg(self.aanuit_rij)
        self.deksel = Keuzes([(bi.KNOP_SLAPEN, t("Slapen", "Sleep")), (bi.KNOP_SCHERM_UIT, t("Scherm uit", "Screen off")),
                              (bi.KNOP_NIETS, t("Niets", "Nothing"))])
        self.deksel.gekozen.connect(lambda w: self.save_setting(lambda: bi.zet_deksel(w)))
        self.deksel_rij = Rij("laptop", t("Als je de laptop dichtklapt", "When you close the laptop"), "", self.deksel)
        g.voeg(self.deksel_rij)
        # Battery health, Charge limit and the sleep line (bugos_settings_power).
        self.power = bsp.PowerRows(self, self.batterij_kaart, g)
        # Battery usage: its own sub-page (bugos_settings_battery_usage), only on a laptop.
        self.usage_row = beta_row(Rij("grafiek", t("Batterijgebruik", "Battery usage"),
                                      t("Welke apps de batterij gebruiken", "Which apps use the battery"), klikbaar=True),
                                  "energie", "battery-usage")
        self.usage_row.geklikt.connect(lambda: self.venster.ga_naar("battery-usage"))
        self.batterij_kaart.voeg(self.usage_row)
        self.set_laptop(bu.has_battery())
        deps.hub().changed.connect(lambda: self.awake.zet_stil(deps.read_keep_awake()))
        # The quick menu, game mode, the charger. The times are other ones on the battery (U454).
        self.follow = Follow(self, self.read_all, self.toon, wake=Outside(signals=BATTERY + POWER_MODE))

    def set_laptop(self, laptop: bool) -> None:
        """The battery, what uses it and the lid only on a computer with a battery. A PC without one does not speak
        about a battery anywhere: not in the line at the top and not on the card 'Best power efficiency' (B-21). From the
        first moment, not only when everything on the page is read (B134)."""
        for w in (self.batterij_kaart, self.deksel_rij, self.usage_row):
            w.setVisible(laptop)
        if self.sub is not None:
            self.sub.setText(t(self.uitleg_nl, self.uitleg_en) if laptop else
                             t("Energiestand, scherm en slaapstand.", "Power mode, screen and sleep."))
        zuinig = self.profielen.get("power-saver")
        if zuinig is not None and hasattr(zuinig, "uitleg_label"):
            tekst = PROFIEL_TEKST["power-saver"][1] if laptop else t("Gebruikt minder stroom", "Uses less power")
            zuinig.uitleg_label.setText(tekst)
            zuinig.setAccessibleDescription(tekst)

    @staticmethod
    def read_all() -> tuple:
        return tegelijk(bi.batterij, bi.energieprofiel, bi.scherm_uit_na, bi.slaap_na, bi.aanuit_knop, bi.deksel,
                        bi.tijden_profiel, bi.batterij_tijd, bsp.read, bi.can_sleep, bi.keep_awake)

    def ververs(self) -> None:
        self.follow.now()

    def save_setting(self, work) -> None:
        self.follow.change(work, self.saved)

    def toon(self, uitkomst) -> None:
        if not uitkomst:
            return
        bat, profiel, scherm_uit, slaap, aanuit, deksel, *rest = uitkomst
        stand = rest[0] if rest else "AC"
        leeg, vol = rest[1] if len(rest) > 1 and rest[1] else (0, 0)   # (de oude vorm zonder tijd werkt nog)
        power = rest[2] if len(rest) > 2 else None
        can_sleep = rest[3] if len(rest) > 3 else True
        self.show_sleep(can_sleep)
        self.show_awake(rest[4] if len(rest) > 4 else None)
        if power is not None:
            self.power.show(bat, power)
        show_choice(self.aanuit_rij, self.aanuit, aanuit, action_text(aanuit))
        show_choice(self.deksel_rij, self.deksel, deksel, action_text(deksel))
        self.set_laptop(bat is not None)
        # Een laptop heeft aparte tijden aan de lader en op de accu; we veranderen alleen die van nu (U454).
        uitleg = ""
        if bat is not None:
            op_accu = stand == "Battery"   # zoals de tijden echt geschreven worden (U462)
            uitleg = t("Op de batterij", "On battery") if op_accu else t("Aan de lader", "Plugged in")
        show_choice(self.scherm_rij, self.scherm_uit, scherm_uit, time_text(scherm_uit), uitleg)
        # Ook slapen verschilt per stand: daar dezelfde zin (U483).
        show_choice(self.slaap_rij, self.slaap, slaap, time_text(slaap), uitleg)
        if bat is not None:
            staat = t("vol", "full") if bat.vol else t("wordt opgeladen", "charging") if bat.laadt else \
                t("aan de lader, laadt niet", "plugged in, not charging") if bat.aan_lader else t("op batterij", "on battery")
            staat = self.power.state_text(bat, power) or staat
            tijd = ""
            # Hoe lang nog: alleen als UPower een redelijke tijd weet (net na het in- of uitpluggen zegt hij 0).
            if not bat.laadt and not bat.vol and not bat.aan_lader and 60 <= leeg <= 48 * 3600:
                tijd = " · " + t("nog ongeveer {tijd}", "about {tijd} left").format(tijd=bi.duur_tekst(leeg))
            elif bat.laadt and 60 <= vol <= 24 * 3600:
                tijd = " · " + t("vol over ongeveer {tijd}", "full in about {tijd}").format(tijd=bi.duur_tekst(vol))
            self.batterij.zet_uitleg(f"{bat.procent}% · {staat}{tijd}")
        # No power profiles service on this PC: no Power mode section at all (not a 'not available' line).
        self.profiel_rij.setVisible(profiel is not None)
        self.profiel_kop.setVisible(profiel is not None)
        if profiel is None:
            log_hidden("Power > Power mode", "no power profiles service (power-profiles-daemon or tuned-ppd)")
        if profiel in self.profielen:
            self.profielen[profiel].setChecked(True)
        self.deps.update(power_mode=profiel, screen_off=scherm_uit, sleep=slaap if can_sleep else 0,
                         sleep_time=time_text(slaap))

    def show_sleep(self, can_sleep: bool) -> None:
        """Sleep, also as a choice for the power button and the lid, only on a PC that can."""
        self.slaap_rij.setVisible(can_sleep)
        for choices in (self.aanuit, self.deksel):
            choices.knoppen[bi.KNOP_SLAPEN].setVisible(can_sleep)
        if not can_sleep:
            log_hidden("Power > Sleep", "this PC cannot sleep (CanSuspend of logind)")

    def show_awake(self, on: bool | None) -> None:
        self.awake_row.setVisible(on is not None)
        if on is None:
            log_hidden("Power > Keep awake", "no user systemd, kde-inhibit or systemd-inhibit")
            return
        self.awake.zet_stil(on)

    def awake_saved(self, ok) -> None:
        self.saved(ok)
        if bi.VOORBEELD:
            deps.shared_changed()   # the preview has no file to watch

    def zet_profiel(self, profiel: str) -> None:
        # Daarna leest hij opnieuw: lukte het niet, dan staat de keuze weer op wat echt aan staat (U156).
        self.follow.change(lambda: bi.zet_energieprofiel(profiel), lambda ok: self.melding.toon(
            t("Energiestand: {mode}", "Power mode: {mode}").format(mode=PROFIEL_TEKST[profiel][0]) if ok else
            t("De energiestand kon niet worden gewijzigd.", "Couldn't change the power mode."),
            "goed" if ok else "fout"))


# ============================================================= uiterlijk ===

# Hoe groot een achtergrond op Uiterlijk staat: 16:9, zoals de achtergronden van BugOS zelf. Zo klein dat de drie
# naast elkaar passen op een laptop van 1280 x 800, ook bij 150 % (daar is 515 px vrij naast de zijbalk; drie
# plaatjes met hun rand zijn 498 px). Met 176 x 99 en de knop 'Eigen foto kiezen' ernaast was de rij minstens
# 800 px breed, met de knop al afgeknipt tot 194 van zijn 227 px: de pagina schoof opzij (8 px bij 100 %, 285 px
# bij 150 %) (D05).
PLAATJE = QSize(144, 81)
# Het plaatje zelf wordt groter gemaakt (en dan door Qt verkleind getekend): scherp op een scherm met 2x scherpte.
PLAATJE_BRON = QSize(320, 180)
# The theme pictures are not wider than this (as wide as the Light and Dark cards always were at 100 %).
THEMA_KAART_MAX = 264


class ThemaPlaatje(QPushButton):
    """A small picture of a theme (step 7): a window with a red bar on the desktop, in light, in dark, or both
    (automatic: split along the diagonal). Chosen: a red outline."""

    def __init__(self, soort: str, naam: str):
        super().__init__()
        self.soort = soort
        self.setObjectName("themaplaatje")
        bugos_ui.ring_around(self, 12)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(naam)
        self.setToolTip(platte_tip(naam))
        # 88 px: three side by side still fit on a window half the screen wide (640 px, B-02).
        self.setMinimumSize(px(88), px(80))
        self.setMaximumWidth(px(THEMA_KAART_MAX))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(px(172), px(102))

    @staticmethod
    def _scherm(p: QPainter, r: QRectF, kleuren: dict) -> None:
        # A hairline around the little screen, so it stands off the card in every theme (dark on true black too).
        p.setPen(QPen(QColor(bugos_ui.K["rand"]), 1))
        p.setBrush(QColor(kleuren["achter"]))
        p.drawRoundedRect(r, 8, 8)
        venster = QRectF(r.left() + r.width() * 0.17, r.top() + r.height() * 0.15, r.width() * 0.66,
                         r.height() * 0.7)
        p.setBrush(QColor(kleuren["vlak"]))
        p.setPen(QPen(QColor(kleuren["rand"]), 1))
        p.drawRoundedRect(venster, 4, 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(kleuren["accent"]))
        p.drawRoundedRect(QRectF(venster.left() + 10, venster.top() + 12, venster.width() * 0.36, 6), 3, 3)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        # Dark is shown the way it is now: with true black when that is on.
        licht, donker = bugos_ui.KLEUREN["licht"], bugos_ui.thema_kleuren(True, bugos_ui.ZWART_AAN)
        self._scherm(p, r, donker if self.soort == "donker" else licht)
        if self.isChecked() or (self.isEnabled() and self.underMouse()):
            p.setPen(QPen(QColor(bugos_ui.K["accent"] if self.isChecked() else bugos_ui.K["rand_sterk"]), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 11, 11)
        p.end()


def kaart_met_kop(titel: str, rechts: QWidget | None = None) -> Kaart:
    """A card with its title inside, and optionally something right of the title (a text link)."""
    kaart = Kaart(marge=18, ruimte=12)
    kop = QHBoxLayout()
    kop.addWidget(label(titel, "kop3", wrap=False), 1)
    if rechts is not None:
        kop.addWidget(rechts)
    kaart.lay.addLayout(kop)
    return kaart


class UiterlijkPagina(Schakelaars, Blad):
    sleutel, icoon = "uiterlijk", "palet"
    titel_nl, titel_en = "Uiterlijk", "Appearance"
    uitleg_nl = "Licht of donker, de achtergrond van je bureaublad, de taakbalk en Start."
    uitleg_en = "Light or dark, your desktop background, the taskbar and Start."
    zoekwoorden = ("uiterlijk licht donker thema kleur achtergrond bureaublad foto wallpaper taakbalk startmenu snelmenu "
                   "alle apps onlangs gebruikt all apps recently used "
                   "appearance light dark theme dark mode color colour background desktop wallpaper picture taskbar "
                   "start menu quick menu")
    kde = "kcm_colors"

    def bouw(self) -> None:
        # Theme (step 7): two pictures, the chosen one with a red outline.
        thema_kaart = kaart_met_kop(t("Thema", "Theme"))
        rij = QHBoxLayout()
        rij.setSpacing(14)
        groep = QButtonGroup(self)
        self.thema: dict[bool, ThemaPlaatje] = {}
        for soort, naam in (("licht", t("Licht", "Light")), ("donker", t("Donker", "Dark"))):
            kolom = QVBoxLayout()
            kolom.setSpacing(8)
            plaatje = ThemaPlaatje(soort, naam)
            kolom.addWidget(plaatje)
            kolom.addWidget(label(naam, "klein", wrap=False))
            rij.addLayout(kolom, 1)
            donker = soort == "donker"
            plaatje.clicked.connect(lambda _c=False, d=donker: self.zet_thema(d))
            groep.addButton(plaatje)
            self.thema[donker] = plaatje
        rij.addStretch(0)
        thema_kaart.lay.addLayout(rij)
        # True black for OLED screens (2026-12): pure black behind everything in dark. Only does something in dark;
        # in light the choice is kept for the next time you pick dark.
        self.zwart = schuifje(False, self.zet_zwart)
        self.zwart_rij = Rij("maan", t("Echt zwart (OLED)", "True black (OLED)"),
                             t("Zwarte vensters, menu's en taakbalk in de donkere stand. Voor OLED-schermen.",
                               "Black windows, menus and taskbar in dark mode. For OLED screens."),
                             self.zwart)
        thema_kaart.lay.addWidget(self.zwart_rij)
        self.lay.addWidget(thema_kaart)
        # Only in dark: in light the row is disabled and says so (bugos_settings_dependencies).
        self.deps = deps.Notes(self)
        self.deps.attach("appearance-theme-contrast", layout=thema_kaart.lay, index=1,
                         blocks=list(self.thema.values()))
        self.deps.attach("appearance-true-black-dark", self.zwart_rij)
        self.deps.attach("appearance-true-black-contrast", self.zwart_rij)
        self.deps.refresh()
        # Background: the pictures, a dashed '+' tile for your own photo, and the same as a red text link.
        self.eigen = Knop(t("Foto kiezen…", "Choose a photo…"), "stil", "lijn:foto")
        self.eigen.clicked.connect(lambda _c=False: self.kies_foto())
        achter_kaart = kaart_met_kop(t("Achtergrond", "Background"), self.eigen)
        # In a Doorloop: when they do not fit next to each other (150 % with big text, or a narrow window), a picture
        # goes to the next line instead of the whole page scrolling sideways (D05). (self.plaatjes: the test checks.)
        self.plaatjes = Doorloop(12)
        self.backgrounds = QButtonGroup(self)
        for naam, pad in bi.bugos_achtergronden():
            k = QPushButton()
            k.setObjectName("plaatje")
            k.setProperty("background", pad)
            bugos_ui.ring_around(k, 12)
            k.setCheckable(True)
            k.setCursor(Qt.CursorShape.PointingHandCursor)
            k.setToolTip(platte_tip(naam))
            k.setAccessibleName(naam)   # een schermlezer hoort welke achtergrond het is
            # Het pakket (licht en donker): laat zijn eigen voorbeeldplaatje zien.
            beeld = QPixmap(str(Path(pad) / "contents" / "screenshot.jpg") if Path(pad).is_dir() else pad)
            if not beeld.isNull():
                k.setIcon(beeld.scaled(PLAATJE_BRON, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                       Qt.TransformationMode.SmoothTransformation))
                k.setIconSize(PLAATJE)
            k.clicked.connect(lambda _c=False, p=pad: self.zet_achtergrond(p))
            self.backgrounds.addButton(k)
            self.plaatjes.addWidget(k)
        self.plus = QPushButton("+")
        self.plus.setObjectName("plaatjeplus")
        bugos_ui.ring_around(self.plus, 10)
        self.plus.setCursor(Qt.CursorShape.PointingHandCursor)
        self.plus.setToolTip(platte_tip(self.eigen.text()))
        self.plus.setAccessibleName(self.eigen.text())
        self.plus.setFixedSize(PLAATJE.width() + 10, PLAATJE.height() + 10)   # as big as a picture with its edge
        self.plus.clicked.connect(lambda _c=False: self.kies_foto())
        self.plaatjes.addWidget(self.plus)
        achter_kaart.lay.addLayout(self.plaatjes)
        self.lay.addWidget(achter_kaart)
        # Rows: the taskbar (a page of its own), and the new desktop.
        g = Groep()
        g.lay.setContentsMargins(4, 4, 4, 4)
        self.taakbalk_rij = Rij("", t("Taakbalk", "Taskbar"),
                                samenvatting({**VOORBEELD_STAND, **bi.taakbalkstijl()}),
                                klikbaar=True)
        self.taakbalk_rij.icoon.hide()
        self.taakbalk_rij.geklikt.connect(lambda: self.venster.ga_naar("taakbalk"))
        g.voeg(self.taakbalk_rij)
        # Fase 4 (docs/STANDALONE.md): het nieuwe BugOS-bureaublad is de standaard; uit = het klassieke (Plasma). Werkt
        # bij de volgende keer inloggen (bugos-schil). Op het inlogscherm staat ook altijd 'BugOS klassiek'.
        if bugos_ui.bestaat("bugos-schil") or bi.VOORBEELD:
            rij_b = Rij("", t("Het nieuwe BugOS-bureaublad", "The new BugOS desktop"),
                        t("Uit: het klassieke bureaublad (Plasma). Werkt na opnieuw inloggen.",
                          "Off: the classic desktop (Plasma). Takes effect after signing in again."),
                        self.schakel("bugos-schil", "bureaublad"))
            rij_b.icoon.hide()
            g.voeg(rij_b)
        self.lay.addWidget(g)

    def ververs(self) -> None:
        op_achtergrond(self, bi.donker, lambda d: self.thema[bool(d)].setChecked(True))
        op_achtergrond(self, bi.zwart, lambda z: self.zwart.zet_stil(bool(z)))
        op_achtergrond(self, taakbalk_stand, lambda stand: self.taakbalk_rij.zet_uitleg(samenvatting(stand or {})))
        op_achtergrond(self, bi.background_in_use, self.mark_background)
        self.ververs_schakels()

    def mark_background(self, now: str | None) -> None:
        """Mark the picture that is your background: none of them with a photo of your own."""
        self.backgrounds.setExclusive(False)   # else one always stays marked
        for button in self.backgrounds.buttons():
            button.setChecked(button.property("background") == now)
        self.backgrounds.setExclusive(True)

    def thema_veranderd(self) -> None:
        # Ergens anders omgezet (snelmenu, Welkom): de gekozen kaart zegt meteen wat er echt aan staat (A-03).
        # (Nog niet gebouwd, dan doet ververs() het later.)
        if getattr(self, "thema", None):
            self.thema[bugos_ui.DONKER].setChecked(True)
        if getattr(self, "deps", None) is not None:
            self.deps.refresh()

    def zet_thema(self, donker: bool) -> None:
        def klaar(ok) -> None:
            if ok:
                # Instellingen zelf kleurt meteen mee (A-03, B-10), net als de andere BugOS-apps en (via
                # bugos-theme) de KDE-programma's die open zijn. Dus geen 'opnieuw openen' meer nodig.
                bugos_ui.zet_thema(donker)
                self.deps.refresh()
                self.melding.toon(t("Klaar.", "Done."), "goed")
            else:   # niet 'Klaar' zeggen als het niet lukte; de knoppen weer zoals het echt is (U336)
                self.melding.toon(t("Dat lukte niet. Probeer het nog eens.", "That did not work. Try again."), "fout")
                self.ververs()
        in_order(self, lambda: bi.zet_donker(donker), klaar)

    def zet_zwart(self, aan: bool) -> None:
        def klaar(ok) -> None:
            if ok:
                if bugos_ui.DONKER:   # Settings itself follows right away, like the other BugOS apps
                    bugos_ui.zet_thema(True, zwart=aan)
                self.melding.toon(t("Klaar.", "Done.") if bugos_ui.DONKER else
                                  t("Klaar. Dit zie je in de donkere stand.", "Done. This shows in dark mode."),
                                  "goed")
            else:
                self.melding.toon(t("Dat lukte niet. Probeer het nog eens.", "That did not work. Try again."), "fout")
                self.ververs()
        in_order(self, lambda: bi.zet_zwart(aan), klaar)

    def zet_achtergrond(self, pad: str) -> None:
        def done(answer: tuple[bool, str] | None) -> None:
            ok, now = answer or (False, None)
            self.mark_background(now)
            self.melding.toon(t("Je achtergrond is veranderd.", "Your background has changed.") if ok else
                              t("Deze afbeelding kan niet als achtergrond worden ingesteld.",
                                "This picture can't be set as your background."), "goed" if ok else "fout")
        in_order(self, lambda: (bi.zet_achtergrond(pad), bi.background_in_use()), done)

    def kies_foto(self) -> None:
        # De echte map Afbeeldingen (ook als je later een andere taal koos) (U114).
        from bugos_files_plekken import xdg_map
        map_ = xdg_map("PICTURES", "Pictures")
        pad = kiezer.kies_bestand(self, t("Kies een foto", "Choose a photo"),
                                  str(map_ if map_.exists() else Path.home()),
                                  t("Foto's (*.jpg *.jpeg *.png *.webp)", "Photos (*.jpg *.jpeg *.png *.webp)"))
        if pad:
            self.zet_achtergrond(pad)
