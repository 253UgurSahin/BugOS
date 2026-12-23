#!/usr/bin/env python3
"""Tests for Phone Link (Settings > Mobile devices) and Nearby sharing (Settings > Updates and system > Nearby sharing,
the Share picker, 'Share' in Files).

  1. bugos_phone_link without D-Bus: settings and the marker, pairing rules, the share plugin's save folder, the
     received-file notification, transfers (the job server's bookkeeping), the firewall helper call and apply().
  2. Against a fake kdeconnectd on a private session bus (python3-gi + dbus-daemon + busctl, like test_gear.py):
     devices with battery and plugins, the feature switches, Ring, Send, Browse, pairing, renaming, and keeping
     paired devices in line with the settings (phones paused while Phone Link is off, computers share only).
  3. The real bugos-phone-link-agent (python3-dbus) on that bus: 'File received' with Open and Open folder, pairing
     requests the settings do not allow declined, KDE Connect's transfers tracked as org.kde.JobViewServer and
     cancelled from the picker.
  4. The pages, the picker and Files' Share item in sample mode, and hidden without KDE Connect.
  5. The image: units, D-Bus activation, firewalld service, packages, build.sh and style.sh.

The D-Bus parts need a python with python3-gi and python3-dbus (BUGOS_GI_PYTHON=/usr/bin/python3.12 if this one has
none), dbus-daemon and busctl; without them those parts are skipped with a SKIP line.

    QT_QPA_PLATFORM=offscreen python3 tools/test_phone_link.py
"""

from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files/usr/lib/bugos/python"
AGENT = ROOT / "system_files/usr/libexec/bugos-phone-link-agent"
sys.path.insert(0, str(PY))
TMP = Path(tempfile.mkdtemp(prefix="bugos-phone-link-"))
HOME = TMP / "home"
BIN = TMP / "bin"
for d in (HOME / ".config", TMP / "run", BIN):
    d.mkdir(parents=True)
LOG = TMP / "phone-link.log"
CALLS = TMP / "calls.log"
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)
os.environ.update(HOME=str(HOME), XDG_CONFIG_HOME=str(HOME / ".config"), XDG_RUNTIME_DIR=str(TMP / "run"),
                  LANGUAGE="en", LC_ALL="C.UTF-8", BUGOS_PHONE_LINK_LOG=str(LOG), PATH=f"{BIN}:{os.environ['PATH']}",
                  BUGOS_KDECONNECTD=str(TMP / "kdeconnectd"), FAKE_CALLS=str(CALLS))

import bugos_phone_link as pl  # noqa: E402

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


def calls() -> list[str]:
    return CALLS.read_text(encoding="utf-8").splitlines() if CALLS.exists() else []


def logged() -> str:
    return LOG.read_text(encoding="utf-8") if LOG.exists() else ""


def tool(name: str, body: str) -> None:
    (BIN / name).write_text("#!/bin/sh\n" + body)
    (BIN / name).chmod(0o755)


# Every outside program the backend may start logs itself; exit codes come from files.
for name in ("systemctl", "pkexec", "firewall-cmd", "bugos-files", "xdg-open"):
    tool(name, f'echo "{name} $*" >>"$FAKE_CALLS"\n'
               f'[ -f "$FAKE_CALLS.{name}" ] && exit "$(cat "$FAKE_CALLS.{name}")"\nexit 0\n')
HELPER = TMP / "bugos-firewall-root"
HELPER.write_text("#!/bin/sh\nexit 0\n")
HELPER.chmod(0o755)
os.environ["BUGOS_PHONE_LINK_HELPER"] = str(HELPER)


def exit_code(name: str, code: int | None) -> None:
    f = Path(f"{CALLS}.{name}")
    if code is None:
        f.unlink(missing_ok=True)
    else:
        f.write_text(str(code))


# ============================================================================== 1. the backend without D-Bus ===
print("== settings, rules and texts")
check(pl.load() == {"phone_link": False, "nearby": "off", "folder": None}, "defaults: both off, Downloads")
check(pl.clean({"phone_link": 1, "nearby": "all", "folder": "rel/x"}) == {"phone_link": True, "nearby": "off",
                                                                          "folder": None},
      "clean: an unknown mode is Off, a relative folder is the default")
check(not pl.available(), "available: no kdeconnectd, nothing to show")
(TMP / "kdeconnectd").write_text("")
check(pl.available(), "available: kdeconnectd is there")
pl.save({"phone_link": True})
check(pl.marker_path().exists() and pl.load()["phone_link"] and pl.marker_path().name == "phone-link.on",
      "save: Phone Link on writes the settings and the unit's marker (phone-link.on)")
pl.save({"nearby": "mine"})
check(pl.marker_path().exists(), "save: Nearby sharing alone also keeps the daemon wanted")
pl.save({})
check(not pl.marker_path().exists(), "save: both off removes the marker (the unit's condition fails)")
check(pl.downloads_dir() == HOME / "Downloads", "save folder: ~/Downloads without user-dirs.dirs")
(HOME / ".config/user-dirs.dirs").write_text('XDG_DOWNLOAD_DIR="$HOME/Downloads NL"\n')
check(pl.downloads_dir() == HOME / "Downloads NL" and pl.display_folder(pl.downloads_dir()) == "~/Downloads NL",
      "save folder: the XDG Downloads folder, shown with ~")
check(pl.save_folder({"folder": "/srv/in"}) == Path("/srv/in"), "save folder: a chosen folder")

cfg = {"phone_link": True, "nearby": "mine"}
check(pl.pairing_allowed(cfg, "phone", False) and not pl.pairing_allowed(cfg, "desktop", False)
      and not pl.pairing_allowed({"phone_link": False, "nearby": "everyone"}, "phone", False)
      and pl.pairing_allowed({"nearby": "everyone"}, "laptop", False)
      and pl.pairing_allowed({}, "desktop", True),
      "pairing: phones with Phone Link, computers with Everyone nearby, anything while Add is open")
check(not pl.pairing_window_open(), "pairing window: closed")
pl.open_pairing_window()
check(pl.pairing_window_open() and not pl.pairing_window_open(time.time() + pl.PAIRING_WINDOW_S + 1),
      f"pairing window: open, and closed by itself after {pl.PAIRING_WINDOW_S} s")
pl.close_pairing_window()
check(not pl.pairing_window_open(), "pairing window: closed again")
check([pl.valid_id(x) for x in ("a1b2_c3", "", "../x", "a/b", "x" * 129)] == [True, False, False, False, False],
      "device ids: letters, digits and _ only (they go into object paths)")

phone = pl.Device("p1", "Pixel", "phone", True, True, pl.PAIR_PAIRED, "", ["kdeconnect_mousepad",
                  "kdeconnect_share"], ["kdeconnect_mousepad"], {"kdeconnect_mousepad": True,
                                                                 "kdeconnect_share": False}, 50, True)
check(phone.phone and phone.icon == "telefoon" and phone.has("remote") and phone.feature_on("remote")
      and phone.has("send") and not phone.feature_on("send") and not phone.has("ring"),
      "device: a feature is there when a plugin of it is supported, on when all of them are")
check(pl.state_text(phone) == "Connected · 50% battery, charging"
      and pl.state_text(pl.Device("x", "X", "phone", False, True, pl.PAIR_PAIRED)) == "Not connected"
      and pl.state_text(pl.Device("x", "X", "desktop", True, False, pl.PAIR_BY_PEER)) == "Wants to pair",
      "state: connected with battery, not connected, wants to pair")
check(pl.device_wanted({"phone_link": False, "nearby": "mine"}, phone) is False
      and pl.device_wanted({"nearby": "mine"}, pl.Device("c", "C", "desktop")) is True,
      "wanted: a phone follows Phone Link, a computer Nearby sharing")

conf = pl.share_config("dev_1")
conf.parent.mkdir(parents=True)
conf.write_text("[General]\nincoming_path=/old\nother=1\n\n[Extra]\nincoming_path=/keep\n")
pl.write_incoming_path("dev_1", Path('/home/u/In, "x"'))
text = conf.read_text()
check(text.count("incoming_path=") == 2 and 'incoming_path="/home/u/In, \\"x\\""' in text and "other=1" in text
      and "incoming_path=/keep" in text,
      "share plugin: incoming_path in [General] replaced (quoted for QSettings), the rest kept")
pl.write_incoming_path("dev_2", Path("/a"))
check(pl.share_config("dev_2").read_text() == '[General]\nincoming_path="/a"\n', "share plugin: a new config")
check(not pl.write_incoming_path("../x", Path("/a")), "share plugin: a bad id writes nothing")

got = HOME / "Downloads NL/My photo.jpg"
got.parent.mkdir(parents=True)
got.write_bytes(b"x")
GOT_URL = "file://" + str(got).replace(" ", "%20")
check(pl.received_note(GOT_URL, "Pixel") == ("File received", "My photo.jpg from Pixel", got)
      and pl.received_note("https://example.org/", "Pixel") is None
      and pl.received_note("file:///nope/x.jpg", "Pixel") is None,
      "received: a file gets 'File received'; a link or a missing file none")

tr = pl.Transfers()
send = tr.new("org.kde.kdeconnect.daemon", 1, {"title": "Sending to Pixel", "descriptionLabel1": "File",
                                                "descriptionValue1": "a.jpg"})
recv = tr.new("org.kde.kdeconnect.daemon", 1, {})
tr.update(recv, {"descriptionLabel1": "Source", "descriptionValue1": "Pixel", "descriptionLabel2": "Destination",
                 "descriptionValue2": "/x", "processedBytes": 30, "totalBytes": 120})
other = tr.new("org.kde.dolphin", 1, {"title": "Copying"})
tr.update(send, {"processedBytes": 50, "totalBytes": 200})
jobs = {j["id"]: j for j in tr.summary()}
check(len(jobs) == 2 and jobs[send.rsplit("_", 1)[1]]["sending"] and jobs[send.rsplit("_", 1)[1]]["file"] == "a.jpg"
      and jobs[send.rsplit("_", 1)[1]]["percent"] == 25 and not jobs[recv.rsplit("_", 1)[1]]["sending"]
      and jobs[recv.rsplit("_", 1)[1]]["device"] == "Pixel",
      "transfers: KDE Connect's send and receive with progress; another app's job is not listed")
check(tr.cancellable(send.rsplit("_", 1)[1]) == send and tr.cancellable("99") is None, "transfers: cancellable")
tr.terminate(send, 1, "Killed")
tr.terminate(recv, 0, "")
tr.terminate(other, 0, "")
jobs = {j["id"]: j for j in tr.summary()}
check(jobs[send.rsplit("_", 1)[1]]["code"] == 1 and jobs[send.rsplit("_", 1)[1]]["done"]
      and jobs[recv.rsplit("_", 1)[1]]["percent"] == 100 and other not in tr.jobs
      and tr.cancellable(send.rsplit("_", 1)[1]) is None,
      "transfers: ended (cancelled, done) stay a minute; another app's job is forgotten")
check(tr.summary(time.time() + 61) == [], "transfers: finished ones go after a minute")
# The agent runs all session; when nobody opens the Share picker (it asks for the summary), finished transfers still
# go: one photo every ten seconds for a day keeps only the last minute's.
tr2 = pl.Transfers()
_clock = [1_000_000.0]
_real_time = pl.time.time
pl.time.time = lambda: _clock[0]
try:
    for _i in range(8640):
        _job = tr2.new("org.kde.kdeconnect.daemon", 1, {"title": "Receiving"})
        tr2.terminate(_job, 0, "")
        _clock[0] += 10
finally:
    pl.time.time = _real_time
check(len(tr2.jobs) <= 10, f"transfers: finished ones go after a minute without the picker asking ({len(tr2.jobs)} kept)")

print("== on and off (systemctl, the firewall rule)")
check(pl.firewall(True) == "ok" and calls()[-1] == f"pkexec {HELPER} phone-link on", "firewall: pkexec helper on")
exit_code("pkexec", 126)
check(pl.firewall(False) == "cancelled", "firewall: the password dialog cancelled")
exit_code("pkexec", 1)
check(pl.firewall(True) == "failed", "firewall: the helper failed")
exit_code("pkexec", None)
CALLS.write_text("")
check(pl.apply({"phone_link": True}, dict(pl.DEFAULTS)) == "failed"
      and "systemctl --user start bugos-phone-link.service" in calls() and pl.marker_path().exists()
      and "the daemon did not start" in logged(),
      "apply: on, but kdeconnectd does not come up: 'failed' (said once, logged)")
CALLS.write_text("")
check(pl.apply({}, {"phone_link": True, "nearby": "off", "folder": None}) == "ok"
      and calls() == ["systemctl --user stop bugos-phone-link.service", f"pkexec {HELPER} phone-link off"]
      and not pl.marker_path().exists(),
      "apply: both off: the daemon stops and the rule closes")

# ============================================================================== 2. a fake kdeconnectd =========
FAKE = r'''
import json, os, sys
import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib
LOG = open(os.environ["FAKE_LOG"], "a", buffering=1)
which = sys.argv[1]
XML = """<node>
<interface name="org.kde.kdeconnect.daemon">
 <method name="devices"><arg type="b" direction="in"/><arg type="b" direction="in"/>
  <arg type="as" direction="out"/></method>
 <method name="announcedName"><arg type="s" direction="out"/></method>
 <method name="setAnnouncedName"><arg type="s" direction="in"/></method>
 <property name="pairingRequests" type="as" access="read"/>
 <signal name="pairingRequestsChanged"/></interface>
<interface name="org.kde.kdeconnect.device">
 <property name="type" type="s" access="read"/><property name="name" type="s" access="read"/>
 <property name="isReachable" type="b" access="read"/><property name="isPaired" type="b" access="read"/>
 <property name="pairState" type="i" access="read"/><property name="verificationKey" type="s" access="read"/>
 <property name="supportedPlugins" type="as" access="read"/>
 <method name="requestPairing"/><method name="unpair"/><method name="acceptPairing"/><method name="cancelPairing"/>
 <method name="loadedPlugins"><arg type="as" direction="out"/></method>
 <method name="isPluginEnabled"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
 <method name="setPluginEnabled"><arg type="s" direction="in"/><arg type="b" direction="in"/></method>
 <signal name="pairStateChanged"><arg type="i"/></signal></interface>
<interface name="org.kde.kdeconnect.device.battery">
 <property name="charge" type="i" access="read"/><property name="isCharging" type="b" access="read"/></interface>
<interface name="org.kde.kdeconnect.device.share">
 <method name="shareUrls"><arg type="as" direction="in"/></method>
 <signal name="shareReceived"><arg type="s"/></signal></interface>
<interface name="org.kde.kdeconnect.device.findmyphone"><method name="ring"/></interface>
<interface name="org.kde.kdeconnect.device.sftp">
 <method name="mountAndWait"><arg type="b" direction="out"/></method>
 <method name="mountPoint"><arg type="s" direction="out"/></method>
 <method name="getMountError"><arg type="s" direction="out"/></method></interface>
<interface name="org.freedesktop.Notifications">
 <method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/>
  <arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="as" direction="in"/>
  <arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/></method>
 <signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal>
 <signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal></interface>
<interface name="test.Control">
 <method name="Received"><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
 <method name="Requests"><arg type="as" direction="in"/></method>
 <method name="Reachable"><arg type="s" direction="in"/><arg type="b" direction="in"/></method>
 <method name="Action"><arg type="u" direction="in"/><arg type="s" direction="in"/></method>
 <method name="Announce"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
 <method name="State"><arg type="s" direction="out"/></method></interface>
</node>"""
INFO = {i.name: i for i in Gio.DBusNodeInfo.new_for_xml(XML).interfaces}
conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
ALL = ["kdeconnect_battery", "kdeconnect_notifications", "kdeconnect_clipboard", "kdeconnect_share",
       "kdeconnect_findmyphone", "kdeconnect_sftp", "kdeconnect_mousepad", "kdeconnect_presenter", "kdeconnect_ping"]
DEV = {
    "pixel_1": {"type": "phone", "name": "Pixel", "isReachable": True, "isPaired": True, "pairState": 3,
                "verificationKey": "", "supportedPlugins": ALL, "on": [p for p in ALL if "presenter" not in p]},
    "desk_1": {"type": "desktop", "name": "Desk", "isReachable": True, "isPaired": True, "pairState": 3,
               "verificationKey": "", "supportedPlugins": ALL, "on": ALL[:]},
    "lap_1": {"type": "laptop", "name": "Lap", "isReachable": True, "isPaired": False, "pairState": 0,
              "verificationKey": "AB12 CD34", "supportedPlugins": [], "on": []},
}
state = {"name": "BugOS-PC", "requests": [], "battery": {"charge": 77, "isCharging": True}}
ROOT = "/modules/kdeconnect"

def save():
    LOG.write("")

def vtype(iface, name):
    return [p for p in INFO[iface].properties if p.name == name][0].signature

def get(c, sender, path, iface, name):
    if iface == "org.kde.kdeconnect.daemon":
        return GLib.Variant("as", state["requests"])
    if iface == "org.kde.kdeconnect.device.battery":
        return GLib.Variant(vtype(iface, name), state["battery"][name])
    d = DEV[path.rsplit("/", 1)[1]]
    return GLib.Variant(vtype(iface, name), d[name])

def method(c, sender, path, iface, name, params, inv):
    args = params.unpack()
    LOG.write("CALL " + path + " " + name + " " + json.dumps(list(args)) + "\n")
    out = None
    if iface == "org.kde.kdeconnect.daemon":
        if name == "devices":
            out = GLib.Variant("(as)", (list(DEV),))
        elif name == "announcedName":
            out = GLib.Variant("(s)", (state["name"],))
        else:
            state["name"] = args[0]
    elif iface == "org.kde.kdeconnect.device":
        d = DEV[path.rsplit("/", 1)[1]]
        if name == "loadedPlugins":
            # As in the real one: nothing is loaded for a device that is away, also when it is switched on.
            out = GLib.Variant("(as)", ([p for p in d["on"] if p in d["supportedPlugins"] and d["isReachable"]],))
        elif name == "isPluginEnabled":
            out = GLib.Variant("(b)", (args[0] in d["on"],))
        elif name == "setPluginEnabled":
            if args[1] and args[0] not in d["on"]:
                d["on"].append(args[0])
            if not args[1] and args[0] in d["on"]:
                d["on"].remove(args[0])
        elif name in ("requestPairing", "acceptPairing"):
            d.update(isPaired=True, pairState=3, supportedPlugins=["kdeconnect_share", "kdeconnect_ping",
                                                                   "kdeconnect_clipboard"],
                     on=["kdeconnect_share", "kdeconnect_ping", "kdeconnect_clipboard"])
            conn.emit_signal(None, path, iface, "pairStateChanged", GLib.Variant("(i)", (3,)))
        elif name == "unpair":
            d.update(isPaired=False, pairState=0)
        elif name == "cancelPairing":
            d.update(pairState=0)
    elif name == "mountAndWait":
        out = GLib.Variant("(b)", (True,))
    elif name == "mountPoint":
        out = GLib.Variant("(s)", ("/run/user/1000/pixel_1",))
    elif name == "getMountError":
        out = GLib.Variant("(s)", ("",))
    elif name == "Notify":
        state["note"] = state.get("note", 6) + 1
        out = GLib.Variant("(u)", (state["note"],))
    elif name == "Received":
        conn.emit_signal(None, ROOT + "/devices/" + args[0] + "/share", "org.kde.kdeconnect.device.share",
                         "shareReceived", GLib.Variant("(s)", (args[1],)))
    elif name == "Reachable":
        DEV[args[0]]["isReachable"] = args[1]
    elif name == "Requests":
        state["requests"] = list(args[0])
        for dev in args[0]:
            DEV[dev]["pairState"] = 2
        conn.emit_signal(None, ROOT, "org.kde.kdeconnect.daemon", "pairingRequestsChanged", None)
    elif name == "Action":
        conn.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "ActionInvoked",
                         GLib.Variant("(us)", (args[0], args[1])))
    elif name == "State":
        out = GLib.Variant("(s)", (json.dumps({"devices": DEV, "name": state["name"]}),))
    elif name == "Announce":
        # What KDE does for every job (KDynamicJobTracker and KUiServerV2JobTracker, 6.32), from KDE Connect's own connection:
        # look for the job server as org.kde.kuiserver, ask if the program has to show a window of its own, then get a view.
        def ask(service, iface, member, params=None):
            return conn.call_sync(service, "/JobViewServer", iface, member, params, None, 0, 5000, None).unpack()[0]
        try:
            if "org.kde.JobViewServerV2" not in ask("org.kde.kuiserver", "org.freedesktop.DBus.Introspectable",
                                                    "Introspect"):
                answer = "own window: no JobViewServerV2"
            elif ask("org.kde.kuiserver", "org.kde.kuiserver", "requiresJobTracker"):
                answer = "own window: requiresJobTracker"
            else:
                hints = {"title": GLib.Variant("s", "Sending to Pixel"), "descriptionValue1": GLib.Variant("s", args[0])}
                answer = ask("org.kde.JobViewServer", "org.kde.JobViewServerV2", "requestView",
                             GLib.Variant("(sia{sv})", ("org.kde.kdeconnect.daemon", 1, hints)))
        except GLib.Error as e:
            answer = "own window: " + e.message
        out = GLib.Variant("(s)", (answer,))
    inv.return_value(out)

def on_cancel(c, sender, path, iface, signal, params):
    LOG.write("CANCEL " + path + "\n")

if which == "kdeconnectd":
    for dev in DEV:
        p = ROOT + "/devices/" + dev
        conn.register_object(p, INFO["org.kde.kdeconnect.device"], method, get, None)
        for sub, iface in (("battery", "battery"), ("share", "share"), ("findmyphone", "findmyphone"),
                           ("sftp", "sftp")):
            conn.register_object(p + "/" + sub, INFO["org.kde.kdeconnect.device." + iface], method, get, None)
    conn.register_object(ROOT, INFO["org.kde.kdeconnect.daemon"], method, get, None)
    conn.register_object("/test", INFO["test.Control"], method, get, None)
    owner = "org.kde.kdeconnect"
else:
    conn.register_object("/org/freedesktop/Notifications", INFO["org.freedesktop.Notifications"], method, get, None)
    conn.register_object("/test", INFO["test.Control"], method, get, None)   # Action: a click, from the owner
    conn.signal_subscribe(None, "org.kde.JobViewV3", "cancelRequested", None, None, 0, on_cancel)
    owner = "org.freedesktop.Notifications"
Gio.bus_own_name_on_connection(conn, owner, 0, None, None)
LOG.write("ready " + which + "\n")
GLib.MainLoop().run()
'''


def candidates() -> list[str]:
    own = os.environ.get("BUGOS_GI_PYTHON")
    return [own] if own else [sys.executable, "/usr/bin/python3", "python3.12", "python3.13", "python3.11"]


GI_PY = ""
for cand in candidates():
    exe = shutil.which(cand) or cand
    try:
        if subprocess.run([exe, "-c", "import gi, dbus, dbus.mainloop.glib; gi.require_version('Gio','2.0'); "
                           "from gi.repository import Gio"], capture_output=True, timeout=30).returncode == 0:
            GI_PY = exe
            break
    except (OSError, subprocess.SubprocessError):
        continue

FAKE_LOG = TMP / "fake.log"
(TMP / "fake.py").write_text(FAKE, encoding="utf-8")
procs: dict[str, subprocess.Popen] = {}
bus: subprocess.Popen | None = None


@atexit.register
def _clean() -> None:
    for p in [*procs.values(), bus]:
        if p is not None and p.poll() is None:
            p.kill()
    shutil.rmtree(TMP, ignore_errors=True)


def fake_lines() -> list[str]:
    return FAKE_LOG.read_text(encoding="utf-8").splitlines() if FAKE_LOG.exists() else []


def wait_for(cond, seconds: float = 10.0) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return cond()


def start(which: str) -> None:
    before = fake_lines().count(f"ready {which}")
    procs[which] = subprocess.Popen([GI_PY, str(TMP / "fake.py"), which], env={**os.environ, "FAKE_LOG": str(FAKE_LOG)})
    wait_for(lambda: fake_lines().count(f"ready {which}") > before)
    wait_for(pl.running if which == "kdeconnectd" else lambda: True, 5)
    time.sleep(0.3)


def stop(which: str) -> None:
    p = procs.pop(which, None)
    if p is not None:
        p.terminate()
        p.wait(10)


def control(method: str, sig: str = "", *args: str) -> list:
    return pl.call("/test", "test.Control", method, sig, *args)[1] if sig else pl.call("/test", "test.Control",
                                                                                        method)[1]


def fake_state() -> dict:
    return json.loads(control("State")[0])


def fake_calls(name: str) -> list[str]:
    return [line for line in fake_lines() if line.startswith("CALL ") and line.split()[2] == name]


def busctl(*args: str) -> tuple[int, str]:
    r = subprocess.run(["busctl", "--user", "--json=short", *args], capture_output=True, text=True, timeout=20)
    return r.returncode, r.stdout


if not (GI_PY and shutil.which("dbus-daemon") and shutil.which("busctl")):
    print("SKIP  the fake kdeconnectd and the agent need a python with python3-gi and python3-dbus, dbus-daemon and "
          "busctl (set BUGOS_GI_PYTHON)")
else:
    bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, text=True)
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.readline().strip()
    print("== bugos_phone_link against a fake kdeconnectd")
    check(not pl.running(), "running: no kdeconnectd on the bus")
    start("kdeconnectd")
    check(pl.running(), "running: kdeconnectd owns org.kde.kdeconnect")
    found = {d.id: d for d in pl.devices()}
    px, desk, lap = found.get("pixel_1"), found.get("desk_1"), found.get("lap_1")
    check(list(found) == ["desk_1", "pixel_1", "lap_1"], f"devices: paired first, by name ({list(found)})")
    check(px is not None and px.phone and px.paired and px.reachable and px.battery == 77 and px.charging
          and px.feature_on("notifications") and not px.feature_on("remote") and px.has("remote"),
          "devices: the phone with its battery and plugins (remote off: presenter is off)")
    check(lap is not None and not lap.paired and lap.verification == "AB12 CD34" and lap.battery is None,
          "devices: an unpaired laptop with its code, no plugins read")
    check(pl.this_name() == "BugOS-PC" and pl.set_name("  Living   room PC ") and pl.this_name() == "Living room PC",
          "name: read and renamed (spaces tidied)")
    check(pl.set_feature("pixel_1", "remote", True)
          and {"kdeconnect_mousepad", "kdeconnect_presenter"} <= set(fake_state()["devices"]["pixel_1"]["on"]),
          "feature: Use as a remote switches on mousepad and presenter")
    check(pl.set_feature("pixel_1", "clipboard", False)
          and "kdeconnect_clipboard" not in fake_state()["devices"]["pixel_1"]["on"],
          "feature: Shared clipboard off")
    check(not pl.set_plugin("pixel_1", "rm -rf", True) and not pl.set_plugin("../x", "kdeconnect_ping", True),
          "plugins: a bad plugin name or id is refused before D-Bus")
    check(pl.ring("pixel_1")
          and fake_calls("ring")[-1].startswith("CALL /modules/kdeconnect/devices/pixel_1/findmyphone"),
          "Ring my phone: findmyphone.ring")
    f1, f2 = HOME / "a b.jpg", HOME / "c.pdf"
    f1.write_bytes(b"1")
    f2.write_bytes(b"2")
    check(pl.share("pixel_1", [str(f1), str(f2), str(HOME)])
          and json.loads(fake_calls("shareUrls")[-1].split(" ", 3)[3])
          == [[f"file://{HOME}/a%20b.jpg", f"file://{HOME}/c.pdf"]],
          "Send: shareUrls with file URLs (a folder is left out)")
    check(not pl.share("pixel_1", [str(HOME)]), "Send: nothing to send, no call")
    check(pl.browse("pixel_1") == "/run/user/1000/pixel_1", "Browse phone files: mounted, the mount point")
    check(pl.request_pairing("lap_1") and fake_state()["devices"]["lap_1"]["isPaired"], "pairing: asked and paired")
    check(pl.unpair("lap_1") and not fake_state()["devices"]["lap_1"]["isPaired"], "Remove: unpaired")

    print("== keeping paired devices in line with the settings")
    cfg = pl.save({"phone_link": False, "nearby": "mine", "folder": str(HOME / "In")})
    pl.sync_devices(cfg)
    st = fake_state()["devices"]
    paused = json.loads(pl.paused_path().read_text())
    check(st["pixel_1"]["on"] == [] and "kdeconnect_mousepad" in paused.get("pixel_1", []),
          "Phone Link off (Nearby on): the phone's plugins are off, remembered to switch back on")
    check(sorted(st["desk_1"]["on"]) == ["kdeconnect_ping", "kdeconnect_share"],
          f"Nearby sharing: a paired computer only shares (and pings) ({st['desk_1']['on']})")
    check('incoming_path="' + str(HOME / "In") + '"' in pl.share_config("desk_1").read_text()
          and pl.share_config("pixel_1").exists(),
          "save folder: written for every paired device")
    n = len(fake_calls("setPluginEnabled"))
    pl.sync_devices(cfg)
    check(len(fake_calls("setPluginEnabled")) == n, "sync: a second run changes nothing")
    cfg = pl.save({"phone_link": True, "nearby": "off"})
    pl.sync_devices(cfg)
    st = fake_state()["devices"]
    check(sorted(st["pixel_1"]["on"]) == sorted(paused["pixel_1"]) and not pl.paused_path().exists(),
          "Phone Link on again: the phone's plugins come back as they were")
    check(st["desk_1"]["on"] == ["kdeconnect_ping"], "Nearby sharing off: a computer cannot share")
    # B169: a phone that is away has nothing loaded. BugOS then switched off nothing, wrote down that it was paused, and
    # when the phone came back it could type, read the clipboard and so on while Phone Link was off.
    before = sorted(st["pixel_1"]["on"])
    for how in ("away", "paused by the old version, that switched off nothing"):
        control("Reachable", "sb", "pixel_1", "false" if how == "away" else "true")
        if how != "away":
            pl.paused_path().write_text('{"pixel_1": []}')
        cfg = pl.save({"phone_link": False, "nearby": "mine"})
        pl.sync_devices(cfg)
        control("Reachable", "sb", "pixel_1", "true")
        still_on = fake_state()["devices"]["pixel_1"]["on"]
        remembered = sorted(json.loads(pl.paused_path().read_text()).get("pixel_1", []))
        check(still_on == [] and remembered == before,
              f"B169: Phone Link off, the phone was {how}: nothing works when it comes back ({still_on})")
        cfg = pl.save({"phone_link": True, "nearby": "mine"})
        pl.sync_devices(cfg)
        check(sorted(fake_state()["devices"]["pixel_1"]["on"]) == before and not pl.paused_path().exists(),
              f"B169: Phone Link on again: everything comes back ({how})")
    # Settings and the agent (which starts with the daemon) do this at the same moment: what the first one switched off has
    # to be in the list, or it never comes back.
    slow = pl.set_plugin
    pl.set_plugin = lambda *a: (time.sleep(0.05), slow(*a))[1]
    cfg = pl.save({"phone_link": False, "nearby": "mine"})
    both = [threading.Thread(target=pl.sync_devices, args=(cfg,)) for _ in range(2)]
    both[0].start()
    wait_for(lambda: len(fake_state()["devices"]["pixel_1"]["on"]) < len(before) - 1)
    both[1].start()
    for thread in both:
        thread.join()
    pl.set_plugin = slow
    remembered = sorted(json.loads(pl.paused_path().read_text()).get("pixel_1", [])) if pl.paused_path().exists() else []
    check(fake_state()["devices"]["pixel_1"]["on"] == [] and remembered == before,
          f"B169: Settings and the agent at the same time: everything is remembered ({len(remembered)} of {len(before)})")
    cfg = pl.save({"phone_link": True, "nearby": "mine"})
    pl.sync_devices(cfg)
    control("Reachable", "sb", "desk_1", "false")
    pl.set_plugin("desk_1", "kdeconnect_mousepad", True)
    pl.sync_devices(cfg)
    control("Reachable", "sb", "desk_1", "true")
    check(sorted(fake_state()["devices"]["desk_1"]["on"]) == ["kdeconnect_ping", "kdeconnect_share"],
          "B169: a computer that is away also only shares when it comes back")

    print("== apply with the daemon there")
    CALLS.write_text("")
    check(pl.apply({"phone_link": True, "nearby": "mine"}, dict(pl.DEFAULTS)) == "ok"
          and calls() == ["systemctl --user start bugos-phone-link.service", f"pkexec {HELPER} phone-link on"],
          "apply: on: the daemon starts, the rule opens, the devices follow")
    CALLS.write_text("")
    check(pl.apply({"phone_link": False, "nearby": "mine"}, {"phone_link": True, "nearby": "mine", "folder": None})
          == "ok" and calls() == [], "apply: one of two off: the daemon stays, no prompt")
    exit_code("pkexec", 126)
    check(pl.apply({"phone_link": True}, dict(pl.DEFAULTS)) == "firewall",
          "apply: the rule was not added: 'firewall' (the page says so)")
    CALLS.write_text("")
    check(pl.apply({"phone_link": False}, {"phone_link": True, "nearby": "off", "folder": None}) == "firewall"
          and calls() == ["systemctl --user stop bugos-phone-link.service", f"pkexec {HELPER} phone-link off"],
          f"apply: off, and the rule was not removed: 'firewall' too, the ports are still open ({calls()})")
    exit_code("pkexec", None)
    check(pl.apply({"phone_link": False}, {"phone_link": True, "nearby": "off", "folder": None}) == "ok",
          "apply: off, and the rule is gone: ok")

    print("== the agent: received files, pairing requests, transfers")
    start("notifications")
    pl.save({"phone_link": True, "nearby": "mine"})
    agent_log = open(TMP / "agent.err", "w")
    procs["agent"] = subprocess.Popen([GI_PY, str(AGENT)], env={**os.environ, "BUGOS_PHONE_LINK_PY": str(PY)},
                                      stdout=agent_log, stderr=agent_log)
    check(wait_for(lambda: "agent: running" in logged()), "agent: starts and owns org.bugos.PhoneLink")
    check(pl.tracks_transfers() and "tracking KDE Connect's transfers" in logged(),
          "agent: is the job server when nobody else is (the BugOS session)")
    control("Received", "ss", "pixel_1", GOT_URL)
    check(wait_for(lambda: any(" Notify " in x for x in fake_lines())), "received: a notification")
    note = next((x for x in fake_lines() if " Notify " in x), "")
    args = json.loads(note.split(" ", 3)[3]) if note else []
    check(args[:1] == ["Phone Link"] and args[3:5] == ["File received", "My photo.jpg from Pixel"]
          and args[5] == ["default", "Open", "open", "Open", "folder", "Open folder"],
          f"received: 'File received · My photo.jpg from Pixel' from Phone Link, with Open, Open folder ({args[:6]})")
    control("Action", "us", "7", "default")   # emitted by another program on the bus (the fake kdeconnectd)
    control("Action", "us", "7", "folder")
    time.sleep(1)
    check(f"xdg-open {got}" not in calls() and f"bugos-files --kies {got}" not in calls(),
          "received: an 'action clicked' signal from a program other than the notification server is ignored")
    busctl("call", "org.freedesktop.Notifications", "/test", "test.Control", "Action", "us", "7", "folder")
    check(wait_for(lambda: f"bugos-files --kies {got}" in calls()), "received: Open folder shows it in Files")
    busctl("call", "org.freedesktop.Notifications", "/test", "test.Control", "Action", "us", "7", "default")
    check(wait_for(lambda: f"xdg-open {got}" in calls()), "received: a click opens the file")
    control("Received", "ss", "pixel_1", "https://example.org/")
    time.sleep(0.5)
    check(sum(" Notify " in x for x in fake_lines()) == 1, "received: a link gets no 'File received'")

    control("Requests", "as", "1", "lap_1")
    check(wait_for(lambda: bool(fake_calls("cancelPairing"))) and "declined by the settings" in logged(),
          "pairing: a computer asking with My devices only is declined")
    pl.open_pairing_window()
    n = len(fake_calls("cancelPairing"))
    control("Requests", "as", "1", "lap_1")
    check(wait_for(lambda: logged().count("let through") >= 1) and len(fake_calls("cancelPairing")) == n,
          "pairing: while Add is open in Settings, the request goes through")
    pl.close_pairing_window()
    control("Requests", "as", "1", "pixel_1")
    time.sleep(1)
    check(len(fake_calls("cancelPairing")) == n, "pairing: a phone with Phone Link on goes through")

    # B178: the agent only had the name org.kde.JobViewServer, and KDE looks for org.kde.kuiserver.
    view = (control("Announce", "s", "a b.jpg") or [""])[0]
    check(view.startswith("/org/kde/JobViewServer/JobView_"), f"B178: KDE Connect reports its transfers to the agent ({view!r})")
    code, out = busctl("call", "org.kde.kuiserver", "/JobViewServer", "org.kde.kuiserver", "requiresJobTracker")
    check(code == 0 and pl.unwrap(json.loads(out)) == [True],
          f"B178: another KDE app keeps its own progress window: nobody would show it here ({out.strip()!r})")
    if view.startswith("/"):
        busctl("call", "org.kde.JobViewServer", view, "org.kde.JobViewV3", "update", "a{sv}", "2",
               "processedBytes", "t", "40", "totalBytes", "t", "160")
    jobs = pl.transfers()
    check(len(jobs) == 1 and jobs[0]["sending"] and jobs[0]["percent"] == 25 and jobs[0]["file"] == "a b.jpg",
          f"transfers: KDE Connect's send, with progress, read by the picker ({jobs})")
    check(bool(jobs) and pl.cancel_transfer(jobs[0]["id"])
          and wait_for(lambda: any(x == f"CANCEL {view}" for x in fake_lines())),
          "transfers: Cancel asks KDE Connect to stop (cancelRequested)")
    busctl("call", "org.kde.JobViewServer", view, "org.kde.JobViewV3", "terminate", "usa{sv}", "1", "Killed", "0")
    jobs = pl.transfers()
    check(bool(jobs) and jobs[0]["done"] and jobs[0]["code"] == 1 and not pl.cancel_transfer(jobs[0]["id"]),
          "transfers: ended as cancelled; cannot be cancelled again")
    busctl("call", "org.kde.JobViewServer", "/JobViewServer", "org.kde.JobViewServerV2", "requestView", "sia{sv}",
           "org.kde.dolphin", "1", "0")
    check(len(pl.transfers()) == 1, "transfers: another app's job is not listed")

    stop("kdeconnectd")
    check(not pl.running(), "running: the daemon stopped")
    cfg_before = pl.load()
    pl.sync_devices(cfg_before)   # no daemon: nothing to do, no error
    check(True, "sync: without the daemon nothing happens")
    stop("agent")
    agent_log.close()
    err = (TMP / "agent.err").read_text()
    check("Traceback" not in err, f"agent: no Python error ({err[-300:]})")

# ============================================================================== 3. firewall reach ============
print("== is the network blocked (Settings' line under Phone Link)")
FW = TMP / "fw"
tool("firewall-cmd", 'case "$*" in\n'
     '  --state) echo "Authorization failed." >&2; exit 253 ;;\n'   # a standard account (B305)
     '  --get-default-zone) echo public ;;\n'
     '  --get-active-zones) printf "public\\n  interfaces: wlp2s0\\n" ;;\n'
     f'  --info-zone=public) printf "public\\n  target: default\\n  services: $(cat {FW})\\n  ports: \\n" ;;\n'
     '  *) exit 2 ;;\nesac\n')
tool("nmcli", 'echo "Cafe:802-11-wireless:wlp2s0"\n')
FW_ON = TMP / "fw.on"
FW_ON.write_text("true")
tool("busctl", f'case "$*" in *"NameHasOwner s org.fedoraproject.FirewallD1") echo "b $(cat {FW_ON})" ;; *) exit 1 ;; esac\n')
os.environ["BUGOS_FIREWALLD_LIB"] = str(ROOT / "system_files/usr/lib/firewalld")
import bugos_firewall as fw  # noqa: E402

fw.FIREWALLD_LIB = ROOT / "system_files/usr/lib/firewalld"
FW.write_text("dhcpv6-client")
check(pl.firewall_blocks(), "firewall: a public zone without the rule blocks KDE Connect (B305: also for a standard account)")
FW.write_text("dhcpv6-client bugos-phone-link")
check(not pl.firewall_blocks(), "firewall: with the Phone Link rule the network can reach it")
tool("firewall-cmd", "exit 252\n")
FW_ON.write_text("false")
check(not pl.firewall_blocks(), "firewall: stopped, nothing blocks")
(BIN / "busctl").unlink()

# ============================================================================== 4. pages, picker, Files ======
print("== the pages, the picker and Files' Share item (sample mode)")
SAMPLE_SCRIPT = r'''
import os, sys, json
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from PySide6.QtWidgets import QApplication, QLabel
from PySide6.QtCore import QThreadPool
app = QApplication([])
import bugos_config as bi
import bugos_phone_link as pl
import bugos_settings_phone as sp
import bugos_settings_onderdelen as so
import bugos_nearby_share as ns
import bugos_files_bewerken as fb

def settle():
    for _ in range(6):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()

out = {}
page = sp.PhoneLinkPage(None)
page.ververs(); settle()
rows = page.phone_rows.get("a1b2c3d4_phone", {})
out["phones"] = sorted(page.phone_rows)
out["rows"] = sorted(rows)
out["head"] = rows["head"].uitleg.text() if rows else ""
out["beta"] = [w.text() for w in rows["remote"].findChildren(QLabel)] if "remote" in rows else []
out["page_beta"] = so.is_beta(page.sleutel) and so.is_beta(page.sleutel, "use-as-a-remote")
rows["clipboard"].rechts.click(); settle()
out["clipboard_off"] = pl._sample_device("a1b2c3d4_phone")["enabled"].get("kdeconnect_clipboard")
page.switch.click(); settle()
out["phone_link_after_off"] = pl.load()["phone_link"]
out["phones_after_off"] = page.phones.isVisibleTo(page)
page.switch.click(); settle()
near = sp.NearbySharingPage(None)
near.ververs(); settle()
really, out["firewall"] = pl.apply, []
pl.apply = lambda cfg, before=None: "firewall"
for change, where in ((lambda: page.set_on(False), page), (lambda: near.set_mode("off"), near), (lambda: page.set_on(True), page)):
    change(); settle()
    out["firewall"].append(where.melding.tekst.text())
pl.apply = really
page.ververs(); near.ververs(); settle()
out["mode"] = pl.load()["nearby"]
out["name"] = near.name_row.uitleg.text()
out["folder"] = near.folder_row.uitleg.text()
out["computers"] = sorted(near.device_rows)
near.mode.knoppen["everyone"].click(); settle()
out["mode_after"] = pl.load()["nearby"]
# B706: the folder for what you receive is on a network drive that is off.
import bugos_base, threading, time
really, out["opened"] = (bugos_base.start_process, Path.mkdir), []
bugos_base.start_process = lambda *what: out["opened"].append(what) or True
Path.mkdir = lambda *a, **k: threading.Event().wait(5)
began = time.monotonic()
near.open_folder()
out["opened"].append(time.monotonic() - began < 1)
bugos_base.start_process, Path.mkdir = really
f = Path(sys.argv[2])
picker = ns.SharePicker([str(f)])
settle()
out["picker"] = sorted(picker.rows)
out["unpaired_text"] = picker.rows["c9d0e1f2_laptop"].uitleg.text() if "c9d0e1f2_laptop" in picker.rows else ""
row = picker.rows.get("a1b2c3d4_phone")
row.button.click(); settle()
out["sending"] = [picker.sends["a1b2c3d4_phone"]["state"], row.button.text()]
store = pl._sample_store()
import time
store["transfers"] = [{"id": "5", "sending": True, "percent": 40, "done": False, "code": 0, "error": "",
                       "started": time.time(), "file": f.name}]
picker.refresh_transfers(); settle()
out["progress"] = [row.bar.value(), row.uitleg.text()]
store["transfers"][0].update(done=True, percent=100)
picker.refresh_transfers(); settle()
out["sent"] = row.uitleg.text()
# B178: a small file is on the phone within half a second, and KDE announces nothing before that.
picker = ns.SharePicker([str(f)])
settle()
row = picker.rows["a1b2c3d4_phone"]
store["transfers"] = [{"id": "6", "sending": True, "percent": 10, "done": False, "code": 0, "error": "",
                       "started": time.time() - 60, "file": "film.mov"}]
row.button.click(); settle()
picker.refresh_transfers(); settle()
out["small"] = [row.uitleg.text()]
picker.sends["a1b2c3d4_phone"]["asked"] = time.time() - 5
picker.refresh_transfers(); settle()
out["small"].append(row.uitleg.text())
store["transfers"] = []
picker.refresh_transfers(); settle()
out["small"].append(row.uitleg.text())
pl.save({"phone_link": False, "nearby": "off"})
off = ns.SharePicker([str(f)])
settle()
out["off_rows"] = [w.text() for w in off.status.findChildren(QLabel) if w.text()]
turn_on = [k for k in off.status.findChildren(sp.Knop) if k.text() == "Turn on"]
turn_on[0].click(); settle()
out["after_turn_on"] = pl.load()["nearby"]
# B324: what "Turn on" answered stays in the window, and the button stays the same one while nothing changes.
def lines(w):
    rows = [w.status.lay.itemAt(i).widget() for i in range(w.status.lay.count())]
    return [r.titel.text() for r in rows if isinstance(r, sp.Rij)]
really, out["turn_on"], out["button"] = (pl.apply, pl.running), [], []
for answer in ("failed", "firewall"):
    pl.save({"phone_link": False, "nearby": "off"})
    pl.apply = lambda cfg, before=None: (pl.save(cfg), answer)[1]
    pl.running = (lambda: False) if answer == "failed" else really[1]
    off = ns.SharePicker([str(f)])
    settle()
    button = off.status.findChildren(sp.Knop)[0]
    button.setFocus()
    off.refresh(); settle()
    out["button"].append(off.focusWidget() is button and off.status.findChildren(sp.Knop) == [button])
    off.status.findChildren(sp.Knop)[0].click(); settle()
    off.refresh(); settle()
    out["turn_on"].append(lines(off))
pl.apply, pl.running = really
# B329: the other person says no: KDE Connect stops asking (pairState back to 0). Or it does not take the question at all.
pl.save({"phone_link": False, "nearby": "everyone"})
really, out["refused"] = pl.request_pairing, []
laptop = pl._sample_device("c9d0e1f2_laptop")
for taken in (True, False):
    laptop.update(paired=False, pair_state=0)
    pl.request_pairing = lambda dev_id: (laptop.update(pair_state=int(taken)), taken)[1]
    picker = ns.SharePicker([str(f)])
    settle()
    row = picker.rows["c9d0e1f2_laptop"]
    for change in (row.button.click, lambda: laptop.update(pair_state=0)):
        change(); settle()
        picker.refresh(); settle()
        out["refused"].append([row.uitleg.text(), row.button.text()])
pl.request_pairing = really
# B737: the file is on a network drive that is off: there was no window at all.
sys.path.insert(0, sys.argv[3])
import bugos_files_silent as silent
from fake_silent_drive import SilentDrive
nas = f.parent / "nas"
nas.mkdir()
(nas / "far.jpg").write_bytes(b"x" * 4096)
drive = SilentDrive(nas, f.parent / "proc737")
drive.start()
drive.mount()
drive.on.clear()
pl.save({"phone_link": True, "nearby": "mine"})
began = time.monotonic()
usable = ns.usable_files([str(nas / "far.jpg"), str(f.parent)])
picker = ns.SharePicker(usable)
settle()
row = picker.rows["a1b2c3d4_phone"]
out["silent"] = [usable == [str(nas / "far.jpg")], picker.detail.text()]
sent, really = [], pl.share
pl.share = lambda *what: sent.append(what) or True
row.button.click(); settle()
out["silent"] += [row.uitleg.text(), row.button.text(), list(sent), time.monotonic() - began < 3, list(drive.questions)]
drive.on.set()
while silent.silent_for(nas):
    time.sleep(0.02)
picker.refresh(); settle()
out["silent"].append(picker.detail.text())
row.button.click(); settle()
out["silent"].append(sent == [("a1b2c3d4_phone", usable)])
pl.share = really
drive.stop()
out["share_file"] = fb.share_possible([f])
out["share_folder"] = fb.share_possible([f, f.parent])
out["usable"] = ns.usable_files([str(f), str(f.parent), "/nope"])
print("JSON " + json.dumps(out))
'''
f_sample = TMP / "holiday.jpg"
f_sample.write_bytes(b"x" * 2048)
env = {**os.environ, "BUGOS_INSTELLINGEN_VOORBEELD": "1", "QT_QPA_PLATFORM": "offscreen"}
env.pop("DBUS_SESSION_BUS_ADDRESS", None)
r = subprocess.run([sys.executable, "-c", SAMPLE_SCRIPT, str(PY), str(f_sample), str(Path(__file__).resolve().parent)], capture_output=True,
                   text=True, env=env, timeout=300)
line = next((x for x in r.stdout.splitlines() if x.startswith("JSON ")), "")
out = json.loads(line[5:]) if line else {}
if not out:
    print(r.stdout[-2000:], r.stderr[-3000:])
check(out.get("phones") == ["a1b2c3d4_phone"] and out.get("head") == "Connected · 82% battery",
      f"Mobile devices: the paired phone with its state ({out.get('phones')}, {out.get('head')!r})")
check(out.get("rows") == ["clipboard", "files", "head", "notifications", "remote", "ring", "send"],
      f"Mobile devices: notifications, clipboard, remote, send, browse and ring rows ({out.get('rows')})")
# While the whole page is Beta its title carries the one badge; the row gets its own once the page is proven
# (beta_row). Either way, Use as a remote is marked Beta.
check("Beta" in out.get("beta", []) or out.get("page_beta") is True,
      f"Mobile devices: Use as a remote carries Beta, on the row or the page title ({out.get('beta')}, {out.get('page_beta')})")
check(out.get("clipboard_off") is False, "Mobile devices: the Shared clipboard switch turns the plugin off")
check(out.get("phone_link_after_off") is False and out.get("phones_after_off") is False,
      "Mobile devices: Phone Link off hides the phones")
check(out.get("firewall") == ["Phone Link is off, but the firewall rule couldn't be removed.",
                              "Nearby sharing is off, but the firewall rule couldn't be removed.",
                              "Phone Link is on, but the firewall rule couldn't be added."],
      f"Mobile devices and Nearby sharing: say that the firewall rule stayed or is missing ({out.get('firewall')})")
check(out.get("mode") == "mine" and out.get("name") == "BugOS-PC" and out.get("folder") == "~/Downloads NL",
      f"Nearby sharing: My devices only, the name, the save folder ({out.get('mode')}, {out.get('name')}, "
      f"{out.get('folder')})")
check(out.get("computers") == ["e5f6a7b8_studio"], f"Nearby sharing: the paired computer ({out.get('computers')})")
check(out.get("mode_after") == "everyone", "Nearby sharing: Everyone nearby is saved")
check([what[0] if isinstance(what, list) else what for what in out.get("opened", [])] == ["bugos-files", True],
      f"Nearby sharing: Open folder does not wait for a drive that does not answer ({out.get('opened')})")
check(out.get("picker") == ["a1b2c3d4_phone", "c9d0e1f2_laptop"]
      and out.get("unpaired_text") == "Not paired · asks to pair first",
      f"picker: the phone and (Everyone nearby) a laptop that is not paired; not the PC that is away "
      f"({out.get('picker')}, {out.get('unpaired_text')!r})")
check(out.get("sending") == ["sending", "Cancel"], f"picker: Send starts, with Cancel ({out.get('sending')})")
check(out.get("progress") == [40, "Sending… 40%"], f"picker: progress from the agent ({out.get('progress')})")
check(out.get("sent") == "Sent", f"picker: done ({out.get('sent')!r})")
check(out.get("small") == ["Sending… 0%", "Sending… 0%", "Sent"],
      f"B178: picker: a file that KDE never announces is sent, once nothing is being sent any more ({out.get('small')})")
check("Nearby sharing is off" in out.get("off_rows", []) and out.get("after_turn_on") == "mine",
      f"picker: with both off it says so, and Turn on sets My devices only ({out.get('off_rows')})")
check(out.get("turn_on") == [["Nearby sharing is off", "Couldn't turn on Nearby sharing."],
                             ["Nearby sharing is on, but the firewall rule couldn't be added."]],
      f"B324: picker: what went wrong with Turn on stays there ({out.get('turn_on')})")
check(out.get("button") == [True, True], f"B324: picker: the keyboard stays on Turn on ({out.get('button')})")
check([x[1] for x in out.get("refused", [])] == ["Cancel", "Try again", "Try again", "Try again"]
      and out["refused"][0][0].startswith(("Waiting for", "Confirm code")) and out["refused"][1][0] == "Not paired",
      f"B329: picker: a refused pairing is told at once, not after a minute ({out.get('refused')})")
says = "'far.jpg' is on a drive that is not responding."
check(out.get("silent") == [True, says, says, "Try again", [], True, [], "4.1 kB", True],
      f"B737: picker: a file on a drive that does not answer: it says so and sends nothing; it does when the drive is back ({out.get('silent')})")
check(out.get("share_file") is True and out.get("share_folder") is False and out.get("usable") == [str(f_sample)],
      "Files: Share for files only (KDE Connect cannot send a folder)")
menu_code = (PY / "bugos_files_bewerken.py").read_text()
check('if share_possible(gekozen):' in menu_code and 'start("bugos-nearby-share", *map(str, g))' in menu_code,
      "Files: the right-click menu's Share starts the picker with the chosen files")

HIDDEN_SCRIPT = r'''
import sys, os
sys.path.insert(0, sys.argv[1])
from PySide6.QtWidgets import QApplication
app = QApplication([])
import bugos_settings_phone as sp
import bugos_files_bewerken as fb
from pathlib import Path
print("SHOWN", sp.PhoneLinkPage.shown(), sp.NearbySharingPage.shown(), fb.share_possible([Path(sys.argv[2])]))
'''
env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "BUGOS_KDECONNECTD": "/nonexistent",
       "BUGOS_SETTINGS_LOG": str(TMP / "hidden.log")}
env.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)
r = subprocess.run([sys.executable, "-c", HIDDEN_SCRIPT, str(PY), str(f_sample)], capture_output=True, text=True,
                   env=env, timeout=120)
hidden_log = (TMP / "hidden.log").read_text() if (TMP / "hidden.log").exists() else ""
check("SHOWN False False False" in r.stdout and "Mobile devices hidden: KDE Connect's daemon" in hidden_log
      and "Nearby sharing hidden:" in hidden_log,
      f"without kdeconnectd: both pages and Share are hidden, and the journal says why ({r.stdout.strip()})")

# ============================================================================== 5. the image ================
print("== the image")
unit = (ROOT / "system_files/usr/lib/systemd/user/bugos-phone-link.service").read_text()
agent_unit = (ROOT / "system_files/usr/lib/systemd/user/bugos-phone-link-agent.service").read_text()
check("ConditionPathExists=%E/bugos/phone-link.on" in unit and "Type=dbus" in unit
      and "BusName=org.kde.kdeconnect" in unit and "ExecStart=/usr/bin/kdeconnectd" in unit
      and "Wants=bugos-phone-link-agent.service" in unit and "WantedBy=graphical-session.target" in unit,
      "unit: kdeconnectd only while the marker is there, with the agent, in the graphical session")
check("PartOf=bugos-phone-link.service" in agent_unit and "ExecStart=/usr/libexec/bugos-phone-link-agent" in agent_unit
      and os.access(AGENT, os.X_OK) and os.access(ROOT / "system_files/usr/bin/bugos-nearby-share", os.X_OK),
      "agent unit: stops with the daemon; the agent and the picker are executable")
svc = (ROOT / "system_files/usr/lib/firewalld/services/bugos-phone-link.xml").read_text()
check('<port protocol="tcp" port="1714-1764"/>' in svc and '<port protocol="udp" port="1714-1764"/>' in svc
      and "<short>Phone Link</short>" in svc, "firewalld: the service bugos-phone-link, 1714-1764 TCP and UDP")
check(pl.PHONE_LINK_ZONES == ("FedoraWorkstation", "home", "work", "internal") and "public" not in pl.PHONE_LINK_ZONES,
      "firewall: only the zones of trusted networks, never public")
build = (ROOT / "build_files/build.sh").read_text()
style = (ROOT / "build_files/style.sh").read_text()
packages = (ROOT / "build_files/packages.txt").read_text().split()
extra = build[build.index("KDE_EXTRA=("):build.index("\n)\n", build.index("KDE_EXTRA=("))]
extra_names = [w for line in extra.splitlines()[1:] if not line.strip().startswith("#") for w in line.split()]
check(not {"kde-connect", "kde-connect-libs", "kdeconnectd"} & set(extra_names)
      and {"kde-connect", "kdeconnectd", "fuse-sshfs"} <= set(packages),
      "build: KDE Connect stays in the image (packages.txt), not in KDE_EXTRA; sshfs for Browse phone files")
check("systemctl --global enable bugos-phone-link.service" in build, "build: the unit is enabled for every user")
check("SystemdService=bugos-phone-link.service" in style and "org.kde.kdeconnect.daemon.desktop" in style,
      "style: KDE Connect's autostart stays off, its D-Bus activation goes through the unit")
desktop = (ROOT / "system_files/usr/share/applications/bugos-nearby-share.desktop").read_text()
check("Exec=bugos-nearby-share %F" in desktop and "NoDisplay=true" in desktop, "desktop: the picker, not in Start")
meld = (ROOT / "shell/src/meldingregels.cpp").read_text()
check('{"kdeconnect", "KDE Connect", "Telefoonkoppeling", "Phone Link", "phone"}' in meld,
      "shell: KDE Connect's notifications (the phone's) show as Phone Link")

print()
print("All Phone Link tests passed." if not failures else f"{failures} check(s) FAILED.")
sys.exit(1 if failures else 0)
