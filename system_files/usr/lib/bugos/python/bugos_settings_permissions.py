"""Settings > Privacy and security > App permissions (Beta), and the same switches for one app (Settings > Apps > an
app's '...' > Permissions). Like Windows and macOS: per permission the apps that asked for it, each with a switch.

The backend is bugos_app_permissions (Flatpak's permission store and overrides); its docstring says what each switch
really controls. Only Flatpak apps are listed: native apps are part of the OS.
"""

from __future__ import annotations

import bugos_app_permissions as perms
from bugos_ui import Knop, Rij, label, leeg_groep, px, t
from bugos_settings_onderdelen import Blad, log_hidden, op_achtergrond, schuifje
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

try:
    from bugos_ui import LIJN
    LIJN.setdefault("camera", '<path d="M3.5 8.5a2 2 0 0 1 2-2h2l1.5-2h6l1.5 2h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-13'
                              'a2 2 0 0 1-2-2z"/><circle cx="12" cy="13" r="3.5"/>')
except ImportError:   # an older bugos_ui: the theme icon then
    pass

# Under a permission's heading: one line where the switch does not cover everything (bugos_app_permissions).
NOTES = {
    "screenshot": ("Schermdelen en -opnemen vraagt het elke keer.", "Screen sharing and recording ask every time."),
    "files": ("Geldt vanaf de volgende keer dat de app start.", "Applies the next time the app starts."),
}
# On an app's row when it can do this without the portal (bugos_app_permissions: 'direct').
DIRECT = ("Kan dit ook rechtstreeks", "Can also do this directly")


def files_text(state: perms.State, app: str) -> str:
    broad = state.files.get(app, [])
    if any(f.startswith("host") for f in broad):
        return t("Alle bestanden", "All files")
    return t("Je persoonlijke map", "Your home folder")


def app_icon(app_id: str):
    try:
        import bugos_apps
        return bugos_apps.app_icoon(app_id)
    except (ImportError, OSError):
        return "apps"


def small_line(text: str) -> QLabel:
    """The one line in a card without apps."""
    line = label(text, "klein")
    line.setContentsMargins(px(14), px(10), px(12), px(10))
    return line


def unread_line() -> QLabel:
    return small_line(t("De lijst kon niet worden gelezen", "Couldn't read the list"))


class PermissionSwitches:
    """The rows with switches, shared by the page and the per-app dialog. 'owner' shows messages (melding) and
    runs work in the background; 'refresh' reads the state again after a failed change."""

    def __init__(self, owner, refresh):
        self.owner, self.refresh = owner, refresh
        self.state: perms.State | None = None
        self.switches: dict[tuple[str, str], object] = {}

    def row(self, key: str, app: str, title: str, icon) -> Rij:
        s = self.state
        sub = files_text(s, app) if key == "files" else ""
        if (key, app) in s.direct:
            sub = " · ".join(x for x in (sub, t(*DIRECT)) if x)
        switch = schuifje(s.allowed(key, app), lambda on, k=key, a=app: self.toggle(k, a, on))
        switch.setAccessibleName(f"{perms.BY_KEY[key].name()}: {title}")
        self.switches[(key, app)] = switch
        r = Rij(icon, title, sub, switch)
        r.permission, r.app = key, app
        return r

    def toggle(self, key: str, app: str, on: bool) -> None:
        state = self.state
        switch = self.switches.get((key, app))
        if switch is not None:
            switch.setEnabled(False)

        def done(ok) -> None:
            if switch is not None:
                try:
                    switch.setEnabled(True)
                except RuntimeError:   # the row is gone (the page was refilled)
                    return
            if ok is not True:
                self.owner.melding.toon(t("Kan dit niet wijzigen.", "Couldn't change this."), "fout")
                self.refresh()
        op_achtergrond(self.owner, lambda: perms.set_allowed(key, app, on, state), done)


class AppPermissionsPage(Blad):
    sleutel, icoon = "app-permissions", "schakelaar"
    titel_nl, titel_en = "App-machtigingen", "App permissions"
    uitleg_nl = "Welke apps je camera, microfoon, locatie en bestanden mogen gebruiken."
    uitleg_en = "Which apps may use your camera, microphone, location and files."
    zoekwoorden = ("app-machtigingen machtigingen toestemming camera webcam microfoon locatie meldingen achtergrond "
                   "schermafbeelding bestanden flatpak sandbox privacy "
                   "app permissions permission access camera webcam microphone mic location notifications "
                   "background apps screenshots screen capture files home folder flatpak sandbox portal privacy")

    @classmethod
    def shown(cls) -> bool:
        """Without Flatpak there are no sandboxed apps to give permissions to."""
        import shutil
        if perms.preview() or shutil.which("flatpak"):
            return True
        log_hidden("Privacy and security > App permissions", "flatpak is not installed")
        return False

    def bouw(self) -> None:
        self.switches = PermissionSwitches(self, self.ververs)
        self.cards: dict[str, object] = {}
        for p in perms.PERMISSIONS:
            card = self.kaart(t(p.nl, p.en))
            if p.key in NOTES:
                note = label(t(*NOTES[p.key]), "klein")
                note.setContentsMargins(4, 0, 0, 0)
                self.lay.insertWidget(self.lay.indexOf(card), note)
            self.cards[p.key] = card
            card.voeg(label(t("Even kijken…", "Checking…"), "klein"))

    def ververs(self) -> None:
        op_achtergrond(self, perms.read_state, self.toon)

    def toon(self, state) -> None:
        if not isinstance(state, perms.State):   # flatpak gave an error: what is on screen stays
            for card in self.cards.values() if self.switches.state is None else ():
                leeg_groep(card)
                card.voeg(unread_line())
            return
        self.switches.state = state
        self.switches.switches = {}
        for p in perms.PERMISSIONS:
            card = self.cards[p.key]
            leeg_groep(card)
            apps = state.apps_for(p.key)
            if not apps:
                card.voeg(small_line(t("Nog geen apps hebben hierom gevraagd.", "No apps have asked for this yet.")))
                continue
            for app in apps:
                card.voeg(self.switches.row(p.key, app, state.apps[app], app_icon(app)))


class AppPermissionsDialog(QDialog):
    """One app's permissions (Settings > Apps > '...' > Permissions): the same switches as the page, for this app."""

    def __init__(self, parent: QWidget | None, app_id: str, name: str):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle(t("Machtigingen", "Permissions"))
        self.app_id, self.app_name = app_id, name
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(name, "kop2"))
        lay.addWidget(label(t("Machtigingen", "Permissions"), "sub"))
        from bugos_ui import Banner, Groep
        self.melding = Banner("")
        self.melding.toon = lambda tekst, soort="info", **_k: self.melding.zet(tekst, soort)
        lay.addWidget(self.melding)
        self.group = Groep()
        self.group.lay.setContentsMargins(4, 4, 4, 4)
        self.group.voeg(label(t("Even kijken…", "Checking…"), "klein"))
        scroll = QScrollArea()
        scroll.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.group)
        lay.addWidget(scroll, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        close = Knop(t("Sluiten", "Close"), "stil", "lijn:kruis")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)
        self.setMinimumWidth(px(500))
        self.switches = PermissionSwitches(self, self.refresh)
        self.refresh()

    def refresh(self) -> None:
        op_achtergrond(self, lambda: perms.read_state(only=self.app_id), self.show_state)

    def show_state(self, state) -> None:
        if not isinstance(state, perms.State):
            if self.switches.state is None:
                leeg_groep(self.group)
                self.group.voeg(unread_line())
            return
        self.switches.state = state
        self.switches.switches = {}
        leeg_groep(self.group)
        shown = state.permissions_of(self.app_id)
        if not shown:
            self.group.voeg(small_line(t("Deze app heeft nog nergens om gevraagd.",
                                         "This app hasn't asked for anything yet.")))
            return
        for p in shown:
            self.group.voeg(self.switches.row(p.key, self.app_id, p.name(), p.icon))
