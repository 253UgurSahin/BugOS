"""BugOS: een bestand of map kiezen, in de stijl van Bestanden (bugos-files).

Jip-en-Janneke: vraagt een app "welk bestand?" of "waar opslaan?", dan krijg je dit venster: links je vaste plekken
(Thuis, Documenten, Downloads, ...) en je USB-sticks, rechts dezelfde tegels als in Bestanden (of een compacte lijst
als er weinig ruimte is), bovenin het pad, en onderin de naam en de soort bestand. Geen KDE-venster meer.

Twee manieren om het te gebruiken:
  - BugOS-apps roepen het rechtstreeks aan, in hun eigen proces (echt modaal, boven hun eigen venster):
        import bugos_kiezer as kiezer
        pad = kiezer.kies_bestand(self, t("Kies een foto", "Choose a photo"), map_, t("Foto's (*.jpg *.png)", ...))
        if pad:
            ...
  - andere apps (Firefox, LibreOffice, ... als Flatpak) komen via xdg-desktop-portal: zie bugos_kiezer_portal.py.

De argumenten staan in dezelfde volgorde als bij de bestandsdialoog van Qt (ouder, titel, map, filters), en wat
terugkomt is hetzelfde als het eerste deel van wat Qt teruggaf: het pad als tekst, of '' bij Annuleren (een lijst,
leeg bij Annuleren, bij kies_bestanden). Alleen het gekozen filter komt niet meer terug: geen enkele app gebruikte het.
Zo bleven de oude aanroepen bijna gelijk ('pad, _ = ...' werd 'pad = ...').

De losse onderdelen (filters, onthouden, de compacte lijst) staan in bugos_kiezer_onderdelen.py; ze zijn hier ook te
gebruiken (kiezer.Filter, kiezer.filters_uit_qt, ...).
"""

from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path

from bugos_ui import (Knop, Melding, Zijbalk, button_text, label, lijn_icoon, name_clear_button, platte_tip, px, ronde_knop,
                      schermmaat, t, vraag_ja, vraag_tekst, zet_label_icoon)
from bugos_shell import als_dialoog, qt_len
from bugos_drives import NoAnswer, Schijf, openen_stappen, schijven
from bugos_base import is_damaged
from bugos_files_acties import JobRecord, Klus, UndoJob, vrije_naam
from bugos_files_links import folder_filter, folder_look, item_kind, nowhere_text, row_kind, target_of, why_nowhere
from bugos_files_names import RepairsNames, can_repair, damaged_text, repair_text, undone_text
from bugos_files_navigeren import kruimel_delen, vul_kruimels
from bugos_files_onderdelen import DriveWatch, Zoekbalk, stijl
from bugos_files_plekken import PAD_ROL, bijzondere_mappen, plekken, schijf_van, thuis, vastgezet, zit_in
from bugos_files_rows import Folders, WaitsForDrives, waiting_text
from bugos_files_silent import allowed, is_file, is_folder, is_there, real
from bugos_files_tegels import TegelTekenaar, Voorbeelden
from bugos_kiezer_onderdelen import (  # noqa: F401  (ook hier te halen: apps en de portal gebruiken bugos_kiezer)
    GLOB, MIME, Filter, Keuze, Keuzelijst, KiesSorteerder, Opdracht, RijTekenaar, Uitkomst, begin_map, begin_wish, ezelsbrug,
    filters_uit_qt, has_ending, krimp, laatste_map, lees_config, met_extensie, mime_past, naam_fout, naar_uri,
    onthoud_map, past, split_ending, standaard_knop, standaard_titel, vrije_naam_bij, weergave, zet_weergave,
)
from bugos_settings_onderdelen import Doorloop
from bugos_speler import Reader
from PySide6.QtCore import QEvent, QItemSelectionModel, QProcess, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QDialog, QFileSystemModel, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListView, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

# Voorbeeldjes (Voorbeelden) die nog bezig waren toen hun venster dichtging. We houden ze even vast: anders wacht
# het opruimen van hun draadjes (QThreadPool) tot een traag voorbeeldje (een grote pdf) klaar is, en dan hangt het
# venster van de app (of de portal, met alle andere vensters) even. Zie _laat_voorbeelden_los.
_OUDE_VOORBEELDEN: list[Voorbeelden] = []


def _laat_voorbeelden_los(v: Voorbeelden) -> None:
    v.pool.clear()   # wat nog moest beginnen, hoeft niet meer
    v.away.clear()
    _OUDE_VOORBEELDEN[:] = [o for o in _OUDE_VOORBEELDEN if o.pool.activeThreadCount() > 0]
    if v.pool.activeThreadCount() > 0:
        _OUDE_VOORBEELDEN.append(v)


def kiezer_stijl() -> str:
    """Het stijlblad van Bestanden (het pad, de kruimels, de tegels), plus het lege vlak van de kiezer."""
    return stijl() + "\nQWidget#leeg_vlak { background: transparent; }\n"


# ================================================================ het venster ===

class KiesVenster(RepairsNames, WaitsForDrives, QDialog):
    """Het venster zelf. BugOS-apps: exec() (zie kies_bestand). De portal: show() en het signaal 'klaar', zodat
    meer apps tegelijk een venster kunnen hebben en 'Close' van de portal altijd binnenkomt.

    All those apps wait with the window when it waits for a drive, so it asks a drive that can be silent nothing itself (B680): is_folder
    and the others of bugos_files_silent do that, and not_answering says it when no answer comes."""

    klaar = Signal(object)   # Uitkomst, of None bij Annuleren / sluiten

    def __init__(self, ouder: QWidget | None, o: Opdracht):
        super().__init__(ouder)
        if ouder is not None:
            # Inside an app (kies(), shown with exec()): modal to its window, so KWin keeps its bar for it even when
            # the app draws its own (own-title-bar). The file-chooser portal shows it without a parent, as its own
            # window.
            self.setWindowModality(Qt.WindowModality.WindowModal)
        als_dialoog(self)    # een dialoog: in de titelbalk alleen het kruisje (C-07) ...
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)   # ... maar groot maken mag (grote mappen)
        self.setObjectName("venster")
        self.o = o
        self.uitkomst: Uitkomst | None = None
        self.afgebroken = False          # de portal zei 'Close' (de app wil niet meer), zie breek_af
        self.huidig = thuis()
        self.terug_lijst: list[Path] = []
        self.vooruit_lijst: list[Path] = []
        self.lijst_schijven: list[Schijf] = []
        self.bezig: set[str] = set()     # schijven die we nu openzetten
        self._zijbalk_sleutels: list[str] | None = None
        self._klik = (None, 0.0)
        self._laatste_muis = 0.0
        self._pad_breedte = -1
        self._geladen = False            # is de inhoud van de open map er al (QFileSystemModel leest op de achtergrond)
        self._selectie_tekst = ""        # wat het aanklikken van tegels in het naamveld zette (zie keuze_veranderd)
        self._bestandsnaam = o.naam      # opslaan: de laatste echte naam in het veld (terug na het typen van een plek)
        self._weergave_nu = ""           # 'tegels' of 'lijst': wat er nu staat
        self._voorkeur = weergave()      # wat je zelf koos (of ''); één keer lezen, niet bij elke nieuwe maat
        self._dicht = False              # na done(): seinen van het model of de keuze doen dan niets meer
        self.klus: Klus | None = None    # Repair names, and Undo of that (bugos_files_names)
        self.reader = Reader(self)       # for not_answering (bugos_files_rows)
        titel = o.titel or standaard_titel(o.soort)
        if o.app_naam:
            # Via de portal: de app staat ook in de titel ('Opslaan als – LibreOffice Writer'). Dit venster staat los
            # in de taakbalk; zo zie je daar bij welke app het hoort, ook als de regel 'Gevraagd door' (op een klein
            # scherm) weg is.
            titel = f"{titel} – {o.app_naam}"
        self.setWindowTitle(titel)
        self.setStyleSheet(kiezer_stijl())
        # Ruim op een groot scherm, nooit groter dan wat er vrij is: 1280 x 800 bij 150 % laat 853 x 445 over (U133).
        maat, minimum = schermmaat((px(980), px(640)), (px(560), px(380)))
        self.resize(*maat)
        self.setMinimumSize(*minimum)
        self._bouw()
        self.apparaten = DriveWatch(self, lambda: schijven(), self.vul_zijbalk)   # (the tests replace schijven)
        self.vul_zijbalk()
        self.laad_klok = QTimer(self)    # zie ga_naar: een lege map pas na even 'leeg' noemen
        self.laad_klok.setSingleShot(True)
        self.laad_klok.setInterval(350)
        self.laad_klok.timeout.connect(self._na_laden)
        if self._filters:
            self._kies_filter(o.filter_nu)
        start = begin_map(o)
        self._place = begin_wish(o) or start   # where o.naam is
        self.ga_naar(start, geschiedenis=False)
        self.zet_weergave(self._voorkeur or "tegels", bewaar=False)   # bij het tonen kijkt kies_weergave nog eens
        if o.soort == "bewaar":
            self.naam.setText(o.naam)
            # Alleen de naam kiezen, niet '.odt': dan typ je meteen een nieuwe naam en blijft de soort (zoals Windows).
            self.naam.setSelection(0, qt_len(split_ending(o.naam)[0]))
            self.naam.setFocus()
        else:
            self.lijst.setFocus()       # een letter typen springt naar een bestand (QListView.keyboardSearch)
        if self._place != start:
            self.ga_naar(self._place, geschiedenis=False)   # (or it says that the drive does not answer, and goes there when it wakes up)

    # ------------------------------------------------------------ opbouw
    def _bouw(self) -> None:
        hoofd = QHBoxLayout(self)
        hoofd.setContentsMargins(0, 0, 0, 0)
        hoofd.setSpacing(0)
        # Links: dezelfde zijbalk als in Bestanden (QWidget#zijkant en QListWidget#zijbalk uit het stijlblad van de
        # app), alleen smaller: in een dialoog op 150 % moet rechts genoeg overblijven voor de tegels.
        self.zij = QWidget()
        self.zij.setObjectName("zijkant")
        self.zij.setFixedWidth(px(200))      # zie resizeEvent: smaller als het venster smal is (150 % met grote letters)
        zl = QVBoxLayout(self.zij)
        zl.setContentsMargins(10, 14, 10, 10)
        self.zijbalk = Zijbalk()
        # Op een klein scherm (150 % met grote letters) passen niet alle plekken onder elkaar: dan een schuifbalk, zodat
        # Downloads en je USB-stick altijd te bereiken zijn (de zijbalk van Bestanden heeft er nooit een nodig).
        self.zijbalk.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.zijbalk.setAccessibleName(t("Plekken", "Places"))
        self.zijbalk.itemClicked.connect(self.zijbalk_klik)
        # Ook met Enter. KDE's 'enkele klik opent' geeft bij een klik óók itemActivated: dan maar één keer (U511).
        self.zijbalk.itemActivated.connect(lambda it: None if self._net_geklikt(it) else self.zijbalk_klik(it))
        zl.addWidget(self.zijbalk, 1)
        hoofd.addWidget(self.zij)

        rechts = QVBoxLayout()
        rechts.setContentsMargins(18, 14, 18, 14)
        rechts.setSpacing(10)
        self.rechts_lay = rechts
        balk = QHBoxLayout()
        balk.setSpacing(6)
        self.terug_knop = ronde_knop("links", t("Terug", "Back"), klein=True)
        self.vooruit_knop = ronde_knop("rechts", t("Vooruit", "Forward"), klein=True)
        self.omhoog_knop = ronde_knop("boven", t("Naar de map erboven", "Up one folder"), klein=True)
        self.terug_knop.clicked.connect(self.terug)
        self.vooruit_knop.clicked.connect(self.vooruit)
        self.omhoog_knop.clicked.connect(self.omhoog)
        for k in (self.terug_knop, self.vooruit_knop, self.omhoog_knop):
            balk.addWidget(k)
        # Het pad (kruimels): precies het pad van Bestanden (bugos_files_onderdelen.vul_kruimels), in hetzelfde vak.
        self.pad_vak = QFrame()
        self.pad_vak.setObjectName("pad")
        self.pad_vak.setFixedHeight(px(40))
        # De balk krijgt wat er over is (niet wat het pad zou willen): bouw_pad maakt het pad daarin passend (U272).
        self.pad_vak.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.pad_vak.setMinimumWidth(px(110))
        self.pad_vak.installEventFilter(self)   # andere breedte: het pad opnieuw passend maken
        self.pad_lay = QHBoxLayout(self.pad_vak)
        self.pad_lay.setContentsMargins(8, 0, 8, 0)
        self.pad_lay.setSpacing(0)
        balk.addWidget(self.pad_vak, 1)
        self.zoek = Zoekbalk(t("Zoek in deze map", "Search this folder"))
        self.zoek.setMinimumWidth(px(110))
        self.zoek.setMaximumWidth(px(200))
        self.zoek.textChanged.connect(self.zoeken)
        self.zoek.returnPressed.connect(self.naar_lijst)
        balk.addWidget(self.zoek)
        # Tegels of de compacte lijst. Het venster kiest zelf (de lijst als er geen anderhalve rij tegels past), en
        # wat je hier kiest, onthoudt BugOS voor de volgende keer (kiezer.json).
        self.weergave_knop = ronde_knop("lijst", t("Als lijst tonen", "Show as a list"), klein=True)
        self.weergave_knop.clicked.connect(self.wissel_weergave)
        balk.addWidget(self.weergave_knop)
        rechts.addLayout(balk)
        if self.o.app_naam:
            # Wie vraagt dit? Belangrijk voor vertrouwen: een app uit de Winkel krijgt alleen wat je hier kiest.
            self.wie = label(t("Gevraagd door {app}", "Requested by {app}").format(app=self.o.app_naam), "klein")
            rechts.addWidget(self.wie)
        self.melding = Melding()
        rechts.addWidget(self.melding)
        rechts.addWidget(self.make_damaged_line())
        self.damaged.changed.connect(self.ververs_leeg)

        # De tegels: dezelfde tekenaar, voorbeeldjes en volgorde als Bestanden. Plus de compacte lijst (RijTekenaar).
        self.folders = Folders(QFileSystemModel(self), self)
        self.folders.qt.setReadOnly(True)
        self.verborgen = False
        self.folders.setFilter(folder_filter(self.verborgen, self.o.only_folders))
        self.sorteer = KiesSorteerder(self.o.only_folders)
        self.sorteer.setSourceModel(self.model)
        self.folders.switched.connect(lambda: self.sorteer.setSourceModel(self.model))
        self.sorteer.setDynamicSortFilter(True)
        self.sorteer.sort(0)
        self.voorbeelden = Voorbeelden()
        bijzonder = bijzondere_mappen()
        self.tegel_tekenaar = TegelTekenaar(self.voorbeelden, bijzonder)
        self.rij_tekenaar = RijTekenaar(self.voorbeelden, bijzonder, self.info_van)
        self.lijst = QListView()
        self.lijst.setObjectName("tegels")
        self.lijst.setAccessibleName(t("Bestanden en mappen", "Files and folders"))
        self.lijst.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.lijst.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.lijst.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)   # nooit opzij schuiven
        self.lijst.setMouseTracking(True)
        self.lijst.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if self.o.meer
                                    else QAbstractItemView.SelectionMode.SingleSelection)
        self.lijst.setModel(self.sorteer)
        self.lijst.activated.connect(self.geactiveerd)            # dubbelklik of Enter
        self.lijst.pressed.connect(self._muis_gedrukt)
        self.lijst.selectionModel().selectionChanged.connect(lambda *_: self.keuze_veranderd())
        self.voorbeelden.bijgewerkt.connect(self.lijst.viewport().update)
        self.folders.directoryLoaded.connect(self._map_geladen, Qt.ConnectionType.QueuedConnection)   # (it can come before ga_naar is done)
        self.folders.slow.connect(self.ververs_leeg)
        for sein in (self.sorteer.rowsInserted, self.sorteer.rowsRemoved, self.sorteer.layoutChanged,
                     self.sorteer.modelReset):
            sein.connect(lambda *_: self.ververs_leeg())
        # Niets te zien (een lege map, of niets van deze soort): een korte uitleg in plaats van een leeg vlak.
        self.leeg_vlak = QWidget()
        self.leeg_vlak.setObjectName("leeg_vlak")
        ll = QVBoxLayout(self.leeg_vlak)
        ll.addStretch(1)
        self.leeg_beeld = QLabel()
        self.leeg_beeld.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.leeg_kop = label("", "kop3")
        self.leeg_kop.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.leeg_sub = label("", "sub")
        self.leeg_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for w in (self.leeg_beeld, self.leeg_kop, self.leeg_sub):
            ll.addWidget(w)
        ll.addSpacing(px(8))
        self.leeg_herstel = Knop("", "rand", "lijn:potlood")
        self.leeg_herstel.clicked.connect(self.repair_names)
        ll.addWidget(self.leeg_herstel, 0, Qt.AlignmentFlag.AlignHCenter)
        ll.addStretch(2)
        self.stapel = QStackedWidget()
        self.stapel.addWidget(self.lijst)
        self.stapel.addWidget(self.leeg_vlak)
        rechts.addWidget(self.stapel, 1)

        # Onderin: de naam (en de soort bestand ernaast, zoals in Windows), de extra keuzes van de app, en de knoppen.
        self.naam = QLineEdit()
        self.naam.setAccessibleName(t("Bestandsnaam", "File name"))
        self.naam.setMinimumHeight(px(36))
        self.naam.setClearButtonEnabled(True)
        name_clear_button(self.naam)
        self.naam.returnPressed.connect(self.enter_in_naam)
        self.naam.textEdited.connect(self._naam_getypt)
        if self.o.only_folders:
            woord = t("Map", "Folder")
            self.naam.setPlaceholderText(t("Kies een map, of typ een plek", "Choose a folder, or type a location"))
        elif self.o.soort == "bewaar":
            woord = t("Naam", "Name")
            self.naam.setPlaceholderText(t("Naam van het bestand", "File name"))
        else:
            woord = t("Naam", "Name")
            self.naam.setPlaceholderText(t("Kies een bestand, of typ een naam of plek",
                                           "Choose a file, or type a name or location"))
        self.naam.setAccessibleName(woord)
        self.naam_rij = QWidget()
        nr = QHBoxLayout(self.naam_rij)
        nr.setContentsMargins(0, 0, 0, 0)
        nr.setSpacing(8)
        self.naam_label = label(woord, "sub", wrap=False)
        self.naam_label.setBuddy(self.naam)
        nr.addWidget(self.naam_label)
        nr.addWidget(self.naam, 1)
        # 'Soort bestand' naast de naam, zoals in Windows. Hij mag krimpen (de hele naam staat in de lijst zelf).
        self.soort = Keuzelijst()
        self.soort.setAccessibleName(t("Soort bestand", "File type"))
        self.soort.setToolTip(t("Soort bestand", "File type"))
        self.soort.setMinimumHeight(px(36))
        self.soort.setMaximumWidth(px(280))
        nr.addWidget(self.soort)
        rechts.addWidget(self.naam_rij)
        if self.o.soort == "bewaar_meer" and self.o.namen:
            rij = ", ".join(self.o.namen[:4]) + (" …" if len(self.o.namen) > 4 else "")
            rechts.addWidget(label(t("Komt in de gekozen map: {namen}", "Goes into the chosen folder: {namen}").format(
                namen=rij), "klein"))

        # De filters: wat de app gaf. Alleen 'current_filter' (zonder lijst) telt ook: dan is dat het enige.
        self._filters: list[Filter] = list(self.o.filters) or ([self.o.filter_nu] if self.o.filter_nu else [])
        for f in self._filters:
            self.soort.addItem(f.naam)
        self.soort.setVisible(bool(self._filters) and self.o.soort in ("open", "bewaar"))
        self.soort.currentIndexChanged.connect(lambda _i: self.filter_gekozen())

        # De extra keuzes van de app (Codering, Alleen lezen) op een eigen regel die doorloopt naar de volgende als
        # ze niet naast elkaar passen (Doorloop): ze zijn er zelden, maar dan soms lang.
        self.keuze_vakken: list[tuple[Keuze, QWidget]] = []
        if self.o.keuzes:
            keuze_w = QWidget()
            keuze_lay = Doorloop(ruimte=8)
            keuze_lay.setContentsMargins(0, 0, 0, 0)
            keuze_w.setLayout(keuze_lay)
            for k in self.o.keuzes:
                if not k.opties:                       # een vinkje
                    w = QCheckBox(button_text(k.tekst))
                    w.setChecked(k.gekozen == "true")
                    keuze_lay.addWidget(w)
                else:
                    w = Keuzelijst()
                    w.setMaximumWidth(px(280))
                    w.setAccessibleName(k.tekst)
                    w.setToolTip(platte_tip(k.tekst))
                    for sleutel, tekst in k.opties:
                        w.addItem(tekst, sleutel)
                    w.setCurrentIndex(max(0, w.findData(k.gekozen)))
                    paar = QWidget()
                    pl = QHBoxLayout(paar)
                    pl.setContentsMargins(0, 0, 0, 0)
                    pl.setSpacing(8)
                    pl.addWidget(label(k.tekst, "sub", wrap=False))
                    pl.addWidget(w)
                    keuze_lay.addWidget(paar)
                self.keuze_vakken.append((k, w))
            rechts.addWidget(keuze_w)

        knoppen = QHBoxLayout()
        knoppen.setSpacing(8)
        self.nieuw_knop = None
        if self.o.soort in ("bewaar", "map", "bewaar_meer"):
            # Een nieuwe map, net als in de opslaan-vensters van Windows: meteen erin, dan sla je daar op.
            self.nieuw_knop = Knop(t("Nieuwe map", "New folder"), "gewoon", "lijn:map-plus")
            self.nieuw_knop.setProperty("volle_tekst", self.nieuw_knop.text())
            self.nieuw_knop.setAccessibleName(self.nieuw_knop.text())
            self.nieuw_knop.setToolTip(platte_tip(self.nieuw_knop.text()))
            self.nieuw_knop.clicked.connect(self.nieuwe_map)
            knoppen.addWidget(self.nieuw_knop)
        knoppen.addStretch(1)
        self.nee = Knop(t("Annuleren", "Cancel"), "stil")
        self.nee.clicked.connect(self.reject)
        self.ja = Knop(ezelsbrug(self.o.knop) if self.o.knop else standaard_knop(self.o.soort), "hoofd")
        # Geen 'standaardknop' voor Enter: Enter in het naamveld doet zelf iets (enter_in_naam), en anders deed Enter
        # het twee keer (eerst het veld, dan de standaardknop van de dialoog; zie keyPressEvent). Met Tab op een knop
        # doet Enter die knop, zoals overal.
        self.ja.clicked.connect(self.kies)
        knoppen.addWidget(self.nee)
        knoppen.addWidget(self.ja)
        rechts.addLayout(knoppen)
        hoofd.addLayout(rechts, 1)

        # Sneltoetsen, net als in Bestanden en in Windows. (Backspace in een tekstveld haalt gewoon een letter weg: een
        # tekstveld gaat voor sneltoetsen die het zelf gebruikt.)
        for toets, actie in ((QKeySequence("Alt+Left"), self.terug), (QKeySequence("Backspace"), self.terug),
                             (QKeySequence("Alt+Right"), self.vooruit), (QKeySequence("Alt+Up"), self.omhoog),
                             (QKeySequence(QKeySequence.StandardKey.Refresh), self.ververs),
                             (QKeySequence("Ctrl+H"), self.wissel_verborgen),
                             (QKeySequence("Ctrl+L"), self.typ_plek),
                             (QKeySequence(QKeySequence.StandardKey.Find), self.zoek.setFocus)):
            QShortcut(toets, self).activated.connect(lambda f=actie: f())

    def thema_veranderd(self) -> None:
        # Licht/donker wisselt terwijl het venster open is (bugos_ui.zet_thema): ons eigen stijlblad opnieuw. De tegels
        # en regels tekenen zichzelf met K, die volgen vanzelf; het plaatje van het lege vlak tekenen we opnieuw.
        self.setStyleSheet(kiezer_stijl())
        self.ververs_leeg()

    # ------------------------------------------------------------ zijbalk
    def vul_zijbalk(self, drives: list[Schijf] | None = None) -> None:
        """De vaste plekken, en onder 'Schijven' je USB-sticks en andere schijven. Zonder 'Deze computer' en de
        prullenbak (daar kies je geen bestand uit), en zonder lege nieuwe schijven (inrichten hoort in Bestanden).

        drives: what DriveWatch read in the background; without it they are read now."""
        if self.folders.not_for_qt(str(self.huidig)):
            self.ga_naar(self.huidig, geschiedenis=False)
        if drives is None:
            self.apparaten.skip()
            drives = schijven()
        lijst = self.lijst_schijven if isinstance(drives, NoAnswer) else [x for x in drives if not x.nieuw]
        vast = vastgezet()   # Quick access from Files (pinned folders)
        sleutels = [f"plek:{p[0]}:{p[1]}" for p in plekken()] + [f"vast:{p}" for p in vast] + \
            [f"{x.apparaat}|{x.naam}|{x.wortel}|{x.op_slot}" for x in lijst]
        if sleutels == self._zijbalk_sleutels:
            return
        weg = schijf_van(self.huidig, self.lijst_schijven)
        self._zijbalk_sleutels, self.lijst_schijven = sleutels, lijst
        self.zijbalk.blockSignals(True)
        self.zijbalk.clear()
        for sleutel, naam, ic, _pad in plekken():
            self.zijbalk.voeg_toe(f"lijn:{ic}", naam, f"plek:{sleutel}")
        if vast:
            self.zijbalk.voeg_kop(t("Snelle toegang", "Quick access"))
            for pad in vast:
                self.zijbalk.voeg_toe("lijn:map", pad.name or str(pad), f"vast:{pad}").setToolTip(platte_tip(str(pad)))
        if lijst:
            self.zijbalk.voeg_kop(t("Schijven", "Drives"))
            for x in lijst:
                item = self.zijbalk.voeg_toe(f"lijn:{'slot' if x.op_slot else x.icoon}", x.naam, f"schijf:{x.apparaat}")
                item.setToolTip(platte_tip(x.naam))   # de zijbalk is smal: een lange naam ('USB-stick van B…') staat zo heel
        self.zijbalk.blockSignals(False)
        if weg and not any(x.wortel == weg.wortel for x in lijst):
            # De stick waar je in stond is eruit (of dicht): terug naar Thuis, en zeggen waarom.
            self.ga_naar(thuis(), geschiedenis=False)
            self.melding.toon(t("'{naam}' is eruit gehaald.", "'{naam}' was removed.").format(naam=weg.naam), "let_op")
        self.markeer_zijbalk()

    def markeer_zijbalk(self) -> None:
        """De plek waar je nu bent, oplichten in de zijbalk (de diepste die past: Documenten, niet Thuis)."""
        beste, lengte = "", -1
        for sleutel, _n, _i, pad in plekken():
            if (self.huidig == pad or zit_in(self.huidig, pad)) and len(str(pad)) > lengte:
                beste, lengte = f"plek:{sleutel}", len(str(pad))
        hier = schijf_van(self.huidig, self.lijst_schijven)
        if hier and len(hier.wortel) > lengte:
            beste, lengte = f"schijf:{hier.apparaat}", len(hier.wortel)
        for pad in vastgezet():
            if (self.huidig == pad or zit_in(self.huidig, pad)) and len(str(pad)) > lengte:
                beste, lengte = f"vast:{pad}", len(str(pad))
        self.zijbalk.blockSignals(True)
        self.zijbalk.clearSelection()
        if beste:
            self.zijbalk.kies(beste)
        self.zijbalk.blockSignals(False)

    def _net_geklikt(self, item) -> bool:
        return self._klik[0] == id(item) and time.monotonic() - self._klik[1] < 0.5

    def zijbalk_klik(self, item) -> None:
        self._klik = (id(item), time.monotonic())
        sleutel = item.data(Qt.ItemDataRole.UserRole) or ""
        if sleutel.startswith("plek:"):
            for s, _n, _i, pad in plekken():
                if f"plek:{s}" == sleutel:
                    try:
                        if not is_there(pad):   # een nieuw account heeft soms nog geen 'Video's'
                            pad.mkdir(parents=True, exist_ok=True)
                    except OSError:
                        pass
                    self.ga_naar(pad)
        elif sleutel.startswith("vast:"):
            self.ga_naar(Path(sleutel[5:]))
        elif sleutel.startswith("schijf:"):
            x = next((s for s in self.lijst_schijven if s.apparaat == sleutel[7:]), None)
            if x is not None:
                self.open_schijf(x)

    def open_schijf(self, x: Schijf) -> None:
        """Een stick die nog dicht is: eerst openzetten (udisksctl; op slot vraagt KDE het wachtwoord), dan erin."""
        if x.wortel:
            self.ga_naar(Path(x.wortel))
            return
        if x.apparaat in self.bezig:
            return
        opdracht = openen_stappen(x)
        if not shutil.which(opdracht[0]):
            self.melding.toon(t("'{naam}' kan hier niet open. Haal hem eruit en steek hem er opnieuw in.",
                                "'{naam}' cannot be opened here. Unplug it and plug it in again.").format(naam=x.naam),
                              "fout")
            return
        self.bezig.add(x.apparaat)
        proces = QProcess(self)
        self.melding.toon(t("'{naam}' openen…", "Opening '{naam}'…").format(naam=x.naam), seconden=0)
        gedaan = [False]   # Qt kan zowel 'fout' als 'klaar' melden (een programma dat vastloopt): één keer afhandelen

        def klaar(_code: int = 0, _status=None) -> None:
            if gedaan[0]:
                return
            gedaan[0] = True
            self.bezig.discard(x.apparaat)
            proces.deleteLater()
            self._zijbalk_sleutels = None
            self.vul_zijbalk()
            nu = next((s for s in self.lijst_schijven if s.apparaat == x.apparaat), None)
            if nu is not None and nu.wortel:
                self.melding.hide()
                self.ga_naar(Path(nu.wortel))
            elif x.op_slot:
                self.melding.toon(t("Openen lukte niet. Klopte het wachtwoord?",
                                    "Opening did not work. Was the password right?"), "fout")
            else:
                self.melding.toon(t("'{naam}' kon niet open. Haal hem eruit en steek hem er opnieuw in.",
                                    "'{naam}' could not be opened. Unplug it and plug it in again.").format(
                                        naam=x.naam), "fout")

        proces.finished.connect(klaar)
        proces.errorOccurred.connect(lambda _fout: klaar() if proces.state() == QProcess.ProcessState.NotRunning
                                     else None)
        proces.start(opdracht[0], opdracht[1:])

    # ------------------------------------------------------------ rondlopen
    def ga_naar(self, pad: Path, geschiedenis: bool = True) -> bool:
        """Naar een map. False (met een melding) als dat niet kan: hij is er niet, of je mag er niet in kijken, or its drive does not
        answer (then it goes there after all when that drive wakes up in time)."""
        pad = Path(pad)
        if self.not_answering([pad], lambda _late: self.ga_naar(pad)):
            return False
        if not is_folder(pad):
            self.melding.toon(t("De map '{naam}' is er niet (meer).", "The folder '{naam}' does not exist (any more).")
                              .format(naam=pad.name or pad), "fout")
            return False
        if not allowed(pad, os.R_OK | os.X_OK):
            # Bijvoorbeeld de thuismap van een ander account: niet 'deze map is leeg' laten zien (zoals Bestanden).
            self.melding.toon(t("In '{naam}' mag je niet kijken.", "You may not look in '{naam}'.").format(
                naam=pad.name or pad), "let_op")
            return False
        if is_damaged(str(pad)):   # Qt cannot show what is in there; the folder above it says that (like Files, B479)
            return self.ga_naar(next(p for p in pad.parents if not is_damaged(str(p))), geschiedenis)
        if geschiedenis and pad != self.huidig:
            self.terug_lijst.append(self.huidig)
            self.vooruit_lijst.clear()
        if pad != self.huidig:
            self.melding.hide()     # een melding hoort bij de map waar je was ('Kies eerst een bestand')
        self.huidig = pad
        self.zoek.blockSignals(True)
        self.zoek.clear()
        self.zoek.blockSignals(False)
        self.sorteer.zet_zoek("")
        self.sorteer.wortel = str(pad)
        self._geladen = False
        self.lijst.selectionModel().clear()
        bron = self.folders.open(str(pad))
        self.lijst.setRootIndex(self.sorteer.mapFromSource(bron))
        self.lijst.scrollToTop()
        self.voorbeelden.vergeet()
        self.stapel.setCurrentWidget(self.lijst)
        self.laad_klok.start()
        self.bouw_pad()
        self.markeer_zijbalk()
        self.terug_knop.setEnabled(bool(self.terug_lijst))
        self.vooruit_knop.setEnabled(bool(self.vooruit_lijst))
        self.omhoog_knop.setEnabled(pad.parent != pad)
        self.look_names()
        self.ververs_leeg()
        return True

    def plek_nu(self) -> tuple:
        """What you see and did. (While we wait for a drive: as long as this stays the same, you did not go on with something else.)"""
        return self.huidig, self.naam.text(), self.gekozen()

    def terug(self) -> None:
        if self.terug_lijst:
            vorige = self.terug_lijst.pop()
            self.vooruit_lijst.append(self.huidig)
            if not self.ga_naar(vorige, geschiedenis=False):
                self.vooruit_lijst.pop()

    def vooruit(self) -> None:
        if self.vooruit_lijst:
            volgende = self.vooruit_lijst.pop()
            self.terug_lijst.append(self.huidig)
            if not self.ga_naar(volgende, geschiedenis=False):
                self.terug_lijst.pop()

    def omhoog(self) -> None:
        if self.huidig.parent != self.huidig:
            self.ga_naar(self.huidig.parent)

    def ververs(self) -> None:
        """F5: opnieuw kijken wat er in de map staat (en in de zijbalk)."""
        self.voorbeelden.vergeet()
        self.folders.read_again()
        self._zijbalk_sleutels = None
        self.vul_zijbalk()
        self.ga_naar(self.huidig, geschiedenis=False)

    def wissel_verborgen(self) -> None:
        """Ctrl+H: verborgen bestanden (die met een punt ervoor) laten zien of weer verbergen, zoals in Bestanden."""
        self.verborgen = not self.verborgen
        self.sorteer.verborgen = self.verborgen
        self.folders.setFilter(folder_filter(self.verborgen, self.o.only_folders))
        self.sorteer.invalidate()
        self.look_names()
        self.ververs_leeg()

    def typ_plek(self) -> None:
        """Ctrl+L: het naamveld met de map waar je bent, om een plek te typen (zoals de adresbalk van Verkenner)."""
        tekst = self.naam.text().strip()
        if self.o.soort == "bewaar" and tekst and "/" not in tekst and not tekst.startswith("~"):
            self._bestandsnaam = tekst
        self.naam.setText(str(self.huidig).rstrip("/") + "/")
        self.naam.setFocus()
        self.naam.end(False)

    def zoeken(self, tekst: str) -> None:
        self.sorteer.zet_zoek(tekst)
        self.ververs_leeg()

    def naar_lijst(self) -> None:
        """Enter in het zoekveld: naar wat er gevonden is (het eerste al gekozen), zodat Enter daarna het opent."""
        model, wortel = self.lijst.model(), self.lijst.rootIndex()
        if model is not None and model.rowCount(wortel):
            eerste = model.index(0, 0, wortel)
            self.lijst.setCurrentIndex(eerste)
            self.lijst.selectionModel().select(eerste, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.lijst.setFocus()

    def bouw_pad(self) -> None:
        """Het pad bovenin, zoals in Bestanden. Is de balk erg smal (150 % met grote letters), dan minder stukjes:
        eerst 'Thuis › … › map' (dat doet vul_kruimels zelf), anders '… › map', en anders alleen de map."""
        self._pad_breedte = self.pad_vak.width()
        hier = schijf_van(self.huidig, self.lijst_schijven)
        delen = kruimel_delen(self.huidig, hier)
        beschikbaar = self.pad_vak.width()
        pogingen = [delen]
        if len(delen) >= 2:
            pogingen.append([("…", delen[-1][1].parent), delen[-1]])
        pogingen.append(delen[-1:])
        for i, poging in enumerate(pogingen):
            nodig = vul_kruimels(self.pad_vak, self.pad_lay, poging, self.ga_naar, minimum=px(60))
            if nodig <= beschikbaar or i == len(pogingen) - 1:
                break

    def eventFilter(self, ding, e) -> bool:  # noqa: N802
        if ding is getattr(self, "pad_vak", None) and e.type() == QEvent.Type.Resize:
            # Na het tekenen (niet midden in de layout): het pad opnieuw passend, als de breedte echt anders is.
            QTimer.singleShot(0, self._pad_passend)
        return super().eventFilter(ding, e)

    def _pad_passend(self) -> None:
        if self.pad_vak.width() != self._pad_breedte:
            self.bouw_pad()

    # ------------------------------------------------------------ tegels of lijst
    @property
    def model(self):
        """The model that has the folder that is open now (see Folders)."""
        return self.folders.files

    def info_van(self, index) -> tuple[int, float]:
        """Voor de compacte lijst: hoe groot, en wanneer gewijzigd (uit het model, niet van de schijf)."""
        bron = self.sorteer.mapToSource(index)
        datum = self.model.lastModified(bron)
        return self.model.size(bron), datum.toSecsSinceEpoch() if datum.isValid() else 0

    def zet_weergave(self, soort: str, bewaar: bool = True) -> None:
        """'tegels' (zoals Bestanden) of 'lijst' (compact: één regel per ding). bewaar: als je zelf koos, onthouden."""
        if bewaar:
            zet_weergave(soort)
            self._voorkeur = soort
        if soort == self._weergave_nu:
            return
        self._weergave_nu = soort
        huidige = self.lijst.currentIndex()
        if soort == "lijst":
            self.lijst.setViewMode(QListView.ViewMode.ListMode)
            self.lijst.setGridSize(QSize())
            self.lijst.setItemDelegate(self.rij_tekenaar)
            self.weergave_knop.setIcon(lijn_icoon("apps", "tekst2", 20, gekozen=None))
            tip = t("Als tegels tonen", "Show as tiles")
        else:
            self.lijst.setViewMode(QListView.ViewMode.IconMode)
            self.lijst.setGridSize(TegelTekenaar.maat())
            self.lijst.setItemDelegate(self.tegel_tekenaar)
            self.weergave_knop.setIcon(lijn_icoon("lijst", "tekst2", 20, gekozen=None))
            tip = t("Als lijst tonen", "Show as a list")
        # setViewMode zet ook 'verschuiven' en 'afbreken' terug; die zetten we weer zoals Bestanden ze heeft.
        self.lijst.setMovement(QListView.Movement.Static)
        self.lijst.setResizeMode(QListView.ResizeMode.Adjust)
        self.lijst.setUniformItemSizes(True)
        self.lijst.setWrapping(soort != "lijst")
        self.weergave_knop.setToolTip(platte_tip(tip))
        self.weergave_knop.setAccessibleName(tip)
        if huidige.isValid():
            self.lijst.scrollTo(huidige)

    def wissel_weergave(self) -> None:
        self.zet_weergave("tegels" if self._weergave_nu == "lijst" else "lijst")

    def kies_weergave(self) -> None:
        """Niets zelf gekozen? Dan de compacte lijst als er minder dan anderhalve rij tegels past (op 150 % met grote
        letters is er maar ruimte voor zo'n halve rij), anders de tegels."""
        if self._dicht:
            return
        if self._voorkeur:
            self.zet_weergave(self._voorkeur, bewaar=False)
            return
        hoog = self.stapel.height()
        if hoog <= 0:
            return
        self.zet_weergave("lijst" if hoog < 1.5 * TegelTekenaar.maat().height() else "tegels", bewaar=False)

    # ------------------------------------------------------------ leeg of niet
    def _map_geladen(self, pad: str) -> None:
        if pad == str(self.huidig):
            self._na_laden()
            self.look_names(soon=True)

    def _na_laden(self) -> None:
        """De map is gelezen (of het duurde langer dan 350 ms: een lege map meldt zich niet altijd)."""
        if self._dicht:
            return
        self._geladen = True
        self.ververs_leeg()
        if self.o.soort == "open" and self.o.naam and self.huidig == self._place:
            # De app gaf een bestand mee (zoals bij Qt: een pad met een naam erin): dat staat al gekozen.
            idx = self.sorteer.mapFromSource(self.folders.find(str(self.huidig / self.o.naam)))
            if idx.isValid():
                self.lijst.setCurrentIndex(idx)
                self.lijst.scrollTo(idx)
            if idx.isValid() or not self.folders.loading(self.huidig):
                self.o.naam = ""

    def ververs_leeg(self) -> None:
        """Staat er niets (meer) in beeld? Dan zeggen waarom: een lege map, niets van deze soort, of niets gevonden."""
        if self._dicht:
            return   # het venster gaat weg: het model kan bij het opruimen nog seinen geven
        model, wortel = self.lijst.model(), self.lijst.rootIndex()
        if model is None:
            return
        slow = self.folders.loading(self.huidig, slow=True)
        if model.rowCount(wortel) or not slow and (not self._geladen or self.folders.loading(self.huidig) or not self.damaged.known()):
            self.stapel.setCurrentWidget(self.lijst)
            self.show_damaged(self._geladen)
            return
        files, here = self.model, self.folders.find(str(self.huidig))
        damaged = 0   # files that the model leaves out without a word, when they are the only ones here (B479)
        if slow:
            kop, sub = waiting_text(), ""
        elif self.sorteer.zoek:
            kop = t("Niks gevonden", "Nothing found")
            sub = t("Er staat niks met '{tekst}' in deze map.", "Nothing with '{tekst}' in this folder.").format(
                tekst=self.zoek.text())
        elif self.o.only_folders:
            damaged = self.damaged.count(self.huidig)
            kop = t("Hier staan geen mappen meer", "There are no more folders here")
            sub = t("Kies deze map met de knop onderin.", "Choose this folder with the button below.")
        elif any(row_kind(files, files.index(r, 0, here)) for r in range(files.rowCount(here))):
            kop = t("Hier staat niets van deze soort", "Nothing of this kind here")
            sub = t("Kies onderin een andere soort, of kijk in een andere map.",
                    "Choose another kind below, or look in another folder.")
        else:
            damaged = self.damaged.count(self.huidig)
            kop = t("Deze map is leeg", "This folder is empty")
            sub = ""
        self.show_damaged(not damaged)
        self.leeg_herstel.setText(repair_text(damaged))
        self.leeg_herstel.setVisible(damaged > 0 and can_repair(self.huidig))
        zet_label_icoon(self.leeg_beeld, lijn_icoon("klok" if slow else "map", "tekst3", 48, gekozen=None), 48)
        self.leeg_kop.setText(damaged_text(damaged) if damaged else kop)
        self.leeg_sub.setText(sub)
        self.leeg_sub.setVisible(bool(sub))
        self.stapel.setCurrentWidget(self.leeg_vlak)

    # ------------------------------------------------------------ damaged names (bugos_files_names)
    def names_place(self) -> tuple[Path, bool, bool]:
        return self.huidig, self.verborgen, self.o.only_folders

    def ongedaan(self) -> None:
        """Undo, in the message after Repair names: the old names back."""
        job = UndoJob(JobRecord(True, list(self.klus.placed)))
        self.klus = job
        job.klaar.connect(lambda _done, error: self.melding.toon(error or undone_text(job), "fout" if error else "goed"))
        job.start()

    # ------------------------------------------------------------ kiezen
    def gekozen(self, folders: bool | None = None) -> list[Path]:
        """De aangeklikte tegels (elk pad één keer, zoals in Bestanden). folders: only the folders (True) or the files (False) of them, by
        what the list knows."""
        sel = self.lijst.selectionModel()
        if sel is None:
            return []
        paden = [i.data(PAD_ROL) for i in sel.selectedIndexes() if i.column() == 0 and i.data(PAD_ROL)
                 and (folders is None or folder_look(item_kind(i)) == folders)]
        return [Path(p) for p in dict.fromkeys(paden)]

    def keuze_veranderd(self) -> None:
        """Een bestand aanklikken zet zijn naam in het naamveld, zoals in Windows (bij 'een map kiezen': een map).
        Niets meer gekozen (of een andere map open)? Dan gaat die naam weer weg, behalve bij opslaan: een naam die je
        voor het opslaan gaf, blijft staan terwijl je een map zoekt."""
        if self._dicht or self.naam_rij.isHidden():
            return
        namen = [p.name for p in self.gekozen(folders=self.o.only_folders)]
        if not namen:
            if self.o.soort != "bewaar" and self._selectie_tekst and self.naam.text() == self._selectie_tekst:
                self.naam.clear()
            self._selectie_tekst = ""
            return
        tekst = namen[0] if len(namen) == 1 else " ".join(f'"{n}"' for n in namen)
        self._selectie_tekst = tekst
        self.naam.setText(tekst)
        if self.o.soort == "bewaar":
            self._bestandsnaam = tekst

    def _naam_getypt(self, tekst: str) -> None:
        """Opslaan: onthoud de laatste naam die je typte (geen plek), zodat hij terugkomt na het typen van een plek."""
        tekst = tekst.strip()
        if self.o.soort == "bewaar" and tekst and "/" not in tekst and not tekst.startswith("~"):
            self._bestandsnaam = tekst

    def _muis_gedrukt(self, _index) -> None:
        self._laatste_muis = time.monotonic()

    def geactiveerd(self, index) -> None:
        """Dubbelklik of Enter (of met KDE's 'enkele klik' één klik): een map gaat open, een bestand is gekozen."""
        if self.o.meer and QApplication.keyboardModifiers() & (Qt.KeyboardModifier.ControlModifier
                                                               | Qt.KeyboardModifier.ShiftModifier) \
                and time.monotonic() - self._laatste_muis < 0.5:
            return   # Ctrl/Shift+klik is meer kiezen, niet openen (zoals in Bestanden, U520)
        pad, sel = Path(index.data(PAD_ROL) or ""), self.lijst.selectionModel()
        self._activate(pad, self.gekozen() if sel is not None and sel.isSelected(index) else [pad])

    def _activate(self, pad: Path, gekozen: list[Path]) -> None:
        if self.not_answering([pad] if self.o.soort != "open" else gekozen, lambda _late: self._activate(pad, gekozen)):
            return
        if is_folder(pad):
            # Ook bij 'een map kiezen' opent dubbelklik de map (zoals Windows); kiezen doe je met de rode knop.
            self.ga_naar(pad)
            return
        if self.o.soort == "open":
            if self._leads_nowhere(gekozen):
                return
            bestanden = [p for p in gekozen if is_file(p)]
            self._klaar(bestanden if self.o.meer and len(bestanden) > 1 else [pad])
        elif self.o.soort == "bewaar":
            self.naam.setText(pad.name)
            self.kies()

    def huidig_filter(self) -> Filter | None:
        i = self.soort.currentIndex()
        return self._filters[i] if 0 <= i < len(self._filters) else None

    def _kies_filter(self, f: Filter | None) -> None:
        i = self._filters.index(f) if f in self._filters else 0
        self.soort.blockSignals(True)
        self.soort.setCurrentIndex(i)
        self.soort.blockSignals(False)
        self.sorteer.zet_filter(self.huidig_filter())

    def filter_gekozen(self) -> None:
        """Andere soort gekozen: de tegels volgen, en bij opslaan krijgt de naam de nieuwe extensie (zoals Windows).
        ('All files' has none to give: the name stays, B442.)"""
        f = self.huidig_filter()
        self.sorteer.zet_filter(f)
        self.ververs_leeg()
        if self.o.soort == "bewaar" and self.o.extensie and self.naam.text().strip():
            oud = Path(self.naam.text().strip())
            stem, ending = split_ending(oud.name)
            nieuw = met_extensie(oud.with_name(stem), f) if ending and has_ending(oud.name) else oud
            if nieuw.suffix:
                self.naam.setText(nieuw.name)

    def keuze_waarden(self) -> list[tuple[str, str]]:
        """De extra keuzes zoals de portal ze terugwil: (id, 'true'/'false') of (id, de gekozen optie)."""
        uit = []
        for k, w in self.keuze_vakken:
            uit.append((k.id, ("true" if w.isChecked() else "false") if isinstance(w, QCheckBox) else
                        str(w.currentData())))
        return uit

    def _pad_van(self, tekst: str) -> Path:
        """Wat je typte als pad: '~/Documenten', '/run/media/...', 'Werk/2026' (vanaf de open map) of file:///..."""
        if self.o.naam_van_app and self.o.naam and tekst == self.o.naam:
            # The name the app suggested, untouched: a plain name in the open folder (no ~, no file://).
            return self.huidig / Path(tekst).name
        gekozen = self.gekozen() if tekst and tekst == self._selectie_tekst else []
        if len(gekozen) == 1:
            return gekozen[0]   # the name of what you clicked on, untouched: that is what it is about
        if tekst.startswith("file://"):
            tekst = QUrl(tekst).toLocalFile() or tekst
        p = Path(os.path.expanduser(tekst))
        return p if p.is_absolute() else self.huidig / p

    def _in_veld(self) -> str:
        """What the name field says. Spaces around it do not count, unless there is something with exactly that name."""
        tekst = self.naam.text() if not self.naam_rij.isHidden() else ""
        return tekst if tekst and is_there(self._pad_van(tekst)) else tekst.strip()

    def _namen_uit(self, tekst: str) -> list[str]:
        """'"a.txt" "b c.txt"' (meer aangeklikt) -> ['a.txt', 'b c.txt']; een gewone naam blijft één naam (ook
        '"Best of" 2025' als dat er is)."""
        if tekst.startswith('"') and not is_there(self._pad_van(tekst)):
            return [n for n in re.findall(r'"([^"]+)"', tekst) if n]
        return [tekst] if tekst else []

    def _na_typen_map(self) -> None:
        """Na het typen van een plek (en Enter) sta je in die map: het veld weer zoals het hoort. Bij opslaan komt de
        naam terug die je eerder had, bij de rest is het veld weer leeg."""
        if self.o.soort == "bewaar":
            self.naam.setText(self._bestandsnaam)
            self.naam.setSelection(0, qt_len(split_ending(self._bestandsnaam)[0]))
        else:
            self.naam.clear()
        self._selectie_tekst = ""

    def enter_in_naam(self) -> None:
        """Enter in het naamveld: is wat er staat een map, dan ga je erheen (ook '~/Documenten' of 'Werk'); anders
        hetzelfde als de rode knop."""
        tekst = self._in_veld()
        if tekst:
            doel = self._pad_van(tekst)
            if self.not_answering([doel], lambda _late: self.enter_in_naam()):
                return
            if is_folder(doel):
                if self.ga_naar(doel):
                    self._na_typen_map()
                return
        self.kies()

    def kies(self) -> None:
        """De rode knop (of Enter in het naamveld, of dubbelklik op een bestand)."""
        if self.afgebroken:
            return
        tekst = self._in_veld()
        s = self.o.soort
        if s in ("open", "bewaar") and tekst:
            doel = self._pad_van(tekst)
            if is_folder(doel):
                # Een map getypt (of de naam van een map): daarheen, nog niet klaar. Zo kies je nooit per ongeluk een
                # map als 'bestand'.
                if self.ga_naar(doel):
                    self._na_typen_map()
                return
        if s == "open":
            self._kies_open(tekst)
        elif s == "bewaar":
            self._kies_bewaar(tekst)
        else:
            self._kies_map(tekst)

    def _leads_nowhere(self, paths: list[Path]) -> bool:
        """Is there a shortcut among these that leads nowhere? Then it says so."""
        reasons = [why for p in paths if (why := why_nowhere(p))]
        if reasons:
            self.melding.toon(nowhere_text(reasons), "let_op")
        return bool(reasons)

    def _kies_open(self, tekst: str) -> None:
        typed = bool(tekst) and tekst != self._selectie_tekst
        # Zelf een naam (of plek) getypt: die gaat voor wat er aangeklikt is.
        gekozen = [self._pad_van(n) for n in self._namen_uit(tekst)] if typed else self.gekozen()
        if self.not_answering(gekozen, lambda _late: self.kies()) or self._leads_nowhere(gekozen):
            return
        bestanden = [p for p in gekozen if is_file(p)]
        if typed and len(bestanden) < len(gekozen):
            ontbreekt = next(p for p in gekozen if p not in bestanden)
            self.melding.toon(t("Dat bestand is er niet: {naam}", "That file does not exist: {naam}").format(
                naam=ontbreekt.name or str(ontbreekt)), "fout")
            return
        if not bestanden:
            mappen = [p for p in gekozen if is_folder(p)]
            if len(mappen) == 1:
                self.ga_naar(mappen[0])   # een map aangeklikt en 'Openen': erin, zoals in Windows
                return
            self.melding.toon(t("Kies eerst een bestand.", "Choose a file first."), "let_op")
            return
        self._klaar(bestanden if self.o.meer else bestanden[:1])

    def _kies_bewaar(self, tekst: str) -> None:
        if not tekst:
            self.naam.setFocus()
            self.melding.toon(t("Geef het bestand eerst een naam.", "Give the file a name first."), "let_op")
            return
        pad = self._pad_van(tekst)
        if not is_there(pad):
            pad = self._pad_van(tekst.strip('"'))
        if self.o.extensie and not (self.o.keep_ending and has_ending(pad.name)):
            pad = met_extensie(pad, self.huidig_filter())
        if pad.name.strip(".") == "":
            self.melding.toon(t("Een naam mag geen / bevatten en niet alleen uit punten bestaan.",
                                "A name cannot contain / or be only dots."), "fout")
            return
        if len(os.fsencode(pad.name)) > 255:
            self.melding.toon(t("Opslaan kan zo niet: {reden}.", "Cannot save like this: {reden}.").format(
                reden=t("de naam is te lang", "the name is too long")), "fout")
            return
        if self.not_answering([pad.parent], lambda _late: self.kies()) or self.not_answering([pad], lambda _late: self.kies()):
            return
        if not is_folder(pad.parent):
            if not self._leads_nowhere([pad.parent]):
                self.melding.toon(t("De map '{naam}' is er niet (meer).", "The folder '{naam}' does not exist (any more).")
                                  .format(naam=pad.parent.name or pad.parent), "fout")
            return
        if not allowed(pad.parent, os.W_OK | os.X_OK):
            self.melding.toon(t("Hier mag je niets opslaan. Kies een andere map.",
                                "You cannot save here. Choose another folder."), "fout")
            return
        if is_folder(pad):   # with the extension of the filter behind it, the name can be the name of a folder
            self.melding.toon(t("'{naam}' is een map. Kies een andere naam.",
                                "'{naam}' is a folder. Choose another name.").format(naam=pad.name), "fout")
            return
        if is_there(pad):
            end = real(pad)
            if (not is_folder(end.parent) or target_of(end)) and self._leads_nowhere([pad]):   # (there is no place to save it in)
                return
            ja = vraag_ja(self, t("Vervangen?", "Replace?"),
                          t("'{naam}' bestaat al. Wil je het vervangen? Het oude bestand gaat dan weg.",
                            "'{naam}' already exists. Do you want to replace it? The old file will be gone.").format(
                                naam=pad.name),
                          t("Vervangen", "Replace"), enter_is_nee=True)
            if self.afgebroken or not self.isVisible():
                return   # de app trok de vraag in terwijl 'Vervangen?' openstond (portal: Close)
            if not ja:
                self.naam.setFocus()
                self.naam.setSelection(0, qt_len(split_ending(self.naam.text())[0]))
                return
        self._klaar([pad])

    def _kies_map(self, tekst: str) -> None:
        if tekst:
            mappen = (self.gekozen() if tekst == self._selectie_tekst else []) \
                or [self._pad_van(n) for n in self._namen_uit(tekst)]
        else:
            mappen = self.gekozen(folders=True) or [self.huidig]
        if self.not_answering(mappen, lambda _late: self.kies()) or self._leads_nowhere(mappen):
            return
        ontbreekt = [p for p in mappen if not is_folder(p)]
        if ontbreekt:
            self.melding.toon(t("Die map is er niet: {naam}", "That folder does not exist: {naam}").format(
                naam=ontbreekt[0].name or str(ontbreekt[0])), "fout")
            return
        if self.o.soort == "bewaar_meer":
            doel = mappen[0]
            if not allowed(doel, os.W_OK | os.X_OK):
                self.melding.toon(t("Hier mag je niets opslaan. Kies een andere map.",
                                    "You cannot save here. Choose another folder."), "fout")
                return
            paden: list[Path] = []
            for n in self.o.namen:
                # Bestaat de naam al (of komt hij twee keer voor)? Dan 'Naam (2).txt': nooit iets overschrijven.
                paden.append(vrije_naam_bij(doel / Path(n).name, set(paden)))
            self._klaar(paden)
            return
        self._klaar(mappen if self.o.meer else mappen[:1])

    def nieuwe_map(self) -> None:
        """Een nieuwe map in de open map (de naam vraagt BugOS eerst), en dan meteen erin."""
        if self.not_answering([self.huidig], lambda _late: self.nieuwe_map()):
            return
        if not allowed(self.huidig, os.W_OK | os.X_OK):
            self.melding.toon(t("Hier mag je niets opslaan. Kies een andere map.",
                                "You cannot save here. Choose another folder."), "fout")
            return
        naam = vraag_tekst(self, t("Nieuwe map", "New folder"), t("Naam van de map:", "Folder name:"),
                           vrije_naam(self.huidig / t("Nieuwe map", "New folder")).name, t("Maken", "Make"))
        if self.afgebroken or not naam or not naam.strip() or self.not_answering([self.huidig]):
            return
        naam = naam.strip()
        if "/" in naam or naam.strip(".") == "":   # '.' en '..' zouden een map ernaast of erboven maken
            self.melding.toon(t("Een naam mag geen / bevatten en niet alleen uit punten bestaan.",
                                "A name cannot contain / or be only dots."), "fout")
            return
        doel = vrije_naam(self.huidig / naam)
        try:
            doel.mkdir()
        except OSError as e:
            self.melding.toon(t("De map maken lukte niet: {reden}.", "Could not make the folder: {reden}.").format(
                reden=naam_fout(e)), "fout")
            return
        self.ga_naar(doel)

    def _klaar(self, paden: list[Path]) -> None:
        onthoud_map(self.o.sleutel, self.huidig)
        self.uitkomst = Uitkomst(paden, self.huidig_filter(), self.keuze_waarden())
        self.accept()

    def breek_af(self) -> None:
        """De app wil niet meer (portal: Request.Close). Ook een vraag die nog openstaat ('Vervangen?', 'Nieuwe map')
        gaat dicht, anders bleef die staan terwijl de app al verder was."""
        self.afgebroken = True
        for d in self.findChildren(QDialog):
            if d is not self and d.isVisible():
                d.reject()
        self.reject()

    # ------------------------------------------------------------ venster
    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        if not hasattr(self, "nee"):
            return   # nog niet opgebouwd (Qt kan al een maat geven terwijl __init__ nog bezig is)
        # Op 150 % met grote letters is px(200) een derde van het venster: dan krijgen de tegels te weinig. Een
        # kwart (27 %) is genoeg voor 'Afbeeldingen' met grote letters, en laat rechts het meeste over.
        self.zij.setFixedWidth(min(px(200), max(150, int(self.width() * 0.27))))
        # Het zoekveld mag smaller als het krap is: het pad ernaast ('Thuis › Documenten') is belangrijker. Zo ook
        # 'Soort bestand': nooit meer dan ruim een derde van de regel, de naam die je typt gaat voor.
        rechts = self.width() - self.zij.width() - 36
        self.zoek.setMaximumWidth(max(px(110), min(px(200), int(rechts * 0.28))))
        self.soort.setMaximumWidth(max(px(120), min(px(280), int(rechts * 0.35))))
        # Een laag venster (150 %: 445 px hoog): wat minder ruimte tussen de regels, dan blijft er meer over voor de
        # tegels of de lijst.
        krap = self.height() < px(520)
        self.rechts_lay.setSpacing(6 if krap else 10)
        self.rechts_lay.setContentsMargins(18, 8 if krap else 14, 18, 8 if krap else 14)
        if hasattr(self, "wie"):
            # 'Gevraagd door …' kost een regel; op een laag scherm staat de app al in de titel (zie __init__).
            self.wie.setVisible(not krap)
        self._pas_knoppen()
        QTimer.singleShot(0, self.kies_weergave)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        QTimer.singleShot(0, self.kies_weergave)

    def _pas_knoppen(self) -> None:
        """Past 'Nieuwe map' met zijn woord naast Annuleren en de rode knop? Anders alleen het pictogram (de naam als
        tip en voor de schermlezer), zoals de knoppen bovenin Bestanden in een smal venster."""
        if self.nieuw_knop is None:
            return
        ruimte = self.width() - self.zij.width() - 36 - 16
        self.nieuw_knop.setText(self.nieuw_knop.property("volle_tekst") or "")
        nodig = self.nieuw_knop.sizeHint().width() + self.nee.sizeHint().width() + self.ja.sizeHint().width()
        if nodig > ruimte:
            self.nieuw_knop.setText("")

    def keyPressEvent(self, e) -> None:  # noqa: N802
        # Escape met tekst in het zoekveld: eerst het zoeken weg (zoals Bestanden), anders Annuleren.
        if e.key() == Qt.Key.Key_Escape and self.zoek.text():
            self.zoek.clear()
            return
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            # Enter is hier al gedaan door wie de focus had: het naamveld (enter_in_naam), het zoekveld (naar_lijst),
            # een tegel of de zijbalk (activated). Die geven de toets daarna toch door aan de dialoog, en dan klikte
            # Qt ook nog een 'standaardknop' aan (Qt kiest zelf de eerste knop, soms een kruimel van het pad).
            e.accept()
            return
        super().keyPressEvent(e)

    def done(self, code: int) -> None:  # noqa: N802
        self._dicht = True
        self.stop_waiting()
        if self.klus is not None:   # it stops after the name that it is busy with
            self.klus.stop()
            self.klus.wait()
        self.apparaten.stop()
        self.laad_klok.stop()
        _laat_voorbeelden_los(self.voorbeelden)   # niet wachten op voorbeeldjes (de app of de portal wacht anders mee)
        super().done(code)
        self.klaar.emit(self.uitkomst if code == QDialog.DialogCode.Accepted else None)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(px(980), px(640))


# ================================================================ voor BugOS-apps ===

def _filters(filters) -> list[Filter]:
    """Qt-schrijfwijze ('Foto's (*.jpg *.png);;Alle (*)') of al een lijst Filters."""
    return filters_uit_qt(filters) if isinstance(filters, str) else list(filters or [])


def _map_en_naam(map_, naam: str = "") -> tuple[Path | None, str]:
    """Net als bij Qt mag 'map_' ook een bestand zijn ('…/Schermafbeelding.png'): dan is dat de map en de naam.
    Een pad dat (nog) niet bestaat telt als bestand als het een extensie heeft, anders als map. So does one on a drive that does not answer."""
    if not map_:
        return None, naam
    p = Path(os.path.expanduser(str(map_)))
    if naam or is_folder(p) or not (p.suffix or is_file(p)):
        return p, naam
    return p.parent, p.name


def _vraag(ouder: QWidget | None, o: Opdracht) -> Uitkomst | None:
    if not o.sleutel:
        # Per app EN per doel: 'Kies een foto' en 'Certificaatbestand kiezen' (allebei Instellingen) onthouden elk
        # hun eigen map; anders opende de foto na een certificaat ineens in Downloads.
        app = QApplication.instance()
        o.sleutel = f"{app.applicationName() if app is not None else 'bugos'}/{o.titel}"
    v = KiesVenster(ouder, o)
    try:
        code = v.exec()
        return v.uitkomst if code == QDialog.DialogCode.Accepted else None
    finally:
        v.deleteLater()


def kies_bestand(ouder: QWidget | None, titel: str, map_: str | Path | None = None, filters="", *,
                 sleutel: str = "", knop: str = "") -> str:
    """Eén bestand openen. Geeft het pad, of '' bij Annuleren (zoals Qt).

    filters: zoals bij Qt ('Foto's (*.jpg *.png);;Alle bestanden (*)') of een lijst Filters. map_: waar de eerste
    keer te beginnen (mag ook een bestand zijn: dan staat dat al gekozen); daarna onthoudt BugOS waar je was, per
    app en per titel. knop: een andere tekst op de rode knop ('Installeren')."""
    map_pad, naam = _map_en_naam(map_)
    uit = _vraag(ouder, Opdracht("open", titel, map_pad, naam=naam, filters=_filters(filters), sleutel=sleutel,
                                 knop=knop))
    return str(uit.paden[0]) if uit and uit.paden else ""


def kies_bestanden(ouder: QWidget | None, titel: str, map_: str | Path | None = None, filters="", *,
                   sleutel: str = "", knop: str = "") -> list[str]:
    """Meer bestanden tegelijk (Ctrl+klik of Shift+klik). Een lege lijst bij Annuleren."""
    map_pad, naam = _map_en_naam(map_)
    uit = _vraag(ouder, Opdracht("open", titel, map_pad, naam=naam, filters=_filters(filters), meer=True,
                                 sleutel=sleutel, knop=knop))
    return [str(p) for p in uit.paden] if uit else []


def bewaar_als(ouder: QWidget | None, titel: str, map_: str | Path | None = None, filters="", *, naam: str = "",
               sleutel: str = "", knop: str = "", extensie: bool = True, keep_ending: bool = False) -> str:
    """Waar opslaan? Geeft het pad, of '' bij Annuleren.

    map_ mag (zoals bij Qt) ook het hele pad met de voorgestelde naam zijn ('…/Schermafbeelding.png'); of geef de
    naam apart met naam=. Bestaat het bestand al, dan vraagt het venster zelf 'Vervangen?'. extensie: typ je
    'Verslag' met het filter 'PNG (*.png)', dan wordt het 'Verslag.png' (False: de naam blijft precies zo).
    keep_ending: a name that has an ending keeps it, also one of another kind ('todo.py' with 'Text files (*.txt)')."""
    map_pad, voorstel = _map_en_naam(map_, naam)
    uit = _vraag(ouder, Opdracht("bewaar", titel, map_pad, naam=voorstel, filters=_filters(filters), sleutel=sleutel,
                                 knop=knop, extensie=extensie, keep_ending=keep_ending))
    return str(uit.paden[0]) if uit and uit.paden else ""


def kies_map(ouder: QWidget | None, titel: str, map_: str | Path | None = None, *, sleutel: str = "",
             knop: str = "") -> str:
    """Een map kiezen: de map die je aanklikte, of anders de map waar je in staat. Geeft '' bij Annuleren."""
    uit = _vraag(ouder, Opdracht("map", titel, Path(os.path.expanduser(str(map_))) if map_ else None, sleutel=sleutel,
                                 knop=knop))
    return str(uit.paden[0]) if uit and uit.paden else ""
