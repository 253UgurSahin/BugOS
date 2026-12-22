#!/usr/bin/env python3
"""Tests for settings that affect each other (bugos_settings_dependencies, CLAUDE.md "Settings that affect each other
say so").

  * the registry: unique keys, pages that exist, a link to a setting that is in the settings index, a {link} in every
    line, and the condition written out;
  * every entry is attached to its page (nothing in the registry that no page shows);
  * for every entry, in Settings itself (offscreen, preview mode): the state that makes its condition true is set the
    way a person would (a switch, a choice, game mode on), and then the affected row shows its one line with the name
    of the other setting, the row is disabled when the entry says so, the link opens the other setting (its page,
    scrolled to it and flashed, as search does), and when the condition ends the line goes and the row works again.

A new entry without a scenario here fails the test. Nothing on the computer changes.
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_settings_dependencies.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
INDEX = ROOT / "system_files" / "usr" / "share" / "bugos" / "settings-index.json"
sys.path.insert(0, str(PY))
TMP = Path(tempfile.mkdtemp(prefix="bugos-settings-deps-test-"))
(TMP / "run" / "systemd").mkdir(parents=True)   # as in a real session, before the first transient unit
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", LANGUAGE="",
                  HOME=str(TMP), XDG_CONFIG_HOME=str(TMP / "config"), BUGOS_SYS=str(TMP / "sys"), BUGOS_MEERDERE="1",
                  XDG_RUNTIME_DIR=str(TMP / "run"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.dont_write_bytecode = True

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


import bugos_captures as bc  # noqa: E402
import bugos_config as bi  # noqa: E402
import bugos_display_hdr as hdr  # noqa: E402
import bugos_game_settings as gs  # noqa: E402
import bugos_settings_dependencies as deps  # noqa: E402
import bugos_ui  # noqa: E402

# Affected settings that are not a row of the index (a custom layout), with why.
NOT_INDEXED = {("updates", "automatic-updates"): "the Updates list is not made of rows"}

# ---------------------------------------------------------------------------------------------- registry ---
index = json.loads(INDEX.read_text(encoding="utf-8"))
anchors = {(e["page"], e["anchor"]) for e in index["settings"]}
keys = [d.key for d in deps.DEPENDENCIES]
check(len(keys) == len(set(keys)) and len(keys) >= 15, f"registry: {len(keys)} entries, each key once")
for d in deps.DEPENDENCIES:
    check((d.source_page, d.source_anchor) in anchors,
          f"registry {d.key}: the link opens a setting of the index ({d.source_page} > {d.source_anchor})")
    check((d.page, d.anchor) in anchors or (d.page, d.anchor) in NOT_INDEXED,
          f"registry {d.key}: the affected setting is a setting of the index ({d.page} > {d.anchor})")
    check(all((d.page, a) in anchors for a in d.also), f"registry {d.key}: the rows disabled with it exist")
    check(bool(d.condition.strip()) and all(isinstance(x, str) and x for x in d.link) and d.needs,
          f"registry {d.key}: condition in words, the link's name in Dutch and English, the facts it reads")

# ------------------------------------------------------------------------------------------------ window ---
loader = importlib.machinery.SourceFileLoader("bugos_settings_app", str(ROOT / "system_files/usr/bin/bugos-settings"))
spec = importlib.util.spec_from_loader("bugos_settings_app", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["bugos_settings_app"] = mod
loader.exec_module(mod)

from PySide6.QtCore import QEvent, QThreadPool  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
bi._VB["gpu_overdrive"] = True   # the sample card with fan curve, Zero RPM and clocks
win = mod.Instellingen("start")
win.resize(1120, 1000)
win.show()


def settle(ms: int = 0) -> None:
    for _ in range(6):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()
    if ms:
        QTest.qWait(ms)


def page(key: str):
    win.ga_naar(key)
    settle()
    return win.paginas[key]


def set_game_mode(on: bool) -> None:
    """The Game mode switch on Gaming and coding, as a person flips it."""
    games = page("spelen")
    switch = games.schakels[("bugos-game-mode", ())]
    if switch.isChecked() != on:
        switch.click()
    settle()
    check(bool(bi._VB.get("game_mode")) is on, f"game mode is {'on' if on else 'off'} (the switch)")


def set_switch(switch, on: bool) -> None:
    if switch.isChecked() != on:
        switch.click()
    settle()


settle()

# Each scenario: (make it true, make it false), each returning the page key the affected row is on.


def gpu_curve(on: bool) -> str:
    p = page("graphics-card")
    p.fan_mode.knoppen["custom" if on else "auto"].click()
    set_switch(p.zero_rpm, True)
    return "graphics-card"


def gpu_clock(on: bool) -> str:
    p = page("graphics-card")
    if not p.advanced_open:
        p.toggle_advanced()
    p.power.balk.setValue(p.card.power.minimum if on else p.card.power.default)
    p.clock.balk.setValue(100)
    settle()
    return "graphics-card"


def gpu_advanced_off(on: bool) -> str:
    """A clock offset was kept, and Advanced tuning is off since the last restart."""
    bi._VB["gpu_tuned"] = {"0000:03:00.0": {"power_cap": 280, "clock_offset": -100}} if on else {}
    bi._VB["gpu_overdrive"] = not on
    page("graphics-card").ververs()
    settle()
    return "graphics-card"


def night_light(on: bool) -> str:
    set_game_mode(on)
    set_switch(page("scherm").nacht, True)
    return "scherm"


def dnd(on: bool) -> str:
    set_game_mode(True)
    set_switch(page("meldingen").storen, on)
    return "meldingen"


def dnd_fullscreen(on: bool) -> str:
    set_game_mode(False)
    set_switch(page("meldingen").storen, on)
    return "meldingen"


def power_mode(on: bool) -> str:
    set_game_mode(on)
    page("energie").profielen["performance"].click()
    settle()
    return "energie"


def screen_off(on: bool) -> str:
    set_game_mode(True)
    page("energie").scherm_uit.knoppen[600 if on else 0].click()
    settle()
    return "energie"


def sleep(on: bool) -> str:
    set_game_mode(True)
    page("energie").slaap.knoppen[1800 if on else 0].click()
    settle()
    return "energie"


def lock(on: bool) -> str:
    set_game_mode(on)
    page("inloggen").slot.knoppen[15].click()
    settle()
    return "inloggen"


def keep_awake(on: bool) -> None:
    """Keep awake: a button of the quick menu, so nothing in Settings switches it."""
    bi._VB["keep_awake"] = on
    deps.shared_changed()
    settle()


def screen_off_awake(on: bool) -> str:
    set_game_mode(False)
    keep_awake(on)
    page("energie").scherm_uit.knoppen[600].click()
    settle()
    return "energie"


def sleep_awake(on: bool) -> str:
    set_game_mode(False)
    keep_awake(on)
    page("energie").slaap.knoppen[1800].click()
    settle()
    return "energie"


def lock_awake(on: bool) -> str:
    set_game_mode(False)
    keep_awake(on)
    page("inloggen").slot.knoppen[15].click()
    settle()
    return "inloggen"


def screen_off_sleep(on: bool) -> str:
    """Screen off after 30 minutes, Sleep after 10 (on: the computer sleeps before the screen goes off) or 60."""
    set_game_mode(False)
    keep_awake(False)
    p = page("energie")
    p.scherm_uit.knoppen[1800].click()
    p.slaap.knoppen[600 if on else 3600].click()
    settle()
    return "energie"


def updates(on: bool) -> str:
    set_game_mode(on)
    set_switch(page("updates").auto, True)
    return "updates"


def captures(on: bool) -> str:
    set_game_mode(not on)
    p = page("captures")
    set_switch(p.replay_switch, True)
    p.when.knoppen["gamemode"].click()
    settle()
    return "captures"


def captures_battery(on: bool) -> str:
    """Record what happened, Always, on battery power: with Record on battery power off (on: nothing is recorded) or on."""
    set_game_mode(False)
    bi._VB["captures_state"] = {"running": True, "on_battery": True}
    p = page("captures")
    p.ververs()
    settle()
    set_switch(p.replay_switch, True)
    p.when.knoppen["always"].click()
    set_switch(p.battery_switch, not on)
    settle()
    return "captures"


def captures_storage(on: bool) -> str:
    """Store the replay in Memory, on a computer with 16 GB: 10 minutes at Very high (on) or 30 seconds."""
    bc.mem_total_mb = lambda: 16000
    p = page("captures")
    set_switch(p.replay_switch, True)
    p.quality.knoppen["very_high"].click()
    p.length.knoppen[600 if on else 30].click()
    if not p.storage_row.isVisibleTo(p):
        p.toggle_advanced()
    p.storage.knoppen["ram"].click()
    settle()
    return "captures"


def captures_microphone(on: bool) -> str:
    """The microphone is recorded too, and it is off in Sound (on) or not: a recording of it is silent."""
    set_switch(page("captures").mic_switch, True)
    set_switch(page("geluid").mic_uit, on)
    page("captures")
    return "captures"


def overlay(on: bool) -> str:
    set_game_mode(not on)
    page("spelen").overlay_choices.knoppen["fps"].click()
    settle()
    return "spelen"


def hdr_games(on: bool) -> str:
    """An HDR screen, with HDR off (on: the line) or on in Display."""
    p = page("spelen")
    screen = hdr.ScreenColor("DP-1", True, True, not on, 203, True, "automatic")
    p.show_hdr_games(({"DP-1": screen}, False))
    settle()
    return "spelen"


def hdr_games_gamescope(on: bool) -> str:
    """Gamescope for Steam was installed (on) or is not there, and HDR is on in Display."""
    if on:
        page("spelen").layer_button.click()
        settle()
    else:
        bi._VB["gamescope_layer"] = False
    return hdr_games(False)


def true_black(on: bool) -> str:
    p = page("uiterlijk")
    p.thema[not on].click()
    settle()
    return "uiterlijk"


def contrast_theme(on: bool) -> str:
    """Settings > Easier to see > Contrast themes: pick Dusk (or None) and Apply, as a person does."""
    p = page("contrast")
    p.previews["dusk" if on else ""].click()
    p.apply_button.click()
    settle()
    page("uiterlijk")
    return "uiterlijk"


def taskbar_background(on: bool) -> str:
    bugos_ui.zet_thema(True)
    bi._VB["zwart"] = on
    settle()
    page("taakbalk")
    return "taakbalk"


def taskbar_background_contrast(on: bool) -> str:
    """A contrast theme has its own colour for the bar, and no glass."""
    contrast_theme(on)
    page("taakbalk")
    return "taakbalk"


def taskbar_background_light_mode(on: bool) -> str:
    """The classic desktop: Plasma only has a see-through bar while there is blur, and Light mode turns that off."""
    light_mode(on)
    page("taakbalk").deps.update(shell_taskbar=False)
    settle()
    return "taakbalk"


def all_apps(on: bool) -> str:
    p = page("taakbalk")
    below = p.kaarten["below_pinned"]
    below.segment.knoppen[0 if on else 1].click()
    settle()
    return "taakbalk"


def recent_not_remembered(on: bool) -> str:
    """Privacy does not remember what you opened: Start has nothing to show under Recently used."""
    set_switch(page("privacy").recent, not on)
    page("taakbalk").kaarten["below_pinned"].segment.knoppen[0].click()
    settle()
    return "taakbalk"


def tray_dock(on: bool) -> str:
    p = page("taakbalk")
    p.stijlen["vast" if on else "dock"].click()
    settle()
    return "taakbalk"


def key_repeat(on: bool) -> str:
    set_switch(page("toetsenbord").herhalen, not on)
    return "toetsenbord"


def touchpad_off(on: bool) -> str:
    row = next(r for r in page("muis").findChildren(bugos_ui.Rij) if r.titel.text() == "Touchpad on")
    set_switch(row.rechts, not on)
    return "muis"


def console_autostart(on: bool) -> str:
    bi._VB["console_autostart"] = on
    page("inloggen")
    return "inloggen"


def family_dns(on: bool) -> str:
    """Family-safe DNS on, and a connection that routes every name to its own DNS (on) or none."""
    import bugos_family
    bugos_family.set_dns("cloudflare")
    bi._VB["family"]["bypass"] = "Work VPN" if on else ""
    p = page("family")
    p.ververs()
    settle()
    return "family"


def screen_time(on: bool) -> None:
    """A child of this computer (the sample's) has screen time limits, or has them switched off."""
    import bugos_family
    child = bugos_family.load_policy()["huiswerk"]
    bugos_family.set_child(bugos_family.Child(child.user, on, child.days))


def family_console(on: bool) -> str:
    """Screen time limits on a computer that has Console mode (Steam is there in the sample)."""
    screen_time(on)
    page("family").ververs()
    settle()
    return "family"


def console_family(on: bool) -> str:
    screen_time(on)
    page("console-mode").ververs()
    settle()
    return "console-mode"


def light_mode(on: bool) -> str:
    """Light mode (Gaming and coding) turns animations off: the Animation effects switch on Accessibility waits."""
    set_switch(page("spelen").schakels[("bugos-light-mode", ())], on)
    return "zien"


def lighting_page():
    p = page("lighting")
    set_switch(p.master, True)
    return p


def lighting_off(on: bool) -> str:
    set_switch(page("lighting").master, not on)
    return "lighting"


def lighting_accent(on: bool) -> str:
    p = lighting_page()
    p.effect.knoppen["static"].click()
    set_switch(p.accent, on)
    return "lighting"


def lighting_effect(on: bool) -> str:
    p = lighting_page()
    set_switch(p.accent, False)
    p.effect.knoppen["spectrum" if on else "static"].click()
    settle()
    return "lighting"


def phone_link_firewall(on: bool) -> str:
    """Phone Link on (the sample), on a network whose firewall zone blocks KDE Connect's ports (on) or not."""
    bi._VB["phone_link_blocked"] = on
    page("telefoon").ververs()
    settle()
    return "telefoon"


def nearby_firewall(on: bool) -> str:
    bi._VB["phone_link_blocked"] = on
    page("nearby").ververs()
    settle()
    return "nearby"


def game_choice(key: str, what: str, value: str) -> None:
    """Gaming > Recent games: a game's Options menu, as a person picks from it."""
    p = page("spelen")
    menu = p.game_menu(key)
    action = next(a for a in menu.actions() if a.data() == f"{what}:{value}")
    action.trigger()
    settle()


GAME = "steam:1091420"   # a game of the preview's Recent games


def display_hdr_game(on: bool) -> str:
    game_choice(GAME, "hdr", "on" if on else "default")
    page("scherm")
    return "scherm"


def hdr_games_game_off(on: bool) -> str:
    game_choice(GAME, "hdr", "off" if on else "default")
    return "spelen"


def game_hdr_proton(on: bool) -> str:
    set_switch(page("spelen").hdr_games_switch, False)
    game_choice(GAME, "hdr", "on" if on else "default")
    return "spelen"


def games_auto(on: bool) -> str:
    set_switch(page("spelen").games_auto, not on)
    return "spelen"


def priority_dnd(on: bool) -> str:
    set_switch(page("meldingen").storen, not on)
    return "meldingen"


def dnd_priority(on: bool) -> str:
    set_game_mode(False)
    p = page("meldingen")
    set_switch(p.calls, True)
    set_switch(p.storen, on)
    return "meldingen"


def calls_game_mode(on: bool) -> str:
    set_game_mode(on)
    page("meldingen")
    return "meldingen"


def controller_overlay_off(on: bool) -> str:
    """The Controller overlay switch on Controllers, as a person flips it (off makes the Guide button row wait)."""
    set_switch(page("controllers").overlay_switch, not on)
    return "controllers"


def controller_overlay_steam(on: bool) -> str:
    """Steam installed (the sample's Flatpak) and the overlay on: Steam's own overlay wins in Console mode."""
    return controller_overlay_off(not on)


def snap_windows_off(on: bool) -> str:
    """Snap windows off on Multitasking: Show snap suggestions waits."""
    set_switch(page("multitasking").snap, not on)
    return "multitasking"


SCENARIOS = {
    "display-hdr-game-profiles": display_hdr_game,
    "gaming-hdr-games-game-off": hdr_games_game_off,
    "gaming-game-hdr-proton": game_hdr_proton,
    "gaming-recent-games-auto": games_auto,
    "notifications-priority-dnd": priority_dnd,
    "notifications-dnd-priority": dnd_priority,
    "notifications-calls-game-mode": calls_game_mode,
    "gpu-fan-curve-zero-rpm": gpu_curve,
    "gpu-clock-power-limit": gpu_clock,
    "gpu-tuning-advanced": gpu_advanced_off,
    "display-night-light-game-mode": night_light,
    "notifications-dnd-game-mode": dnd,
    "notifications-fullscreen-dnd": dnd_fullscreen,
    "notifications-test-dnd": dnd_fullscreen,
    "power-mode-game-mode": power_mode,
    "power-screen-off-game-mode": screen_off,
    "power-sleep-game-mode": sleep,
    "signin-lock-game-mode": lock,
    "power-screen-off-keep-awake": screen_off_awake,
    "power-sleep-keep-awake": sleep_awake,
    "signin-lock-keep-awake": lock_awake,
    "power-screen-off-sleep": screen_off_sleep,
    "updates-game-mode": updates,
    "captures-when-game-mode": captures,
    "captures-on-battery": captures_battery,
    "captures-storage-size": captures_storage,
    "captures-microphone-off": captures_microphone,
    "gaming-overlay-game-mode": overlay,
    "gaming-hdr-games-display": hdr_games,
    "gaming-hdr-games-gamescope": hdr_games_gamescope,
    "appearance-theme-contrast": contrast_theme,
    "appearance-true-black-dark": true_black,
    "appearance-true-black-contrast": contrast_theme,
    "taskbar-background-true-black": taskbar_background,
    "taskbar-background-contrast": taskbar_background_contrast,
    "taskbar-background-light-mode": taskbar_background_light_mode,
    "taskbar-recently-used-privacy": recent_not_remembered,
    "taskbar-all-apps-view": all_apps,
    "taskbar-tray-dock": tray_dock,
    "lighting-off": lighting_off,
    "lighting-colour-accent": lighting_accent,
    "lighting-colour-effect": lighting_effect,
    "keyboard-repeat": key_repeat,
    "touchpad-off": touchpad_off,
    "signin-autologin-console": console_autostart,
    "family-dns-connection": family_dns,
    "family-screen-time-console": family_console,
    "console-mode-screen-time": console_family,
    "accessibility-animations-light-mode": light_mode,
    "phone-link-firewall": phone_link_firewall,
    "nearby-sharing-firewall": nearby_firewall,
    "controllers-overlay-steam": controller_overlay_steam,
    "controllers-guide-overlay-off": controller_overlay_off,
    "multitasking-snap-suggestions-snap-windows": snap_windows_off,
}
check(set(SCENARIOS) == set(keys), f"every registry entry has a scenario here (missing: {sorted(set(keys) - set(SCENARIOS))}, "
                                   f"unknown: {sorted(set(SCENARIOS) - set(keys))})")

# Every entry is attached on its page.
attached: set[str] = set()
for d in deps.DEPENDENCIES:
    p = page(d.page)
    notes = getattr(p, "deps", None)
    attached |= set(notes.lines) if notes is not None else set()
check(attached == set(keys), f"every registry entry is attached to a row of its page (not: {sorted(set(keys) - attached)})")


def disabled(notes, key: str) -> bool:
    blocks = notes.blocks.get(key) or []
    return bool(blocks) and not any(w.isEnabled() for w in blocks)


for d in deps.DEPENDENCIES:
    scenario = SCENARIOS.get(d.key)
    if scenario is None or d.key not in attached:
        continue
    key = scenario(True)
    p = win.paginas[key]
    if win.huidige() != key:
        win.ga_naar(key)
        settle()
    line = p.deps.lines[d.key]
    shown = line.isVisibleTo(p) and win.huidige() == d.page
    check(shown and d.link_text() in line.plain and f'href="{d.key}"' in line.text(),
          f"{d.key}: the line shows on {d.page} > {d.anchor} with a link to {d.link_text()} ({line.plain!r})")
    # The card grows with the line: nothing in it is cut off (B304, the small cards of Taskbar and Start).
    if shown:
        card = line.parentWidget()
        needs = card.heightForWidth(card.width()) if card.hasHeightForWidth() else card.minimumSizeHint().height()
        check(card.height() >= needs, f"{d.key}: the card has room for the line ({card.height()} px, it needs {needs})")
    # A line in a card of its own starts where the rows start, with room above it (B032), not in the card's corner.
    if shown and isinstance(line.parentWidget(), bugos_ui.Groep):
        row = next(r for r in line.parentWidget().findChildren(bugos_ui.Rij) if r.isVisibleTo(p))
        left = line.contentsRect().left() + line.x()
        icon = row.x() + row.layout().contentsMargins().left()
        check(left == icon and line.contentsRect().top() >= 8,
              f"{d.key}: the line starts at the icons of the card, {icon} px in, with room above it (starts at {left}, "
              f"{line.contentsRect().top()} px down)")
    if d.disables:
        check(disabled(p.deps, d.key) and line.isEnabled(),
              f"{d.key}: the row is disabled while it holds, the line and its link are not")
        if d.also:
            check(len(p.deps.blocks[d.key]) > 4, f"{d.key}: {', '.join(d.also)} disabled with it")
    # The link: the other setting's page, scrolled to it and flashed (search's jump).
    line.linkActivated.emit(d.key)
    settle(300)
    jump = win._jump
    check(win.huidige() == d.source_page and jump is not None and jump.entry["anchor"] == d.source_anchor
          and jump.widget is not None,
          f"{d.key}: the link opens {d.source_page} > {d.source_anchor} (found: {jump.widget is not None if jump else None})")
    # The condition ends: the line goes, the row works again.
    key = scenario(False)
    if win.huidige() != key:
        win.ga_naar(key)
        settle()
    line = p.deps.lines[d.key]   # (Mouse and touchpad makes its rows again when it is opened)
    check(not line.isVisibleTo(p) and (not d.disables or not disabled(p.deps, d.key)),
          f"{d.key}: when the condition ends the line goes" + (" and the row works again" if d.disables else ""))

# B297: only Recently used stays empty; All apps and Nothing are what they say.
recent_not_remembered(True)
seen = []
for button in page("taakbalk").kaarten["below_pinned"].segment.knoppen:
    button.click()
    settle()
    line = page("taakbalk").deps.lines["taskbar-recently-used-privacy"]
    seen.append(line.plain if line.isVisibleTo(page("taakbalk")) else "")
check(seen == ["Empty while Remember the files you opened is off.", "", ""],
      f"Taskbar and Start: Below Pinned says that Recently used stays empty, and only then ({seen})")
recent_not_remembered(False)

# B427: the microphone. The line comes at once when you choose to record it, by itself when it is turned off on the keyboard,
# and not for somebody who does not record it.
def about_microphone() -> str:
    line = page("captures").deps.lines.get("captures-microphone-off")
    return line.plain if line is not None and line.isVisibleTo(page("captures")) else ""


set_switch(page("geluid").mic_uit, True)
seen = []
for on in (False, True):
    set_switch(page("captures").mic_switch, on)
    seen.append(about_microphone())
bi._VB["mic_stil"] = False
page("captures").follow.look()
settle()
seen.append(about_microphone())
bi._VB["mic_stil"] = True
page("captures").follow.look()
settle()
seen.append(about_microphone())
line = "Not recording now: the microphone is off in Sound."
check(seen == ["", line, "", line], f"Captures: Microphone says that it is off in Sound, as soon as it matters ({seen})")
check(page("captures").mic_switch.isEnabled(), "Captures: and you can still choose not to record it")
set_switch(page("geluid").mic_uit, False)
set_switch(page("captures").mic_switch, False)

# B427: HDR in games and gamescope. With a Steam that has the gamescope of BugOS itself, a chosen size tells that games run in it;
# with HDR off in Display there is one line, about that.
def about_hdr() -> list[str]:
    settle()
    return [x.plain for x in games.deps.lines.values() if games.hdr_games_row.isAncestorOf(x) and x.isVisibleTo(games)]


bi._VB["steam_kind"] = "native"
hdr_games(False)
games = win.paginas["spelen"]
games.show_scope(gs.scope_status())
seen = [about_hdr()]
for value in ("performance", ""):
    games.render_choices.knoppen[value].click()
    seen.append(about_hdr())
games.render_choices.knoppen["performance"].click()
settle()
hdr_games(True)
seen.append(about_hdr())
check(seen == [[], ["Games in gamescope use their launch options for this."], [], ["Only works while HDR is on in Display."]],
      f"Gaming: HDR in games says where games in gamescope get their HDR from ({seen})")
games.render_choices.knoppen[""].click()
settle()
del bi._VB["steam_kind"]

# B427: Light mode and the taskbar. The bar of the new desktop stays see-through without the blur, so there is nothing to say.
light_mode(True)
bar = page("taakbalk")
bar.deps.update(shell_taskbar=True)
line = bar.deps.lines.get("taskbar-background-light-mode")
check(line is not None and not line.isVisibleTo(bar) and bar.kaarten["achtergrond"].segment.isEnabled(),
      "Taskbar and Start: on the new desktop Light mode leaves the background of the bar alone")
light_mode(False)

# B257: the same when the page is read again (opened once more): on Never there is nothing to pause.
for name, scenario in (("power-screen-off-game-mode", screen_off), ("power-sleep-game-mode", sleep)):
    for on in (False, True):
        p = page(scenario(on))
        p.ververs()
        settle()
        check(p.deps.lines[name].isVisibleTo(p) is on,
              f"{name}: read again with {'a time' if on else 'Never'}: {'the line' if on else 'no line'} about game mode")

# B275: Test notification: with Do not disturb on (also game mode's) nothing shows, so the button waits.
for name, scenario in (("Do not disturb", dnd_fullscreen), ("game mode", dnd)):
    p = win.paginas[scenario(True)]
    button = next(b for b in p.proef_rij.findChildren(QAbstractButton) if b.text() == "Show")
    held = button.isEnabled()
    p.ververs()
    settle()
    held = (held, button.isEnabled())
    scenario(False)
    check(held == (False, False) and button.isEnabled(), f"Notifications: Test notification waits while {name} keeps it quiet ({held}, after it {button.isEnabled()})")

# B270: Sleep turns the screen off too. When it comes first, Screen off says so; not when Sleep itself does not happen (Never,
# game mode, Keep awake). And a row has one line at a time.
set_game_mode(False)
power, signin = page("energie"), page("inloggen")


def notes_of(p, row) -> list[str]:
    return [line.plain for line in p.deps.lines.values() if row.isAncestorOf(line) and line.isVisibleTo(p)]


for screen_time_s, sleep_s, text in ((1800, 600, "Sleep comes first, after 10 min."), (0, 600, "Sleep comes first, after 10 min."),
                                     (0, 3600, "Sleep comes first, after 1 h."), (600, 600, ""), (300, 600, ""), (1800, 0, ""), (0, 0, "")):
    page("energie").scherm_uit.knoppen[screen_time_s].click()
    page("energie").slaap.knoppen[sleep_s].click()
    settle()
    for how in ("chosen", "read again"):
        got = notes_of(power, power.scherm_rij)
        check(got == ([text] if text else []), f"Power: Screen off {screen_time_s // 60} min, Sleep {sleep_s // 60} min (0: Never), {how}: {got}")
        power.ververs()
        settle()
page("energie").scherm_uit.knoppen[1800].click()
power.slaap.knoppen[600].click()
page("inloggen").slot.knoppen[15].click()
for game, awake, text in ((True, False, "Paused while Game mode is on."), (True, True, "Paused while Game mode is on."),
                          (False, True, "Paused while Keep awake is on in the quick menu.")):
    set_game_mode(game)
    keep_awake(awake)
    page("inloggen")
    page("energie")
    got = [notes_of(power, power.scherm_rij), notes_of(power, power.slaap_rij), notes_of(signin, signin.slot_rij)]
    check(got == [[text]] * 3, f"game mode {game}, Keep awake {awake}: one and the same line on Screen off, Sleep and the lock ({got})")
set_game_mode(False)
keep_awake(False)

# Screen time and Console mode: both lines say the time that bugos-family-root really gives, and there is no line on a
# computer without Console mode.
import bugos_family  # noqa: E402
family_console(True)
console_family(True)
lines = [page(k).deps.lines[d].plain for k, d in (("family", "family-screen-time-console"),
                                                  ("console-mode", "console-mode-screen-time"))]
check(all(f"{bugos_family.CONSOLE_GRACE} minutes after" in x for x in lines),
      f"Family and Console mode: both name the minutes after the limit ({lines})")
bi._VB["console_login"] = "plasma"
family_console(True)
check(not page("family").deps.lines["family-screen-time-console"].isVisibleTo(page("family")),
      "Family: no line about Console mode where it cannot be used (another sign-in screen)")
del bi._VB["console_login"]

# A light contrast theme (Desert): the true-black row names the contrast theme only, not 'only works with Dark';
# turned off again, light gives the 'Dark' line back and the row stays disabled (two entries block the same row).
true_black(True)   # Light
cpage = page("contrast")
cpage.previews["desert"].click()
cpage.apply_button.click()
settle()
look = page("uiterlijk")
check(look.deps.lines["appearance-true-black-contrast"].isVisibleTo(look)
      and not look.deps.lines["appearance-true-black-dark"].isVisibleTo(look) and not look.zwart_rij.rechts.isEnabled()
      and bugos_ui.CONTRAST == "desert" and not bugos_ui.DONKER,
      "Appearance: Desert (light) is on: one line names the contrast theme, true black is disabled")
cpage = page("contrast")
cpage.previews[""].click()
cpage.apply_button.click()
settle()
look = page("uiterlijk")
check(not look.deps.lines["appearance-true-black-contrast"].isVisibleTo(look)
      and look.deps.lines["appearance-true-black-dark"].isVisibleTo(look) and not look.zwart_rij.rechts.isEnabled()
      and bugos_ui.CONTRAST == "",
      "Appearance: contrast off, light again: the 'Dark' line is back and true black stays disabled")

# The Zero RPM line names the stop temperature when the card reports it (amdgpu fan_zero_rpm_stop_temperature).
gpu_page = page("graphics-card")
gpu_curve(True)
gpu_page.card.zero_rpm_stop = 50
gpu_page.edited()
check("below 50 °C, whatever the curve" in gpu_page.deps.lines["gpu-fan-curve-zero-rpm"].plain,
      "Graphics card: Zero RPM with a custom curve names the stop temperature")
set_switch(gpu_page.zero_rpm, False)
check(not gpu_page.deps.lines["gpu-fan-curve-zero-rpm"].isVisibleTo(gpu_page),
      "Graphics card: Zero RPM off: the curve is the curve, no line")

# A change elsewhere (the quick menu) reaches an open page: game mode's marker in ~/.config/bugos.
win.ga_naar("scherm")
settle()
set_switch(page("scherm").nacht, True)
bi._VB["game_mode"] = True
deps.shared_changed()
settle()
check(page("scherm").deps.lines["display-night-light-game-mode"].isVisibleTo(page("scherm")),
      "Display: game mode turned on elsewhere: the Night light line follows")

# Not in preview: the game mode marker and Start in Console mode are read from the real files.
bi.VOORBEELD = False
try:
    marker = deps.config_dir() / "spelmodus-aan"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("")
    on = deps.read_game_mode()
    marker.unlink()
    check(on and not deps.read_game_mode(), "game mode: read from bugos-game-mode's marker (~/.config/bugos/spelmodus-aan)")
    conf = TMP / "60-bugos-console.conf"
    import getpass
    conf.write_text(f"[Autologin]\nUser={getpass.getuser()}\nSession=zz-bugos-console.desktop\n")
    deps.CONSOLE_AUTOSTART = conf
    on = deps.read_console_autostart()
    conf.write_text("[Autologin]\nUser=someone-else\n")
    check(on and not deps.read_console_autostart(), "Start in Console mode: read from SDDM's file, for this account only")
    # Keep awake runs as a transient unit of the user's systemd, which keeps its file in the runtime folder while it runs. An open
    # page follows it, also when this is the first such unit of the session (then the folder is new).
    p = page("energie")
    p.deps.update(screen_off=600, sleep=1800, sleep_time="30 min")
    row = p.deps.lines["power-screen-off-keep-awake"]
    unit = TMP / "run" / "systemd" / "transient" / "bugos-keep-awake.service"
    seen = []
    for turn in range(2):
        for there in (True, False):
            unit.parent.mkdir(exist_ok=True)
            unit.write_text("") if there else unit.unlink()
            for _ in range(60):
                if row.isVisibleTo(p) is there:
                    break
                QTest.qWait(50)
            seen.append((deps.read_keep_awake(), row.isVisibleTo(p)))
    check(seen == [(True, True), (False, False)] * 2, f"Keep awake: read from systemd's file of the running unit; an open page follows it ({seen})")

    # B295: the switches of an open page follow a change from elsewhere (the quick menu, a game) too. The real page,
    # with a stand-in for each program that it asks.
    programs = TMP / "bin"
    programs.mkdir()
    for name in ("bugos-game-mode", "bugos-developer", "bugos-light-mode"):
        (programs / name).write_text(f"""#!/bin/sh
echo "$*" >>"{programs}/{name}.log"
case "$*" in
status) if [ -e "{marker}" ]; then echo aan; else echo uit; fi
    if [ -e "{programs}/hold" ] && mkdir "{programs}/held" 2>/dev/null; then   # this one answer comes late
        while [ -e "{programs}/hold" ]; do sleep 0.05; done
    fi ;;
aan) touch "{marker}" ;;
esac
""")
        (programs / name).chmod(0o755)
    old_path = os.environ["PATH"]
    os.environ["PATH"] = f"{programs}:{old_path}"
    deps._hub = None   # a new one, now that the folder is there
    try:
        win.close()
        live = mod.Instellingen("spelen")
        live.show()
        live.activateWindow()
        gaming = live.paginas["spelen"]
        switch = gaming.schakels[("bugos-game-mode", ())]

        def wait_for(test, seconds: float = 10) -> bool:
            end = time.monotonic() + seconds
            while time.monotonic() < end and not test():
                QTest.qWait(20)
            return bool(test())

        def followed(on: bool) -> bool:
            """The switch shows it, and can be used."""
            return wait_for(lambda: switch.isEnabled() and switch.isChecked() == on)

        seen = [followed(False)]
        marker.write_text("")          # what bugos-game-mode does when the quick menu or a game turns it on
        seen.append(followed(True))
        marker.unlink()
        seen.append(followed(False))
        check(seen == [True] * 3, f"B295: Gaming and coding: the Game mode switch follows a change from elsewhere ({seen})")

        # What waits during a game goes with it, and comes line by line.
        paused, waiting = deps.config_dir() / "game-mode-paused", lambda: gaming.paused_row.uitleg.text()
        paused.write_text("timer\tbugos-cloud-backup.timer\n")
        seen = [wait_for(lambda: "Waiting now: Cloud backup." in waiting())]
        with paused.open("a") as f:
            f.write("baloo\tkde-baloo.service\n")
        seen.append(wait_for(lambda: "Waiting now: Cloud backup, File indexing (search)." in waiting()))
        paused.unlink()
        seen.append(wait_for(lambda: "Waiting now" not in waiting()))
        check(seen == [True] * 3, f"B295: 'While you play' says what waits now, all of it, and stops with the game ({seen})")

        # An answer from before your own click does not put the switch back.
        settle(400)
        (programs / "hold").touch()
        gaming.ververs_schakels()      # asks now, and hears 'off' much later
        asked = wait_for((programs / "held").is_dir)
        switch.click()
        mine = followed(True)
        (programs / "hold").unlink()
        settle(300)
        check(asked and mine and switch.isChecked(), "B295: an answer from before your click does not undo the switch "
                                                     f"({asked}, {mine}, {switch.isChecked()})")

        # What is not kept in ~/.config/bugos (the start-up menu, Plasma's taskbar): read again when you come back.
        live.ga_naar("over")
        live.ga_naar("spelen")
        settle(300)
        log = programs / "bugos-developer.log"
        log.write_text("")
        for kind in (False, True):     # another window, and back
            live.isActiveWindow = lambda active=kind: active
            live.changeEvent(QEvent(QEvent.Type.ActivationChange))
        del live.isActiveWindow
        settle(300)
        check("status" in log.read_text(), "B295: back in Settings: the switches of the open page are read again")
        live.close()
    finally:
        os.environ["PATH"] = old_path
        marker.unlink(missing_ok=True)
finally:
    bi.VOORBEELD = True

# B400: with Tab you come to the link at once (Qt stops at the line first, where Enter does nothing), and then go on.
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget  # noqa: E402
box = QWidget()
box_lay = QVBoxLayout(box)
above, line, below = QPushButton("above"), deps.DependencyLine(deps.BY_KEY["taskbar-tray-dock"]), QPushButton("below")
for part in (above, line, below):
    box_lay.addWidget(part)
line.show_text({})
line.show()
opened: list[str] = []
line.linkActivated.connect(opened.append)
box.show()
box.activateWindow()
settle()
above.setFocus()
walk = []
for key in (Qt.Key.Key_Tab, Qt.Key.Key_Return, Qt.Key.Key_Tab, Qt.Key.Key_Backtab, Qt.Key.Key_Backtab):
    QTest.keyClick(app.focusWidget(), key)
    walk.append((type(app.focusWidget()).__name__, line.selectedText(), len(opened)))
check(walk == [("DependencyLine", "Dock", 0), ("DependencyLine", "Dock", 1), ("QPushButton", "", 1), ("DependencyLine", "Dock", 1),
               ("QPushButton", "", 1)],
      f"keyboard: the link in a line about another setting is one stop, and Enter opens it ({walk})")
box.close()

win.close()
print()
print("All dependency checks passed." if not failures else f"{failures} check(s) FAILED.")
sys.exit(1 if failures else 0)
