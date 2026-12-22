#!/usr/bin/env python3
"""Test of Settings > Devices > Mouse and touchpad: one card per physical pointing device.

A USB device often has several input nodes, and KWin lists every node that can move the pointer: a gaming keyboard's
media or macro interface, a gaming mouse's keyboard interface for macro keys. The owner's PC showed the Corsair K95
keyboard twice and the Razer Basilisk V3 X HyperSpeed three times ('Razer Razer ...', one '... Keyboard'). This test
feeds the node lists of those devices (KWin's org.kde.KWin.InputDevice properties as busctl prints them, and a fake
/sys with phys, uniq and the USB interfaces) through bugos_config_zien and checks:

  - only real pointing devices: no keyboard, one card per physical device, the maker not doubled;
  - grouping by physical device: phys without '/inputN' for USB, the device address for Bluetooth, the name without
    hid-input's ' Keyboard' when /sys says nothing;
  - keyboard or mouse: the words in the name, the USB boot interface, the node with the device's own name;
  - a setting goes to every pointer node of the device that supports it (also by sysName, the undo log);
  - the Mouse and touchpad page shows one card per device.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_mouse_devices.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-mouse-test-"))
SYS = TMP / "sys"
os.environ.update(LC_ALL="C.UTF-8", LANGUAGE="en", HOME=str(TMP / "home"), BUGOS_SYS=str(SYS),
                  QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)

import bugos_config as bi  # noqa: E402
import bugos_config_zien as zien  # noqa: E402

failures = 0


def ok(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


# ============================================================ the owner's devices ===
# (sysName, name, vendor, product, pointer, keyboard, alphaNumericKeyboard, touchpad, supports, usb interface
#  (number, subclass, protocol) or None, phys, uniq, bus)
POINTER_SUPPORT = ("supportsLeftHanded", "supportsNaturalScroll", "supportsPointerAcceleration")
USB = "0003"
BT = "0005"
I2C = "0018"
NODES = [
    # Corsair K95 RGB PLATINUM XT (1b1c:1b89): the keyboard, and two interfaces that can move the pointer.
    ("event3", "Corsair CORSAIR K95 RGB PLATINUM XT Mechanical Gaming Keyboard", 0x1B1C, 0x1B89, False, True, True,
     False, (), (0, 1, 1), "usb-0000:00:14.0-3/input0", "", USB),
    ("event4", "Corsair CORSAIR K95 RGB PLATINUM XT Mechanical Gaming Keyboard", 0x1B1C, 0x1B89, True, True, True,
     False, POINTER_SUPPORT, (1, 0, 0), "usb-0000:00:14.0-3/input1", "", USB),
    ("event5", "Corsair CORSAIR K95 RGB PLATINUM XT Mechanical Gaming Keyboard Consumer Control", 0x1B1C, 0x1B89,
     True, True, False, False, POINTER_SUPPORT, (2, 0, 0), "usb-0000:00:14.0-3/input2", "", USB),
    # Razer Basilisk V3 X HyperSpeed (1532:00b9, its USB dongle): the mouse, a keyboard interface for the macro keys,
    # and a third interface with the plain name.
    ("event7", "Razer Razer Basilisk V3 X HyperSpeed", 0x1532, 0x00B9, True, False, False, False, POINTER_SUPPORT,
     (0, 1, 2), "usb-0000:00:14.0-4/input0", "", USB),
    ("event8", "Razer Razer Basilisk V3 X HyperSpeed Keyboard", 0x1532, 0x00B9, True, True, True, False,
     ("supportsLeftHanded", "supportsPointerAcceleration"), (1, 1, 1), "usb-0000:00:14.0-4/input1", "", USB),
    ("event9", "Razer Razer Basilisk V3 X HyperSpeed", 0x1532, 0x00B9, True, True, False, False, POINTER_SUPPORT,
     (2, 0, 0), "usb-0000:00:14.0-4/input2", "", USB),
    ("event10", "Razer Razer Basilisk V3 X HyperSpeed Consumer Control", 0x1532, 0x00B9, False, True, False, False, (),
     (2, 0, 0), "usb-0000:00:14.0-4/input2", "", USB),
    # A wired mouse with one node, a laptop touchpad, and two Bluetooth mice on one adapter (same phys).
    ("event11", "Logitech G502 HERO Gaming Mouse", 0x046D, 0xC08B, True, False, False, False, POINTER_SUPPORT,
     (0, 1, 2), "usb-0000:00:14.0-5/input0", "", USB),
    ("event12", "ELAN0001:00 04F3:3140 Touchpad", 0x04F3, 0x3140, True, False, False, True,
     POINTER_SUPPORT + ("supportsDisableEvents",), None, "i2c-ELAN0001:00", "", I2C),
    ("event15", "ELAN0001:00 04F3:3140 Mouse", 0x04F3, 0x3140, True, False, False, False, POINTER_SUPPORT, None,
     "i2c-ELAN0001:00", "", I2C),
    ("event13", "MX Anywhere 3 Mouse", 0x046D, 0xB025, True, False, False, False, POINTER_SUPPORT, None,
     "aa:bb:cc:00:00:01", "aa:bb:cc:dd:ee:02", BT),
    ("event14", "MX Anywhere 3 Mouse", 0x046D, 0xB025, True, False, False, False, POINTER_SUPPORT, None,
     "aa:bb:cc:00:00:01", "aa:bb:cc:dd:ee:03", BT),
    # A plain laptop keyboard: not a pointer at all.
    ("event1", "AT Translated Set 2 keyboard", 0x0001, 0x0001, False, True, True, False, (), None, "isa0060/serio0/input0",
     "", "0011"),
]


def kwin_properties(node) -> dict:
    """GetAll of org.kde.KWin.InputDevice as 'busctl --json=short' prints it (every value a variant)."""
    sysname, name, vendor, product, pointer, keyboard, alpha, touchpad, supports = node[:9]
    props = {"name": ("s", name), "sysName": ("s", sysname), "vendor": ("u", vendor), "product": ("u", product),
             "pointer": ("b", pointer), "keyboard": ("b", keyboard), "alphaNumericKeyboard": ("b", alpha),
             "touchpad": ("b", touchpad), "enabled": ("b", True), "leftHanded": ("b", False),
             "naturalScroll": ("b", False), "pointerAcceleration": ("d", 0.0),
             "tapFingerCount": ("i", 3 if touchpad else 0), "tapToClick": ("b", touchpad)}
    for key in ("supportsLeftHanded", "supportsNaturalScroll", "supportsPointerAcceleration", "supportsDisableEvents"):
        props[key] = ("b", key in supports)
    return {k: {"type": t_, "data": v} for k, (t_, v) in props.items()}


def write(path: Path, files: dict) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (path / name).write_text(text + "\n", encoding="utf-8")
    return path


def make_sys(nodes) -> None:
    """/sys/class/input/<event>/device -> .../<usb port>/<interface>/<hid device>/input/inputN, like the kernel."""
    for i, node in enumerate(nodes):
        sysname, name, vendor, product = node[:4]
        interface, phys, uniq, bus = node[9:]
        if interface is not None:
            port = phys.split("/")[0].rsplit("-", 1)[1]
            usb_if = write(SYS / "devices" / "pci0000:00" / "0000:00:14.0" / "usb1" / f"1-{port}" /
                           f"1-{port}:1.{interface[0]}",
                           {"bInterfaceNumber": f"{interface[0]:02x}", "bInterfaceSubClass": f"{interface[1]:02x}",
                            "bInterfaceProtocol": f"{interface[2]:02x}", "bInterfaceClass": "03"})
            parent = usb_if / f"0003:{vendor:04X}:{product:04X}.{i:04X}"
        else:
            parent = SYS / "devices" / "virtual" / "other" / f"{bus}:{vendor:04X}:{product:04X}.{i:04X}"
        inp = write(parent / "input" / f"input{20 + i}", {"name": name, "phys": phys, "uniq": uniq})
        write(inp / "id", {"bustype": bus, "vendor": f"{vendor:04x}", "product": f"{product:04x}"})
        (SYS / "class" / "input").mkdir(parents=True, exist_ok=True)
        (SYS / "class" / "input" / sysname).mkdir()
        (SYS / "class" / "input" / sysname / "device").symlink_to(inp)


make_sys(NODES)


def nodes_from_kwin(nodes) -> list[dict]:
    return [zien.lees_knoop(n[0], kwin_properties(n)) for n in nodes]


# ================================================================== grouping ===
devices = zien.groepeer(nodes_from_kwin(NODES))
names = [a.naam for a in devices]
ok(names == ["Logitech G502 HERO Gaming Mouse", "MX Anywhere 3 Mouse", "MX Anywhere 3 Mouse",
             "Razer Basilisk V3 X HyperSpeed", "ELAN0001:00 04F3:3140 Touchpad"],
   f"one card per physical pointing device, the touchpad last ({names})")
ok(not any("Corsair" in n or "CORSAIR" in n for n in names),
   "the Corsair K95 keyboard is not a mouse, although two of its nodes can move the pointer")
razer = next(a for a in devices if a.naam.startswith("Razer"))
ok(razer.naam == "Razer Basilisk V3 X HyperSpeed" and razer.sysnaam == "event7",
   f"the Razer: the maker once, its mouse node first ({razer.naam!r}, {razer.sysnaam})")
ok([n for n, _kan in razer.knopen] == ["event7", "event9", "event8"],
   f"the Razer: its three pointer nodes in one card, the pure mouse first ({razer.knopen})")
bt = [a for a in devices if a.naam == "MX Anywhere 3 Mouse"]
ok(len(bt) == 2 and {a.sysnaam for a in bt} == {"event13", "event14"},
   "two Bluetooth mice on one adapter (same phys) stay two: grouped by their own address")
pad = devices[-1]
ok(pad.touchpad and "aan" in pad.kan and [n for n, _k in pad.knopen] == ["event12", "event15"],
   f"the touchpad: one card with its own name and switches, its ' Mouse' node goes with it ({pad.knopen})")

# Without /sys (another kernel layout, or sandboxed): the ids and the name without ' Keyboard' still group the nodes.
os.environ["BUGOS_SYS"] = str(TMP / "empty-sys")
devices_nosys = zien.groepeer(nodes_from_kwin(NODES))
names_nosys = [a.naam for a in devices_nosys]
ok(names_nosys.count("Razer Basilisk V3 X HyperSpeed") == 1 and not any("CORSAIR" in n.upper() for n in names_nosys),
   f"without /sys: still one Razer card and no Corsair keyboard ({names_nosys})")
os.environ["BUGOS_SYS"] = str(SYS)

# Which is which, also for a device without a telling name: the USB boot interface decides.
apex = [("event30", "SteelSeries Apex Pro", 0x1038, 0x1610, False, True, True, False, (), (0, 1, 1),
         "usb-0000:00:14.0-6/input0", "", USB),
        ("event31", "SteelSeries Apex Pro", 0x1038, 0x1610, True, False, False, False, POINTER_SUPPORT, (1, 0, 0),
         "usb-0000:00:14.0-6/input1", "", USB)]
viper = [("event32", "Razer Razer Viper Ultimate", 0x1532, 0x007A, True, False, False, False, POINTER_SUPPORT,
          (0, 1, 2), "usb-0000:00:14.0-7/input0", "", USB),
         ("event33", "Razer Razer Viper Ultimate", 0x1532, 0x007A, True, True, True, False, POINTER_SUPPORT, (1, 1, 1),
          "usb-0000:00:14.0-7/input1", "", USB)]
make_sys(apex + viper)
found = [a.naam for a in zien.groepeer(nodes_from_kwin(apex + viper))]
ok(found == ["Razer Viper Ultimate"],
   f"no telling word in the name: the keyboard's first USB interface is a boot keyboard, the mouse's a boot mouse ({found})")

ok(zien.nette_naam("Razer Razer Basilisk V3 X HyperSpeed") == "Razer Basilisk V3 X HyperSpeed"
   and zien.nette_naam("Corsair CORSAIR K95") == "Corsair K95" and zien.nette_naam("Logitech G502") == "Logitech G502"
   and zien.nette_naam("Touchpad") == "Touchpad",
   "names: a doubled maker goes, everything else stays")
ok(zien.gemeenschappelijke_naam(["Razer Basilisk", "Razer Basilisk Keyboard"]) == "Razer Basilisk"
   and zien.gemeenschappelijke_naam(["X Y Mouse", "X Y Keyboard"]) == "X Y",
   "names: the device's own name from the names of its nodes")

# ============================================================ settings to every node ===
calls: list[tuple] = []
real_draai = bi.draai


def fake_draai(*cmd, timeout=None, **_kw):
    calls.append(cmd)
    return 0, ""


bi.draai = fake_draai
ok(zien.zet_aanwijzer(razer, "natuurlijk", True), "a setting: done")
ok(sorted(c[4].rsplit("/", 1)[1] for c in calls) == ["event7", "event9"] and all(c[-1] == "true" for c in calls),
   f"a setting goes to every pointer node of the device that supports it (not the node without it) ({calls})")
calls.clear()
zien.zet_aanwijzer(razer, "snelheid", 75)
ok(sorted(c[4].rsplit("/", 1)[1] for c in calls) == ["event7", "event8", "event9"] and calls[0][-1] == "0.50",
   "pointer speed: on all three Razer nodes")

# A pointer slower than normal is a value below zero, and busctl may not take its minus sign for an option (B398). The real
# busctl reads the command; there is no bus at that address, so all it can say is that it cannot connect.
calls.clear()
zien.zet_aanwijzer(bt[0], "snelheid", 25)
ok(len(calls) == 1 and calls[0][-1] == "-0.50", f"pointer speed 25 %: KWin gets -0.50 ({calls})")
if shutil.which("busctl"):
    nowhere = dict(os.environ, DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent/bus", LC_ALL="C")
    said = subprocess.run(calls[0], env=nowhere, capture_output=True, text=True, timeout=20).stderr.strip()
    ok("option" not in said and "bus" in said, f"pointer speed 25 %: busctl understands the command ({said!r})")

# aanwijzers() itself: busctl answers like KWin; by sysName (the undo log) the setting also reaches every node.
busctl_answers = {}
busctl_answers[("get-property", "org.kde.KWin", "/org/kde/KWin/InputDevice", "org.kde.KWin.InputDeviceManager",
                "devicesSysNames")] = [[n[0] for n in NODES]]
for n in NODES:
    busctl_answers[("call", "org.kde.KWin", f"/org/kde/KWin/InputDevice/{n[0]}", "org.freedesktop.DBus.Properties",
                    "GetAll", "s", "org.kde.KWin.InputDevice")] = [[kwin_properties(n)]]
real_busctl = zien._busctl
zien._busctl = lambda *args: busctl_answers.get(args, [])
listed = zien.aanwijzers()
ok([a.naam for a in listed] == names, "aanwijzers(): KWin's nodes over busctl give the same five devices")
calls.clear()
zien.zet_aanwijzer("event7", "linkshandig", True)
ok(sorted(c[4].rsplit("/", 1)[1] for c in calls) == ["event7", "event8", "event9"],
   "by sysName only (the undo log of the Windows switch): the setting still reaches every node of the device")
bi.draai = real_draai

# ================================================================== the page ===
from PySide6.QtCore import QThreadPool  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(["test"])
import bugos_gear as gear  # noqa: E402
import bugos_settings_zien as sz  # noqa: E402
from bugos_ui import Venster  # noqa: E402
from PySide6.QtWidgets import QLabel  # noqa: E402

gear.pointer_gear = lambda lijst: {}
window = Venster("test")
page = sz.MuisPagina(window)
page.toon((listed, True))
for _ in range(5):
    QThreadPool.globalInstance().waitForDone(2000)
    app.processEvents()
ok(sorted(page.kaarten) == sorted(a.sysnaam for a in listed) and len(page.kaarten) == 5,
   f"the page: one card per device ({sorted(page.kaarten)})")
text = " | ".join(w.text() for w in page.vak.findChildren(QLabel))
ok(text.count("Razer Basilisk V3 X HyperSpeed") == 1 and "Razer Razer" not in text and "CORSAIR" not in text.upper(),
   f"the page: the Razer once, without 'Razer Razer'; no Corsair keyboard ({text[:200]!r})")

zien._busctl = real_busctl
print(f"\n{failures} failure(s).")
sys.exit(1 if failures else 0)
