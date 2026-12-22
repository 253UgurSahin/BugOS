"""BugOS Instellingen: de pagina 'Geïnstalleerde apps' (onder Apps en gamen).

Zoals 'Geïnstalleerde apps' in Windows 11: een lijst met de apps op deze computer, en bij elke app 'Verwijderen'.
Het is dezelfde lijst als 'Mijn apps' in de BugOS Winkel, en het verwijderen gaat op precies dezelfde manier: de
lijst, de vraag, de opdracht voor flatpak en de melding daarna komen allemaal uit bugos_apps (niet een tweede
kopie hier). Installeren doe je in de Winkel; de knop 'Meer apps in de Winkel' brengt je daarheen.
"""

from __future__ import annotations

from pathlib import Path

import bugos_apps
import bugos_config as bi
from bugos_ui import TAAL, Banner, Groep, Knop, Rij, label, leeg_groep, px, start, t, vraag_ja
from bugos_settings_onderdelen import Blad, Keuzes, beta_row, in_order, log_hidden, meer_knop, op_achtergrond, run_dialog
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

# Voor foto's en tests (BUGOS_INSTELLINGEN_VOORBEELD): een paar echte apps, zonder flatpak te vragen. Zo ziet de
# pagina er op de website en in de lay-outtest uit zoals op een gewone BugOS na de eerste start.
VOORBEELD_APPS = {
    "org.mozilla.firefox": {"naam": "Firefox", "bron": "flathub"},
    "org.libreoffice.LibreOffice": {"naam": "LibreOffice", "bron": "flathub"},
    "org.videolan.VLC": {"naam": "VLC", "bron": "flathub"},
    "com.spotify.Client": {"naam": "Spotify", "bron": "flathub"},
}


def lees_apps() -> list[dict]:
    """De apps voor deze pagina: [{'id', 'naam', 'uitleg'}], in de volgorde van 'Mijn apps' in de Winkel.

    Draait op de achtergrond (flatpak list duurt soms een seconde). De naam en uitleg komen uit de catalogus van de
    Winkel als de app daarin staat (dan heet hij net zo als in de Winkel, in jouw taal), anders de naam die flatpak
    geeft. When flatpak gives an error, the first one is a line that says so ('soort': 'unread')."""
    info = dict(VOORBEELD_APPS) if bi.VOORBEELD else bugos_apps.flatpak_lijst()
    if info is None:
        return [{"id": "", "naam": t("De lijst kon niet worden gelezen", "Couldn't read the list"),
                 "uitleg": t("Apps uit de Winkel", "Apps from the Store"), "soort": "unread"}] + andere_apps()
    try:
        catalogus = bugos_apps.lees_catalogus()["apps"]
    except (OSError, ValueError, KeyError):
        catalogus = []   # geen catalogus (een kapotte of ontbrekende store.json): dan alleen de namen van flatpak
    picks = {a["id"]: a for a in catalogus}
    ids = bugos_apps.mijn_apps_ids(catalogus, info, sleutel=lambda i: info[i]["naam"].lower())
    apps = []
    for app_id in ids:
        pick = picks.get(app_id)
        if pick is not None:
            naam = pick.get("naam_en", pick["naam"]) if TAAL != "nl" else pick["naam"]
            uitleg = pick.get("nl" if TAAL == "nl" else "en", pick.get("en", ""))
        else:
            naam = info[app_id]["naam"]
            # Waar komt hij vandaan? Meestal Flathub; een app van ergens anders zeggen we eerlijk.
            uitleg = t("Van Flathub", "From Flathub") if info[app_id].get("bron") == "flathub" else \
                t("Niet uit Flathub", "Not from Flathub")
        apps.append({"id": app_id, "naam": naam, "uitleg": uitleg, "soort": "flatpak"})
    if not bi.VOORBEELD:
        apps += andere_apps()
    return apps


def andere_apps() -> list[dict]:
    """Programma's van buiten de Winkel, zoals in 'Apps' van Windows: AppImages die je met BugOS installeerde
    (bugos-appimage) en Windows-programma's (Wine). Elk met zijn eigen manier van verwijderen."""
    uit: list[dict] = []
    try:
        import bugos_appimage
        for a in bugos_appimage.lijst():
            uit.append({"id": f"appimage:{a['id']}", "naam": a["naam"], "soort": "appimage", "sleutel": a["id"],
                        "icoon": a["icoon"], "pad": str(a["pad"]), "uitleg": t("Linux-programma van een website (AppImage)",
                                                         "Linux program from a website (AppImage)")})
    except OSError:
        pass
    try:
        import bugos_download_apps
        for a in bugos_download_apps.installed():
            uit.append({"id": f"download:{a['id']}", "naam": a["name"], "soort": "download", "sleutel": a["id"],
                        "icoon": a["icon"], "pad": str(a["folder"]),
                        "uitleg": t("Linux-programma van een website", "Linux program from a website")})
    except OSError:
        pass
    try:
        import bugos_windows
        for p in bugos_windows.programmas():
            uit.append({"id": f"windows:{p['sleutel']}", "naam": p["naam"], "soort": "windows",
                        "sleutel": p["sleutel"], "uitleg": t("Windows-programma", "Windows program")})
    except OSError:
        pass
    try:
        # Windows apps in the Windows virtual machine (Settings > Windows apps): removing one takes it out of Start;
        # the app itself stays in Windows.
        import bugos_windows_vm
        for a in bugos_windows_vm.apps():
            uit.append({"id": f"winvm:{a['slug']}", "naam": a["name"], "soort": "windows-vm", "sleutel": a["slug"],
                        "uitleg": t("Windows-app (virtuele machine)", "Windows app (virtual machine)")})
    except OSError:
        pass
    return uit


def app_icoon(app: dict):
    """Het pictogram: van de Winkel, van de AppImage zelf, of het Windows-teken."""
    from PySide6.QtGui import QIcon, QPixmap
    if app.get("soort") in ("appimage", "download"):
        icoon = app.get("icoon") or ""
        if icoon.startswith("/") and Path(icoon).is_file():
            return QIcon(QPixmap(icoon)) if not icoon.endswith(".svg") else QIcon(icoon)
        return QIcon.fromTheme("application-x-executable")
    if app.get("soort") in ("windows", "windows-vm"):
        if app.get("soort") == "windows-vm":
            import bugos_windows_vm
            icoon = bugos_windows_vm.icon_path(app["sleutel"])
            if icoon.is_file():
                return QIcon(QPixmap(str(icoon)))
        return QIcon.fromTheme("bugos-exe", QIcon.fromTheme("application-x-ms-dos-executable"))
    return bugos_apps.app_icoon(app["id"])


def options_for(app: dict) -> list[str]:
    """The Advanced options an app has: Terminate for every app; Repair and Reset only for a Flatpak app (a Windows
    program shares one Wine folder with the others, an AppImage keeps no data folder of its own)."""
    if app.get("soort") == "windows-vm":
        return []   # an entry in Start for an app inside the VM: nothing to terminate, repair or reset here
    return ["terminate", "repair", "reset"] if app.get("soort", "flatpak") == "flatpak" else ["terminate"]


class AppOptionsDialog(QDialog):
    """Advanced options of one app (Windows 11: Installed apps > ... > Advanced options). A button closes the dialog
    with its action in self.choice; the page does the work and says how it went."""

    def __init__(self, parent: QWidget | None, app: dict):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle(t("Geavanceerde opties", "Advanced options"))
        self.choice = ""
        self.buttons: dict[str, Knop] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(app["naam"], "kop2"))
        lay.addWidget(label(t("Geavanceerde opties", "Advanced options"), "sub"))
        g = Groep()
        g.lay.setContentsMargins(4, 4, 4, 4)
        windows = app.get("soort") == "windows"
        rows = {
            "terminate": ("kruis", t("Beëindigen", "Terminate"),
                          t("Sluit alle Windows-programma's nu.", "Closes all Windows programs now.") if windows else
                          t("Sluit de app en zijn processen nu.", "Closes the app and its processes now.")),
            "repair": ("handig", t("Repareren", "Repair"),
                       t("Installeert de app opnieuw. Je gegevens blijven.", "Reinstalls the app. Your data stays.")),
            "reset": ("ongedaan", t("Opnieuw instellen", "Reset"),
                      t("Verwijdert de instellingen en gegevens van de app op dit account.",
                        "Deletes the app's settings and data on this account.")),
        }
        for key in options_for(app):
            icon, title, sub = rows[key]
            knop = Knop(title, "rand")
            knop.setAccessibleDescription(app["naam"])
            knop.clicked.connect(lambda _c=False, k=key: self.kies(k))
            self.buttons[key] = knop
            g.voeg(Rij(icon, title, sub, knop))
        lay.addWidget(g)
        if windows:
            self.add_dpi_row(app)
        row = QHBoxLayout()
        row.addStretch(1)
        close = Knop(t("Sluiten", "Close"), "stil")
        close.clicked.connect(self.reject)
        row.addWidget(close)
        lay.addLayout(row)
        self.setMinimumWidth(px(500))

    def kies(self, key: str) -> None:
        self.choice = key
        self.accept()

    def add_dpi_row(self, app: dict) -> None:
        """A Windows program: its High DPI scaling override (Windows: Properties > Compatibility), saved and applied
        to the Windows folder at once (bugos_app_scaling). Hidden when BugOS cannot tell its .exe."""
        import bugos_app_scaling as scaling
        self.dpi_exe = app.get("exe") or ("sample.exe" if bi.VOORBEELD else scaling.exe_for(app.get("sleutel", "")))
        self.dpi = None
        if not self.dpi_exe:
            log_hidden(f"Apps > {app['naam']} > High DPI scaling", "no .exe in its uninstall entry (DisplayIcon)")
            return
        self.dpi = Keuzes([("default", t("Standaard", "Default")), ("application", t("Programma", "Program")),
                           ("system", t("Systeem", "System"))])
        for knop in self.dpi.knoppen.values():
            knop.setAccessibleDescription(t("Hoge DPI-schaling", "High DPI scaling"))
        current = (bi._VB.get("dpi_apps", {}).get(self.dpi_exe, "default") if bi.VOORBEELD
                   else scaling.app_choice(self.dpi_exe))
        self.dpi.zet(current)
        self.dpi.gekozen.connect(self.set_dpi)
        g = Groep()
        g.lay.setContentsMargins(4, 4, 4, 4)
        g.voeg(beta_row(Rij("computer", t("Hoge DPI-schaling", "High DPI scaling"),
                            t("Wie dit programma schaalt", "Who scales this program"), self.dpi),
                        "scherm", "windows-programs"))   # Beta with the Wine text size on Display
        self.layout().addWidget(g)
        self.message = Banner("")                         # hidden until a choice could not be saved
        self.layout().addWidget(self.message)

    def set_dpi(self, choice: str) -> None:
        import bugos_app_scaling as scaling
        exe = self.dpi_exe
        if bi.VOORBEELD:
            bi._VB.setdefault("dpi_apps", {})[exe] = choice
            return

        def done(saved) -> None:
            # What is saved counts. Saved, but Wine did not take it now: bugos-exe tries again at the next start.
            self.dpi.zet(saved)
            self.message.zet("" if saved == choice else
                             t("Kan de instelling niet opslaan.", "Couldn't save the setting."), "fout")
        in_order(self, lambda: (scaling.set_app_choice(exe, choice), scaling.app_choice(exe))[1], done)


class AppsPagina(Blad):
    sleutel, icoon = "mijnapps", "apps"
    titel_nl, titel_en = "Mijn apps", "My apps"
    uitleg_nl = "De apps op deze computer. Verwijder wat je niet meer gebruikt; nieuwe apps haal je uit de Winkel."
    uitleg_en = "The apps on this computer. Remove what you no longer use; get new apps from the Store."
    zoekwoorden = ("apps app programma's programma geïnstalleerd geinstalleerd verwijderen weghalen deïnstalleren "
                   "installeren winkel mijn apps firefox steam installed apps programs remove uninstall delete "
                   "store my apps android apk waydroid fdroid appimage windows wine exe office microsoft 365")

    def bouw(self) -> None:
        self.bezig: str | None = None   # het id van de app die nu verwijderd wordt (dan kan er niet nog een bij)
        self.knoppen: dict[str, Knop] = {}
        self.apps: list[dict] = []
        self.options_wanted = ""        # open_options_for before the list was read: open when it is
        self.lijst = self.kaart()
        # Onder de lijst: naar de Winkel, voor nieuwe apps en voor meer over een app.
        rij_w = QWidget()
        rij = QHBoxLayout(rij_w)
        rij.setContentsMargins(0, 0, 0, 0)
        rij.setSpacing(8)
        self.winkel = Knop(t("Meer apps in de Winkel", "More apps in the Store"), "rand", "lijn:download")
        self.winkel.clicked.connect(lambda _c=False: None if bi.VOORBEELD else start("bugos-store"))
        rij.addWidget(self.winkel)
        rij.addStretch(1)
        self.lay.addWidget(rij_w, 0, Qt.AlignmentFlag.AlignLeft)
        # Android-apps (Waydroid): klaarzetten, F-Droid en .apk-bestanden in een eigen venster (bugos-android). Onder
        # de Winkel-knop, niet ernaast: naast elkaar paste het niet op een half scherm (T-FIT).
        self.android = Knop(t("Android-apps", "Android apps"), "rand", "lijn:telefoon")
        self.android.clicked.connect(lambda _c=False: None if bi.VOORBEELD else start("bugos-android"))
        self.lay.addWidget(self.android, 0, Qt.AlignmentFlag.AlignLeft)
        # Windows-programma's: onderdelen van Microsoft, Microsoft 365, de C:-schijf (bugos-windows).
        self.windows = Knop(t("Windows-programma's", "Windows programs"), "rand", "lijn:computer")
        self.windows.clicked.connect(lambda _c=False: None if bi.VOORBEELD else start("bugos-windows"))
        self.lay.addWidget(self.windows, 0, Qt.AlignmentFlag.AlignLeft)

    def ververs(self) -> None:
        # Tijdens het verwijderen niet opnieuw lezen: dan zou de knop 'Bezig…' verdwijnen.
        if self.bezig is None:
            op_achtergrond(self, lees_apps, self.toon)

    def toon(self, apps) -> None:
        unread = bool(apps) and apps[0]["soort"] == "unread"
        if apps is None or (unread and any(a["soort"] == "flatpak" for a in self.apps)):
            return   # lezen mislukte: de oude lijst laten staan
        leeg_groep(self.lijst)
        self.knoppen = {}
        self.apps = list(apps)
        if not apps:
            # Geen enkele app (de eerste start is nog bezig, of je haalde alles weg): zeg waar je ze vindt.
            self.lijst.voeg(Rij("apps", t("Nog geen apps", "No apps yet"),
                                t("Apps die je uit de Winkel installeert, staan hier.",
                                  "Apps you install from the Store appear here.")))
            return
        for app in apps:
            if app["soort"] == "unread":
                self.lijst.voeg(Rij("kruis", app["naam"], app["uitleg"]))
                continue
            weg = Knop(t("Verwijderen", "Remove"), "stil")
            weg.setAccessibleDescription(app["naam"])   # 'Verwijderen' van welke app? (zoals in de Winkel, U482)
            weg.clicked.connect(lambda _c=False, a=app: self.vraag(a))
            weg.setEnabled(self.bezig is None)
            self.knoppen[app["id"]] = weg
            meer = meer_knop(lambda a=app: self.menu_for(a))
            meer.setAccessibleDescription(app["naam"])
            rechts = QWidget()
            rl = QHBoxLayout(rechts)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(4)
            rl.addWidget(weg)
            if options_for(app):
                rl.addWidget(meer)
            self.lijst.voeg(Rij(app_icoon(app), app["naam"], app["uitleg"], rechts))
        if self.options_wanted:
            wanted, self.options_wanted = self.options_wanted, ""
            self.open_options_for(wanted)

    def menu_for(self, app: dict) -> list:
        """The '...' menu of an app: Permissions (a Flatpak app: bugos_settings_permissions), Advanced options."""
        items = []
        if app.get("soort", "flatpak") == "flatpak":
            items.append(("slot", t("Machtigingen", "Permissions"), lambda: self.permissions_dialog(app)))
        items.append(("meer", t("Geavanceerde opties", "Advanced options"), lambda: self.options_dialog(app)))
        return items

    def permissions_dialog(self, app: dict) -> None:
        """An app's permissions: the switches of Privacy and security > App permissions, for this app only."""
        from bugos_settings_permissions import AppPermissionsDialog
        run_dialog(AppPermissionsDialog(self, app["id"], app["naam"]))

    # ------------------------------------------------------------------------------------- advanced options ---

    def open_options_for(self, app_id: str) -> None:
        """Open an app's Advanced options (from Troubleshoot > Apps). The list may still be loading: then right after."""
        apps = getattr(self, "apps", [])
        app = next((a for a in apps if a["id"].lower() == (app_id or "").lower()), None)
        if app is None:
            if not apps or getattr(self, "bezig", None) is not None:
                self.options_wanted = app_id   # still loading: toon() opens it
            return
        self.options_dialog(app)

    def options_dialog(self, app: dict) -> None:
        """Show Advanced options; run what you chose."""
        d = AppOptionsDialog(self, app)
        if run_dialog(d) == QDialog.DialogCode.Accepted and d.choice:
            self.run_option(app, d.choice)

    def run_option(self, app: dict, choice: str) -> None:
        naam = app["naam"]
        if choice == "repair":
            if bi.VOORBEELD or bugos_apps.repair(app["id"]):
                self.melding.toon(t("{} wordt gerepareerd in de Winkel.", "Repairing {} in the Store.").format(naam),
                                  "info")
            else:
                self.melding.toon(t("Kan {} niet repareren.", "Couldn't repair {}.").format(naam), "fout")
            return
        if choice == "reset":
            if not vraag_ja(self, t("{} opnieuw instellen?", "Reset {}?").format(naam),
                            t("Dit verwijdert de instellingen en gegevens van {} op dit account.",
                              "This deletes {}'s settings and data on this account.").format(naam),
                            t("Opnieuw instellen", "Reset"), enter_is_nee=True):
                return
            work = (lambda: True) if bi.VOORBEELD else (lambda: bugos_apps.reset(app["id"]))
            op_achtergrond(self, work, lambda ok: self.melding.toon(
                t("{} is opnieuw ingesteld.", "{} was reset.").format(naam) if ok else
                t("Kan {} niet opnieuw instellen.", "Couldn't reset {}.").format(naam), "goed" if ok else "fout"))
            return
        if choice == "terminate":
            work = (lambda: "stopped") if bi.VOORBEELD else (lambda: bugos_apps.terminate(app))
            op_achtergrond(self, work, lambda uitkomst: self.terminated(app, uitkomst))

    def terminated(self, app: dict, uitkomst) -> None:
        naam = app["naam"]
        if uitkomst == "stopped":
            self.melding.toon(t("{} is beëindigd.", "{} was terminated.").format(naam), "goed")
        elif uitkomst == "not_running":
            self.melding.toon(t("{} is niet actief.", "{} isn't running.").format(naam), "info")
        else:
            self.melding.toon(t("Kan {} niet beëindigen.", "Couldn't terminate {}.").format(naam), "fout")

    def vraag(self, app: dict) -> None:
        """Verwijderen? Dezelfde vraag als in de Winkel (met het vinkje voor de bestanden van de app)."""
        if self.bezig is not None:
            return
        if app.get("soort") in ("appimage", "download", "windows", "windows-vm"):
            self.vraag_ander(app)
            return
        met_gegevens = bugos_apps.vraag_verwijderen(self, app["naam"])
        if met_gegevens is None:
            return
        opdracht = bugos_apps.verwijder_opdracht(app["id"], met_gegevens)
        if not opdracht:
            return
        self.bezig = app["id"]
        for knop in self.knoppen.values():   # één tegelijk: flatpak kan niet twee dingen tegelijk
            knop.setEnabled(False)
        self.knoppen[app["id"]].setText(t("Bezig…", "Working…"))
        self.melding.toon(t(f"{app['naam']} wordt verwijderd…", f"Removing {app['naam']}…"), "info", seconden=0)

        def werk() -> tuple[int, str]:
            if bi.VOORBEELD:   # foto's en tests: niets echt verwijderen, wel doen alsof het lukte
                VOORBEELD_APPS.pop(app["id"], None)
                return 0, ""
            # Wacht ook als KDE eerst het wachtwoord van een beheerder vraagt (zie verwijder_nu).
            return bugos_apps.verwijder_nu(opdracht)

        op_achtergrond(self, werk, lambda uitkomst: self.verwijderd(app, uitkomst))

    def vraag_ander(self, app: dict) -> None:
        """Een AppImage (meteen weg, na een vraag) of een Windows-programma (zijn eigen verwijderprogramma, zoals in
        Windows). Both after the BugOS question: an .msi program is removed without questions of its own."""
        if app["soort"] == "windows-vm":
            if not vraag_ja(self, t("{} uit Start halen?", "Remove {} from Start?").format(app["naam"]),
                            t("De app blijft in Windows staan.", "The app stays installed in Windows."),
                            t("Verwijderen", "Remove"), enter_is_nee=True):
                return
            import bugos_windows_vm
            bugos_windows_vm.remove_app(app["sleutel"])
            self.melding.toon(t("{} is uit Start gehaald.", "{} was removed from Start.").format(app["naam"]), "goed")
            self.ververs()
            return
        if app["soort"] in ("appimage", "download"):
            if not vraag_ja(self, t(f"{app['naam']} verwijderen?", f"Remove {app['naam']}?"),
                            t("Het programma gaat van de computer en uit je startmenu.",
                              "The program is removed from the computer and your start menu."),
                            t("Verwijderen", "Remove"), enter_is_nee=True):
                return
            if app["soort"] == "download":
                import bugos_download_apps
                gelukt = bugos_download_apps.remove(app["sleutel"])
            else:
                import bugos_appimage
                gelukt = bugos_appimage.verwijder(app["sleutel"])
            self.melding.toon(t(f"{app['naam']} is verwijderd.", f"{app['naam']} has been removed.") if gelukt else
                              t("Verwijderen lukte niet.", "Removing did not work."), "goed" if gelukt else "fout")
            self.ververs()
            return
        import bugos_windows
        if not bugos_windows.SLEUTEL.match(app["sleutel"]):   # only the safety check
            return
        # The uninstall window of bugos-windows asks the one question itself (like Windows), runs the uninstaller
        # without questions when it can, and tidies Start.
        self.bezig = app["id"]
        for knop in self.knoppen.values():
            knop.setEnabled(False)
        self.knoppen[app["id"]].setText(t("Bezig…", "Working…"))

        def werk() -> tuple[int, str]:
            return bugos_windows.verwijder_in_venster(app["sleutel"]), ""

        def klaar_windows(uitkomst) -> None:
            self.bezig = None
            if uitkomst and uitkomst[0] == 2:   # Cancel in the uninstall window: nothing happened
                self.ververs()
                return
            gelukt = bool(uitkomst) and uitkomst[0] == 0
            # Still in the list (you clicked Cancel in its uninstaller, or it failed): say so, quietly.
            self.melding.toon(t(f"{app['naam']} is verwijderd.", f"{app['naam']} has been removed.") if gelukt else
                              t(f"{app['naam']} staat er nog.", f"{app['naam']} is still installed."),
                              "goed" if gelukt else "info")
            self.ververs()

        op_achtergrond(self, werk, klaar_windows)

    def verwijderd(self, app: dict, uitkomst) -> None:
        """Het verwijderen is klaar (gelukt of niet). Niet 'klaar': zo heet al de methode van Blad die de pagina afmaakt."""
        code, uit = uitkomst if uitkomst else (1, "")
        self.bezig = None
        tekst, soort = bugos_apps.verwijder_melding(code, uit, app["naam"])
        self.melding.toon(tekst, soort)
        self.ververs()   # de lijst opnieuw: zonder de app die weg is (of met, als het niet lukte)
