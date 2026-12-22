#!/usr/bin/env python3
"""Test of the notification when you plug in a USB stick ("usb plug geeft geen melding").

bugos_drive_notify (system_files/usr/lib/bugos/python) decides; bugos-drive-notify (usr/bin) only connects it to
udisks and the notification service on D-Bus. Here a fake lsblk (the same JSON as `lsblk -J`) plays the drives and a
fake notification service records what would be shown. What it checks:
  - drives that were there at the start (before you signed in), the disk BugOS runs from, the live stick and the drives
    inside the computer get no notification;
  - a new stick gets one, with its name and size, also when it has several partitions; an SD card and an external
    drive get their own title; an unnamed stick does not say its size twice; an encrypted or empty one says so;
  - lsblk saying nothing for a moment is not "everything was removed";
  - taking the stick out closes its notification; "Open" mounts it through udisks when needed and opens Files there;
  - the service itself: no Qt, only in the BugOS desktop, started at login.

Usage:  python3 tools/test_drive_notify.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

os.environ["LANG"] = "en_US.UTF-8"
os.environ.pop("LANGUAGE", None)
os.environ.pop("LC_ALL", None)
os.environ.pop("LC_MESSAGES", None)

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(LIB))

import bugos_drive_notify as dn  # noqa: E402

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


GB = 10**9


def part(name, size, fstype="vfat", label="", mount=None, children=None, parttype="0x0c"):
    return {"name": name, "kname": name, "path": f"/dev/{name}", "type": "part", "size": size, "fstype": fstype,
            "fsavail": size // 2 if mount else None, "fssize": size if mount else None, "label": label,
            "mountpoints": [mount] if mount else [None], "parttype": parttype, "children": children}


def disk(name, size, parts, rm=False, hotplug=False, tran="usb", fstype=None, label=""):
    return {"name": name, "kname": name, "path": f"/dev/{name}", "type": "disk", "size": size, "fstype": fstype,
            "label": label, "model": "", "rm": rm, "hotplug": hotplug, "tran": tran, "mountpoints": [None],
            "children": parts or None}


SYSTEM = disk("nvme0n1", 512 * GB, [part("nvme0n1p1", 600 * 10**6, "vfat", mount="/boot/efi"),
                                    part("nvme0n1p2", 500 * GB, "btrfs", mount="/sysroot")], tran="nvme")
LIVE = disk("sdb", 32 * GB, [part("sdb1", 4 * GB, "iso9660", label="BugOS-Live", mount="/run/initramfs/live")], rm=True)
OLD = disk("sdc", 8 * GB, [part("sdc1", 8 * GB, label="OLD")], rm=True)
PHOTOS = disk("sdd", 64 * GB, [part("sdd1", 32 * GB, label="Photos"), part("sdd2", 32 * GB, "exfat", label="Backup")],
              rm=True)
INTERNAL = disk("sda", 1000 * GB, [part("sda1", 1000 * GB, "ntfs", label="Data")], tran="sata")
CARD = disk("mmcblk0", 16 * GB, [part("mmcblk0p1", 16 * GB, "exfat", label="CAMERA")], tran=None)
EXTERNAL = disk("sde", 2000 * GB, [part("sde1", 2000 * GB, "ntfs", label="My Passport")], hotplug=True)
NONAME = disk("sdf", 16 * GB, [part("sdf1", 16 * GB, label="")], rm=True)
LOCKED = disk("sdg", 128 * GB, [part("sdg1", 128 * GB, "crypto_LUKS")], rm=True)
EMPTY = disk("sdh", 16 * GB, [], rm=True)


class FakeNotifier(dn.Notifier):
    def __init__(self):
        self.shown: list[tuple[int, str, str, str, list]] = []
        self.closed: list[int] = []
        self.next = 41

    def notify(self, title, body, icon, actions):
        self.next += 1
        self.shown.append((self.next, title, body, icon, actions))
        return self.next

    def close(self, note_id):
        self.closed.append(note_id)


now: list[dict] = [SYSTEM, LIVE, OLD]
fake = FakeNotifier()
watcher = dn.DriveWatcher(fake, read=lambda: list(now))

watcher.scan()
check(fake.shown == [],
      "the first look (at sign-in): no notification for what is already there, the live stick included")

now = [SYSTEM, LIVE, OLD, PHOTOS]
new = watcher.scan()
check(len(fake.shown) == 1 and len(new) == 1 and new[0].station == "/dev/sdd",
      f"a new USB stick with two partitions: one notification ({[s[1:3] for s in fake.shown]})")
note, title, body, icon, actions = fake.shown[0]
check(title == "USB stick connected" and body == "'Photos', 'Backup' (64 GB)" and icon == "drive-removable-media-usb",
      f"it says what it is, its name and size ({title!r}, {body!r}, {icon})")
check(actions == ["default", "Open", "open", "Open"],
      f"an Open button, and a click on the card opens it too ({actions})")
check(watcher.scan() == [] and len(fake.shown) == 1, "nothing new: no second notification")

now = [SYSTEM, LIVE, OLD, PHOTOS, INTERNAL]
watcher.scan()
check(len(fake.shown) == 1, "a drive inside the computer (SATA) gets no notification")

now = [SYSTEM, LIVE, OLD, PHOTOS, INTERNAL, CARD, EXTERNAL]
watcher.scan()
titles = {s[1]: s[2] for s in fake.shown[1:]}
check(titles == {"SD card connected": "'CAMERA' (16 GB)", "External drive connected": "'My Passport' (2.0 TB)"},
      f"an SD card and an external drive at the same time: one notification each ({titles})")

now = [SYSTEM, LIVE, OLD, PHOTOS, INTERNAL, CARD, EXTERNAL, NONAME, LOCKED, EMPTY]
watcher.scan()
bodies = [s[2] for s in fake.shown[3:]]
check(bodies[0] == "16 GB", f"a stick without a name: only its size, the title already says 'USB stick' ({bodies[0]!r})")
check("password" in bodies[1] and "'USB stick" not in bodies[1],
      f"an encrypted stick: you need its password, and no 'USB stick (2)' ({bodies[1]!r})")
check(bodies[2].startswith("Still empty"), f"an empty stick: open it in Files to set it up ({bodies[2]!r})")

before = len(fake.shown)
now = []
watcher.scan()
check(fake.closed == [] and watcher.known and "/dev/sdd" in watcher.known,
      "lsblk says nothing for a moment: nothing counts as removed")
now = [SYSTEM, LIVE, OLD, PHOTOS, INTERNAL, CARD, EXTERNAL, NONAME, LOCKED, EMPTY]
watcher.scan()
check(len(fake.shown) == before, "and when it answers again, nothing is new either")

# Taking the stick out: its notification goes away.
now = [SYSTEM, LIVE, OLD, INTERNAL, CARD, EXTERNAL, NONAME, LOCKED, EMPTY]
watcher.scan()
check(fake.closed == [note], f"the stick taken out: its notification closes ({fake.closed})")
check(watcher.action(note, "open") is None, "a button on a notification of a stick that is gone does nothing")

# Plugged in again later: a notification again.
now = [SYSTEM, LIVE, OLD, PHOTOS, INTERNAL, CARD, EXTERNAL, NONAME, LOCKED, EMPTY]
watcher.scan()
check(fake.shown[-1][1] == "USB stick connected", "plugged in again: a new notification")

# "Open": mount first when needed, then Files there.
runs, starts = [], []


def fake_run(cmd, **_kw):
    runs.append(cmd)
    return subprocess.CompletedProcess(cmd, 0, stdout="Mounted /dev/sdd1 at /run/media/bugie/Photos\n", stderr="")


def fake_start(cmd, **_kw):
    starts.append(cmd)


mounted = disk("sdd", 64 * GB, [part("sdd1", 32 * GB, label="Photos", mount="/run/media/bugie/Photos"),
                                part("sdd2", 32 * GB, "exfat", label="Backup")], rm=True)
device = watcher.action(fake.shown[-1][0], "open")
check(device is not None and device.station == "/dev/sdd", "Open on the notification: the stick")
cmd = dn.open_device(device, run=fake_run, start=fake_start, read=lambda: [SYSTEM, mounted])
check(runs == [["udisksctl", "mount", "-b", "/dev/sdd1"]] and starts == [["bugos-files", "/run/media/bugie/Photos"]]
      and cmd == starts[0], f"not open yet: udisks mounts it, then Files opens there ({runs}, {starts})")
runs.clear()
starts.clear()
dn.open_device(dn.devices(dn.schijven([mounted]))["/dev/sdd"], run=fake_run, start=fake_start)
check(runs == [] and starts == [["bugos-files", "/run/media/bugie/Photos"]], "already open: Files at once")
starts.clear()
dn.open_device(dn.devices(dn.schijven([NONAME]))["/dev/sdf"], run=fake_run, start=fake_start, read=lambda: [])
check(starts == [["bugos-files", "/run/media/bugie/Photos"]],
      "lsblk does not know yet where it opened: the place udisksctl said")
runs.clear()
starts.clear()
dn.open_device(dn.devices(dn.schijven([LOCKED]))["/dev/sdg"], run=lambda c, **k: runs.append(c) or
               subprocess.CompletedProcess(c, 1, stdout="", stderr=""), start=fake_start, read=lambda: [])
check(runs and runs[0][0] == "solid-hardware6" and starts == [["bugos-files", "computer:/"]],
      f"an encrypted stick: the password window, and Files on This PC if it did not open ({runs}, {starts})")
starts.clear()
dn.open_device(dn.devices(dn.schijven([EMPTY]))["/dev/sdh"], run=fake_run, start=fake_start)
check(starts == [["bugos-files", "computer:/"]], "an empty stick: Files on This PC, where it can be set up")

n = fake.shown[1][0]
watcher.closed(n)
check(watcher.action(n, "open") is None, "a notification you closed: its id is forgotten")
check(500 <= dn.DEBOUNCE_MS <= 5000, f"changes are collected for a moment before looking ({dn.DEBOUNCE_MS} ms)")

# Dutch.
r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(LIB)!r}); "
                    "import bugos_drive_notify as d; print(d.title_for('stick'), '|', d.title_for('kaart'))"],
                   capture_output=True, text=True, env=dict(os.environ, LANG="nl_NL.UTF-8"))
check(r.stdout.strip() == "USB-stick aangesloten | SD-kaart aangesloten", f"in Dutch too ({r.stdout.strip()!r})")

# The service: no Qt at sign-in, only in the BugOS desktop, started at login.
r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(LIB)!r}); import bugos_drive_notify; "
                    "print('PySide6' in sys.modules)"], capture_output=True, text=True)
check(r.stdout.strip() == "False", "the module loads no Qt (it runs at every sign-in, U310)")
script = ROOT / "system_files" / "usr" / "bin" / "bugos-drive-notify"
env = {k: v for k, v in os.environ.items() if k != "BUGOS_SCHIL"}
r = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, env=env, timeout=20)
check(r.returncode == 0 and os.access(script, os.X_OK),
      "bugos-drive-notify does nothing outside the BugOS desktop (classic Plasma has its own) "
      f"({r.returncode} {r.stderr[-200:]})")

# The D-Bus side (python3-dbus and GLib are in BugOS, not always here): stand-ins with the same names, to check that
# bugos-drive-notify listens to udisks, waits a moment, notifies with an Open button and opens the stick on a click.
import json  # noqa: E402
import runpy  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import types  # noqa: E402


class FakeBus:
    def __init__(self):
        self.receivers: list[tuple[str, str, object]] = []
        self.keywords: list[str | None] = []      # of each receiver: the argument that gets the sender
        self.notified: list[tuple] = []
        self.closed: list[int] = []
        self.names: list[str] = []

    def request_name(self, name, _flags):
        self.names.append(name)
        return 1

    def add_signal_receiver(self, fn, signal_name, dbus_interface, bus_name=None, path=None, sender_keyword=None):
        self.receivers.append((signal_name, dbus_interface, fn))
        self.keywords.append(sender_keyword)

    def get_name_owner(self, name):
        if name != "org.freedesktop.Notifications":
            raise fake_dbus.DBusException(name)
        return SERVER

    def get_object(self, _name, _path):
        return self

    def Notify(self, *args):  # noqa: N802
        self.notified.append(args)
        return 7

    def CloseNotification(self, note_id):  # noqa: N802
        self.closed.append(int(note_id))

    def emit(self, signal, *args, sender=None):
        for (name, _iface, fn), keyword in zip(self.receivers, self.keywords, strict=True):
            if name == signal:
                fn(*args, **({keyword: sender or SERVER} if keyword else {}))


SERVER, APP = ":1.12", ":1.77"      # the notification service, and an app in Flatpak's sandbox: that can send any signal too
session_bus, system_bus = FakeBus(), FakeBus()
timeouts: dict[int, object] = {}
fake_dbus = types.ModuleType("dbus")
fake_dbus.SessionBus = lambda: session_bus
fake_dbus.SystemBus = lambda: system_bus
fake_dbus.Interface = lambda obj, _iface: obj
fake_dbus.DBusException = RuntimeError
fake_dbus.String = fake_dbus.UInt32 = fake_dbus.Int32 = lambda v: v
fake_dbus.Array = lambda v, signature="": list(v)
fake_dbus.Dictionary = lambda v, signature="": dict(v)
fake_dbus.bus = types.SimpleNamespace(NAME_FLAG_DO_NOT_QUEUE=4, REQUEST_NAME_REPLY_PRIMARY_OWNER=1,
                                      REQUEST_NAME_REPLY_ALREADY_OWNER=4)
fake_dbus.mainloop = types.SimpleNamespace(glib=types.SimpleNamespace(DBusGMainLoop=lambda set_as_default: None))
lsblk_file = Path(tempfile.mkdtemp(prefix="bugos-drive-notify-")) / "lsblk.json"
opened: list = []


def run_timeouts():
    for key in list(timeouts):
        timeouts.pop(key)()


def scenario():
    lsblk_file.write_text(json.dumps({"blockdevices": [SYSTEM, mounted]}))
    system_bus.emit("InterfacesAdded", "/org/freedesktop/UDisks2/block_devices/sdd")
    system_bus.emit("InterfacesAdded", "/org/freedesktop/UDisks2/block_devices/sdd1")
    system_bus.emit("InterfacesAdded", "/org/freedesktop/UDisks2/drives/Kingston")   # not a block device: ignored
    pending = len(timeouts)
    run_timeouts()
    session_bus.emit("ActionInvoked", 7, "open", sender=APP)
    wait_for_threads()
    results["by an app"] = list(opened)
    session_bus.emit("NotificationClosed", 7, 2, sender=APP)
    session_bus.emit("ActionInvoked", 7, "open")
    wait_for_threads()
    results["pending"] = pending


def wait_for_threads():
    for th in threading.enumerate():
        if th is not threading.current_thread() and th.daemon:
            th.join(2)


results: dict = {}
source_ids = iter(range(100, 10**6))


def timeout_add(_ms, fn):
    key = next(source_ids)
    timeouts[key] = fn
    return key


fake_glib = types.SimpleNamespace(
    timeout_add=timeout_add,
    source_remove=lambda key: timeouts.pop(key, None),
    MainLoop=lambda: types.SimpleNamespace(run=scenario))
saved = {k: sys.modules.get(k) for k in ("dbus", "dbus.bus", "dbus.mainloop", "dbus.mainloop.glib", "gi",
                                         "gi.repository")}
sys.modules.update({"dbus": fake_dbus, "dbus.bus": fake_dbus.bus, "dbus.mainloop": fake_dbus.mainloop,
                    "dbus.mainloop.glib": fake_dbus.mainloop.glib, "gi": types.ModuleType("gi"),
                    "gi.repository": types.SimpleNamespace(GLib=fake_glib)})
real_open = dn.open_device
dn.open_device = lambda device: opened.append(device.station)
os.environ["BUGOS_LSBLK"] = str(lsblk_file)
lsblk_file.write_text(json.dumps({"blockdevices": [SYSTEM, LIVE]}))
try:
    code = runpy.run_path(str(script), run_name="bugos_drive_notify_service")["main"](["--always"])
finally:
    dn.open_device = real_open
    os.environ.pop("BUGOS_LSBLK", None)
    for k, v in saved.items():
        if v is None:
            sys.modules.pop(k, None)
        else:
            sys.modules[k] = v
check(code == 0 and session_bus.names == ["org.bugos.DriveNotify"]
      and {(n, i) for n, i, _ in system_bus.receivers} == {("InterfacesAdded", "org.freedesktop.DBus.ObjectManager"),
                                                          ("InterfacesRemoved", "org.freedesktop.DBus.ObjectManager")},
      f"the service: one per session, listening to udisks on the system bus ({system_bus.receivers})")
check(results.get("pending") == 1 and len(session_bus.notified) == 1,
      f"two udisks events for one stick: one wait, one notification ({results}, {len(session_bus.notified)})")
args = session_bus.notified[0] if session_bus.notified else ()
check(len(args) == 8 and args[3] == "USB stick connected" and "open" in args[5]
      and args[6].get("desktop-entry") == "bugos-files",
      f"a normal notification (org.freedesktop.Notifications.Notify) with an Open button, as Files ({args})")
check(results.get("by an app") == [], f"another program that says that you pressed Open does not open the stick (X027: {results})")
check(opened == ["/dev/sdd"], f"Open on the notification opens the stick ({opened})")
autostart = (ROOT / "system_files/etc/xdg/autostart/bugos-drive-notify.desktop").read_text()
check("Exec=/usr/bin/bugos-drive-notify" in autostart and "Name[nl]=" in autostart,
      "it starts at sign-in (autostart), with an English and a Dutch name")
print(f"{failures} failure(s).")
sys.exit(1 if failures else 0)
