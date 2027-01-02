"""BugOS Instellingen: de pagina's Updates, Gamen en programmeren, en Over deze computer (met wat ze over het
systeem vragen).
"""

from __future__ import annotations

import json
import os
import platform
import re
import socket
import subprocess
from pathlib import Path

import bugos_anticheat as ac
import bugos_config as bi
import bugos_display_hdr as hdr
import bugos_game_profiles as gp
import bugos_game_settings as gs
import bugos_hdr_games as hg
import bugos_reset
import bugos_settings_dependencies as deps
import bugos_update_details as ud
import bugos_update_progress as up
from bugos_base import note_text
from bugos_hardware import installed_memory
from bugos_pages import logo_icoon
from bugos_ui import (K, Chip, Groep, Kaart, Knop, Rij, bestaat, disk_full, draai, for_once, label, lijn, lijn_icoon, sectie, start, t,
                      vraag_ja, zet_label_icoon)
from bugos_settings_onderdelen import (Blad, Keuzes, beta_next_to, beta_row, in_order, in_own_thread, log_hidden, op_achtergrond,
                                       schuifje, tegelijk)
from bugos_settings_shortcuts import ShortcutChip, show_keys
from bugos_settings_updates import VOORBEELD_NOTES, ChangesList, UpdateProgress, current_notes
from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtGui import QActionGroup, QResizeEvent
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMenu, QVBoxLayout, QWidget


# ============================================================== toestand ===

def status_van(script: str, *voor: str) -> bool:
    """Vraag een bugos-script of iets aan staat."""
    if bi.VOORBEELD:
        # (The start-up menu is hidden by default: its switch is off in pictures and tests.)
        # ('Let calls through during game mode' is on by default.)
        # (Game mode: what the preview has, so the lines about settings it overrides can be shown.)
        return (script in ("bugos-updates", "bugos-panel", "bugos-schil") and voor != ("startup-menu",)) or \
            (script, voor) == ("bugos-game-mode", ("calls",)) or \
            ((script, voor) == ("bugos-game-mode", ()) and bool(bi._VB.get("game_mode", False))) or \
            ((script, voor) == ("bugos-light-mode", ()) and bool(bi._VB.get("light_mode", False)))
    if not bestaat(script):
        return False
    # draai() vangt de uitvoer op (geen terminal): bugos-updates geeft dan het ene woord, geen zin voor mensen (A-15).
    _, uit = draai(script, *voor, "status", timeout=5)
    return uit.strip().endswith(("aan", "auto"))


def zet_script(script: str, aan: bool, aan_woord: str = "aan", uit_woord: str = "uit") -> None:
    if not bi.VOORBEELD:
        start(script, aan_woord if aan else uit_woord)


def op_live_stick() -> bool:
    """Draait BugOS vanaf de USB-stick om te proberen (niet geïnstalleerd)? Dan kun je niet updaten (U093)."""
    try:
        return "rd.live.image" in Path(os.environ.get("BUGOS_CMDLINE", "/proc/cmdline")).read_text().split()
    except OSError:
        return False


VOORBEELD_VERSIE = "44.20261110"


def versie() -> str:
    if bi.VOORBEELD:   # foto's en tests: een echte versie, niet die van de computer waarop ze draaien
        return VOORBEELD_VERSIE
    try:
        return json.loads(Path("/usr/share/bugos/image-info.json").read_text())["versie"]
    except (OSError, ValueError, KeyError):
        return os.environ.get("BUGOS_VERSIE", "")


def mooie_versie(v: str) -> str:
    """'44.20261209' or '44.20261209.0' -> '2026.12.9', the way BugOS names its versions. Anything else stays."""
    m = re.match(r"^(?:\d+\.)?(20\d\d)(\d\d)(\d\d)", v or "")
    return f"{m.group(1)}.{int(m.group(2))}.{int(m.group(3))}" if m else (v or "")


VOORBEELD_NIEUW, VOORBEELD_VORIGE = "44.20261209", "44.20261124"


def versies() -> tuple[str | None, str | None]:
    """(new, previous): a newer BugOS that waits for a restart, and the older one you can go back to.
    From 'rpm-ostree status' (no password needed); None where there is none or we cannot tell."""
    if bi.VOORBEELD:
        return VOORBEELD_NIEUW, VOORBEELD_VORIGE
    if not bestaat("rpm-ostree"):
        return None, None
    code, uit = draai("rpm-ostree", "status", "--json", timeout=15)
    try:
        deploys = json.loads(uit).get("deployments", []) if code == 0 else []
    except ValueError:
        deploys = []
    nu = next((d for d in deploys if d.get("booted")), None)
    if nu is None:
        return None, None
    tijd = nu.get("timestamp") or 0
    # Only the deployment on top starts next time. A newer one further down is the version you went back from (the
    # rollback entry): it does not wait for a restart, and 'Update now' must stay available (as 'bugos-updates zoek').
    top = deploys[0]
    nieuw = top.get("version") if not top.get("booted") and (top.get("timestamp") or 0) > tijd else None
    vorige = next((d.get("version") for d in deploys if not d.get("booted") and (d.get("timestamp") or 0) < tijd), None)
    return nieuw, vorige


def nieuw_notes(versie_nieuw: str | None) -> dict | None:
    """What is in the version that waits for a restart: the changes.json inside it, or else the label the update
    server gave for that version (the last check). None when neither is there."""
    status = ud.read_status()
    pending = next((d for d in ud.deployments(status) if d["role"] == "pending"), None)
    return ud.deployment_notes(pending) or ud.available_notes(versie_nieuw)


VOORBEELD_ZOEK = ("bij", "")


def zoek_update() -> tuple[str, str]:
    """Is there a newer BugOS? ('bugos-updates zoek', no password needed.) Gives (word, extra):
    ('klaar', version) downloaded and waiting for a restart; ('nieuw', version) on the update server; ('bij', '');
    ('dienst', details) the update service does not start; ('offline', ''); ('server', details); ('onbekend', '')."""
    if bi.VOORBEELD:
        return VOORBEELD_ZOEK
    if not bestaat("bugos-updates"):
        return "onbekend", ""
    try:
        r = subprocess.run(["bugos-updates", "zoek"], capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError):
        return "onbekend", ""
    woorden = (r.stdout.strip().splitlines() or [""])[-1].split(maxsplit=1)
    woord = woorden[0] if woorden else ""
    if woord in ("klaar", "nieuw"):
        return woord, woorden[1].strip() if len(woorden) > 1 else ""
    if woord in ("bij", "offline"):
        return woord, ""
    if woord in ("dienst", "server"):
        return woord, r.stderr.strip()
    return "onbekend", r.stderr.strip()


# What rpm-ostree says when its own service (rpm-ostreed) does not start. Then it is not the internet, and not the
# update server: 'error: Loading sysroot: exit status 1', 'Job for rpm-ostreed.service failed' (VM test 2026-12-12).
DIENST_STUK = ("loading sysroot", "rpm-ostreed.service", "org.projectatomic.rpmostree1", "failed to activate service",
               "error: connecting to daemon", "could not connect to the daemon")


def dienst_tekst() -> str:
    return t("De updatedienst start niet. Start de computer opnieuw op en probeer het nog eens.",
             "The update service doesn't start. Restart the computer and try again.")


def systeem_info() -> list[tuple[str, str]]:
    """Gegevens voor 'Over deze computer', in gewone taal."""
    info: list[tuple[str, str]] = [(t("BugOS-versie", "BugOS version"), versie() or "?")]
    if bi.VOORBEELD:   # dezelfde regels als echt, met geloofwaardige gegevens (niet de computer van de foto)
        return info + [(t("Processor", "Processor"), "Intel Core i5-1235U"), (t("Geheugen", "Memory"), "16 GB"),
                       (t("Opslag", "Storage"), t("180 GB vrij van 256 GB", "180 GB free of 256 GB")),
                       (t("Naam van deze computer", "Computer name"), "bugie-laptop"),
                       (t("Linux-kern", "Linux kernel"), "6.17.7-300.fc44.x86_64")]
    try:
        for regel in Path("/proc/cpuinfo").read_text().splitlines():
            if regel.startswith("model name"):
                info.append((t("Processor", "Processor"), regel.split(":", 1)[1].strip()))
                break
    except OSError:
        pass
    if memory := installed_memory():
        info.append((t("Geheugen", "Memory"), f"{memory} GB"))
    try:
        st = os.statvfs(str(Path.home()))
        vrij = st.f_bavail * st.f_frsize / 1000**3
        totaal = st.f_blocks * st.f_frsize / 1000**3
        info.append((t("Opslag", "Storage"),
                     t("{vrij} GB vrij van {totaal} GB", "{vrij} GB free of {totaal} GB").format(
                         vrij=round(vrij), totaal=round(totaal))))
    except OSError:
        pass
    # Wat 'hostname' zegt, maar zonder een programma te starten (dit gebeurt terwijl de pagina gebouwd wordt).
    naam = socket.gethostname().strip()
    if naam:
        info.append((t("Naam van deze computer", "Computer name"), naam))
    info.append((t("Linux-kern", "Linux kernel"), platform.release()))
    return info


def kan_terug() -> bool | None:
    """Is er een versie om naar terug te gaan? True, False, of None als we het niet weten (dan gewoon vragen).
    Zonder wachtwoord: 'bugos-updates kan-terug' leest alleen rpm-ostree status (B-24)."""
    if bi.VOORBEELD:
        return True
    if not bestaat("bugos-updates"):
        return None
    code, _ = draai("bugos-updates", "kan-terug", timeout=30)
    return True if code == 0 else False if code == 3 else None


# Wat rpm-ostree zegt als de updateserver (de registry) deze versie niet kent of niet wil geven: het internet werkt
# dan wél. Bijv. 'unable to retrieve auth token: invalid username/password: unauthorized' voor een image met een tag
# die er niet (meer) is, of 'manifest unknown' (B-01).
SERVER_WEIGERT = ("unauthorized", "manifest unknown", "name unknown", "denied:", "authentication required",
                  "invalid username/password", "status 404", "status code 404", "statuscode 404")
# Wat rpm-ostree, skopeo of curl zeggen als er geen internet is.
GEEN_INTERNET = ("could not resolve", "temporary failure in name resolution", "name or service not known",
                 "network is unreachable", "no route to host", "connection timed out", "i/o timeout",
                 "no such host", "connection refused", "tls handshake timeout")


def online() -> bool | None:
    """Werkt het internet? (NetworkManager kijkt zelf even: 'full' = ja.) None als we het niet weten: also 'unknown'
    with a default route, when NetworkManager's connectivity check is off (Privacy and security), see bi.online_from."""
    if not bestaat("nmcli"):
        return None
    code, uit = draai("nmcli", "-t", "networking", "connectivity", "check", timeout=15)
    if code != 0 or not uit.strip():
        return None
    return bi.online_from(uit.strip().splitlines()[-1])


def update_fout(uit: str, internet: bool | None = None) -> str:
    """Waarom 'Nu updaten' niet lukte, in gewone woorden. Eerst stond hier altijd 'Ben je online?', ook als de computer
    gewoon online was maar de updateserver deze versie van BugOS niet kende: dan zocht je naar een internetprobleem
    dat er niet was (B-01). internet: wat online() zei (None = niet gevraagd of niet te weten)."""
    klein = uit.lower()
    if any(w in klein for w in DIENST_STUK):
        return dienst_tekst()
    if disk_full(uit):   # Een volle computer is geen 'ben je online?' (U411).
        return t("Er is niet genoeg ruimte op deze computer. Maak ruimte vrij en probeer het nog eens.",
                 "There isn't enough space on this computer. Free up space and try again.")
    # Een netwerkfout in de uitvoer, of NetworkManager zegt 'niet online': dan is het echt het internet.
    if internet is False or (internet is not True and any(w in klein for w in GEEN_INTERNET)):
        return t("Deze computer is niet online. Maak verbinding met internet en probeer het nog eens.",
                 "This computer isn't online. Connect to the internet and try again.")
    if any(w in klein for w in SERVER_WEIGERT):
        return t("De updateserver kent deze versie van BugOS niet.",
                 "The update server doesn't know this version of BugOS.")
    if internet is True:
        return t("Dat lukte niet. Probeer het later nog eens.", "Something went wrong. Try again later.")
    return t("Dat lukte niet. Controleer je internetverbinding en probeer het nog eens.",
             "Something went wrong. Check your internet connection and try again.")


def toon_details(ouder: QWidget, uit: str, heading: str = "") -> None:
    """What the update program said, to read or copy (for help on the forum, or for the developers)."""
    from PySide6.QtWidgets import QDialog, QPlainTextEdit
    regels = [r for r in uit.splitlines() if r.strip() and not r.startswith("bugos-")]
    venster = QDialog(ouder)
    venster.setWindowTitle(t("Details", "Details"))
    venster.resize(640, 360)
    lay = QVBoxLayout(venster)
    lay.addWidget(label(heading or t("Wat het updateprogramma zei:", "What the update program said:"), "sub"))
    vak = QPlainTextEdit("\n".join(regels[-60:]) or t("(niets)", "(nothing)"))
    vak.setReadOnly(True)
    lay.addWidget(vak, 1)
    rij = QHBoxLayout()
    kopieer = Knop(t("Kopiëren", "Copy"), "rand", "lijn:kopieer")
    kopieer.clicked.connect(lambda _c=False: QApplication.clipboard().setText(vak.toPlainText()))
    dicht = Knop(t("Sluiten", "Close"), "hoofd", "lijn:kruis")
    dicht.clicked.connect(venster.accept)
    rij.addStretch(1)
    rij.addWidget(kopieer)
    rij.addWidget(dicht)
    lay.addLayout(rij)
    venster.open()


def herstart() -> None:
    """Vraag netjes of je opnieuw wilt opstarten (het scherm van KDE: opgeslagen werk eerst)."""
    start("gdbus", "call", "--session", "--dest", "org.kde.LogoutPrompt", "--object-path", "/LogoutPrompt",
          "--method", "org.kde.LogoutPrompt.promptReboot")


# ======================================================= updates en meer ===

class Schakelaars:
    """Schakelaars voor bugos-scripts (game-modus, lichte stand, startmenu, ...), voor elke pagina die ze toont."""

    def schakel(self, script: str, *voor: str):
        """Een schakelaar voor een bugos-script (game-modus, lichte stand, startmenu, ...). Tijdens het omzetten op
        slot, en daarna opnieuw lezen wat er echt staat: lukte het niet (offline, Annuleren), dan springt hij terug
        (with a message, unless you cancelled it yourself), en snel aan-uit loopt niet door elkaar (U126)."""
        if not hasattr(self, "schakels"):
            self.schakels = {}
            self.onbekend: set = set()
            self.changes: dict = {}   # switch -> how often it was changed here
            self.asked = 0            # the last time that all of them were asked for
            deps.hub().changed.connect(self.follow_switches)
        # Hoe hij staat, vraagt ververs_schakels() op de achtergrond (bij het openen van de pagina). Eerst vroeg dit
        # het script hier, terwijl het venster gebouwd werd: zeven scripts (bugos-panel praat ook nog met Plasma)
        # voor je een venster zag. Tot het antwoord er is, staat de schakelaar op slot: niet omzetten voor we weten
        # hoe hij staat. (Voorbeeldstand: meteen, er draait niets.)
        bekend = bi.VOORBEELD
        schuif = schuifje(status_van(script, *voor) if bekend else False,
                          lambda aan: self.zet_schakel(script, voor, aan))
        self.schakels[(script, voor)] = schuif
        if not bekend:
            schuif.setEnabled(False)
            self.onbekend.add((script, voor))
        return schuif

    def zet_schakel(self, script: str, voor: tuple, aan: bool) -> None:
        game_mode = (script, voor) == ("bugos-game-mode", ())
        if bi.VOORBEELD:
            if game_mode:   # the preview remembers it, for the lines of the settings game mode overrides
                bi._VB["game_mode"] = aan
                deps.shared_changed()
            elif (script, voor) == ("bugos-light-mode", ()):   # and light mode, for Accessibility's animations
                bi._VB["light_mode"] = aan
                deps.shared_changed()
            return
        schuif = self.schakels[(script, voor)]
        schuif.setEnabled(False)
        self.onbekend.discard((script, voor))   # wat er na het omzetten staat, leest het omzetten zelf
        self.changes[(script, voor)] = self.changes.get((script, voor), 0) + 1

        def run_script() -> int:
            try:
                return subprocess.Popen([script, *voor, "aan" if aan else "uit"], stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, start_new_session=True).wait()
            except OSError:
                return 127

        def gelezen(stand, code: int) -> None:
            schuif.zet_stil(stand is True)
            schuif.setEnabled(True)
            if (stand is True) != aan and code != 126:   # 126 (pkexec): you closed the password window yourself
                self.melding.toon(t("Kan de instelling niet opslaan.", "Couldn't save the setting."), "fout")
            if game_mode or script == "bugos-light-mode":   # the lines of the settings they affect follow at once
                deps.shared_changed()

        # Los gestart (in een eigen draad die wacht), zodat sluiten van Instellingen bijvoorbeeld het klaarzetten
        # van de ontwikkelaarsmodus (5-10 minuten) niet afbreekt.
        in_own_thread(self, run_script, lambda code: op_achtergrond(self, lambda: status_van(script, *voor),
                                                                    lambda stand: gelezen(stand, code)))

    def follow_switches(self) -> None:
        """Something changed in ~/.config/bugos (game mode from the quick menu, or by a game that starts): the switches
        of the page you look at follow it."""
        if self.isVisible():
            self.ververs_schakels()

    def ververs_schakels(self) -> None:
        """Bij het openen van de pagina: lezen wat er nu echt aan staat (ook als het buiten Instellingen veranderde)."""
        schakels = dict(getattr(self, "schakels", {}))
        if not schakels or bi.VOORBEELD:
            return
        sleutels = list(schakels)
        self.asked = asked = self.asked + 1
        changes = dict(self.changes)

        def klaar(standen) -> None:
            if asked != self.asked:   # asked again since: that answer counts
                return
            for k in sleutels:
                eerste = k in self.onbekend
                # (niet midden in het omzetten, en geen antwoord van ervoor)
                if k in (standen or {}) and (eerste or schakels[k].isEnabled()) and changes.get(k) == self.changes.get(k):
                    schakels[k].zet_stil(standen[k] is True)
                if eerste:   # nu weten we hoe hij staat; ging het lezen mis, dan toch niet voor altijd op slot
                    self.onbekend.discard(k)
                    schakels[k].setEnabled(True)
        # Tegelijk: elk script kost een paar honderd ms (bash, en bugos-panel vraagt het ook nog aan Plasma).
        op_achtergrond(self, lambda: dict(zip(sleutels, tegelijk(*[lambda k=k: status_van(k[0], *k[1])
                                                                     for k in sleutels]))), klaar)

    def ververs(self) -> None:
        self.ververs_schakels()


class UpdatesPagina(Schakelaars, Blad):
    sleutel, icoon = "updates", "verversen"
    titel_nl, titel_en = "Updates", "Updates"
    uitleg_nl = "Updates en vorige versies van BugOS."
    uitleg_en = "Updates and previous versions of BugOS."
    zoekwoorden = ("update bijwerken versie terug vorige versie taakbeheer back-up hulp opstartmenu opstarten "
                   "updates update upgrade version roll back rollback previous version task manager backup help "
                   "start-up menu startup menu boot menu grub dual boot windows "
                   "herstel opnieuw instellen herinstalleren schone installatie alles wissen fabrieksinstellingen "
                   "recovery reset this pc reinstall clean install factory reset remove everything")

    bezig = False   # loopt "Nu updaten" of "Terug" nog?

    def bouw(self) -> None:
        if op_live_stick():
            g = self.kaart(t("Updates", "Updates"))
            g.voeg(Rij("verversen", t("Updates", "Updates"),
                       t("Beschikbaar nadat BugOS is geïnstalleerd", "Available after BugOS is installed")))
            self.auto = self.nu = self.terug = None
            self.bouw_rest()
            return
        # Step 11 design: the version big and thin, one sentence, one button. Below it a quiet list.
        held = QWidget()
        hl = QVBoxLayout(held)
        hl.setContentsMargins(0, 4, 0, 18)
        hl.setSpacing(4)
        self.held_klein = label(t("Je gebruikt", "You are using"), "sub")
        self.held_versie = label(f"BugOS {mooie_versie(versie()) or '?'}", "groot")
        self.held_zin = label("", "sub")
        hl.addWidget(self.held_klein)
        hl.addWidget(self.held_versie)
        hl.addWidget(self.held_zin)
        hl.addSpacing(10)
        kr = QHBoxLayout()
        kr.setSpacing(8)
        self.herstart_knop = Knop(t("Nu herstarten", "Restart now"), "hoofd", "lijn:verversen")
        self.herstart_knop.clicked.connect(lambda _c=False: None if bi.VOORBEELD else herstart())
        self.herstart_knop.hide()
        # Only there when the update server has a newer BugOS (like Windows: 'You're up to date' has no install
        # button, only 'Check for updates').
        self.nu = Knop(t("Nu updaten", "Update now"), "hoofd", "lijn:verversen")
        self.nu.clicked.connect(lambda _c=False: None if bi.VOORBEELD else self.updates("nu"))
        self.nu.hide()
        # Check for updates (like Windows): ask the update server now, without downloading. BugOS also does this by
        # itself when you open this page (VM test 2026-12-12: a new version was out, and nothing on the page said so).
        self.zoek_knop = Knop(t("Zoeken naar updates", "Check for updates"), "rand", "lijn:zoek")
        self.zoek_knop.clicked.connect(lambda _c=False: self.zoek(handmatig=True))
        kr.addWidget(self.herstart_knop)
        kr.addWidget(self.nu)
        kr.addWidget(self.zoek_knop)
        kr.addStretch(1)
        hl.addLayout(kr)
        self.zoek_regel = label("", "klein")
        self.zoek_regel.hide()
        hl.addSpacing(2)
        hl.addWidget(self.zoek_regel)
        # How far a running update is (also one started from the notification, or before Settings was closed).
        self.voortgang = UpdateProgress()
        hl.addWidget(self.voortgang)
        self.lay.addWidget(held)
        # What is in the update that is available (its label) or downloaded (its changes.json): before you install.
        self.update_notes = ChangesList()
        self.lay.addWidget(self.update_notes)

        # Hoe 'Updates vanzelf' staat, leest ververs() op de achtergrond (eerst gebeurde dat hier, tijdens het bouwen
        # van het venster). Tot dan op slot. (Voorbeeldstand: meteen.)
        self.auto_onbekend = not bi.VOORBEELD
        auto = (status_van("bugos-updates") or not bestaat("bugos-updates")) if bi.VOORBEELD else False
        self.auto = schuifje(auto, lambda aan: None if bi.VOORBEELD else self.updates("auto" if aan else "hand"))
        self.auto.setEnabled(not self.auto_onbekend)
        self.auto.toggled.connect(lambda _a: self.zet_held())
        # Updates wait while game mode is on: the row says so (bugos_settings_dependencies).
        self.deps = deps.Notes(self)
        self.auto.toggled.connect(lambda aan: self.deps.update(auto_updates=aan))
        self.terug = Knop(t("Teruggaan", "Go back"), "stil", "lijn:ongedaan")
        self.terug.setObjectName("rodetekst")
        self.terug.setToolTip(t("Terug naar de vorige versie", "Back to the previous version"))
        self.terug.setAccessibleName(t("Terug naar de vorige versie", "Back to the previous version"))
        self.terug.clicked.connect(lambda _c=False: None if bi.VOORBEELD else self.vraag_terug())
        self.nu_regel = label(f"BugOS {mooie_versie(versie()) or '?'}", "klein")
        self.vorige_regel = label("", "klein")
        lijst = QWidget()
        ll = QVBoxLayout(lijst)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(0)
        for icon, kop, onder, rechts in (("verversen", t("Automatische updates", "Automatic updates"),
                                    label(t("Op de achtergrond", "In the background"), "klein"), self.auto),
                                   ("info", t("Nu in gebruik", "In use now"), self.nu_regel, None),
                                   ("geschiedenis", t("Vorige versie bewaard", "Previous version kept"), self.vorige_regel, self.terug),
                                   # Hidden by default (bugos-boot-menu); on for people who pick Windows or an older
                                   # version there at every start. Changing it asks for the password (GRUB is shared).
                                   ("lijst", t("Opstartmenu tonen", "Show the start-up menu"),
                                    label(t("Bij elke start een systeem of versie kiezen. Uit: houd Shift ingedrukt "
                                            "of druk op Esc.",
                                            "Choose a system or version at every start. Off: hold Shift or "
                                            "press Esc."), "klein"),
                                    self.schakel("bugos-updates", "startup-menu"))):
            houder = QWidget()
            blok = QVBoxLayout(houder)
            blok.setContentsMargins(0, 0, 0, 0)
            blok.setSpacing(0)
            blok.addWidget(lijn())
            rij = QHBoxLayout()
            rij.setContentsMargins(0, 10, 0, 10)
            rij.setSpacing(14)
            picture = label("", wrap=False)
            zet_label_icoon(picture, lijn_icoon(icon, "tekst2", 22, gekozen=None), 22)
            rij.addWidget(picture)
            tekst = QVBoxLayout()
            tekst.setSpacing(1)
            tekst.addWidget(label(kop, "rij"))
            tekst.addWidget(onder)
            if rechts is self.auto:
                self.deps.attach("updates-game-mode", layout=tekst)
            rij.addLayout(tekst, 1)
            if rechts is not None:
                rij.addWidget(rechts)
            blok.addLayout(rij)
            ll.addWidget(houder)
            if rechts is self.terug:
                # Only with a version to go back to: a new installation has none (B131). lees_versies() shows it.
                self.previous_row = houder
                houder.setVisible(bi.VOORBEELD)
        ll.addWidget(lijn())
        self.lay.addWidget(lijst)
        # What is new in the version you use (/usr/share/bugos/changes.json, made when the image was built). Only the
        # first lines; the rest behind 'Show all'. No file (a local build): the part is not there.
        self.huidige_notes = ChangesList()
        self.huidige_notes.FIRST = 3
        self.lay.addWidget(self.huidige_notes)
        notes = current_notes()
        self.huidige_notes.zet(t("Nieuw in jouw versie (BugOS {v})", "What's new in your version (BugOS {v})")
                               .format(v=mooie_versie(versie()) or "?"), notes)
        self._kleur_terug()
        if bi.VOORBEELD:   # pictures and tests: at once (for real, ververs() asks rpm-ostree in the background)
            self.nieuw, self.vorige = versies()
        self.volg_timer = QTimer(self)
        self.volg_timer.timeout.connect(self.volg)
        self.zet_held()
        self.bouw_rest()
        self.build_recovery()
        # For advanced users, out of the way: the versions on this computer, when BugOS last checked and updated,
        # every package and app (Update details, a page under Updates).
        g = self.kaart(t("Geavanceerd", "Advanced"))
        details = Rij("info", t("Updatedetails", "Update details"),
                      t("Versies, geschiedenis, pakketten en apps.",
                        "Versions, history, packages and apps."), klikbaar=True)
        details.geklikt.connect(lambda: self.venster.ga_naar("updatedetails"))
        g.voeg(details)
        # Drivers come with BugOS updates; the Store's Drivers page lists every device and firmware updates.
        drivers = Rij("computer", t("Stuurprogramma's en firmware", "Drivers and firmware"),
                      t("Alle apparaten, hun stuurprogramma en firmware-updates.",
                        "Every device, its driver and firmware updates."), klikbaar=True)
        drivers.geklikt.connect(lambda: start("bugos-store", "--drivers"))
        g.voeg(drivers)

    nieuw: str | None = None      # a newer BugOS that is downloaded and waits for a restart
    vorige: str | None = None     # the version you can go back to
    gevonden: str | None = None   # the update server has a newer BugOS (its version, or '' if it has none)
    gezocht = 0.0                 # when we last asked the update server (time.monotonic)
    zoekt = False
    nieuw_notes: dict | None = None   # what is in the downloaded version (its own changes.json)
    extern = False                # following an update this page did not start (the notification, an earlier Settings)
    bij_om = ""                   # the last check said 'up to date' (the time, HH:MM), or ''
    volg_sinds = 0.0              # our own update started (time.time): older progress belongs to an earlier update

    def zet_held(self) -> None:
        """The big block at the top: a new version waiting, or the version you use now."""
        if getattr(self, "held_versie", None) is None:
            return
        if self.nieuw:
            self.held_klein.setText(t("Opnieuw opstarten nodig", "Restart required"))
            self.held_versie.setText(f"BugOS {mooie_versie(self.nieuw)}")
            self.held_zin.setText(t("Start opnieuw op om de update af te ronden.", "Restart to finish the update."))
        elif self.gevonden is not None:
            self.held_klein.setText(t("Er is een update", "Update available"))
            self.held_versie.setText(f"BugOS {mooie_versie(self.gevonden)}" if self.gevonden else
                                     t("Een nieuwe versie", "A new version"))
            self.held_zin.setText(t("De nieuwe versie wordt gebruikt na opnieuw opstarten.",
                                    "The new version is used after a restart."))
        else:
            self.held_klein.setText(t("Je bent helemaal bij", "You're up to date") if self.bij_om else
                                    t("Je gebruikt", "You are using"))
            self.held_versie.setText(f"BugOS {mooie_versie(versie()) or '?'}")
            self.held_zin.setText("" if self.auto_onbekend else   # not read yet: say nothing (B135)
                                  t("Updates worden automatisch geïnstalleerd.",
                                    "Updates are installed automatically.")
                                  if self.auto is not None and self.auto.isChecked() else
                                  t("Je krijgt een melding als er een update is.",
                                    "You'll be notified when an update is available."))
        self.herstart_knop.setVisible(bool(self.nieuw))
        # 'Update now' only for an update that is really there; while one runs it stays (disabled) under the progress.
        self.nu.setVisible(not self.nieuw and (self.gevonden is not None or self.bezig or self.extern))
        self.zoek_knop.setVisible(not self.nieuw)
        if self.vorige:
            self.vorige_regel.setText(f"BugOS {mooie_versie(self.vorige)}")
        self.zet_update_notes()

    def zet_update_notes(self) -> None:
        """What is in the new version: the one that waits for a restart, or the one the update server has."""
        if getattr(self, "update_notes", None) is None:
            return
        if self.nieuw:
            v = mooie_versie(self.nieuw)
            notes = VOORBEELD_NOTES if bi.VOORBEELD else self.nieuw_notes
            self.update_notes.zet(t("Nieuw in BugOS {v}", "New in BugOS {v}").format(v=v), notes)
        elif self.gevonden is not None:
            v = mooie_versie(self.gevonden)
            notes = VOORBEELD_NOTES if bi.VOORBEELD else ud.available_notes(self.gevonden or None)
            self.update_notes.zet(t("Wat zit er in BugOS {v}", "What's in BugOS {v}").format(v=v) if v else
                                  t("Wat zit er in de update", "What's in the update"), notes)
        else:
            self.update_notes.zet("", None)

    def zoek(self, handmatig: bool = False) -> None:
        """Ask the update server (in the background) whether there is a newer BugOS. By itself when the page opens (at
        most every 15 minutes), or with 'Check for updates'."""
        import time
        if getattr(self, "zoek_knop", None) is None or self.zoekt or self.bezig:
            return
        if not handmatig and self.gezocht and time.monotonic() - self.gezocht < 15 * 60:
            return
        self.zoekt = True
        self.handmatig = handmatig
        self.zoek_knop.setEnabled(False)
        self.zoek_regel.setText(t("Zoeken naar updates…", "Checking for updates…"))
        self.zoek_regel.show()
        op_achtergrond(self, zoek_update, self.na_zoek)

    def na_zoek(self, uitkomst) -> None:
        import time
        self.zoekt = False
        self.gezocht = time.monotonic()
        self.zoek_knop.setEnabled(True)
        woord, extra = uitkomst if isinstance(uitkomst, tuple) else ("onbekend", "")
        nu = time.strftime("%H:%M")
        regel = ""
        if woord != "bij":
            self.bij_om = ""
        if woord == "klaar":
            self.gevonden = None
            self.lees_versies()   # the top block shows the downloaded version and 'Restart now'
        elif woord == "nieuw":
            self.gevonden = extra
        elif woord == "bij":
            self.gevonden = None
            self.bij_om = nu
            regel = t("Laatst gekeken: vandaag om {tijd}", "Last checked: today, {tijd}").format(tijd=nu)
        elif woord == "offline":
            regel = t("Zoeken naar updates lukte niet: je computer is niet online.",
                      "Could not check for updates: your computer is not online.")
        elif woord == "server":
            regel = t("Zoeken naar updates lukte niet: de updateserver gaf geen antwoord. Probeer het later nog eens.",
                      "Could not check for updates: the update server did not answer. Try again later.")
            if getattr(self, "handmatig", False) and extra:
                # You asked: what the update server said, to read or pass on (by itself: only the quiet line).
                self.melding.toon(regel, "let_op", t("Details", "Details"), lambda: toon_details(self, extra), seconden=0)
        elif woord == "dienst":
            regel = t("Zoeken naar updates lukte niet: de updatedienst van BugOS start niet.",
                      "Could not check for updates: the update service of BugOS does not start.")
            if getattr(self, "handmatig", False):
                self.melding.toon(dienst_tekst(), "fout", t("Details", "Details"),
                                  lambda: toon_details(self, extra), seconden=0)
        elif getattr(self, "handmatig", False):
            regel = t("Zoeken naar updates lukte niet. Probeer het later nog eens.",
                      "Could not check for updates. Try again later.")
        self.zoek_regel.setText(regel)
        self.zoek_regel.setVisible(bool(regel))
        self.zet_held()

    def lees_versies(self) -> None:
        """Ask rpm-ostree (in the background) whether a new version waits and which one you can go back to."""
        if getattr(self, "held_versie", None) is None:
            return

        def klaar(uitkomst) -> None:
            (self.nieuw, self.vorige), can_go_back = uitkomst or ((None, None), None)
            self.previous_row.setVisible(can_go_back is not False)   # not known: the button itself says it (kan_terug)
            if can_go_back is False:
                log_hidden("Updates > Previous version kept", "no older version on this computer")
            self.zet_held()
            if self.nieuw and not bi.VOORBEELD:
                op_achtergrond(self, lambda: nieuw_notes(self.nieuw), self._na_nieuw_notes)
        op_achtergrond(self, lambda: tegelijk(versies, kan_terug), klaar)

    def _na_nieuw_notes(self, notes) -> None:
        self.nieuw_notes = notes if isinstance(notes, dict) else None
        self.zet_update_notes()

    def thema_veranderd(self) -> None:
        self._kleur_terug()

    def _kleur_terug(self) -> None:
        """'Go back' is red text, not a red button (step 11 design: one red button per screen)."""
        if getattr(self, "terug", None) is not None:
            self.terug.setStyleSheet(f"QPushButton#rodetekst {{ color: {K['accent']}; background: transparent; }}"
                                     f" QPushButton#rodetekst:hover {{ background: {K['knop']}; }}"
                                     f" QPushButton#rodetekst:disabled {{ color: {K['text_off']}; }}")

    auto_onbekend = False   # 'Updates vanzelf' nog niet gelezen

    def zet_auto(self, aan) -> None:
        """Show how 'Automatic updates' really is (read back on opening, after a cancelled password, or after a
        rollback turned it off). zet_stil sends no signal, so the sentence at the top and the game-mode note are set
        here too; they kept saying the opposite of the switch."""
        try:
            self.auto.zet_stil(aan is True)
            self.zet_held()
            self.deps.update(auto_updates=aan is True)
        except RuntimeError:
            pass   # Settings is already closed

    def ververs(self) -> None:
        super().ververs()
        if self.auto is not None:
            self.deps.update(auto_updates=self.auto.isChecked())
            self.lees_versies()
            if not bi.VOORBEELD:   # (pictures and tests: no question to a real update server)
                self.kijk_lopend()
                self.zoek()
        if self.auto is None or bi.VOORBEELD:
            return

        def klaar(aan) -> None:
            # Every time the page opens: another administrator or a terminal can have changed it (B286). A change of your
            # own that is being saved reads it back itself.
            self.auto_onbekend = False
            busy = getattr(self, "bezig_keuze", False)
            if aan is not None and not busy:
                self.zet_auto(aan)
            else:
                self.zet_held()
            if not busy:
                self.auto.setEnabled(True)
        op_achtergrond(self, lambda: status_van("bugos-updates") or not bestaat("bugos-updates"), klaar)

    # ------------------------------------------------------------ progress ---
    def kijk_lopend(self) -> None:
        """Is an update running that this page did not start (from the notification, or before Settings was closed
        and opened again)? Then show how far it is, and say how it went when it is done."""
        if getattr(self, "voortgang", None) is None or self.bezig or self.extern:
            return
        s = up.read_state()
        if s is not None and s["state"] == "running":
            self.extern = True
            for knop in (self.nu, self.terug, self.zoek_knop):
                knop.setEnabled(False)
            self.zoek_regel.hide()
            self.voortgang.toon(up.describe(s))
            self.volg_timer.start(500)
        elif self.isVisible():
            # Nothing running: look again now and then while the page is open (cheap: one small file).
            self.volg_timer.start(4000)

    def volg(self) -> None:
        """The timer: read the progress file and show it (twice a second while an update runs)."""
        try:
            if not self.isVisible() and not self.bezig and not self.extern:
                self.volg_timer.stop()
                return
        except RuntimeError:
            return
        s = up.read_state()
        if self.bezig and getattr(self, "wat_bezig", "") == "nu":
            if getattr(self, "eigen_stap", False):
                return
            if s is not None and float(s.get("started") or 0) >= self.volg_sinds and s["state"] == "running":
                self.voortgang.toon(up.describe(s))
            return
        if self.extern:
            if s is not None and s["state"] == "running":
                self.voortgang.toon(up.describe(s))
            else:
                self.extern_klaar(s)
            return
        if not self.bezig:
            self.kijk_lopend()

    def extern_klaar(self, s: dict | None) -> None:
        """An update this page followed (but did not start) is done: say how it went, like after 'Update now'."""
        self.extern = False
        self.volg_timer.stop()
        self.voortgang.hide()
        for knop in (self.nu, self.terug):
            knop.setEnabled(True)
        self.zoek_knop.setEnabled(not self.zoekt)
        if s is None:
            return
        if s["state"] == "done":
            self.gevonden = None
            if s.get("result") == "uptodate":
                self.melding.toon(t("BugOS is al helemaal bij.", "BugOS is already up to date."), "goed")
            else:
                self.melding.toon(t("Klaar. Start de computer opnieuw op om de nieuwe versie te gebruiken.",
                                    "Done. Restart the computer to use the new version."),
                                  "goed", t("Nu opnieuw opstarten", "Restart now"), herstart, seconden=0)
        elif s["state"] == "failed":
            uit = "\n".join(s.get("tail") or [])
            self.melding.toon(update_fout(uit), "fout", t("Details", "Details"), lambda: toon_details(self, uit),
                              seconden=0)
        else:
            self.melding.toon(t("De update stopte voordat hij klaar was. Er is niks veranderd; probeer het nog eens.",
                                "The update stopped before it was done. Nothing has changed; try again."),
                              "let_op", seconden=0)
        self.lees_versies()

    def stop_volgen(self) -> None:
        self.eigen_stap = False
        if getattr(self, "voortgang", None) is not None:
            self.voortgang.hide()
            self.volg_timer.stop()

    def vraag_terug(self) -> None:
        """Eerst kijken of er wel een vorige versie is: zo niet, dan meteen dat zeggen, zonder eerst de ernstige
        waarschuwing (B-24). Dat kijken leest rpm-ostree (even geduld), dus op de achtergrond."""
        if bi.VOORBEELD:    # (foto's en tests: er is altijd een vorige versie)
            self.na_kan_terug(True)
            return
        if self.terug is not None:
            self.terug.setEnabled(False)   # niet twee keer klikken terwijl we kijken
        op_achtergrond(self, kan_terug, self.na_kan_terug)

    def na_kan_terug(self, kan: bool | None) -> None:
        if self.terug is not None and not self.bezig:
            self.terug.setEnabled(True)
        if kan is False:
            self.melding.toon(t("Er is geen oudere versie om naar terug te gaan.",
                                "There is no older version to go back to."))
            return
        self.vraag_terug_echt()

    def vraag_terug_echt(self) -> None:
        """Eerst zeggen wat 'terug' ook terugzet: wat sinds de update in het systeem veranderde, hoort bij de nieuwe
        versie (elke versie heeft zijn eigen /etc) (U368)."""
        if vraag_ja(self, t("Terug naar de vorige versie?", "Go back to the previous version?"),
                    t("Je bestanden blijven staan. Wachtwoorden, gebruikers en wifi-netwerken worden weer zoals ze "
                      "voor de laatste update waren.",
                      "Your files stay. Passwords, users and Wi-Fi networks go back to how they were before the last "
                      "update."),
                t("Terug", "Go back"),
                enter_is_nee=True):   # Enter uit gewoonte = niets doen, zoals bij weggooien in Bestanden (U380)
            self.updates("terug")

    def bouw_rest(self) -> None:
        """Onder de kaart Updates: de handige hulpmiddelen."""
        g = self.kaart(t("Hulpmiddelen", "Tools"))
        for programma, ic, (nl, en), (unl, uen) in (
                ("bugos-task-manager", "grafiek", ("Taakbeheer", "Task Manager"),
                 ("Zien wat je computer doet, een programma sluiten dat vastzit.",
                  "See apps, processes and performance.")),
                ("bugos-backup", "opslag", ("Back-up", "Backup"),
                 ("Een kopie van je bestanden op een USB-schijf.", "A copy of your files on a USB drive.")),
                ("troubleshoot", "handig", ("Probleemoplossing", "Troubleshoot"),
                 ("Veelvoorkomende problemen vinden en oplossen.", "Find and fix common problems."))):
            rij = Rij(ic, t(nl, en), t(unl, uen), klikbaar=True)
            if programma == "troubleshoot":   # a page of this window (Troubleshoot)
                rij.geklikt.connect(lambda: self.venster.ga_naar("troubleshoot"))
                g.voeg(rij)
                continue
            rij.geklikt.connect(lambda p=programma: None if bi.VOORBEELD else start(p))
            g.voeg(rij)

    # ------------------------------------------------------------ recovery ---
    def build_recovery(self) -> None:
        """Reset this PC (bugos_reset): a clean BugOS without an installation USB, like Windows' Recovery."""
        why = "" if bi.VOORBEELD else bugos_reset.cannot_reset()
        if why:
            log_hidden("Updates > Reset this PC", why)
            return
        g = self.kaart(t("Herstel", "Recovery"))
        self.reset_button = Knop(t("Opnieuw instellen", "Reset PC"), "rand")
        self.reset_button.setAccessibleName(t("Deze pc opnieuw instellen", "Reset this PC"))
        self.reset_button.clicked.connect(lambda _c=False: None if bi.VOORBEELD else self.ask_reset())
        row = Rij("ongedaan", t("Deze pc opnieuw instellen", "Reset this PC"),
                  t("Alles wissen en met een schone BugOS beginnen.", "Remove everything and start with a clean BugOS."),
                  rechts=self.reset_button)
        g.voeg(beta_row(row, "updates", "reset-this-pc"))

    def ask_reset(self) -> None:
        if self.bezig or self.extern:
            self.melding.toon(t("Er loopt al een update. Probeer het over een paar minuten nog eens.",
                                "An update is already running. Try again in a few minutes."), "let_op")
            return
        if vraag_ja(self, t("Deze pc opnieuw instellen?", "Reset this PC?"),
                    t("Alle accounts, bestanden, apps en instellingen van BugOS worden verwijderd. Dit kun je niet "
                      "ongedaan maken. Windows en andere schijven blijven zoals ze zijn.\n\nDe computer start meteen "
                      "opnieuw op. Daarna maak je een nieuw account. Bewaar eerst wat je wilt houden.",
                      "All accounts, files, apps and settings of BugOS are removed. This cannot be undone. Windows and "
                      "other drives stay as they are.\n\nThe computer restarts right away. Then you create a new "
                      "account. Back up what you want to keep first."),
                    t("Alles verwijderen", "Remove everything"), enter_is_nee=True):
            self.start_reset()

    def start_reset(self) -> None:
        self.reset_button.setEnabled(False)
        process = QProcess(self)
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)

        def done(code: int = 1, status=QProcess.ExitStatus.CrashExit) -> None:
            self.after_reset(code if status == QProcess.ExitStatus.NormalExit else 1,
                             bytes(process.readAll()).decode(errors="ignore"))
            process.deleteLater()
        process.finished.connect(done)
        process.errorOccurred.connect(lambda e: done() if e == QProcess.ProcessError.FailedToStart else None)
        process.start("pkexec", ["/usr/libexec/bugos-reset", "schedule"])

    def after_reset(self, code: int, output: str) -> None:
        """bugos-reset schedule restarts by itself when it works (exit 0)."""
        if code == 0:
            self.melding.toon(t("De computer start opnieuw op…", "The computer is restarting…"), seconden=0)
            return
        self.reset_button.setEnabled(True)
        if code in (126, 127):
            self.melding.toon(t("Niets gedaan: er was geen toestemming.", "Nothing done: permission was not given."))
            return
        self.melding.toon(t("Opnieuw instellen lukte niet. Er is niets verwijderd.",
                            "The reset did not work. Nothing was removed."), "fout",
                          t("Details", "Details"), lambda: toon_details(self, output, t("Details", "Details")), seconden=0)

    def updates(self, wat: str) -> None:
        """bugos-updates nu/terug/auto/hand als beheerder, zonder dat het venster vastloopt; daarna zeggen hoe
        het ging. (Een update kan lang duren: daarom QProcess en geen draai.)"""
        self.niet_sluiten = False   # (U490)
        if wat in ("nu", "terug"):
            self.nu.setEnabled(False)
            self.terug.setEnabled(False)
            self.zoek_knop.setEnabled(False)
            self.wat_bezig = wat
        if wat == "nu":
            # The progress under the buttons says what happens and how far it is (bugos-updates writes it down).
            import time
            self.melding.hide()
            self.zoek_regel.hide()
            self.extern = False
            self.eigen_stap = False
            self.volg_sinds = time.time() - 2
            self.voortgang.begin()
            self.volg_timer.start(500)
        elif wat == "terug":
            self.melding.toon(t("Bezig met teruggaan naar de vorige versie…", "Going back to the previous version…"),
                              seconden=0)
        proces = QProcess(self)
        proces.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        gedaan: list[bool] = []
        if wat in ("nu", "terug"):
            self.bezig = True   # Instellingen gaat pas dicht als dit klaar is (zie Instellingen.closeEvent)
        else:
            self.bezig_keuze = True   # ook 'vanzelf'/'zelf': sluiten zou de wachtwoordvraag afbreken (U212)
            if self.auto is not None:
                self.auto.setEnabled(False)   # niet nog een keer tijdens de wachtwoordvraag (twee vragen, de laatste wint) (U532)

        def af(code: int = 1, status=QProcess.ExitStatus.CrashExit) -> None:
            if gedaan:
                return
            gedaan.append(True)
            echt = code if status == QProcess.ExitStatus.NormalExit else 1
            if wat == "nu" and echt == 0:
                # Daarna ook je eigen apps en je .rpm/.deb-programma's, en pas dan 'Klaar' (en 'Nu opnieuw opstarten'):
                # opnieuw opstarten midden in die update kon een doosje half bijgewerkt achterlaten (U475, U480).
                uit0 = bytes(proces.readAll()).decode(errors="ignore")
                self.eigen_stap = True
                eind = up.read_state()
                self.voortgang.toon(up.describe({"step": "own", "started": (eind or {}).get("started") or self.volg_sinds}))
                self.eigen_bijwerken(lambda: verder(echt, uit0))
                return
            verder(echt, None)

        def verder(echt: int, uit: str | None) -> None:
            if wat in ("nu", "terug"):
                self.bezig = False   # alleen de update zelf; een schakelaar die tussendoor klaar is, telt niet
                try:
                    self.stop_volgen()
                except RuntimeError:
                    pass
            else:
                self.bezig_keuze = False
                if self.auto is not None:
                    self.auto.setEnabled(True)
            try:
                if uit is None:
                    uit = bytes(proces.readAll()).decode(errors="ignore")
                proces.deleteLater()
                self.klaar_met(wat, echt, uit)
                venster = self.window()
                if wat in ("auto", "hand") and getattr(venster, "sluit_na_update", False) and not self.bezig:
                    venster.close()
                if wat in ("nu", "terug") and getattr(venster, "sluit_na_update", False):
                    if echt == 0 and not getattr(self, "niet_sluiten", False):
                        # Je wilde al sluiten: de uitkomst (opnieuw opstarten, updates uit) als melding, dan dicht.
                        start("notify-send", "--app-name=BugOS", "--icon=system-software-update",
                              "--hint=string:desktop-entry:bugos-settings",   # (U323)
                              t("Instellingen", "Settings"), note_text(self.melding.tekst.text()))
                        venster.close()
                    else:
                        venster.sluit_na_update = False   # mislukt: open laten, zodat je de melding ziet
            except RuntimeError:
                pass    # Instellingen ging dicht terwijl het nog bezig was: niemand meer om het te zeggen.

        proces.finished.connect(af)
        proces.errorOccurred.connect(lambda soort: af() if soort == QProcess.ProcessError.FailedToStart else None)
        proces.start("pkexec", ["/usr/bin/bugos-updates", wat])

    def eigen_bijwerken(self, na) -> None:
        """Je eigen apps (flatpak --user) en je .rpm/.deb-doosjes bijwerken, als jezelf (geen wachtwoord); daarna na()."""
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        klaar: list[bool] = []

        def einde(*_a) -> None:
            if klaar:
                return
            klaar.append(True)
            p.deleteLater()
            na()

        p.finished.connect(einde)
        p.errorOccurred.connect(lambda soort: einde() if soort == QProcess.ProcessError.FailedToStart else None)
        # Met een tijdslimiet: hangt het (internet weg), dan blijft Instellingen niet voor altijd 'bezig' (U487).
        p.start("bash", ["-c", "timeout 30m flatpak update --user --noninteractive --assumeyes; "
                         "[ -x /usr/bin/bugos-package ] && timeout 60m /usr/bin/bugos-package --bijwerken --nu; "
                         # And the Store's direct apps (not from Flathub): a newer version from their maker.
                         "[ -x /usr/bin/bugos-store-direct ] && timeout 30m /usr/bin/bugos-store-direct update-all; "
                         "exit 0"])

    def klaar_met(self, wat: str, code: int, uit: str) -> None:
        if wat in ("auto", "hand"):
            # Lees opnieuw wat er echt staat: zei je 'Annuleren' bij het wachtwoord, dan springt de schakelaar terug.
            op_achtergrond(self, lambda: status_van("bugos-updates"), self.zet_auto)
            if code != 0 and code not in (126, 127):
                # bugos-updates zegt zelf waarom (bijv. 'kon niet bewaard worden'), in jouw taal (U422).
                regels = [r.strip() for r in uit.splitlines() if r.strip()]
                eigen = t("Dat lukte niet", "That did not work")
                self.melding.toon(regels[-1] if regels and regels[-1].startswith(eigen) and len(regels[-1]) < 300 else
                                  t("Dat lukte niet. Probeer het nog eens.", "That did not work. Try again."), "fout")
            return
        self.nu.setEnabled(True)
        self.terug.setEnabled(True)
        self.zoek_knop.setEnabled(not self.zoekt)
        if code == 0:
            self.gevonden = None  # downloaded now (or nothing newer): no longer 'an update is available'
            self.lees_versies()   # a new version may now be waiting (or the old one is next): the top block follows
        if code in (126, 127):
            # pkexec: 126 = je klikte Annuleren, 127 = geen toestemming.
            self.melding.toon(t("Niets gedaan: er was geen toestemming.", "Nothing done: permission was not given."))
        elif wat == "terug" and code == 3:
            # bugos-updates: er is nog geen vorige versie (dat zegt het zelf, in de taal van de gebruiker)
            regels = [r.strip() for r in uit.splitlines() if r.strip()]
            self.melding.toon(regels[-1] if regels else t("Er is nog geen vorige versie.",
                                                          "There is no previous version yet."))
        elif code != 0 and ("Transaction in progress" in uit or (wat == "terug" and code == 4)):
            # Er loopt al een update (vanzelf, of van een ander account): dat is geen 'ben je online?' (U389). Going back stops
            # one that BugOS does by itself, and gives code 4 when something else is busy (B242).
            self.melding.toon(t("Er loopt al een update. Probeer het over een paar minuten nog eens.",
                                "An update is already running. Try again in a few minutes."), "let_op", seconden=0)
        elif code != 0:
            # Meteen wat de uitvoer zegt; daarna nog even vragen of het internet werkt, en dan precies zeggen wat er
            # mis is (B-01): 'niet online' of 'de updateserver kent deze versie niet', niet altijd 'Ben je online?'.
            # Details: what rpm-ostree said, to read or copy. 'That did not work' alone gave nothing to go on (VM test
            # 2026-12-12: the update service itself did not start).
            details = (t("Details", "Details"), lambda: toon_details(self, uit))
            eerst = update_fout(uit)
            self.melding.toon(eerst, "fout", *details, seconden=0)

            def precies(internet) -> None:
                beter = update_fout(uit, internet)
                try:
                    if self.melding.tekst.text() == eerst and beter != eerst:   # (niet over een nieuwere melding heen)
                        self.melding.toon(beter, "fout", *details, seconden=0)
                except RuntimeError:
                    pass   # Instellingen is al dicht
            op_achtergrond(self, online, precies)
        elif wat == "nu" and "bugos-update-klaar" in uit:
            self.melding.toon(t("Er staat al een nieuwe versie klaar. Start de computer opnieuw op om die te "
                                "gebruiken.",
                                "A new version is already installed. Restart the computer to use it."),
                              "goed", t("Nu opnieuw opstarten", "Restart now"), herstart, seconden=0)
        elif wat == "nu" and "No upgrade available" in uit:
            self.melding.toon(t("BugOS is al helemaal bij.", "BugOS is already up to date."), "goed")
        else:
            tekst = (t("Klaar. Start de computer opnieuw op om de nieuwe versie te gebruiken.",
                       "Done. Restart the computer to use the new version.") if wat == "nu" else
                     t("Klaar. Start de computer opnieuw op om terug te gaan.", "Done. Restart the computer to go back."))
            if wat == "terug":
                # bugos-updates zegt zelf wat er gebeurde (al klaar, of: updates gaan nu niet meer vanzelf),
                # en zet misschien 'Updates vanzelf' uit: de schakelaar opnieuw lezen.
                regels = [r.strip() for r in uit.splitlines()
                          if r.strip() and r.strip() not in ("bugos-blijft", "bugos-niet-bewaard")]
                if regels:
                    tekst = regels[-1]
                if "bugos-niet-bewaard" in uit:
                    # Teruggezet, maar 'zelf updaten' kon niet bewaard worden: een waarschuwing, en Instellingen niet
                    # vanzelf dichtdoen (U490).
                    self.niet_sluiten = True
                    if "bugos-blijft" in uit:
                        self.melding.toon(tekst, "let_op", seconden=0)
                    else:
                        self.melding.toon(tekst, "let_op", t("Nu opnieuw opstarten", "Restart now"), herstart, seconden=0)
                    op_achtergrond(self, lambda: status_van("bugos-updates"), self.zet_auto)
                    return
                op_achtergrond(self, lambda: status_van("bugos-updates"), self.zet_auto)
                if "bugos-blijft" in uit:
                    # Je draait de oude versie al: geen 'Nu opnieuw opstarten' nodig (U393).
                    self.melding.toon(tekst, "goed", seconden=0)
                    return
            self.melding.toon(tekst, "goed", t("Nu opnieuw opstarten", "Restart now"), herstart, seconden=0)


# ===================================================== over deze computer ===

class StatusRow(Rij):
    """A row with a status chip on the right ('OK', 'Not OK'). On a narrow page the chip goes under the text, like
    the switches and buttons of other rows (a plain Rij keeps a label on the right, which made the page too wide)."""

    def _kan_stapelen(self) -> bool:
        return getattr(self, "rechts", None) is not None


# --- Performance overlay (bugos-game-mode overlay ...) --------------------------------------------------------------

OVERLAY_LEVELS = ("off", "fps", "basic", "detailed", "custom")
OVERLAY_POSITIONS = ("top-left", "top-right", "bottom-left", "bottom-right")
# The global shortcut of bugos-performance-overlay.desktop (X-KDE-Shortcuts=Meta+Alt+F), written as on Settings >
# Keyboard.
OVERLAY_SHORTCUT = "Win + Alt + F"


def overlay_custom_available() -> bool:
    """'Custom' is only offered when the user has their own MangoHud layout (~/.config/MangoHud/MangoHud.conf)."""
    if bi.VOORBEELD:
        return bool(bi._VB.get("overlay_custom", False))
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return (config / "MangoHud" / "MangoHud.conf").is_file()


def overlay_status() -> tuple[str, str, bool] | None:
    """(level, position, custom available) as bugos-game-mode has them, or None when it cannot be read."""
    if bi.VOORBEELD:
        return (str(bi._VB.get("overlay", "fps")), str(bi._VB.get("overlay_position", "top-left")),
                overlay_custom_available())
    code, level = draai("bugos-game-mode", "overlay", "status", timeout=5)
    code2, position = draai("bugos-game-mode", "overlay", "position", "status", timeout=5)
    # draai() puts stdout first and stderr after it (a bash locale warning, for one).
    level = (level.strip().splitlines() or [""])[0]
    position = (position.strip().splitlines() or [""])[0]
    if code or code2 or level not in OVERLAY_LEVELS or position not in OVERLAY_POSITIONS:
        return None
    return level, position, overlay_custom_available()


def overlay_set(*args: str) -> str | None:
    """'bugos-game-mode overlay <args>': 'ok', 'sign-in-needed' (MangoHud is not loaded in this session yet) or None
    when it failed."""
    if bi.VOORBEELD:
        bi._VB["overlay_position" if args[0] == "position" else "overlay"] = args[-1]
        return "sign-in-needed" if bi._VB.get("overlay_sign_in") and args[0] != "position" else "ok"
    code, out = draai("bugos-game-mode", "overlay", *args, timeout=20)
    if code:
        return None
    return "sign-in-needed" if "sign-in-needed" in out.split() else "ok"


class SpelenPagina(Schakelaars, Blad):
    sleutel, icoon = "spelen", "spel"
    titel_nl, titel_en = "Gamen en programmeren", "Gaming and coding"
    uitleg_nl = ("Game-modus, prestatie-overlay, HDR voor games, gamescope, anti-cheat, ontwikkelaarsmodus en lichte "
                 "stand.")
    uitleg_en = ("Game mode, performance overlay, HDR in games, gamescope, anti-cheat, developer mode and light "
                 "mode.")
    zoekwoorden = ("game spel spelen gamen modus fps fps-teller steam ontwikkelaar ontwikkelaarsmodus programmeren code vs code "
                   "containers lichte stand oude computer traag snel game mode gaming games fps counter developer "
                   "developer mode coding programming vscode containers docker podman distrobox light mode old computer slow fast "
                   "hdr proton wayland anti-cheat anticheat easy anti-cheat battleye secure boot tpm iommu lockdown fortnite valsspelen "
                   "cheat gamescope fsr opschalen upscaling launch options startopties big picture bellen gesprek "
                   "calls discord nachtlicht night light updates pauzeren pause "
                   "performance overlay prestatie-overlay overlay mangohud frametime frame time cpu gpu temperatuur "
                   "temperature framerate automatisch per game profiel recente games automatic per game profile "
                   "recent games")

    # Rows of the anti-cheat check: icon and chip colour per state.
    STATE_ICON = {ac.OK: "vink", ac.BAD: "uitroep", ac.WARN: "uitroep", ac.UNKNOWN: "info"}
    STATE_CHIP = {ac.OK: "goed", ac.BAD: "fout", ac.WARN: "let_op", ac.UNKNOWN: "grijs"}

    def bouw(self) -> None:
        self.deps = deps.Notes(self)   # settings that affect each other (bugos_settings_dependencies)
        g = self.kaart(t("Spelen en werken", "Play and work"))
        for script, ic, (nl, en), (unl, uen) in (
                ("bugos-game-mode", "spel", ("Game-modus", "Game mode"),
                 ("Volle kracht, meldingen stil en de prestatie-overlay.",
                  "Full power, quiet notifications and the performance overlay.")),
                ("bugos-developer", "code", ("Ontwikkelaarsmodus", "Developer mode"),
                 ("VS Code, containers en programmeertalen. Uitzetten gooit niets weg.",
                  "VS Code, containers and programming languages. Turning off deletes nothing.")),
                ("bugos-light-mode", "ster", ("Lichte stand", "Light mode"),
                 ("Zet zware effecten uit op een oudere computer.",
                  "Turns off heavy effects on an older computer."))):
            g.voeg(Rij(ic, t(nl, en), t(unl, uen), self.schakel(script)))
            if script == "bugos-game-mode":
                # Game mode with games (bugos-game-watch): on when a game starts, off when it ends; per game in
                # Recent games below.
                self.games_auto = schuifje(True, self.set_games_auto)
                self.games_auto_row = Rij("spel", t("Aan met games", "Turn on with games"),
                                          t("Aan als een game start, uit als hij stopt.",
                                            "On when a game starts, off when it ends."), self.games_auto)
                g.voeg(beta_row(self.games_auto_row, "spelen", "turn-on-with-games"))
                self.build_overlay(g)
                # Game mode 2.0 (docs/GAME_MODE.md): calls through Do not disturb is a setting of its own.
                g.voeg(beta_row(Rij("telefoon", t("Gesprekken komen door", "Let calls through"),
                                    t("Inkomende gesprekken tijdens game-modus, ook met 'niet storen'.",
                                      "Incoming calls during game mode, also with Do not disturb."),
                                    self.schakel("bugos-game-mode", "calls")), "spelen", "let-calls-through"))
                self.paused_row = beta_row(Rij("klok", t("Terwijl je speelt", "While you play"), self.paused_text([])),
                                           "spelen", "while-you-play")
                g.voeg(self.paused_row)
                # Console mode is a sub-page of its own (bugos_settings_console); this row leads there.
                from bugos_settings_console import CONSOLE_ICON
                self.console_row = Rij(CONSOLE_ICON, t("Consolemodus", "Console mode"),
                                       t("Steam op het hele scherm, voor controllers en tv's",
                                         "Steam full screen, for controllers and TVs"), klikbaar=True)
                self.console_row.geklikt.connect(lambda: self.venster.ga_naar("console-mode"))
                g.voeg(self.console_row)
                from bugos_settings_console import ConsoleModePage
                self.console_row.setVisible(ConsoleModePage.shown())   # only with Steam installed
        self.build_games()
        self.build_hdr_games()
        self.build_scope()
        self.build_anticheat()

    # ------------------------------------------------------------------------------------------ recent games ---

    GAME_MODE_LABELS = {"auto": ("Automatisch", "Automatic"), "on": ("Altijd aan", "Always on"), "off": ("Uit", "Off")}
    HDR_LABELS = {"default": ("Standaard", "Default"), "on": ("Aan", "On"), "off": ("Uit", "Off")}

    def build_games(self) -> None:
        """'Recent games': the games bugos-game-watch saw, each with Game mode (Automatic, Always on, Off) and, with an
        HDR screen, HDR (Default, On, Off). Like Steam Deck's per-game profiles; the choices are in a menu per game.
        Hidden until a game was played."""
        self.games_title = sectie(t("Recente games", "Recent games"), wrap=True)
        self.lay.addWidget(self.games_title)
        beta_next_to(self.games_title, "spelen", "section-recent-games")
        self.games_card = Groep()
        self.games_card.lay.setContentsMargins(4, 4, 4, 4)
        self.lay.addWidget(self.games_card)
        # 'Turn on with games' off, and HDR On without HDR in games: a line at the top of the card.
        self.deps.attach("gaming-recent-games-auto", layout=self.games_card.lay, index=0)
        self.deps.attach("gaming-game-hdr-proton", layout=self.games_card.lay, index=1)
        self.game_rows: dict[str, tuple[Rij, Knop]] = {}
        self.game_menus: dict[str, QMenu] = {}
        self.games_data: dict = {"auto": True, "games": {}}
        self.hdr_present = False
        for w in (self.games_title, self.games_card):
            w.hide()

    def game_summary(self, choice: dict) -> str:
        text = t("Game-modus: {0}", "Game mode: {0}").format(t(*self.GAME_MODE_LABELS[choice["game_mode"]]))
        if self.hdr_present:
            text += " · " + t("HDR: {0}", "HDR: {0}").format(t(*self.HDR_LABELS[choice["hdr"]]))
        return text

    def show_games(self, data) -> None:
        data = data if isinstance(data, dict) else {"auto": True, "games": {}}
        self.games_data = data
        self.games_auto.zet_stil(bool(data.get("auto", True)))
        games = gp.recent(data)
        for row, _button in self.game_rows.values():
            self.games_card.lay.removeWidget(row)
            row.deleteLater()
        # The separators of the old rows go too; the dependency lines at the top stay.
        for i in reversed(range(self.games_card.lay.count())):
            w = self.games_card.lay.itemAt(i).widget()
            if w is not None and w.objectName() == "lijn":
                self.games_card.lay.removeWidget(w)
                w.deleteLater()
        self.game_rows = {}
        self.game_menus = {}
        for key, entry in games:
            choice = gp.profile(data, key)
            button = Knop(t("Opties", "Options"), "gewoon", "lijn:schakelaar")
            button.setAccessibleName(t("Opties voor {0}", "Options for {0}").format(entry["name"]))
            button.clicked.connect(lambda _c=False, k=key, b=button: self.open_game_menu(k, b))
            row = Rij("spel", entry["name"], self.game_summary(choice), button)
            self.games_card.voeg(row)
            self.game_rows[key] = (row, button)
        for w in (self.games_title, self.games_card):
            w.setVisible(bool(games))
        self.deps.update()   # the shared facts (games_auto, game_hdr_on, game_hdr_off) are read again

    def game_menu(self, key: str) -> QMenu:
        """The choices of one game: Game mode, and HDR when a screen can do HDR."""
        menu = for_once(QMenu(self))
        choice = gp.profile(self.games_data, key)
        sections = [("game_mode", t("Game-modus", "Game mode"), gp.GAME_MODE_CHOICES, self.GAME_MODE_LABELS)]
        if self.hdr_present:
            sections.append(("hdr", t("HDR", "HDR"), gp.HDR_CHOICES, self.HDR_LABELS))
        for what, title, values, labels in sections:
            menu.addSection(title)
            group = QActionGroup(menu)
            group.setExclusive(True)
            for value in values:
                action = menu.addAction(t(*labels[value]))
                action.setCheckable(True)
                action.setChecked(choice[what] == value)
                action.setData(f"{what}:{value}")
                group.addAction(action)
                action.triggered.connect(lambda _c=False, w=what, v=value: self.set_game_choice(key, w, v))
        self.game_menus[key] = menu
        return menu

    def open_game_menu(self, key: str, button) -> None:
        menu = self.game_menu(key)
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def set_game_choice(self, key: str, what: str, value: str) -> None:
        kwargs = {what: value}
        in_order(self, lambda: gp.set_choice(key, **kwargs), lambda ok: self.after_game_choice(ok))

    def after_game_choice(self, ok) -> None:
        if not ok:
            self.melding.toon(t("Kan de instelling niet opslaan.", "Couldn't save the setting."), "fout")
        if bi.VOORBEELD:
            deps.shared_changed()   # the preview has no file for the watcher on ~/.config/bugos
        op_achtergrond(self, gp.load, self.show_games)

    def set_games_auto(self, on: bool) -> None:
        in_order(self, lambda: gp.set_auto(on), lambda ok: self.after_game_choice(ok))

    # ------------------------------------------------------------------------------------ performance overlay ---

    def build_overlay(self, g) -> None:
        """Performance overlay level, position and shortcut (bugos-game-mode overlay ...), as SteamOS's performance
        overlay levels and the Windows Game Bar performance widget."""
        labels = {"off": t("Uit", "Off"), "fps": t("FPS", "FPS"), "basic": t("Basis", "Basic"),
                  "detailed": t("Uitgebreid", "Detailed"), "custom": t("Eigen", "Custom")}
        self.overlay_choices = Keuzes([(v, labels[v]) for v in OVERLAY_LEVELS])
        self.overlay_choices.gekozen.connect(self.set_overlay_level)
        self.overlay_row = Rij("grafiek", t("Prestatie-overlay", "Performance overlay"),
                               t("FPS en meer, bovenop je games.", "FPS and more, on top of your games."),
                               self.overlay_choices)
        g.voeg(beta_row(self.overlay_row, "spelen", "performance-overlay"))
        # Shown while game mode is on: with game mode off, the row says so (bugos_settings_dependencies).
        self.deps.attach("gaming-overlay-game-mode", self.overlay_row)
        corners = {"top-left": t("Linksboven", "Top left"), "top-right": t("Rechtsboven", "Top right"),
                   "bottom-left": t("Linksonder", "Bottom left"), "bottom-right": t("Rechtsonder", "Bottom right")}
        self.position_choices = Keuzes([(v, corners[v]) for v in OVERLAY_POSITIONS])
        self.position_choices.gekozen.connect(self.set_overlay_position)
        self.position_row = Rij("schermen", t("Positie", "Position"), "", self.position_choices)
        g.voeg(self.position_row)
        self.shortcut_chip = ShortcutChip(OVERLAY_SHORTCUT)
        self.shortcut_row = Rij("toetsenbord", t("Sneltoets", "Keyboard shortcut"),
                                t("Tonen of verbergen in games", "Show or hide in games"), self.shortcut_chip)
        g.voeg(self.shortcut_row)
        self.overlay = None
        self.overlay_choices.knoppen["custom"].hide()
        # Until it is read (ververs), nothing can be chosen.
        self.overlay_choices.setEnabled(bi.VOORBEELD)
        self.position_choices.setEnabled(bi.VOORBEELD)

    def show_overlay(self, status) -> None:
        if not status:
            # Unreadable: show the last known choice (not a click that did not happen), and nothing to choose.
            if self.overlay:
                self.overlay_choices.zet(self.overlay[0])
                self.position_choices.zet(self.overlay[1])
            self.overlay_choices.setEnabled(False)
            self.position_choices.setEnabled(False)
            return
        level, position, custom = status
        self.overlay = status
        self.deps.update(overlay=level)
        self.overlay_choices.knoppen["custom"].setVisible(custom or level == "custom")
        self.overlay_choices.zet(level)
        self.position_choices.zet(position)
        self.position_row.setVisible(level != "off")
        self.shortcut_row.setVisible(level != "off")
        self.overlay_choices.setEnabled(True)
        self.position_choices.setEnabled(True)

    def set_overlay_level(self, level: str) -> None:
        self.overlay_choices.setEnabled(False)
        op_achtergrond(self, lambda: overlay_set(level), self.after_overlay)

    def set_overlay_position(self, position: str) -> None:
        self.position_choices.setEnabled(False)
        op_achtergrond(self, lambda: overlay_set("position", position), self.after_overlay)

    def after_overlay(self, result) -> None:
        if result is None:
            self.melding.toon(t("Kan de instelling niet opslaan.", "Couldn't save the setting."), "fout")
        elif result == "sign-in-needed":
            self.melding.toon(t("Log één keer opnieuw in om de prestatie-overlay te gebruiken.",
                                "Sign in again once to use the performance overlay."))
        op_achtergrond(self, overlay_status, self.show_overlay)

    # ------------------------------------------------------------------------------------ what game mode holds ---

    @staticmethod
    def paused_text(paused: list[str]) -> str:
        """What game mode holds off while you play; with game mode on, also what waits right now."""
        text = t("Updates, cloudback-up en indexeren wachten. Nachtlicht blijft uit en het scherm blijft aan.",
                 "Updates, cloud backup and file indexing wait. Night Light stays off and the screen stays on.")
        if paused:
            text += " " + t("Wacht nu: {0}.", "Waiting now: {0}.").format(", ".join(paused))
        return text

    def show_paused(self, paused) -> None:
        self.paused_row.zet_uitleg(self.paused_text(paused or []))

    def follow_switches(self) -> None:
        super().follow_switches()
        if self.isVisible():   # what waits goes with game mode
            op_achtergrond(self, gs.paused_now, self.show_paused)

    # ------------------------------------------------------------------------------------ games in gamescope ---

    def build_scope(self) -> None:
        """'Games in gamescope': the render size for bugos-scope and the launch options to paste in Steam
        (bugos_game_settings). Only shown when Steam is there (show_scope)."""
        self.scope_title = sectie(t("Gamen met gamescope", "Games in gamescope"), wrap=True)
        self.lay.addWidget(self.scope_title)
        self.scope_card = Groep()
        self.scope_card.lay.setContentsMargins(4, 4, 4, 4)
        self.lay.addWidget(self.scope_card)
        title = t("Beeldgrootte van games", "Game render size")
        self.render_choices = Keuzes([(v, gs.render_label(v)) for v in gs.RENDER_CHOICES])
        for button in self.render_choices.knoppen.values():
            button.setAccessibleDescription(title)   # the row's title for the screen reader, as on Display
        self.render_choices.gekozen.connect(self.set_render)
        self.render_row = Rij("vol_scherm", title,
                              t("Lager is sneller. FSR schaalt het op.", "Lower sizes run faster. FSR scales them up."),
                              self.render_choices)
        # Five wide choices: always under the text, so the explanation keeps the width of the row.
        self.render_row.always_below = True
        self.scope_card.voeg(self.render_row)
        # The command itself is behind Details; Copy puts it on the clipboard.
        buttons = QWidget()
        row = QHBoxLayout(buttons)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.options_details = Knop(t("Details", "Details"), "gewoon", "lijn:info")
        self.options_details.setCheckable(True)
        self.options_details.toggled.connect(self.show_options_details)
        row.addWidget(self.options_details)
        self.options_copy = Knop(t("Kopiëren", "Copy"), "gewoon", "lijn:kopieer")
        self.options_copy.clicked.connect(self.copy_launch_options)
        row.addWidget(self.options_copy)
        self.options_row = Rij("terminal", t("Startopties voor Steam", "Launch options for Steam"), "", buttons)
        self.options_row.uitleg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.scope_card.voeg(self.options_row)
        self.layer_button = Knop(t("Installeren", "Install"), "gewoon", "lijn:download")
        self.layer_button.clicked.connect(self.install_layer)
        self.layer_row = Rij("download", t("Gamescope voor Steam", "Gamescope for Steam"),
                             t("Nodig om games in gamescope te starten.", "Needed to start games in gamescope."),
                             self.layer_button)
        self.scope_card.voeg(self.layer_row)
        self.scope = {}
        for w in (self.scope_title, self.scope_card, self.layer_row):
            w.hide()

    def show_scope(self, status) -> None:
        self.scope = status or {}
        # Only with Steam: Steam from Flathub brings its own gamescope (the add-on), Steam that sees /usr/bin needs
        # the gamescope of the image.
        offered = bool(status) and (status["kind"] == "flatpak" or
                                    (status["kind"] == "native" and (bi.VOORBEELD or bestaat("gamescope"))))
        self.scope_title.setVisible(offered)
        self.scope_card.setVisible(offered)
        # Whether games run in it: BugOS cannot see what was pasted in Steam, but these two are only for that.
        self.deps.update(gamescope_used=offered and bool(status["render"] or
                                                         (status["kind"] == "flatpak" and status["layer"])))
        if not offered:
            return
        if status["render"] in self.render_choices.knoppen:
            self.render_choices.zet(status["render"])
        self.options_row.zet_uitleg(status["options"] if self.options_details.isChecked() else "")
        self.layer_row.setVisible(status["kind"] == "flatpak" and not status["layer"])
        self.layer_button.setEnabled(True)

    def show_options_details(self, shown: bool) -> None:
        self.options_row.zet_uitleg(self.scope.get("options", "") if shown else "")

    def set_render(self, value: str) -> None:
        in_order(self, lambda: gs.set_render_preset(value), lambda ok: self.after_render(value, ok))

    def after_render(self, value: str, ok) -> None:
        if not ok:
            self.melding.toon(t("Kan de instelling niet opslaan.", "Couldn't save the setting."), "fout")
        op_achtergrond(self, gs.scope_status, self.show_scope)
        if ok and self.scope.get("kind") == "flatpak":
            self.melding.toon(t("Opgeslagen. Kopieer de startopties opnieuw naar Steam.",
                                "Saved. Copy the launch options to Steam again."), "goed")

    def copy_launch_options(self) -> None:
        options = self.scope.get("options", "")
        if not options:
            return
        QApplication.clipboard().setText(options)
        self.melding.toon(t("Gekopieerd", "Copied"), "goed")

    def install_layer(self) -> None:
        self.layer_button.setEnabled(False)
        self.melding.toon(t("Gamescope voor Steam wordt geïnstalleerd…", "Installing gamescope for Steam…"),
                          seconden=0)
        runtime = self.scope.get("runtime")
        op_achtergrond(self, lambda: gs.install_layer(runtime), self.after_layer)

    def after_layer(self, result) -> None:
        if result == "installed":
            self.melding.toon(t("Gamescope voor Steam is geïnstalleerd.", "Gamescope for Steam is installed."), "goed")
        else:
            # The network, or no administrator's password (asked by polkit): the Store's queue logs which.
            self.melding.toon(t("Kan gamescope voor Steam niet installeren.", "Couldn't install gamescope for Steam."),
                              "fout")
        op_achtergrond(self, gs.scope_status, self.show_scope)

    # ------------------------------------------------------------------------------------------- HDR in games ---

    def build_hdr_games(self) -> None:
        """'HDR in games': only shown when a screen can do HDR (or it is on already), see show_hdr_games."""
        self.hdr_games_title = sectie(t("HDR voor games", "HDR in games"), wrap=True)
        self.lay.addWidget(self.hdr_games_title)
        self.hdr_games_card = Groep()   # a card without its own heading: the heading above can hide with it
        self.hdr_games_card.lay.setContentsMargins(4, 4, 4, 4)
        self.lay.addWidget(self.hdr_games_card)
        self.hdr_games_switch = schuifje(False, self.set_hdr_games)
        self.hdr_games_switch.setEnabled(bi.VOORBEELD)   # until we know how it is
        self.hdr_games_row = Rij("zon", t("HDR voor games", "HDR in games"),
                                 t("HDR voor Windows-games in Steam. Werkt met GE-Proton.",
                                   "HDR for Windows games in Steam. Works with GE-Proton."),
                                 self.hdr_games_switch)
        self.hdr_games_card.voeg(beta_row(self.hdr_games_row, "spelen", "hdr-in-games"))
        # Games only get HDR from a screen with HDR on: the row says so, with a link to Display > HDR.
        self.hdr_off_line = self.deps.attach("gaming-hdr-games-display", self.hdr_games_row)
        # A game set to HDR Off in Recent games turns HDR off while it runs.
        self.deps.attach("gaming-hdr-games-game-off", self.hdr_games_row)
        # Games in gamescope do not use this switch (show_scope).
        self.deps.attach("gaming-hdr-games-gamescope", self.hdr_games_row)
        for w in (self.hdr_games_title, self.hdr_games_card):
            w.hide()

    def show_hdr_games(self, result) -> None:
        screens, on = result if result else (None, False)
        offered = hdr.hdr_screen_present(screens) or on
        self.hdr_games_title.setVisible(offered)
        self.hdr_games_card.setVisible(offered)
        self.hdr_games_switch.zet_stil(on)
        self.hdr_games_switch.setEnabled(True)
        self.deps.update(hdr_games_offered=bool(offered), hdr_games=bool(on),
                         display_hdr=any(s.hdr_on for s in (screens or {}).values()))
        # HDR per game (Recent games) only with a screen that can do HDR; otherwise it is not offered at all.
        present = hdr.hdr_screen_present(screens)
        if not present:
            log_hidden("Gaming > Recent games > HDR", "no screen that is on can do HDR (kscreen-doctor -j)"
                       if screens is not None else "the screens could not be read (kscreen-doctor)")
        if present != self.hdr_present:
            self.hdr_present = present
            for key, (row, _button) in self.game_rows.items():
                row.zet_uitleg(self.game_summary(gp.profile(self.games_data, key)))

    def set_hdr_games(self, on: bool) -> None:
        self.hdr_games_switch.setEnabled(False)
        op_achtergrond(self, lambda: (hg.set_on(on), hg.steam_installed(), hg.steam_running()),
                       lambda r: self.after_hdr_games(on, r))

    def after_hdr_games(self, on: bool, result) -> None:
        self.hdr_games_switch.setEnabled(True)
        if not result or not result[0]:
            self.hdr_games_switch.zet_stil(not on)
            self.melding.toon(t("Kan de instelling niet opslaan.", "Couldn't save the setting."), "fout")
            return
        _ok, installed, running = result
        now = t("HDR voor games staat aan.", "HDR in games is on.") if on else \
            t("HDR voor games staat uit.", "HDR in games is off.")
        if running:
            self.melding.toon(now + " " + t("Start Steam opnieuw om het toe te passen.",
                                            "Restart Steam to apply it."), "goed",
                              t("Steam opnieuw starten", "Restart Steam"), lambda: self.restart_steam(on), seconden=0)
        elif installed:
            self.melding.toon(now + " " + t("Het geldt nadat je opnieuw inlogt.",
                                            "It applies after you sign in again."), "goed",
                              t("Steam starten", "Start Steam"), lambda: self.restart_steam(on), seconden=0)
        else:
            self.melding.toon(now + " " + t("Het geldt nadat je opnieuw inlogt.",
                                            "It applies after you sign in again."), "goed")

    def restart_steam(self, on: bool) -> None:
        self.melding.toon(t("Steam wordt gestart…", "Starting Steam…"), seconden=0)
        op_achtergrond(self, lambda: hg.restart_steam(on), self.after_steam)

    def after_steam(self, result) -> None:
        if result == "started":
            self.melding.toon(t("Steam start.", "Steam is starting."), "goed")
        elif result == "still_running":
            self.melding.toon(t("Kan Steam niet sluiten. Sluit eerst de game.", "Couldn't close Steam. Close the game "
                                "first."), "let_op")
        else:
            self.melding.toon(t("Kan Steam niet starten.", "Couldn't start Steam."), "fout")

    # -------------------------------------------------------------------------------------------- anti-cheat ---

    def build_anticheat(self) -> None:
        """'Ready for anti-cheat': a short checklist (bugos_anticheat reads it all without root)."""
        g = self.kaart(t("Klaar voor anti-cheat?", "Ready for anti-cheat?"))
        self.anticheat_card = g
        beta_next_to(self.lay.itemAt(self.lay.indexOf(g) - 1).widget(), "spelen", "section-ready-for-anti-cheat")
        self.anticheat_summary = Rij("slot", t("Even kijken…", "Checking…"),
                                     t("Secure Boot, TPM, IOMMU, kernel, lockdown en stuurprogramma's.",
                                       "Secure Boot, TPM, IOMMU, kernel, lockdown and drivers."), klikbaar=True)
        # An expander: closed it shows only what still needs doing.
        self.anticheat_open = False
        self.anticheat_items: list = []
        self.anticheat_summary.setProperty("uitklapbaar", True)
        self.anticheat_summary.geklikt.connect(self.toggle_anticheat)
        g.voeg(self.anticheat_summary)
        self.anticheat_rows: dict[str, tuple[StatusRow, Chip]] = {}
        self.key_buttons: dict[str, Knop] = {}   # only there when the Nvidia driver needs its key before Secure Boot
        self.key_waits = False                   # the key was asked for, and waits for a restart
        for key in ac.KEYS:
            chip = right = Chip("", "grijs")
            title = ac.title(ac.Item(key, ac.UNKNOWN))
            if key in ("secure_boot", "drivers"):
                button = self.key_buttons[key] = Knop("", "rand")
                button.setAccessibleDescription(title)
                button.clicked.connect(lambda _c=False: self.nvidia_key())
                button.hide()
                right = QWidget()
                side = QHBoxLayout(right)
                side.setContentsMargins(0, 0, 0, 0)
                side.setSpacing(8)
                side.addWidget(button)
                side.addWidget(chip)
            row = StatusRow("info", title, "", right)
            row.hide()
            g.voeg(row)
            self.anticheat_rows[key] = (row, chip)
        self.never_row = Rij("info", t("Games die nooit werken", "Games that never work"), ac.never_text())
        g.voeg(self.never_row)
        self.fold_anticheat()

    def toggle_anticheat(self) -> None:
        self.anticheat_open = not self.anticheat_open
        self.fold_anticheat()

    def fold_anticheat(self) -> None:
        show = self.anticheat_open
        self.anticheat_summary.setProperty("uitgeklapt", show)
        if self.anticheat_summary.pijl is not None:   # down while open, right while closed, like every expander here
            zet_label_icoon(self.anticheat_summary.pijl, lijn_icoon("onder" if show else "rechts", "tekst3", 16, gekozen=None), 16)
        for item in self.anticheat_items:
            self.anticheat_rows[item.key][0].setVisible(show or item.state in (ac.BAD, ac.WARN))
        self.never_row.setVisible(show)

    def show_anticheat(self, items) -> None:
        items = items or []
        head, line = ac.verdict_text(items) if items else (
            t("Controleren lukte niet", "Checking did not work"), t("Probeer het later nog eens.", "Try again later."))
        self.anticheat_summary.zet_titel(head)
        self.anticheat_summary.zet_uitleg(line)
        self.anticheat_summary.zet_icoon({"ready": "vink", "not_ready": "uitroep"}.get(ac.verdict(items), "info")
                                         if items else "info")
        self.key_waits = any(item.why == "key_confirm" for item in items)
        for item in items:
            row, chip = self.anticheat_rows[item.key]
            row.zet_icoon(self.STATE_ICON[item.state])
            row.zet_uitleg(ac.explanation(item))
            chip.setText(ac.status_word(item))
            chip.soort = self.STATE_CHIP[item.state]
            chip.thema_veranderd()
            button = self.key_buttons.get(item.key)
            if button is not None:
                button.setText(t("Opnieuw opstarten", "Restart") if self.key_waits else t("Sleutel toevoegen", "Add key"))
                button.setVisible(item.why in ("key_add", "key_confirm"))
                row.resizeEvent(QResizeEvent(row.size(), row.size()))   # is there room for it next to the text?
        self.anticheat_items = items
        self.fold_anticheat()

    def nvidia_key(self) -> None:
        """'Add key': ask this computer to trust the key of the Nvidia driver, as root (bugos-nvidia-key; the Store does the
        same). 'Restart': that was done already."""
        import bugos_drivers as dr
        if self.key_waits:
            self.after_nvidia_key(0)
            return
        for button in self.key_buttons.values():
            button.setEnabled(False)
        op_achtergrond(self, lambda: draai(*dr.KEY_COMMAND, timeout=900)[0], self.after_nvidia_key)

    def after_nvidia_key(self, code) -> None:
        for button in self.key_buttons.values():
            button.setEnabled(True)
        op_achtergrond(self, ac.check, self.show_anticheat)
        if code == 0:
            from bugos_store_drivers import ask_restart
            if ask_restart(self.window()):
                herstart()
        elif code != 126:   # 126 (pkexec): you closed the password window yourself
            self.melding.toon(t("De sleutel kon niet worden toegevoegd.", "The key could not be added."), "fout")

    def ververs(self) -> None:
        self.ververs_schakels()
        op_achtergrond(self, gp.load, self.show_games)
        op_achtergrond(self, lambda: (hdr.read(), hg.status()), self.show_hdr_games)
        op_achtergrond(self, gs.paused_now, self.show_paused)
        op_achtergrond(self, overlay_status, self.show_overlay)
        show_keys(self, {OVERLAY_SHORTCUT: self.shortcut_chip.show_keys})
        op_achtergrond(self, gs.scope_status, self.show_scope)
        op_achtergrond(self, ac.check, self.show_anticheat)


class OverPagina(Blad):
    sleutel, icoon = "over", "info"
    titel_nl, titel_en = "Over deze computer", "About this computer"
    zoekwoorden = ("opslag schijfruimte schijf ruimte computernaam naam van deze computer over versie processor geheugen naam computer systeem info about about this computer version "
                   "processor cpu memory ram name computer system info information")

    def bouw(self) -> None:
        boven = Kaart(marge=24, ruimte=18, richting="h")
        logo = QLabel()
        zet_label_icoon(logo, logo_icoon, 56)
        boven.lay.addWidget(logo)
        blok = QVBoxLayout()
        blok.setSpacing(2)
        # De versie op de regel eronder (die breekt af): een lang versienummer in de grote letter schoof de pagina met
        # grote letters op een smal scherm opzij.
        blok.addWidget(label("BugOS", "groot", wrap=False))
        regel = t("Gebouwd op Fedora en KDE.", "Built on Fedora and KDE.")
        v = versie()
        if v:
            regel = t("Versie", "Version") + " " + v + " · " + regel
        blok.addWidget(label(regel, "sub"))
        boven.lay.addLayout(blok, 1)
        self.lay.addWidget(boven)
        g = self.kaart()
        self.info = systeem_info()
        self.values: dict[str, QLabel] = {}
        for sleutel, waarde in self.info:
            # De waarde krijgt de vrije breedte (rechts uitgelijnd): een lange processornaam past op één regel, en
            # breekt alleen af als het echt niet past. Marges zoals een gewone Rij.
            rij = QWidget()
            rij.setObjectName("info")
            r = QHBoxLayout(rij)
            r.setContentsMargins(14, 12, 12, 12)
            r.setSpacing(16)
            r.addWidget(label(sleutel, "klein", wrap=False), 0, Qt.AlignmentFlag.AlignVCenter)
            w = self.values[sleutel] = label(waarde, "kop3", kopieerbaar=True)
            w.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            r.addWidget(w, 1)
            g.voeg(rij)
        # How the space is used (your drives, and what takes up the most) is a page of Files: 'Storage', at the bottom
        # of its sidebar. It was 'This computer' among the drives there.
        opslag = Rij("taart", t("Opslag bekijken", "View storage"),
                     t("Schijven, vrije ruimte en wat de meeste ruimte inneemt",
                       "Drives, free space and what takes up the most space"),
                     klikbaar=True)
        opslag.geklikt.connect(lambda: start("bugos-files", "computer:/"))
        g.voeg(opslag)
        kopieer = Knop(t("Gegevens kopiëren", "Copy details"), "gewoon", "lijn:kopieer")
        kopieer.clicked.connect(self.kopieer)
        self.lay.addWidget(kopieer, 0, Qt.AlignmentFlag.AlignLeft)
        # All KDE settings, for whoever wants more, out of sight of the rest (Bugie test). They are on the Advanced tab
        # of this group (bugos_settings_advanced), in BugOS, not in the KDE System Settings app.
        g = self.kaart(t("Geavanceerd", "Advanced"))
        meer = Rij("code", t("Geavanceerde instellingen", "Advanced settings"),
                   t("Meer instellingen, voor gevorderden", "More settings, for advanced users"), klikbaar=True)
        meer.geklikt.connect(lambda: self.venster.ga_naar("geavanceerd"))
        g.voeg(meer)

    def ververs(self) -> None:
        """The free space, and the name of the computer, can have changed since the page was made (B290)."""
        self.info = systeem_info()
        for name, value in self.info:
            if name in self.values:
                self.values[name].setText(value)

    def kopieer(self) -> None:
        self.ververs()
        QApplication.clipboard().setText("\n".join(f"{k}: {v}" for k, v in self.info))
        self.melding.toon(t("Gekopieerd.", "Copied."), "goed")
