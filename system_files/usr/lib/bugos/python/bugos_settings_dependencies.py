"""Settings that affect each other: one registry, and the line an affected row shows about it.

CLAUDE.md, product standard: when one setting overrides, limits or switches off another, the affected row says so in
one short line that names what takes precedence, with a link to it; a row that does nothing while the other is on is
disabled with that reason. Every such pair is listed here, in DEPENDENCIES, and nowhere else.
tools/test_settings_dependencies.py opens each one in Settings and checks that its line shows under its condition, that
the row is disabled when the entry says so, and that the link opens the setting it names.

How a page uses it:

    self.deps = Notes(self)
    self.deps.attach("gpu-fan-curve-zero-rpm", self.fan_row)          # a Rij: the line goes under its description
    self.deps.attach("power-mode-game-mode", layout=self.lay, index=i)  # anything else: a line in that layout
    self.deps.update(zero_rpm=True, fan_custom=True)                  # what the page knows; re-checked at once

A condition reads facts: what the page itself knows (update(), the facts each entry lists in `needs`) and a few shared
ones that any page can read cheaply (READERS: game mode, Keep awake, dark, true black, contrast theme, Start in Console
mode, light mode, screen time limits). The shared ones are read again on every refresh, and a file watcher (_Hub)
refreshes every open page when game mode, Keep awake or true black changes elsewhere (the quick menu, the Start menu).
The link opens the other setting the way search does (Instellingen.ga_naar_instelling: the page, scrolled to the row,
a short flash).

What each pair does in the backend, so the line is honest (checked 2026-12):
  * Zero RPM and the fan curve (RDNA 3/4): amdgpu's firmware applies fan_zero_rpm_enable on top of the OD fan curve
    (gpu_od/fan_ctrl/fan_curve): below fan_zero_rpm_stop_temperature the fans stand still whatever the curve says.
  * Power limit and the clock: the card boosts only as far as its power limit (power1_cap) lets it; a raised clock
    offset or max clock under a lowered power limit is often not reached.
  * Advanced tuning (amdgpu's overdrive bit): without it the driver has no files for the firmware's fan curve, Zero RPM,
    the clocks and the voltage, so values that were kept for those are not set; LACT stops at the first one.
  * Game mode (bugos-game-mode, docs/GAME_MODE.md): sets the power profile to performance, turns Do not disturb on,
    holds a KWin Night Light inhibit, an org.freedesktop.ScreenSaver and PowerManagement inhibit and a logind idle
    block (so no screen off, no sleep and no lock by itself), and makes the system updates wait. Closing the laptop and the
    power button still do what Power says, so those two rows have no line.
  * Keep awake (quick menu, bugos-start-data): a user service that holds kde-inhibit --power --screenSaver, so no screen
    off, no sleep and no lock by itself. systemd keeps the file of a running transient unit in $XDG_RUNTIME_DIR/systemd/
    transient, and that file is what a page looks at. With game mode on as well a row only names game mode.
  * Sleep and Screen off: two timers of PowerDevil, side by side. A computer that sleeps turns its screen off, so with
    the shorter time for Sleep the screen goes off then, also with Screen off on Never.
  * Do not disturb and Quiet during games and movies: the shell's notification service (shell/src/meldingen.cpp) holds
    every popup back while do not disturb is on ([DoNotDisturb] Until, also game mode's); WhenFullscreen only adds
    the time a fullscreen window is active, under the same rules, so with do not disturb on it changes nothing.
  * Lighting (bugos_lighting): off, BugOS sets nothing on the devices; the accent colour replaces the chosen colour;
    the Spectrum and Off effects send no colour at all (set_effect).
  * Captures 'When: In game mode': the replay buffer runs only while game mode is on (bugos_captures.should_replay), and on
    battery power only with 'Record on battery power'. A buffer of more than a quarter of the memory goes to the disk,
    whatever 'Store the replay in' says (replay_storage).
  * Captures 'Microphone' (gpu-screen-recorder's default_input): with 'Microphone off' in Sound every program hears silence,
    a recording too. Muting the output does not touch 'Game and app audio', which is recorded before the volume of the card.
  * Performance overlay: visible while game mode is on; the shortcut shows it at any time.
  * HDR in games (PROTON_ENABLE_WAYLAND): Proton only gets HDR from a screen that has HDR on (Display).
  * HDR in games and gamescope: gamescope takes WAYLAND_DISPLAY away from the game it runs, and without that GE-Proton leaves
    PROTON_ENABLE_WAYLAND alone. Such a game has HDR when its launch options say so (--hdr-enabled, bugos_scope).
  * HDR per game (Recent games, bugos-game-watch): a game set to HDR On or Off switches Display's HDR (kscreen-doctor
    hdrAndWcg) when it starts and puts it back when it ends; HDR Off means no HDR for that game whatever HDR in games
    says, and HDR On still needs HDR in games for a Proton game to send HDR.
  * Turn on with games: off, a game set to Automatic does not turn game mode on (only Always on does).
  * Priority notifications (bugos-shell, meldingregels.cpp): calls ([DoNotDisturb] BugOSPriorityCalls, Discord's
    call notifications included), reminders (BugOSPriorityReminders) and chosen apps (Plasma's ShowPopupsInDndMode)
    still show while do not disturb is on. While game mode is on, its own BugOSAllowCalls decides about calls.
  * True black: only in dark (bugos-theme BugOSBlack); the new desktop's taskbar is then solid #000000 whatever its
    background choice (Paneel.qml glas).
  * Clock and quick menu (taakbalkstijl 'tray'): only a dock has a separate corner piece (Paneel.qml trayBijApps); a
    fixed or floating bar is the whole width and always ends with the clock.
  * Recently used in Start and Remember the files you opened (kdeglobals [RecentDocuments] UseRecent): off, the shell
    records no apps and empties the list (Shell.qml rememberRecent), so Start shows nothing under Recently used.
  * Light mode (bugos-light-mode) sets kdeglobals AnimationDurationFactor to 0 and restores the old value when it
    goes off, so Accessibility's Animation effects does nothing while it is on. It turns KWin's blur off as well, and
    without blur Plasma has no see-through taskbar (libplasma, updateKSvgSelectors): on the classic desktop Glass is
    then the same as Solid. The new desktop's Glass stays see-through (Paneel.qml).
  * Contrast themes (bugos-theme contrast): the BugOSContrast* colour scheme replaces light or dark, true black and
    the accent colour everywhere (KDE, Kvantum, the BugOS apps, the shell); 'licht', 'donker' and 'zwart' are only
    remembered for when the contrast theme is turned off. BugOS has no accent colour setting, so that part has no row.
    The new desktop's taskbar is then solid, in the theme's own colour, whatever its background choice (Paneel.qml glas).
  * Start in Console mode signs in without a password (60-bugos-console.conf), and Sign-in options counts it as such.
  * Screen time and Console mode: gamescope has no lock screen, so at a child's limit bugos-family-root cannot lock that
    session as it does on the desktop; it ends it bugos_family.CONSOLE_GRACE minutes later.
  * Family-safe DNS (a resolved drop-in with Domains=~.): systemd-resolved sends a name to the scopes with the best
    route. '~.' beats a link that is only the default route, so a plain manual DNS server on a connection does not get
    around the filter; a connection with its own '~.' (set by hand, by a negative DNS priority, or by NetworkManager
    for a full-tunnel VPN) ties with it, and then both are asked.
  * The controller overlay (bugos-shell, gamepads.cpp): it never opens while a Steam game or Steam itself is the
    active window (Steam's own overlay has the Guide button there), and Console mode is its own session without the
    BugOS shell, where only Steam answers the Guide button. Off, the Guide button choice (press or hold) does nothing.
  * Snap windows and Show snap suggestions (Multitasking): the Snap Assist effect (bugos_snapassist) reads KWin's
    Options.electricBorderTiling, the same kwinrc [Windows] ElectricBorderTiling that Snap windows writes, and does
    not show while it is off, whether the window was dragged or snapped with Meta+arrow.
  * Phone Link and Nearby sharing (KDE Connect, TCP/UDP 1714-1764): the rule "Phone Link" only goes on non-public
    zones (bugos-firewall-root phone-link), so on a public network, or with that rule removed, nothing reaches it.
"""

from __future__ import annotations

import html
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from bugos_base import t


@dataclass(frozen=True)
class Dependency:
    key: str                         # unique id
    page: str                        # the affected setting: its page ...
    anchor: str                      # ... and its anchor (settings-index.json; a row or a card heading)
    source_page: str                 # the setting that takes precedence: its page ...
    source_anchor: str               # ... and its anchor (the link opens it)
    link: tuple[str, str]            # the name of that setting (Dutch, English), shown as the link
    condition: str                   # when the line shows, in words (for people reading this file)
    when: Callable[[dict], bool]     # the same, on the facts
    text: Callable[[dict], str]      # the line, through t(); '{link}' is where the link goes, '{name}' a fact
    needs: tuple[str, ...] = ()      # the facts the condition reads
    disables: bool = False           # the affected row does nothing while the condition holds: disabled
    also: tuple[str, ...] = ()       # other anchors on the same page that are disabled with it

    def link_text(self) -> str:
        return t(*self.link)


GAME_MODE = ("spelen", "game-mode")
GAME_MODE_NAME = ("Game-modus", "Game mode")


def _game_mode_entry(key: str, page: str, anchor: str, condition: str, when, text, needs=()) -> Dependency:
    return Dependency(key, page, anchor, *GAME_MODE, GAME_MODE_NAME, condition, when, text, ("game_mode", *needs))


def _paused(_f) -> str:
    return t("Gepauzeerd zolang {link} aan staat.", "Paused while {link} is on.")


def _keep_awake_entry(key: str, page: str, anchor: str, condition: str, fact: str) -> Dependency:
    return Dependency(key, page, anchor, "taakbalk", "section-quick-menu", ("Wakker houden", "Keep awake"),
                      condition + " while Keep awake is on in the quick menu (and game mode off, which does the same)",
                      lambda f: f["keep_awake"] and not f["game_mode"] and bool(f[fact]),
                      lambda f: t("Gepauzeerd zolang {link} in het snelmenu aan staat.",
                                  "Paused while {link} is on in the quick menu."), ("keep_awake", "game_mode", fact))


DEPENDENCIES: list[Dependency] = [
    # ------------------------------------------------------------------------------------- graphics card ---
    Dependency(
        "gpu-fan-curve-zero-rpm", "graphics-card", "fan", "graphics-card", "zero-rpm", ("Nul toeren", "Zero RPM"),
        "a custom fan curve while Zero RPM is on",
        lambda f: f["fan_custom"] and f["zero_rpm"],
        lambda f: t("{link} staat aan: onder {zero_rpm_stop} °C staan de ventilatoren stil, wat de curve ook zegt.",
                    "{link} is on: the fans stop below {zero_rpm_stop} °C, whatever the curve.")
        if f.get("zero_rpm_stop") else
        t("{link} staat aan: als de kaart koel is, staan de ventilatoren stil, wat de curve ook zegt.",
          "{link} is on: the fans stop while the card is cool, whatever the curve."),
        ("fan_custom", "zero_rpm", "zero_rpm_stop")),
    Dependency(
        "gpu-clock-power-limit", "graphics-card", "gpu-clock-offset", "graphics-card", "power-limit",
        ("Vermogenslimiet", "Power limit"),
        "a raised GPU clock while the power limit is below the card's default",
        lambda f: f["clock_raised"] and f["power_below_default"],
        lambda f: t("{link} staat op {power_percent}: de kaart haalt deze klok misschien niet.",
                    "{link} is at {power_percent}: the card may not reach this clock."),
        ("clock_raised", "power_below_default", "power_percent")),
    Dependency(
        "gpu-tuning-advanced", "graphics-card", "section-performance-tuning", "graphics-card", "advanced-tuning",
        ("Geavanceerd afstellen", "Advanced tuning"),
        "a fan curve, clock or voltage was kept, and Advanced tuning is off again",
        lambda f: bool(f["tuning_unused"]) and f["advanced_off"],
        lambda f: t("Je afstelling is niet in gebruik: {link} staat uit.", "Your tuning is not in use: {link} is off.")
        if f["tuning_unused"] == "all" else
        t("Een deel van je afstelling is niet in gebruik: {link} staat uit.",
          "Part of your tuning is not in use: {link} is off."),
        ("tuning_unused", "advanced_off")),
    # -------------------------------------------------------------------------------------- notifications ---
    Dependency(
        "notifications-fullscreen-dnd", "meldingen", "quiet-during-games-and-movies", "meldingen", "do-not-disturb",
        ("Niet storen", "Do not disturb"),
        "Do not disturb is on (also from game mode): popups are quiet everywhere, fullscreen or not",
        lambda f: f["dnd"],
        lambda f: t("{link} staat aan: meldingen zijn overal stil.", "{link} is on: notifications are quiet everywhere."),
        ("dnd",), disables=True),
    Dependency(
        "notifications-test-dnd", "meldingen", "test-notification", "meldingen", "do-not-disturb",
        ("Niet storen", "Do not disturb"),
        "Do not disturb is on (also from game mode): the test notification is held back like every other one",
        lambda f: f["dnd"],
        lambda f: t("Zet {link} uit om dit te gebruiken.", "Turn off {link} to use this."), ("dnd",), disables=True),
    # Priority notifications (the shell's do not disturb allow-list, meldingregels.cpp) only matter while do not
    # disturb is on; while it is on, they still show.
    Dependency(
        "notifications-priority-dnd", "meldingen", "section-priority-notifications", "meldingen", "do-not-disturb",
        ("Niet storen", "Do not disturb"),
        "Do not disturb is off (every notification shows; the priority list is what still shows while it is on)",
        lambda f: not f["dnd"],
        lambda f: t("Geldt als {link} aan staat.", "Applies while {link} is on."), ("dnd",)),
    Dependency(
        "notifications-dnd-priority", "meldingen", "do-not-disturb", "meldingen", "section-priority-notifications",
        ("Prioriteitsmeldingen", "Priority notifications"),
        "Do not disturb is on and calls, reminders or chosen apps still get through",
        lambda f: f["dnd"] and f["priority_any"],
        lambda f: t("{link} komen nog door.", "{link} still show."), ("dnd", "priority_any")),
    # Game mode writes [DoNotDisturb] BugOSAllowCalls from its own 'Let calls through' while it is on; the shell reads
    # that key before BugOSPriorityCalls.
    Dependency(
        "notifications-calls-game-mode", "meldingen", "incoming-calls", "spelen", "let-calls-through",
        ("Gesprekken komen door", "Let calls through"),
        "game mode is on (its own 'Let calls through' decides about calls until it is off)",
        lambda f: f["game_mode"],
        lambda f: t("Terwijl game-modus aan staat, beslist {link}.", "While game mode is on, {link} decides."),
        ("game_mode",)),
    # ---------------------------------------------------------------------------------- game mode wins ---
    _game_mode_entry(
        "display-night-light-game-mode", "scherm", "night-light", "Night light on while game mode is on",
        lambda f: f["game_mode"] and f["night_light"],
        lambda f: t("Uit zolang {link} aan staat.", "Off while {link} is on."), ("night_light",)),
    _game_mode_entry(
        "notifications-dnd-game-mode", "meldingen", "do-not-disturb", "Do not disturb on while game mode is on",
        lambda f: f["game_mode"] and f["dnd"],
        lambda f: t("Aan zolang {link} aan staat.", "On while {link} is on."), ("dnd",)),
    _game_mode_entry(
        "power-mode-game-mode", "energie", "section-power-mode", "game mode is on and the PC is on Best performance",
        lambda f: f["game_mode"] and f["power_mode"] == "performance",
        lambda f: t("Beste prestaties zolang {link} aan staat.", "Best performance while {link} is on."),
        ("power_mode",)),
    _game_mode_entry(
        "power-screen-off-game-mode", "energie", "turn-off-the-screen-after",
        "a screen-off time while game mode is on (it holds a screen saver inhibit)",
        lambda f: f["game_mode"] and bool(f["screen_off"]), _paused, ("screen_off",)),
    _game_mode_entry(
        "power-sleep-game-mode", "energie", "sleep-after",
        "a sleep time while game mode is on (it holds a power management inhibit and a logind idle block)",
        lambda f: f["game_mode"] and bool(f["sleep"]), _paused, ("sleep",)),
    _game_mode_entry(
        "signin-lock-game-mode", "inloggen", "lock-automatically",
        "an automatic lock time while game mode is on (the screen saver inhibit stops it)",
        lambda f: f["game_mode"] and bool(f["lock"]), _paused, ("lock",)),
    # ------------------------------------------------------------------------------- Keep awake, and Sleep first ---
    _keep_awake_entry("power-screen-off-keep-awake", "energie", "turn-off-the-screen-after", "a screen-off time",
                      "screen_off"),
    _keep_awake_entry("power-sleep-keep-awake", "energie", "sleep-after", "a sleep time", "sleep"),
    _keep_awake_entry("signin-lock-keep-awake", "inloggen", "lock-automatically",
                      "an automatic lock time", "lock"),
    Dependency(
        "power-screen-off-sleep", "energie", "turn-off-the-screen-after", "energie", "sleep-after",
        ("Slaapstand", "Sleep"),
        "the computer sleeps before the screen would go off (or Screen off is Never), and nothing pauses Sleep",
        lambda f: bool(f["sleep"]) and (not f["screen_off"] or f["screen_off"] > f["sleep"])
        and not f["game_mode"] and not f["keep_awake"],
        lambda f: t("{link} komt eerst, na {sleep_time}.", "{link} comes first, after {sleep_time}."),
        ("screen_off", "sleep", "sleep_time", "game_mode", "keep_awake")),
    _game_mode_entry(
        "updates-game-mode", "updates", "automatic-updates",
        "automatic updates while game mode is on (they wait until it is off, at most 12 hours)",
        lambda f: f["game_mode"] and f["auto_updates"],
        lambda f: t("Wachten zolang {link} aan staat.", "Wait while {link} is on."), ("auto_updates",)),
    _game_mode_entry(
        "captures-when-game-mode", "captures", "when", "Record what happened 'In game mode' while game mode is off",
        lambda f: f["replay"] and f["replay_when"] == "gamemode" and not f["game_mode"],
        lambda f: t("Neemt nu niet op: {link} staat uit.", "Not recording now: {link} is off."),
        ("replay", "replay_when")),
    Dependency(
        "captures-on-battery", "captures", "record-what-happened", "captures", "record-on-battery-power",
        ("Opnemen op batterij", "Record on battery power"),
        "Record what happened would record now, but on battery power with Record on battery power off it does not",
        lambda f: f["replay"] and f["on_battery"] and not f["replay_battery"]
        and (f["replay_when"] == "always" or f["game_mode"]),
        lambda f: t("Neemt nu niet op: {link} staat uit.", "Not recording now: {link} is off."),
        ("replay", "replay_when", "replay_battery", "on_battery", "game_mode")),
    Dependency(
        "captures-storage-size", "captures", "store-the-replay-in", "captures", "record-the-last",
        ("Neem de laatste op", "Record the last"),
        "the replay should be stored in the memory but is too large for it, so it is on the disk",
        lambda f: f["replay"] and f["replay_storage"] == "ram" and f["replay_on_disk"],
        lambda f: t("Nu op de schijf: te groot voor het geheugen ({link}).",
                    "On the disk now: too large for the memory ({link})."),
        ("replay", "replay_storage", "replay_on_disk")),
    # Not disabled: the choice counts again as soon as the microphone is on, also halfway a recording.
    Dependency(
        "captures-microphone-off", "captures", "microphone", "geluid", "microphone-off", ("microfoon", "microphone"),
        "the microphone is recorded too, and it is off in Sound (a recording has silence for it)",
        lambda f: f["mic"] and f["mic_off"],
        lambda f: t("Neemt nu niet op: de {link} staat uit bij Geluid.",
                    "Not recording now: the {link} is off in Sound."), ("mic", "mic_off")),
    _game_mode_entry(
        "gaming-overlay-game-mode", "spelen", "performance-overlay", "an overlay level while game mode is off",
        lambda f: f["overlay"] not in (None, "off") and not f["game_mode"],
        lambda f: t("Te zien terwijl {link} aan staat, of met de sneltoets.",
                    "Shows while {link} is on, or with the shortcut."), ("overlay",)),
    # ------------------------------------------------------------------------------------------------ HDR ---
    Dependency(
        "gaming-hdr-games-display", "spelen", "hdr-in-games", "scherm", "hdr", ("HDR", "HDR"),
        "HDR in games is offered while no screen has HDR on in Display",
        lambda f: f["hdr_games_offered"] and not f["display_hdr"],
        lambda f: t("Werkt alleen als {link} aan staat bij Scherm.", "Only works while {link} is on in Display."),
        ("hdr_games_offered", "display_hdr")),
    Dependency(
        "gaming-hdr-games-gamescope", "spelen", "hdr-in-games", "spelen", "section-games-in-gamescope",
        ("Gamen met gamescope", "Games in gamescope"),
        "a screen has HDR on and games run in gamescope (its add-on for Steam is installed, or a render size is chosen): "
        "in there the launch options decide about HDR",
        lambda f: f["hdr_games_offered"] and f["display_hdr"] and f["gamescope_used"],
        lambda f: t("{link} gebruikt hiervoor de startopties.", "{link} use their launch options for this."),
        ("hdr_games_offered", "display_hdr", "gamescope_used")),
    # A game's own HDR setting (Recent games, bugos-game-watch) switches the screens' HDR while it runs, through the
    # same kscreen-doctor steps as Display; Proton only outputs HDR with HDR in games (PROTON_ENABLE_WAYLAND) on.
    Dependency(
        "display-hdr-game-profiles", "scherm", "hdr", "spelen", "section-recent-games", ("Recente games", "Recent games"),
        "a game in Recent games has HDR set to On or Off of its own (it switches HDR here while it runs)",
        lambda f: f["game_hdr_on"] + f["game_hdr_off"] > 0,
        lambda f: t("Verandert terwijl een game met een eigen HDR-instelling draait ({link}).",
                    "Changes while a game with its own HDR setting runs ({link})."),
        ("game_hdr_on", "game_hdr_off")),
    Dependency(
        "gaming-hdr-games-game-off", "spelen", "hdr-in-games", "spelen", "section-recent-games",
        ("Recente games", "Recent games"),
        "a game in Recent games has HDR set to Off (HDR is off on the screen while it runs)",
        lambda f: f["hdr_games_offered"] and f["game_hdr_off"] > 0,
        lambda f: t("Uit voor games met HDR op Uit in {link}.", "Off for games set to HDR Off in {link}."),
        ("hdr_games_offered", "game_hdr_off")),
    Dependency(
        "gaming-game-hdr-proton", "spelen", "section-recent-games", "spelen", "hdr-in-games",
        ("HDR voor games", "HDR in games"),
        "a game has HDR set to On while HDR in games is off (Proton then sends no HDR, even on an HDR screen)",
        lambda f: f["game_hdr_on"] > 0 and f["hdr_games_offered"] and not f["hdr_games"],
        lambda f: t("Windows-games gebruiken alleen HDR als {link} aan staat.",
                    "Windows games only use HDR while {link} is on."),
        ("game_hdr_on", "hdr_games_offered", "hdr_games")),
    # 'Automatic' follows 'Turn on with games': off, only games set to Always on turn game mode on.
    Dependency(
        "gaming-recent-games-auto", "spelen", "section-recent-games", "spelen", "turn-on-with-games",
        ("Aan met games", "Turn on with games"),
        "Turn on with games is off (games set to Automatic leave game mode alone)",
        lambda f: not f["games_auto"],
        lambda f: t("{link} staat uit: alleen games op Altijd aan zetten game-modus aan.",
                    "{link} is off: only games set to Always on turn on game mode."),
        ("games_auto",)),
    # ----------------------------------------------------------------------------------- appearance, bar ---
    Dependency(
        "appearance-theme-contrast", "uiterlijk", "section-theme", "contrast", "section-contrast-theme",
        ("Contrastthema", "Contrast theme"),
        "a contrast theme is on (it sets the colours; light or dark is kept for when it is off)",
        lambda f: bool(f["contrast"]),
        lambda f: t("Een {link} staat aan en bepaalt de kleuren.", "A {link} is on and sets the colours."),
        ("contrast",), disables=True),
    Dependency(
        "appearance-true-black-dark", "uiterlijk", "true-black-oled", "uiterlijk", "section-theme", ("Donker", "Dark"),
        "the Light theme (true black is only for Dark), with no contrast theme on",
        lambda f: not f["dark"] and not f["contrast"],
        lambda f: t("Werkt alleen met het thema {link}.", "Only works with the {link} theme."), ("dark", "contrast"),
        disables=True),
    Dependency(
        "appearance-true-black-contrast", "uiterlijk", "true-black-oled", "contrast", "section-contrast-theme",
        ("Contrastthema", "Contrast theme"),
        "a contrast theme is on (it has its own background)",
        lambda f: bool(f["contrast"]),
        lambda f: t("Uit zolang een {link} aan staat.", "Off while a {link} is on."), ("contrast",),
        disables=True),
    Dependency(
        "taskbar-background-true-black", "taakbalk", "section-background-of-the-bar", "uiterlijk", "true-black-oled",
        ("Echt zwart", "True black"),
        "the new desktop's taskbar, in Dark with True black on (the bar is solid black)",
        lambda f: f["shell_taskbar"] and f["dark"] and f["true_black"] and not f["contrast"],
        lambda f: t("{link} staat aan: de balk is helemaal zwart.", "{link} is on: the bar is solid black."),
        ("shell_taskbar", "dark", "true_black", "contrast"), disables=True),
    Dependency(
        "taskbar-background-contrast", "taakbalk", "section-background-of-the-bar", "contrast", "section-contrast-theme",
        ("Contrastthema", "Contrast theme"),
        "the new desktop's taskbar with a contrast theme on (the bar is solid, in the colour of the theme)",
        lambda f: f["shell_taskbar"] and bool(f["contrast"]),
        lambda f: t("Een {link} staat aan en bepaalt de kleuren.", "A {link} is on and sets the colours."),
        ("shell_taskbar", "contrast"), disables=True),
    Dependency(
        "taskbar-background-light-mode", "taakbalk", "section-background-of-the-bar", "spelen", "light-mode",
        ("Lichte stand", "Light mode"),
        "the classic desktop's taskbar with Light mode on (Plasma has no see-through bar without blur)",
        lambda f: not f["shell_taskbar"] and f["light_mode"],
        lambda f: t("{link} staat aan: de balk is effen.", "{link} is on: the bar is solid."),
        ("shell_taskbar", "light_mode"), disables=True),
    Dependency(
        "taskbar-recently-used-privacy", "taakbalk", "section-below-pinned", "privacy", "remember-the-files-you-opened",
        ("Onthoud welke bestanden je opende", "Remember the files you opened"),
        "Below Pinned is Recently used, and Privacy does not remember what you open: Start keeps the list empty",
        lambda f: f["below_pinned"] == "recent" and not f["remember_recent"],
        lambda f: t("Leeg zolang {link} uit staat.", "Empty while {link} is off."), ("below_pinned", "remember_recent")),
    Dependency(
        "taskbar-all-apps-view", "taakbalk", "section-all-apps", "taakbalk", "section-below-pinned",
        ("Onder Vastgezet", "Below Pinned"),
        "Below Pinned is not All apps (list or grid is only about All apps)",
        lambda f: f["below_pinned"] != "all",
        lambda f: t("Werkt als {link} op Alle apps staat.", "Works when {link} is set to All apps."),
        ("below_pinned",), disables=True),
    Dependency(
        "taskbar-tray-dock", "taakbalk", "section-clock-and-quick-menu", "taakbalk", "section-style", ("Dock", "Dock"),
        "the taskbar style is not Dock (a fixed or floating bar is the whole width: the clock is always at the end)",
        lambda f: f["taskbar_style"] != "dock",
        lambda f: t("Werkt met de stijl {link}.", "Works with the {link} style."), ("taskbar_style",), disables=True),
    # ------------------------------------------------------------------------------------------- lighting ---
    Dependency(
        "lighting-off", "lighting", "brightness", "lighting", "lighting-on-my-devices",
        ("Verlichting op mijn apparaten", "Lighting on my devices"),
        "Lighting is off: BugOS leaves the devices alone, so brightness, effect and colour do nothing",
        lambda f: not f["lighting_on"],
        lambda f: t("Zet {link} aan om dit te gebruiken.", "Turn on {link} to use this."), ("lighting_on",),
        disables=True, also=("effect", "match-my-accent-colour", "colour")),
    Dependency(
        "lighting-colour-accent", "lighting", "colour", "lighting", "match-my-accent-colour",
        ("Mijn accentkleur gebruiken", "Match my accent colour"),
        "the accent colour is used instead of the colour chosen here",
        lambda f: f["lighting_on"] and f["accent"] and f["effect"] in ("static", "breathing"),
        lambda f: t("{link} staat aan.", "{link} is on."), ("lighting_on", "accent", "effect"), disables=True),
    Dependency(
        "lighting-colour-effect", "lighting", "colour", "lighting", "effect", ("Effect", "Effect"),
        "the Spectrum and Off effects have no colour (the accent colour neither)",
        lambda f: f["lighting_on"] and f["effect"] in ("spectrum", "off"),
        lambda f: t("Het {link} gebruikt geen kleur.", "The {link} uses no colour."), ("lighting_on", "effect"),
        disables=True, also=("match-my-accent-colour",)),
    # ---------------------------------------------------------------------------------------------- input ---
    Dependency(
        "keyboard-repeat", "toetsenbord", "repeat-delay", "toetsenbord", "repeat-keys",
        ("Toetsen herhalen", "Repeat keys"),
        "key repeat is off (the delay and the speed do nothing)",
        lambda f: not f["repeat"],
        lambda f: t("Zet {link} aan om dit te gebruiken.", "Turn on {link} to use this."), ("repeat",),
        disables=True, also=("repeat-speed",)),
    Dependency(
        "touchpad-off", "muis", "pointer-speed", "muis", "touchpad-on", ("touchpad", "touchpad"),
        "this touchpad is off (its other settings are kept for later, and do nothing now)",
        lambda f: not f["touchpad_on"],
        lambda f: t("Zet het {link} aan om dit te gebruiken.", "Turn on the {link} to use this."), ("touchpad_on",),
        disables=True, also=("tap-to-click", "natural-scrolling", "left-handed")),
    # ------------------------------------------------------------------------------ Phone Link, nearby sharing ---
    # The firewall wins over both: on a public zone (or with the Phone Link rule removed) KDE Connect is unreachable.
    Dependency(
        "phone-link-firewall", "telefoon", "phone-link", "firewall", "section-allowed-incoming",
        ("Firewall", "Firewall"),
        "Phone Link is on and the firewall blocks KDE Connect on the network in use (a public zone, the rule removed)",
        lambda f: f["phone_link"] and f["firewall_blocks"],
        lambda f: t("Geblokkeerd door de {link} op dit netwerk.", "Blocked by the {link} on this network."),
        ("phone_link", "firewall_blocks")),
    Dependency(
        "nearby-sharing-firewall", "nearby", "nearby-sharing", "firewall", "section-allowed-incoming",
        ("Firewall", "Firewall"),
        "Nearby sharing is on and the firewall blocks KDE Connect on the network in use (a public zone, the rule "
        "removed)",
        lambda f: f["nearby_on"] and f["firewall_blocks"],
        lambda f: t("Geblokkeerd door de {link} op dit netwerk.", "Blocked by the {link} on this network."),
        ("nearby_on", "firewall_blocks")),
    # ------------------------------------------------------------------------------------------- sign-in ---
    Dependency(
        "signin-autologin-console", "inloggen", "sign-in-automatically", "console-mode", "start-in-console-mode",
        ("Starten in Consolemodus", "Start in Console mode"),
        "Start in Console mode is on (it signs in without a password at every start)",
        lambda f: f["console_autostart"],
        lambda f: t("Aan door {link}.", "On because of {link}."), ("console_autostart",)),
    # ----------------------------------------------------------------------------------------- controllers ---
    Dependency(
        "controllers-overlay-steam", "controllers", "controller-overlay", "console-mode", "console-mode",
        ("Consolemodus", "Console mode"),
        "the controller overlay is on and Steam is installed: in Console mode and in games Steam started, Steam's own "
        "overlay answers the Guide button and the BugOS overlay does not open",
        lambda f: f["overlay_on"] and f["steam_installed"],
        lambda f: t("In {link} en in games uit Steam opent Steam zijn eigen overlay.",
                    "In {link} and in games from Steam, Steam's own overlay opens instead."),
        ("overlay_on", "steam_installed")),
    Dependency(
        "controllers-guide-overlay-off", "controllers", "guide-button", "controllers", "controller-overlay",
        ("Controller-overlay", "Controller overlay"),
        "the controller overlay is off (how the Guide button opens it does nothing)",
        lambda f: not f["overlay_on"],
        lambda f: t("Zet {link} aan om dit te gebruiken.", "Turn on {link} to use this."), ("overlay_on",),
        disables=True),
    # ------------------------------------------------------------------------------------- accessibility ---
    Dependency(
        "accessibility-animations-light-mode", "zien", "animation-effects", "spelen", "light-mode",
        ("Lichte stand", "Light mode"),
        "Light mode is on (it sets the animation speed to 0 and puts the old speed back when it goes off)",
        lambda f: f["light_mode"],
        lambda f: t("Uit zolang {link} aan staat.", "Off while {link} is on."), ("light_mode",), disables=True),
    # -------------------------------------------------------------------------------------------- family ---
    Dependency(
        "family-dns-connection", "family", "family-safe-dns", "wifi", "wi-fi", ("Wifi en internet", "Wi-Fi and internet"),
        "Family-safe DNS is on while an active connection routes every name to its own DNS servers (a '~.' routing "
        "domain, a negative DNS priority or a full-tunnel VPN): systemd-resolved then asks those servers too",
        lambda f: f["family_dns"] != "off" and bool(f["dns_bypass"]),
        lambda f: t("{dns_bypass} gebruikt eigen DNS-servers voor alles: daar filtert dit misschien niet ({link}).",
                    "{dns_bypass} uses its own DNS servers for everything: the filter may not apply there ({link})."),
        ("family_dns", "dns_bypass")),
    # Console mode cannot lock (gamescope has no lock screen): it closes some minutes after the limit (B166).
    Dependency(
        "family-screen-time-console", "family", "section-your-family", "console-mode", "console-mode",
        ("Consolemodus", "Console mode"),
        "a child has screen time limits and Console mode can be used on this PC",
        lambda f: f["family_limits"] and f["console_mode"],
        lambda f: t("{link} sluit 5 minuten na de limiet.", "{link} closes 5 minutes after the limit."),
        ("family_limits", "console_mode")),
    Dependency(
        "console-mode-screen-time", "console-mode", "console-mode", "family", "section-your-family",
        ("Gezin", "Family"),
        "a child on this PC has screen time limits",
        lambda f: f["family_limits"],
        lambda f: t("Sluit 5 minuten na de limiet van een kind ({link}).",
                    "Closes 5 minutes after a child's limit ({link})."), ("family_limits",)),
    # ------------------------------------------------------------------------------------------ multitasking ---
    Dependency(
        "multitasking-snap-suggestions-snap-windows", "multitasking", "show-snap-suggestions", "multitasking",
        "snap-windows", ("Vensters vastklikken", "Snap windows"),
        "Snap windows is off (KWin's ElectricBorderTiling): Snap Assist never shows, not even after Meta+arrow",
        lambda f: not f["snap_windows"],
        lambda f: t("Zet {link} aan om dit te gebruiken.", "Turn on {link} to use this."), ("snap_windows",),
        disables=True),
]
BY_KEY = {d.key: d for d in DEPENDENCIES}


def for_page(page: str) -> list[Dependency]:
    return [d for d in DEPENDENCIES if d.page == page]


# ------------------------------------------------------------------------------------------- shared facts ---

def config_dir() -> Path:
    """~/.config/bugos ($BUGOS_CONFIG of the scripts)."""
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos"


def read_game_mode() -> bool:
    """Game mode is on while bugos-game-mode's marker exists (the same test as 'bugos-game-mode status')."""
    import bugos_config as bi
    if bi.VOORBEELD:
        return bool(bi._VB.get("game_mode", False))
    return (config_dir() / "spelmodus-aan").exists()


def _transient_units() -> Path:
    """Where the user's systemd keeps the files of units that a program started (systemd.unit(5), the load path)."""
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "systemd" / "transient"


def read_keep_awake() -> bool:
    """Keep awake (quick menu) is on: its service runs. Its file is there exactly that long."""
    import bugos_config as bi
    if bi.VOORBEELD:
        return bool(bi._VB.get("keep_awake", False))
    import bugos_quick_tiles
    return (_transient_units() / f"{bugos_quick_tiles.KEEP_AWAKE_UNIT}.service").exists()


def read_dark() -> bool:
    import bugos_ui
    return bool(bugos_ui.DONKER)


def read_true_black() -> bool:
    import bugos_config as bi
    try:
        return bool(bi.zwart())
    except OSError:
        return False


def read_contrast() -> str:
    """The contrast theme in use ('' for none): ~/.config/bugos/contrast, written by bugos-theme."""
    import bugos_config as bi
    try:
        return bi.contrast()
    except OSError:
        return ""


CONSOLE_AUTOSTART = Path(os.environ.get("BUGOS_CONSOLE_AUTOSTART", "/etc/sddm.conf.d/60-bugos-console.conf"))


def read_console_autostart() -> bool:
    """Start in Console mode is on for this account: bugos-console-root's SDDM file names it (User=)."""
    import bugos_config as bi
    if bi.VOORBEELD:
        return bool(bi._VB.get("console_autostart", False))
    import getpass
    try:
        lines = CONSOLE_AUTOSTART.read_text(encoding="utf-8").splitlines()
        me = getpass.getuser()
    except (OSError, KeyError):
        return False
    return any(line.split("=", 1)[1].strip() == me for line in lines
               if line.strip().startswith("User=") and "=" in line)


def read_light_mode() -> bool:
    """Light mode is on while bugos-light-mode's marker exists (~/.config/bugos/lichte-stand)."""
    import bugos_config as bi
    if bi.VOORBEELD:
        return bool(bi._VB.get("light_mode", False))
    return (config_dir() / "lichte-stand").exists()


def read_family_limits() -> bool:
    """A child on this computer has screen time limits (Family's policy.json, which everybody may read)."""
    import bugos_family
    return bugos_family.has_limits()


def _game_profiles() -> dict:
    import bugos_game_profiles
    return bugos_game_profiles.load()


def read_game_hdr_on() -> int:
    """How many games in Recent games have HDR set to On of their own (~/.config/bugos/game-profiles.json)."""
    import bugos_game_profiles
    return bugos_game_profiles.hdr_overrides(_game_profiles())["on"]


def read_game_hdr_off() -> int:
    import bugos_game_profiles
    return bugos_game_profiles.hdr_overrides(_game_profiles())["off"]


def read_games_auto() -> bool:
    """'Turn on with games' (Gaming): on unless turned off."""
    return bool(_game_profiles().get("auto", True))


READERS: dict[str, Callable[[], object]] = {
    "game_hdr_on": read_game_hdr_on,
    "game_hdr_off": read_game_hdr_off,
    "games_auto": read_games_auto,
    "game_mode": read_game_mode,
    "keep_awake": read_keep_awake,
    "dark": read_dark,
    "true_black": read_true_black,
    "contrast": read_contrast,
    "console_autostart": read_console_autostart,
    "light_mode": read_light_mode,
    "family_limits": read_family_limits,
}


# ----------------------------------------------------------------------------------------------- widgets ---
# Qt from here on: the registry above is usable without it.

from PySide6.QtCore import QFileSystemWatcher, QObject, Qt, QTimer, Signal  # noqa: E402
from PySide6.QtWidgets import QLabel, QWidget  # noqa: E402

from bugos_ui import Groep, ring_around  # noqa: E402

_hub = None


class _Hub(QObject):
    """Tells every page that a shared fact may have changed: a file in ~/.config/bugos came or went, or Keep awake did."""

    changed = Signal()
    GROWS = "game-mode-paused"   # written line by line: watched itself too, the folder only tells that it came

    def __init__(self):
        super().__init__()
        self.watcher = QFileSystemWatcher(self)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.changed)
        self.keep_awake = read_keep_awake()
        self.watch(config_dir(), _transient_units().parent, _transient_units())
        self.watcher.directoryChanged.connect(self.folder_changed)
        self.watcher.fileChanged.connect(lambda _p: self.timer.start())

    def watch(self, *folders: Path) -> None:
        for folder in folders:
            if str(folder) not in self.watcher.directories() and folder.is_dir():
                self.watcher.addPath(str(folder))

    def folder_changed(self, path: str) -> None:
        if path == str(config_dir()):
            self.timer.start()
            if os.path.exists(f"{path}/{self.GROWS}"):
                self.watcher.addPath(f"{path}/{self.GROWS}")
            return
        # systemd's folder: every app that starts is a unit there. Only Keep awake matters.
        self.watch(_transient_units())
        before, self.keep_awake = self.keep_awake, read_keep_awake()
        if self.keep_awake != before:
            self.timer.start()


def hub() -> _Hub:
    global _hub
    if _hub is None:
        _hub = _Hub()
    return _hub


def shared_changed() -> None:
    """A shared fact changed from inside Settings (the preview has no files to watch): refresh every page now."""
    hub().changed.emit()


class DependencyLine(QLabel):
    """The one line on an affected row: what takes precedence, with its name as a link to it."""

    def __init__(self, dep: Dependency):
        super().__init__()
        self.dep = dep
        self.setProperty("rol", "klein")
        self.setObjectName("dependency")
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                     | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setOpenExternalLinks(False)
        ring_around(self, 4)
        self.plain = ""
        self.hide()

    def focusInEvent(self, e) -> None:  # noqa: N802 (Qt name)
        super().focusInEvent(e)
        # Straight on to the link: Qt stops at the line first, where Enter does nothing, and at its link after that.
        if e.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            self.focusNextPrevChild(e.reason() == Qt.FocusReason.TabFocusReason)

    def show_text(self, facts: dict) -> None:
        template = self.dep.text(facts)
        values = {k: html.escape(str(v)) for k, v in facts.items() if v is not None}
        link = f'<a href="{self.dep.key}">{html.escape(self.dep.link_text())}</a>'
        self.setText(html.escape(template, quote=False).format(**{**values, "link": link}))
        try:
            self.plain = template.format(**{**{k: str(v) for k, v in facts.items() if v is not None},
                                            "link": self.dep.link_text()})
        except (KeyError, IndexError, ValueError):
            self.plain = template
        self.setAccessibleName(self.plain)
        self.setToolTip("")

    def thema_veranderd(self) -> None:
        # Qt gives a link its colour when the text is set, and does nothing when the text stays the same.
        text = self.text()
        self.clear()
        self.setText(text)


class Notes(QObject):
    """The dependency lines of one page: attach them to rows, feed them facts, and they show, hide and disable."""

    def __init__(self, page: QWidget):
        super().__init__(page)
        self.page = page
        self.facts: dict = {}
        self.lines: dict[str, DependencyLine] = {}
        self.blocks: dict[str, list[QWidget]] = {}
        self.blocked: set[str] = set()
        hub().changed.connect(self.refresh)

    def attach(self, key: str, row: QWidget | None = None, layout=None, index: int = -1,
               blocks: list[QWidget] | None = None) -> DependencyLine:
        """Put the line of registry entry 'key' under a row's description (a Rij), or into 'layout' at 'index'.
        'blocks': what is disabled while the condition holds (default: the row's icon, texts and control)."""
        dep = BY_KEY[key]
        line = DependencyLine(dep)
        line.linkActivated.connect(lambda _href, d=dep: self.open_source(d))
        if row is not None and layout is None:
            text_block = row.layout().itemAt(1).layout()   # Rij: icon, [title, description], control
            text_block.insertWidget(2, line)
        else:
            layout.insertWidget(index if index >= 0 else layout.count(), line)
            card = layout.parentWidget()
            if isinstance(card, Groep):
                # A card of rows has no margins of its own: the line starts where the rows' icons do (Rij), with
                # room around it, and the separator under it comes and goes with it.
                line.setContentsMargins(14, 10, 12, 6)
                card.watch(line)
        if blocks is None and row is not None:
            blocks = [w for w in (getattr(row, "icoon", None), getattr(row, "titel", None),
                                  getattr(row, "uitleg", None), getattr(row, "rechts", None),
                                  getattr(row, "pijl", None)) if w is not None]
        self.lines[key] = line
        self.blocks[key] = list(blocks or []) if dep.disables else []
        return line

    def block_also(self, key: str, *widgets: QWidget) -> None:
        """More widgets that are disabled with entry 'key' (its 'also' rows)."""
        self.blocks.setdefault(key, []).extend(widgets)

    def update(self, **facts) -> None:
        self.facts.update(facts)
        self.refresh()

    def current_facts(self) -> dict:
        needed = {n for key in self.lines for n in BY_KEY[key].needs}
        shared = {n: READERS[n]() for n in needed if n in READERS}
        return {**shared, **self.facts}

    def active(self, key: str, facts: dict | None = None) -> bool:
        dep = BY_KEY[key]
        facts = self.current_facts() if facts is None else facts
        try:
            return bool(dep.when(facts))
        except (KeyError, TypeError):   # the page has not told yet: say nothing
            return False

    def refresh(self) -> None:
        try:
            facts = self.current_facts()
        except RuntimeError:   # the page is gone
            return
        held: set[int] = set()   # widgets an active entry disables (two entries can block the same row)
        released: list[QWidget] = []
        for key, line in self.lines.items():
            on = self.active(key, facts)
            if on:
                line.show_text(facts)
            line.setVisible(on)
            if on and self.blocks.get(key):
                for w in self.blocks[key]:
                    w.setEnabled(False)
                    held.add(id(w))
                self.blocked.add(key)
            elif not on and key in self.blocked:
                released.extend(self.blocks[key])
                self.blocked.discard(key)
        for w in released:
            if id(w) not in held:
                w.setEnabled(True)

    def open_source(self, dep: Dependency) -> None:
        """The link: open the setting that takes precedence, as search does."""
        window = getattr(self.page, "venster", None) or self.page.window()
        go = getattr(window, "ga_naar_instelling", None)
        if callable(go):
            go(dep.source_page, dep.source_anchor)
        elif callable(getattr(window, "ga_naar", None)):
            window.ga_naar(dep.source_page)
