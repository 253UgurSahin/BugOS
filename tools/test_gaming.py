#!/usr/bin/env python3
"""Tests for game mode 2.0 and its gaming extras (docs/GAME_MODE.md). Nothing on your computer changes.

  - bugos-scope: the gamescope flags from the screen as kscreen-doctor -j describes it (resolution, refresh rate,
    HDR, VRR, a turned screen), render presets, options and environment variables, the Steam overlay fix, the game
    alone when gamescope is missing or already running, and the script itself with a fake kscreen-doctor/gamescope;
  - bugos-game-mode-helper: on a private D-Bus with a fake KWin (Night Light), screen saver and power management, and
    a fake systemd-inhibit: it asks each for an inhibit, keeps holding them, asks KWin again when KWin restarts, and
    ends (with its logind inhibitor) on SIGTERM;
  - the 'Steam Big Picture' start menu entry: only there when Steam is installed (TryExec in bugos-start-data).

The pausing and restoring of bugos-game-mode itself is in tools/test_game_mode.sh.

Usage:  python3 tools/test_gaming.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
PYTHON = SYSTEM / "usr/lib/bugos/python"
sys.path.insert(0, str(PYTHON))
os.environ["BUGOS_PYTHON"] = str(PYTHON)

import bugos_scope as bs

TMP = Path(tempfile.mkdtemp(prefix="bugos-gaming-test-"))
errors = 0


def check(ok: bool, what: str) -> None:
    global errors
    print(("OK    " if ok else "FAIL  ") + what)
    if not ok:
        errors += 1


def fake(folder: Path, name: str, body: str) -> None:
    p = folder / name
    p.write_text("#!/usr/bin/bash\n" + body + "\n", encoding="utf-8")
    p.chmod(0o755)


# The owner's screen as kscreen-doctor -j shows it: 5120x2160 at 165 Hz, HDR on, VRR automatic. Next to it a
# 1080p screen turned a quarter (portrait), not the main one. And a screen that is off.
def output(oid: int, name: str, w: int, h: int, hz: float, *, priority: int, rotation: int = 1, enabled: bool = True,
           hdr: bool | None = None, vrr: int | None = None) -> dict:
    o = {"id": oid, "name": name, "type": 14, "connected": True, "enabled": enabled, "priority": priority,
         "rotation": rotation, "scale": 1.5, "pos": {"x": 0, "y": 0}, "currentModeId": f"{oid}-1",
         "modes": [{"id": f"{oid}-0", "name": "1920x1080@60", "refreshRate": 60.0,
                    "size": {"width": 1920, "height": 1080}},
                   {"id": f"{oid}-1", "name": f"{w}x{h}@{round(hz)}", "refreshRate": hz,
                    "size": {"width": w, "height": h}}]}
    if hdr is not None:     # libkscreen only writes "hdr" when the screen can do HDR, "vrrPolicy" when it can do VRR
        o["hdr"] = hdr
        o["sdr-brightness"] = 200
    if vrr is not None:
        o["vrrPolicy"] = vrr
    return o


OLED = output(1, "DP-1", 5120, 2160, 164.999, priority=1, hdr=True, vrr=2)
SIDE = output(2, "HDMI-A-1", 1920, 1080, 60.0, priority=2, rotation=2, hdr=False, vrr=0)
OFF = output(3, "DP-2", 2560, 1440, 144.0, priority=3, enabled=False)
DOC = {"outputs": [SIDE, OFF, OLED], "screen": {}, "features": 3}

# ---------------------------------------------------------------------------------------------- bugos-scope: pure
main = bs.pick_screen(DOC)
check(main is not None and (main.name, main.width, main.height, round(main.refresh), main.hdr, main.vrr)
      == ("DP-1", 5120, 2160, 165, True, True),
      f"scope: the main screen (priority 1), its current mode, HDR on, VRR automatic = on ({main})")
never = {"outputs": [dict(SIDE, priority=1), dict(OLED, priority=0)]}
check(bs.pick_screen(never).name == "DP-1",
      f"scope: B207: screens that were never changed count from 0: the one with 0 is the main one ({bs.pick_screen(never).name})")
side = bs.pick_screen(DOC, "HDMI-A-1")
check(side is not None and (side.width, side.height, side.hdr, side.vrr) == (1080, 1920, False, False),
      f"scope: --output picks that screen; turned a quarter: width and height swap; VRR 'never' is off ({side})")
check(bs.pick_screen(DOC, "DP-2").name == "DP-1", "scope: a screen that is off is never picked (the main one then)")
check(bs.pick_screen({}) is None and bs.pick_screen({"outputs": "rubbish"}) is None
      and bs.pick_screen({"outputs": [{"enabled": True, "currentModeId": "9", "modes": []}]}) is None,
      "scope: no screen, rubbish or a mode that is not there: no screen (and no crash)")
plain = bs.pick_screen({"outputs": [output(1, "eDP-1", 1920, 1200, 60.0, priority=1)]})
check(plain is not None and not plain.hdr and not plain.vrr,
      "scope: a screen that cannot do HDR or VRR (no 'hdr'/'vrrPolicy' in the JSON): both off")
half = bs.pick_screen({"outputs": [dict(output(1, "DP-1", 2560, 1440, 144.0, priority=1, hdr=True), wcg=False)]})
check(half is not None and not half.hdr,
      "scope: HDR on without wide colour gamut (only half on, not what KDE calls HDR) is not HDR for gamescope")
always = bs.pick_screen({"outputs": [output(1, "DP-1", 2560, 1440, 144.0, priority=1, vrr=1)]})
check(always is not None and always.vrr, "scope: VRR 'always' is on")

opts, game = bs.parse(["--", "/steam/reaper", "SteamLaunch", "--", "game.exe"], {})
args = bs.gamescope_args(main, opts)
check(args == ["-W", "5120", "-H", "2160", "-r", "165", "--adaptive-sync", "--hdr-enabled", "-f"],
      f"scope: the flags for the OLED: -W -H -r, adaptive sync, HDR, fullscreen ({args})")
check(game == ["/steam/reaper", "SteamLaunch", "--", "game.exe"],
      "scope: everything after the first '--' is the game, also a '--' of its own")
args = bs.gamescope_args(main, bs.parse([], {"BUGOS_SCOPE_RENDER": "3440x1440"})[0])
check(args[6:12] == ["-w", "3440", "-h", "1440", "-F", "fsr"],
      f"scope: BUGOS_SCOPE_RENDER=3440x1440 renders lower and scales up with FSR ({args})")
check(bs.render_size("quality", 5120, 2160) == (3414, 1440) and bs.render_size("performance", 5120, 2160) == (2560, 1080)
      and bs.render_size("balanced", 5120, 2160) == (3012, 1270) and bs.render_size("50%", 5120, 2160) == (2560, 1080),
      "scope: presets (FSR ratios 1.5, 1.7, 2) and percentages, rounded to even sizes")
check(bs.render_size("", 5120, 2160) is None and bs.render_size("100%", 5120, 2160) is None
      and bs.render_size("5120x2160", 5120, 2160) is None and bs.render_size("native", 5120, 2160) is None,
      "scope: no render size, 100 % or the screen's own size: nothing to scale")
for wrong in ("huge", "3440*1440", "5%", "x1440"):
    try:
        bs.render_size(wrong, 5120, 2160)
        check(False, f"scope: '{wrong}' is not a render size")
    except bs.UsageError:
        pass
opts, _ = bs.parse(["--render", "performance", "--no-hdr", "--fps=120", "--output", "HDMI-A-1", "--", "g"],
                   {"BUGOS_SCOPE_RENDER": "quality", "BUGOS_SCOPE_VRR": "0", "BUGOS_SCOPE_ARGS": "--mangoapp -e"})
args = bs.gamescope_args(main, opts)
check(opts.render == "performance" and opts.output == "HDMI-A-1" and opts.fps == 120
      and "--hdr-enabled" not in args and "--adaptive-sync" not in args
      and args[-4:] == ["--framerate-limit", "120", "-f", "--mangoapp"] and "-e" not in args,
      f"scope: options win over the environment; --no-hdr, VRR=0, a frame limit, extra args (never -e) ({args})")
args = bs.gamescope_args(plain, bs.parse(["--hdr", "--vrr"], {})[0])
check("--hdr-enabled" in args and "--adaptive-sync" in args, "scope: --hdr/--vrr switch them on by hand")
args = bs.gamescope_args(None, bs.parse([], {"BUGOS_SCOPE_RENDER": "1280x720"})[0])
check(args == ["-w", "1280", "-h", "720", "-F", "fsr", "-f"],
      f"scope: without the screen (kscreen-doctor failed): no -W/-H/-r, only what was asked ({args})")
# BUGOS_SCOPE_ARGS with an unbalanced quote (it lives in environment.d, so it reaches every game): ignored with a
# warning, never a traceback that keeps the game from starting.
try:
    opts, game = bs.parse(["--", "g"], {"BUGOS_SCOPE_ARGS": '--foo "bar'})
    check(opts.extra == [] and game == ["g"] and any("BUGOS_SCOPE_ARGS" in w for w in opts.warnings),
          f"scope: BUGOS_SCOPE_ARGS with an unbalanced quote is ignored, with a warning ({opts.warnings})")
except ValueError as error:
    check(False, f"scope: BUGOS_SCOPE_ARGS with an unbalanced quote must not raise ({error!r})")
# B181: the same for the other settings that live there. A wrong render size stopped every game, without a word.
for name, wrong in (("BUGOS_SCOPE_RENDER", "67"), ("BUGOS_SCOPE_RENDER", "high"), ("BUGOS_SCOPE_FPS", "inf")):
    try:
        opts, game = bs.parse(["--", "g"], {name: wrong})
        run, _ = bs.build(game, opts, main, {}, "/usr/bin/gamescope")
        check(run[-1] == "g" and "-w" not in run and (opts.fps, opts.render) == (0, "")
              and (any(name in w for w in opts.warnings) or name == "BUGOS_SCOPE_FPS"),
              f"B181: scope: {name}={wrong} is ignored and the game starts ({opts.warnings})")
    except Exception as error:  # noqa: BLE001
        check(False, f"B181: scope: {name}={wrong} must not keep the game from starting ({error!r})")
for bad in (["--render"], ["--fps", "lots"], ["--whatever"]):
    try:
        bs.parse(bad, {})
        check(False, f"scope: {bad} is a usage error")
    except bs.UsageError:
        pass

env = {"LD_PRELOAD": "/s/gameoverlayrenderer.so", "PATH": "/usr/bin"}
run, run_env = bs.build(["%game%", "-x"], bs.parse([], {})[0], main, env, "/usr/bin/gamescope")
check(run[0] == "/usr/bin/gamescope" and run[run.index("--") + 1:] == ["env", "LD_PRELOAD=/s/gameoverlayrenderer.so",
                                                                       "%game%", "-x"]
      and "LD_PRELOAD" not in run_env and env["LD_PRELOAD"],
      "scope: Steam's overlay (LD_PRELOAD) goes to the game, not to gamescope (overlay and Steam Input keep working)")
run, run_env = bs.build(["%game%"], bs.parse([], {})[0], main, env, None)
check(run == ["%game%"] and run_env.get("LD_PRELOAD"), "scope: without gamescope: the game alone, as it was")
run, _ = bs.build(["%game%"], bs.parse([], {})[0], main, {"GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0"},
                  "/usr/bin/gamescope")
check(run == ["%game%"], "scope: already inside gamescope (Console mode): no gamescope in gamescope")
run, _ = bs.build(["%game%"], bs.parse([], {"BUGOS_SCOPE_OFF": "1"})[0], main, {}, "/usr/bin/gamescope")
check(run == ["%game%"], "scope: BUGOS_SCOPE_OFF=1: the game alone")
check(bs.steam_launch_options(main, bs.parse(["--render", "3440x1440"], {})[0])
      == "gamescope -W 5120 -H 2160 -r 165 -w 3440 -h 1440 -F fsr --adaptive-sync --hdr-enabled -f -- %command%",
      "scope: --steam-options gives the line for Steam from Flathub")

# ------------------------------------------------------------------------------------- bugos-scope: the script
bin_dir = TMP / "bin"
bin_dir.mkdir()
(TMP / "screens.json").write_text(json.dumps(DOC), encoding="utf-8")
fake(bin_dir, "kscreen-doctor", f'[ "$1" = -j ] && cat "{TMP}/screens.json"')
fake(bin_dir, "gamescope", f'printf "%s\\n" "$@" >"{TMP}/gamescope.args"; env >"{TMP}/gamescope.env"')
fake(bin_dir, "the-game", f'printf "%s\\n" "$@" >"{TMP}/game.args"; echo "LD_PRELOAD=$LD_PRELOAD" >>"{TMP}/game.args"')
SCOPE = SYSTEM / "usr/bin/bugos-scope"
clean_path = os.pathsep.join([str(bin_dir), "/usr/bin", "/bin"])


def scope(*args: str, path: str = clean_path, **extra: str) -> subprocess.CompletedProcess:
    env = {"PATH": path, "BUGOS_PYTHON": str(PYTHON), "LC_ALL": "C.UTF-8", "HOME": str(TMP), **extra}
    return subprocess.run([sys.executable, str(SCOPE), *args], capture_output=True, text=True, env=env, timeout=60,
                          check=False)


r = scope("--", "the-game", "--fullscreen", LD_PRELOAD="/nothing/overlay.so")
got = (TMP / "gamescope.args").read_text().split("\n") if (TMP / "gamescope.args").exists() else []
check(r.returncode == 0 and got[:9] == ["-W", "5120", "-H", "2160", "-r", "165", "--adaptive-sync", "--hdr-enabled", "-f"]
      and got[9:13] == ["--", "env", "LD_PRELOAD=/nothing/overlay.so", "the-game"],
      f"bugos-scope -- %command%: runs gamescope with the screen's flags and the game behind '--' ({got[:13]})")
check("LD_PRELOAD=" not in (TMP / "gamescope.env").read_text() if (TMP / "gamescope.env").exists() else False,
      "bugos-scope: gamescope itself runs without Steam's LD_PRELOAD")
nogs = TMP / "nogs"
nogs.mkdir()
for f in ("kscreen-doctor", "the-game"):
    shutil.copy(bin_dir / f, nogs / f)
r = scope("--", "the-game", "--fullscreen", path=os.pathsep.join([str(nogs), "/usr/bin", "/bin"]))
check(r.returncode == 0 and (TMP / "game.args").read_text().startswith("--fullscreen\n"),
      f"bugos-scope without gamescope: the game runs directly ({r.stderr.strip()})")
r = scope("--dry-run", "--render", "quality", "--", "the-game")
check(r.returncode == 0 and "-w 3414 -h 1440 -F fsr" in r.stdout, f"bugos-scope --dry-run shows the command ({r.stdout.strip()})")
r = scope("--dry-run", "--", "the-game", BUGOS_SCOPE_ARGS='--foo "bar')
check(r.returncode == 0 and "gamescope -W 5120" in r.stdout and r.stdout.strip().endswith("the-game")
      and "Traceback" not in r.stderr and "BUGOS_SCOPE_ARGS" in r.stderr,
      f"bugos-scope: an unbalanced quote in BUGOS_SCOPE_ARGS is ignored with a warning, the game still runs ({r.stderr.strip()[-80:]})")
r = scope("--steam-options")
check(r.returncode == 0 and r.stdout.strip().endswith("-f -- %command%") and r.stdout.startswith("gamescope -W 5120"),
      f"bugos-scope --steam-options ({r.stdout.strip()})")
r = scope("--bogus", "--", "the-game")
check(r.returncode == 2 and "--render" in r.stderr, "bugos-scope: a wrong option says how to use it (code 2)")
r = scope("--help")
check(r.returncode == 0 and "%command%" in r.stdout, "bugos-scope --help")
r = scope()
check(r.returncode == 2, "bugos-scope without a game: code 2")

# --------------------------------------------------------------------- the helper, on a private D-Bus session
FAKE_SERVICES = r'''
import sys
from PySide6.QtCore import QCoreApplication, QObject, Slot, ClassInfo
from PySide6.QtDBus import QDBusConnection
log = open(sys.argv[1], "a", buffering=1)
which = sys.argv[2:]

@ClassInfo({"D-Bus Interface": "org.kde.KWin.NightLight"})
class NightLight(QObject):
    @Slot(result=int)
    def inhibit(self):
        log.write("nightlight inhibit\n")
        return 7

@ClassInfo({"D-Bus Interface": "org.freedesktop.ScreenSaver"})
class ScreenSaver(QObject):
    @Slot(str, str, result=int)
    def Inhibit(self, app, why):
        log.write(f"screensaver Inhibit {app}|{why}\n")
        return 8

@ClassInfo({"D-Bus Interface": "org.freedesktop.PowerManagement.Inhibit"})
class Power(QObject):
    @Slot(str, str, result=int)
    def Inhibit(self, app, why):
        log.write(f"power Inhibit {app}|{why}\n")
        return 9

app = QCoreApplication(sys.argv)
bus = QDBusConnection.sessionBus()
objects = []
opt = QDBusConnection.RegisterOption.ExportAllSlots
if "kwin" in which:
    objects.append(NightLight())
    bus.registerObject("/org/kde/KWin/NightLight", objects[-1], opt)
    bus.registerService("org.kde.KWin")
if "rest" in which:
    objects.append(ScreenSaver())
    bus.registerObject("/org/freedesktop/ScreenSaver", objects[-1], opt)
    bus.registerService("org.freedesktop.ScreenSaver")
    objects.append(Power())
    bus.registerObject("/org/freedesktop/PowerManagement/Inhibit", objects[-1], opt)
    bus.registerService("org.freedesktop.PowerManagement.Inhibit")
log.write("ready\n")
app.exec()
'''


def wait_for(cond, seconds: float = 10.0) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return cond()


def lines(p: Path) -> list[str]:
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


if not shutil.which("dbus-daemon"):
    print("(skipped: the helper test needs dbus-daemon)")
else:
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    address = daemon.stdout.readline().strip()
    (TMP / "fake.py").write_text(FAKE_SERVICES, encoding="utf-8")
    calls = TMP / "calls.log"
    hbin = TMP / "hbin"
    hbin.mkdir()
    fake(hbin, "systemd-inhibit", f'echo "$*" >>"{TMP}/inhibit.log"; exec "${{@: -2:1}}" "${{@: -1}}"')
    env = {**os.environ, "DBUS_SESSION_BUS_ADDRESS": address, "QT_QPA_PLATFORM": "offscreen", "LC_ALL": "C.UTF-8",
           "LANGUAGE": "", "PATH": os.pathsep.join([str(hbin), os.environ.get("PATH", "")])}
    kwin = subprocess.Popen([sys.executable, str(TMP / "fake.py"), str(calls), "kwin", "rest"], env=env)
    wait_for(lambda: "ready" in lines(calls))
    helper = subprocess.Popen([sys.executable, str(SYSTEM / "usr/libexec/bugos-game-mode-helper")], env=env,
                              stderr=subprocess.PIPE, text=True)
    held = wait_for(lambda: {"nightlight inhibit", "screensaver Inhibit BugOS|Game mode is on",
                             "power Inhibit BugOS|Game mode is on"} <= set(lines(calls)))
    check(held, f"helper: asks KWin to hold Night Light off, and the screen saver and power management for an inhibit "
                f"({lines(calls)})")
    # B268: only 'idle'. logind refuses every sleep while someone blocks 'sleep' itself, also the one you ask for: closing the
    # laptop, the power button, Start > Sleep.
    check(wait_for(lambda: bool(lines(TMP / "inhibit.log")))
          and "--what=idle --who=BugOS game mode --why=Game mode is on --mode=block" in lines(TMP / "inhibit.log")[0],
          f"helper: holds a logind inhibitor named 'BugOS game mode' for idle, not for a sleep that you ask for "
          f"({lines(TMP / 'inhibit.log')})")
    time.sleep(1.0)
    check(helper.poll() is None, "helper: keeps running (the inhibits belong to its D-Bus connection)")
    # KWin restarts while game mode is on: then the helper asks again.
    kwin.terminate()
    kwin.wait(10)
    kwin = subprocess.Popen([sys.executable, str(TMP / "fake.py"), str(calls), "kwin"], env=env)
    check(wait_for(lambda: lines(calls).count("nightlight inhibit") >= 2),
          "helper: KWin restarted: Night Light is held off again")
    sleeper = subprocess.run(["pgrep", "-f", "sleep infinity", "-P", str(helper.pid)], capture_output=True, text=True,
                             check=False).stdout.split()
    helper.send_signal(signal.SIGTERM)
    try:
        code = helper.wait(10)
    except subprocess.TimeoutExpired:
        helper.kill()
        code = None
    check(code == 0, f"helper: SIGTERM (game mode off) ends it at once (code {code})")
    check(wait_for(lambda: subprocess.run(["pgrep", "-f", "sleep infinity", "-P", str(helper.pid)],
                                          capture_output=True, check=False).returncode != 0, 5),
          f"helper: its logind inhibitor ends with it ({sleeper})")
    log_text = helper.stderr.read()
    check("night-light: held" in log_text and "idle: held" in log_text, "helper: says in the journal what it holds")
    # No KWin, no screen saver (another desktop, or very early): it still runs and holds what it can.
    calls.unlink()
    kwin.terminate()
    kwin.wait(10)
    helper = subprocess.Popen([sys.executable, str(SYSTEM / "usr/libexec/bugos-game-mode-helper")], env=env,
                              stderr=subprocess.PIPE, text=True)
    time.sleep(2.0)
    check(helper.poll() is None, "helper: without KWin and the screen saver it keeps running (idle is still held)")
    kwin = subprocess.Popen([sys.executable, str(TMP / "fake.py"), str(calls), "kwin"], env=env)
    check(wait_for(lambda: "nightlight inhibit" in lines(calls)), "helper: KWin that appears later gets the inhibit too")
    helper.terminate()
    helper.wait(10)
    kwin.terminate()
    kwin.wait(10)
    daemon.terminate()
    daemon.wait(10)

# ------------------------------------------------------------------------ Steam Big Picture in the start menu
loader = importlib.machinery.SourceFileLoader("bugos_start_data_gaming", str(SYSTEM / "usr/bin/bugos-start-data"))
sd = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(sd)
BIG = SYSTEM / "usr/share/applications/bugos-steam-big-picture.desktop"
text = BIG.read_text(encoding="utf-8")
check("Exec=flatpak run com.valvesoftware.Steam -gamepadui" in text
      and "TryExec=/var/lib/flatpak/exports/bin/com.valvesoftware.Steam" in text
      and "Icon=com.valvesoftware.Steam" in text and "Categories=Game;" in text,
      "Big Picture: Steam from Flathub with -gamepadui, Steam's own icon, only with Steam (TryExec)")
apps = TMP / "applications"
apps.mkdir()
fake_steam = TMP / "exports/bin/com.valvesoftware.Steam"
(apps / "big.desktop").write_text(text.replace("/var/lib/flatpak/exports/bin/com.valvesoftware.Steam", str(fake_steam)),
                                  encoding="utf-8")
check(sd.lees_desktop(apps / "big.desktop") is None, "Big Picture: not in the start menu while Steam is not installed")
fake_steam.parent.mkdir(parents=True)
fake(fake_steam.parent, fake_steam.name, "exit 0")
entry = sd.lees_desktop(apps / "big.desktop")
check(entry is not None and entry["naam"] == "Steam Big Picture" and entry["icoon"] == "com.valvesoftware.Steam",
      f"Big Picture: in the start menu once Steam is installed ({entry and entry['naam']})")
(apps / "tool.desktop").write_text("[Desktop Entry]\nType=Application\nName=Tool\nExec=tool\nTryExec=no-such-tool-xyz\n",
                                   encoding="utf-8")
(apps / "sh.desktop").write_text("[Desktop Entry]\nType=Application\nName=Shell\nExec=sh\nTryExec=sh\n", encoding="utf-8")
check(sd.lees_desktop(apps / "tool.desktop") is None and sd.lees_desktop(apps / "sh.desktop") is not None,
      "start menu: TryExec by name looks in PATH (missing: hidden; there: shown)")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("All good." if not errors else f"{errors} error(s).")
sys.exit(1 if errors else 0)
