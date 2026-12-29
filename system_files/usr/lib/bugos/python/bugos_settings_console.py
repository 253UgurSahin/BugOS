"""BugOS Settings: Apps and gaming > Console mode (ConsoleModePage, key 'console-mode'), and the confirm dialog that
the page and the Start menu entry (bugos-console-mode.desktop: 'bugos-settings --console-switch') share.

Its own sub-page rather than a card on Gaming and coding: it has five rows, a Details list and states of its own (no
Steam, another login screen), and the Gaming page is long already. That is where Windows 11 puts a feature of this
size too (Settings > Gaming > Game Bar, Captures, Game Mode are sub-pages); Gaming and coding links to it.

The state and the environment file are in bugos_console (no Qt). Switching, and starting the PC in Console mode, go
only through /usr/libexec/bugos-console; what it does and why goes to the journal (journalctl -t bugos-console).
"""

from __future__ import annotations

import sys
import time

import bugos_config as bi
import bugos_console as bc
import bugos_settings_dependencies as deps
import bugos_steam_shortcuts as ss
from bugos_settings_onderdelen import Blad, Keuzes, KiesDialoog, beta_row, log_hidden, op_achtergrond, schuifje
from bugos_settings_onderdelen import run_dialog
from bugos_ui import LIJN, Knop, Rij, lijn_icoon, start, t, zet_label_icoon
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QWidget

# A screen with a controller in front of it (the page; Gaming and coding links here with the same icon).
CONSOLE_ICON = "console"
LIJN.setdefault(CONSOLE_ICON, '<rect x="2.5" y="3.5" width="19" height="12" rx="2"/><path d="M9 19.5h6M12 15.5v4"/>'
                              '<path d="M8.5 7.5h7a2 2 0 0 1 0 4h-7a2 2 0 0 1 0-4z"/>')


def reason_text(reason: str) -> str:
    """The one line that replaces the page when Console mode cannot be used here."""
    # The same sentences as the backend's (bugos-console reason_text), so each has one translation.
    return {
        bc.NO_STEAM: t("Installeer Steam om Consolemodus te gebruiken.", "Install Steam to use Console mode."),
        bc.LOGIN_SCREEN: t("Niet beschikbaar met dit inlogscherm.", "Not available with this sign-in screen."),
        bc.NO_BACKEND: t("Consolemodus is niet beschikbaar in deze versie van BugOS.",
                         "Console mode isn't available in this version of BugOS."),
    }.get(reason, t("Consolemodus is niet beschikbaar op deze pc.", "Console mode isn't available on this PC."))


def switch_failed_text(why: str = "") -> str:
    """'Couldn't switch to Console mode.', with the backend's one line when it said why (exit 3)."""
    text = t("Kan niet overschakelen naar Consolemodus.", "Couldn't switch to Console mode.")
    return f"{text} {why}" if why else text


def size_text(width: int, height: int, native: bool) -> str:
    """'5120 × 2160 (recommended)' for the native size, as on the Display page (the same translation)."""
    if native:
        return t("{b} × {h} (aanbevolen)", "{b} × {h} (recommended)").format(b=width, h=height)
    return f"{width} × {height}"


# ---------------------------------------------------------------------------- Add my other games to Steam ---

def shortcuts_status() -> dict:
    """bugos_steam_shortcuts.status(), or the sample's (preview: nothing on the computer is read or changed)."""
    if bi.VOORBEELD:
        return dict(bi._VB.setdefault("steam_shortcuts", {"on": False, "count": 7, "pending": False, "steam": True}))
    return ss.status()


def shortcuts_set(on: bool) -> ss.Result:
    if bi.VOORBEELD:
        sample = bi._VB.setdefault("steam_shortcuts", {"on": False, "count": 7, "pending": False, "steam": True})
        if bi._VB.get("steam_shortcuts_fail"):
            return ss.Result(False, reason="failed")
        sample["on"] = on
        return ss.Result(True, sample["count"] if on else 0)
    return ss.set_enabled(on)


def shortcuts_text(status: dict) -> str:
    """The line under 'Add my other games to Steam'."""
    n = int(status.get("count") or 0)
    games = t("1 game", "1 game") if n == 1 else t("{n} games", "{n} games").format(n=n)
    if not status.get("on"):
        if n and status.get("pending"):
            return t("{games} · verwijderd als Steam sluit", "{games} · removed when Steam closes").format(games=games)
        return t("Heroic-, Lutris-, Flatpak- en Windows-games in je Steam-bibliotheek",
                 "Heroic, Lutris, Flatpak and Windows games in your Steam library")
    if status.get("pending"):
        return t("{games} · toegevoegd als Steam sluit", "{games} · added when Steam closes").format(games=games)
    return t("{games} in Steam", "{games} in Steam").format(games=games)


# ------------------------------------------------------------------------------------------ the dialogs ---

def switch_dialog(parent):
    """'Switch to Console mode?' with Switch and Cancel. Enter is Cancel: switching closes your apps."""
    import bugos_shell
    return bugos_shell.VraagDialoog(parent, t("Overschakelen naar Consolemodus?", "Switch to Console mode?"),
                                    t("Open apps worden gesloten. Andere schermen gaan uit.",
                                      "Open apps will close. Other displays turn off."),
                                    t("Overschakelen", "Switch"), enter_is_nee=True)


def confirm_switch(parent) -> bool:
    return run_dialog(switch_dialog(parent)) == QDialog.DialogCode.Accepted


def autostart_dialog(parent):
    """Asked before 'Start in Console mode' goes on for an account that still signs in with a password."""
    import bugos_shell
    return bugos_shell.VraagDialoog(parent, t("Starten in Consolemodus?", "Start in Console mode?"),
                                    t("Deze pc logt dan zonder wachtwoord in, in Consolemodus.",
                                      "This PC will sign in to Console mode without a password."),
                                    t("Aanzetten", "Turn on"), enter_is_nee=True)


def notice_dialog(parent, title: str, text: str, action: str = ""):
    """One line with OK, or with an action button (Store) next to Cancel."""
    import bugos_shell
    d = bugos_shell.VraagDialoog(parent, title, text, action or t("OK", "OK"))
    d.nee.setVisible(bool(action))
    return d


# --------------------------------------------------------------------------------------------- the page ---

class ConsoleModePage(Blad):
    sleutel, icoon = "console-mode", CONSOLE_ICON
    titel_nl, titel_en = "Consolemodus", "Console mode"
    uitleg_nl, uitleg_en = "Spelen op een tv, met een controller.", "Play on a TV, with a controller."
    zoekwoorden = ("console mode console consolemodus gamescope steam gamepadui big picture tv television controller "
                   "gamepad couch htpc living room game mode session sessie bank woonkamer televisie start in console "
                   "steamos bazzite")

    # A switch that is on its way normally ends this session. When it does not (an app stopped the sign-out, the
    # one-shot sign-in could not be written), the backend says so in a notification and the page comes back: as soon
    # as 'status --json' says no switch is under way any more, and at the latest after the backend's own time.
    SWITCH_POLL_MS = 3000

    # Only where Steam is installed (owner decision, 2026-12-16): without Steam the page is not in the sidebar, in
    # search or on Gaming and coding, and 'bugos-settings console-mode' opens Gaming and coding instead.
    instead = "spelen"

    @staticmethod
    def shown() -> bool:
        return bool(bc.steam_kind())

    SWITCH_SETTLE_S = 8.0          # the switch unit needs a moment before it marks the switch
    SWITCH_GIVE_UP_S = bc.SWITCH_TIME + 15.0

    def bouw(self) -> None:
        self.state: bc.State | None = None
        self.busy = False
        self.switching = False     # from Switch now until this session ends, or until check_switch gives up
        self.switch_started = 0.0
        self.switch_timer = QTimer(self)
        self.switch_timer.setInterval(self.SWITCH_POLL_MS)
        self.switch_timer.timeout.connect(self.check_switch)

        # When Console mode cannot be used here: one honest line instead of the rows.
        self.status_card = self.kaart()
        self.store_button = Knop(t("Winkel", "Store"), "gewoon", "lijn:winkel")
        self.store_button.clicked.connect(lambda _c=False: None if bi.VOORBEELD else start("bugos-store",
                                                                                            bc.STORE_STEAM))
        self.status_row = Rij("info", "", "", self.store_button)
        self.status_row.titel.setWordWrap(True)
        self.status_card.voeg(self.status_row)
        self.status_card.hide()

        # Beta: one badge next to the page title (BETA_PAGES in bugos_settings_onderdelen), not one per row.
        self.card = self.kaart()
        self.switch_button = Knop(t("Nu overschakelen", "Switch now"), "hoofd", "lijn:console")
        self.switch_button.clicked.connect(self.ask_switch)
        self.console_row = Rij(CONSOLE_ICON, t("Consolemodus", "Console mode"),
                               t("Steam op het hele scherm, voor controllers en tv's",
                                 "Steam full screen, for controllers and TVs"), self.switch_button)
        self.card.voeg(self.console_row)
        self.deps = deps.Notes(self)      # a child's screen time (Family) ends this session
        self.deps.attach("console-mode-screen-time", self.console_row)
        self.nvidia_row = Rij("uitroep", t("Kan haperen op Nvidia", "May stutter on Nvidia"))
        self.card.voeg(self.nvidia_row)
        self.nvidia_row.hide()

        self.display_holder = QWidget()
        QHBoxLayout(self.display_holder).setContentsMargins(0, 0, 0, 0)
        self.display_choices: Keuzes | None = None
        self.display_row = Rij("schermen", t("Scherm", "Display"), "", self.display_holder)
        self.card.voeg(self.display_row)

        # The size gamescope drives the display at: its native size unless picked here (bugos_console.prepare).
        self.resolution_row = Rij("computer", t("Resolutie", "Resolution"), "", klikbaar=True, pijl=True)
        self.resolution_row.geklikt.connect(self.choose_resolution)
        self.card.voeg(self.resolution_row)

        self.hdr_switch = schuifje(False, self.set_hdr)
        self.hdr_switch.setAccessibleName("HDR")
        self.hdr_row = Rij("zon", "HDR", t("Games en Steam in HDR", "Games and Steam in HDR"), self.hdr_switch)
        self.card.voeg(self.hdr_row)

        self.autostart_switch = schuifje(False, self.set_autostart)
        self.autostart_row = Rij("aan", t("Starten in Consolemodus", "Start in Console mode"),
                                 t("Voor een pc die op een tv is aangesloten", "For a PC connected to a TV"),
                                 self.autostart_switch)
        self.card.voeg(self.autostart_row)

        # Add my other games to Steam: non-Steam shortcuts (bugos_steam_shortcuts), so Console mode lists them too.
        self.shortcuts_switch = schuifje(False, self.set_shortcuts)
        self.shortcuts_row = beta_row(Rij("spel", t("Mijn andere games aan Steam toevoegen", "Add my other games to Steam"),
                                          shortcuts_text({}), self.shortcuts_switch),
                                      self.sleutel, "add-my-other-games-to-steam")
        self.shortcuts_busy = False
        self.shortcuts_timer = QTimer(self)      # Steam still has to close: look again while the page is open
        self.shortcuts_timer.setSingleShot(True)
        self.shortcuts_timer.setInterval(5000)
        self.shortcuts_timer.timeout.connect(self.read_shortcuts)
        self.card.voeg(self.shortcuts_row)

        # Details: what does not work, one line each (an expander, like Advanced on Captures).
        self.details_row = Rij("info", t("Details", "Details"), self.details_summary(), klikbaar=True, pijl=True)
        self.details_row.setProperty("uitklapbaar", True)
        self.details_row.setProperty("uitgeklapt", False)
        self.details_row.geklikt.connect(self.toggle_details)
        self.card.voeg(self.details_row)
        self.limit_rows = []
        for icon, nl, en in (
                ("schermen", "Maar één scherm", "One display only"),
                ("zijbalk", "Geen BugOS-taakbalk, meldingen of bureaublad-apps",
                 "No BugOS taskbar, notifications or desktop apps"),
                ("spel", "Alleen games uit je Steam-bibliotheek", "Only games in your Steam library"),
                ("terug", "Terug met Steam > Aan/uit > Switch to Desktop",
                 "Return with Steam > Power > Switch to Desktop")):
            row = Rij(icon, t(nl, en), hoogte=44)
            row.titel.setWordWrap(True)
            row.hide()
            self.card.voeg(row)
            self.limit_rows.append(row)

        self.controls = [self.switch_button, self.hdr_switch, self.autostart_switch, self.display_holder,
                         self.resolution_row]
        for w in self.controls:
            w.setEnabled(bi.VOORBEELD)   # until the state is read

    @staticmethod
    def details_summary() -> str:
        return t("Wat niet werkt", "What doesn't work")

    def toggle_details(self) -> None:
        open_ = not self.limit_rows[0].isVisibleTo(self)
        for row in self.limit_rows:
            row.setVisible(open_)
        self.details_row.setProperty("uitgeklapt", open_)
        self.details_row.zet_uitleg("" if open_ else self.details_summary())
        if self.details_row.pijl is not None:
            zet_label_icoon(self.details_row.pijl, lijn_icoon("onder" if open_ else "rechts", "tekst3", 16,
                                                              gekozen=None), 16)

    # ---------------------------------------------------------------------------------------------- reading ---

    def ververs(self) -> None:
        op_achtergrond(self, bc.read_state, self.show_state)
        self.read_shortcuts()

    def read_shortcuts(self) -> None:
        if not self.shortcuts_busy:
            op_achtergrond(self, shortcuts_status, self.show_shortcuts)

    def show_shortcuts(self, status) -> None:
        if not isinstance(status, dict):
            status = {}
        # Steam has no account on this PC yet: nothing to add the games to.
        shown = bool(status.get("steam"))
        self.shortcuts_row.setVisible(shown)
        if not shown:
            log_hidden("Console mode > Add my other games to Steam", "Steam has no signed-in account on this PC yet")
            return
        self.shortcuts_switch.zet_stil(bool(status.get("on")))
        self.shortcuts_row.zet_uitleg(shortcuts_text(status))
        if status.get("pending") and self.isVisible():
            self.shortcuts_timer.start()

    def set_shortcuts(self, on: bool) -> None:
        self.shortcuts_busy = True
        self.shortcuts_switch.setEnabled(False)
        op_achtergrond(self, lambda: shortcuts_set(on), lambda r: self.after_shortcuts(on, r))

    def after_shortcuts(self, on: bool, result) -> None:
        self.shortcuts_busy = False
        self.shortcuts_switch.setEnabled(True)
        if result is None or not result.ok:
            ss.log(f"Settings: turning {'on' if on else 'off'} did not fully work ({getattr(result, 'reason', '')})",
                   warning=True)
            self.melding.toon(t("Kan je games niet aan Steam toevoegen.", "Couldn't add your games to Steam.") if on
                              else t("Kan je games niet uit Steam halen.", "Couldn't remove your games from Steam."),
                              "fout")
        op_achtergrond(self, shortcuts_status, self.show_shortcuts)

    def show_state(self, state) -> None:
        if state is None:
            state = bc.State(reason=bc.UNSUPPORTED)
        self.state = state
        self.status_card.setVisible(not state.available)
        self.card.setVisible(state.available)
        if not state.available:
            self.status_row.zet_titel(reason_text(state.reason))
            self.store_button.setVisible(state.reason == bc.NO_STEAM)
            return
        self.nvidia_row.setVisible(state.nvidia)
        self.show_displays(state)
        display = state.display
        self.hdr_row.setVisible(bool(display and display.hdr_capable) or state.hdr_on)
        self.hdr_switch.zet_stil(state.hdr_on)
        self.autostart_switch.zet_stil(state.autostart)
        self.deps.update()   # the shared fact (family_limits) is read again
        if not self.switching:   # a switch on its way keeps the page busy (check_switch)
            self.set_busy(False)

    def show_displays(self, state: bc.State) -> None:
        lay = self.display_holder.layout()
        if self.display_choices is not None:
            lay.removeWidget(self.display_choices)
            self.display_choices.deleteLater()
            self.display_choices = None
        d = state.display
        self.display_row.setVisible(d is not None)
        self.resolution_row.setVisible(d is not None and bool(d.width))
        if d is None:
            return
        self.resolution_row.zet_uitleg(size_text(d.width, d.height, d.is_native))
        if len(state.displays) > 1:
            self.display_choices = Keuzes([(x.name, x.name) for x in state.displays])
            self.display_choices.zet(d.name)
            self.display_choices.gekozen.connect(self.set_display)
            lay.addWidget(self.display_choices)
        # The connector names are on the choices when there are several; with one display it is in the line. The
        # size is on the Resolution row.
        self.display_row.zet_uitleg("" if self.display_choices is not None else d.name)

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        for w in self.controls:
            w.setEnabled(not busy)

    # --------------------------------------------------------------------------------------------- changing ---

    def save(self, display_name: str | None = None, hdr_on: bool | None = None, resolution=None) -> None:
        self.set_busy(True)
        op_achtergrond(self, lambda: bc.prepare(display_name, hdr_on, resolution=resolution), self.after_save)

    def after_save(self, ok) -> None:
        if not ok:
            self.melding.toon(t("Kan de instelling niet opslaan.", "Couldn't save the setting."), "fout")
        op_achtergrond(self, bc.read_state, self.show_state)

    def set_display(self, name: str) -> None:
        self.save(display_name=name)

    def resolution_dialog(self):
        """The sizes of the chosen display, the native one marked as recommended; None without a display."""
        d = self.state.display if self.state else None
        if d is None or not d.sizes:
            return None
        items = [(size, size_text(size[0], size[1], size == d.native)) for size in d.sizes]
        return KiesDialoog(self, t("Kies een resolutie", "Choose a resolution"), items, huidig=(d.width, d.height))

    def choose_resolution(self) -> None:
        if self.busy:
            return
        dialog = self.resolution_dialog()
        if dialog is None or not run_dialog(dialog) or not dialog.gekozen:
            return
        self.set_resolution(tuple(dialog.gekozen))

    def set_resolution(self, size: tuple[int, int]) -> None:
        d = self.state.display if self.state else None
        if d is None or size == (d.width, d.height):
            return
        # The native size is saved as "native", so a new monitor later gets its own.
        self.save(resolution="" if size == d.native else size)

    def set_hdr(self, on: bool) -> None:
        self.save(hdr_on=on)

    def set_autostart(self, on: bool) -> None:
        state = self.state
        if on and not bi.VOORBEELD and not (state and state.passwordless) \
                and run_dialog(autostart_dialog(self.window())) != QDialog.DialogCode.Accepted:
            self.autostart_switch.zet_stil(False)
            return
        self.set_busy(True)
        op_achtergrond(self, lambda: bc.set_autostart(on), lambda ok: self.after_autostart(on, ok))

    def after_autostart(self, on: bool, ok) -> None:
        if ok is None:
            # The password prompt was cancelled (or not allowed): the user's answer, so no error.
            self.autostart_switch.zet_stil(not on)
        elif not ok:
            self.autostart_switch.zet_stil(not on)
            self.melding.toon(t("Kan de instelling niet opslaan.", "Couldn't save the setting."), "fout")
        op_achtergrond(self, bc.read_state, self.show_state)

    def ask_switch(self) -> None:
        if self.busy:
            return
        if not confirm_switch(self.window()):
            bc.log("switch cancelled")
            return
        self.set_busy(True)
        self.switching = True
        self.melding.toon(t("Overschakelen naar Consolemodus…", "Switching to Console mode…"), seconden=0)
        op_achtergrond(self, bc.switch, self.after_switch)

    def after_switch(self, result) -> None:
        ok = bool(result and result[0])
        if ok and not bi.VOORBEELD:
            # This session ends now; if it does not, check_switch brings the page back.
            self.switch_started = time.monotonic()
            self.switch_timer.setInterval(self.SWITCH_POLL_MS)
            self.switch_timer.start()
            return
        self.switching = False
        self.set_busy(False)
        if not ok:
            self.melding.toon(switch_failed_text(result[1] if result else ""), "fout")
            op_achtergrond(self, bc.read_state, self.show_state)   # the backend may know why: show that state
        else:
            self.melding.hide()

    def check_switch(self) -> None:
        if not self.switching:
            self.switch_timer.stop()
            return
        waited = time.monotonic() - self.switch_started
        if waited >= self.SWITCH_GIVE_UP_S:
            self.switch_not_done()
        elif waited >= self.SWITCH_SETTLE_S:
            op_achtergrond(self, bc.switch_pending, self.after_switch_check)

    def after_switch_check(self, pending) -> None:
        if pending is False and self.switching and self.switch_timer.isActive():
            self.switch_not_done()

    def switch_not_done(self) -> None:
        """Still here: the switch stopped (the backend showed a notification saying why). The page is usable again."""
        self.switch_timer.stop()
        self.switching = False
        bc.log("switch to Console mode did not happen; Settings is usable again")
        self.melding.hide()
        self.set_busy(False)
        op_achtergrond(self, bc.read_state, self.show_state)


# ------------------------------------------------------------------------------- the Start menu entry ---

def switch_entry(argv: list[str]) -> int:
    """'bugos-settings --console-switch' (bugos-console-mode.desktop): the confirm dialog on its own, without the
    Settings window. When Console mode cannot be used here, the same one line as the page."""
    from bugos_ui import maak_app
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or maak_app("bugos-settings", "bugos-console-mode",
                                              [argv[0] if argv else "bugos-settings"])
    reason, _steam, _login = bc.availability()
    if reason:
        bc.log(f"Start menu: not available ({reason})")
        store = reason == bc.NO_STEAM
        d = notice_dialog(None, t("Consolemodus", "Console mode"), reason_text(reason),
                          t("Winkel", "Store") if store else "")
        if run_dialog(d) == QDialog.DialogCode.Accepted and store and not bi.VOORBEELD:
            start("bugos-store", bc.STORE_STEAM)
        return 0
    if not confirm_switch(None):
        bc.log("Start menu: switch cancelled")
        return 0
    ok, why = bc.switch()
    if not ok:
        notice_dialog(None, t("Consolemodus", "Console mode"), switch_failed_text(why)).exec()
        return 1
    del app   # (kept alive until the dialogs are done)
    return 0


if __name__ == "__main__":
    sys.exit(switch_entry(sys.argv))
