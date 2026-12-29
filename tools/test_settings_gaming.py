#!/usr/bin/env python3
"""Tests for HDR and adaptive sync on Settings > Display, and 'HDR in games' and 'Ready for anti-cheat' on
Settings > Apps and gaming.

- bugos_display_hdr: reading 'kscreen-doctor -j' (the keys libkscreen 6.8.4 writes only for what a screen can do),
  building and checking the steps, and plain words when kscreen-doctor refuses (exit 9, or 'applying config failed!'
  with exit 0).
- bugos_hdr_games: the environment.d file (PROTON_ENABLE_WAYLAND=1 only, as GE-Proton's README says) and restarting
  Steam with the setting.
- bugos_game_settings: what game mode paused (in plain words), the render size for bugos-scope in environment.d,
  the launch options for Steam (native: bugos-scope; Flathub: the gamescope line for the screen) and the gamescope
  add-on of Steam's own runtime branch.
- bugos_anticheat: fake /sys and /proc trees, and real public signatures in tools/fixtures/anticheat: the two
  Authenticode signatures of the BugOS kernel (Fedora kernel-core 7.3.6-200.fc44: 'Fedora Secure Boot Signer' and
  Universal Blue's 'ublue kernel') and Universal Blue's kernel key from /etc/pki/akmods/certs.
- The two pages, offscreen with preview data.

Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_settings_gaming.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tools" / "fixtures" / "anticheat"
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))
TMP = Path(tempfile.mkdtemp(prefix="bugos-gaming-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", HOME=str(TMP), BUGOS_SYS=str(TMP / "sys"),
                  XDG_CONFIG_HOME=str(TMP / "config"), BUGOS_DISPLAY_LOG=str(TMP / "display.log"),
                  BUGOS_LETTERS=str(ROOT / "system_files" / "usr" / "share" / "fonts" / "bugos"))
os.environ.pop("BUGOS_VB_HDR", None)
os.environ.pop("BUGOS_VB_SCHERMEN", None)

import bugos_config as bi  # noqa: E402
import bugos_anticheat as ac  # noqa: E402
import bugos_display_hdr as hdr  # noqa: E402
import bugos_hdr_games as hg  # noqa: E402
import bugos_game_settings as gs  # noqa: E402

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


class Real:
    """Run a block as on a real computer (not the preview), and put the preview back afterwards."""

    def __enter__(self):
        bi.VOORBEELD = False

    def __exit__(self, *_a):
        bi.VOORBEELD = True


# ============================================================================== kscreen-doctor -j (HDR, VRR) ===

# The owner's PC: a 5120x2160 HDR OLED on DisplayPort (HDR, wide colour gamut and VRR), a TV on HDMI (HDR, no VRR),
# an old office monitor (none of it; no 'enabled' key: it cannot be turned off) and an unplugged connector. The keys
# are those of libkscreen's ConfigSerializer::serializeOutput.
OLED = {"id": 1, "name": "DP-1", "type": 14, "connected": True, "enabled": True, "priority": 1, "pos": {"x": 0, "y": 0},
        "scale": 2, "rotation": 1, "currentModeId": "1", "preferredModes": ["1"], "followPreferredMode": False,
        "clones": [], "replicationSource": 0, "size": {"width": 5120, "height": 2160},
        "sizeMM": {"width": 1190, "height": 500}, "icon": "", "overscan": 0, "rgbRange": 0,
        "modes": [{"id": "1", "name": "5120x2160@165", "refreshRate": 164.9, "size": {"width": 5120, "height": 2160}}],
        "vrrPolicy": 2, "hdr": True, "sdr-brightness": 250, "wcg": True, "iccProfilePath": "", "ddcCiAllowed": True,
        "maxBpc": 10, "edrPolicy": 0}
TV = {"id": 2, "name": "HDMI-A-1", "type": 6, "connected": True, "enabled": True, "priority": 2,
      "pos": {"x": 2560, "y": 0}, "scale": 1, "rotation": 1, "currentModeId": "5", "modes": [],
      "hdr": False, "sdr-brightness": 200, "wcg": False}
OFFICE = {"id": 3, "name": "DVI-I-1", "type": 4, "connected": True, "priority": 3, "pos": {"x": 4480, "y": 0},
          "scale": 1, "rotation": 1, "currentModeId": "9", "modes": []}
UNPLUGGED = {"id": 4, "name": "DP-2", "type": 14, "connected": False, "enabled": False, "vrrPolicy": 0,
             "hdr": False, "wcg": False}
HDR_ONLY = {"id": 5, "name": "DP-3", "connected": True, "enabled": True, "hdr": False, "sdr-brightness": 200}
JSON = json.dumps({"outputs": [OLED, TV, OFFICE, UNPLUGGED, HDR_ONLY], "screen": {"id": 0}, "tabletModeAvailable": False,
                   "tabletModeEngaged": False})

screens = hdr.read_screens(JSON)
check(sorted(screens) == ["DP-1", "DP-3", "DVI-I-1", "HDMI-A-1"], "kscreen -j: the connected screens, not the unplugged one")
o = screens["DP-1"]
check(o.hdr_capable and o.hdr_on and o.sdr_nits == 250 and o.vrr_capable and o.vrr == "automatic",
      "kscreen -j: the OLED can do HDR (on, 250 nits) and VRR (automatic)")
check(screens["HDMI-A-1"].hdr_capable and not screens["HDMI-A-1"].hdr_on and not screens["HDMI-A-1"].vrr_capable,
      "kscreen -j: the TV can do HDR (off) but has no VRR (no vrrPolicy key)")
check(not screens["DVI-I-1"].hdr_capable and not screens["DVI-I-1"].vrr_capable and screens["DVI-I-1"].enabled,
      "kscreen -j: a monitor without the keys can do neither, and without 'enabled' it is on")
check(not screens["DP-3"].hdr_capable, "kscreen -j: HDR without wide colour gamut is not offered (as KDE's own settings)")
check([hdr.read_screens(json.dumps({"outputs": [dict(OLED, vrrPolicy=n)]}))["DP-1"].vrr for n in (0, 1, 2)]
      == ["never", "always", "automatic"], "kscreen -j: vrrPolicy 0/1/2 is never/always/automatic (KScreen::Output::VrrPolicy)")
check(hdr.read_screens("not json") == {} and hdr.read_screens("") == {} and hdr.read_screens('{"outputs": 3}') == {},
      "kscreen -j: odd output gives no screens, no crash")
check(hdr.hdr_screen_present(screens) and not hdr.hdr_screen_present({"DVI-I-1": screens["DVI-I-1"]})
      and not hdr.hdr_screen_present(None), "an HDR screen is present (the OLED), not with only the office monitor")

check((hdr.nits_to_percent(80), hdr.nits_to_percent(480), hdr.nits_to_percent(200), hdr.nits_to_percent(1000),
       hdr.nits_to_percent(None)) == (0, 100, 30, 100, 30),
      "SDR brightness: 80..480 nits is 0..100 % (Windows' scale), KWin's default 200 nits is 30 %")
check(all(hdr.nits_to_percent(hdr.percent_to_nits(p)) == p for p in range(101)) and hdr.percent_to_nits(130) == 480,
      "SDR brightness: percent -> nits -> percent is the same, and it never goes past 480 nits")

check(hdr.hdr_step("DP-1", True) == "output.DP-1.hdrAndWcg.enable"
      and hdr.hdr_step("DP-1", False) == "output.DP-1.hdrAndWcg.disable",
      "steps: HDR on and off together with wide colour gamut, as KDE's display settings (kscreen-doctor hdrAndWcg)")
half = hdr.read_screens(json.dumps({"outputs": [dict(OLED, wcg=False)]}))["DP-1"]
check(half.hdr_capable and not half.hdr_on,
      "kscreen -j: HDR on but wide colour gamut off (an older BugOS' hdr.enable) reads as off, so the switch fixes it")
check(hdr.sdr_step("DP-1", 250) == "output.DP-1.sdr-brightness.250" and hdr.sdr_step("DP-1", 9000).endswith(".480"),
      "steps: SDR brightness in nits, never more than 480")
check(hdr.vrr_step("DP-1", "automatic") == "output.DP-1.vrrpolicy.automatic", "steps: adaptive sync 'vrrpolicy'")
check(all(hdr.valid_step(s) for s in ("output.DP-1.hdr.enable", "output.DP-1.hdrAndWcg.disable",
                                       "output.HDMI-A-1.sdr-brightness.80",
                                       "output.eDP-1.vrrpolicy.never")), "steps: what BugOS builds is valid")
check(not any(hdr.valid_step(s) for s in ("output.DP-1.hdr.toggle", "output.DP-1.sdr-brightness.5000",
                                           "output.DP-1.sdr-brightness.50", "output.DP.1.hdr.enable",
                                           "output.DP-1.vrrpolicy.sometimes", "output.DP-1.hdr.enable --json",
                                           "output.-x.hdr.enable", None)),
      "steps: nothing else (other values, a dot in the name, extra words)")
try:
    hdr.vrr_step("DP-1", "sometimes")
    check(False, "steps: an unknown VRR policy is refused")
except ValueError:
    check(True, "steps: an unknown VRR policy is refused")
check(hdr.applied(["output.DP-1.hdr.enable", "output.DP-1.sdr-brightness.251", "output.DP-1.vrrpolicy.automatic"], screens)
      and not hdr.applied(["output.HDMI-A-1.hdr.enable"], screens) and not hdr.applied(["output.X-9.hdr.enable"], screens),
      "read back: what is there counts (2 nits of rounding allowed), what is not, does not")


class FakeDoctor:
    """kscreen-doctor: answers -j from self.outputs and does (or refuses) the steps."""

    def __init__(self, outputs, code=0, says="", ignores=False, warning=""):
        self.outputs, self.code, self.says, self.ignores, self.warning = outputs, code, says, ignores, warning
        self.calls = []

    def __call__(self, *cmd, timeout=0):
        self.calls.append(cmd)
        if cmd[0] != "kscreen-doctor":
            return 127, ""
        if cmd[1:] == ("-j",):
            return 0, json.dumps({"outputs": self.outputs}) + "\n" + self.warning
        if self.code == 0 and not self.says and not self.ignores:
            o = {x["name"]: x for x in self.outputs}
            for step in cmd[1:]:
                _o, name, kind, value = step.split(".", 3)
                if kind == "hdr":
                    o[name]["hdr"] = value == "enable"
                elif kind == "hdrAndWcg":
                    o[name]["hdr"] = o[name]["wcg"] = value == "enable"
                elif kind == "sdr-brightness":
                    o[name]["sdr-brightness"] = int(value)
                else:
                    o[name]["vrrPolicy"] = {"never": 0, "always": 1, "automatic": 2}[value]
        return self.code, self.says


hdr.REREAD_WAIT = 0
old_run = hdr.RUN
with Real():
    doc = FakeDoctor([dict(TV)], warning="kscreen.doctor: some Qt warning {with braces}")
    hdr.RUN = doc
    r = hdr.apply([hdr.hdr_step("HDMI-A-1", True)])
    check(r.ok and doc.calls[0] == ("kscreen-doctor", "output.HDMI-A-1.hdrAndWcg.enable")
          and doc.outputs[0]["hdr"] is True and doc.outputs[0]["wcg"] is True,
          "apply: HDR on goes to kscreen-doctor and is read back (a warning after the JSON does no harm)")
    journal = Path(os.environ["BUGOS_DISPLAY_LOG"]).read_text()
    check("output.HDMI-A-1.hdrAndWcg.enable: applied; HDMI-A-1 " in journal and "hdr=true wcg=true" in journal,
          f"apply: the journal (bugos-display) gets the step and the raw keys KWin reports back ({journal!r})")
    doc = FakeDoctor([dict(TV)])
    hdr.RUN = lambda *c, timeout=0: (doc(*c) if c[1:] == ("-j",) else (doc.calls.append(c), (0, ""))[1])
    r = hdr.apply([hdr.hdr_step("HDMI-A-1", True)])
    journal = Path(os.environ["BUGOS_DISPLAY_LOG"]).read_text()
    check(not r.ok and r.reason == "not_applied" and "KWin does not report it" in journal
          and "HDMI-A-1 enabled=true hdr=false wcg=false" in journal,
          "apply: a change KWin does not show: the journal has the raw state for the report")
    doc = FakeDoctor([dict(TV)], code=9, says="Wrong input: Only allowed values for hdr are \"enable\", \"disable\"")
    hdr.RUN = doc
    r = hdr.apply([hdr.hdr_step("HDMI-A-1", True)])
    check(not r.ok and r.reason == "refused", "apply: kscreen-doctor's exit code 9 (wrong input) is a failure")
    doc = FakeDoctor([dict(TV)], code=0, says="applying config failed! The output does not support HDR\n")
    hdr.RUN = doc
    r = hdr.apply([hdr.hdr_step("HDMI-A-1", True)])
    check(not r.ok and r.reason == "refused", "apply: 'applying config failed!' with exit code 0 is a failure too")
    doc = FakeDoctor([dict(TV)], ignores=True)
    hdr.RUN = doc
    r = hdr.apply([hdr.hdr_step("HDMI-A-1", True)])
    check(not r.ok and r.reason == "not_applied" and sum(c[1:] == ("-j",) for c in doc.calls) == 3,
          "apply: says nothing but the screen did not change: a failure, after reading back three times")
    doc = FakeDoctor([dict(TV)])
    hdr.RUN = doc
    r = hdr.apply(["output.HDMI-A-1.hdr.enable; reboot"])
    check(not r.ok and r.reason == "invalid" and not doc.calls, "apply: an invalid step is never sent")
    hdr.RUN = lambda *c, timeout=0: (127, "")
    check(hdr.apply([hdr.hdr_step("DP-1", True)]).reason == "missing" and hdr.read() is None,
          "apply: no kscreen-doctor: 'missing', and reading gives None")
hdr.RUN = old_run
texts = [hdr.failure_text(x) for x in ("refused", "not_applied", "missing", "no_answer", "")]
check(all(x and "{" not in x for x in texts) and "DisplayPort" in texts[0] and texts[0] == texts[1],
      "apply: every failure has plain words (a refused change asks about the cable and the screen's own menu)")

# ======================================================================================== HDR in games ===

envfile = TMP / "config" / "environment.d" / "80-bugos-hdr-games.conf"
calls: list[tuple] = []
started: list[tuple] = []
hg.RUN = lambda *c, timeout=0: (calls.append(c), (0, ""))[1]
hg.START = lambda *c: (started.append(c), True)[1]
with Real():
    check(hg.env_file() == envfile and not hg.is_on(), "HDR in games: the file is ~/.config/environment.d/80-bugos-hdr-games.conf")
    check(hg.set_on(True) and hg.is_on() and hg.status(), "HDR in games: on writes the file")
    text = envfile.read_text()
    lines = [x for x in text.splitlines() if x and not x.startswith("#")]
    check(lines == ["PROTON_ENABLE_WAYLAND=1"],
          f"HDR in games: only PROTON_ENABLE_WAYLAND=1 (GE-Proton detects HDR itself; no DXVK_HDR) ({lines})")
    check(all("=" in x and " " not in x.split("=")[0] for x in lines),
          "HDR in games: environment.d syntax (KEY=VALUE, comments with #)")
    check(("systemctl", "--user", "set-environment", "PROTON_ENABLE_WAYLAND=1") in calls,
          "HDR in games: also told to the systemd user manager")
    check(hg.set_on(False) and not envfile.exists() and not hg.is_on()
          and ("systemctl", "--user", "unset-environment", "PROTON_ENABLE_WAYLAND") in calls,
          "HDR in games: off removes the file and the variable")
    envfile.parent.mkdir(parents=True, exist_ok=True)
    envfile.write_text("PROTON_ENABLE_WAYLAND=0\n")
    check(not hg.is_on(), "HDR in games: a file that says 0 is off")
    envfile.unlink()
    check(hg.start_command(True) == ["flatpak", "run", "--env=PROTON_ENABLE_WAYLAND=1", "com.valvesoftware.Steam"]
          and "--env=PROTON_ENABLE_WAYLAND=0" in hg.start_command(False),
          "Steam: started with the setting (0 when off: Proton reads that as off, whatever the session holds)")
    flat = TMP / "flatpak"
    check(not hg.steam_installed([flat]), "Steam: not installed")
    (flat / "app" / "com.valvesoftware.Steam" / "current").mkdir(parents=True)
    check(hg.steam_installed([flat]), "Steam: installed (Flatpak, from the Store)")

    def unscoped(command: tuple) -> tuple:
        """The command without the 'systemd-run --user --scope ... --' in front (only added where a systemd user
        manager runs, as on the CI runner but not in a container)."""
        return tuple(command[command.index("--") + 1:]) if command[:1] == ("systemd-run",) else tuple(command)

    # Restart: running -> 'steam -shutdown', wait until it is gone, start with the setting.
    hg.POLL = 0
    answers = iter([(0, "com.valvesoftware.Steam\n"), (0, ""), (0, "com.valvesoftware.Steam\n"), (0, "")])
    calls.clear()
    started.clear()
    hg.RUN = lambda *c, timeout=0: (calls.append(c), next(answers) if c[:2] == ("flatpak", "ps") else (0, ""))[1]
    check(hg.restart_steam(True) == "started" and ("flatpak", "run", "com.valvesoftware.Steam", "-shutdown") in calls
          and [unscoped(c) for c in started] == [tuple(hg.start_command(True))],
          "Steam: restart closes Steam nicely, then starts it with HDR")
    hg.RUN = lambda *c, timeout=0: (0, "com.valvesoftware.Steam\n")
    hg.STEAM_STOP_WAIT = 0
    started.clear()
    check(hg.restart_steam(True) == "still_running" and not started,
          "Steam: does not close (a game holds it): say so, and do not start a second one")
    hg.RUN = lambda *c, timeout=0: (0, "org.mozilla.firefox\n")
    check(hg.restart_steam(False) == "started" and [unscoped(x) for x in started] == [tuple(hg.start_command(False))],
          "Steam: not running: just start it")
    # With a systemd user manager, Steam gets a scope of its own, not Settings' scope (Task Manager, U125).
    import bugos_steam_setup as steam_setup
    real_systemd_user = steam_setup._systemd_user
    steam_setup._systemd_user = lambda: True
    started.clear()
    hg.restart_steam(True)
    argv = list(started[0]) if started else []
    check(argv[:5] == ["systemd-run", "--user", "--scope", "--quiet", "--collect"]
          and any(a.startswith("--unit=app-bugos-steam-") and a.endswith(".scope") for a in argv)
          and argv[argv.index("--") + 1:] == hg.start_command(True),
          f"Steam: restarted in a scope of its own (app-bugos-steam-*.scope), not in Settings' scope ({argv[:6]})")
    steam_setup._systemd_user = real_systemd_user
    hg.START = lambda *c: False
    check(hg.restart_steam(True) == "failed", "Steam: could not start: 'failed'")

# ================================================================================ game mode and gamescope ===

with Real():
    paused = TMP / "config" / "bugos" / "game-mode-paused"
    check(gs.paused_file() == paused and gs.paused_now() == [], "game mode: nothing paused (no state file): no list")
    paused.parent.mkdir(parents=True, exist_ok=True)
    paused.write_text("timer\tbugos-updatecheck.timer\nrestart\tbugos-cloud-backup.service\n"
                      "timer\tbugos-cloud-backup.timer\nbaloo\tkde-baloo.service\nodd line\ntimer\tsomething.timer\n")
    check(gs.paused_now() == ["Checking for updates", "Cloud backup", "File indexing (search)"],
          f"game mode: what is paused, in plain words, each once ({gs.paused_now()})")
    paused.unlink()

    scope_env = TMP / "config" / "environment.d" / "80-bugos-scope.conf"
    calls.clear()
    gs.RUN = lambda *c, timeout=0: (calls.append(c), (0, ""))[1]
    check(gs.render_file() == scope_env and gs.render_preset() == "", "render size: nothing chosen: the screen's own size")
    check(gs.set_render_preset("balanced") and gs.render_preset() == "balanced"
          and [x for x in scope_env.read_text().splitlines() if not x.startswith("#")] == ["BUGOS_SCOPE_RENDER=balanced"]
          and ("systemctl", "--user", "set-environment", "BUGOS_SCOPE_RENDER=balanced") in calls,
          "render size: saved as BUGOS_SCOPE_RENDER in environment.d (bugos-scope reads it) and told to systemd")
    check(not gs.set_render_preset("8k; rm -rf ~") and gs.render_preset() == "balanced",
          "render size: only a known preset is written")
    check(gs.set_render_preset("") and not scope_env.exists()
          and ("systemctl", "--user", "unset-environment", "BUGOS_SCOPE_RENDER") in calls,
          "render size: 'Screen' removes the file and the variable")
    scope_env.write_text("BUGOS_SCOPE_RENDER=whatever\n")
    check(gs.render_preset() == "", "render size: an odd value in the file reads as the screen's own size")
    scope_env.unlink()

    oled = {"outputs": [OLED]}
    check(gs.launch_options("native", "quality", oled) == "bugos-scope -- %command%",
          "launch options: Steam that sees /usr/bin (native): bugos-scope itself")
    line = gs.launch_options("flatpak", "", oled)
    check(line == "gamescope -W 5120 -H 2160 -r 165 --adaptive-sync --hdr-enabled -f -- %command%",
          f"launch options: Steam from Flathub: the gamescope line for the OLED (HDR, VRR) ({line})")
    line = gs.launch_options("flatpak", "quality", oled)
    check(" -w 3414 -h 1440 -F fsr " in line and line.endswith("-- %command%"),
          f"launch options: with a render size: rendered lower and scaled up with FSR ({line})")
    check(gs.launch_options("flatpak", "performance", None) == "gamescope -f -- %command%",
          "launch options: the screen cannot be read: gamescope picks its own size")

    flat = TMP / "flatpak-gs"
    os.environ["BUGOS_FLATPAK_SYSTEM_DIR"] = str(flat)
    os.environ["XDG_DATA_HOME"] = str(TMP / "data")
    check(gs.steam_kind() in ("", "native"), "Steam kind: no Steam Flatpak")
    (flat / "app" / "com.valvesoftware.Steam" / "current" / "active").mkdir(parents=True)
    (flat / "app" / "com.valvesoftware.Steam" / "current" / "active" / "metadata").write_text("[Application]\n")
    check(gs.steam_kind() == "flatpak", "Steam kind: the Steam Flatpak (from the Store)")
    gs.RUN = lambda *c, timeout=0: (0, "org.freedesktop.Platform/x86_64/26.08\n") \
        if c == ("flatpak", "info", "--show-runtime", "com.valvesoftware.Steam") else (1, "")
    runtime = gs.steam_runtime()
    check(runtime == ("x86_64", "26.08")
          and gs.layer_ref(runtime) == "runtime/org.freedesktop.Platform.VulkanLayer.gamescope/x86_64/26.08",
          "gamescope add-on: the branch of Steam's own runtime (26.08)")
    gs.RUN = lambda *c, timeout=0: (0, "garbage/../../etc\n")
    check(gs.steam_runtime() is None, "gamescope add-on: odd flatpak output is not used")
    check(not gs.layer_installed(runtime), "gamescope add-on: not installed")
    calls.clear()
    gs.RUN = lambda *c, timeout=0: (calls.append(c), (0, ""))[1]
    check(gs.install_layer(runtime) == "installed" and calls == [
        ("flatpak", "install", "--system", "-y", "flathub",
         "runtime/org.freedesktop.Platform.VulkanLayer.gamescope/x86_64/26.08")],
        "gamescope add-on: installed from Flathub for the whole computer, like the Store does")
    check(calls and "--noninteractive" not in calls[0] and "-y" in calls[0],
          "gamescope add-on: without --noninteractive, so polkit can ask a non-administrator for a password")
    gs.RUN = lambda *c, timeout=0: (1, "")
    check(gs.install_layer(runtime) == "failed" and gs.install_layer(None) == "no_steam",
          "gamescope add-on: a failed install or no Steam says so")
    layer = flat / "runtime" / "org.freedesktop.Platform.VulkanLayer.gamescope" / "x86_64" / "26.08" / "active"
    layer.mkdir(parents=True)
    (layer / "metadata").write_text("[Runtime]\n")
    check(gs.layer_installed(runtime), "gamescope add-on: installed (file check)")
    os.environ.pop("BUGOS_FLATPAK_SYSTEM_DIR")
    os.environ.pop("XDG_DATA_HOME")

# ================================================================================== ready for anti-cheat ===

GUID = ac.EFI_GLOBAL


def tree(name: str) -> Path:
    root = TMP / name
    (root / "sys").mkdir(parents=True)
    (root / "proc" / "sys" / "kernel").mkdir(parents=True)
    (root / "modules" / "7.3.6-200.fc44.x86_64").mkdir(parents=True)
    return root


def efivar(root: Path, name: str, guid: str, value: bytes) -> None:
    d = root / "sys" / "firmware" / "efi" / "efivars"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}-{guid}").write_bytes(b"\x06\x00\x00\x00" + value)


def pe_with(signatures: list[bytes]) -> bytes:
    """A small PE32+ file (like an EFI-stub kernel) whose certificate table holds these PKCS#7 blobs."""
    head = bytearray(0x200)
    head[:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, 0x80)
    head[0x80:0x84] = b"PE\0\0"
    opt = 0x80 + 24
    struct.pack_into("<H", head, opt, 0x20B)
    struct.pack_into("<I", head, opt + 108, 16)            # NumberOfRvaAndSizes
    table = b""
    for sig in signatures:
        entry = struct.pack("<IHH", 8 + len(sig), 0x200, 2) + sig
        table += entry + b"\0" * ((-len(entry)) % 8)
    body = b"\0" * 0x400
    struct.pack_into("<II", head, opt + 112 + 4 * 8, len(head) + len(body), len(table))
    return bytes(head) + body + table


def der(tag: int, content: bytes) -> bytes:
    n = len(content)
    size = bytes([n]) if n < 0x80 else bytes([0x82]) + n.to_bytes(2, "big")
    return bytes([tag]) + size + content


def certificate(cn: str, org: str = "") -> bytes:
    """A minimal X.509 certificate (structure only), for a key someone made at home."""
    def name(cn_, org_):
        rdns = der(0x31, der(0x30, der(0x06, bytes.fromhex("550403")) + der(0x0C, cn_.encode())))
        if org_:
            rdns += der(0x31, der(0x30, der(0x06, bytes.fromhex("55040a")) + der(0x0C, org_.encode())))
        return der(0x30, rdns)
    alg = der(0x30, der(0x06, bytes.fromhex("2a864886f70d01010b")))
    tbs = der(0x30, der(0xA0, der(0x02, b"\x02")) + der(0x02, b"\x01") + alg + name(cn, org)
              + der(0x30, der(0x17, b"200101000000Z") + der(0x17, b"400101000000Z")) + name(cn, org)
              + der(0x30, alg + der(0x03, b"\x00\x01")))
    return der(0x30, tbs + alg + der(0x03, b"\x00" + b"\x01" * 16))


def signature_list(certs: list[bytes], hashes: int = 0) -> bytes:
    """EFI_SIGNATURE_LISTs as in MokListRT: one per X.509 key, and one with SHA-256 file hashes."""
    out = b""
    for c in certs:
        out += ac.X509_TYPE + struct.pack("<III", 28 + 16 + len(c), 0, 16 + len(c)) + b"\x11" * 16 + c
    if hashes:
        sha = bytes.fromhex("2616c4c14c509240aca941f936934328")
        out += sha + struct.pack("<III", 28 + hashes * 48, 0, 48) + (b"\x22" * 16 + b"\x33" * 32) * hashes
    return out


fedora_sig, ublue_sig = (FIX / "fedora-kernel-signature.p7").read_bytes(), (FIX / "ublue-kernel-signature.p7").read_bytes()
ublue_key = (FIX / "ublue-kernel-key.der").read_bytes()
check(ac.certificate_subjects(fedora_sig) == ["kernel-signer, Fedora Secure Boot Signer, bkernel01 kernel, Red Hat, Inc."],
      "DER: the signer of Fedora's kernel signature (CN, OU and O)")
check(ac.certificate_subjects(ublue_key) == ["ublue kernel, kernel signing, Universal Blue"],
      "DER: Universal Blue's kernel key")
check(ac.certificate_subjects(b"\x30\x82\xff\xff garbage") == [] and ac.certificate_subjects(b"") == [],
      "DER: broken data gives nothing, no crash")

REL = "7.3.6-200.fc44.x86_64"
RUNS: list[tuple] = []
ac.RUN = lambda *c, timeout=0: (RUNS.append(c), (127, ""))[1]   # no mokutil, unless a test says so


def run_check(root: Path) -> dict[str, ac.Item]:
    with Real():
        return {i.key: i for i in ac.check(root / "sys", root / "proc", root / "modules", REL)}


# The owner's PC as it should be: UEFI with Secure Boot on, a TPM 2.0, the BugOS kernel, no unsigned drivers, and
# only Fedora's CA (shim's own) and Universal Blue's key as extra keys.
good = tree("good")
efivar(good, "SecureBoot", GUID, b"\x01")
efivar(good, "SetupMode", GUID, b"\x00")
efivar(good, "MokListRT", ac.SHIM_GUID, signature_list([ublue_key]))
(good / "sys" / "class" / "tpm" / "tpm0").mkdir(parents=True)
(good / "sys" / "class" / "tpm" / "tpm0" / "tpm_version_major").write_text("2\n")
(good / "proc" / "sys" / "kernel" / "tainted").write_text("4096\n")   # out-of-tree (signed) module: fine
(good / "modules" / REL / "vmlinuz").write_bytes(pe_with([fedora_sig, ublue_sig]))
(good / "sys" / "kernel" / "security").mkdir(parents=True)
(good / "sys" / "kernel" / "security" / "lockdown").write_text("none [integrity] confidentiality\n")
(good / "sys" / "class" / "iommu" / "ivhd0").mkdir(parents=True)
items = run_check(good)
check([i for i in items] == ["secure_boot", "tpm", "iommu", "kernel", "lockdown", "drivers", "keys"]
      and tuple(items) == ac.KEYS,
      "anti-cheat: seven points, in order (with lockdown and IOMMU, as the proposal asks)")
check(all(i.state == ac.OK for i in items.values()), f"anti-cheat: the good PC is OK everywhere "
      f"({[(i.key, i.state, i.why) for i in items.values()]})")
check(items["kernel"].why == "fedora" and ac.explanation(items["kernel"]) == "Signed by: Fedora, Universal Blue.",
      "anti-cheat: the kernel is signed by Fedora (and Universal Blue), read from its own file")
check(ac.verdict(list(items.values())) == "ready" and ac.verdict_text(list(items.values()))[0] == "Ready for anti-cheat",
      "anti-cheat: verdict 'Ready for anti-cheat'")
check(not RUNS, "anti-cheat: everything read from /sys and /proc, no mokutil needed")
check(items["lockdown"].why == "integrity" and "integrity" in ac.explanation(items["lockdown"])
      and items["iommu"].names == ["AMD-Vi"] and ac.explanation(items["iommu"]) == "Is on: AMD\u2011Vi.",
      "anti-cheat: lockdown 'integrity' (the bracketed mode) and the AMD IOMMU (ivhd0: AMD-Vi) are OK")

# Lockdown and IOMMU: off, missing, Intel.
(good / "sys" / "kernel" / "security" / "lockdown").write_text("[none] integrity confidentiality\n")
i = run_check(good)["lockdown"]
check(i.state == ac.WARN and i.why == "none" and "Secure Boot" in ac.explanation(i),
      "anti-cheat: lockdown 'none' is a warning that says it comes with Secure Boot")
check(ac.verdict(list(run_check(good).values())) == "unsure"
      and ac.verdict_text(list(run_check(good).values()))[1] == "Something may need a look. See below.",
      "anti-cheat: a warning alone: 'probably ready', and 'something may need a look' (not 'could not be checked')")
(good / "sys" / "kernel" / "security" / "lockdown").write_text("none integrity [confidentiality]\n")
check(run_check(good)["lockdown"].state == ac.OK, "anti-cheat: lockdown 'confidentiality' is OK too")
(good / "sys" / "kernel" / "security" / "lockdown").unlink()
i = run_check(good)["lockdown"]
check(i.state == ac.UNKNOWN and "does not report" in ac.explanation(i), "anti-cheat: no lockdown file: unknown")
(good / "sys" / "kernel" / "security" / "lockdown").write_text("none [integrity] confidentiality\n")
(good / "sys" / "class" / "iommu" / "ivhd0").rmdir()
i = run_check(good)["iommu"]
# (U+2011: a line does not end after that hyphen)
check(i.state == ac.WARN and all(w in ac.explanation(i) for w in ("AMD\u2011Vi", "SVM", "VT\u2011d", "BIOS")),
      "anti-cheat: no IOMMU: a warning, with the BIOS settings for AMD (AMD-Vi, SVM) and Intel (VT-d)")
(good / "sys" / "class" / "iommu" / "dmar0").mkdir()
i = run_check(good)["iommu"]
check(i.names == ["Intel VT-d"] and ac.explanation(i) == "Is on: Intel VT\u2011d.",
      "anti-cheat: an Intel IOMMU (dmar0) is VT-d")
(good / "sys" / "class" / "iommu" / "dmar0").rmdir()
(good / "sys" / "class" / "iommu" / "ivhd0").mkdir()
check(all(i.state == ac.OK for i in run_check(good).values()), "anti-cheat: the good PC is OK everywhere again")

# Secure Boot off, setup mode, legacy BIOS.
off = tree("off")
efivar(off, "SecureBoot", GUID, b"\x00")
it = run_check(off)
check(it["secure_boot"].state == ac.BAD and it["secure_boot"].why == "off"
      and "Turn on Secure Boot in your BIOS/UEFI" in ac.explanation(it["secure_boot"]),
      "anti-cheat: Secure Boot off -> 'Turn on Secure Boot in your BIOS/UEFI'")
check(it["keys"].state == ac.UNKNOWN and "Secure Boot is on" in ac.explanation(it["keys"]),
      "anti-cheat: without Secure Boot the keys cannot be checked, and it says so")
setup = tree("setup")
efivar(setup, "SecureBoot", GUID, b"\x01")
efivar(setup, "SetupMode", GUID, b"\x01")
check(run_check(setup)["secure_boot"].why == "setup_mode", "anti-cheat: Secure Boot in setup mode checks nothing: not OK")
legacy = tree("legacy")
it = run_check(legacy)
check(it["secure_boot"].why == "legacy" and "UEFI" in ac.explanation(it["secure_boot"]),
      "anti-cheat: no /sys/firmware/efi: legacy BIOS mode, Secure Boot needs UEFI")
check(it["kernel"].state == ac.UNKNOWN and it["drivers"].state == ac.UNKNOWN,
      "anti-cheat: kernel file and taint missing: unknown, not a guess")
noefivars = tree("noefivars")
(noefivars / "sys" / "firmware" / "efi" / "efivars").mkdir(parents=True)
check(run_check(noefivars)["secure_boot"].state == ac.UNKNOWN, "anti-cheat: efivars not readable and no mokutil: unknown")
ac.RUN = lambda *c, timeout=0: (0, "SecureBoot enabled\n") if c == ("mokutil", "--sb-state") else (127, "")
check(run_check(noefivars)["secure_boot"].state == ac.OK, "anti-cheat: efivars not readable: 'mokutil --sb-state' tells")
ac.RUN = lambda *c, timeout=0: (0, "SecureBoot disabled\n") if c == ("mokutil", "--sb-state") else (127, "")
check(run_check(noefivars)["secure_boot"].why == "off", "anti-cheat: mokutil says disabled -> off")
ac.RUN = lambda *c, timeout=0: (127, "")

# TPM.
for name, version, state, why in (("tpm1", "1", ac.BAD, "v1"), ("tpmx", None, ac.UNKNOWN, "version")):
    r = tree(name)
    (r / "sys" / "class" / "tpm" / "tpm0").mkdir(parents=True)
    if version:
        (r / "sys" / "class" / "tpm" / "tpm0" / "tpm_version_major").write_text(version + "\n")
    i = run_check(r)["tpm"]
    check((i.state, i.why) == (state, why), f"anti-cheat: TPM version {version}: {state}")
i = run_check(off)["tpm"]
check(i.state == ac.BAD and i.why == "none" and "fTPM" in ac.explanation(i) and "PTT" in ac.explanation(i),
      "anti-cheat: no TPM: turn it on in the BIOS/UEFI (fTPM on AMD, PTT on Intel)")

# Kernel: someone else's signature, or none.
own = tree("ownkernel")
(own / "modules" / REL / "vmlinuz").write_bytes(pe_with([der(0x30, certificate("Bob's kernel key", "Home"))]))
i = run_check(own)["kernel"]
check(i.state == ac.BAD and i.why == "other" and "Bob's kernel key" in ac.explanation(i),
      "anti-cheat: a kernel signed with a home-made key is not OK, and names the key")
unsigned = tree("unsigned")
(unsigned / "modules" / REL / "vmlinuz").write_bytes(pe_with([]))
check(run_check(unsigned)["kernel"].why == "unsigned", "anti-cheat: an unsigned kernel is not OK")
(unsigned / "modules" / REL / "vmlinuz").write_bytes(b"\x7fELF not a PE file")
check(run_check(unsigned)["kernel"].why == "unsigned", "anti-cheat: a kernel without a PE signature is not OK")

# Drivers: bit 13 of /proc/sys/kernel/tainted.
(off / "proc" / "sys" / "kernel" / "tainted").write_text(str(8192 | 4096 | 1) + "\n")
i = run_check(off)["drivers"]
check(i.state == ac.BAD and "valid signature" in ac.explanation(i), "anti-cheat: an unsigned driver is loaded: not OK")

# BugOS for Nvidia, installed while Secure Boot was off: its driver runs, but nobody added the key of that driver. With
# Secure Boot on, the kernel refuses it then. So the key comes first, and both rows say so (B388).
import bugos_drivers as dr  # noqa: E402

nvidia = tree("nvidia")
nv_card = nvidia / "sys/devices/pci0000:00/0000:01:00.0"
for name in ("nvidia", "nouveau"):
    (nvidia / "sys/bus/pci/drivers" / name).mkdir(parents=True)
nv_card.mkdir(parents=True)
for name, value in (("class", "0x030000"), ("vendor", "0x10de"), ("device", "0x2484")):   # GeForce RTX 3070
    (nv_card / name).write_text(value + "\n")
(nv_card / "driver").symlink_to(nvidia / "sys/bus/pci/drivers/nvidia")
(nvidia / "sys/class/drm/card0").mkdir(parents=True)
(nvidia / "sys/class/drm/card0/device").symlink_to(nv_card)
(nvidia / "proc/sys/kernel/tainted").write_text(f"{1 << 12 | 1 << 13}\n")
(TMP / "driver-key.der").write_bytes(certificate("ublue kernel", "Universal Blue"))
dr.NVIDIA_KEY = str(TMP / "driver-key.der")
nv_request = nvidia / "sys/firmware/efi/efivars" / f"MokNew-{ac.SHIM_GUID}"


def about_key(secure_boot: bytes = b"\x00", setup: bytes = b"\x00", keys: tuple = ()) -> list[str]:
    efivar(nvidia, "SecureBoot", GUID, secure_boot)
    efivar(nvidia, "SetupMode", GUID, setup)
    efivar(nvidia, "MokListRT", ac.SHIM_GUID, signature_list(list(keys)))
    found = run_check(nvidia)
    return [f"{found[k].state}: {ac.explanation(found[k])}" for k in ("secure_boot", "drivers")]


first = about_key()
check(first[0] == "bad: Add the key of the Nvidia driver first."
      and first[1] == "bad: The Nvidia driver needs its key before Secure Boot goes on.",
      f"anti-cheat: the Nvidia driver runs without its key: the key first, then Secure Boot ({first})")
check(about_key(setup=b"\x01", secure_boot=b"\x01")[0] == first[0], "anti-cheat: in setup mode the key comes first too")
nv_request.touch()
waits = about_key()
check(waits[0] == "bad: Restart first, to confirm the key of the Nvidia driver."
      and waits[1] == "bad: The key of the Nvidia driver waits for a restart.",
      f"anti-cheat: the key was asked for: restart first ({waits})")
nv_request.unlink()
added = about_key(keys=(certificate("My own key", "Bob"), (TMP / "driver-key.der").read_bytes()))
(nv_card / "driver").rename(nv_card / "nvidia-driver")
(nv_card / "driver").symlink_to(nvidia / "sys/bus/pci/drivers/nouveau")
other = about_key()
check(all("Turn on Secure Boot in your BIOS/UEFI" in x[0] and "key" not in x[0] for x in (added, other))
      and added[1] == "bad: Turn on Secure Boot. The key of the Nvidia driver is there already."
      and "it blocks such drivers" in other[1],
      f"anti-cheat: with the key there, or with another driver, the advice is Secure Boot ({added}, {other})")
(nv_card / "driver").rename(nv_card / "nouveau-driver")
(nv_card / "nvidia-driver").rename(nv_card / "driver")

# Keys: a home-made key and a file hash next to Universal Blue's.
efivar(good, "MokListRT", ac.SHIM_GUID, signature_list([ublue_key, certificate("My own key", "Bob")], hashes=1))
i = run_check(good)["keys"]
check(i.state == ac.WARN and "My own key" in ac.explanation(i) and "ublue" not in " ".join(i.names)
      and any("fingerprint" in n for n in i.names), f"anti-cheat: a home-made key and a file hash are named ({i.names})")
said = [ac.explanation(i), ac.explanation(ac.Item("keys", ac.WARN, "own", ["My own key"]))]
check(said == ["Anti-cheat may not trust these keys: My own key, 1 file fingerprint.", "Anti-cheat may not trust this key: My own key."],
      f"anti-cheat: one key and more than one have their own words ({said})")
check(ac.verdict(list(run_check(good).values())) == "unsure", "anti-cheat: a warning makes the verdict 'probably ready'")
(good / "sys" / "firmware" / "efi" / "efivars" / f"MokListRT-{ac.SHIM_GUID}").unlink()
check(run_check(good)["keys"].state == ac.UNKNOWN, "anti-cheat: key list not readable and no mokutil: unknown")
ac.RUN = lambda *c, timeout=0: (1, "MokListRT is empty\n") if c == ("mokutil", "--list-enrolled") else (127, "")
check(run_check(good)["keys"].state == ac.OK, "anti-cheat: mokutil says the list is empty: OK")
MOKUTIL = ("[key 1]\nSHA1 Fingerprint: 12:34\nCertificate:\n    Data:\n"
           "        Subject: O = Universal Blue, OU = kernel signing, CN = ublue kernel, emailAddress = x@y\n"
           "[key 2]\n        Subject: CN = Bob's MOK\n")
ac.RUN = lambda *c, timeout=0: (0, MOKUTIL) if c == ("mokutil", "--list-enrolled") else (127, "")
i = run_check(good)["keys"]
check(i.state == ac.WARN and i.names == ["Bob's MOK"], f"anti-cheat: mokutil's list: only the home-made key counts ({i.names})")
ac.RUN = lambda *c, timeout=0: (127, "")

check(ac.verdict([ac.Item("a", ac.OK), ac.Item("b", ac.UNKNOWN)]) == "unsure"
      and ac.verdict([ac.Item("a", ac.BAD), ac.Item("b", ac.UNKNOWN)]) == "not_ready",
      "anti-cheat: unknown is 'probably', anything not OK is 'not ready'")
check(ac.verdict_text([ac.Item("a", ac.BAD), ac.Item("b", ac.BAD)])[1] == "2 things left to do.",
      "anti-cheat: says how many things are left to do")
never = ac.never_text()
check(all(g in never for g in ("Valorant", "Call of Duty", "areweanticheatyet.com")), "anti-cheat: says which games never work")
check(all(ac.explanation(ac.Item(k, ac.UNKNOWN, "unreadable")).startswith("BugOS could not read this")
          for k in ("secure_boot", "tpm", "kernel", "drivers")), "anti-cheat: what needs root says 'could not read'")

# ================================================================================================ pages ===

loader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files" / "usr" / "bin" / "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
loader.exec_module(mod)
from PySide6.QtCore import QThreadPool  # noqa: E402
from PySide6.QtWidgets import QDialog  # noqa: E402

import bugos_settings_scherm as scherm_mod  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
window = mod.Instellingen("start")
window.resize(1100, 900)


def settle() -> None:
    for _ in range(4):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


def preview(name: str) -> dict:
    return next(o for o in bi._VB["kscreen"]["outputs"] if o["name"] == name)


window.ga_naar("scherm")
settle()
page = window.paginas["scherm"]
check(page.hdr_row.isVisibleTo(page) and not page.hdr_switch.isChecked() and not page.sdr_row.isVisibleTo(page)
      and page.vrr_row.isVisibleTo(page) and page.vrr_choices.knoppen["automatic"].isChecked(),
      "Display: an HDR and VRR screen shows HDR (off), adaptive sync (Automatic), no SDR brightness while HDR is off")
# B274: not proven on real hardware yet (docs/TESTING.md, "Gaming, on real hardware").
badges = {r.titel.text(): getattr(getattr(r, "badge", None), "text", lambda: "none")() for r in (page.hdr_row, page.sdr_row, page.vrr_row)}
check(badges == {"HDR": "Beta", "SDR content brightness": "Beta", "Adaptive sync (VRR)": "Beta"},
      f"Display: HDR, SDR content brightness and Adaptive sync carry the Beta label ({badges})")


class Keep:
    answer = QDialog.DialogCode.Accepted

    def __init__(self, _parent):
        pass

    def exec(self):
        return Keep.answer


old_dialog = scherm_mod.HoudenDialoog
scherm_mod.HoudenDialoog = Keep
# B271: the safety timer of a new resolution also stands behind HDR's question: a fresh one when it opens, and it stops after 'Keep'.
safety, real_safety = [], (bi.vangnet_opnieuw, bi.vangnet_uit)
bi.vangnet_opnieuw = lambda unit, lines, seconds: safety.append(("again", unit, lines, seconds)) or "second"
bi.vangnet_uit = lambda unit: safety.append(("stop", unit)) or True
page.hdr_switch.click()
settle()
check(preview("eDP-1")["hdr"] is True and page.hdr_switch.isChecked() and page.sdr_row.isVisibleTo(page),
      "Display: HDR on applies at once, keeps it after 'Keep', and shows SDR brightness")
check(safety == [("again", "voorbeeld", ["output.eDP-1.hdrAndWcg.disable"], scherm_mod.TERUG_NA + 15), ("stop", "second")]
      and page.melding.tekst.text() == "Done. The new display stays.",
      f"Display: HDR on: its safety timer starts again when the question opens and stops after 'Keep' ({safety}, {page.melding.tekst.text()!r})")
bi.vangnet_opnieuw, bi.vangnet_uit = real_safety
Keep.answer = QDialog.DialogCode.Rejected
page.hdr_switch.click()      # off: no question
settle()
check(preview("eDP-1")["hdr"] is False and page.melding.tekst.text() == "Done.", "Display: HDR off: no question")
page.hdr_switch.click()      # on again, but 'Go back'
settle()
check(preview("eDP-1")["hdr"] is False and not page.hdr_switch.isChecked()
      and page.melding.tekst.text() == "The display is back as it was.",
      f"Display: HDR on, then 'Go back' (or the 15 s pass): HDR is off again ({page.melding.tekst.text()!r})")
Keep.answer = QDialog.DialogCode.Accepted
page.hdr_switch.click()
settle()
page.sdr_slider.balk.setValue(50)
page.sdr_slider.wacht.stop()   # its time is over
page.sdr_slider.wacht.timeout.emit()
settle()
check(preview("eDP-1")["sdr-brightness"] == hdr.percent_to_nits(50) == 280,
      "Display: the SDR brightness slider sets nits (50 % = 280 nits)")
page.vrr_choices.knoppen["always"].click()
settle()
check(preview("eDP-1")["vrrPolicy"] == 1 and page.vrr_choices.knoppen["always"].isChecked(),
      "Display: adaptive sync 'Always' applies at once")
old_apply = hdr.apply
hdr.apply = lambda steps: hdr.Result(False, "refused")
page.vrr_choices.knoppen["never"].click()
settle()
check(page.melding.tekst.text() == hdr.failure_text("refused") and page.melding.isVisibleTo(page)
      and page.vrr_choices.knoppen["always"].isChecked() and page.beeld_kaart.isEnabled(),
      "Display: a refused change says so in plain words and shows how it really is")
page.hdr_switch.click()      # off, and then on: refused as well
settle()
preview("eDP-1").update(hdr=False, wcg=False)
page.ververs()
settle()
for back, text in ((True, hdr.failure_text("refused")), (False, "That did not work. BugOS puts your screen back as it was in a moment.")):
    real_back, bi.scherm_terug = bi.scherm_terug, lambda lines, unit, back=back: back
    page.hdr_switch.click()
    settle()
    bi.scherm_terug = real_back
    check(page.melding.tekst.text() == text and not page.hdr_switch.isChecked() and page.beeld_kaart.isEnabled(),
          f"Display: HDR on is refused{'' if back else ' and may still come'}: no question, and the page says so ({page.melding.tekst.text()!r})")
hdr.apply = old_apply
page.hdr_switch.click()
settle()
Keep.answer = QDialog.DialogCode.Accepted
scherm_mod.HoudenDialoog = old_dialog
screen_list = bi.beeldschermen()
page.show_screens((1.25, screen_list, {}))
check(not page.hdr_row.isVisibleTo(page) and not page.vrr_row.isVisibleTo(page) and not page.sdr_row.isVisibleTo(page),
      "Display: a screen without HDR or VRR shows neither")
page.show_screens((1.25, screen_list, None))
check(not page.hdr_row.isVisibleTo(page), "Display: an answer without colour data still works (nothing extra)")

window.ga_naar("spelen")
settle()
games = window.paginas["spelen"]
check(games.hdr_games_card.isVisibleTo(games) and games.hdr_games_switch.isEnabled(),
      "Gaming: 'HDR in games' is offered (the preview screen can do HDR)")
games.show_hdr_games(({"DVI-I-1": screens["DVI-I-1"]}, False))
check(not games.hdr_games_card.isVisibleTo(games) and not games.hdr_games_title.isVisibleTo(games),
      "Gaming: no HDR screen: 'HDR in games' is not offered")
games.show_hdr_games(({"DVI-I-1": screens["DVI-I-1"]}, True))
check(games.hdr_games_card.isVisibleTo(games), "Gaming: switched on earlier: still shown, so you can turn it off")
games.show_hdr_games(({"HDMI-A-1": screens["HDMI-A-1"]}, False))
check(games.hdr_games_card.isVisibleTo(games) and games.hdr_off_line.isVisibleTo(games)
      and games.hdr_off_line.plain == "Only works while HDR is on in Display.",
      "Gaming: an HDR screen with HDR off: the row says it needs HDR in Display (a link to it)")
games.show_hdr_games((screens, False))
check(not games.hdr_off_line.isVisibleTo(games), "Gaming: HDR on for a screen: no line")
games.hdr_games_switch.click()
settle()
check(bi._VB.get("hdr_games") is True and games.melding.knop.text() == "Restart Steam",
      "Gaming: switching on saves it and offers 'Restart Steam' (Steam runs)")
games.melding.knop.click()
settle()
check("Steam is starting" in games.melding.tekst.text(), "Gaming: 'Restart Steam' restarts it with the setting")
bi._VB["steam_running"] = False
games.hdr_games_switch.click()
settle()
check(bi._VB.get("hdr_games") is False and games.melding.knop.text() == "Start Steam"
      and "sign in again" in games.melding.tekst.text(),
      "Gaming: switching off, Steam closed: after the next sign-in, or 'Start Steam' now")
old_set = hg.set_on
hg.set_on = lambda on, path=None: False
games.hdr_games_switch.click()
settle()
check(not games.hdr_games_switch.isChecked() and games.melding.tekst.text() == "Couldn't save the setting.",
      "Gaming: saving fails: the switch goes back and it says so")
hg.set_on = old_set

summary = games.anticheat_summary
check(summary.titel.text() == "Not ready for anti-cheat yet" and games.anticheat_rows["secure_boot"][1].text() == "Not OK"
      and games.anticheat_rows["tpm"][1].text() == "OK" and games.anticheat_rows["keys"][1].text() == "Unknown",
      "Gaming: the anti-cheat checklist (preview: Secure Boot off) with a status per point")
check("Turn on Secure Boot in your BIOS/UEFI" in games.anticheat_rows["secure_boot"][0].uitleg.text(),
      "Gaming: the advice is on the row")
_shown = [k for k in ac.KEYS if not games.anticheat_rows[k][0].isHidden()]
check(summary.property("uitklapbaar") and "secure_boot" in _shown and "tpm" not in _shown and games.never_row.isHidden(),
      f"Gaming: closed, the anti-cheat checklist shows only what needs doing ({_shown})")
summary.geklikt.emit()
check(summary.property("uitgeklapt") and not any(games.anticheat_rows[k][0].isHidden() for k in ac.KEYS) and not games.never_row.isHidden(),
      "Gaming: a click on it shows every point")
# The Nvidia driver needs its key first: the button is on both rows, and does what the Store does (B388).
import bugos_shell  # noqa: E402
import bugos_settings_systeem as systeem  # noqa: E402
from PySide6.QtWidgets import QPushButton  # noqa: E402


def key_buttons() -> dict[str, list]:
    return {k: [b for b in games.anticheat_rows[k][0].findChildren(QPushButton) if b.isVisibleTo(games)] for k in ac.KEYS}


def add_key(ends: int, press: str = "secure_boot") -> tuple[str, list[str]]:
    """Click the button on a row; the root helper (fake: no pkexec here) ends like this. The message, and the texts of the
    buttons afterwards."""
    (TMP / "asks-for-key").write_text(f'#!/bin/sh\necho asked >>"{TMP}/asked"\n'
                                      + (f'touch "{nv_request}"\n' if not ends else "") + f"exit {ends}\n")
    (TMP / "asks-for-key").chmod(0o755)
    games.melding.hide()
    key_buttons()[press][0].click()
    settle()
    said = games.melding.tekst.text() if games.melding.isVisibleTo(games) else ""
    return said, [b.text() for b in key_buttons()[press]]


check(not any(key_buttons().values()), "Gaming: no 'Add key' where the driver has nothing to do with it")
about_key()
real_check, real_command, real_ask, real_restart = ac.check, dr.KEY_COMMAND, bugos_shell.vraag_ja, systeem.herstart
ac.check = lambda *a: real_check(*a) if a else list(run_check(nvidia).values())
check(real_command == ["pkexec", "/usr/libexec/bugos-nvidia-key"], f"Gaming: the key is asked for as root ({real_command})")
dr.KEY_COMMAND = [str(TMP / "asks-for-key")]
questions: list[tuple] = []
restarts: list[int] = []
bugos_shell.vraag_ja = lambda *a, **kw: questions.append(a[1:]) or len(questions) > 1     # Later, and then Restart now
systeem.herstart = lambda: restarts.append(1)
games.ververs()
settle()
check({k: [b.text() for b in v] for k, v in key_buttons().items() if v} == {"secure_boot": ["Add key"], "drivers": ["Add key"]}
      and [key_buttons()[k][0].accessibleDescription() for k in ("secure_boot", "drivers")] == ["Secure Boot", "Only signed drivers"],
      "Gaming: both rows have 'Add key', and a screen reader says which row it is on")
said = add_key(126)
check(said == ("", ["Add key"]) and not questions, f"Gaming: Cancel in the password window: nothing happened ({said})")
said = add_key(1, "drivers")
check(said == ("The key could not be added.", ["Add key"]) and not questions, f"Gaming: it did not work: it says so ({said})")
said = add_key(0)
check(said == ("", ["Restart"]) and len(questions) == 1 and "Enroll MOK" in questions[0][1] and not restarts,
      f"Gaming: added: the steps on the blue screen; 'Later' leaves 'Restart' on the row ({said}, {questions})")
asked = (TMP / "asked").read_text().count("asked")
key_buttons()["drivers"][0].click()
settle()
check(len(questions) == 2 and questions[1] == questions[0] and restarts == [1]
      and (TMP / "asked").read_text().count("asked") == asked,
      "Gaming: 'Restart' gives the steps again and restarts, without asking for the key once more")
games.show_anticheat([ac.Item("secure_boot", ac.BAD, "key_confirm"), ac.Item("drivers", ac.UNKNOWN, "unreadable")])
key_buttons()["secure_boot"][0].click()
settle()
check(len(questions) == 3 and (TMP / "asked").read_text().count("asked") == asked,
      "Gaming: 'Restart' on Secure Boot also when the row about the drivers cannot say anything")
nv_request.unlink()
ac.check, dr.KEY_COMMAND, bugos_shell.vraag_ja, systeem.herstart = real_check, real_command, real_ask, real_restart

games.show_anticheat([ac.Item(k, ac.OK) for k in ("secure_boot", "tpm", "kernel", "drivers", "keys")])
check(summary.titel.text() == "Ready for anti-cheat", "Gaming: all OK: 'Ready for anti-cheat'")
games.show_anticheat(None)
check(summary.titel.text() == "Checking did not work", "Gaming: the check itself failed: it says so")
from PySide6.QtWidgets import QLabel  # noqa: E402
texts = " ".join(w.text() for w in games.findChildren(QLabel))
check("Valorant" in texts, "Gaming: the page says which games never work")

# B389: a description is one line, not an explanation: every state of this card, in a window of 1200 pixels, in both languages.
import bugos_base  # noqa: E402
from bugos_ui import Rij  # noqa: E402

STATES = {"secure_boot": {ac.OK: ("",), ac.BAD: ("off", "key_add", "key_confirm", "setup_mode", "legacy", "unsupported")},
          "tpm": {ac.OK: ("",), ac.BAD: ("none", "v1")}, "iommu": {ac.OK: ("",), ac.WARN: ("none",)},
          "kernel": {ac.OK: ("fedora",), ac.BAD: ("unsigned", "other"), ac.UNKNOWN: ("unreadable",)},
          "lockdown": {ac.OK: ("integrity", "confidentiality"), ac.WARN: ("none",), ac.UNKNOWN: ("missing",)},
          "drivers": {ac.OK: ("",), ac.BAD: ("unsigned", "key_add", "key_confirm", "key_there")},
          "keys": {ac.OK: ("",), ac.WARN: ("own",), ac.UNKNOWN: ("no_secure_boot",)}}
never_row = next(r for r in games.findChildren(Rij) if r.titel.text() == "Games that never work")
window_size = window.size()
window.resize(1200, 900)
window.show()      # (without it the page is not laid out)
long_ones: list[str] = []
for bugos_base.TAAL in ("nl", "en"):
    never_row.zet_uitleg(ac.never_text())
    for key, states in STATES.items():
        for item in [ac.Item(key, state, why, ["DKMS module signing key"]) for state, whys in states.items() for why in whys]:
            games.show_anticheat([item])
            settle()
            for w in (summary.uitleg, games.anticheat_rows[key][0].uitleg, never_row.uitleg):
                if w.heightForWidth(w.width()) > 1.5 * w.fontMetrics().lineSpacing() and w.text() not in long_ones:
                    long_ones.append(w.text())
window.hide()
window.resize(window_size)
check(not long_ones, f"Gaming: Ready for anti-cheat: every description takes one line ({len(long_ones)} take more: {long_ones})")

# Game mode 2.0 and gamescope on the same page (wired together in the integration of the gaming work).
from PySide6.QtWidgets import QApplication as _QApp  # noqa: E402
calls_switch = games.schakels.get(("bugos-game-mode", ("calls",)))
check(calls_switch is not None and calls_switch.isChecked(),
      "Gaming: 'Let calls through' is a switch of bugos-game-mode (calls), on by default")
check("Night Light stays off" in games.paused_row.uitleg.text() and "Waiting now" not in games.paused_row.uitleg.text(),
      "Gaming: says what game mode holds off while you play")
bi._VB["game_mode_paused"] = ["bugos-updatecheck", "bugos-cloud-backup"]
games.ververs()
settle()
check("Waiting now: Checking for updates, Cloud backup." in games.paused_row.uitleg.text(),
      "Gaming: with game mode on, what waits right now")
check(games.scope_card.isVisibleTo(games) and games.render_choices.knoppen[""].isChecked()
      and games.layer_row.isVisibleTo(games),
      "Gaming: 'Games in gamescope' with the render size (Screen) and the add-on Steam from Flathub needs")
check(not games.options_row.uitleg.isVisibleTo(games) and games.options_row.uitleg.text() == "",
      "Gaming: the launch options row shows no command and no how-to text until Details")
games.options_details.click()
check("gamescope -W 1920 -H 1200 -r 60" in games.options_row.uitleg.text() and "%command%" in games.options_row.uitleg.text()
      and "Right-click" not in games.options_row.uitleg.text() and games.options_row.uitleg.isVisibleTo(games),
      "Gaming: Details shows the launch options for Steam, made for the screen (the command only)")
# At the normal width (1100 px) the five wide choices go under the text, so the explanation keeps the row's width
# instead of a narrow column of seven short lines.
window.show()
settle()
check(games.render_row._gestapeld and games.render_row.uitleg.width() > 400
      and games.render_row.uitleg.height() <= 3 * games.render_row.uitleg.fontMetrics().lineSpacing(),
      f"Gaming: 'Game render size' has its choices under the text at the normal width "
      f"(text {games.render_row.uitleg.width()} x {games.render_row.uitleg.height()} px)")
window.hide()
games.render_choices.knoppen["performance"].click()
settle()
check(bi._VB.get("scope_render") == "performance" and "-w 960 -h 600 -F fsr" in games.options_row.uitleg.text()
      and "Copy the launch options" in games.melding.tekst.text(),
      "Gaming: a render size is saved and the launch options follow it")
games.options_copy.click()
check(_QApp.clipboard().text() == games.scope["options"] and games.melding.tekst.text() == "Copied",
      "Gaming: Copy puts the launch options on the clipboard")
games.layer_button.click()
settle()
check(bi._VB.get("gamescope_layer") is True and not games.layer_row.isVisibleTo(games)
      and "is installed" in games.melding.tekst.text(),
      "Gaming: Install adds the gamescope add-on, and the row goes away")
bi._VB["steam_kind"] = "native"
games.ververs()
settle()
check("bugos-scope -- %command%" in games.options_row.uitleg.text(), "Gaming: Steam that sees /usr/bin gets bugos-scope")
bi._VB["steam_kind"] = ""
games.ververs()
settle()
check(not games.scope_card.isVisibleTo(games) and not games.scope_title.isVisibleTo(games),
      "Gaming: no Steam: no gamescope card")
games.show_scope(None)
check(not games.scope_card.isVisibleTo(games), "Gaming: nothing known: no gamescope card")

# ============================================================================== performance overlay ===
# Settings > Apps and gaming > Gaming: the "FPS counter ready at once" row is replaced by the overlay level (Off, FPS,
# Basic, Detailed, Custom), its position and the keyboard shortcut; every choice runs 'bugos-game-mode overlay ...'.
import bugos_config_meer as bm  # noqa: E402
import bugos_settings_systeem as sys_mod  # noqa: E402

games.ververs()
settle()
labels = " ".join(w.text() for w in games.findChildren(QLabel))
check("FPS counter ready at once" not in labels and ("bugos-game-mode", ("fps",)) not in games.schakels,
      "Overlay: the old 'FPS counter ready at once' switch is gone")
check(any(r.titel.text() == "Game mode" and r.uitleg.text() == "Full power, quiet notifications and the performance overlay."
          for r in games.findChildren(mod.Rij)),
      "Overlay: Game mode's subtitle names the performance overlay (one line)")
check(games.overlay_row.titel.text() == "Performance overlay"
      and [b.text() for b in games.overlay_choices.knoppen.values()] == ["Off", "FPS", "Basic", "Detailed", "Custom"]
      and games.overlay_choices.knoppen["fps"].isChecked(),
      "Overlay: levels Off, FPS, Basic, Detailed, Custom; FPS by default")
check(not games.overlay_choices.knoppen["custom"].isVisibleTo(games),
      "Overlay: Custom is hidden without the user's own MangoHud.conf")
check(games.position_row.isVisibleTo(games) and games.position_choices.knoppen["top-left"].isChecked()
      and [b.text() for b in games.position_choices.knoppen.values()] == ["Top left", "Top right", "Bottom left",
                                                                          "Bottom right"],
      "Overlay: Position (four corners, top left by default) is shown while the overlay is on")
chip = games.shortcut_row.findChild(sys_mod.Chip)
check(games.shortcut_row.titel.text() == "Keyboard shortcut" and chip is not None and chip.text() == "Win + Alt + F"
      and games.shortcut_row.uitleg.text() == "Show or hide in games",
      "Overlay: the keyboard shortcut row shows Win + Alt + F")
check(("spel", ("Prestatie-overlay", "Performance overlay"), sys_mod.OVERLAY_SHORTCUT) in bm.SNELTOETSEN,
      "Overlay: the shortcut is listed on Settings > Keyboard too (bugos_config_meer.SNELTOETSEN)")
games.overlay_choices.knoppen["off"].click()
settle()
check(bi._VB.get("overlay") == "off" and not games.position_row.isVisibleTo(games)
      and not games.shortcut_row.isVisibleTo(games),
      "Overlay: Off hides Position and the shortcut")
games.overlay_choices.knoppen["detailed"].click()
settle()
check(bi._VB.get("overlay") == "detailed" and games.position_row.isVisibleTo(games), "Overlay: Detailed shows Position again")
bi._VB["overlay_custom"] = True
games.ververs()
settle()
check(games.overlay_choices.knoppen["custom"].isVisibleTo(games), "Overlay: Custom shows with the user's own MangoHud.conf")
bi._VB["overlay_sign_in"] = True
games.overlay_choices.knoppen["basic"].click()
settle()
check(games.melding.tekst.text() == "Sign in again once to use the performance overlay.",
      "Overlay: the first time, one line says to sign in again once")
bi._VB.pop("overlay_sign_in")
bi._VB.pop("overlay_custom")

# The real computer: a fake bugos-game-mode on PATH that writes down what it was asked.
fake_bin = TMP / "fake-bin"
fake_bin.mkdir(exist_ok=True)
calls_log = TMP / "game-mode-calls"
state = TMP / "game-mode-state"
(fake_bin / "bugos-game-mode").write_text(f"""#!/usr/bin/bash
echo "$*" >>"{calls_log}"
[ -e "{state}/fail" ] && exit 1
case "$1 $2" in
"overlay status") cat "{state}/level" 2>/dev/null || echo fps ;;
"overlay position")
    if [ "$3" = status ]; then cat "{state}/position" 2>/dev/null || echo top-left; else echo "$3" >"{state}/position"; fi ;;
overlay\\ *) echo "$2" >"{state}/level"; [ -e "{state}/sign-in" ] && echo sign-in-needed ;;
*) echo uit ;;
esac
exit 0
""", encoding="utf-8")
(fake_bin / "bugos-game-mode").chmod(0o755)
state.mkdir(exist_ok=True)
old_path = os.environ["PATH"]
os.environ["PATH"] = f"{fake_bin}:{old_path}"
user_conf = TMP / "config" / "MangoHud" / "MangoHud.conf"
with Real():
    check(sys_mod.overlay_status() == ("fps", "top-left", False), "Overlay: status is read from bugos-game-mode")
    games.show_overlay(sys_mod.overlay_status())
    calls_log.write_text("", encoding="utf-8")
    games.overlay_choices.knoppen["basic"].click()
    settle()
    check("overlay basic" in calls_log.read_text().splitlines() and games.overlay_choices.knoppen["basic"].isChecked(),
          f"Overlay: choosing Basic runs 'bugos-game-mode overlay basic' ({calls_log.read_text().split()})")
    games.position_choices.knoppen["bottom-right"].click()
    settle()
    check("overlay position bottom-right" in calls_log.read_text().splitlines()
          and games.position_choices.knoppen["bottom-right"].isChecked(),
          "Overlay: choosing Bottom right runs 'bugos-game-mode overlay position bottom-right'")
    (state / "sign-in").touch()
    games.overlay_choices.knoppen["detailed"].click()
    settle()
    check(games.melding.tekst.text() == "Sign in again once to use the performance overlay.",
          "Overlay: 'sign-in-needed' from bugos-game-mode gives the one-line sign-in message")
    (state / "sign-in").unlink()
    (state / "fail").touch()
    games.overlay_choices.knoppen["off"].click()
    settle()
    check(games.melding.tekst.text() == "Couldn't save the setting." and not games.overlay_choices.isEnabled()
          and games.overlay_choices.knoppen["detailed"].isChecked(),
          "Overlay: bugos-game-mode fails: 'Couldn't save the setting.' and no choice that did not happen")
    (state / "fail").unlink()
    check(not sys_mod.overlay_custom_available(), "Overlay: no ~/.config/MangoHud/MangoHud.conf: no Custom")
    user_conf.parent.mkdir(parents=True, exist_ok=True)
    user_conf.write_text("fps\\nposition=top-right\\n", encoding="utf-8")
    games.ververs()
    settle()
    check(sys_mod.overlay_custom_available() and games.overlay_choices.knoppen["custom"].isVisibleTo(games)
          and games.overlay_choices.isEnabled(),
          "Overlay: with ~/.config/MangoHud/MangoHud.conf, Custom is offered")
    games.overlay_choices.knoppen["custom"].click()
    settle()
    check("overlay custom" in calls_log.read_text().splitlines(), "Overlay: choosing Custom runs 'overlay custom'")
    user_conf.unlink()
    (state / "level").write_text("nonsense\\n", encoding="utf-8")
    check(sys_mod.overlay_status() is None, "Overlay: an answer that is not a level counts as unreadable")
os.environ["PATH"] = old_path

# ------------------------------------------------------------------------- game mode and HDR per game (Recent games)
import bugos_game_profiles as gp  # noqa: E402
import bugos_settings_onderdelen as _parts  # noqa: E402

window.ga_naar("spelen")
games.ververs()
settle()
rows = games.game_rows
check(games.games_card.isVisibleTo(games) and list(rows) == ["steam:394360", "steam:1091420", "steam:1086940"]
      and rows["steam:394360"][0].titel.text() == "Hearts of Iron IV",
      "Recent games: the games played, last played first")
check(games.games_auto.isChecked() and games.games_auto_row.badge is not None,
      "Recent games: 'Turn on with games' is on by default, with a Beta label")
check(rows["steam:1091420"][0].uitleg.text() == "Game mode: Always on · HDR: Default",
      f"Recent games: a game's choices in one line ({rows['steam:1091420'][0].uitleg.text()!r})")
menu = games.game_menu("steam:394360")
values = [a.data() for a in menu.actions() if a.data()]
check(values == ["game_mode:auto", "game_mode:on", "game_mode:off", "hdr:default", "hdr:on", "hdr:off"]
      and [a.data() for a in menu.actions() if a.isChecked()] == ["game_mode:auto", "hdr:default"],
      "Recent games: Options has Game mode (Automatic, Always on, Off) and HDR (Default, On, Off), the current checked")
next(a for a in menu.actions() if a.data() == "hdr:on").trigger()
settle()
check(gp.profile(gp.load(), "steam:394360")["hdr"] == "on"
      and games.game_rows["steam:394360"][0].uitleg.text() == "Game mode: Automatic · HDR: On",
      "Recent games: choosing HDR On saves it and the row says so")
next(a for a in games.game_menu("steam:394360").actions() if a.data() == "game_mode:off").trigger()
settle()
check(gp.profile(gp.load(), "steam:394360") == {"game_mode": "off", "hdr": "on"},
      "Recent games: choosing game mode Off saves it")
games.games_auto.click()
settle()
check(gp.load()["auto"] is False and games.deps.lines["gaming-recent-games-auto"].isVisibleTo(games),
      "Recent games: 'Turn on with games' off is saved, and the list says only Always on turns game mode on")
games.games_auto.click()
settle()
# A computer without an HDR screen: no HDR choice per game at all, and the journal says why.
log_file = TMP / "settings-hidden.log"
os.environ["BUGOS_SETTINGS_LOG"] = str(log_file)
_parts._hidden_logged.clear()
games.show_hdr_games(({"HDMI-A-1": hdr.ScreenColor("HDMI-A-1", True, False, False, None, False, None)}, False))
settle()
check(not games.hdr_present and "HDR" not in games.game_rows["steam:394360"][0].uitleg.text()
      and not any((a.data() or "").startswith("hdr:") for a in games.game_menu("steam:394360").actions()),
      "Recent games: without an HDR screen, HDR is not offered per game")
check("Gaming > Recent games > HDR hidden: no screen that is on can do HDR" in log_file.read_text(),
      "Recent games: why HDR per game is hidden goes to the journal")
os.environ.pop("BUGOS_SETTINGS_LOG", None)
games.ververs()
settle()
bi._VB["game_profiles"] = {"auto": True, "games": {}}
games.ververs()
settle()
check(not games.games_card.isVisibleTo(games) and not games.games_title.isVisibleTo(games),
      "Recent games: nothing played yet: the section is not there")
bi._VB.pop("game_profiles", None)

window.close()
print()
print("All OK" if not failures else f"{failures} FAILED")
sys.exit(1 if failures else 0)
