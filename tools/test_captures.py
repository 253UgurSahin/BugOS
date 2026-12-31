#!/usr/bin/env python3
"""Tests for Captures (Settings > Apps and gaming > Captures, Win+Alt+G, Win+Alt+R).

1. bugos_captures: the settings file (missing, broken, unknown keys), when the replay buffer runs, the folder (EN and
   NL, user-dirs.dirs), names and clashes, gpu-screen-recorder's own names, '--info' for AMD, Intel, Nvidia and no
   encoder, and the command line: always the portal, never '-w screen' (gsr-kms-server), RAM by default (disk when
   chosen or when the buffer would not fit), the restore token.
2. The service /usr/libexec/bugos-captures on a private session bus (dbus-run-session), with a fake
   gpu-screen-recorder, a fake notification server, a fake file manager and tray watcher, and a fake system bus with
   UPower and logind: the probe start, game mode, Win+Alt+G ('Clip saved' with its thumbnail, category
   x-bugos.capture, Open and Show in folder), Win+Alt+R inside the replay session and on its own (tray icon), a full
   disk and a captures folder that is gone (never 'saved', one message with the reason), a recording that goes on
   when the charger goes out, game mode ends or a setting changes, battery,
   sleep (the logind delay lock only while a recorder runs), a cancelled screen chooser, three quick crashes and
   crashes far apart, the reasons when nothing is saved, the save hook (rename, thumbnail, only files in the folder;
   'Recording saved' with its length when the hook calls back after the recorder is gone), the command line tool,
   and stopping when idle.
3. The Settings page in preview mode: in Apps and gaming between Gaming and Graphics card, found by search, its rows,
   what it saves (also 'Store the replay in'), its status lines, a switch that cannot race itself, and one name per
   shortcut across the page, Settings > Keyboard and the .desktop actions.
4. The files: the user unit, the D-Bus service, the .desktop file (desktop-file-validate), the Containerfile stage
   (pinned, verified, fails loudly, only the recorder, no file capabilities), the sha256 file, the licence, NOTICE.md
   and the Task Manager names.

The D-Bus part needs a python with python3-gi (BUGOS_GI_PYTHON, else this one or /usr/bin/python3.12 when it has gi)
and dbus-run-session. Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_captures.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import atexit
import json
import os
import re
import signal
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files/usr/lib/bugos/python"
DAEMON = ROOT / "system_files/usr/libexec/bugos-captures"
HOOK = ROOT / "system_files/usr/libexec/bugos-captures-saved"
CLI = ROOT / "system_files/usr/bin/bugos-captures"
sys.dont_write_bytecode = True

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


AMD_INFO = """section=system_info
display_server|wayland
supports_app_audio|yes
gsr_version|5.12.3
section=gpu_info
vendor|amd
card_path|/dev/dri/card1
section=video_codecs
h264
hevc
hevc_hdr
hevc_10bit
av1
av1_hdr
av1_10bit
section=image_formats
jpeg
png
section=capture_options
window
region
focused
DP-1|5120x2160
HDMI-A-1|2560x1440
portal
"""
INTEL_INFO = AMD_INFO.replace("vendor|amd", "vendor|intel").replace("av1\nav1_hdr\nav1_10bit\n", "")
NVIDIA_INFO = AMD_INFO.replace("vendor|amd", "vendor|nvidia").replace("supports_app_audio|yes", "supports_app_audio|no")
SOFTWARE_INFO = """section=system_info
display_server|wayland
supports_app_audio|yes
gsr_version|5.12.3
section=gpu_info
vendor|amd
section=video_codecs
h264_software
section=capture_options
portal
"""


# =========================================================================================== 2. the service ===
# Runs in its own process: inside dbus-run-session, with a python that has gi (see the bottom of this file).

FAKE_GSR = r'''
import datetime, json, os, signal, subprocess, sys, time
D = os.environ["FAKE_GSR_DIR"]
def log(name, line):
    with open(os.path.join(D, name), "a") as f:
        f.write(line + "\n")
args = sys.argv[1:]
if args == ["--info"]:
    sys.stdout.write(open(os.path.join(D, "info.txt")).read())
    sys.exit(0)
log("argv.log", json.dumps(args))
with open(os.path.join(D, "pid"), "w") as f:
    f.write(str(os.getpid()))
def opt(name):
    return args[args.index(name) + 1] if name in args else None
if os.path.exists(os.path.join(D, "broken")):       # after a driver update: no video encoder, it ends at once
    print("gsr error: failed to open the video encoder", flush=True)
    sys.exit(1)
if os.path.exists(os.path.join(D, "deny")):
    time.sleep(0.2)
    print("gsr error: gsr_capture_portal_start: failed to setup ScreenCast session. Make sure you have selected a source", flush=True)
    sys.exit(60)
if os.path.exists(os.path.join(D, "hang")):
    # As gpu-screen-recorder 5.12.3 at an unanswered screen chooser: it waits for the portal without a timeout and
    # SIGINT does not get it out of that loop.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    while True:
        time.sleep(1)
token = opt("-portal-session-token-filepath")
if os.path.exists(os.path.join(D, "cancel")) and not os.path.exists(token):
    time.sleep(0.2)        # no saved permission: the chooser opens, and Cancel is clicked
    sys.exit(60)
if token and not os.path.exists(os.path.join(D, "notoken")):
    with open(token, "w") as f:      # the portal's restore token, saved after Start (KDE: 'remember')
        f.write("fake-restore-token")
replay = "-r" in args
hook, out, ro = opt("-sc"), opt("-o"), opt("-ro")
print("gsr info: gsr_capture_portal_start: pipewire negotiation finished", flush=True)
state = {"rec": "", "stop": False}
NO_SPACE = "to muxer, reason: No space left on device (-28)"
def say(line):
    os.write(1, (line + "\n").encode())
def full():          # the disk has no room: the file 'full' is there
    return os.path.exists(os.path.join(D, "full"))
# What an mp4 file looks like while it is written: the size of the data is still 0, and there is no index yet.
UNFINISHED = b"\0\0\0\x18ftypisom\0\0\0\0isommp42" b"\0\0\0\x08free" b"\0\0\0\0mdat" + b"x" * 64
def make(folder, prefix):
    # As start_recording_create_streams in src/main.cpp of 5.12.3.
    name = os.path.join(folder, "%s_%s.mp4" % (prefix, datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")))
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        say("gsr error: failed to create directory: " + folder)
    try:
        with open(name, "wb") as f:
            f.write(b"" if full() else UNFINISHED)
    except OSError as e:
        say("gsr error: start: could not open '%s': %s" % (name, e.strerror))
        return ""
    return name
def finish(name):
    if full():
        say("gsr error: end: failed to write trailer")
        return False
    with open(name, "wb") as f:
        f.write(b"fake mp4")
    return True
def usr1(*_a):
    log("signals.log", "USR1")
    name = make(out, "Replay")
    if name:
        if full():
            say("gsr error: Failed to write frame index 0 " + NO_SPACE)
        finish(name)          # save_replay_async does not look at the result: the hook runs for a broken file too
        say(name)
        subprocess.run([hook, name, "replay"])
def rtmin(*_a):
    log("signals.log", "RTMIN")
    if not state["rec"]:
        state["rec"] = make(ro, "Video")
        say("Started recording" if state["rec"] else "gsr error: Failed to start recording")
        return
    name, state["rec"] = state["rec"], ""
    if finish(name):
        say("Stopped recording")
        say(name)
        subprocess.run([hook, name, "regular"])
    else:
        say("gsr error: Failed to save recording")
def stop(*_a):
    log("signals.log", "INT")
    state["stop"] = True
signal.signal(signal.SIGUSR1, usr1)
signal.signal(signal.SIGRTMIN, rtmin)
signal.signal(signal.SIGINT, stop)
if os.path.exists(os.path.join(D, "crash")):
    time.sleep(float(open(os.path.join(D, "crash")).read() or 0.6))   # the file says after how many seconds
    print("gsr error: the GPU went away", flush=True)
    sys.exit(1)
ends = lambda: os.path.exists(os.path.join(D, "ends"))   # the screen is no longer shared: it ends in order, with 3
if not replay:
    with open(out, "wb") as f:
        f.write(UNFINISHED)
while not state["stop"] and not ends():
    time.sleep(0.05)
    if full() and (state["rec"] or not replay):
        say("gsr error: gsr_encoder_receive_packets: failed to write frame index 0 " + NO_SPACE)
if not replay:
    # As gpu-screen-recorder 5.12.3 does at the end of main(): the hook runs detached (double fork) and the recorder
    # exits at once, so the hook calls back after the recorder is gone (here half a second later).
    if full():
        say("Failed to write trailer")
    else:
        with open(out, "wb") as f:
            f.write(b"fake mp4")
    subprocess.Popen(["sh", "-c", 'sleep 0.5; exec "$0" "$@"', hook, out, "regular"], start_new_session=True)
    os._exit(3 if ends() else 0)
sys.exit(0)
'''

FAKE_THUMBNAILER = r'''
import sys
args = sys.argv[1:]
out = args[args.index("-o") + 1]
with open(out, "wb") as f:
    f.write(b"\x89PNG fake")
'''

# Python imports a sitecustomize by itself when it starts (the service gets the folder in PYTHONPATH).
FAKE_SPACE = '''
import os
from types import SimpleNamespace
real = os.statvfs
def statvfs(path):
    try:
        with open({free!r}) as f:
            return SimpleNamespace(f_frsize=1, f_bavail=int(f.read()))
    except (OSError, ValueError):
        return real(path)
os.statvfs = statvfs
'''

NOTIFY_XML = """<node><interface name="org.freedesktop.Notifications">
<method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="as" direction="in"/>
<arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/></method>
<signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal></interface>
<interface name="org.freedesktop.FileManager1">
<method name="ShowItems"><arg type="as" direction="in"/><arg type="s" direction="in"/></method></interface>
<interface name="org.kde.StatusNotifierWatcher">
<method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method></interface></node>"""
UPOWER_XML = """<node><interface name="org.freedesktop.UPower">
<property name="OnBattery" type="b" access="read"/></interface></node>"""
LOGIND_XML = """<node><interface name="org.freedesktop.login1.Manager">
<method name="Inhibit"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="h" direction="out"/></method>
<signal name="PrepareForSleep"><arg type="b"/></signal></interface></node>"""


def bus_part() -> int:  # noqa: C901, PLR0915  (one long scenario, in order)
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib

    tmp = Path(tempfile.mkdtemp(prefix="bugos-captures-bus-"))
    home = tmp / "home"
    (home / ".config/bugos").mkdir(parents=True)
    fake = tmp / "gsr"
    fake.mkdir()
    (fake / "info.txt").write_text(AMD_INFO)
    gsr = tmp / "bin/gpu-screen-recorder"
    gsr.parent.mkdir()
    gsr.write_text(f"#!{sys.executable}\n" + FAKE_GSR)
    thumbnailer = tmp / "bin/ffmpegthumbnailer"
    thumbnailer.write_text(f"#!{sys.executable}\n" + FAKE_THUMBNAILER)
    # A fake Spectacle: writes a small PNG where --output says (with spectacle.fail: fails like a refused capture).
    (tmp / "bin/spectacle").write_text(f"#!{sys.executable}\n" + "import os, sys\n"
                                       f"if os.path.exists('{tmp}/spectacle.fail'): sys.exit(1)\n"
                                       "open(sys.argv[sys.argv.index('--output') + 1], 'wb').write(b'\\x89PNG fake')\n"
                                       f"open('{tmp}/spectacle.log', 'a').write(' '.join(sys.argv[1:]) + '\\n')\n")
    for name in ("xdg-open", "notify-send", "bugos-settings"):
        (tmp / "bin" / name).write_text(f"#!/bin/sh\necho \"{name} $*\" >> '{tmp}/spawned.log'\n")
    for p in (tmp / "bin").iterdir():
        p.chmod(0o755)
    # Free space as the service sees it: the number of bytes in this file, or what is really free when it is not there.
    free = tmp / "free"
    (tmp / "site").mkdir()
    (tmp / "site/sitecustomize.py").write_text(FAKE_SPACE.format(free=str(free)))
    folder = home / "Videos/Captures"
    marker = home / ".config/bugos/spelmodus-aan"
    journal = tmp / "journal.log"
    env = {k: v for k, v in os.environ.items() if k not in ("INVOCATION_ID", "LANGUAGE", "LC_MESSAGES", "XDG_DATA_HOME")}
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"), XDG_CACHE_HOME=str(home / ".cache"),
               XDG_RUNTIME_DIR=str(tmp / "run"), LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8",
               PATH=f"{tmp / 'bin'}:{os.environ.get('PATH', '/usr/bin')}", BUGOS_PYTHON=str(PY), BUGOS_GSR=str(gsr),
               BUGOS_CAPTURES_HOOK=str(HOOK), BUGOS_THUMBNAILER=str(thumbnailer), BUGOS_CAPTURES_CONFIRM_MS="200",
               BUGOS_CAPTURES_IDLE="2", BUGOS_CAPTURES_RESTART="1", BUGOS_CAPTURES_LOG=str(journal),
               BUGOS_CAPTURES_STABLE="1", BUGOS_CAPTURES_CHOOSER="2", BUGOS_CAPTURES_SPACE="1",
               PYTHONPATH=str(tmp / "site"), FAKE_GSR_DIR=str(fake), G_ENABLE_DIAGNOSTIC="1")
    (tmp / "run").mkdir(mode=0o700)
    # Make bugos_captures in this process look where the service looks.
    for k in ("HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR"):
        os.environ[k] = env[k]
    sys.path.insert(0, str(PY))
    import bugos_captures as bc

    # A fake system bus with UPower and logind (DBUS_SYSTEM_BUS_ADDRESS for the service only).
    sysbus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True)
    started: list[subprocess.Popen] = [sysbus]

    def cleanup() -> None:   # also when a check raises: never leave a bus or a service behind
        for p in started:
            if p.poll() is None:
                p.kill()
                p.wait(5)
    atexit.register(cleanup)
    address = sysbus.stdout.readline().strip()
    env["DBUS_SYSTEM_BUS_ADDRESS"] = address
    system = Gio.DBusConnection.new_for_address_sync(
        address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
        None, None)
    power = {"on_battery": False, "inhibits": [], "held": []}
    system.register_object("/org/freedesktop/UPower", Gio.DBusNodeInfo.new_for_xml(UPOWER_XML).interfaces[0], None,
                           lambda *a: GLib.Variant("b", power["on_battery"]), None)
    pipes: list[int] = []

    def logind_call(_c, _s, _p, _i, method, params, inv):
        power["inhibits"].append(params.unpack())
        r, w = os.pipe()
        pipes.append(r)
        power["held"].append(r)
        fds = Gio.UnixFDList.new()
        fds.append(w)    # duplicated into the list: the service then holds the only write end
        inv.return_value_with_unix_fd_list(GLib.Variant("(h)", (0,)), fds)
        os.close(w)

    def locks_held() -> int:
        """Sleep locks the service still holds (as logind sees it: the read end has no EOF yet)."""
        import select
        for r in list(power["held"]):
            if select.select([r], [], [], 0)[0]:
                power["held"].remove(r)
        return len(power["held"])
    system.register_object("/org/freedesktop/login1", Gio.DBusNodeInfo.new_for_xml(LOGIND_XML).interfaces[0],
                           logind_call, None, None)
    for name in ("org.freedesktop.UPower", "org.freedesktop.login1"):
        system.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                         GLib.Variant("(su)", (name, 4)), None, Gio.DBusCallFlags.NONE, 3000, None)

    def set_battery(on: bool) -> None:
        power["on_battery"] = on
        system.emit_signal(None, "/org/freedesktop/UPower", "org.freedesktop.DBus.Properties", "PropertiesChanged",
                           GLib.Variant("(sa{sv}as)", ("org.freedesktop.UPower", {"OnBattery": GLib.Variant("b", on)},
                                                       [])))

    def sleep_signal(going: bool) -> None:
        system.emit_signal(None, "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "PrepareForSleep",
                           GLib.Variant("(b)", (going,)))

    # The session bus: a fake notification server, file manager and tray watcher, on this connection.
    conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    notes: list[dict] = []
    shown: list[list[str]] = []
    trays: list[str] = []
    node = Gio.DBusNodeInfo.new_for_xml(NOTIFY_XML)

    def session_call(_c, sender, _p, iface, method, params, inv):
        if method == "Notify":
            app, _rep, icon, title, body, actions, hints, timeout = params.unpack()
            notes.append({"id": len(notes) + 1, "app": app, "icon": icon, "title": title, "body": body,
                          "actions": actions, "hints": hints, "timeout": timeout, "sender": sender})
            inv.return_value(GLib.Variant("(u)", (len(notes),)))
        elif method == "ShowItems":
            shown.append(params.unpack()[0])
            inv.return_value(None)
        else:
            trays.append(params.unpack()[0])
            inv.return_value(None)
    conn.register_object("/org/freedesktop/Notifications", node.interfaces[0], session_call, None, None)
    conn.register_object("/org/freedesktop/FileManager1", node.interfaces[1], session_call, None, None)
    conn.register_object("/StatusNotifierWatcher", node.interfaces[2], session_call, None, None)
    for name in ("org.freedesktop.Notifications", "org.freedesktop.FileManager1", "org.kde.StatusNotifierWatcher"):
        conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                       GLib.Variant("(su)", (name, 4)), None, Gio.DBusCallFlags.NONE, 3000, None)
    saved_signals: list[tuple] = []
    conn.signal_subscribe(None, bc.INTERFACE, "Saved", bc.OBJECT_PATH, None, Gio.DBusSignalFlags.NONE,
                          lambda *a: saved_signals.append(a[5].unpack()))
    ctx = GLib.MainContext.default()

    def spin(seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            ctx.iteration(False)
            time.sleep(0.01)

    def wait(cond, seconds: float = 8.0) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if cond():
                return True
            ctx.iteration(False)
            time.sleep(0.01)
        return bool(cond())

    def call(method: str, *args: str, timeout: float = 15.0) -> str:
        box: dict = {}
        sig = "(" + "s" * len(args) + ")" if args else None
        conn.call(bc.BUS_NAME, bc.OBJECT_PATH, bc.INTERFACE, method,
                  GLib.Variant(sig, args) if sig else None, None, Gio.DBusCallFlags.NO_AUTO_START,
                  int(timeout * 1000), None, lambda c, r: box.update(r=r))
        wait(lambda: "r" in box, timeout + 1)
        try:
            out = conn.call_finish(box["r"]).unpack()
        except (GLib.Error, KeyError) as e:
            return f"error: {getattr(e, 'message', e)}"
        return out[0] if out else ""

    def call_async(method: str, timeout: float = 30.0) -> dict:
        """Start a call and return at once; the answer lands in box['answer']."""
        box: dict = {}

        def done(c, r):
            try:
                box["answer"] = c.call_finish(r).unpack()[0]
            except GLib.Error as e:
                box["answer"] = f"error: {e.message}"
        conn.call(bc.BUS_NAME, bc.OBJECT_PATH, bc.INTERFACE, method, None, None, Gio.DBusCallFlags.NO_AUTO_START,
                  int(timeout * 1000), None, done)
        return box

    def prop(name: str):
        try:
            r = conn.call_sync(bc.BUS_NAME, bc.OBJECT_PATH, "org.freedesktop.DBus.Properties", "GetAll",
                               GLib.Variant("(s)", (bc.INTERFACE,)), None, Gio.DBusCallFlags.NO_AUTO_START, 3000, None)
        except GLib.Error:
            return None
        return r.unpack()[0].get(name)

    def argv_lines() -> list[list[str]]:
        p = fake / "argv.log"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def signals() -> list[str]:
        p = fake / "signals.log"
        return p.read_text().split() if p.exists() else []

    def settings(**kw) -> None:
        bc.save_settings({**bc.load_settings(), **kw})

    def start_service() -> subprocess.Popen:
        log = open(tmp / "service.log", "a")
        p = subprocess.Popen([sys.executable, str(DAEMON)], env=env, stdout=log, stderr=log)
        started.append(p)
        wait(lambda: prop("ReplayActive") is not None, 10)
        return p

    def last_note() -> dict:
        return notes[-1] if notes else {}

    # ---- starting and stopping on its own
    service = start_service()
    check(prop("ReplayActive") is False and prop("Recording") is False and prop("Supported") is True,
          "service: org.bugos.Captures on the bus; replay off, not recording, supported (fake AMD recorder)")
    state = bc.read_state()
    check(state.get("running") and state.get("replay") is False and (state.get("info") or {}).get("vendor") is None,
          "service: writes its state for Settings (running, replay off); '--info' only runs when needed")
    check(wait(lambda: service.poll() is not None, 8) and service.returncode == 0 and not bc.read_state()["running"],
          "service: with replay off and nothing to do it stops by itself (idle), and says so in its state file")
    check(not power["inhibits"], f"service: no sleep lock while no recorder runs ({power['inhibits']})")

    # ---- nothing to save: a short reason, a notification with Settings, category x-bugos.capture
    service = start_service()
    check(call("SaveReplay") == "off" and last_note().get("title") == "No clip saved"
          and last_note().get("body") == "Record what happened is off."
          and last_note()["hints"].get("category") == bc.CATEGORY
          and last_note()["hints"].get("desktop-entry") == bc.APP_ID and last_note()["timeout"] == 4000
          and last_note()["actions"][:2] == ["settings", "Settings"],
          f"Win+Alt+G with replay off: 'No clip saved', 'Record what happened is off.', Settings ({last_note()})")
    spin(3.0)   # longer than its idle time
    waited = service.poll() is None
    conn.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "NotificationClosed",
                     GLib.Variant("(uu)", (last_note()["id"], 2)))
    check(waited and wait(lambda: service.poll() is not None, 8),
          "a notification that can be clicked keeps the service up, until it is closed (removed under the bell)")
    service = start_service()
    settings(replay=True, when="gamemode")
    check(call("Reload") == "ok" and prop("ReplayActive") is False and not argv_lines(),
          "Reload: replay on 'In game mode' while game mode is off: nothing starts")
    check(call("SaveReplay") == "gamemode" and last_note().get("body") == "Record what happened runs while game mode is on.",
          "Win+Alt+G outside game mode: 'Record what happened runs while game mode is on.'")

    # ---- turning it on in Settings: the screen chooser now (a probe), then it waits for game mode
    check(call("StartReplay") == "ok", "StartReplay (Settings turns it on): 'ok' once the screen capture runs")
    check(wait(lambda: "INT" in signals()) and wait(lambda: prop("ReplayActive") is False)
          and len(argv_lines()) == 1,
          f"StartReplay outside game mode: permission asked once, then the recorder stops again ({signals()})")
    args = argv_lines()[0]
    check(args[:2] == ["-w", "portal"] and "screen" not in args and "-replay-storage" in args
          and args[args.index("-replay-storage") + 1] == "ram" and args[args.index("-r") + 1] == "30"
          and args[args.index("-restore-portal-session") + 1] == "yes"
          and args[args.index("-portal-session-token-filepath") + 1] == str(bc.token_path())
          and args[args.index("-ro") + 1] == str(folder) and args[args.index("-o") + 1] == str(folder)
          and args[args.index("-sc") + 1] == str(HOOK) and args[args.index("-a") + 1] == "default_output"
          and args[args.index("-k") + 1] == "auto" and args[args.index("-f") + 1] == "60",
          f"the recorder: portal capture with the restore token, 30 s in RAM, game audio, the save hook ({args})")
    check(folder.is_dir(), "the captures folder ~/Videos/Captures is made before the first start")

    # ---- game mode: on starts the buffer, Win+Alt+G saves 'Clip saved' with a thumbnail
    marker.write_text("")
    check(wait(lambda: prop("ReplayActive") is True), "game mode on (the marker file): the replay buffer starts")
    notes_before = len(notes)
    check(call("SaveReplay") == "saved" and wait(lambda: len(notes) > notes_before and saved_signals),
          "Win+Alt+G in game mode: 'saved', the recorder gets SIGUSR1, the service hears back from the hook")
    clips = sorted(folder.glob("Clip *.mp4"))
    note = last_note()
    check(len(clips) == 1 and re.fullmatch(r"Clip \d{4}-\d\d-\d\d \d\d-\d\d-\d\d\.mp4", clips[0].name)
          and not list(folder.glob("Replay_*")),
          f"the hook renames Replay_<date>_<time>.mp4 to 'Clip <date> <time>.mp4' ({[p.name for p in folder.iterdir()]})")
    thumb = bc.thumbnail_dir() / (clips[0].stem + ".png") if clips else Path("/none")
    check(note.get("title") == "Clip saved" and re.fullmatch(r"Last (1 second|[2-9] seconds)", note.get("body", ""))
          and note["hints"].get("image-path") == str(thumb) and thumb.is_file() and note.get("icon") == ""
          and note["hints"].get("category") == bc.CATEGORY and note["hints"].get("urgency") == 0
          and note["actions"] == ["default", "Open", "open", "Open", "open-folder", "Show in folder"],
          f"'Clip saved', with the few seconds that there were to save (not the 30 of the setting), the thumbnail on the "
          f"card, Open and Show in folder ({note})")
    held = importlib.machinery.SourceFileLoader("captures_service", str(DAEMON)).load_module().Child.buffered
    check(held(SimpleNamespace(settings={"seconds": 30}, started_at=time.monotonic() - 3600)) == 30,
          "an hour later the replay buffer holds the 30 seconds of the setting, and the message says so")
    check(saved_signals and saved_signals[-1] == (str(clips[0]) if clips else "", "replay"),
          f"the Saved signal names the clip ({saved_signals})")
    conn.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "ActionInvoked",
                     GLib.Variant("(us)", (note["id"], "open-folder")))
    check(wait(lambda: shown) and shown[-1] == [Gio.File.new_for_path(str(clips[0])).get_uri()],
          f"Show in folder: the file manager selects the clip (FileManager1.ShowItems) ({shown})")
    notes_before = len(notes)
    call("SaveReplay")
    wait(lambda: len(notes) > notes_before)
    conn.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "ActionInvoked",
                     GLib.Variant("(us)", (last_note()["id"], "default")))
    check(wait(lambda: (tmp / "spawned.log").exists() and "xdg-open" in (tmp / "spawned.log").read_text())
          and len(list(folder.glob("Clip *.mp4"))) == 2,
          "a click on 'Clip saved' opens the clip (xdg-open); a second clip in the same second gets its own name")

    # ---- Win+Alt+R inside the replay session (one screen permission for both)
    check(call("ToggleRecording") == "started" and wait(lambda: prop("Recording") is True)
          and signals().count("RTMIN") == 1 and len(argv_lines()) == 2,
          "Win+Alt+R while replay runs: the recording starts in the same session (SIGRTMIN, no new recorder)")
    check(wait(lambda: bool(trays)), f"recording: a tray icon registers with the StatusNotifierWatcher ({trays})")
    spin(1.2)
    notes_before = len(notes)
    check(call("ToggleRecording") == "stopped" and wait(lambda: len(notes) > notes_before),
          "Win+Alt+R again: the recording stops and is saved")
    recs = sorted(folder.glob("Recording *.mp4"))
    check(len(recs) == 1 and last_note().get("title") == "Recording saved"
          and re.fullmatch(r"0:0[1-3]", last_note().get("body", "")) and prop("Recording") is False
          and prop("ReplayActive") is True,
          f"'Recording saved' with its length; the replay buffer keeps running ({last_note()})")

    # ---- the recording you started is yours: the replay buffer pauses or restarts when the recording has ended
    def record_through(what: str, change, back) -> None:
        """Start a recording, change something that the replay buffer has to follow, and end the recording."""
        starts, notes_before = len(argv_lines()), len(notes)
        ok = call("ToggleRecording") == "started" and wait(lambda: prop("Recording") is True)
        change()
        spin(1.2)
        goes_on = prop("Recording") is True and len(argv_lines()) == starts and len(notes) == notes_before
        check(ok and goes_on, f"{what} during a recording: it goes on")
        saved = call("ToggleRecording") == "stopped" and wait(lambda: len(notes) > notes_before)
        check(saved and last_note().get("title") == "Recording saved" and wait(lambda: back(starts), 5),
              f"{what}: the replay buffer follows once the recording has ended ({last_note().get('title')})")
    record_through("the charger out", lambda: set_battery(True), lambda _n: prop("ReplayActive") is False)
    set_battery(False)
    wait(lambda: prop("ReplayActive") is True)
    record_through("game mode off", marker.unlink, lambda _n: prop("ReplayActive") is False)
    marker.write_text("")
    wait(lambda: prop("ReplayActive") is True)
    record_through("another setting", lambda: (settings(cursor=False), call("Reload")),
                   lambda n: len(argv_lines()) == n + 1 and prop("ReplayActive") is True)
    check(argv_lines()[-1][argv_lines()[-1].index("-cursor") + 1] == "no", "and it has the new setting then")
    # B379: it is saved in the folder where it began, and that is said too.
    other = tmp / "other captures"
    record_through("another folder", lambda: (settings(folder=str(other)), call("Reload")),
                   lambda n: len(argv_lines()) == n + 1 and prop("ReplayActive") is True)
    check(argv_lines()[-1][argv_lines()[-1].index("-ro") + 1] == str(other), "and the replay buffer uses the new folder then")
    settings(folder=None)
    call("Reload")
    wait(lambda: argv_lines()[-1][argv_lines()[-1].index("-ro") + 1] == str(folder) and prop("ReplayActive") is True)
    record_through("Record what happened off", lambda: (settings(replay=False), call("StopReplay")),
                   lambda _n: prop("ReplayActive") is False)
    settings(replay=True, cursor=True)
    check(call("StartReplay") == "ok" and wait(lambda: prop("ReplayActive") is True), "and on again")
    notes_before = len(notes)
    call("ToggleRecording")
    spin(0.3)
    sleep_signal(True)
    check(wait(lambda: len(notes) > notes_before) and last_note().get("title") == "Recording saved"
          and wait(lambda: prop("ReplayActive") is False), "going to sleep does end a recording, and saves it")
    sleep_signal(False)
    wait(lambda: prop("ReplayActive") is True)

    # ---- Settings > Captures > Screen > Change…: what cannot be done now, or is cancelled, changes nothing
    call("ToggleRecording")
    starts = len(argv_lines())
    answer = call("ChooseScreen")
    check(answer == "busy" and bc.token_path().is_file() and prop("Recording") is True and len(argv_lines()) == starts,
          f"Change… during a recording: 'A recording is still running.', and it goes on ({answer})")
    notes_before = len(notes)
    call("ToggleRecording")
    wait(lambda: len(notes) > notes_before)
    (fake / "cancel").write_text("")
    starts = len(argv_lines())
    answer = call("ChooseScreen")
    check(answer == "denied" and wait(lambda: prop("ReplayActive") is True, 5) and len(argv_lines()) == starts + 2
          and prop("Error") == "", f"Change… and then Cancel in the screen chooser: the screen you had stays "
                                   f"({answer}, {len(argv_lines()) - starts} starts, Error {prop('Error')!r})")
    (fake / "cancel").unlink()
    starts = len(argv_lines())
    check(call("ChooseScreen") == "ok" and wait(lambda: prop("ReplayActive") is True)
          and len(argv_lines()) == starts + 1 and bc.token_path().is_file(),
          "Change… with a choice: the replay buffer runs again, with a new saved permission")
    marker.unlink()
    wait(lambda: prop("ReplayActive") is False)
    spin(0.3)
    call("ToggleRecording")
    answer = call("ChooseScreen")
    check(answer == "busy" and bc.token_path().is_file(),
          f"Change… during a plain recording: refused, the saved permission stays ({answer})")
    notes_before = len(notes)
    call("ToggleRecording")
    wait(lambda: len(notes) > notes_before)
    marker.write_text("")
    check(wait(lambda: prop("ReplayActive") is True), "and the next game is recorded")
    settings(replay=False)
    call("StopReplay")
    wait(lambda: prop("ReplayActive") is False)
    spin(0.3)
    settings(replay=True)
    (fake / "hang").write_text("")             # the screen chooser is open: nobody has answered it yet
    starts = len(argv_lines())
    first = call_async("StartReplay")
    wait(lambda: len(argv_lines()) == starts + 1)
    (fake / "hang").unlink()
    second = call_async("ChooseScreen")
    check(wait(lambda: "answer" in second and "answer" in first, 8) and first["answer"] == second["answer"] == "ok"
          and len(argv_lines()) == starts + 2,
          f"Change… while the screen chooser is open: both wait for the new one ({first}, {second})")

    # ---- a file the recorder could not write is never called saved: one message, with the reason
    def bodies(since: int) -> list[str]:
        return [f"{n['title']}: {n['body']}" for n in notes[since:]]

    def unfinished() -> list[str]:
        """The files in the captures folder that the recorder never finished."""
        return sorted(p.name for p in folder.glob("*.mp4") if p.read_bytes() != b"fake mp4")
    recording_seen: list[bool] = []
    conn.signal_subscribe(None, "org.freedesktop.DBus.Properties", "PropertiesChanged", bc.OBJECT_PATH, None,
                          Gio.DBusSignalFlags.NONE,
                          lambda *a: recording_seen.append(a[5].unpack()[1].get("Recording")))
    other = folder / "Video_from a friend.mp4"          # another program is still busy with this one
    other.write_bytes(b"\0\0\0\x18ftypisom\0\0\0\0isommp42\0\0\0\0mdat still coming in")
    (fake / "full").write_text("")
    notes_before, saved_before = len(notes), len(saved_signals)
    call("SaveReplay")
    wait(lambda: len(notes) > notes_before)
    spin(0.6)
    check(bodies(notes_before) == ["Captures: Couldn't save the clip. The disk is full."]
          and len(saved_signals) == saved_before,
          f"a full disk: the clip is not called saved, although the recorder calls the save hook for it "
          f"({bodies(notes_before)})")
    notes_before = len(notes)
    answer = call("ToggleRecording")
    ended = wait(lambda: len(notes) > notes_before, 5)
    spin(0.3)
    check(answer == "started" and ended and prop("Recording") is False and prop("ReplayActive") is True
          and bodies(notes_before) == ["Captures: Couldn't save the recording. The disk is full."],
          f"a full disk: the recording stops as soon as nothing can be written any more, and says so "
          f"({answer}, {bodies(notes_before)})")
    check(unfinished() == [other.name], f"B623: and the clip and the recording that nothing can play do not stay in the "
                                        f"folder; the file of another program does ({unfinished()})")
    (fake / "full").unlink()
    away = folder.rename(tmp / "unplugged")
    folder.write_text("")       # the drive with the folder is gone: nothing can be made there
    notes_before = len(notes)
    call("SaveReplay")
    wait(lambda: len(notes) > notes_before, 3)
    recording_seen.clear()
    answer = call("ToggleRecording")
    wait(lambda: len(notes) > notes_before + 1, 3)
    check(bodies(notes_before) == ["Captures: Couldn't save the clip. The captures folder isn't available.",
                                   "Captures: Couldn't start recording. The captures folder isn't available."]
          and answer == "failed" and True not in recording_seen and prop("Recording") is False
          and "could not open" in (tmp / "service.log").read_text(),
          f"the drive with the captures folder is gone: both say so, and nothing shows a recording that never started "
          f"({answer}, {recording_seen}, {bodies(notes_before)})")
    folder.unlink()
    away.rename(folder)

    # ---- a disk that fills up: a recording ends while its file can still be finished, and none starts without room
    low = bc.MIN_FREE_BYTES - 1
    ends_early = "Recording saved: Stopped because the disk is almost full."

    def fill_up() -> list[str]:
        """Record, and let the free space drop below the limit while the recorder can still write."""
        notes_before = len(notes)
        if call("ToggleRecording") != "started" or not wait(lambda: prop("Recording") is True):
            return ["no recording"]
        spin(1.5)
        early = len(notes) > notes_before
        free.write_text(str(low))
        wait(lambda: len(notes) > notes_before, 5)
        spin(0.6)
        return bodies(notes_before) + (["ended before that"] if early else []) + (
            ["still recording"] if prop("Recording") else [])
    said = fill_up()
    check(said == [ends_early] and prop("ReplayActive") is True,
          f"the disk is almost full: the recording inside the replay session ends in time, is saved, and says why; "
          f"the replay buffer goes on ({said})")
    notes_before, sent = len(notes), len(signals())
    answer = call("ToggleRecording")
    wait(lambda: len(notes) > notes_before, 3)
    check(answer == "no-space" and len(signals()) == sent and prop("Recording") is False
          and bodies(notes_before) == ["Captures: Not enough free space for captures."],
          f"and with that little room no recording starts inside the replay session ({answer}, {bodies(notes_before)})")
    if prop("Recording"):
        call("ToggleRecording")
        spin(0.6)
    notes_before = len(notes)
    answer = call("SaveReplay")
    wait(lambda: len(notes) > notes_before, 3)
    check(answer == "saved" and last_note().get("title") == "Clip saved",
          f"a clip is small and still fits: it is saved ({answer}, {bodies(notes_before)})")
    free.write_text("1000000")               # 1 MB
    notes_before, sent = len(notes), len(signals())
    answer = call("SaveReplay")
    wait(lambda: len(notes) > notes_before, 3)
    check(answer == "no-space" and len(signals()) == sent
          and bodies(notes_before) == ["No clip saved: Not enough free space for captures."],
          f"a clip that does not fit is not begun ({answer}, {bodies(notes_before)})")
    free.unlink()

    # ---- battery and sleep
    set_battery(True)
    check(wait(lambda: prop("ReplayActive") is False), "on battery power: the replay buffer pauses")
    check(bc.read_state().get("on_battery") is True, "and the state file says so, for the line in Settings")
    check(call("SaveReplay") == "battery" and last_note().get("body") == "Record what happened pauses on battery power.",
          "Win+Alt+G on battery: 'Record what happened pauses on battery power.'")
    settings(battery=True)
    call("Reload")
    check(wait(lambda: prop("ReplayActive") is True), "'Record on battery power' on: it runs on battery too")
    settings(battery=False)
    set_battery(False)
    call("Reload")
    check(wait(lambda: prop("ReplayActive") is True), "back on mains power: still running")
    check(any(i[0] == "sleep" and i[3] == "delay" for i in power["inhibits"]) and locks_held() == 1,
          f"while the recorder runs the service holds one logind delay lock for sleep ({power['inhibits']})")
    n_inhibits = len(power["inhibits"])
    sleep_signal(True)
    check(wait(lambda: prop("ReplayActive") is False), "before sleep (PrepareForSleep true): the recorder stops")
    check(wait(lambda: locks_held() == 0, 1.2),
          "before sleep: the lock is let go as soon as the recorder has stopped (not after a fixed wait)")
    spin(0.5)
    sleep_signal(False)
    check(wait(lambda: prop("ReplayActive") is True) and len(power["inhibits"]) > n_inhibits
          and wait(lambda: locks_held() == 1),
          "after sleep: the recorder starts again and the sleep lock is taken again")

    # ---- settings change while it runs: restart with the new arguments
    starts = len(argv_lines())
    settings(seconds=60, mic=True, quality="very_high", fps=30)
    call("Reload")
    check(wait(lambda: len(argv_lines()) > starts and prop("ReplayActive") is True), "Reload with new settings: restarts")
    args = argv_lines()[-1]
    check(args[args.index("-r") + 1] == "60" and args[args.index("-a") + 1] == "default_output|default_input"
          and args[args.index("-q") + 1] == "ultra" and args[args.index("-f") + 1] == "30",
          f"new arguments: 60 s, game audio and microphone in one track, quality ultra, 30 fps ({args})")

    # ---- game mode off: stops
    marker.unlink()
    check(wait(lambda: prop("ReplayActive") is False), "game mode off: the replay buffer stops")
    check(wait(lambda: locks_held() == 0), "no recorder: no sleep lock (suspend does not wait for Captures)")
    n_inhibits = len(power["inhibits"])
    sleep_signal(True)
    spin(0.3)
    sleep_signal(False)
    spin(0.5)
    check(len(power["inhibits"]) == n_inhibits and locks_held() == 0 and prop("ReplayActive") is False,
          "sleep and wake outside game mode: no lock is taken, nothing starts")

    # ---- the hook only announces files in the captures folder
    outside = tmp / "elsewhere.mp4"
    outside.write_bytes(b"x")
    notes_before, saved_before = len(notes), len(saved_signals)
    call("SavedFromHook", str(outside), "replay", "")
    call("SavedFromHook", str(clips[0]), "screenshot", "")
    call("SavedFromHook", str(folder / "missing.mp4"), "replay", "")
    spin(0.5)
    check(len(notes) == notes_before and len(saved_signals) == saved_before,
          "SavedFromHook: a file outside the folder, a missing file or another kind: no notification, no signal")

    # ---- the screen chooser cancelled, then three crashes
    settings(when="always")
    (fake / "deny").write_text("")
    check(call("StartReplay") == "denied" and prop("Error") == "denied" and prop("ReplayActive") is False,
          "the screen chooser cancelled (exit 60): StartReplay says 'denied', Error 'denied'")
    starts = len(argv_lines())
    call("Reload")
    spin(1.5)
    check(len(argv_lines()) == starts, "after a cancelled chooser it does not ask again by itself")
    (fake / "deny").unlink()
    (fake / "crash").write_text("")
    check(call("StartReplay") == "ok", "StartReplay again (Settings): it starts")
    notes_before = len(notes)
    check(wait(lambda: prop("Error") == "crashed", 15) and prop("ReplayActive") is False,
          f"a recorder that keeps crashing: restarted twice, then Error 'crashed' ({len(argv_lines()) - starts} starts)")
    check(bc.read_state().get("error") == "crashed", "the state file tells Settings it crashed")
    check(wait(lambda: len(notes) > notes_before, 3) and bodies(notes_before) == [
          "Captures: Record what happened stopped."], f"and you hear it, once ({bodies(notes_before)})")
    (fake / "crash").unlink()
    # The recorder cannot even start: the same pause and the same limit.
    (fake / "broken").write_text("")
    check(call("StartReplay") == "failed", "a recorder that cannot start: StartReplay says 'failed'")
    starts, notes_before = len(argv_lines()) - 1, len(notes)
    check(wait(lambda: prop("Error") == "crashed", 8), "it is tried again after a pause, and then given up")
    spin(2.5)
    check(len(argv_lines()) - starts == 3 and bodies(notes_before) == ["Captures: Couldn't start Record what happened."],
          f"three starts, not one after the other for ever, and one message "
          f"({len(argv_lines()) - starts} starts, {bodies(notes_before)})")
    (fake / "broken").unlink()
    check(call("StartReplay") == "ok" and wait(lambda: prop("ReplayActive") is True) and prop("Error") == "",
          "turning it off and on (StartReplay) clears 'crashed'")
    # Crashes far apart (a monitor unplugged now and then): each after a healthy run, so they never add up.
    (fake / "crash").write_text("1.6")
    starts = len(argv_lines())
    settings(seconds=30)
    check(call("Reload") == "ok", "Reload restarts the recorder; from now on it crashes after a while")
    check(wait(lambda: len(argv_lines()) >= starts + 4, 25) and prop("Error") != "crashed",
          f"crashes after a healthy run do not add up: restarted each time, no 'crashed' "
          f"({len(argv_lines()) - starts} starts, Error {prop('Error')!r})")
    (fake / "crash").unlink()
    check(wait(lambda: prop("ReplayActive") is True, 10), "the recorder runs again")

    # ---- the screen chooser never answered: nothing hangs (the switch in Settings used to wait for minutes)
    settings(replay=False)
    call("StopReplay")
    check(wait(lambda: prop("ReplayActive") is False and not bc.read_state().get("replay")), "replay off again")
    spin(0.5)
    (fake / "hang").write_text("")
    settings(replay=True)
    box = call_async("StartReplay")
    spin(0.5)
    check(call("StopReplay") == "ok" and wait(lambda: "answer" in box, 5) and box["answer"] == "stopped"
          and prop("Error") == "", f"turned off while the chooser is open: the start ends as 'stopped', no error "
                                   f"({box.get('answer')}, Error {prop('Error')!r})")
    began = time.monotonic()
    answer = call("StartReplay", timeout=20)
    took = time.monotonic() - began
    log_text = journal.read_text() if journal.exists() else ""
    check(answer == "timeout" and took < 8 and prop("Error") == "timeout" and prop("ReplayActive") is False
          and "no answer from the screen chooser" in log_text,
          f"a chooser nobody answers: the recorder is killed after BUGOS_CAPTURES_CHOOSER and StartReplay says "
          f"'timeout' ({answer}, {took:.1f} s)")
    (fake / "hang").unlink()

    # ---- no saved permission: a start nobody asked for just now never opens the chooser
    (fake / "notoken").write_text("")
    bc.token_path().unlink(missing_ok=True)
    check(call("StartReplay") == "ok" and wait(lambda: prop("ReplayActive") is True)
          and "gave no restore token" in journal.read_text(),
          "the chooser gave no restore token (KDE did not remember): it runs, and the journal says so")
    settings(replay=False)
    call("Reload")
    check(wait(lambda: prop("ReplayActive") is False), "replay off")
    spin(0.5)
    starts = len(argv_lines())
    settings(replay=True)
    call("Reload")
    spin(1.0)
    check(len(argv_lines()) == starts and prop("Error") == "permission" and call("SaveReplay") == "permission"
          and "not started automatically" in journal.read_text(),
          "an automatic start without a restore token: no recorder (no chooser out of context), Error 'permission'")
    (fake / "notoken").unlink()
    check(call("StartReplay") == "ok" and wait(lambda: prop("ReplayActive") is True) and bc.token_path().is_file()
          and prop("Error") == "", "StartReplay (Settings) asks again, the token is saved, it runs")
    call_async("StopReplay")
    box = call_async("StartReplay")
    check(wait(lambda: "answer" in box, 10) and box["answer"] == "ok" and wait(lambda: prop("ReplayActive") is True),
          f"off and on at once: StartReplay waits for the old buffer to stop, then 'ok', not 'busy' ({box})")

    # ---- a plain recording (replay off): its own recorder, CPU fallback, the tray
    settings(replay=False)
    starts = len(argv_lines())
    check(call("StopReplay") == "ok" and wait(lambda: prop("ReplayActive") is False),
          "StopReplay (Settings turns it off): the replay buffer stops")
    trays.clear()
    check(call("ToggleRecording") == "started" and wait(lambda: prop("Recording") is True)
          and prop("ReplayActive") is False and len(argv_lines()) == starts + 1 and "-r" not in argv_lines()[-1],
          "Win+Alt+R just as the replay buffer stops: one plain recording starts once it is gone; replay stays off")
    args = argv_lines()[-1] if len(argv_lines()) > starts else []
    out = Path(args[args.index("-o") + 1]) if "-o" in args else Path("/none")
    check("-r" not in args and args[args.index("-fallback-cpu-encoding") + 1] == "yes" and out.parent == folder
          and re.fullmatch(r"Recording \d{4}-\d\d-\d\d \d\d-\d\d-\d\d\.mp4", out.name) and args[:2] == ["-w", "portal"],
          f"a plain recording: no buffer, CPU encoding as a fallback, straight to 'Recording <date>.mp4' ({args})")
    check(wait(lambda: bool(trays)) and prop("RecordingSince") > 0, "the tray icon shows while it records")
    spin(1.2)
    notes_before = len(notes)
    check(call("ToggleRecording") == "stopped" and wait(lambda: len(notes) > notes_before)
          and last_note().get("title") == "Recording saved" and out.is_file()
          and re.fullmatch(r"0:0[1-3]", last_note().get("body", "")) and wait(lambda: prop("Recording") is False),
          f"Win+Alt+R again: SIGINT, the file is kept and 'Recording saved' with its length, although the recorder "
          f"was gone before its hook called back ({last_note().get('body')})")

    notes_before = len(notes)
    check(call("ToggleRecording") == "started" and wait(lambda: prop("Recording") is True), "a plain recording again")
    (fake / "full").write_text("")          # the disk fills up while it records
    check(wait(lambda: len(notes) > notes_before, 5), "the disk is full: the plain recording stops by itself")
    spin(0.8)                               # the save hook of the recorder that is gone
    (fake / "full").unlink()
    check(bodies(notes_before) == ["Captures: Couldn't save the recording. The disk is full."]
          and prop("Recording") is False,
          f"a plain recording on a full disk: the same message, never 'Recording saved' ({bodies(notes_before)})")
    check(unfinished() == [other.name], f"B623: and its file does not stay either ({unfinished()})")

    said = fill_up()
    check(said == [ends_early], f"the disk is almost full: a plain recording ends in time too, and says why ({said})")
    notes_before, starts = len(notes), len(argv_lines())
    answer = call("ToggleRecording")
    wait(lambda: len(notes) > notes_before, 3)
    check(answer == "no-space" and len(argv_lines()) == starts
          and bodies(notes_before) == ["Captures: Not enough free space for captures."],
          f"and none starts with that little room ({answer}, {bodies(notes_before)})")
    free.unlink()

    # ---- the recorder dies during a recording (a reset of the graphics card): say so, and do not blame the replay
    def lose_recording() -> list[str]:
        notes_before = len(notes)
        if call("ToggleRecording") != "started" or not wait(lambda: prop("Recording") is True):
            return ["no recording"]
        os.kill(int((fake / "pid").read_text()), signal.SIGKILL)
        wait(lambda: len(notes) > notes_before, 3)
        spin(0.3)
        return bodies(notes_before) + (["still shown as recording"] if prop("Recording") else [])
    lost = "Captures: The recording stopped and couldn't be saved."
    marker.unlink(missing_ok=True)
    settings(replay=True, when="gamemode")
    call("Reload")
    said = [lose_recording() for _ in range(3)]
    check(said == [[lost]] * 3, f"the recorder dies during a recording: one message each time ({said})")
    notes_before, had = len(notes), set(folder.glob("Recording *.mp4"))
    call_async("ToggleRecording")
    wait(lambda: set(folder.glob("Recording *.mp4")) - had, 5)
    os.kill(int((fake / "pid").read_text()), signal.SIGKILL)       # it dies while it starts
    wait(lambda: len(notes) > notes_before, 3)
    spin(0.3)
    check(len(notes) == notes_before + 1 and unfinished() == [other.name],
          f"B623: a recorder that dies while it starts leaves no file either ({bodies(notes_before)}, {unfinished()})")
    marker.write_text("")
    check(wait(lambda: prop("ReplayActive") is True, 4) and prop("Error") == "",
          f"three lost recordings do not turn Record what happened off: it starts in game mode ({prop('Error')!r})")
    said = lose_recording()
    check(said == [lost] and wait(lambda: prop("ReplayActive") is True, 6),
          f"the same for a recording inside the replay session; the replay buffer starts again ({said})")
    check(unfinished() == [other.name],
          f"B623: a recording that was lost leaves no file that nothing can play ({unfinished()})")
    trash = home / ".local/share/Trash"
    binned = sorted((trash / "files").glob("*.mp4"))
    check(len([p for p in binned if p.name.startswith("Recording ")]) >= 4 and all(p.stat().st_size for p in binned)
          and all(f"Path={quote(str(folder))}/" in (trash / "info" / f"{p.name}.trashinfo").read_text() for p in binned),
          f"B623: it is in the trash, where a special tool may still rescue a long recording ({[p.name for p in binned]})")
    settings(replay=False)
    call("StopReplay")
    wait(lambda: prop("ReplayActive") is False)
    spin(0.5)
    notes_before = len(notes)
    call("ToggleRecording")
    wait(lambda: prop("Recording") is True)
    (fake / "ends").write_text("")
    wait(lambda: len(notes) > notes_before, 5)
    spin(0.5)
    (fake / "ends").unlink()
    check([n["title"] for n in notes[notes_before:]] == ["Recording saved"] and prop("Recording") is False,
          f"a recorder that ends in order by itself (exit 3) has saved the recording: only that is said "
          f"({bodies(notes_before)})")

    # ---- a screenshot (the controller overlay's Screenshot): Spectacle in the background, into the Captures folder
    notes_before, signals_before = len(notes), len(saved_signals)
    answer = call("TakeScreenshot")
    shots = sorted(folder.glob("Screenshot *.png"))
    spectacle_args = (tmp / "spectacle.log").read_text() if (tmp / "spectacle.log").exists() else ""
    check(answer == "saved" and len(shots) == 1 and re.fullmatch(r"Screenshot \d{4}-\d\d-\d\d \d\d-\d\d-\d\d\.png",
                                                                 shots[0].name)
          and spectacle_args.startswith("--background --nonotify --current --output"),
          f"TakeScreenshot: Spectacle quietly in the background, one monitor, 'Screenshot <date>.png' in Captures ({answer}, "
          f"{[p.name for p in shots]})")
    check(wait(lambda: len(notes) > notes_before and len(saved_signals) > signals_before)
          and last_note().get("title") == "Screenshot saved" and saved_signals[-1] == (str(shots[0]) if shots else "",
                                                                                        "screenshot"),
          "TakeScreenshot: 'Screenshot saved' and the Saved signal")
    (tmp / "spectacle.fail").touch()
    notes_before = len(notes)
    check(call("TakeScreenshot") == "failed" and wait(lambda: len(notes) > notes_before)
          and last_note().get("body") == "Couldn't take a screenshot.", "TakeScreenshot: a failed capture is one line")
    (tmp / "spectacle.fail").unlink()

    # ---- the command line tool (Win+Alt+G and Win+Alt+R run it)
    cli = subprocess.run([sys.executable, str(CLI), "replay"], env=env, capture_output=True, text=True, timeout=30)
    check(cli.returncode == 0 and "off" in cli.stdout, f"bugos-captures replay -> SaveReplay ({cli.stdout.strip()})")
    cli = subprocess.run([sys.executable, str(CLI), "status"], env=env, capture_output=True, text=True, timeout=30)
    check(cli.returncode == 0 and "ReplayActive" in cli.stdout, "bugos-captures status shows the properties")

    # ---- signing out while Record what happened runs: the recorder that stops for that does not come back (B622)
    def sign_out(first: str) -> tuple[bool, int, bool]:
        """Stop the running service. (did Record what happened run, how many recorders were started while it stopped, is
        the permission for the screen still there)"""
        settings(replay=True, when="always")
        call("StartReplay")
        ran, starts = wait(lambda: prop("ReplayActive")), len(argv_lines())
        recorder, seen = int((fake / "pid").read_text()), len(journal.read_text())
        if first == "recorder":       # systemd does that: the recorder has a scope of its own, After= the service
            os.kill(recorder, signal.SIGINT)
            wait(lambda: f"pid {recorder} ended" in journal.read_text()[seen:])
        elif first == "start":        # Change… for the screen was clicked: a new recorder waits for this one to end
            os.kill(recorder, signal.SIGSTOP)
            call_async("ChooseScreen")
            wait(lambda: "ChooseScreen from" in journal.read_text()[seen:])
        service.terminate()
        wait(lambda: "stopping (signal)" in journal.read_text()[seen:])
        if first == "start":
            os.kill(recorder, signal.SIGCONT)
        wait(lambda: service.poll() is not None, 15)
        spin(0.5)
        return ran, len(argv_lines()) - starts, bc.token_path().is_file()
    said = {}
    for first in ("start", "recorder", "service"):
        said[first] = sign_out(first)
        if first != "service":
            service = start_service()
    check(all(x == (True, 0, True) for x in said.values()),
          f"signing out while Record what happened runs: no recorder is started any more, whatever ends first ({said})")

    # ---- stops on SIGTERM and writes 'not running'
    check(service.poll() is not None and not bc.read_state()["running"],
          "SIGTERM (sign-out): the service stops and its state says so")
    cli = subprocess.run([sys.executable, str(CLI), "record"], env=env, capture_output=True, text=True, timeout=30)
    spawned = (tmp / "spawned.log").read_text()
    check(cli.returncode == 1 and "notify-send" in spawned and "Couldn't start Captures." in spawned
          and f"category:{bc.CATEGORY}" in spawned,
          "bugos-captures record without the service: 'Couldn't start Captures.' (notify-send, same category)")
    log_text = journal.read_text() if journal.exists() else ""
    check("gpu-screen-recorder 5.12.3, amd, wayland" in log_text and "buffer about" in log_text
          and "-replay-storage ram" in log_text,
          "the journal gets the numbers: version, vendor, codecs, the full command, the buffer size")

    # ---- without a hardware encoder: no replay, a short reason
    (fake / "info.txt").write_text(SOFTWARE_INFO)
    settings(replay=True, when="always")
    service = start_service()
    check(call("StartReplay") == "unsupported" and prop("ReplayActive") is False,
          "no hardware encoder: StartReplay says 'unsupported' (the page shows 'Not supported on this graphics card.')")
    service.terminate()
    wait(lambda: service.poll() is not None, 15)
    noise = [line for line in (tmp / "service.log").read_text().splitlines() if "deprecated" in line]
    check(not noise, f"no warning in the journal about an old name of GLib (B390; {noise[:3]})")

    for fd in pipes:
        try:
            os.close(fd)
        except OSError:
            pass
    sysbus.terminate()
    sysbus.wait(5)
    if failures:
        print("---- service log", (tmp / "service.log").read_text()[-4000:], sep="\n")
    shutil.rmtree(tmp, ignore_errors=True)
    return failures


# ================================================================================================ main part ===

def gi_python() -> str | None:
    for py in (os.environ.get("BUGOS_GI_PYTHON"), sys.executable, "/usr/bin/python3", "/usr/bin/python3.12"):
        if py and Path(py).exists() and subprocess.run(
                [py, "-c", "import gi; gi.require_version('Gio', '2.0'); from gi.repository import Gio"],
                capture_output=True, check=False).returncode == 0:
            return py
    return None


def main() -> int:  # noqa: C901, PLR0915
    tmp = Path(tempfile.mkdtemp(prefix="bugos-captures-test-"))
    home = tmp / "home"
    home.mkdir()
    os.environ.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"), XDG_CACHE_HOME=str(home / ".cache"),
                      XDG_RUNTIME_DIR=str(tmp / "run"), LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", LANGUAGE="",
                      BUGOS_INSTELLINGEN_VOORBEELD="1", BUGOS_SYS=str(tmp / "sys"),
                      QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    os.environ.pop("BUGOS_GSR", None)
    sys.path.insert(0, str(PY))
    import bugos_base
    import bugos_captures as bc

    print("== 1. bugos_captures")
    check(bc.load_settings() == bc.DEFAULTS and bc.DEFAULTS["replay"] is False and bc.DEFAULTS["when"] == "gamemode"
          and bc.DEFAULTS["seconds"] == 30 and bc.DEFAULTS["mic"] is False,
          "settings: no file -> the defaults (replay off, in game mode, 30 s, game audio, no microphone)")
    bc.settings_path().parent.mkdir(parents=True)
    bc.settings_path().write_text("{broken")
    check(bc.load_settings() == bc.DEFAULTS, "settings: a broken file -> the defaults")
    # B623: a file that nothing can play is only one without any index; everything else may play, and stays.
    def box(kind: bytes, data: bytes = b"", size: int | None = None) -> bytes:
        return (8 + len(data) if size is None else size).to_bytes(4, "big") + kind + data
    start, data, index = box(b"ftyp", b"isom0000isommp42") + box(b"free"), box(b"mdat", b"d" * 30), box(b"moov", b"i" * 40)
    big = b"\0\0\0\1mdat" + (16 + 30).to_bytes(8, "big") + b"d" * 30
    files = {"empty": (b"", True), "the recorder is gone": (start + box(b"mdat", b"d" * 30, 0), True),
             "ends before the index": (start + data, True), "ends before the index, large": (start + big, True),
             "ends in the first box": (start[:12], True),
             "finished": (start + data + index, False), "finished, large": (start + big + index, False),
             "cut off inside the index": (start + data + index[:20], False),
             "in pieces, index first": (start + index + box(b"moof", b"m" * 9) + box(b"mdat", b"d" * 30, 0), False),
             "a broken size": (start + box(b"mdat", b"d" * 30, 5), False), "no mp4": (b"\x1aE\xdf\xa3 a webm file", False),
             "not there": (None, False)}
    wrong = []
    for name, (content, never) in files.items():
        file = tmp / f"{name}.mp4"
        if content is not None:
            file.write_bytes(content)
        if bc.never_plays(file) is not never:
            wrong.append(name)
    check(not wrong, f"B623: nothing plays an mp4 file without an index; with any doubt it stays ({wrong})")
    # B381: one value of another kind (a damaged file, or one edited by hand) is that setting's default; the rest stays.
    wrong = []
    for key in bc.DEFAULTS:
        for value in (None, 1, 30.0, 1e400, "x", "", ["high"], {"a": 1}, "/a\0b"):
            bc.settings_path().write_text(json.dumps({**bc.DEFAULTS, "cursor": False, key: value}))
            expected = {**bc.DEFAULTS, "cursor": False, key: bc.DEFAULTS[key]}
            try:
                got = bc.load_settings()
            except Exception as e:  # noqa: BLE001
                got = f"{type(e).__name__}: {e}"
            if json.dumps(got, sort_keys=True) != json.dumps(expected, sort_keys=True):
                wrong.append((key, value, got if isinstance(got, str) else got[key]))
    check(not wrong, f"settings: a value of another kind is that setting's default ({wrong})")
    bc.settings_path().write_text(json.dumps({"replay": "yes", "seconds": 45, "fps": True, "quality": "ultra",
                                              "codec": "vp9", "folder": "relative/path", "when": "never",
                                              "mic": True, "extra": 1}))
    s = bc.load_settings()
    check(s == {**bc.DEFAULTS, "mic": True}, f"settings: unknown keys and wrong values fall back per key ({s})")
    written = bc.save_settings({**bc.DEFAULTS, "replay": True, "seconds": 600, "folder": "/data/clips"})
    check(written["seconds"] == 600 and bc.load_settings() == written and not list(bc.config_dir().glob("*.tmp")),
          "settings: saved atomically and read back")
    on = {**bc.DEFAULTS, "replay": True}
    check([bc.should_replay(on, g, b) for g, b in ((False, False), (True, False), (True, True))] == [False, True, False]
          and bc.should_replay({**on, "battery": True}, True, True) and bc.should_replay({**on, "when": "always"}, False, False)
          and not bc.should_replay(bc.DEFAULTS, True, False),
          "when it runs: only in game mode (default) or always; paused on battery unless allowed; never when off")

    check(bc.default_folder() == home / "Videos/Captures" and bc.display_folder(bc.default_folder()) == "~/Videos/Captures",
          "folder: ~/Videos/Captures by default, shown as '~/Videos/Captures'")
    (home / ".config/user-dirs.dirs").write_text('XDG_VIDEOS_DIR="$HOME/Video\'s"\n')
    bugos_base.TAAL = "nl"
    check(bc.default_folder() == home / "Video's/Opnamen" and bc.base_name("regular", datetime(2026, 12, 16, 9, 5, 7))
          == "Opname 2026-12-16 09-05-07", "folder in Dutch: the Videos folder from user-dirs.dirs, 'Opnamen'; 'Opname ...'")
    bugos_base.TAAL = "en"
    (home / ".config/user-dirs.dirs").write_text('XDG_VIDEOS_DIR="$HOME"\n')
    check(bc.videos_dir() == home / "Videos", "folder: a Videos dir set to $HOME itself is ignored (like Windows)")
    (home / ".config/user-dirs.dirs").unlink()
    check(bc.captures_folder({**bc.DEFAULTS, "folder": "/data/clips"}) == Path("/data/clips"), "folder: a chosen folder")

    when = datetime(2026, 12, 16, 21, 4, 11)
    clipdir = tmp / "clips"
    clipdir.mkdir()
    check(bc.base_name("replay", when) == "Clip 2026-12-16 21-04-11"
          and bc.base_name("regular", when) == "Recording 2026-12-16 21-04-11", "names: 'Clip <date> <time>', 'Recording ...'")
    (clipdir / "Clip 2026-12-16 21-04-11.mp4").write_bytes(b"")
    (clipdir / "Clip 2026-12-16 21-04-11 (2).mp4").write_bytes(b"")
    check(bc.free_name(clipdir, "Clip 2026-12-16 21-04-11").name == "Clip 2026-12-16 21-04-11 (3).mp4",
          "names: a clash gets ' (2)', ' (3)'")
    raw = clipdir / "Replay_2026-12-16_21-04-11.mp4"
    raw.write_bytes(b"")
    check(bc.final_name(raw, "replay").name == "Clip 2026-12-16 21-04-11 (3).mp4"
          and bc.final_name(clipdir / "Video_2026-01-02_03-04-05.mp4", "regular").name == "Recording 2026-01-02 03-04-05.mp4"
          and bc.final_name(clipdir / "my own.mp4", "replay").name == "my own.mp4",
          "names: gpu-screen-recorder's Replay_/Video_ names become ours; other names stay")
    check(bc.inside(clipdir / "a.mp4", clipdir) and not bc.inside(clipdir, clipdir)
          and not bc.inside(clipdir / "../x.mp4", clipdir), "inside: only files in the folder")

    amd, intel, nvidia, sw, none = (bc.parse_info(x) for x in (AMD_INFO, INTEL_INFO, NVIDIA_INFO, SOFTWARE_INFO, ""))
    check(amd.ok and amd.version == "5.12.3" and amd.vendor == "amd" and amd.display_server == "wayland"
          and amd.hardware == ["h264", "hevc", "av1"] and amd.portal and amd.app_audio
          and amd.monitors == [("DP-1", "5120x2160"), ("HDMI-A-1", "2560x1440")] and amd.replay_supported,
          f"--info (AMD, RX 9070 XT): version, vendor, H.264/HEVC/AV1, portal, two monitors ({amd})")
    check(intel.hardware == ["h264", "hevc"] and intel.replay_supported and nvidia.vendor == "nvidia"
          and not nvidia.app_audio and nvidia.replay_supported, "--info: Intel without AV1, Nvidia")
    check(sw.ok and not sw.replay_supported and sw.record_supported and not none.ok and not none.record_supported
          and bc.Info.from_dict(amd.as_dict()) == amd and bc.Info.from_dict("junk") == bc.Info(),
          "--info: CPU only -> recording but no replay; nothing -> not supported; round trip through the state file")
    check(bc.summary(amd).startswith("gpu-screen-recorder 5.12.3, amd, wayland, codecs h264 hevc"),
          "--info: one journal line")

    base = {**bc.DEFAULTS, "folder": str(clipdir)}
    r = bc.build_args({**base, "seconds": 180}, amd, "replay")
    check(r[1:3] == ["-w", "portal"] and "screen" not in r and "kms" not in " ".join(r)
          and r[r.index("-replay-storage") + 1] == "ram" and r[r.index("-r") + 1] == "180"
          and r[r.index("-ro") + 1] == str(clipdir) and r[r.index("-o") + 1] == str(clipdir) and r[-2:] == ["-v", "no"]
          and r[r.index("-restore-portal-session") + 1] == "yes" and r[r.index("-c") + 1] == "mp4",
          f"arguments (replay): portal only, RAM by default, -ro for recordings in the same session ({r})")
    rec = bc.build_args(base, amd, "record", clipdir / "x.mp4")
    check("-r" not in rec and rec[rec.index("-o") + 1] == str(clipdir / "x.mp4")
          and rec[rec.index("-fallback-cpu-encoding") + 1] == "yes", "arguments (record): a file, CPU fallback")
    check(bc.audio_arg({"audio": True, "mic": True}) == "default_output|default_input"
          and bc.audio_arg({"audio": False, "mic": True}) == "default_input" and bc.audio_arg({}) is None
          and "-a" not in bc.build_args({**base, "audio": False}, amd, "replay"),
          "audio: game audio and microphone merged into one track; none -> no -a")
    check(bc.codec_arg({"codec": "av1"}, amd) == "av1" and bc.codec_arg({"codec": "av1"}, intel) == "auto"
          and bc.codec_arg({"codec": "hevc"}, None) == "auto" and bc.codec_arg({"codec": "auto"}, amd) == "auto",
          "codec: the chosen one when the card encodes it, else Automatic")
    cursor_off = bc.build_args({**base, "cursor": False, "quality": "standard", "fps": 120}, amd, "replay")
    check(cursor_off[cursor_off.index("-cursor") + 1] == "no" and cursor_off[cursor_off.index("-q") + 1] == "high"
          and cursor_off[cursor_off.index("-f") + 1] == "120", "cursor, quality and frame rate reach the recorder")
    check(bc.estimate_mb({**base, "quality": "high", "seconds": 30}) == 75, "buffer estimate for the journal (75 MB)")

    # What the recorder prints (5.12.3, src/main.cpp and src/encoder/encoder.c), and what that means.
    no_space = "to muxer, reason: No space left on device (-28)"
    raw_clip, raw_video = "/d/Captures/Replay_2026-12-16_21-04-11.mp4", "/d/Captures/Video_2026-12-16_21-05-00.mp4"
    says = {
        "saved": (["Started recording", "Stopped recording", raw_video, raw_clip], ["started", "stopped"]),
        "a full disk": ([f"gsr error: Failed to write frame index 0 {no_space}", "gsr error: end: failed to write trailer",
                         raw_clip], ["no-clip full"]),
        "recording, full": (["Started recording",
                             f"gsr error: gsr_encoder_receive_packets: failed to write frame index 0 {no_space}",
                             "gsr error: end: failed to write trailer", "gsr error: Failed to save recording", raw_clip],
                            ["started", "cannot-write full", "no-recording full"]),
        "both at once": (["gsr error: end: failed to write trailer", "gsr error: end: failed to write trailer",
                          "gsr error: Failed to save recording", raw_clip], ["no-recording", "no-clip"]),
        "one odd frame": (["gsr error: gsr_encoder_receive_packets: failed to write frame index 1 to muxer, reason: "
                           "Invalid argument (-22)", "Stopped recording", raw_video], ["stopped"]),
        "no folder": (["gsr error: failed to create directory: /d/Captures",
                       f"gsr error: start: could not open '{raw_clip}': No such file or directory",
                       "gsr error: failed to create directory: /d/Captures",
                       f"gsr error: start: could not open '{raw_video}': Permission denied",
                       "gsr error: Failed to start recording"], ["no-clip folder", "no-start folder"]),
        "the drive is gone": (["gsr error: gsr_encoder_receive_packets: failed to write frame index 0 to muxer, reason: "
                               "Input/output error (-5)"], ["cannot-write folder"]),
        "another device": (["gsr error: gsr_kms: No such device", "gsr error: Failed to start recording"], ["no-start"]),
        "at once": (["gsr error: failed to save replay: failed to find a video keyframe. perhaps replay was saved too "
                     "fast, before anything has been recorded"], ["too-soon"]),
        "no memory": (["gsr error: failed to save replay: failed to clone replay buffer",
                       "gsr error: Failed to save replay"], ["no-clip", "no-clip"]),
    }
    for name, (lines, want) in says.items():
        heard = bc.RecorderOutput()
        got = [" ".join(x for x in heard.read(line) if x) for line in lines]
        check([x for x in got if x] == want, f"the recorder's lines, {name}: {want} ({got})")
    plain = bc.RecorderOutput(Path("/d/Captures/Recording 2026-12-16 21-04-11 (2).mp4"))
    got = [plain.read(x) for x in (f"gsr error: gsr_encoder_receive_packets: failed to write frame index 0 {no_space}",
                                   "Failed to write trailer")]
    check(got == [("cannot-write", "full"), ("no-recording", "full")]
          and plain.broken == {bc.capture_key(Path("Recording 2026-12-16 21-04-11 (2).mp4"), "regular")}
          and bc.capture_key(Path(raw_clip), "replay") == bc.capture_key(Path("Clip 2026-12-16 21-04-11 (3).mp4"), "replay")
          and not plain.broken & {bc.capture_key(Path(raw_clip), "replay")},
          f"the recorder's lines, a plain recording that could not be finished: not saved ({got})")

    check([bc.length_text(x) for x in (1, 15, 60, 119, 180)]
          == ["1 second", "15 seconds", "1 minute", "1 minute", "3 minutes"]
          and bc.short_length(600) == "10 min" and bc.duration_text(252) == "4:12" and bc.duration_text(3725) == "1:02:05",
          "texts: '30 seconds', '10 min', '4:12', '1:02:05'")
    # Where the replay buffer lives: the setting, and a guard for buffers too large for the memory.
    s5k = {**base, "seconds": 600, "quality": "very_high"}
    check(bc.load_settings()["storage"] == "ram" and bc.estimate_mb(s5k) == 2625 and bc.estimate_mb(s5k, amd) == 7875
          and bc.replay_storage(base, amd, 65536) == "ram" and bc.replay_storage(s5k, amd, 65536) == "ram"
          and bc.replay_storage(s5k, amd, 16384) == "disk" and bc.replay_storage({**base, "storage": "disk"}, amd, 65536)
          == "disk" and bc.replay_storage(base, None, None) in ("ram", "disk"),
          "storage: RAM by default; 10 min at Very high on the 5K screen (about 7.9 GB) stays in RAM with 64 GB but "
          "goes to disk with 16 GB; 'Disk' chosen -> disk")
    d = bc.build_args({**base, "storage": "disk"}, amd, "replay", mem_mb=65536)
    check(d[d.index("-replay-storage") + 1] == "disk" and bc.build_args(s5k, amd, "replay", mem_mb=16384)[
          bc.build_args(s5k, amd, "replay", mem_mb=16384).index("-replay-storage") + 1] == "disk"
          and bc._valid({"storage": "tape"})["storage"] == "ram",
          "arguments: -replay-storage disk when chosen or when the buffer is too large; unknown values -> RAM")
    bc.write_state({"pid": os.getpid(), "replay": True, "recording": False})
    alive = bc.read_state()
    bc.write_state({"pid": 2 ** 22 + 12345, "replay": True, "recording": True})
    dead = bc.read_state()
    check(alive["running"] and alive["replay"] and not dead["running"] and not dead["replay"] and not dead["recording"],
          "state: a service that is gone counts as not running")
    (tmp / "sys/class/power_supply/BAT0").mkdir(parents=True)
    (tmp / "sys/class/power_supply/hidpp_battery_0").mkdir(parents=True)
    (tmp / "sys/class/power_supply/hidpp_battery_0/type").write_text("Battery\n")
    (tmp / "sys/class/power_supply/hidpp_battery_0/scope").write_text("Device\n")
    no_laptop = bc.has_battery()
    (tmp / "sys/class/power_supply/BAT0/type").write_text("Battery\n")
    check(not no_laptop and bc.has_battery(), "laptop: a system battery counts, a wireless mouse's battery does not")

    print("== 1b. the save hook on its own")
    env = {**os.environ, "BUGOS_PYTHON": str(PY), "BUGOS_THUMBNAILER": "/nonexistent", "DBUS_SESSION_BUS_ADDRESS":
           f"unix:path={tmp}/no-bus"}
    raw2 = clipdir / "Video_2026-03-04_05-06-07.mp4"
    raw2.write_bytes(b"")
    h = subprocess.run([sys.executable, str(HOOK), str(raw2), "regular"], env=env, capture_output=True, text=True)
    check((clipdir / "Recording 2026-03-04 05-06-07.mp4").is_file() and not raw2.exists() and h.returncode == 1,
          "hook: renames Video_<date> to 'Recording <date>.mp4' even when the service cannot be told (exit 1)")
    shot = clipdir / "Screenshot_2026-03-04_05-06-07.png"
    shot.write_bytes(b"")
    h = subprocess.run([sys.executable, str(HOOK), str(shot), "screenshot"], env=env, capture_output=True, text=True)
    h2 = subprocess.run([sys.executable, str(HOOK)], env=env, capture_output=True, text=True)
    check(h.returncode == 0 and shot.exists() and h2.returncode == 2, "hook: screenshots are left alone; no arguments -> usage")

    print("== 2. the service on a private bus")
    gi_py = gi_python()
    if not gi_py or not shutil.which("dbus-run-session") or not shutil.which("gdbus"):
        check(False, f"the D-Bus part needs python3-gi, dbus-run-session and gdbus (python with gi: {gi_py})")
    else:
        p = subprocess.Popen(["dbus-run-session", "--", gi_py, "-u", str(Path(__file__).resolve()), "--bus"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True,
                             env={**os.environ, "BUGOS_INSTELLINGEN_VOORBEELD": ""})
        try:
            out, err = p.communicate(timeout=300)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            out, err = p.communicate()
            err += "\n(timed out)"
        sys.stdout.write(out)
        lines = [x for x in out.splitlines() if x.startswith(("OK", "FAIL"))]
        check(p.returncode == 0 and len(lines) >= 40,
              f"the D-Bus part ran to the end ({len(lines)} checks, exit {p.returncode}) {err[-1500:] if p.returncode else ''}")

    print("== 3. the Settings page (preview)")
    page_part(tmp, bc)

    print("== 4. the files")
    files_part()

    shutil.rmtree(tmp, ignore_errors=True)
    print("\nAll good." if not failures else f"\n{failures} check(s) failed.")
    return 1 if failures else 0


def page_part(tmp: Path, bc) -> None:  # noqa: PLR0915
    import bugos_config as bi
    loader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files/usr/bin/bugos-settings"))
    spec = importlib.util.spec_from_loader("instellingen", loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["instellingen"] = mod
    loader.exec_module(mod)
    from PySide6.QtCore import QThreadPool
    import bugos_settings_captures as sc

    app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
    check([k.__name__ for k in mod.GROEP_VAN["captures"].paginas]
          == ["AppsPagina", "ProgrammasPagina", "WindowsAppsPage", "SpelenPagina", "ConsoleModePage", "CapturesPage", "GraphicsCardPage"]
          and mod.GROEP_VAN["captures"].uen == "Your apps, default apps, Windows apps, gaming, captures and graphics card.",
          "Settings: 'captures' in Apps and gaming, after Gaming and Console mode and before Graphics card, "
          "with the new subtitle")

    def settle() -> None:
        for _ in range(6):
            QThreadPool.globalInstance().waitForDone(5000)
            app.processEvents()

    bc.settings_path().unlink(missing_ok=True)
    window = mod.Instellingen("start")
    window.resize(1100, 1000)
    window.show()
    home = window.paginas["start"]
    for words in ("instant replay", "game clip", "captures", "record screen", "opnemen", "shadowplay"):
        home.zoek(words)
        found = [w.titel.text() for w in home.zoek_kaart.findChildren(mod.Rij)]
        check("Captures" in found, f"Settings search: '{words}' finds Captures ({found})")
    home.zoek("")
    window.ga_naar("captures")
    settle()
    page = window.paginas["captures"]
    check(page.folder_row.uitleg.text() == "~/Videos/Captures" and not page.replay_switch.isChecked()
          and not page.when_row.isVisibleTo(page) and not page.length_row.isVisibleTo(page)
          and not page.status_card.isVisibleTo(page) and not page.codec_row.isVisibleTo(page),
          "page: ~/Videos/Captures; Record what happened off, so When and Record the last are hidden; no status line")
    check(not page.fps.knoppen[120].isVisibleTo(page) and page.quality.knoppen["high"].isChecked()
          and page.fps.knoppen[60].isChecked(), "page: 120 fps only with a fast screen; quality High, 60 fps")
    from PySide6.QtWidgets import QLabel
    titles = [w.text() for w in page.findChildren(QLabel) if w.isVisibleTo(page)]
    check("Background recording" in titles and titles.count("Record what happened") == 1,
          f"page: the section is 'Background recording'; 'Record what happened' is only the switch's row ({titles})")
    page.replay_switch.setChecked(True)
    settle()
    check(bc.load_settings()["replay"] is True and page.when_row.isVisibleTo(page) and page.length_row.isVisibleTo(page)
          and not page.battery_row.isVisibleTo(page) and not page.screen_row.isVisibleTo(page),
          "page: switching it on saves captures.json and shows When and Record the last (no battery row on a desktop)")
    page.length.gekozen.emit(180)
    page.when.gekozen.emit("always")
    page.mic_switch.setChecked(True)
    page.quality.gekozen.emit("very_high")
    page.codec.gekozen.emit("av1")
    settle()
    s = bc.load_settings()
    check(s["seconds"] == 180 and s["when"] == "always" and s["mic"] is True and s["quality"] == "very_high"
          and s["codec"] == "av1" and page.save_key_row.titel.text() == "Save a clip",
          f"page: length, when, microphone, quality and codec are saved; the shortcut keeps its name ({s})")
    check(page.advanced_row.property("uitklapbaar") is True and page.advanced_row.property("uitgeklapt") is False,
          "page: Advanced is a collapsed expander")
    check(page.advanced_row.uitleg.text() == "Video codec, replay storage" and not page.storage_row.isVisibleTo(page),
          "page: Advanced (collapsed) names what is inside: video codec, replay storage")
    page.toggle_advanced()
    check(page.codec_row.isVisibleTo(page) and page.advanced_row.property("uitgeklapt") is True
          and all(page.codec.knoppen[c].isVisibleTo(page) for c in bc.CODECS),
          "page: Advanced opens the codec row (the sample card has H.264, HEVC and AV1)")
    check(page.storage_row.isVisibleTo(page) and page.storage_row.titel.text() == "Store the replay in"
          and page.storage.knoppen["ram"].isChecked() and page.storage.knoppen["disk"].text() == "Disk",
          "page: Advanced has 'Store the replay in' [Memory | Disk], Memory chosen")
    page.storage.gekozen.emit("disk")
    settle()
    check(bc.load_settings()["storage"] == "disk", "page: 'Disk' is saved")
    page.storage.gekozen.emit("ram")
    settle()
    # B380: the service says that it is on battery power (here a desktop on its UPS) while the page is open.
    line = page.deps.lines.get("captures-on-battery")
    seen = []
    for on_battery in (True, False):
        bi._VB["captures_state"] = {"running": True, "on_battery": on_battery}
        if hasattr(page, "follow"):
            page.follow.look()
        settle()
        seen.append((line is not None and line.isVisibleTo(page), page.battery_row.isVisibleTo(page)))
    check(seen == [(True, True), (False, False)],
          f"page: on battery power 'Not recording now', with its switch below, and it goes with the charger in ({seen})")

    # The switch never waits for the service: it stays usable while the screen chooser is open, the unit follows the
    # last toggle (never 'enable' and 'disable' at once), and a late answer of an older toggle changes nothing.
    import threading
    calls: list[tuple] = []
    gdbus_calls: list[tuple] = []
    real_systemctl, real_gdbus = sc.systemctl, sc.gdbus_call
    answers = {"StartReplay": "ok"}
    release = threading.Event()
    release.set()
    running = {"n": 0, "max": 0}

    def slow_systemctl(*args):
        running["n"] += 1
        running["max"] = max(running["max"], running["n"])
        time.sleep(0.4 if args[0] == "disable" else 0.05)
        calls.append(args)
        running["n"] -= 1

    def fake_gdbus(method, timeout=300):
        gdbus_calls.append((method, timeout))
        if method == "StartReplay":
            release.wait(10)          # the screen chooser is open until the test lets go
        return answers.get(method, "ok")
    sc.systemctl, sc.gdbus_call = slow_systemctl, fake_gdbus
    real_installed, real_read_state = bc.installed, bc.read_state
    bc.installed = lambda: True        # the page reads the real state now; the recorder is not installed here
    bc.read_state = lambda path=None: {"running": True}
    bi.VOORBEELD = False
    try:
        page.replay_switch.setChecked(False)          # off ...
        app.processEvents()
        check(page.replay_switch.isEnabled(), "page: the switch stays usable while it turns off")
        page.replay_switch.setChecked(True)            # ... and on again right away
        settle()
        check(bc.load_settings()["replay"] is True and calls and calls[-1][0] == "enable" and running["max"] == 1,
              f"page: off then on at once: the unit ends up enabled, never two systemctl at once ({calls})")
        calls.clear()
        gdbus_calls.clear()
        release.clear()
        page.replay_switch.setChecked(False)
        settle()
        page.replay_switch.setChecked(True)            # StartReplay now waits for the 'chooser'
        app.processEvents()
        time.sleep(0.2)
        app.processEvents()
        check(page.replay_switch.isEnabled() and page.replay_switch.isChecked()
              and page.replay_row.uitleg.text() == "Starting…",
              f"page: while the screen chooser is open the switch is on, usable, and the row says 'Starting…' "
              f"({page.replay_row.uitleg.text()!r})")
        check(("StartReplay", sc.START_TIMEOUT) in gdbus_calls and sc.START_TIMEOUT <= 150,
              f"page: StartReplay waits at most {sc.START_TIMEOUT} s, not five minutes ({gdbus_calls})")
        answers["StartReplay"] = "timeout"
        page.replay_switch.setChecked(False)            # cancel: turned off while it starts
        release.set()
        settle()
        check(bc.load_settings()["replay"] is False and not page.replay_switch.isChecked()
              and ("StopReplay", 30) in gdbus_calls and not page.melding.isVisible()
              and calls and calls[-1][0] == "disable",
              f"page: off while starting cancels it; the late 'timeout' of the old start shows nothing ({calls})")
        page.replay_switch.setChecked(True)            # now the start itself fails
        settle()
        check(bc.load_settings()["replay"] is False and not page.replay_switch.isChecked()
              and page.melding.isVisible() and calls[-1][0] == "disable",
              "page: a start that fails ('timeout'): the switch goes back off, one line, the unit disabled again")
        answers["StartReplay"] = "ok"
        page.melding.hide()
        page.replay_switch.setChecked(True)
        settle()
        check(bc.load_settings()["replay"] is True and page.replay_switch.isChecked() and page.replay_switch.isEnabled()
              and page.replay_row.uitleg.text() == "Save the last moments with Win + Alt + G.",
              "page: on -> stays on once the service says 'ok'")
    finally:
        release.set()
        bi.VOORBEELD = True
        bc.installed, bc.read_state = real_installed, real_read_state
        sc.systemctl, sc.gdbus_call = real_systemctl, real_gdbus

    bi._VB["captures_battery"] = True
    bi._VB["captures_state"] = {"running": True, "error": "crashed"}
    page.ververs()
    settle()
    check(page.battery_row.isVisibleTo(page) and page.status_card.isVisibleTo(page)
          and page.status_row.titel.text() == "Record what happened stopped. Turn it off and on to try again.",
          "page: a laptop shows 'Record on battery power'; after three crashes one line says what to do")
    bi._VB["captures_state"] = {"running": False, "info": {"ok": True, "codecs": ["h264_software"], "portal": True}}
    page.ververs()
    settle()
    check(page.replay_row.isVisibleTo(page) and bc.load_settings()["replay"],
          "page: without a hardware encoder but replay still on from before: the section stays, to turn it off")
    page.save(replay=False)
    page.ververs()
    settle()
    check(not page.replay_row.isVisibleTo(page) and not page.replay_section.heading.isVisibleTo(page)
          and page.mic_switch.isEnabled() and page.video_section.isVisibleTo(page)
          and not page.status_card.isVisibleTo(page),
          "page: without a hardware encoder there is no Background recording section (no 'Not supported' line)")
    bi._VB["captures_state"] = {"running": False, "info": {"ok": True, "codecs": [], "portal": True}}
    page.ververs()
    settle()
    check(not page.status_card.isVisibleTo(page) and not page.audio_section.isVisibleTo(page)
          and not page.video_section.isVisibleTo(page) and not page.keys_section.isVisibleTo(page)
          and not page.replay_section.isVisibleTo(page) and page.folder_row.isVisibleTo(page),
          "page: nothing can encode: only the captures folder stays, no line about the graphics card")
    bi._VB["captures_state"] = {"running": False, "info": {"ok": True, "codecs": ["h264"], "portal": True}}
    page.ververs()
    settle()
    check(page.replay_section.isVisibleTo(page) and page.audio_section.isVisibleTo(page),
          "page: an encoder again: the sections come back")
    check(page.beta_label is not None and page.beta_label.isVisibleTo(page), "page: 'Beta' next to the title")
    texts = " ".join(w.text() for w in page.findChildren(sc.QWidget) if hasattr(w, "text") and callable(w.text)
                     and isinstance(w.text(), str))
    check(not any(x in texts for x in ("gpu-screen-recorder", "DP-1", "Mbit", "MB", "pipewire", "portal", "-replay")),
          "page: no program names, connectors or numbers on screen (they go to the journal)")
    check(sc.problem_text("denied") == "Screen capture was not allowed." and sc.problem_text("??")
          == "Couldn't start Record what happened.", "page: short messages for the service's answers")
    bi._VB.pop("captures_state", None)
    bi._VB.pop("captures_battery", None)

    # One name per shortcut: this page, Settings > Keyboard and the .desktop actions KDE's shortcut settings show.
    import bugos_base
    import bugos_config_meer as cm
    desktop = (ROOT / "system_files/usr/share/applications/bugos-captures.desktop").read_text()
    groups = dict(re.findall(r"^\[([^\]]+)\]\n(.*?)(?=^\[|\Z)", desktop, re.S | re.M))

    def names(action: str) -> tuple[str, str]:
        lines = groups.get(f"Desktop Action {action}", "").splitlines()
        get = {x.split("=", 1)[0]: x.split("=", 1)[1] for x in lines if "=" in x}
        return get.get("Name[nl]", ""), get.get("Name", "")
    keyboard = {keys: (nl, en) for _icon, (nl, en), keys in cm.SNELTOETSEN}
    on_page = {}
    for lang in ("nl", "en"):
        bugos_base.TAAL = lang
        p2 = sc.CapturesPage(window)
        on_page[lang] = (p2.save_key_row.titel.text(), p2.record_key_row.titel.text())
        p2.deleteLater()
    bugos_base.TAAL = "en"
    # B706: the folder is on a network drive that is off.
    p3, opened, really = sc.CapturesPage(window), [], (bugos_base.start_process, Path.mkdir)
    bugos_base.start_process = lambda *what: opened.append(what) or True
    Path.mkdir = lambda *_a, **_k: threading.Event().wait(5)
    began = time.monotonic()
    p3.open_button.click()
    took = time.monotonic() - began
    bugos_base.start_process, Path.mkdir = really
    check(took < 1 and [what[0] for what in opened] == ["bugos-files"],
          f"Open folder does not wait for a drive that does not answer ({took:.1f} s, {opened})")
    p3.deleteLater()
    save, record = names("SaveReplay"), names("Record")
    check(save == keyboard.get("Win + Alt + G") == (on_page["nl"][0], on_page["en"][0]) == ("Clip bewaren", "Save a clip")
          and record == keyboard.get("Win + Alt + R") == (on_page["nl"][1], on_page["en"][1])
          == ("Opnemen starten of stoppen", "Start or stop recording"),
          f"shortcuts: one name each in Captures, Settings > Keyboard and the .desktop actions, English and Dutch "
          f"(desktop {save} {record}, keyboard {keyboard.get('Win + Alt + G')} {keyboard.get('Win + Alt + R')}, "
          f"page {on_page})")
    window.close()


def files_part() -> None:  # noqa: PLR0915
    unit = (ROOT / "system_files/usr/lib/systemd/user/bugos-captures.service").read_text()
    check("Type=dbus" in unit and "BusName=org.bugos.Captures" in unit and "ExecStart=/usr/libexec/bugos-captures" in unit
          and "Restart=on-failure" in unit and "StartLimitBurst=3" in unit and "WantedBy=graphical-session.target" in unit
          and "PartOf=graphical-session.target" in unit,
          "user unit: D-Bus type, restarts at most 3 times, part of the graphical session")
    if shutil.which("systemd-analyze"):
        r = subprocess.run(["systemd-analyze", "verify", "--user", "--man=no",
                            str(ROOT / "system_files/usr/lib/systemd/user/bugos-captures.service")],
                           capture_output=True, text=True, check=False)
        bad = [x for x in r.stderr.splitlines() if "bugos-captures.service" in x and "Unknown" in x]
        check(not bad, f"systemd-analyze: no unknown keys in the unit ({bad})")
    dbus = (ROOT / "system_files/usr/share/dbus-1/services/org.bugos.Captures.service").read_text()
    check("Name=org.bugos.Captures" in dbus and "SystemdService=bugos-captures.service" in dbus
          and "Exec=/usr/libexec/bugos-captures" in dbus, "D-Bus service file: activates the user unit")
    desktop = ROOT / "system_files/usr/share/applications/bugos-captures.desktop"
    if shutil.which("desktop-file-validate"):
        r = subprocess.run(["desktop-file-validate", str(desktop)], capture_output=True, text=True, check=False)
        check(r.returncode == 0 and not r.stdout.strip(), f"desktop-file-validate bugos-captures.desktop ({r.stdout})")
    for path in (DAEMON, HOOK, CLI):
        check(os.access(path, os.X_OK) and path.read_text().startswith("#!/usr/bin/python3"),
              f"{path.relative_to(ROOT)} is executable")
    old_names = [x for x in (".register_object(", "GLib.unix_signal_add") if x in DAEMON.read_text()]
    check(not old_names, f"bugos-captures: GLib 2.88 writes a warning for these old names (B390; {old_names})")

    cf = (ROOT / "Containerfile").read_text()
    stage = re.search(r"^FROM (\S+) AS captures\n(.*?)(?=^FROM )", cf, re.S | re.M)
    body = stage.group(2) if stage else ""
    image = re.findall(r"^FROM (\S+)$", cf, re.M)[-1:]
    named = {name: base for base, name in re.findall(r"^FROM (\S+) AS (\S+)$", cf, re.M)}
    while stage is not None and image and image[0] != stage.group(1) and image[0] in named:
        image = [named[image[0]]]   # the finished image is a named stage itself (for 'winefix')
    check(stage is not None and image == [stage.group(1)],
          f"Containerfile: the recorder is built on what BugOS itself is made from, so with the same ffmpeg ({image})")
    check(stage is not None and "sha256sum -c" in body and body.count("exit 1") >= 2 and "|| echo" not in body
          and all("grep -vxFf" in x for x in body.splitlines() if "|| true" in x) and "set -eu" in body,
          "Containerfile: a 'captures' stage that verifies the sha256 and fails loudly (no '|| echo'; '|| true' only "
          "for an empty list of missing libraries)")
    check("-Dcapabilities=false" in body and "-Dsystemd=false" in body and "-Dnvidia_suspend_fix=false" in body
          and "-Dportal=true" in body and "setcap" not in cf and "gsr-kms-server" not in body.replace(
              "never gsr-kms-server", "") and "readelf" in body and "--reuid=65534" in body,
          "Containerfile: portal build without capabilities, systemd units or kms server; libraries checked; runs as a user")
    copies = re.findall(r"^COPY --from=captures (\S+) (\S+)$", cf, re.M)
    check(copies == [("/uit/gpu-screen-recorder", "/usr/bin/gpu-screen-recorder")],
          f"Containerfile: only /usr/bin/gpu-screen-recorder reaches the image ({copies})")
    sha = (ROOT / "build_files/gpu-screen-recorder.sha256").read_text()
    lines = [x for x in sha.splitlines() if x and not x.startswith("#")]
    check(any(re.fullmatch(r"[0-9a-f]{64}  /gsr\.tar\.gz", x) for x in lines) and "GSR_VERSION=5.12.3" in lines
          and any(x.startswith("GSR_UPSTREAM=https://dec05eba.com/snapshot/gpu-screen-recorder.git.5.12.3.tar.gz")
                  for x in lines) and any(x.startswith("GSR_MIRROR=https://") for x in lines),
          "build_files/gpu-screen-recorder.sha256: version, mirror, upstream and one sha256 line")
    lic = ROOT / "system_files/usr/share/licenses/gpu-screen-recorder/LICENSE"
    check(lic.is_file() and "GNU GENERAL PUBLIC LICENSE" in lic.read_text() and "Version 3" in lic.read_text(),
          "the GPL-3.0 licence text ships with the binary")
    notice = (ROOT / "NOTICE.md").read_text()
    check("gpu-screen-recorder 5.12.3" in notice and "GPL-3.0-only" in notice, "NOTICE.md lists gpu-screen-recorder")

    import bugos_tasks as bt
    kind = bt.soort_van("/user.slice/user-1000.slice/user@1000.service/app.slice/app-bugos\\x2dcaptures-1a2b3c4d.scope")
    check(kind[0] == "achtergrond" and kind[1] == "bugos-captures"
          and bt.BEKENDE_NAMEN.get("gpu-screen-reco") == ("Opnamen", "Captures")
          and "gpu-screen-reco" in bt.BESCHERMD_KORT and "bugos-captures" in bt.BESCHERMD_KORT,
          f"Task Manager: the recorder's scope is background, named Captures, and End task is guarded ({kind})")
    other = bt.soort_van("/user.slice/user-1000.slice/user@1000.service/app.slice/app-firefox-1234.scope")
    check(other[0] == "app", "Task Manager: other apps' scopes are still apps")


if __name__ == "__main__":
    if sys.argv[1:] == ["--bus"]:
        sys.exit(1 if bus_part() else 0)
    sys.exit(main())
