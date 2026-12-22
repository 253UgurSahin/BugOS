"""BugOS Bestanden: wat je met je bestanden doet.

Jip-en-Janneke: het menu onder de rechtermuisknop, kopiëren en plakken (ook met
het klembord van KDE), naam wijzigen, een nieuwe map, weggooien met Ongedaan maken,
en de prullenbak (terugzetten, leegmaken). Dit is een stukje van het venster
(Bestanden in bugos_files_venster.py erft het).
"""

from __future__ import annotations

import errno
import os
from pathlib import Path

import bugos_phone_link as phone_link
from bugos_ui import LIJN, lijn_icoon, start, t
from bugos_ui import vraag_ja as _vraag_ja, vraag_tekst as _vraag_tekst
from bugos_shell import VraagDialoog
from bugos_desktop import app_mappen, lees_bureaublad, vertaald
from bugos_drives import mooie_maat
from bugos_files_plekken import INFO_ROL, PAD_ROL, VERBERG_EXT, is_vast, plekken, thuis, toon_naam, visible_name
from bugos_uitpakken import is_archief
from bugos_files_pin import display_name, is_pinned, on_taskbar, pin_id, pin_to_start, taskbar_app_id, taskbar_command
from bugos_files_acties import (  # noqa: I001
    NAAM_FOUTEN, RECHTEN_FOUTEN, SKIP, JobRecord, Klus, Weggooien, achter_uitleg, drives_inside, naar_prullenbak,
    open_places, op_losse_schijf, prullenbak_legen, terugzetten, vrije_naam, zelfde_schijf,
)
from bugos_files_move import progress_text
from bugos_files_drive import drive_title, is_drive_level
from bugos_files_appdata import is_appdata
from PySide6.QtCore import QEvent, QMimeData, QMimeDatabase, QModelIndex, QPoint, Qt, QTimer, QUrl
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication, QMenu
LIJN.setdefault("delen", phone_link.SHARE_ICON)


def share_possible(chosen: list[Path]) -> bool:
    """'Share' in the right-click menu: files only (KDE Connect cannot send a folder) and KDE Connect installed."""
    return bool(chosen) and all(p.is_file() for p in chosen) and phone_link.available()


# Bestanden die BugOS zelf opent, met een eigen helper (D-01). De standaardweg (QDesktopServices -> kde-open -> KIO)
# weigert elk "uitvoerbaar" bestand: "Vanwege veiligheidsredenen is het starten van uitvoerbare bestanden niet
# toegestaan in deze context", ook al is bugos-exe.desktop de standaard-app voor .exe. bugos-exe en bugos-package
# voeren zelf niets blind uit: ze vragen eerst (Winkel-versie, doosje, Wine) en leggen uit als het niet lukt.
# Op de extensie (hoofdletters tellen niet), want zo herkent ook de gebruiker een installatiebestand.
# Wat je met de rechtermuisknop 'Openen in quarantaine' kunt (bugos-quarantaine).
QUARANTAINE_SOORTEN = (".exe", ".msi", ".appimage", ".desktop")


def in_quarantaine_kan(pad: Path) -> bool:
    """Een programma dat je in quarantaine kunt proberen: een Windows-programma, een AppImage, een starter (.desktop)
    of een uitvoerbaar bestand. Geen mappen en geen gewone documenten."""
    import os
    import shutil
    if not shutil.which("bugos-quarantaine") or not pad.is_file():
        return False
    if pad.suffix.lower() in QUARANTAINE_SOORTEN:
        return True
    # Uitvoerbaar is niet genoeg: op een USB-stick (FAT, exFAT) is elk bestand 'uitvoerbaar'. Alleen een echt
    # programma (ELF) of een script (#!).
    if not os.access(pad, os.X_OK):
        return False
    try:
        with open(pad, "rb") as f:
            begin = f.read(4)
    except OSError:
        return False
    return begin == b"\x7fELF" or begin[:2] == b"#!"


EIGEN_OPENER = {".exe": "bugos-exe", ".msi": "bugos-exe", ".bat": "bugos-exe", ".cmd": "bugos-exe", ".lnk": "bugos-exe",
                # Microsoft Store packages: bugos-exe says honestly that only Windows installs them.
                ".msix": "bugos-exe", ".msixbundle": "bugos-exe", ".appx": "bugos-exe", ".appxbundle": "bugos-exe",
                ".deb": "bugos-package", ".rpm": "bugos-package",
                # Linux-programma's van een website: AppImage in je startmenu, een .run-installatieprogramma in een
                # terminal (bugos-appimage vraagt eerst).
                ".appimage": "bugos-appimage", ".run": "bugos-appimage",
                # A Java program (the Technic Launcher, other Minecraft launchers): started with Java, like an .exe.
                ".jar": "bugos-jar"}
# Hun .desktop-bestanden zijn NoDisplay (niet in het startmenu), maar horen wel in 'Openen met' (D-01).
EIGEN_APPS = {"bugos-exe.desktop", "bugos-package.desktop", "bugos-appimage.desktop", "bugos-jar.desktop"}


def proton_game(pad: Path) -> bool | None:
    """For a Windows program (.exe) when BugOS can start games with Proton (umu-run, see bugos-exe): True when a
    double-click starts it with Proton (a remembered game in games.list, or an .exe inside a game folder in ~/Games),
    False when it starts with Wine. None for other files, or without umu-run: then there is no choice to offer."""
    import shutil
    if pad.suffix.lower() != ".exe" or shutil.which("umu-run") is None:
        return None
    try:
        echt = pad.resolve()
    except OSError:
        return None
    lijst = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "bugos/games.list"
    try:
        for regel in lijst.read_text(encoding="utf-8", errors="replace").splitlines():
            if regel.split("\t", 1)[0] == str(echt):
                return True
    except OSError:
        pass
    games = Path(os.environ.get("BUGOS_GAMES_DIR") or Path.home() / "Games")
    try:
        deel = echt.relative_to(games).parts
    except ValueError:
        return False
    return len(deel) > 1 and (games / deel[0] / "drive_c").is_dir()


def eigen_opener(pad: Path) -> str | None:
    """Het BugOS-programma dat dit bestand zelf opent (bugos-exe, bugos-package of bugos-appimage), of None: dan de
    gewone weg."""
    return EIGEN_OPENER.get(pad.suffix.lower())


def openen_met_apps(pad: Path, hoogstens: int = 12) -> list[tuple[str, str]]:
    """(naam, pad van het .desktop-bestand) van de apps die dit soort bestand kunnen openen, voor 'Openen met'.

    Uit de mimeinfo.cache van elke map met apps (die KDE en Flatpak bijhouden): per soort bestand (text/plain,
    image/png ...) welke apps het kunnen. Ook de 'ouders' van de soort tellen (een .py is ook text/plain), zoals
    de bestandsbeheerder van KDE. Verborgen apps (NoDisplay) niet. Elke app één keer, op naam."""
    soort = QMimeDatabase().mimeTypeForFile(str(pad))
    soorten = [soort.name()] + list(soort.allAncestors())
    mappen = app_mappen()
    gevonden: dict[str, None] = {}   # desktop-id's in volgorde (een dict onthoudt de volgorde, zonder dubbele)
    for map_ in mappen:
        try:
            regels = (map_ / "mimeinfo.cache").read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        cache: dict[str, list[str]] = {}
        for regel in regels:
            if "=" in regel and not regel.startswith("["):
                sleutel, waarde = regel.split("=", 1)
                cache[sleutel.strip()] = [x for x in waarde.split(";") if x]
        for s in soorten:
            for desktop_id in cache.get(s, []):
                gevonden.setdefault(desktop_id, None)
    uit: dict[str, tuple[str, str]] = {}
    for desktop_id in gevonden:
        bestand = next((m / desktop_id for m in mappen if (m / desktop_id).is_file()), None)
        c = lees_bureaublad(bestand) if bestand is not None else None
        if c is None:
            continue
        s = c["Desktop Entry"]
        # Verborgen apps niet, behalve die van BugOS zelf voor .exe/.msi/.deb/.rpm (die zijn alleen in het startmenu
        # verborgen) (D-01).
        verborgen = s.get("NoDisplay", "false").lower() == "true" and desktop_id not in EIGEN_APPS
        if verborgen or s.get("Hidden", "false").lower() == "true":
            continue
        naam = vertaald(s, "Name") or desktop_id.removesuffix(".desktop")
        uit.setdefault(naam.lower(), (naam, str(bestand)))
    return sorted(uit.values(), key=lambda x: x[0].lower())[:hoogstens]


class Bewerken:
    """Menu, kopiëren en plakken, weggooien en de prullenbak: een stukje van het venster Bestanden."""

    # ----------------------------------------------------------- menu
    def _rechts_geklikt(self, waar, punt) -> None:
        """De rechtermuisknop is losgelaten (RechtsKlik): het menu van de tegel eronder, of van de map zelf."""
        if self.in_computer:
            return   # Deze computer heeft eigen knoppen en menu's per schijf
        if waar is self.leeg:
            # Een lege map (of 'niks gevonden'): er staan geen tegels, dus het menu van de map zelf.
            self.menu(None, globaal=self.leeg.mapToGlobal(punt))
        else:
            self.menu(punt)

    def maak_menu(self, punt, toetsenbord: bool = False) -> QMenu:
        """Het menu onder de rechtermuisknop, zoals in de Verkenner van Windows (C-01). Dezelfde acties als de
        knoppenbalk onderin en de knoppen bovenin: niets dat alleen hier kan.

          op een tegel:  Openen, Openen met ▸, (Alles uitpakken), Inpakken als zip, Inpakken als…, (Share), Knippen,
                         Kopiëren,
                         Pad kopiëren, Verplaatsen naar ▸, Kopiëren naar ▸, Naam wijzigen, Weggooien, Eigenschappen
          op leeg vlak:  Nieuwe map, Nieuw tekstbestand, Plakken (als er iets gekopieerd is), Open in Terminal,
                         Pad kopiëren, Sorteren op ▸
          prullenbak:    Zet terug, Prullenbak leegmaken

        punt: in de coördinaten van de tegels (viewport), of None (een lege map). toetsenbord: geopend met de
        Menu-toets: dan geldt wat er gekozen is, ook als het punt niet op een tegel valt."""
        m = QMenu(self)

        def actie(ic: str, tekst: str, doe, aan: bool = True):
            a = m.addAction(lijn_icoon(ic, "tekst", 18, gekozen=None), tekst)
            a.triggered.connect(lambda _c=False, f=doe: f())
            a.setEnabled(aan)
            return a

        weergave = self.weergave()   # the tiles or the columns
        index = weergave.indexAt(punt) if punt is not None and self.stapel.currentWidget() is weergave \
            else QModelIndex()
        sel = weergave.selectionModel()
        if index.isValid() and sel is not None and not sel.isSelected(index):
            # Rechts op een tegel die niet gekozen was: alleen die (zoals Windows), niet ook de vorige keuze.
            weergave.setCurrentIndex(index)
        if index.isValid() or (toetsenbord and punt is not None):
            gekozen = self.gekozen()
        else:
            gekozen = []
            if sel is not None:
                sel.clearSelection()   # rechts op het lege vlak: het menu gaat over de map, niet over de keuze
        if index.isValid() and not gekozen and is_appdata(index.data(PAD_ROL)):
            # App data in the home folder (bugos_files_appdata): only open it, it is no folder on disk.
            actie("openen", t("Openen", "Open"), lambda i=index: self.openen(i))
        elif self.in_prullenbak:
            actie("terug", t("Zet terug", "Restore"), self.zet_terug, bool(gekozen))
            m.addSeparator()
            actie("prullenbak", t("Prullenbak leegmaken", "Empty trash"), self.leegmaken,
                  self.bak_model.rowCount() > 0)
        elif self.in_drive:
            # The System drive level (Users, Programs, System) and the levels of Programs: open, the terminal there,
            # the path, pin, properties. Nothing that changes these folders: they are the drive's own. An app (Store
            # apps, System apps): Open app and Open file location, like the Start menu of Windows.
            app = self.drive_app(gekozen[0]) if len(gekozen) == 1 else None
            if app is not None:
                actie("openen", t("App openen", "Open app"), lambda a=app: self.open_program(a))
                actie("map_open", t("Bestandslocatie openen", "Open file location"),
                      lambda a=app: self.open_location(a))
                m.addSeparator()
                actie("kopieer", t("Pad kopiëren", "Copy as path"),
                      lambda g=[app.select or app.path]: self.kopieer_pad(g))
            elif gekozen:
                actie("openen", t("Openen", "Open"), self.openen)
                if len(gekozen) == 1 and not is_drive_level(gekozen[0]):
                    self.terminal_actie(actie, gekozen[0])
                    actie("kopieer", t("Pad kopiëren", "Copy as path"), lambda g=list(gekozen): self.kopieer_pad(g))
                    if self.kan_vast(gekozen[0]):
                        self.snel_actie(actie, gekozen[0])
                    m.addSeparator()
                    actie("meer", t("Eigenschappen", "Properties"), self.eigenschappen)
            else:
                actie("herhaal", t("Vernieuwen", "Refresh"), self.ververs).setShortcut(QKeySequence("F5"))
        elif gekozen:
            actie("openen", t("Openen", "Open"), self.openen)
            if len(gekozen) == 1 and gekozen[0].is_dir():
                self.terminal_actie(actie, gekozen[0])
            if len(gekozen) == 1 and gekozen[0].is_file():
                # Openen met: de apps die dit soort bestand kunnen openen (uit hun .desktop-bestand).
                apps = openen_met_apps(gekozen[0])
                sub = m.addMenu(lijn_icoon("apps", "tekst", 18, gekozen=None), t("Openen met", "Open with"))
                for naam, bestand in apps:
                    a = sub.addAction(naam)
                    a.triggered.connect(lambda _c=False, b=bestand, p=gekozen[0]: self.open_met(b, p))
                if not apps:
                    geen = sub.addAction(t("Geen andere app gevonden", "No other app found"))
                    geen.setEnabled(False)
                sub.addSeparator()
                ander = sub.addAction(t("Een andere app kiezen", "Choose another app"))
                ander.triggered.connect(lambda _c=False, p=gekozen[0]: self.choose_app(p))
                # Een programma (Windows-programma, AppImage, starter of uitvoerbaar bestand) eerst veilig proberen:
                # in quarantaine kan het niet bij je bestanden (bugos-quarantaine).
                # A Windows game: start it with Proton, the game layer of Steam (bugos-exe --game). A remembered
                # game can go back to the normal way (Wine).
                game = proton_game(gekozen[0])
                if game is False:
                    actie("spel", t("Starten als game (Proton)", "Start as game (Proton)"),
                          lambda p=gekozen[0]: start("bugos-exe", "--game", str(p)))
                elif game is True:
                    actie("apps", t("Starten als programma (Wine)", "Start as program (Wine)"),
                          lambda p=gekozen[0]: start("bugos-exe", "--wine", str(p)))
                if in_quarantaine_kan(gekozen[0]):
                    actie("slot", t("Openen in quarantaine", "Open in quarantine"),
                          lambda p=gekozen[0]: start("bugos-quarantaine", "--venster", str(p)))
            # Zoals de Verkenner van Windows: 'Alles uitpakken' op een zip, en alles samen 'Inpakken als zip'
            # (bugos-uitpakken doet het werk en laat daarna de nieuwe map of zip zien).
            archieven = [p for p in gekozen if p.is_file() and is_archief(p)]
            if archieven:
                actie("map_open", t("Alles uitpakken", "Extract all"),
                      lambda a=archieven: start("bugos-uitpakken", "--uitpakken", *map(str, a)))
            actie("doos", t("Inpakken als zip", "Compress to zip"),
                  lambda g=list(gekozen): start("bugos-uitpakken", "--inpakken", *map(str, g)))
            # Another format (7z, tar.gz, tar.xz) or a zip with a password: Archives asks first.
            actie("doos", t("Inpakken als…", "Compress as…"),
                  lambda g=list(gekozen): start("bugos-uitpakken", "--inpakken-als", *map(str, g)))
            if share_possible(gekozen):   # like Windows' Share: to a phone or computer nearby (bugos-nearby-share)
                actie("delen", t("Delen", "Share"),
                      lambda g=list(gekozen): start("bugos-nearby-share", *map(str, g)))
            m.addSeparator()
            actie("schaar", t("Knippen", "Cut"), self.knip)
            actie("kopieer", t("Kopiëren", "Copy"), self.kopieer)
            actie("kopieer", t("Pad kopiëren", "Copy as path"), lambda g=list(gekozen): self.kopieer_pad(g))
            self.move_copy_menus(m, gekozen)   # Move to ▸ / Copy to ▸, like Windows (bugos_files_move)
            actie("potlood", t("Naam wijzigen", "Rename"), self.hernoem, len(gekozen) == 1)
            if len(gekozen) == 1 and self.kan_vast(gekozen[0]):
                self.snel_actie(actie, gekozen[0])
            if len(gekozen) == 1:
                self.start_pin_actions(actie, gekozen[0])
            m.addSeparator()
            # Hetzelfde woord als de knop in de balk onderin (D-15). 'Weggooien' klopt ook op een USB-stick, waar
            # het niet naar de prullenbak gaat (dan vraagt BugOS het eerst).
            actie("prullenbak", t("Weggooien", "Delete"), self.weggooien)
            m.addSeparator()
            actie("meer", t("Eigenschappen", "Properties"), self.eigenschappen, len(gekozen) == 1)
        else:
            actie("map-plus", t("Nieuwe map", "New folder"), self.nieuwe_map)
            actie("document", t("Nieuw tekstbestand", "New text file"), self.nieuw_tekstbestand)
            if self.klembord_heeft_bestanden():   # alleen als er iets te plakken is (zoals de knop bovenin)
                m.addSeparator()
                actie("plak", t("Plakken", "Paste"), self.plak)
            if self.huidig.is_dir():   # like Windows' "Open in Terminal": a terminal in the folder you are in
                m.addSeparator()
                self.terminal_actie(actie, self.huidig)
                actie("kopieer", t("Pad kopiëren", "Copy as path"), lambda p=self.huidig: self.kopieer_pad([p]))
            if self.kan_vast(self.huidig):   # right-click on the empty area: pin the folder you are in
                m.addSeparator()
                self.snel_actie(actie, self.huidig)
            m.addSeparator()
            sub = m.addMenu(lijn_icoon("onder", "tekst", 18, gekozen=None), t("Sorteren op", "Sort by"))
            for sleutel, tekst_ in (("naam", t("Naam", "Name")), ("datum", t("Gewijzigd", "Date modified")),
                                    ("grootte", t("Grootte", "Size")), ("soort", t("Soort", "Type"))):
                a = sub.addAction(tekst_)
                a.setCheckable(True)
                a.setChecked(self.sorteer.sleutel == sleutel)
                a.triggered.connect(lambda _c=False, s=sleutel: self.sorteer_op(s))
            # What the ≡ menu had (Files has none in the title bar, canvas step 3), each with its shortcut.
            m.addSeparator()
            if self.laatst_weg or self.last_job:
                actie("ongedaan", t("Ongedaan maken", "Undo"), self.ongedaan).setShortcut(QKeySequence("Ctrl+Z"))
            verborgen = actie("oog", t("Verborgen bestanden tonen", "Show hidden files"), self.wissel_verborgen)
            verborgen.setCheckable(True)
            verborgen.setChecked(self.verborgen)
            verborgen.setShortcut(QKeySequence("Ctrl+H"))
            actie("herhaal", t("Vernieuwen", "Refresh"), self.ververs).setShortcut(QKeySequence("F5"))
            actie("plus", t("Nieuw venster", "New window"), self.nieuw_venster).setShortcut(QKeySequence("Ctrl+N"))
        return m

    def terminal_actie(self, actie, pad: Path) -> None:
        """'Open in Terminal': the BugOS Terminal, already in this folder (bugos-terminal --map)."""
        actie("terminal", t("Openen in Terminal", "Open in Terminal"),
              lambda p=pad: start("bugos-terminal", "--map", str(p)))

    def kan_vast(self, pad: Path) -> bool:
        """A folder that can go in Quick access: not Home and the other places that are always in the sidebar."""
        try:
            return pad.is_dir() and pad not in {p for _s, _n, _i, p in plekken()}
        except OSError:
            return False

    def snel_actie(self, actie, pad: Path) -> None:
        if is_vast(pad):
            actie("punaise", t("Losmaken uit Snelle toegang", "Unpin from Quick access"),
                  lambda p=pad: self.zet_snel(p, False))
        else:
            actie("punaise", t("Vastmaken aan Snelle toegang", "Pin to Quick access"), lambda p=pad: self.zet_snel(p))

    def start_pin_actions(self, actie, pad: Path) -> None:
        """'Pin to Start' (or 'Unpin from Start') for a folder, a file or an app, and 'Pin to taskbar' for an installed
        app: the same lists as the start menu's own right-click menu (bugos_files_pin)."""
        if not pin_id(pad):
            return
        if is_pinned(pad):
            actie("punaise", t("Losmaken van Start", "Unpin from Start"), lambda p=pad: self.pin_start(p, False))
        else:
            actie("punaise", t("Vastmaken aan Start", "Pin to Start"), lambda p=pad: self.pin_start(p, True))
        app_id = taskbar_app_id(pad)
        if app_id:
            if on_taskbar(app_id):
                actie("punaise", t("Losmaken van taakbalk", "Unpin from taskbar"),
                      lambda p=pad, i=app_id: self.pin_taskbar(p, i, False))
            else:
                actie("punaise", t("Vastmaken aan taakbalk", "Pin to taskbar"),
                      lambda p=pad, i=app_id: self.pin_taskbar(p, i, True))

    def pin_start(self, pad: Path, on: bool = True) -> None:
        """Pin it to Start or unpin it; the tile is there the next time you open Start."""
        naam = display_name(pad)
        if not pin_to_start(pad, on):
            self.melding.toon(t("Dat lukte niet: het startmenu kon het niet bewaren.",
                                "That did not work: the start menu could not save it."), "fout")
            return
        self.melding.toon(t(f"'{naam}' staat nu in het startmenu, bij de vastgemaakte apps.",
                            f"'{naam}' is now pinned to Start.") if on else
                          t(f"'{naam}' is losgemaakt van Start. "
                            + ("De map zelf blijft gewoon staan." if pad.is_dir() else "Het bestand zelf blijft gewoon staan."),
                            f"'{naam}' was unpinned from Start. "
                            + ("The folder itself stays." if pad.is_dir() else "The file itself stays.")))

    def pin_taskbar(self, pad: Path, app_id: str, on: bool = True) -> None:
        """Pin an app to the taskbar or unpin it, in the background (bugos-panel can take a few seconds)."""
        naam = display_name(pad)
        if not start(*taskbar_command(app_id, on)):
            self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
            return
        self.melding.toon(t(f"'{naam}' staat zo op de taakbalk.", f"'{naam}' is being pinned to the taskbar.") if on
                          else t(f"'{naam}' gaat van de taakbalk af.", f"'{naam}' is being unpinned from the taskbar."))

    def menu(self, punt, toetsenbord: bool = False, globaal: QPoint | None = None) -> None:
        if self.in_computer:
            return
        m = self.maak_menu(punt, toetsenbord)
        if globaal is None:
            globaal = self.weergave().viewport().mapToGlobal(punt if punt is not None else QPoint(0, 0))
        m.exec(globaal)
        self.focus_terug()

    def sorteer_op(self, sleutel: str) -> None:
        """Sorteren op naam, datum, grootte of soort (mappen blijven altijd vooraan, zoals in Windows)."""
        self.sorteer.zet_sleutel(sleutel)
        self.details.toon_sortering(self.sorteer.sleutel, self.sorteer.omgekeerd)

    def sorteer_kolom(self, sleutel: str) -> None:
        """A click on a column heading of the list: sort on that column; a second click turns the order around."""
        omgekeerd = not self.sorteer.omgekeerd if sleutel == self.sorteer.sleutel else False
        self.sorteer.zet_sleutel(sleutel, omgekeerd)
        self.details.toon_sortering(self.sorteer.sleutel, self.sorteer.omgekeerd)

    def choose_app(self, pad: Path) -> None:
        """Open with > Choose another app: 'How do you want to open this file?' (bugos_open_with)."""
        import bugos_open_with
        bugos_open_with.choose(self, pad)

    def open_met(self, bureaublad: str, pad: Path) -> None:
        """Open dit bestand met een andere app (uit 'Openen met'). gio start het .desktop-bestand met het bestand
        erbij, net zoals de Winkel apps start; zonder gio doet kioclient het."""
        import shutil
        # Via de gedeelde start() van BugOS (los op de achtergrond), zoals de rest van Bestanden.
        if shutil.which("gio"):
            gelukt = start("gio", "launch", bureaublad, str(pad))
        elif shutil.which("kioclient"):
            gelukt = start("kioclient", "exec", bureaublad, str(pad))
        else:
            gelukt = False
        if not gelukt:
            self.melding.toon(t("Openen met een andere app lukte niet.", "Could not open with another app."), "fout")

    def eigenschappen(self) -> None:
        """Eigenschappen van één bestand of map: soort, grootte, plek en wanneer het veranderd is, in gewone woorden.
        Een map tellen we niet helemaal (dat kan lang duren): dan hoeveel dingen erin staan."""
        paden = self.gekozen()
        if len(paden) != 1:
            return
        pad = paden[0]
        regels = [t(f"Plek: {pad.parent}", f"Location: {pad.parent}")]
        try:
            st = pad.stat()
        except OSError:
            st = None
        if pad.is_dir():
            try:
                n = sum(1 for _ in os.scandir(pad))
                regels.insert(0, t(f"Map met {n} {'ding' if n == 1 else 'dingen'}",
                                   f"Folder with {n} {'item' if n == 1 else 'items'}"))
            except OSError:
                regels.insert(0, t("Map", "Folder"))
        else:
            from PySide6.QtCore import QMimeDatabase
            soort = QMimeDatabase().mimeTypeForFile(str(pad)).comment() or pad.suffix.lstrip(".").upper()
            regels.insert(0, t(f"Soort: {soort}", f"Type: {soort}"))
            if st is not None:
                regels.insert(1, t(f"Grootte: {mooie_maat(st.st_size)}", f"Size: {mooie_maat(st.st_size)}"))
        if st is not None:
            from datetime import datetime
            wanneer = datetime.fromtimestamp(st.st_mtime).strftime("%d-%m-%Y %H:%M")
            regels.append(t(f"Gewijzigd: {wanneer}", f"Modified: {wanneer}"))
        d = VraagDialoog(self, pad.name or drive_title(pad) or str(pad), "\n".join(regels), t("Sluiten", "Close"))
        d.nee.hide()   # alleen kijken: één knop
        d.exec()
        self.focus_terug()

    def focus_terug(self) -> None:
        """Na een vraag of menu: de focus terug op de tegels (C-08). Anders zette Qt hem op het eerste wat het
        vond, de knop 'Thuis' in het pad, met een rode rand eromheen."""
        if self.in_computer:
            return
        doel = self.stapel.currentWidget()
        if doel in (self.lijst, self.details, self.kolommen, self.leeg):
            # Een lege map heeft geen tegels: dan het lege vlak zelf (dat kan de focus hebben, zie venster).
            doel.setFocus(Qt.FocusReason.OtherFocusReason)

    # ------------------------------------------- kopiëren en plakken
    def _naar_klembord(self, knip: bool) -> None:
        paden = self.gekozen()
        if not paden or not self.in_folder:
            return
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(p)) for p in paden])
        data.setData("application/x-kde-cutselection", b"1" if knip else b"0")
        regels = ["cut" if knip else "copy"] + [QUrl.fromLocalFile(str(p)).toString(QUrl.ComponentFormattingOption.FullyEncoded)
                                              for p in paden]   # GTK leest spaties alleen als %20
        data.setData("x-special/gnome-copied-files", "\n".join(regels).encode())
        zet_op_klembord(data)
        n = len(paden)
        self.melding.toon(t(f"{n} {'ding' if n == 1 else 'dingen'} {'geknipt' if knip else 'gekopieerd'}. Ga naar een map en kies Plakken.",
                            f"{n} {'item' if n == 1 else 'items'} {'cut' if knip else 'copied'}. Go to a folder and choose Paste."))

    def kopieer(self) -> None:
        self._naar_klembord(False)

    def kopieer_pad(self, paden: list[Path]) -> None:
        """Windows' "Copy as path": the full path as text (one per line), to paste in a terminal, a chat or a
        dialog. No quotes, unlike Windows: on Linux a path with spaces gets them when you paste it in a terminal."""
        if not paden:
            return
        QApplication.clipboard().setText("\n".join(str(p) for p in paden))
        self.melding.toon(t("Het pad staat op het klembord." if len(paden) == 1 else "De paden staan op het klembord.",
                            "The path was copied." if len(paden) == 1 else "The paths were copied."))

    def knip(self) -> None:
        self._naar_klembord(True)

    def klembord_heeft_bestanden(self) -> bool:
        data = QApplication.clipboard().mimeData()
        # Alleen als er nog iets van bestaat: na knippen en plakken in een ander venster zijn de bestanden weg,
        # dan geen 'Plakken' meer dat niets doet (U120).
        return bool(data and data.hasUrls() and any(u.isLocalFile() and (Path(u.toLocalFile()).exists() or
                                                                          Path(u.toLocalFile()).is_symlink())
                                                    for u in data.urls()))

    def plak(self) -> None:
        if not self.in_folder or not self.klembord_heeft_bestanden():
            return
        if self.klus and self.klus.isRunning():
            # Niet stil niets doen (U521).
            self.melding.toon(t("Even wachten: er loopt nog iets (kopiëren of weggooien).",
                                "One moment: something is still busy (copying or deleting)."), "let_op")
            return
        data = QApplication.clipboard().mimeData()
        bronnen = [Path(u.toLocalFile()) for u in data.urls() if u.isLocalFile() and Path(u.toLocalFile()).exists()]
        knip = bytes(data.data("application/x-kde-cutselection")).strip() == b"1" or \
            bytes(data.data("x-special/gnome-copied-files")).startswith(b"cut")
        if not bronnen:
            return
        self._start_klus(bronnen, self.huidig, knip)

    def _start_klus(self, bronnen: list[Path], doelmap: Path, knip: bool, klembord: bool = True) -> None:
        """Kopiëren of verplaatsen op de achtergrond, met een melding per stap (klembord: het kwam van Plakken).

        First, here in the window, the question about names that are already there (Replace, Skip, Keep both):
        the job runs in its own thread and only carries out the answers (bugos_files_move.ask_clashes)."""
        choices = self.ask_clashes(bronnen, doelmap, knip)
        if choices is None:
            return   # the user closed the question: nothing happens
        if self.klus and self.klus.isRunning():
            # Another job started while the question was open (another drop, another paste).
            self.melding.toon(t("Even wachten: er loopt nog iets (kopiëren of weggooien).",
                                "One moment: something is still busy (copying or deleting)."), "let_op")
            return
        if bronnen and all(choices.get(b) == SKIP for b in bronnen):
            self.melding.toon(t("Niets gedaan: je hebt alles overgeslagen.", "Nothing done: you skipped everything."))
            return
        self.klus = Klus(bronnen, doelmap, knip, choices)
        klus = self.klus
        # Met een knop 'Stoppen': wat al klaar is blijft, wat half was wordt weggehaald (U104).
        # Alleen over 'de stick' praten als er een stick bij is (U121): tussen twee interne schijven gewoon 'opslaan'.
        met_stick = op_losse_schijf(doelmap) or any(op_losse_schijf(b) for b in bronnen)
        def stoppen() -> None:
            # Het bestand dat bezig is, moet nog even worden afgemaakt of weggehaald: zeg dat, anders trek je de stick eruit (U116).
            klus.stop()
            if klus.gestopt:
                self.melding.toon(t("Stoppen… Haal de stick er nog niet uit.", "Stopping… Do not unplug the stick yet.")
                                  if met_stick else t("Stoppen…", "Stopping…"), seconden=0)   # (U145)

        def show_progress(*_a) -> None:
            # Which item, and for a real copy also the bytes and the time left (bugos_files_move.progress_text).
            if klus.gestopt:
                return   # after Stop a late message must not bring the button back (U116)
            i, n = klus.step
            self.melding.toon(progress_text(knip, i, n, klus.bytes_done, klus.bytes_total, klus.seconds_busy()),
                              knop=t("Stoppen", "Stop"), actie=stoppen, seconden=0)

        self.klus.voortgang.connect(show_progress)
        self.klus.bytes_progress.connect(show_progress)
        self.klus.wegschrijven.connect(lambda: self.melding.toon(
            t("Bezig met wegschrijven… Haal de stick er nog niet uit.", "Writing to the stick… Do not unplug it yet.")
            if met_stick else t("Bezig met opslaan…", "Saving…"), seconden=0))
        self.klus.klaar.connect(lambda gelukt, fout: self._klus_klaar(gelukt, fout, knip, klus.achter, klembord, klus))
        self.klus.start()

    # ---------------------------------------------- slepen en loslaten
    def slepen(self, e, waar) -> bool:
        """Iets uit een ander venster (of uit deze map) hierheen gesleept. Like Windows: on the same drive it moves,
        to another drive it copies; Shift always moves, Ctrl always copies (bugos_files_move.drop_moves). While you
        drag, the cursor says which, and a folder tile under the mouse lights up: dropped there, it goes in that
        folder. Geeft True als wij het afhandelen.
        Bij binnenkomen altijd aannemen (ook boven het bestand dat je sleept): Qt stuurt anders de rest van het slepen
        niet meer, en kon je een bestand nooit op een map in hetzelfde venster loslaten. Per beweging zeggen of het
        hier kan (U519)."""
        if self.in_prullenbak or self.in_computer:
            return False
        info = self.dragged_sources(e)
        if info is None:
            return False
        bronnen, van_internet = info
        if e.type() == QEvent.Type.DragEnter:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
            return True
        # The System drive level is no folder to drop in: only its tiles are (Users, Programs, System), each the real
        # folder behind it, with the same rules as any folder (you may not write there, so normally not).
        doelmap, tile = (None if self.in_drive else self.huidig), None
        view = next((v for v in (self.lijst, self.details) if waar is v.viewport()), None)
        if view is not None:
            index = view.indexAt(e.position().toPoint())
            pad = Path(index.data(PAD_ROL)) if index.isValid() and index.data(PAD_ROL) else None
            if pad and pad.is_dir() and pad not in bronnen:
                doelmap = tile = pad

        def highlight(on: bool) -> None:
            if view is not None:
                self.highlight_tile(view, tile if on else None)

        # Same rules for a tile, the sidebar and the path at the top (bugos_files_move.drop_on). That is also where
        # the drop is always answered with 'copy', even when we move (we move it ourselves).
        return self.drop_on(e, bronnen, van_internet, doelmap, highlight)

    def _klus_klaar(self, gelukt: int, fout: str, knip: bool, achter: list | None = None,
                    klembord: bool = True, klus=None) -> None:
        gestopt = bool(klus and klus.gestopt)
        hernoemd = klus.hernoemd if klus else 0
        skipped = getattr(klus, "skipped", 0)
        placed = list(getattr(klus, "placed", []) or [])
        trashed = list(getattr(klus, "trashed", []) or [])
        if placed or trashed:
            # Undo (Ctrl+Z, or the button below) takes this job back: always the last thing you did, so an earlier
            # delete can no longer be undone from here (Windows does the same).
            self.last_job = JobRecord(knip, placed, trashed)
            self.laatst_weg = []
        if gestopt:
            self.melding.toon(t(f"Gestopt. {gelukt} {'ding' if gelukt == 1 else 'dingen'} {'verplaatst' if knip else 'gekopieerd'}; "
                                "wat half was, is weggehaald.",
                                f"Stopped. {gelukt} {'item' if gelukt == 1 else 'items'} {'moved' if knip else 'copied'}; "
                                "what was half done has been removed.") + (f" {fout}" if fout else ""), "let_op", seconden=0)
        elif fout:
            # Wilde je al sluiten (en liep je weg), dan blijft de fout staan tot je hem ziet.
            self.melding.toon(t(f"Niet alles lukte: {fout}", f"Not everything worked: {fout}"), "fout",
                              seconden=0 if self.sluit_na_klus else 12)
        elif achter:  # bijv. een naam met ':' op een USB-stick: de rest staat er wel
            self.melding.toon(achter_uitleg(achter, knip), "let_op", seconden=0)
        else:
            extra = t(f" {hernoemd} {'bestond' if hernoemd == 1 else 'bestonden'} hier al en {'kreeg' if hernoemd == 1 else 'kregen'} "
                      "(2) achter de naam.",
                      f" {hernoemd} already existed here and got (2) after the name.") if hernoemd else ""   # U106
            if skipped:
                extra += t(f" {skipped} overgeslagen.", f" {skipped} skipped.")
            can_undo = bool(placed or trashed)   # something to undo: with a button, like after deleting
            self.melding.toon(t(f"Klaar: {gelukt} {'ding' if gelukt == 1 else 'dingen'} {'verplaatst' if knip else 'gekopieerd'}.",
                                f"Done: {gelukt} {'item' if gelukt == 1 else 'items'} {'moved' if knip else 'copied'}.") + extra,
                              "let_op" if hernoemd else "goed", knop=t("Ongedaan maken", "Undo") if can_undo else "",
                              actie=self.ongedaan if can_undo else None,
                              seconden=12 if hernoemd else 10 if can_undo else 4)
        if knip and klembord and not gestopt:
            # Alleen ons eigen knippen wissen: kopieerde je intussen iets anders, dan blijft dat staan (U107).
            kb = QApplication.clipboard()
            if kb is not None and _ONS_KLEMBORD and (kb.ownsClipboard() or kb.mimeData() is _ONS_KLEMBORD[0]):
                kb.clear()
        if hasattr(self, "ververs_plak"):
            self.ververs_plak()   # na knippen en plakken: geen dode 'Plakken'-knop
        if self.sluit_na_klus:
            if fout or achter or gestopt:
                self.sluit_na_klus = False  # niet alles lukte: dat moet je kunnen lezen, dus het venster blijft open
            else:
                QTimer.singleShot(0, self.close)

    # ------------------------------------------------------------ vragen
    def vraag_tekst(self, titel: str, vraag: str, tekst: str, ok: str = "", kies_tot: int | None = None) -> str | None:
        """De gedeelde BugOS-vraag (bugos_ui.vraag_tekst). kies_tot: alleen het begin kiezen (de naam zonder .odt),
        zoals in Windows (U507). None als je annuleert."""
        antwoord = _vraag_tekst(self, titel, vraag, tekst, ok=ok or t("OK", "OK"), kies_tot=kies_tot)
        self.focus_terug()   # (C-08)
        return antwoord.strip() if antwoord is not None else None

    def naam_fout(self, e: OSError) -> str:
        """Waarom een naam niet kon, in gewone woorden (niet 'Invalid argument') (U508)."""
        if e.errno in NAAM_FOUTEN:
            if e.errno == errno.ENAMETOOLONG:
                return t("de naam is te lang", "the name is too long")
            return t("de naam heeft een teken dat deze schijf niet kent (zoals : ? * of \")",
                     "the name has a character this drive does not allow (like : ? * or \")")
        if e.errno in RECHTEN_FOUTEN:
            return t("je mag hier niets veranderen", "you may not change anything here")
        if e.errno == errno.ENOSPC:
            return t("de schijf is vol", "the drive is full")
        return e.strerror or t("er ging iets mis", "something went wrong")

    def vraag_ja(self, titel: str, tekst: str, ja: str) -> bool:
        """Iets dat je niet ongedaan maakt (wissen, de prullenbak legen): Enter uit gewoonte doet dan niets."""
        ja_ = _vraag_ja(self, titel, tekst, ja, enter_is_nee=True)
        self.focus_terug()   # (C-08)
        return ja_

    # ------------------------------------------- naam, map, weggooien
    def hernoem(self) -> None:
        paden = self.gekozen()
        if len(paden) != 1 or not self.in_folder:
            return
        oud = paden[0]
        verborgen_ext = not oud.is_dir() and toon_naam(oud.name, False) != visible_name(oud.name)
        nieuw = self.vraag_tekst(t("Naam wijzigen", "Rename"), t("Nieuwe naam:", "New name:"), oud.name,
                                 ok=t("Naam wijzigen", "Rename"), kies_tot=len(oud.stem) if oud.suffix and not oud.is_dir() else None)
        if not nieuw or nieuw == oud.name:
            return
        # De tegel laat 'Recept' zien zonder '.odt': typ je 'Taart', dan wordt het 'Taart.odt', niet een bestand
        # zonder soort (U507).
        # Eerst controleren, dan pas de extensie erbij: anders werd '..' het verborgen '...odt' (U515).
        if "/" in nieuw or nieuw.strip(".") == "":
            self.melding.toon(t("Een naam mag geen / bevatten en niet alleen uit punten bestaan.",
                                "A name cannot contain / or be only dots."), "fout")
            return
        # 'Taart v1.2' of 'Brief Dr. Jansen' hebben ook een punt, maar geen echte extensie: dan ook .odt erbij (U515).
        # Maar een echte andere extensie die je zelf typt (.html, .sh, .json) laten we staan (U527).
        nieuwe_ext = Path(nieuw).suffix
        echte_ext = bool(nieuwe_ext) and nieuwe_ext.lower() in VERBERG_EXT or \
            (1 < len(nieuwe_ext) <= 6 and nieuwe_ext[1:].isalnum() and not nieuwe_ext[1:].isdigit())
        if verborgen_ext and not echte_ext:
            nieuw += oud.suffix
            if nieuw == oud.name:
                return
        doel = oud.with_name(nieuw)
        # Op een USB-stick (FAT/exFAT) zijn Foto.JPG en Foto.jpg hetzelfde bestand: dan is het
        # alleen andere hoofdletters, en dat mag gewoon.
        try:
            alleen_hoofdletters = nieuw.lower() == oud.name.lower() and doel.exists() and oud.samefile(doel)
        except OSError:
            alleen_hoofdletters = False
        if (doel.exists() or doel.is_symlink()) and not alleen_hoofdletters:  # ook een kapotte snelkoppeling niet overschrijven
            self.melding.toon(t(f"Er staat al iets met de naam '{nieuw}'.", f"Something named '{nieuw}' already exists."), "fout")
            return
        try:
            oud.rename(doel)
            self.last_job, self.laatst_weg = JobRecord(True, [(oud, doel)]), []   # Undo is about this from now on
        except OSError as e:
            reden = self.naam_fout(e)
            self.melding.toon(t(f"Naam wijzigen lukte niet: {reden}.", f"Rename failed: {reden}."), "fout")

    def nieuwe_map(self) -> None:
        if not self.in_folder:
            return
        naam = self.vraag_tekst(t("Nieuwe map", "New folder"), t("Naam van de map:", "Folder name:"),
                                t("Nieuwe map", "New folder"), ok=t("Maken", "Make"))
        if not naam:
            return
        if "/" in naam or naam in (".", ".."):   # '.' maakte een map naast deze, '..' een verborgen map (U509)
            self.melding.toon(t("Een naam mag geen / bevatten en niet alleen uit punten bestaan.",
                                "A name cannot contain / or be only dots."), "fout")
            return
        doel = vrije_naam(self.huidig / naam)
        try:
            doel.mkdir()
            self.last_job, self.laatst_weg = JobRecord(False, made=doel), []
            QTimer.singleShot(300, lambda: self.selecteer(doel))
        except OSError as e:
            reden = self.naam_fout(e)
            self.melding.toon(t(f"De map maken lukte niet: {reden}.", f"Could not make the folder: {reden}."), "fout")

    def nieuw_tekstbestand(self) -> None:
        """Een leeg tekstbestand, zoals Nieuw > Tekstdocument in Windows (C-02). Eerst de naam, met 'Nieuw
        tekstbestand' al gekozen (zonder .txt), zodat je meteen een eigen naam typt; Annuleren maakt niets. Typ je
        geen soort, dan komt er .txt achter (de tegel laat .txt niet zien). Bestaat de naam al, dan '(2)' erachter:
        nooit een bestaand bestand leegmaken."""
        if not self.in_folder:
            return
        standaard = t("Nieuw tekstbestand", "New text file")
        naam = self.vraag_tekst(t("Nieuw tekstbestand", "New text file"), t("Naam van het bestand:", "File name:"),
                                f"{standaard}.txt", ok=t("Maken", "Make"), kies_tot=len(standaard))
        if not naam:
            return
        if "/" in naam or naam.strip(".") == "":
            self.melding.toon(t("Een naam mag geen / bevatten en niet alleen uit punten bestaan.",
                                "A name cannot contain / or be only dots."), "fout")
            return
        if not Path(naam).suffix:
            naam += ".txt"
        doel = vrije_naam(self.huidig / naam)
        try:
            # 'x': alleen maken als hij er nog niet is (ook als er intussen iets met die naam kwam).
            with open(doel, "x", encoding="utf-8"):
                pass
            self.last_job, self.laatst_weg = JobRecord(False, made=doel), []
            QTimer.singleShot(300, lambda: self.selecteer(doel))
        except OSError as e:
            reden = self.naam_fout(e)
            self.melding.toon(t(f"Het bestand maken lukte niet: {reden}.", f"Could not make the file: {reden}."),
                              "fout")

    def weggooien(self) -> None:
        if not self.in_folder:   # the trash has Empty; the System drive level is a view of the drive
            return
        # Wat al weg is (twee keer snel op Delete), niet nog eens: anders leek het 'op een andere schijf' (U337).
        paden = [p for p in self.gekozen() if os.path.lexists(p)]
        if not paden:
            return
        # A folder with another drive open in it is not deleted (naar_prullenbak says why): no question about that one.
        places = open_places()
        ver = [p for p in paden if not zelfde_schijf(p, thuis()) and not drives_inside(p, places)]
        if ver and self.klus and self.klus.isRunning():
            # Eerst kijken, dan pas vragen: anders zeg je 'Ja' en gebeurt er niets (U119).
            self.melding.toon(t("Even wachten: er loopt nog iets (kopiëren of weggooien).",
                                "One moment: something is still busy (copying or deleting)."), "let_op")
            return
        if ver:
            if not self.vraag_ja(t("Echt weggooien?", "Really delete?"),
                                 t("Dit staat op een USB-stick of een andere schijf. Weggooien kan daar niet ongedaan "
                                   "worden. Echt weggooien?",
                                   "This is on a USB stick or another drive. Deleting there cannot be undone. "
                                   "Really delete?"),
                                 t("Weggooien", "Delete")):
                return
        weg, fout = [], ""
        for p in paden:
            if p in ver:
                continue   # die gaan hieronder op de achtergrond
            try:
                weg.append(naar_prullenbak(p))
            except OSError as e:
                fout = e.strerror or str(e)
        self.laatst_weg = weg
        self.last_job = None   # Undo is about the last thing you did: this delete, not an earlier move
        if ver:
            self.klus = Weggooien(ver)
            self.melding.toon(t("Bezig met weggooien…", "Deleting…"), seconden=0)
            self.klus.klaar.connect(lambda n, f, eerder=fout, bak=len(weg): self._weg_klaar(n, f or eerder, bak))
            self.klus.start()
            return
        if fout:
            self.melding.toon(t(f"Niet alles kon weg: {fout}", f"Not everything could be deleted: {fout}"), "fout")
        elif weg:
            n = len(weg)
            self.melding.toon(t(f"{n} {'ding' if n == 1 else 'dingen'} naar de prullenbak.", f"{n} {'item' if n == 1 else 'items'} moved to the trash."),
                              knop=t("Ongedaan maken", "Undo"), actie=self.ongedaan, seconden=10)

    def _weg_klaar(self, n: int, fout: str, in_bak: int = 0) -> None:
        # Alleen verversen als je nog in dezelfde map bent (niet in Deze computer of de prullenbak), en dan zonder
        # je keuze, zoekterm en plek kwijt te raken: de lijst houdt de map zelf al in de gaten (U118).
        if fout:
            self.melding.toon(t(f"Niet alles kon weg: {fout}", f"Not everything could be deleted: {fout}"), "fout",
                              seconden=0 if self.sluit_na_klus else 12)
            self.sluit_na_klus = False
        elif in_bak:   # een deel ging naar de prullenbak: dat kan nog terug (U119)
            self.melding.toon(t(f"{n} weggegooid, {in_bak} naar de prullenbak.", f"{n} deleted, {in_bak} moved to the trash."),
                              knop=t("Ongedaan maken", "Undo"), actie=self.ongedaan, seconden=10)
        else:
            self.melding.toon(t(f"{n} {'ding' if n == 1 else 'dingen'} weggegooid.", f"{n} {'item' if n == 1 else 'items'} deleted."), "goed")
        if not fout:
            if self.sluit_na_klus:
                QTimer.singleShot(0, self.close)

    def ongedaan(self) -> None:
        """Undo (Ctrl+Z, or the button in the message): the last delete back from the trash, or the last move or
        copy taken back (bugos_files_move.undo_job)."""
        if not self.laatst_weg:
            if self.last_job is not None:
                self.undo_job()
            else:
                self.melding.toon(t("Er is niets om ongedaan te maken.", "There is nothing to undo."))
            return
        mislukt = 0
        for bestand, info in self.laatst_weg:
            try:
                terugzetten(bestand, info)
            except OSError:
                mislukt += 1
        self.laatst_weg = []
        if mislukt:
            self.melding.toon(t(f"{mislukt} {'ding kon' if mislukt == 1 else 'dingen konden'} niet terug. "
                                "Kijk in de prullenbak.",
                                f"{mislukt} {'item' if mislukt == 1 else 'items'} could not be restored. "
                                "Look in the trash."), "fout")
        else:
            self.melding.toon(t("Teruggezet.", "Restored."), "goed")

    # ------------------------------------------------------ prullenbak
    def zet_terug(self) -> None:
        if not self.in_prullenbak:
            return
        sel = [i for i in self.lijst.selectionModel().selectedIndexes() if i.column() == 0]   # (U506)
        n = mislukt = 0
        for i in sel:
            try:
                terugzetten(Path(i.data(PAD_ROL)), Path(i.data(INFO_ROL)))
                n += 1
            except OSError:
                mislukt += 1
        self.open_prullenbak(geschiedenis=False)
        if mislukt:
            self.melding.toon(t(f"{n} teruggezet, {mislukt} {'lukte' if mislukt == 1 else 'lukten'} niet "
                                "(is de plek waar het stond er nog, en mag je daar schrijven?).",
                                f"{n} restored, {mislukt} could not be restored "
                                "(does the original place still exist, and may you write there?)."), "fout")
        elif n:
            self.melding.toon(t(f"{n} {'ding' if n == 1 else 'dingen'} teruggezet.", f"{n} {'item' if n == 1 else 'items'} restored."), "goed")

    def leegmaken(self) -> None:
        if self.vraag_ja(t("Prullenbak leegmaken?", "Empty the trash?"),
                         t("Alles in de prullenbak wordt echt weggegooid. Dit kan niet ongedaan worden.",
                           "Everything in the trash will be deleted for good. This cannot be undone."),
                         t("Leegmaken", "Empty")):
            mislukt = prullenbak_legen()
            # Blijf waar je was (U077): ook vanaf 'Deze computer' > Ruimte maken, waar Terug anders verkeerd ging.
            if self.in_prullenbak:
                self.open_prullenbak(geschiedenis=False)
            elif self.in_computer:
                self.grootste_tijd = -1e9   # de prullenbak in 'Wat de meeste ruimte inneemt' opnieuw tellen
                self.vul_computer()
            if mislukt:
                self.melding.toon(t(f"{mislukt} {'ding kon' if mislukt == 1 else 'dingen konden'} niet weg. "
                                    f"{'Het staat' if mislukt == 1 else 'Ze staan'} nog in de prullenbak.",
                                    f"{mislukt} {'item' if mislukt == 1 else 'items'} could not be deleted. "
                                    f"{'It is' if mislukt == 1 else 'They are'} still in the trash."), "fout")
            else:
                self.melding.toon(t("De prullenbak is leeg.", "The trash is empty."), "goed")


_ONS_KLEMBORD: list[QMimeData] = []  # wat wij zelf op het klembord hebben gezet


def zet_op_klembord(data: QMimeData) -> None:
    _ONS_KLEMBORD[:] = [data]
    QApplication.clipboard().setMimeData(data)


def laat_klembord_los() -> None:
    """Wat wij op het klembord zetten, ruimen we zelf op voordat het programma stopt.

    Anders ruimt Qt het pas op als Python al weg is, en dan crasht het programma bij het
    afsluiten. De klembordbeheerder van KDE heeft het al bewaard, dus plakken kan daarna nog.
    """
    klembord = QApplication.clipboard()
    if klembord is None or not _ONS_KLEMBORD:
        return
    try:
        nog_van_ons = klembord.ownsClipboard() or klembord.mimeData() is _ONS_KLEMBORD[0]
    except RuntimeError:
        nog_van_ons = False
    _ONS_KLEMBORD.clear()
    if nog_van_ons:
        klembord.clear()
