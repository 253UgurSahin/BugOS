"""BugOS Settings: Updates and system > Troubleshoot (TroubleshootPage, key 'troubleshoot').

Where Windows 11 puts it (Settings > System > Troubleshoot): one line at the top ("No problems found" / "2 problems
found") with Check again, the problems with their fix ("Sound · Muted · Unmute"), then every troubleshooter with
its state and, where it has one, its action. At the bottom the system report: Save report… writes one archive with
system logs and hardware details and no personal files (bugos_report), like macOS "Save System Report"; Copy results
puts the short text on the clipboard.

The checks are in bugos_troubleshoot (also `bugos-help --tekst`); details go to the journal (journalctl -t
bugos-troubleshoot). The page checks when it opens, in the background; a fix runs in the background too and the page
checks again afterwards. A fix that belongs to another page (Wi-Fi, Startup apps, an app's Advanced options) opens
that page in this window.
"""

from __future__ import annotations

import bugos_config as bi
import bugos_report as report
import bugos_troubleshoot as ts
from bugos_settings_onderdelen import Blad, op_achtergrond, schuifje, run_dialog
from bugos_ui import Groep, Knop, Rij, label, leeg_groep, lijn_icoon, px, sectie, start, t, vraag_ja
from PySide6.QtCore import QSize, QTimer
from PySide6.QtWidgets import QApplication, QBoxLayout, QDialog, QHBoxLayout, QLayout, QVBoxLayout, QWidget

STAND_KLEUR = {ts.PROBLEEM: "fout", ts.LET_OP: "let_op"}


def voorbeeld_uitslagen() -> list[ts.Uitslag]:
    """What the page shows with BUGOS_INSTELLINGEN_VOORBEELD (screenshots, layout tests): the owner's PC with the
    sound muted and a slow start."""
    U = ts.Uitslag
    rijen = [
        ("controle_internet", U(t("Internet", "Internet"), ts.OK, t("Verbonden", "Connected"))),
        ("controle_wifi", U(t("Wifi", "Wi-Fi"), ts.OK, t("Geen wifi-adapter", "No Wi-Fi adapter"))),
        ("controle_bluetooth", U("Bluetooth", ts.OK, t("Aan", "On"))),
        ("controle_geluid", U(t("Geluid", "Sound"), ts.PROBLEEM, t("Gedempt", "Muted"), lambda: None,
                              t("Dempen opheffen", "Unmute"))),
        ("check_sound_output", U(t("Geluidsuitvoer", "Sound output"), ts.OK, t("Werkt", "Working"))),
        ("check_bluetooth_audio", U(t("Bluetooth-audio", "Bluetooth audio"), ts.OK,
                                       t("Geen apparaat verbonden", "No device connected"))),
        ("controle_printer", U(t("Printer", "Printer"), ts.OK, t("Klaar", "Ready"))),
        ("controle_opslag", U(t("Opslag", "Storage"), ts.OK, t("{} GB vrij", "{} GB free").format(1630))),
        ("controle_updates", U(t("Updates", "Updates"), ts.OK, t("Geen herstart nodig", "No restart needed"))),
        ("check_startup", U(t("Opstarten", "Startup"), ts.LET_OP, t("Trage start", "Slow startup"), lambda: None,
                                 t("Opstart-apps", "Startup apps"), instelling="opstarten",
                                 acties=[(t("Niet wachten op het netwerk", "Don't wait for the network"),
                                          lambda: None)])),
        ("check_apps", U(t("Apps", "Apps"), ts.OK, t("Geen crashes", "No crashes"),
                            acties=[(t("Alle apps repareren", "Repair all apps"), lambda: None)])),
        ("check_sleep", U(t("Slaapstand", "Sleep"), ts.OK, t("Normaal", "Normal"))),
        ("check_app_scaling", U(t("Schaal van apps", "App scaling"), ts.OK, t("Scherp", "Sharp"))),
        ("controle_videokaart", U(t("Videokaart", "Graphics card"), ts.OK, t("Standaardinstellingen", "Default settings"))),
    ]
    for sleutel, u in rijen:
        u.sleutel, u.icoon = sleutel, ts.ICONEN.get(sleutel, "")
    return [u for _, u in rijen]


class Buttons(QWidget):
    """A row's buttons side by side, or one under the other when the row is too narrow for them (Settings on half
    the screen). Its size hint stays the side-by-side width, so the row first moves them under its text."""

    def __init__(self, knoppen: list):
        super().__init__()
        self.buttons = list(knoppen)
        self.lay = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(8)
        self.lay.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        for k in self.buttons:
            self.lay.addWidget(k)

    def _naast(self) -> int:
        return sum(k.sizeHint().width() for k in self.buttons) + self.lay.spacing() * max(0, len(self.buttons) - 1)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._naast(), self.lay.sizeHint().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(max((k.minimumSizeHint().width() for k in self.buttons), default=0),
                     self.lay.minimumSize().height())

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        richting = QBoxLayout.Direction.LeftToRight if self.width() >= self._naast() else \
            QBoxLayout.Direction.TopToBottom
        if self.lay.direction() != richting:
            self.lay.setDirection(richting)
            self.updateGeometry()


class ReportDialog(QDialog):
    """Save report: what is in it (one line, Details for the file list), whether the app list goes in, and for
    someone without access to the system journal whether to add it with an administrator's password."""

    def __init__(self, parent: QWidget | None, can_read_journal: bool):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle(t("Rapport opslaan", "Save report"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(t("Systeemrapport opslaan", "Save system report"), "kop2"))
        # Without journal access the line names system logs only once the switch below adds them.
        self.summary = label(report.summary(can_read_journal), "sub")
        lay.addWidget(self.summary)
        g = Groep()
        g.lay.setContentsMargins(4, 4, 4, 4)
        self.apps = schuifje(True, lambda _on: None)
        g.voeg(Rij("apps", t("Geïnstalleerde apps opnemen", "Include installed apps"), "", self.apps))
        self.logs = schuifje(False, lambda on: self.summary.setText(report.summary(can_read_journal or on)))
        self.logs_row = Rij("slot", t("Systeemlogboeken opnemen", "Include system logs"),
                            t("Vraagt het wachtwoord van een beheerder.", "Asks for an administrator's password."),
                            self.logs)
        g.voeg(self.logs_row)
        self.logs_row.setVisible(not can_read_journal)
        lay.addWidget(g)
        self.details = label("\n".join(report.file_list()), "klein")
        self.details.hide()
        self.details_button = Knop(t("Details", "Details"), "stil", "lijn:info")
        self.details_button.setCheckable(True)
        self.details_button.toggled.connect(self.details.setVisible)
        lay.addWidget(self.details)
        row = QHBoxLayout()
        row.addWidget(self.details_button)
        row.addStretch(1)
        cancel = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        cancel.clicked.connect(self.reject)
        self.save = Knop(t("Opslaan", "Save"), "hoofd", "lijn:opslaan")
        self.save.clicked.connect(self.accept)
        self.save.setDefault(True)
        row.addWidget(cancel)
        row.addWidget(self.save)
        lay.addLayout(row)
        self.setMinimumWidth(px(460))


class TroubleshootPage(Blad):
    sleutel, icoon = "troubleshoot", "handig"
    titel_nl, titel_en = "Probleemoplossing", "Troubleshoot"
    uitleg_nl, uitleg_en = "Veelvoorkomende problemen vinden en oplossen.", "Find and fix common problems."
    zoekwoorden = ("probleemoplossing problemen oplossen troubleshoot troubleshooter fix repair repareren herstellen "
                   "er werkt iets niet something is not working help hulp geluid sound hdmi displayport bluetooth "
                   "audio headset printer afdrukwachtrij print queue opslag storage ruimte vrijmaken free up space "
                   "opstarten startup trage start slow boot crash crashes apps wazig blurry scaling schaal "
                   "rapport report system report systeemrapport logboek logs diagnostics diagnose")

    def bouw(self) -> None:
        self.laatste: list[ts.Uitslag] = []
        self.bezig = False
        self.fixes = 0                   # fixes running now (no new check meanwhile)
        self.missed = False              # the check after a fix has to wait for a check or fix that is busy
        self.tried: dict[str, str] = {}  # troubleshooter -> what it said before a fix that gave no answer of its own
        self.before: dict[str, str] = {}  # the same, for the check that runs now
        self.report_busy = False
        self.knoppen: dict[str, list] = {}

        top = self.kaart()
        self.opnieuw = Knop(t("Opnieuw controleren", "Check again"), "rand", "lijn:verversen")
        self.opnieuw.clicked.connect(self.ververs)
        self.status_row = Rij("handig", t("Controleren…", "Checking…"), "", self.opnieuw)
        top.voeg(self.status_row)

        self.problemen_kop = sectie(t("Problemen", "Problems"), wrap=True)
        self.lay.addWidget(self.problemen_kop)
        self.problemen = Groep()
        self.problemen.lay.setContentsMargins(4, 4, 4, 4)
        self.lay.addWidget(self.problemen)
        self.lay.addWidget(sectie(t("Probleemoplossers", "Troubleshooters"), wrap=True))
        self.overig = Groep()
        self.overig.lay.setContentsMargins(4, 4, 4, 4)
        self.lay.addWidget(self.overig)

        rapport = self.kaart(t("Rapport", "Report"))
        self.kopieer = Knop(t("Resultaten kopiëren", "Copy results"), "stil", "lijn:kopieer")
        self.kopieer.clicked.connect(self.copy_results)
        self.kopieer.setEnabled(False)   # nothing to copy until the first check is done
        self.save_button = Knop(t("Rapport opslaan…", "Save report…"), "rand", "lijn:opslaan")
        self.save_button.clicked.connect(self.save_report)
        knoppen = Buttons([self.kopieer, self.save_button])
        self.report_row = Rij("document", t("Systeemrapport", "System report"),
                              report.summary(report.can_read_system_journal()), knoppen)
        rapport.voeg(self.report_row)
        for w in (self.problemen_kop, self.problemen):
            w.hide()

    # --------------------------------------------------------------------------------------------- checking ---

    def ververs(self) -> None:
        if self.bezig or self.fixes:
            return
        self.bezig, self.missed = True, False
        self.before, self.tried = self.tried, {}   # only a check that starts after a fix says something about it
        self.opnieuw.setEnabled(False)
        self.status_row.zet_titel(t("Controleren…", "Checking…"))
        self.status_row.zet_icoon("handig")
        if bi.VOORBEELD:
            QTimer.singleShot(0, lambda: self.toon(voorbeeld_uitslagen()))
            return
        op_achtergrond(self, ts.alles_controleren, self.toon)

    def look_again(self) -> None:
        """The check after a fix: now, or as soon as the check or fix that is busy is done."""
        self.missed = self.bezig or self.fixes > 0
        self.ververs()

    def toon(self, uitslagen) -> None:
        self.bezig = False
        self.opnieuw.setEnabled(True)
        if not isinstance(uitslagen, list):
            self.status_row.zet_titel(t("Kan niet controleren", "Couldn't check"))
            return
        self.laatste = uitslagen
        self.kopieer.setEnabled(True)
        problemen = ts.problemen(uitslagen)
        self.status_row.zet_titel(ts.kop(uitslagen))
        ernstig = any(u.stand == ts.PROBLEEM for u in problemen)
        self.status_row.zet_icoon(lijn_icoon("uitroep" if problemen else "vink",
                                             "fout" if ernstig else "let_op" if problemen else "goed", 22, gekozen=None))
        if self.fixes:       # you pressed a fix while this check ran: its button stays, and after it the page looks again
            self.missed = True
            return
        leeg_groep(self.problemen)
        leeg_groep(self.overig)
        self.knoppen = {}
        for u in problemen:
            self.problemen.voeg(self.rij(u, hoofd=True))
        for u in uitslagen:
            if u not in problemen:
                self.overig.voeg(self.rij(u, hoofd=False))
        for w in (self.problemen_kop, self.problemen):
            w.setVisible(bool(problemen))
        if any(self.before.get(u.sleutel or u.naam) == u.tekst for u in uitslagen):
            self.melding.toon(t("Kan het niet oplossen.", "Couldn't fix it."), "fout")
        if self.missed:
            self.ververs()

    def rij(self, u: ts.Uitslag, hoofd: bool) -> Rij:
        """One troubleshooter: icon, name, state, and its actions (the fix last, red for a problem)."""
        icoon = (u.icoon or "lijn:info").removeprefix("lijn:")
        kleur = STAND_KLEUR.get(u.stand)
        ic = lijn_icoon(icoon, kleur, 22, gekozen=None) if kleur else f"lijn:{icoon}"
        knoppen = []
        for tekst, actie in u.acties:
            knoppen.append((Knop(tekst, "rand", "lijn:rechts"), actie, ""))
        if u.repareer is not None and u.repareer_tekst:
            knoppen.append((Knop(u.repareer_tekst, "hoofd" if hoofd else "rand", "lijn:handig"), u.repareer, u.instelling))
        rechts = None
        if knoppen:
            for knop, actie, instelling in knoppen:
                knop.setAccessibleDescription(f"{u.naam}. {u.tekst}")
                knop.clicked.connect(lambda _c=False, k=knop, f=actie, i=instelling: self.repareer(k, u, f, i))
            rechts = Buttons([k for k, _a, _i in knoppen])
        r = Rij(ic, u.naam, u.tekst, rechts)
        self.knoppen[u.sleutel or u.naam] = [k for k, _a, _i in knoppen]
        return r

    def repareer(self, knop: Knop, u: ts.Uitslag, fix, instelling: str = "") -> None:
        """Run a fix in the background ('Working…'), say what it did, then check again. A fix that belongs to another
        page opens that page in this window; one that has to ask first gives a Question."""
        if instelling and self.open_instelling(instelling):
            return
        if bi.VOORBEELD:
            return
        tekst = knop.text()
        knop.setEnabled(False)
        knop.setText(t("Bezig…", "Working…"))
        self.fixes += 1

        def ask(question: ts.Question) -> None:
            yes = vraag_ja(self, question.title, question.text, question.yes, enter_is_nee=True)
            self.fixes -= 1              # until here: no new rows while you read the question
            knop.setText(tekst)
            knop.setEnabled(True)
            if yes:
                self.repareer(knop, u, question.run)
            elif self.missed:
                self.ververs()

        def klaar(uitkomst) -> None:
            if isinstance(uitkomst, ts.Question):
                ask(uitkomst)
                return
            self.fixes -= 1
            if isinstance(uitkomst, ts.FixFailed) and uitkomst:
                self.melding.toon(str(uitkomst), "fout")   # what went wrong is already in the journal
            elif isinstance(uitkomst, str) and uitkomst:
                self.melding.toon(uitkomst, "goed")
            elif isinstance(uitkomst, Exception):
                ts.log(f"fix failed: {type(uitkomst).__name__}: {uitkomst}", warning=True)
                self.melding.toon(t("Kan het niet oplossen.", "Couldn't fix it."), "fout")
            elif not isinstance(uitkomst, bool):         # no answer: the next check shows whether it helped
                self.tried[u.sleutel or u.naam] = u.tekst
            QTimer.singleShot(1500, self.look_again)

        def werk():
            try:
                return fix()
            except Exception as e:  # noqa: BLE001  (shown as "Couldn't fix it.", detail in the journal)
                return e

        op_achtergrond(self, werk, klaar)

    def open_instelling(self, instelling: str) -> bool:
        """'wifi', 'opstarten', 'mijnapps:<app id>': open that page here (and the app's Advanced options)."""
        sleutel, _, arg = instelling.partition(":")
        venster = getattr(self, "venster", None)
        paginas = getattr(venster, "paginas", None)
        if not paginas or sleutel not in paginas:
            return False
        venster.ga_naar(sleutel)
        pagina = paginas[sleutel]
        if arg and hasattr(pagina, "open_options_for"):
            pagina.open_options_for(arg)
        return True

    # ----------------------------------------------------------------------------------------------- report ---

    def copy_results(self) -> None:
        QApplication.clipboard().setText(ts.als_tekst(self.laatste))
        self.melding.toon(t("Resultaten gekopieerd.", "Results copied."), "goed")

    def ask_report(self) -> tuple[bool, bool] | None:
        """The Save report dialog: (include apps, include system logs as an administrator), or None for Cancel."""
        d = ReportDialog(self, report.can_read_system_journal())
        try:
            if run_dialog(d) != QDialog.DialogCode.Accepted:
                return None
            return d.apps.isChecked(), d.logs.isChecked() and d.logs_row.isVisibleTo(d)
        finally:
            d.deleteLater()

    def save_report(self) -> None:
        if self.report_busy:
            return
        keuze = self.ask_report()
        if keuze is None:
            return
        met_apps, met_logs = keuze
        import bugos_kiezer
        pad = bugos_kiezer.bewaar_als(self, t("Rapport opslaan", "Save report"),
                                      str(report.default_folder() / report.default_name()),
                                      t("Rapport (*.tar.zst);;ZIP-archief (*.zip)", "Report (*.tar.zst);;ZIP archive (*.zip)"),
                                      sleutel="bugos-settings/report")
        if not pad:
            return
        checks = ts.als_tekst(self.laatste) if self.laatste else None
        self.report_busy = True
        self.save_button.setEnabled(False)
        self.save_button.setText(t("Opslaan…", "Saving…"))

        def werk():
            try:
                journal = None
                if met_logs:
                    code, uit = ts.draai("pkexec", ts.ROOT_HELPER, "journal", timeout=300)
                    journal = uit if code == 0 else report.NEEDS_ADMIN
                return report.save(pad, met_apps, checks, journal)[0], journal == report.NEEDS_ADMIN
            except Exception as e:  # noqa: BLE001  (shown as "Couldn't save the report.")
                return e

        op_achtergrond(self, werk, self.report_saved)

    def report_saved(self, uitkomst) -> None:
        self.report_busy = False
        self.save_button.setEnabled(True)
        self.save_button.setText(t("Rapport opslaan…", "Save report…"))
        if not isinstance(uitkomst, tuple):
            # Only the kind of error: its text would name the path in the home folder.
            report.log(f"report failed: {type(uitkomst).__name__} {getattr(uitkomst, 'errno', '') or ''}".rstrip(),
                        warning=True)
            self.melding.toon(t("Kan het rapport niet opslaan.", "Couldn't save the report."), "fout")
            return
        pad, no_logs = uitkomst     # no_logs: you asked for the system logs, but the administrator did not come through
        tekst = (t("Rapport opgeslagen zonder systeemlogboeken", "Report saved without system logs") if no_logs
                 else t("Rapport opgeslagen", "Report saved"))
        self.melding.toon(tekst, "info" if no_logs else "goed", knop=t("Weergeven in map", "Show in folder"),
                          actie=lambda: start("bugos-files", str(pad.parent)), seconden=12)
