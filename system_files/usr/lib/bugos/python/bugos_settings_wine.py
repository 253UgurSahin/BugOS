"""BugOS Settings: the Wine part of Apps and gaming > Windows apps (WindowsAppsPage in bugos_settings_windows_vm).

Everything about Windows apps is on that one page, like Installed apps in Windows: install an .exe or .msi, open or
uninstall what is installed, Microsoft 365 in Start, and under Advanced the Microsoft components, drive C: and
starting over. The logic is bugos_windows (no Qt); the command 'bugos-windows' does the slow work.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import bugos_config as bi
import bugos_windows as w
from bugos_base import start, start_process
from bugos_settings_onderdelen import op_achtergrond, schuifje
from bugos_ui import Chip, Knop, Rij, leeg_groep, lijn_icoon, t, vraag_ja, zet_label_icoon
from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QWidget

# /usr/bin/bugos-windows, or the one next to this file in the repository.
BUGOS_WINDOWS = Path(__file__).resolve().parents[3] / "bin" / "bugos-windows"

# Sample programs for screenshots and the settings index (BUGOS_INSTELLINGEN_VOORBEELD).
SAMPLE_PROGRAMS = [{"sleutel": "Notepad++", "naam": "Notepad++ (64-bit x64)"},
                   {"sleutel": "7-Zip", "naam": "7-Zip 24.08 (x64)"}]


def starter_icon(starter: Path | None) -> QIcon | str:
    """The icon Wine made for a program (Icon= of its start menu entry), else the Windows program icon."""
    fallback = QIcon.fromTheme("bugos-exe", QIcon.fromTheme("application-x-ms-dos-executable"))
    if fallback.isNull():
        fallback = "computer"   # no icon theme: the row's line icon
    if starter is None:
        return fallback
    try:
        lines = starter.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return fallback
    name = next((line[5:].strip() for line in lines if line.startswith("Icon=")), "")
    if not name:
        return fallback
    import bugos_pictures   # Icon= of a starter Wine wrote: a name or a file from outside
    icon = bugos_pictures.icon(name)
    return fallback if icon.isNull() else icon


def side_by_side(*widgets: QWidget) -> QWidget:
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    for widget in widgets:
        lay.addWidget(widget)
    return box


class WineSection:
    """The rows of the Windows programs that run with Wine. A mix-in of the Windows apps page (a Blad)."""

    def build_wine(self) -> None:
        self.programs: list[dict] | None = None   # None: not read yet
        self.removing = ""                        # the key of the program that is being uninstalled
        self.adding = ""                          # the component that is being installed
        self.jobs: list[tuple[subprocess.Popen, object]] = []   # (process, what to do when it ends)
        self.job_timer = QTimer(self)
        self.job_timer.setInterval(500)
        self.job_timer.timeout.connect(self.look_at_jobs)

        card = self.kaart()
        self.install = Knop(t("Bestand kiezen…", "Choose file…"), "hoofd", "lijn:download")
        self.install.clicked.connect(lambda _c=False: self.choose_installer())
        card.voeg(Rij("download", t("Een Windows-app installeren", "Install a Windows app"),
                      t("Of dubbelklik op een .exe- of .msi-bestand", "Or double-click an .exe or .msi file"),
                      self.install))

        self.programs_card = self.kaart(t("Geïnstalleerd", "Installed"))

        card = self.kaart(t("Office", "Office"))
        self.office = schuifje(False if bi.VOORBEELD else w.office_staat(), self.set_office)
        card.voeg(Rij("document", t("Microsoft 365 in Start", "Microsoft 365 in Start"),
                      t("Word, Excel, PowerPoint, Outlook, OneDrive en Teams als web-apps",
                        "Word, Excel, PowerPoint, Outlook, OneDrive and Teams as web apps"), self.office))

    def build_wine_advanced(self) -> None:
        """Advanced, closed until you open it: Microsoft components, drive C: and starting over."""
        card = self.kaart(t("Compatibiliteit", "Compatibility"))
        self.advanced_open = False
        self.advanced_row = Rij("code", t("Geavanceerd", "Advanced"),
                                t("Onderdelen van Microsoft, C:-schijf, opnieuw beginnen",
                                  "Microsoft components, drive C:, start over"), klikbaar=True, pijl=True)
        self.advanced_row.setProperty("uitklapbaar", True)   # an expander: a screen reader hears expanded/collapsed
        self.advanced_row.geklikt.connect(self.toggle_advanced)
        card.voeg(self.advanced_row)

        self.component_rows: dict[str, tuple[Rij, Knop, Chip]] = {}
        for name, nl, en, about_nl, about_en in w.ONDERDELEN:
            add = Knop(t("Toevoegen", "Add"), "rand")
            add.setAccessibleDescription(t(nl, en))
            add.clicked.connect(lambda _c=False, n=name, x=t(nl, en): self.add_component(n, x))
            there = Chip(t("Geïnstalleerd", "Installed"), "goed")
            row = Rij("doos", t(nl, en), t(about_nl, about_en), side_by_side(add, there))
            card.voeg(row)
            self.component_rows[name] = (row, add, there)

        self.drive = Knop(t("Openen", "Open"), "rand", "lijn:openen")
        self.drive.clicked.connect(lambda _c=False: self.open_drive())
        self.drive_row = Rij("schijf", t("C:-schijf", "Drive C:"),
                             t("De bestanden van je Windows-apps", "The files of your Windows apps"), self.drive)
        card.voeg(self.drive_row)
        self.reset = Knop(t("Opnieuw beginnen…", "Start over…"), "stil", "lijn:verversen")
        self.reset.clicked.connect(lambda _c=False: self.ask_reset())
        self.reset_row = Rij("verversen", t("Windows-apps opnieuw instellen", "Reset Windows apps"),
                             t("Begint met een lege Windows-map en bewaart de oude",
                               "Starts with an empty Windows folder and keeps the old one"), self.reset)
        card.voeg(self.reset_row)
        self.show_advanced()

    # ---------------------------------------------------------------------------------------------- showing ---

    def toggle_advanced(self) -> None:
        self.advanced_open = not self.advanced_open
        self.show_advanced()

    def show_advanced(self) -> None:
        show = self.advanced_open
        self.advanced_row.setProperty("uitgeklapt", show)
        if self.advanced_row.pijl is not None:   # down while open, right while closed, like every expander here
            zet_label_icoon(self.advanced_row.pijl, lijn_icoon("onder" if show else "rechts", "tekst3", 16,
                                                               gekozen=None), 16)
        for row, _add, _there in self.component_rows.values():
            row.setVisible(show)
        self.drive_row.setVisible(show)
        self.reset_row.setVisible(show)

    def read_wine(self) -> None:
        """Read the programs again; Wine answers in the background (it needs a second or more)."""
        self.show_components()
        if bi.VOORBEELD:
            self.show_programs(SAMPLE_PROGRAMS)
        elif not w.is_klaar():
            self.show_programs([])
        else:
            if self.programs is None:
                quick = w.programmas(ask_wine=False)   # from Wine's registry files, at once
                if quick:
                    self.show_programs(quick)
                else:
                    self.show_programs(None)
            op_achtergrond(self, w.programmas, self.show_programs)

    def show_programs(self, programs: list[dict] | None) -> None:
        self.programs = programs
        leeg_groep(self.programs_card)
        if not programs:
            self.programs_card.voeg(Rij("apps", t("Laden…", "Loading…") if programs is None else
                                        t("Nog geen Windows-apps", "No Windows apps yet")))
            return
        for p in programs:
            starter = None if bi.VOORBEELD else w.starter_voor(p["naam"])
            buttons = []
            if starter is not None or bi.VOORBEELD:
                open_ = Knop(t("Openen", "Open"), "rand", "lijn:openen")
                open_.setAccessibleDescription(p["naam"])
                open_.clicked.connect(lambda _c=False, s=starter: self.open_program(s))
                buttons.append(open_)
            busy = p["sleutel"] == self.removing
            remove = Knop(t("Bezig…", "Working…") if busy else t("Verwijderen", "Uninstall"), "stil",
                          "lijn:prullenbak")
            remove.setAccessibleDescription(p["naam"])
            remove.setEnabled(not self.removing)
            remove.clicked.connect(lambda _c=False, p=p: self.uninstall(p))
            buttons.append(remove)
            self.programs_card.voeg(Rij(starter_icon(starter), p["naam"], "", side_by_side(*buttons)))

    def show_components(self) -> None:
        if bi.VOORBEELD:
            installed = {"vcrun2022"}
        else:
            installed = w.onderdelen_erop() if w.is_klaar() else set()
        for name, (_row, add, there) in self.component_rows.items():
            add.setVisible(name not in installed)
            add.setEnabled(not self.adding)
            add.setText(t("Bezig…", "Working…") if self.adding == name else t("Toevoegen", "Add"))
            there.setVisible(name in installed)
        ready = bi.VOORBEELD or w.is_klaar()
        self.drive.setEnabled(ready)
        self.reset.setEnabled(ready and not self.adding and not self.removing)

    # ---------------------------------------------------------------------------------------------- actions ---

    def watch(self, process: subprocess.Popen, done) -> None:
        self.jobs.append((process, done))
        self.job_timer.start()

    def look_at_jobs(self) -> None:
        running = []
        for process, done in self.jobs:
            if process.poll() is None:
                running.append((process, done))
            else:
                done(process.returncode)
        # done() may have added a job of its own
        self.jobs = running + [j for j in self.jobs if j[0].poll() is None and j not in running]
        if not self.jobs:
            self.job_timer.stop()

    def choose_installer(self) -> None:
        import bugos_kiezer as kiezer   # the BugOS file chooser
        path = kiezer.kies_bestand(self, t("Een Windows-app kiezen", "Choose a Windows app"),
                                   str(Path.home() / "Downloads"),
                                   t("Windows-apps", "Windows apps") + " (*.exe *.msi)")
        if path and (process := start_process("bugos-exe", path)):
            self.watch(process, lambda _code: self.read_wine())

    def open_program(self, starter: Path | None) -> None:
        if not bi.VOORBEELD and starter is not None:
            start("gio", "launch", str(starter))

    def uninstall(self, p: dict) -> None:
        """Like Windows: the one uninstall window asks, runs the program's own uninstaller and tidies Start."""
        if bi.VOORBEELD or self.removing or not w.SLEUTEL.match(p["sleutel"]):
            return
        self.removing = p["sleutel"]
        self.show_programs(self.programs)

        def done(code) -> None:
            self.removing = ""
            if code == 0:
                self.programs = [x for x in self.programs or [] if x["sleutel"] != p["sleutel"]]
                self.melding.toon(t("{} is verwijderd.", "{} has been uninstalled.").format(p["naam"]), "goed")
            elif code == 1:
                self.melding.toon(t("{} staat er nog.", "{} is still installed.").format(p["naam"]), "info")
            self.show_programs(self.programs)
            self.read_wine()

        process = start_process(sys.executable, "-I", str(BUGOS_WINDOWS), "uninstall", p["sleutel"])
        if process is None:
            done(1)
        else:
            self.watch(process, done)

    def add_component(self, name: str, title: str) -> None:
        if self.adding or bi.VOORBEELD:
            return
        if not w.is_klaar():
            self.melding.toon(t("Installeer eerst een Windows-app.", "Install a Windows app first."), "info")
            return
        self.adding = name
        self.show_components()
        self.melding.toon(t("{} wordt toegevoegd…", "Adding {}…").format(title), "info", seconden=0)

        def done(code) -> None:
            self.adding = ""
            if code == 0:
                self.melding.toon(t("{} is toegevoegd.", "{} has been added.").format(title), "goed")
            else:
                self.melding.toon(t("Kan {} niet toevoegen. Controleer je internetverbinding.",
                                    "Couldn't add {}. Check your internet connection.").format(title), "fout")
            self.show_components()

        # Its own session (start_process): closing Settings does not stop a component halfway.
        process = start_process(sys.executable, str(BUGOS_WINDOWS), "onderdeel", name)
        if process is None:
            done(1)
        else:
            self.watch(process, done)

    def set_office(self, on: bool) -> None:
        if bi.VOORBEELD:
            return
        try:
            w.office_aan() if on else w.office_uit()
        except OSError:   # a full disk
            self.office.zet_stil(not on)
            self.melding.toon(t("Kan Start niet bijwerken.", "Couldn't update Start."), "fout")

    def open_drive(self) -> None:
        if not bi.VOORBEELD:
            start("bugos-files", str(w.prefix() / "drive_c"))

    def ask_reset(self) -> None:
        if not vraag_ja(self, t("Windows-apps opnieuw instellen?", "Reset Windows apps?"),
                        t("Je Windows-apps verdwijnen uit Start. De oude Windows-map blijft bewaard in "
                          "~/.local/share/bugos.",
                          "Your Windows apps are removed from Start. The old Windows folder is kept in "
                          "~/.local/share/bugos."),
                        t("Opnieuw instellen", "Reset"), enter_is_nee=True) or bi.VOORBEELD:
            return
        old = w.opnieuw_beginnen()
        self.melding.toon(t("Klaar. De oude map heet nu {}.", "Done. The old folder is now called {}.").format(
            old.name) if old else t("Klaar.", "Done."), "goed")
        self.programs = None
        self.read_wine()
