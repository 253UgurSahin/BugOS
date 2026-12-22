#!/usr/bin/env python3
"""Tests for Console mode in Settings (Apps and gaming > Console mode) and the Start menu entry.

- bugos_console: the displays from 'kscreen-doctor -j' (the owner's 5120x2160 165 Hz OLED on DP-1, a TV on HDMI that is
  off on the desktop), the keyboard from kxkbrc (or localectl), Steam (Flathub or rpm), the login screen
  (bugos-inlogscherm), and ~/.config/environment.d/10-gamescope-session.conf: upstream's variable names, HDR off by
  default, an empty ADAPTIVE_SYNC without VRR (gamescope-session-plus tests '-n', and systemd never unsets a key that
  is left out), the saved display kept when kscreen-doctor fails, nothing that is unsafe to source as shell. The
  backend is a fake /usr/libexec/bugos-console that records its arguments: only 'switch console', 'status --json' and
  'autostart on|off' may reach it.
- The page, offscreen: sample mode (RX 9070 XT, DP-1 5120x2160 165 Hz), the hidden states (no Steam, Plasma Login
  fallback), the Nvidia beta line, HDR and Start in Console mode off by default, Details, the confirm dialog, and the
  page against the fake backend (switch, autostart with its own question, HDR and display choice written to the file).
- The Gaming page links to the sub-page; 'bugos-settings --console-switch' (bugos-console-mode.desktop) shows the same
  dialog without the Settings window.

Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_console_settings.py
"""

from __future__ import annotations

import configparser
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
sys.path.insert(0, str(SYSTEM / "usr" / "lib" / "bugos" / "python"))
TMP = Path(tempfile.mkdtemp(prefix="bugos-console-test-"))
assert TMP.is_dir() and str(TMP) not in ("", "/")
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", HOME=str(TMP),
                  XDG_CONFIG_HOME=str(TMP / "config"), BUGOS_CONSOLE_LOG=str(TMP / "journal.log"),
                  BUGOS_SETTINGS_LOG=str(TMP / "settings.log"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
for name in ("LANGUAGE", "BUGOS_VB_SCHERMEN"):
    os.environ.pop(name, None)

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


try:
    import bugos_config as bi
    import bugos_console as bc
except ImportError as e:   # before Console mode existed
    check(False, f"bugos_console loads ({e})")
    shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(1)


class Real:
    """Run a block as on a real computer (not the preview), and put the preview back afterwards."""

    def __enter__(self):
        bi.VOORBEELD = False

    def __exit__(self, *_a):
        bi.VOORBEELD = True


def journal() -> str:
    try:
        return (TMP / "journal.log").read_text(encoding="utf-8")
    except OSError:
        return ""


# ================================================================================ kscreen-doctor -j fixture ===

# The keys of libkscreen 6.8.4's ConfigSerializer (as in test_settings_gaming): the owner's OLED (HDR and VRR), a 4K TV
# on HDMI that is off on the desktop (no current mode: its preferred mode counts; no 'hdr'/'wcg' keys: no HDR), an
# unplugged connector and a name that is not safe for the shell.
OLED = {"id": 1, "name": "DP-1", "type": 14, "connected": True, "enabled": True, "priority": 1, "pos": {"x": 0, "y": 0},
        "scale": 2, "rotation": 1, "currentModeId": "1", "preferredModes": ["1"], "size": {"width": 5120, "height": 2160},
        "modes": [{"id": "1", "name": "5120x2160@165", "refreshRate": 164.9, "size": {"width": 5120, "height": 2160}},
                  {"id": "2", "name": "5120x2160@120", "refreshRate": 120.0, "size": {"width": 5120, "height": 2160}},
                  {"id": "3", "name": "5120x2160@60", "refreshRate": 59.98, "size": {"width": 5120, "height": 2160}},
                  {"id": "4", "name": "2560x1080@60", "refreshRate": 60.0, "size": {"width": 2560, "height": 1080}}],
        "vrrPolicy": 2, "hdr": True, "sdr-brightness": 250, "wcg": True}
TV = {"id": 2, "name": "HDMI-A-1", "type": 6, "connected": True, "enabled": False, "priority": 0,
      "pos": {"x": 5120, "y": 0}, "scale": 1, "rotation": 1, "currentModeId": "", "preferredModes": ["12"],
      "modes": [{"id": "11", "name": "3840x2160@120", "refreshRate": 120.0, "size": {"width": 3840, "height": 2160}},
                {"id": "12", "name": "3840x2160@60", "refreshRate": 60.0, "size": {"width": 3840, "height": 2160}}],
      "vrrPolicy": 0}
UNPLUGGED = {"id": 3, "name": "DP-2", "connected": False, "enabled": False, "modes": []}
ODD = {"id": 4, "name": "DP-3;rm -rf ~", "connected": True, "enabled": True, "currentModeId": "1",
       "modes": [{"id": "1", "refreshRate": 60, "size": {"width": 1920, "height": 1080}}]}
KSCREEN = json.dumps({"outputs": [TV, OLED, UNPLUGGED, ODD]})

found = bc.read_displays(KSCREEN)
check([d.name for d in found] == ["DP-1", "HDMI-A-1"],
      "displays: the connected ones, the primary first; not the unplugged one, not a name unsafe for the shell")
oled, tv = found
check((oled.width, oled.height, round(oled.hz), oled.rates) == (5120, 2160, 165, [60, 120, 165]),
      f"displays: DP-1 is 5120x2160 at 165 Hz, with the rates it has at that size ({oled.rates})")
check(oled.mode_text == "5120 × 2160, 165 Hz", f"displays: shown as '5120 × 2160, 165 Hz' ({oled.mode_text})")
check(oled.vrr_on and oled.hdr_capable and oled.primary and oled.enabled,
      "displays: the OLED has VRR on (automatic) and can do HDR")
check((tv.width, tv.height, round(tv.hz)) == (3840, 2160, 60) and not tv.vrr_on and not tv.enabled,
      "displays: the TV, off on the desktop, is offered with its preferred mode (3840x2160@60), VRR never")
check(bc.read_displays("not json") == [] and bc.read_displays("") == [], "displays: odd output gives none, no crash")

# Console mode drives the display at its native size (the preferred mode, "recommended"), not at the desktop's mode:
# the owner's 21:9 OLED with the desktop set to 2560x1080 still gets 5120x2160 (the report: not 5120x2160 / 21:9).
OLED_LOW = {**OLED, "currentModeId": "4", "size": {"width": 2560, "height": 1080}}
low = bc.read_displays(json.dumps({"outputs": [OLED_LOW]}))[0]
check((low.width, low.height, round(low.hz), low.native, low.desktop, low.is_native)
      == (5120, 2160, 165, (5120, 2160), (2560, 1080), True),
      f"native: the desktop at 2560x1080 does not shrink Console mode: 5120x2160 at 165 Hz ({low.mode_text})")
check(low.sizes == [(5120, 2160), (2560, 1080)] and oled.sizes == low.sizes, f"native: every size, largest first "
                                                                             f"({low.sizes})")
small = bc.at_size(low, 2560, 1080)
check((small.width, small.height, round(small.hz), small.rates, small.is_native) == (2560, 1080, 60, [60], False),
      "native: another size has its own rates (2560x1080: 60 Hz)")
check((bc.at_size(low, 1234, 567).width, bc.at_size(low, 1234, 567).height) == (5120, 2160),
      "native: a size the display does not have falls back to native")
NO_PREF = {**OLED_LOW, "preferredModes": []}
check((bc.read_displays(json.dumps({"outputs": [NO_PREF]}))[0].width) == 2560,
      "native: without a preferred mode the current mode counts (KWin's own fallback)")
check(bc.parse_size("2560x1080") == (2560, 1080) and bc.parse_size("") is None and bc.parse_size("1x1") is None
      and bc.parse_size("2560x1080;id") is None, "resolution: '2560x1080' is read, anything else is native")
check(bc.with_resolution(low, (2560, 1080)).width == 2560 and bc.with_resolution(low, None).width == 5120
      and bc.with_resolution(None, (1, 1)) is None, "resolution: the chosen size, else native")
check(bc.pick_display(found, "HDMI-A-1") is tv and bc.pick_display(found, "DP-9") is oled
      and bc.pick_display([], "DP-1") is None,
      "displays: the saved choice when it is still there, else the primary one")

# ================================================================================= the environment file ===

values = bc.env_values(oled, False, [("us", "")])
check(values == {"OUTPUT_CONNECTOR": "DP-1", "SCREEN_WIDTH": "5120", "SCREEN_HEIGHT": "2160",
                 "CUSTOM_REFRESH_RATES": "60,120,165", "ADAPTIVE_SYNC": "1", "BUGOS_CONSOLE_RESOLUTION": "",
                 "ENABLE_GAMESCOPE_HDR": "0", "XKB_DEFAULT_LAYOUT": "us", "XKB_DEFAULT_VARIANT": ""},
      f"env file: upstream's names for DP-1 5120x2160@165 with VRR, HDR off ({values})")
check(bc.env_values(oled, True, [])["ENABLE_GAMESCOPE_HDR"] == "1", "env file: the HDR switch on gives 1")
chosen = bc.env_values(small, False, [])
check((chosen["SCREEN_WIDTH"], chosen["SCREEN_HEIGHT"], chosen["CUSTOM_REFRESH_RATES"], chosen["BUGOS_CONSOLE_RESOLUTION"])
      == ("2560", "1080", "60", "2560x1080"), "env file: a size chosen in Settings is written, and remembered as chosen")
check(bc.env_values(low, False, [])["SCREEN_WIDTH"] == "5120"
      and bc.env_values(low, False, [])["BUGOS_CONSOLE_RESOLUTION"] == "",
      "env file: native is remembered as native (empty), so another monitor later gets its own size")
check(bc.env_values(tv, True, [])["ENABLE_GAMESCOPE_HDR"] == "1",
      "env file: the HDR choice is kept on a display without HDR (gamescope stays SDR there by itself)")
check(bc.env_values(tv, False, []).get("ADAPTIVE_SYNC") == "",
      "env file: ADAPTIVE_SYNC is empty without VRR, never left out (upstream tests -n, so even 0 would turn it on)")
nl = bc.env_values(oled, False, [("nl", "")])
check(nl["XKB_DEFAULT_LAYOUT"] == "nl" and nl.get("XKB_DEFAULT_VARIANT") == "",
      "env file: the Dutch keyboard passes through as XKB_DEFAULT_LAYOUT=nl, with an empty variant")
two = bc.env_values(oled, False, [("us", "intl"), ("be", "")])
check(two["XKB_DEFAULT_LAYOUT"] == "us,be" and two["XKB_DEFAULT_VARIANT"] == "intl,",
      "env file: two keyboards as xkb lists (us,be with intl,)")
odd = bc.env_values(bc.Display("$(reboot)", 1, 1, 60), False, [("nl;id", ""), ("us", "x y")])
check("OUTPUT_CONNECTOR" not in odd and "XKB_DEFAULT_LAYOUT" not in odd,
      "env file: a connector or keyboard that is not safe to source as shell is left out")
check(bc.env_values(None, False, [("de", "")]) == {"ENABLE_GAMESCOPE_HDR": "0", "XKB_DEFAULT_LAYOUT": "de",
                                                   "XKB_DEFAULT_VARIANT": ""},
      "env file: without any display known, gamescope picks one itself")

ENV = TMP / "config" / "environment.d" / "10-gamescope-session.conf"
check(bc.env_file() == ENV, "env file: ~/.config/environment.d/10-gamescope-session.conf (Bazzite's name)")
with Real():
    check(bc.write_env(values) and bc.read_env() == values and not ENV.with_name(ENV.name + ".new").exists(),
          "env file: written atomically and read back the same")
text = ENV.read_text(encoding="utf-8")
check(text.startswith("#") and "OUTPUT_CONNECTOR=DP-1\n" in text and "ENABLE_GAMESCOPE_HDR=0\n" in text,
      "env file: a comment, then KEY=VALUE lines")
check(bc.saved_choice(ENV) == ("DP-1", False), "env file: the saved choice is read back (DP-1, HDR off)")

# gamescope-session-plus sources the file as shell (set -a; . file) and builds its options like this (upstream
# usr/share/gamescope-session-plus/gamescope-session-plus): check the file gives the gamescope options we mean.
UPSTREAM = r'''
set -a; . "$1"; set +a
ADAPTIVE_SYNC_OPTION=""; [ -n "$ADAPTIVE_SYNC" ] && ADAPTIVE_SYNC_OPTION="--adaptive-sync"
RESOLUTION=""; [ -n "$SCREEN_WIDTH" ] && [ -n "$SCREEN_HEIGHT" ] && RESOLUTION="-W $SCREEN_WIDTH -H $SCREEN_HEIGHT"
HDR=""; [ "$ENABLE_GAMESCOPE_HDR" == "1" ] && HDR="--hdr-enabled"
echo "$RESOLUTION $ADAPTIVE_SYNC_OPTION $HDR --prefer-output $OUTPUT_CONNECTOR xkb=$XKB_DEFAULT_LAYOUT"
'''


def gamescope_options(vals: dict) -> str:
    path = TMP / "upstream.conf"
    path.write_text(bc.env_text(vals), encoding="utf-8")
    r = subprocess.run(["bash", "-c", UPSTREAM, "bash", str(path)], capture_output=True, text=True, timeout=10,
                       check=False)
    return " ".join(r.stdout.split())


check(gamescope_options(values) == "-W 5120 -H 2160 --adaptive-sync --prefer-output DP-1 xkb=us",
      f"upstream: the file gives -W 5120 -H 2160 --adaptive-sync --prefer-output DP-1 ({gamescope_options(values)})")
check(gamescope_options(bc.env_values(low, False, [("us", "")]))
      == "-W 5120 -H 2160 --adaptive-sync --prefer-output DP-1 xkb=us",
      "upstream: with the desktop at 2560x1080, gamescope still gets -W 5120 -H 2160 (and no -w/-h: games and Steam "
      "follow the output size, so 21:9 stays 21:9)")
check(gamescope_options(bc.env_values(tv, False, [("nl", "")])) == "-W 3840 -H 2160 --prefer-output HDMI-A-1 xkb=nl",
      "upstream: the TV without VRR gets no --adaptive-sync, HDR off, and the Dutch keyboard")


def manager_then_file(vals: dict, inherited: dict) -> str:
    """systemd's environment.d generator only adds keys to the user manager at sign-in, and the session inherits
    them: a key the file no longer has keeps its old value. What gamescope gets after VRR was turned off later."""
    path = TMP / "upstream.conf"
    path.write_text(bc.env_text(vals), encoding="utf-8")
    script = 'set -a; . "$1"; set +a; [ -n "$ADAPTIVE_SYNC" ] && echo adaptive; echo "variant=$XKB_DEFAULT_VARIANT"'
    r = subprocess.run(["bash", "-c", script, "bash", str(path)], capture_output=True, text=True, timeout=10,
                       check=False, env={**os.environ, **inherited})
    return " ".join(r.stdout.split())


check(manager_then_file(bc.env_values(tv, False, [("us", "")]), {"ADAPTIVE_SYNC": "1", "XKB_DEFAULT_VARIANT": "intl"})
      == "variant=", "upstream: VRR turned off (and a variant removed) after sign-in still reaches gamescope: the file "
                     "clears what the user manager kept")
check("--hdr-enabled" in gamescope_options(bc.env_values(oled, True, [])), "upstream: HDR on gives --hdr-enabled")

# ============================================================================================= keyboard ===

check(bc.read_kxkbrc("[Layout]\nDisplayNames=,\nLayoutList=nl\nUse=true\nVariantList=\n") == [("nl", "")],
      "keyboard: kxkbrc with the Dutch layout")
check(bc.read_kxkbrc("[Layout]\nLayoutList=us,be\nUse=true\nVariantList=intl\n") == [("us", "intl"), ("be", "")],
      "keyboard: two layouts, a missing variant is empty")
check(bc.read_kxkbrc("[Layout]\nLayoutList=nl\nUse=false\n") == [] and bc.read_kxkbrc("") == [],
      "keyboard: Use=false (or no file) means the system keyboard")


def fake_localectl(*cmd, timeout=15):
    if cmd[0] == "localectl":
        return 0, "   System Locale: LANG=nl_NL.UTF-8\n       X11 Layout: nl\n        X11 Model: pc105\n", ""
    return 127, "", ""


with Real():
    (TMP / "config").mkdir(parents=True, exist_ok=True)
    (TMP / "config" / "kxkbrc").write_text("[Layout]\nLayoutList=de\nUse=true\n", encoding="utf-8")
    check(bc.keyboards(fake_localectl) == [("de", "")], "keyboard: kxkbrc wins over the system keyboard")
    (TMP / "config" / "kxkbrc").unlink()
    check(bc.keyboards(fake_localectl) == [("nl", "")], "keyboard: without kxkbrc, the system keyboard (localectl)")

# ======================================================================================= Steam, login ===

user_root, system_root, rpm = TMP / "flatpak-user", TMP / "flatpak-system", TMP / "usr-bin-steam"
with Real():
    check(bc.steam_kind([user_root, system_root], rpm) == "", "Steam: none installed")
    rpm.write_text("#!/bin/sh\n")
    check(bc.steam_kind([user_root, system_root], rpm) == "rpm", "Steam: the rpm (/usr/bin/steam)")
    (system_root / "app" / bc.STEAM_ID / "current").mkdir(parents=True)
    check(bc.steam_kind([user_root, system_root], rpm) == "flatpak", "Steam: Flathub (system wide) comes first")
    check(bc.read_login_screen("sddm\n") == "sddm" and bc.read_login_screen("plasma") == "plasma"
          and bc.read_login_screen("anders") == "other", "login screen: bugos-inlogscherm status read")
    check(bc.login_screen(lambda *c, timeout=15: (0, "plasma\n", "")) == "plasma",
          "login screen: from 'bugos-inlogscherm status'")
    unit = TMP / "display-manager.service"
    unit.symlink_to("/usr/lib/systemd/system/sddm.service")
    check(bc.login_screen(lambda *c, timeout=15: (127, "", ""), unit) == "sddm",
          "login screen: without bugos-inlogscherm, where display-manager.service points")

# ======================================================================================= the fake backend ===

CALLS = TMP / "backend-calls"
BACKEND = TMP / "libexec" / "bugos-console"
BACKEND.parent.mkdir()
BACKEND.write_text(f"""#!/bin/bash
echo "$*" >> {CALLS}
case "$1 $2" in
"status --json") cat {TMP}/status.json 2>/dev/null || echo '{{"autostart": false}}' ;;
"switch console") [ -f {TMP}/fail ] && {{ echo "Not available with this sign-in screen."; exit 3; }}
                  [ -f {TMP}/fail1 ] && {{ echo "graphical-session.target did not stop" >&2; exit 1; }}; exit 0 ;;
"autostart on"|"autostart off") [ -f {TMP}/fail ] && exit 126; [ -f {TMP}/fail1 ] && exit 1; exit 0 ;;
*) echo "unknown: $*" >&2; exit 2 ;;
esac
""", encoding="utf-8")
BACKEND.chmod(0o755)
LOGIN = TMP / "bin" / "bugos-login"
LOGIN.parent.mkdir()
LOGIN.write_text(f"#!/bin/sh\ncat {TMP}/login-status 2>/dev/null || echo uit\n", encoding="utf-8")
LOGIN.chmod(0o755)


def calls() -> list[str]:
    try:
        return CALLS.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


SCREENS = [KSCREEN]   # what 'kscreen-doctor -j' says now


def fake_run(*cmd, timeout=15):
    """The computer: the fake backend and bugos-login for real (subprocess), the rest from fixtures."""
    if cmd[0] == bc.BACKEND:
        return bc._run(*cmd, timeout=timeout)
    if cmd[0] == "bugos-login":
        return bc._run(str(LOGIN), *cmd[1:], timeout=timeout)
    if cmd[:2] == ("kscreen-doctor", "-j"):
        return 0, SCREENS[0], ""
    if cmd[:2] == ("bugos-inlogscherm", "status"):
        return 0, (TMP / "login-screen").read_text() if (TMP / "login-screen").exists() else "sddm\n", ""
    if cmd[0] == "localectl":
        return fake_localectl(*cmd)
    return 127, "", ""


bc.BACKEND = str(BACKEND)
bc.RUN = fake_run
_real_flatpak_roots = bc.flatpak_roots
bc.flatpak_roots = lambda: [user_root, system_root]
ENV.unlink()

with Real():
    bc.BACKEND = str(TMP / "missing")
    check(bc.availability()[0] == bc.NO_BACKEND, "available: not without /usr/libexec/bugos-console")
    bc.BACKEND = str(BACKEND)
    bc.flatpak_roots = lambda: [user_root]
    bc.RPM_STEAM = TMP / "no-steam"
    check(bc.availability()[0] == bc.NO_STEAM, "available: not without Steam (Flathub or rpm)")
    bc.flatpak_roots = lambda: [user_root, system_root]
    (TMP / "login-screen").write_text("plasma\n")
    check(bc.availability()[0] == bc.LOGIN_SCREEN, "available: not with the Plasma Login fallback")
    (TMP / "login-screen").write_text("sddm\n")
    check(bc.availability() == ("", "flatpak", "sddm"), "available: Steam from Flathub and SDDM")

    state = bc.read_state()
    check(state.available and [d.name for d in state.displays] == ["DP-1", "HDMI-A-1"]
          and state.display.name == "DP-1" and not state.hdr_on and not state.autostart and not state.passwordless,
          "state: the displays, DP-1 chosen, HDR off and Start in Console mode off by default")
    check(calls() == ["status --json"], f"backend: reading the state only asks 'status --json' ({calls()})")
    (TMP / "status.json").write_text('{"autostart": true, "active": false}')
    (TMP / "login-status").write_text("aan\n")
    state = bc.read_state()
    check(state.autostart and state.passwordless, "state: autostart from status --json, passwordless from bugos-login")
    (TMP / "status.json").write_text('{"available": false, "reason": "gamescope-session-plus missing"}')
    check(bc.read_state().reason == bc.UNSUPPORTED, "state: the backend can say Console mode is not available here")
    for word, reason in (("no-steam", bc.NO_STEAM), ("login-screen", bc.LOGIN_SCREEN),
                         ("no-gamescope", bc.NO_BACKEND)):
        (TMP / "status.json").write_text(json.dumps({"available": False, "reason": word}))
        check(bc.read_state().reason == reason,
              f"state: the backend's reason '{word}' gives the page's own hidden state ({reason})")
    (TMP / "status.json").write_text("not json")
    check(bc.read_state().available and not bc.read_state().autostart, "state: odd status output, no crash")
    (TMP / "status.json").unlink()

    CALLS.unlink()
    ok, err = bc.switch()
    check(ok and calls() == ["switch console"], f"switch: exactly 'bugos-console switch console' ({calls()})")
    check(bc.read_env().get("OUTPUT_CONNECTOR") == "DP-1" and bc.read_env().get("XKB_DEFAULT_LAYOUT") == "nl",
          "switch: the env file is written first (DP-1, the keyboard)")
    check("switch to Console mode requested" in journal(), "switch: a journal line (tag bugos-console)")
    (TMP / "fail").write_text("")
    ok, err = bc.switch()
    check(not ok and err == "Not available with this sign-in screen." and "switch console failed (3)" in journal(),
          "switch: exit 3 returns the backend's one line (stdout), and a journal line")
    (TMP / "fail").unlink()
    (TMP / "fail1").write_text("")
    ok, err = bc.switch()
    check(not ok and err == "" and "did not stop" in journal() and "switch console failed (1)" in journal(),
          "switch: another failure shows no backend text, its stderr goes to the journal")
    (TMP / "fail1").unlink()
    (TMP / "fail").write_text("")
    check(bc.set_autostart(True) is None, "autostart: a cancelled password prompt (exit 126) is the user's answer, "
                                          "not a failure")
    (TMP / "fail").unlink()
    (TMP / "fail1").write_text("")
    check(bc.set_autostart(True) is False, "autostart: another exit code is a failure")
    (TMP / "fail1").unlink()
    CALLS.unlink()
    check(bc.set_autostart(True) and bc.set_autostart(False) and calls() == ["autostart on", "autostart off"],
          f"autostart: 'autostart on' and 'autostart off' ({calls()})")
    bc.write_env(bc.env_values(oled, True, []))
    check(bc.prepare(display_name="HDMI-A-1") and bc.read_env().get("OUTPUT_CONNECTOR") == "HDMI-A-1"
          and bc.read_env().get("SCREEN_WIDTH") == "3840" and bc.read_env().get("ADAPTIVE_SYNC") == "",
          "prepare: another display is written with its own mode and VRR (off: empty)")

    def slow_kscreen(*cmd, timeout=15):
        if cmd[:2] == ("kscreen-doctor", "-j"):
            return 124, "", "timed out"
        return fake_run(*cmd, timeout=timeout)

    before = bc.read_env()
    check(bc.prepare(run=slow_kscreen) and bc.saved_choice() == ("HDMI-A-1", True)
          and all(bc.read_env().get(k) == before.get(k) for k in bc.DISPLAY_KEYS)
          and "displays unknown; keeping the saved display HDMI-A-1" in journal(),
          "prepare: kscreen-doctor timing out keeps the saved display, its mode and VRR (and says so in the journal)")
    check(bc.prepare(hdr_on=False, run=slow_kscreen) and bc.saved_choice() == ("HDMI-A-1", False),
          "prepare: the HDR switch still saves while the displays cannot be read")
    bc.prepare(hdr_on=True)
    check(bc.prepare(display_name="DP-1") and bc.saved_choice() == ("DP-1", True),
          "prepare: back to DP-1, the saved HDR choice (on) comes back")
    check(bc.prepare(hdr_on=False) and bc.saved_choice() == ("DP-1", False), "prepare: HDR off is saved")

    # Native size by default, whatever the desktop runs at; a size chosen in Settings sticks to its display.
    SCREENS[0] = json.dumps({"outputs": [TV, OLED_LOW]})
    bc.write_env({**bc.read_env(), "SCREEN_WIDTH": "2560", "SCREEN_HEIGHT": "1080"})   # an older BugOS's file
    check(bc.prepare() and (bc.read_env().get("SCREEN_WIDTH"), bc.read_env().get("SCREEN_HEIGHT")) == ("5120", "2160")
          and bc.read_env().get("BUGOS_CONSOLE_RESOLUTION") == "",
          "prepare: a file from the desktop's 2560x1080 mode becomes native 5120x2160 at the next prepare")
    check("display DP-1: 5120x2160 (native; native 5120x2160, desktop 2560x1080)" in journal(),
          "prepare: the size, native and the desktop's mode go to the journal")
    check(bc.prepare(resolution=(2560, 1080)) and bc.read_env().get("SCREEN_WIDTH") == "2560"
          and bc.read_env().get("BUGOS_CONSOLE_RESOLUTION") == "2560x1080" and bc.saved_resolution() == (2560, 1080),
          "prepare: a size chosen in Settings is written")
    check(bc.prepare() and bc.read_env().get("SCREEN_WIDTH") == "2560" and bc.read_state().display.width == 2560,
          "prepare: the chosen size is kept on the next prepare and shown on the page")
    check(bc.prepare(run=slow_kscreen) and bc.read_env().get("BUGOS_CONSOLE_RESOLUTION") == "2560x1080",
          "prepare: kscreen-doctor timing out keeps the chosen size too")
    check(bc.prepare(display_name="HDMI-A-1") and bc.read_env().get("SCREEN_WIDTH") == "3840"
          and bc.read_env().get("BUGOS_CONSOLE_RESOLUTION") == "",
          "prepare: another display starts at its own native size")
    bc.prepare(display_name="DP-1", resolution=(2560, 1080))
    SCREENS[0] = json.dumps({"outputs": [{**OLED_LOW, "modes": OLED["modes"][:3]}]})
    check(bc.prepare() and bc.read_env().get("SCREEN_WIDTH") == "5120"
          and "has no 2560x1080 mode any more; using its native size" in journal(),
          "prepare: a chosen size the display no longer has falls back to native (with a journal line)")
    SCREENS[0] = json.dumps({"outputs": [TV, OLED_LOW]})
    check(bc.prepare(resolution="") and bc.read_env().get("BUGOS_CONSOLE_RESOLUTION") == ""
          and bc.read_env().get("SCREEN_WIDTH") == "5120", "prepare: back to native")
    SCREENS[0] = KSCREEN

check({c.split()[0] + " " + c.split()[1] for c in calls()} <= {"switch console", "status --json", "autostart on",
                                                                 "autostart off"},
      "backend: only the three agreed commands were used")

# ============================================================================ the real backend's contract ===
# The page and the backend agree on the reason words of 'status --json' and on exit 3 (one line on stdout, nothing on
# stderr, also when LANGUAGE is unset as on a fresh sign-in).

REAL_BACKEND = SYSTEM / "usr" / "libexec" / "bugos-console"
real_bin = TMP / "real-bin"
real_bin.mkdir()
(real_bin / "logger").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
(real_bin / "logger").chmod(0o755)
(real_bin / "inlogscherm").write_text("#!/bin/sh\necho sddm\n", encoding="utf-8")
(real_bin / "inlogscherm").chmod(0o755)
(TMP / "real-run").mkdir(mode=0o700)
real_env = {k: v for k, v in os.environ.items() if k not in ("LANGUAGE", "LC_ALL", "LC_MESSAGES")}
real_env.update(LANG="en_US.UTF-8", PATH=f"{real_bin}:{os.environ.get('PATH', '/usr/bin:/bin')}",
                BUGOS_LIB=str(SYSTEM / "usr" / "share" / "bugos" / "lib.sh"), BUGOS_GAMESCOPE=str(TMP / "no-gamescope"),
                BUGOS_INLOGSCHERM=str(real_bin / "inlogscherm"), BUGOS_FLATPAK_SYSTEM_DIR=str(TMP / "no-flatpak"),
                BUGOS_STEAM_RPM=str(TMP / "no-steam"), BUGOS_SYS=str(TMP / "no-sys"),
                BUGOS_SDDM_CONF_DIR=str(TMP / "no-sddm"), XDG_RUNTIME_DIR=str(TMP / "real-run"),
                XDG_DATA_HOME=str(TMP / "real-data"), XDG_STATE_HOME=str(TMP / "real-state"),
                BUGOS_CONSOLE_LOG=str(TMP / "real-journal.log"))


def real_backend(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(REAL_BACKEND), *args], capture_output=True, text=True, env=real_env,
                          timeout=30, check=False)


source = REAL_BACKEND.read_text(encoding="utf-8")


def sc_reason_no_backend() -> str:
    import bugos_settings_console as sc_
    return sc_.reason_text(bc.NO_BACKEND)



words = set(source.split("unavailable_reason() {", 1)[1].split("\n}", 1)[0].split("echo ")[1:])
words = {w.split()[0] for w in words}
check(words == set(bc.BACKEND_REASONS), f"contract: every reason word of the backend has a hidden state ({sorted(words)})")
if shutil.which("jq"):
    r = real_backend("status", "--json")
    status = bc.read_status(r.stdout)
    check(r.returncode == 0 and status.get("available") is False and status.get("reason") == "no-gamescope"
          and isinstance(status.get("autostart"), bool),
          f"contract: the real 'status --json' gives available, reason and autostart ({r.stdout.strip()[:120]})")
else:
    print("SKIP  contract: jq is not installed, 'status --json' not run")
r = real_backend("switch", "console")
check(r.returncode == bc.UNAVAILABLE_EXIT
      and r.stdout.strip() == "Console mode isn't available in this version of BugOS." and not r.stderr,
      f"contract: the real 'switch console' exits 3 with one line on stdout, nothing on stderr "
      f"(exit {r.returncode}, stderr {r.stderr.strip()[:120]!r})")
real_env["LANG"] = "nl_NL.UTF-8"
r = real_backend("switch", "console")
check(r.returncode == 3 and r.stdout.strip() == "Consolemodus is niet beschikbaar in deze versie van BugOS."
      and not r.stderr,
      "contract: the reason follows the language (LANG=nl_NL, LANGUAGE unset): 'Consolemodus', one word")
real_env["LANG"] = "en_US.UTF-8"
with Real():
    def real_run(*cmd, timeout=15):
        if cmd[0] != bc.BACKEND:
            return fake_run(*cmd, timeout=timeout)
        r = real_backend(*cmd[1:])
        return r.returncode, r.stdout, r.stderr

    bc.BACKEND, bc.RUN = str(REAL_BACKEND), real_run
    ok, why = bc.switch()
    check(not ok and why == sc_reason_no_backend(), f"contract: switch() passes the real reason on, in the page's own "
                                                       f"words ({why!r})")
    bc.BACKEND, bc.RUN = str(BACKEND), fake_run
    ENV.unlink(missing_ok=True)

# ================================================================================================ the page ===

from PySide6.QtCore import QThreadPool  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QDialog  # noqa: E402

import bugos_ui  # noqa: E402

loader = importlib.machinery.SourceFileLoader("instellingen", str(SYSTEM / "usr/bin/bugos-settings"))
mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("instellingen", loader))
sys.modules["instellingen"] = mod
loader.exec_module(mod)
app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
import bugos_settings_console as sc  # noqa: E402
import bugos_shell  # noqa: E402


def settle() -> None:
    for _ in range(8):
        QThreadPool.globalInstance().waitForDone(10000)
        app.processEvents()


ASKED: list[str] = []
ANSWER = [QDialog.DialogCode.Rejected]


def fake_exec(dialog) -> int:
    ASKED.append(dialog.windowTitle())
    return ANSWER[0]


bugos_shell.VraagDialoog.exec = fake_exec

window = mod.Instellingen("start")
check(window.nav.delen("apps") == ["mijnapps", "programmas", "windows-apps", "spelen", "console-mode", "captures",
                                    "graphics-card"],
      f"sidebar: Console mode is a sub-page of Apps and gaming, right after Gaming ({window.nav.delen('apps')})")
window.ga_naar("console-mode")
settle()
page = window.paginas["console-mode"]
check(window.huidige() == "console-mode" and page.naam() == "Console mode", "page: 'bugos-settings console-mode'")
check(getattr(page, "sub", None) is not None and page.sub.text() == "Play on a TV, with a controller.",
      "page: a one-line description under the title, like the other Apps and gaming pages (and in search)")
state = page.state
check(state is not None and "RX 9070 XT" in state.card and state.vendor == "amd",
      f"sample mode: the owner's Radeon RX 9070 XT ({state.card if state else None})")
check(page.display_row.uitleg.text() == "DP-1" and page.display_choices is None,
      f"sample mode: DP-1, no choice with one display ({page.display_row.uitleg.text()})")
check(page.resolution_row.isVisibleTo(page) and page.resolution_row.titel.text() == "Resolution"
      and page.resolution_row.uitleg.text() == "5120 × 2160 (recommended)",
      f"sample mode: Resolution 5120 × 2160 (recommended), the native size ({page.resolution_row.uitleg.text()})")
dialog = page.resolution_dialog()
check(dialog is not None and [dialog.lijst.item(i).text() for i in range(dialog.lijst.count())]
      == ["5120 × 2160 (recommended)", "3840 × 2160"] and dialog.lijst.currentItem().text().startswith("5120"),
      "sample mode: the resolution list, native first and marked, the current one selected")
dialog.deleteLater()
check(page.card.isVisibleTo(page) and page.status_card.isHidden() and page.nvidia_row.isHidden(),
      "page: the rows, no status line, no Nvidia line on AMD")
check(not page.hdr_switch.isChecked() and page.hdr_row.isVisibleTo(page),
      "page: HDR is offered for the HDR display, and off by default")
check(not page.autostart_switch.isChecked(), "page: Start in Console mode is off by default")
chips = [c.text() for c in page.findChildren(bugos_ui.Chip)]
check(chips == ["Beta"] and page.beta_label is not None and page.beta_label.text() == "Beta",
      f"page: one Beta badge, next to the page title (BETA_PAGES), not one per row ({chips})")
check(page.switch_button.text() == "Switch now" and page.console_row.uitleg.text()
      == "Steam full screen, for controllers and TVs", "page: 'Console mode · Steam full screen, for controllers "
      "and TVs' with Switch now")
check(page.autostart_row.uitleg.text() == "For a PC connected to a TV", "page: 'For a PC connected to a TV'")
check(all(r.isHidden() for r in page.limit_rows), "Details: closed at first")
page.toggle_details()
check([r.titel.text() for r in page.limit_rows if r.isVisibleTo(page)]
      == ["One display only", "No BugOS taskbar, notifications or desktop apps", "Only games in your Steam library",
          "Return with Steam > Power > Switch to Desktop"], "Details: what doesn't work, one line each")
page.toggle_details()

bi._VB["console_steam"] = ""
page.ververs()
settle()
check(page.card.isHidden() and page.status_row.titel.text() == "Install Steam to use Console mode."
      and page.store_button.isVisibleTo(page), "no Steam: one line 'Install Steam to use Console mode.' with Store")
# A window opened without Steam: Console mode is not in the sidebar, in search or on Gaming and coding, and its key
# opens Gaming and coding (owner decision, 2026-12-16).
plain = mod.Instellingen("start")
settle()
check("console-mode" not in plain.paginas and "console-mode" not in plain.nav.delen("apps")
      and plain.nav.delen("apps") == ["mijnapps", "programmas", "windows-apps", "spelen", "captures", "graphics-card"],
      f"no Steam: no Console mode sub-page under Apps and gaming ({plain.nav.delen('apps')})")
check(not [c for c in plain.search_candidates() if c.page == "console-mode"],
      "no Steam: search finds neither the page nor its settings")
plain.ga_naar("console-mode")
settle()
check(plain.huidige() == "spelen", f"no Steam: 'console-mode' opens Gaming and coding ({plain.huidige()})")
check(not plain.paginas["spelen"].console_row.isVisibleTo(plain.paginas["spelen"]),
      "no Steam: no Console mode row on Gaming and coding")
plain.close()
plain.deleteLater()
settle()
bi._VB.pop("console_steam")
check("console-mode" in window.paginas and window.paginas["spelen"].console_row is not None,
      "with Steam: the Console mode sub-page is there")
bi._VB["console_login"] = "plasma"
page.ververs()
settle()
check(page.card.isHidden() and page.status_row.titel.text() == "Not available with this sign-in screen."
      and page.store_button.isHidden(), "Plasma Login fallback: 'Not available with this sign-in screen.'")
bi._VB.pop("console_login")
bi._VB["gpu_vendor"] = "nvidia"
page.ververs()
settle()
check(page.card.isVisibleTo(page) and page.nvidia_row.isVisibleTo(page)
      and page.nvidia_row.titel.text() == "May stutter on Nvidia",
      "Nvidia: shown (not hidden) with the line 'May stutter on Nvidia'")
bi._VB.pop("gpu_vendor")
os.environ["BUGOS_VB_SCHERMEN"] = "2"
page.ververs()
settle()
check(page.display_choices is not None and list(page.display_choices.knoppen) == ["DP-1", "HDMI-A-1"]
      and page.display_row.uitleg.text() == "" and page.resolution_row.uitleg.text() == "5120 × 2160 (recommended)",
      "two displays: a choice between DP-1 and HDMI-A-1, the primary one chosen")
os.environ.pop("BUGOS_VB_SCHERMEN")

# Add my other games to Steam (bugos_steam_shortcuts; its own tests: tools/test_steam_shortcuts.py).
row = page.shortcuts_row
check(row.isVisibleTo(page) and row.titel.text() == "Add my other games to Steam" and not page.shortcuts_switch.isChecked()
      and row.uitleg.text() == "Heroic, Lutris, Flatpak and Windows games in your Steam library",
      "games in Steam: off by default, one line on what it adds")
page.shortcuts_switch.click()
settle()
check(page.shortcuts_switch.isChecked() and row.uitleg.text() == "7 games in Steam" and page.shortcuts_switch.isEnabled(),
      f"games in Steam: on, with the count ({row.uitleg.text()!r})")
bi._VB["steam_shortcuts"].update(pending=True, count=1)
page.ververs()
settle()
check(row.uitleg.text() == "1 game · added when Steam closes", f"games in Steam: waits while Steam runs ({row.uitleg.text()!r})")
bi._VB["steam_shortcuts"].update(pending=False)      # Steam closes while the page is open
page.shortcuts_timer.setInterval(50)
page.shortcuts_timer.start()
QTest.qWait(200)
settle()
check(row.uitleg.text() == "1 game in Steam", f"games in Steam: Steam closed, and the open page says so ({row.uitleg.text()!r})")
bi._VB["steam_shortcuts"].update(on=False, pending=True, count=2)
page.ververs()
settle()
check(row.uitleg.text() == "2 games · removed when Steam closes" and not page.shortcuts_switch.isChecked(),
      f"games in Steam: turned off while Steam runs ({row.uitleg.text()!r})")
bi._VB["steam_shortcuts"].update(on=False, pending=False, count=0)
page.ververs()
settle()
check(row.uitleg.text() == "Heroic, Lutris, Flatpak and Windows games in your Steam library" and not page.shortcuts_timer.isActive(),
      f"games in Steam: off, and nothing to wait for ({row.uitleg.text()!r})")
bi._VB["steam_shortcuts"].update(on=True, pending=False, count=1)
page.ververs()
settle()
bi._VB["steam_shortcuts_fail"] = True
page.shortcuts_switch.click()
settle()
check(page.shortcuts_switch.isChecked() and not page.melding.isHidden()
      and page.melding.tekst.text() == "Couldn't remove your games from Steam.",
      "games in Steam: a failed change is one short message, and the switch shows what is true")
bi._VB.pop("steam_shortcuts_fail")
bi._VB["steam_shortcuts"].update(steam=False)
page.ververs()
settle()
check(row.isHidden() and "Console mode > Add my other games to Steam hidden: Steam has no signed-in account"
      in (TMP / "settings.log").read_text(encoding="utf-8"), "games in Steam: no Steam account: no row, why logged")
bi._VB.pop("steam_shortcuts")
page.ververs()
settle()

# The confirm dialog.
d = sc.switch_dialog(None)
check(d.windowTitle() == "Switch to Console mode?" and d.uitleg.text() == "Open apps will close. Other displays turn off."
      and d.ja.text() == "Switch" and d.nee.text() == "Cancel" and d.standaard == "Cancel",
      "dialog: 'Switch to Console mode?', one line, Switch / Cancel, Enter is Cancel")
d.deleteLater()

# ------------------------------------------------------------------------------- the page, for real ---
bi.VOORBEELD = False
(TMP / "login-status").write_text("uit\n")
ENV.unlink(missing_ok=True)
CALLS.unlink(missing_ok=True)
page.ververs()
settle()
check(page.state.available and page.display_choices is not None and calls() == ["status --json"],
      "real: the page reads the fake computer (two displays, status --json)")
ASKED.clear()
ANSWER[0] = QDialog.DialogCode.Rejected
page.switch_button.click()
settle()
check(ASKED == ["Switch to Console mode?"] and "switch console" not in calls() and not ENV.exists(),
      "real: Cancel in the dialog switches nothing and writes nothing")
ANSWER[0] = QDialog.DialogCode.Accepted
page.switch_button.click()
settle()
check(calls()[-1] == "switch console" and bc.read_env().get("OUTPUT_CONNECTOR") == "DP-1",
      f"real: Switch writes the file and runs 'switch console' ({calls()[-1:]})")
check(page.busy and not page.switch_button.isEnabled() and not page.melding.isHidden()
      and page.melding.tekst.text() == "Switching to Console mode…",
      "real: the page is busy while this session ends ('Switching to Console mode…')")


def wait_until(condition, seconds: float) -> bool:
    import time as _t
    end = _t.monotonic() + seconds
    while _t.monotonic() < end:
        app.processEvents()
        QThreadPool.globalInstance().waitForDone(50)
        if condition():
            return True
        _t.sleep(0.05)
    return condition()


# The switch was queued (exit 0) but does not happen: an app stopped KDE's sign-out, or the one-shot could not be
# written. The backend shows a notification; the page must come back instead of staying on 'Switching…' for good.
page.switch_timer.stop()
page.SWITCH_POLL_MS, page.SWITCH_SETTLE_S, page.SWITCH_GIVE_UP_S = 100, 0.3, 60.0
(TMP / "status.json").write_text('{"autostart": false, "switching": true}')
page.set_busy(False)
page.switch_button.click()
settle()
check(not wait_until(lambda: not page.busy, 1.5) and page.busy,
      "real: while the backend says the switch is under way ('switching' in status --json), the page waits")
(TMP / "status.json").write_text('{"autostart": false, "switching": false}')
check(wait_until(lambda: not page.busy, 5) and page.switch_button.isEnabled() and page.melding.isHidden()
      and not page.switch_timer.isActive(),
      "real: the switch stopped (an app stopped the sign-out): the page is usable again and 'Switching…' is gone")
page.SWITCH_GIVE_UP_S = 0.5
(TMP / "status.json").write_text("not json")
page.switch_button.click()
settle()
check(wait_until(lambda: not page.busy, 5) and page.melding.isHidden(),
      "real: when the backend cannot say, the page comes back after the backend's own time at the latest")
(TMP / "status.json").unlink()
page.SWITCH_POLL_MS, page.SWITCH_SETTLE_S, page.SWITCH_GIVE_UP_S = (sc.ConsoleModePage.SWITCH_POLL_MS,
                                                                    sc.ConsoleModePage.SWITCH_SETTLE_S,
                                                                    sc.ConsoleModePage.SWITCH_GIVE_UP_S)
(TMP / "fail").write_text("")
page.switch_button.click()
settle()
check(not page.busy and not page.melding.isHidden() and "Couldn't switch" in page.melding.tekst.text()
      and "Not available with this sign-in screen." in page.melding.tekst.text(),
      "real: a failed switch says so in one line, with the backend's reason (exit 3)")
(TMP / "fail").unlink()

page.hdr_switch.click()
settle()
check(bc.read_env().get("ENABLE_GAMESCOPE_HDR") == "1" and page.hdr_switch.isChecked(),
      "real: the HDR switch writes ENABLE_GAMESCOPE_HDR=1")
page.display_choices.knoppen["HDMI-A-1"].click()
settle()
check(bc.read_env().get("OUTPUT_CONNECTOR") == "HDMI-A-1" and page.state.display.name == "HDMI-A-1"
      and page.hdr_row.isVisibleTo(page), "real: choosing HDMI-A-1 writes it; HDR stays shown while it is on")
page.display_choices.knoppen["DP-1"].click()
settle()
page.set_resolution((2560, 1080))
settle()
check(bc.read_env().get("SCREEN_WIDTH") == "2560" and bc.read_env().get("BUGOS_CONSOLE_RESOLUTION") == "2560x1080"
      and page.resolution_row.uitleg.text() == "2560 × 1080" and not page.busy,
      f"real: choosing 2560 × 1080 writes it and shows it ({page.resolution_row.uitleg.text()})")
page.set_resolution((5120, 2160))
settle()
check(bc.read_env().get("SCREEN_WIDTH") == "5120" and bc.read_env().get("BUGOS_CONSOLE_RESOLUTION") == ""
      and page.resolution_row.uitleg.text() == "5120 × 2160 (recommended)",
      "real: choosing the recommended size saves it as native")

ASKED.clear()
ANSWER[0] = QDialog.DialogCode.Rejected
CALLS.unlink()
page.autostart_switch.click()
settle()
check(ASKED == ["Start in Console mode?"] and not page.autostart_switch.isChecked() and "autostart on" not in calls(),
      "real: Start in Console mode asks first when you sign in with a password; Cancel leaves it off")
ANSWER[0] = QDialog.DialogCode.Accepted
(TMP / "status.json").write_text('{"autostart": true}')
page.autostart_switch.click()
settle()
check("autostart on" in calls() and page.autostart_switch.isChecked(), "real: confirmed, it runs 'autostart on'")
(TMP / "status.json").write_text('{"autostart": false}')
page.melding.hide()
page.autostart_switch.click()
settle()
(TMP / "fail").write_text("")   # the fake backend exits 126: the password prompt was cancelled
page.autostart_switch.click()
settle()
(TMP / "fail").unlink()
check(page.autostart_switch.isChecked() is False and page.melding.isHidden() and not page.busy,
      "real: Cancel in the password prompt turns the switch back without an error")
(TMP / "fail1").write_text("")
page.autostart_switch.click()
settle()
(TMP / "fail1").unlink()
check(not page.autostart_switch.isChecked() and "Couldn't save the setting." in page.melding.tekst.text(),
      "real: a real failure says 'Couldn't save the setting.'")
page.melding.hide()
(TMP / "status.json").write_text('{"autostart": true}')
page.autostart_switch.click()
settle()
ASKED.clear()
(TMP / "status.json").write_text('{"autostart": false}')
page.autostart_switch.click()
settle()
check("autostart off" in calls() and not ASKED and not page.autostart_switch.isChecked(),
      "real: turning it off runs 'autostart off' without a question")
(TMP / "login-status").write_text("aan\n")
(TMP / "status.json").write_text('{"autostart": true}')
page.ververs()
settle()
ASKED.clear()
(TMP / "status.json").write_text('{"autostart": false}')
page.autostart_switch.click()
settle()
(TMP / "status.json").write_text('{"autostart": true}')
page.autostart_switch.click()
settle()
check(not ASKED and [c for c in calls() if c.startswith("autostart")][-1] == "autostart on",
      "real: with passwordless sign-in already on, no extra question")
(TMP / "status.json").unlink()

# --------------------------------------------------------------------------- Gaming links to the page ---
bi.VOORBEELD = True
window.ga_naar("spelen")
settle()
gaming = window.paginas["spelen"]
check(gaming.console_row.titel.text() == "Console mode", "Gaming and coding: a 'Console mode' row")
gaming.console_row.geklikt.emit()
settle()
check(window.huidige() == "console-mode", "Gaming and coding: the row opens the Console mode sub-page")
window.close()

# ------------------------------------------------------------------------------------ Start menu entry ---
DESKTOP = SYSTEM / "usr/share/applications/bugos-console-mode.desktop"
ini = configparser.ConfigParser(interpolation=None, strict=False)
ini.optionxform = str
ini.read(DESKTOP, encoding="utf-8")
e = dict(ini["Desktop Entry"]) if ini.has_section("Desktop Entry") else {}
check(e.get("Exec") == "bugos-settings --console-switch"
      and e.get("TryExec") == "/var/lib/flatpak/exports/bin/com.valvesoftware.Steam"
      and e.get("Categories") == "Game;" and e.get("Name") == "Console mode" and e.get("Name[nl]")
      and e.get("Icon") == "input-gaming",
      "Start menu: 'Console mode' (Categories=Game) runs bugos-settings --console-switch, only with Steam")

bi.VOORBEELD = False
CALLS.unlink(missing_ok=True)
ASKED.clear()
ANSWER[0] = QDialog.DialogCode.Rejected
check(sc.switch_entry(["bugos-settings"]) == 0 and ASKED == ["Switch to Console mode?"] and not calls(),
      "Start menu: the same dialog; Cancel does nothing")
ANSWER[0] = QDialog.DialogCode.Accepted
check(sc.switch_entry(["bugos-settings"]) == 0 and calls() == ["switch console"],
      "Start menu: Switch runs 'switch console'")
(TMP / "fail").write_text("")
ASKED.clear()
check(sc.switch_entry(["bugos-settings"]) == 1 and ASKED == ["Switch to Console mode?", "Console mode"],
      "Start menu: a failed switch is told in a dialog")
(TMP / "fail").unlink()
bc.flatpak_roots = lambda: [user_root]
ASKED.clear()
CALLS.unlink(missing_ok=True)
check(sc.switch_entry(["bugos-settings"]) == 0 and ASKED == ["Console mode"] and not calls(),
      "Start menu: without Steam the one line instead of the dialog, and no switch")
bc.flatpak_roots = lambda: [user_root, system_root]
bi.VOORBEELD = True

seen = []
mod.switch_entry = lambda argv: seen.append(argv) or 0
sys.argv = ["bugos-settings", "--console-switch"]
check(mod.main() == 0 and seen == [["bugos-settings", "--console-switch"]],
      "bugos-settings --console-switch: only the dialog, no Settings window")

bc.flatpak_roots = _real_flatpak_roots
shutil.rmtree(TMP, ignore_errors=True)
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
