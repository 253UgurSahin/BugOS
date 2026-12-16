#!/usr/bin/env python3
"""Tests for gaming gear: gaming mouse settings (ratbagd) and device batteries (UPower).

- bugos_gear without a bus: busctl's variants, UPower devices -> batteries (which are peripherals, coarse levels,
  BlueZ), the texts, button actions, DPI texts; bugos_config_zien.vendor_product and battery_for_pointer against a
  fake /sys (the input device under the power supply's HID device, a Bluetooth address, vendor:product, name).
- A fake ratbagd and a fake UPower (Gio, on a private bus that busctl --system reaches through
  DBUS_SYSTEM_BUS_ADDRESS): two mice (separate X/Y DPI with three profiles, single DPI with one), matching by
  vendor:product, the calls a change makes (set-property, SetActive, Commit), a Commit that fails (ratbagd emits Resync
  and the mouse keeps its values), a wrong APIVersion (no rows, one journal line), no ratbagd at all.
- Settings > Devices > Mouse and touchpad against the fakes: the rows in the mouse's card, the battery in its heading,
  what a click writes, "Couldn't save to the mouse." and the card snapping back to the mouse's real state.
- Settings > Devices > Bluetooth: "Other devices" (no BlueZ devices, hidden when empty), and search.
- The mouse page at 100, 125, 150 and 200 % in English and Dutch: nothing wider than the window.

The D-Bus part needs a python with python3-gi (BUGOS_GI_PYTHON=/usr/bin/python3.12 if this one has none) and
dbus-daemon; without them that part is skipped with a SKIP line.

Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_gear.py
"""

from __future__ import annotations

import atexit
import copy
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-gear-test-"))
JOURNAL = TMP / "journal.log"
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", HOME=str(TMP / "home"),
                  XDG_CONFIG_HOME=str(TMP / "config"), BUGOS_GEAR_LOG=str(JOURNAL), BUGOS_SYS=str(TMP / "sys"),
                  QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
os.environ.pop("LANGUAGE", None)
(TMP / "home").mkdir()

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


# ===================================================================== the mouse page at one scale (child) ===
if len(sys.argv) > 2 and sys.argv[1] == "--scale":
    loader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files/usr/bin/bugos-settings"))
    spec = importlib.util.spec_from_loader("instellingen", loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["instellingen"] = mod
    loader.exec_module(mod)
    from PySide6.QtCore import QPoint, QThreadPool  # noqa: E402

    import bugos_settings_zien as sz  # noqa: E402
    app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
    w = mod.Instellingen("start")
    w.resize(900, 760)
    w.show()
    for _ in range(6):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()
    w.ga_naar("muis")
    for _ in range(8):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()
    page = w.paginas["muis"]
    problems = []
    rows = {r.titel.text() for r in page.findChildren(mod.Rij) if r.isVisibleTo(page)}
    if not {"DPI", "Polling rate", "Buttons", "DPI stages"} <= rows and \
            not {"DPI", "Pollingrate", "Knoppen", "DPI-stappen"} <= rows:
        problems.append(f"gaming rows missing: {sorted(rows)}")
    if page.horizontalScrollBar().isVisible():
        problems.append("the page scrolls sideways")
    right = page.viewport().mapTo(w, QPoint(page.viewport().width(), 0)).x()
    for r in page.findChildren(mod.Rij):
        if r.isVisibleTo(page) and r.rechts is not None and r.rechts.isVisibleTo(page):
            edge = r.rechts.mapTo(w, QPoint(r.rechts.width(), 0)).x()
            if edge > right + 1:
                problems.append(f"'{r.titel.text()}' sticks out ({edge} > {right})")
    m = mod.bi._VB["gear_mice"][0]
    for d in (sz.ButtonsDialog(w, m.profile, lambda *_a: None), sz.StagesDialog(w, m.profile)):
        d.show()
        app.processEvents()
        screen = app.primaryScreen().availableGeometry()
        if d.frameGeometry().height() > screen.height() or d.frameGeometry().width() > screen.width():
            problems.append(f"{d.windowTitle()} is larger than the screen ({d.frameGeometry()})")
        d.close()
    print("RESULT " + json.dumps(problems), flush=True)
    shutil.rmtree(TMP, ignore_errors=True)
    os._exit(0)


import bugos_config as bi  # noqa: E402
import bugos_gear as gear  # noqa: E402


class Real:
    """Inside: bugos_config talks to the real (here: fake) system, not the preview data."""

    def __enter__(self):
        bi.VOORBEELD = False

    def __exit__(self, *_a):
        bi.VOORBEELD = True


def journal() -> list[str]:
    return JOURNAL.read_text(encoding="utf-8").splitlines() if JOURNAL.exists() else []


# ====================================================================================== without a bus ===
print("== bugos_gear without a bus")
check(gear.unwrap({"type": "v", "data": {"type": "(uu)", "data": [800, 400]}}) == [800, 400]
      and gear.unwrap({"type": "u", "data": 7}) == 7 and gear.unwrap({"Name": 1}) == {"Name": 1},
      "busctl JSON: a variant in a variant (ratbag's Resolution) is unwrapped; a plain dict stays")
check(gear.Mouse("/d", "usb:046d:C08B:0", "x").ids == ("046d", "c08b") and gear.Mouse("/d", "bluetooth:46d:b025:0",
      "x").ids == ("046d", "b025") and gear.Mouse("/d", "", "x").ids is None,
      "ratbag Model 'usb:046d:c08b:0' -> vendor:product (lower case, four digits)")

DEV = "/org/freedesktop/UPower/devices/"
mouse_b = gear.read_battery(DEV + "battery_hidpp_battery_0", {"Type": 5, "Model": "G502 X", "Percentage": 80.0,
                            "BatteryLevel": 1, "State": 2, "NativePath": "hidpp_battery_0", "IsPresent": True})
headset_b = gear.read_battery(DEV + "headset", {"Type": 17, "Model": "Arctis Nova 7", "Percentage": 55.0,
                              "BatteryLevel": 3, "State": 2, "NativePath": "arctis_battery"})
pad_b = gear.read_battery(DEV + "pad", {"Type": 12, "Model": "", "Percentage": 40.0, "BatteryLevel": 1, "State": 1,
                          "NativePath": "ps-controller-battery-a0"})
bt_b = gear.read_battery(DEV + "mouse_dev_AA", {"Type": 5, "Model": "MX Anywhere 3", "Percentage": 60.0,
                         "NativePath": "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_02"})
check(mouse_b is not None and mouse_b.kind == "mouse" and mouse_b.percentage == 80 and not mouse_b.bluez
      and gear.battery_text(mouse_b) == "Battery 80%" and gear.battery_icon(mouse_b) == "muis",
      "UPower: a mouse with a percentage -> 'Battery 80%'")
check(headset_b is not None and headset_b.percentage is None and headset_b.level == "low" and headset_b.low
      and gear.battery_text(headset_b) == "Battery low",
      "UPower: a headset with only a coarse BatteryLevel -> 'Battery low' (not UPower's made-up 55%)")
check(pad_b is not None and pad_b.kind == "gamepad" and gear.battery_text(pad_b) == "Charging · 40%"
      and gear.battery_name(pad_b) == "Controller",
      "UPower: a charging controller without a model -> 'Controller', 'Charging · 40%'")
check(bt_b is not None and bt_b.bluez, "UPower: a BlueZ device is marked (the Bluetooth page lists it itself)")
check(all(gear.read_battery(p, props) is None for p, props in (
    (DEV + "DisplayDevice", {"Type": 2, "PowerSupply": True, "Percentage": 90.0}),
    (DEV + "battery_BAT0", {"Type": 2, "PowerSupply": True, "Percentage": 90.0, "NativePath": "BAT0"}),
    (DEV + "line_power_AC", {"Type": 1, "PowerSupply": True, "NativePath": "AC"}),
    (DEV + "ups", {"Type": 3, "Percentage": 100.0}),
    (DEV + "gone", {"Type": 5, "Percentage": 50.0, "IsPresent": False}),
    (DEV + "nothing", {"Type": 6, "BatteryLevel": 0, "State": 0}))),
    "UPower: the DisplayDevice, the laptop battery, line power, a UPS, an absent device and a device without "
    "any battery value are not peripherals")
full = gear.Battery("/p", "x", "K380", "keyboard", 100.0, full=True)
check(gear.battery_text(full) == "Fully charged" and gear.battery_name(gear.Battery("/p", "x", "", "other", 5.0)) ==
      "Device" and gear.Battery("/p", "x", "", "mouse", 12.0).low, "texts: fully charged, an unknown device, low below 15%")

b_left = gear.Button("/b0", 0, gear.ACTION_BUTTON, 1, [0, 1, 2, 3, 4])
b_macro = gear.Button("/b9", 9, gear.ACTION_MACRO, [[1, 29], [1, 46]], [0, 1, 2, 3, 4])
b_key = gear.Button("/b8", 8, gear.ACTION_KEY, 30, [1, 3])
b_only = gear.Button("/b7", 7, gear.ACTION_SPECIAL, gear.DPI_SHIFT, [1])
check(gear.button_name(b_left) == "Left button" and gear.button_name(b_macro) == "Button 10"
      and gear.action_name(b_left.action, b_left.value) == "Left click"
      and gear.action_name(b_macro.action, b_macro.value) == "Macro" and gear.action_name(b_key.action, 30) == "A"
      and gear.action_name(gear.ACTION_KEY, 183) == "Key 183"
      and gear.action_name(b_only.action, b_only.value) == "DPI shift"
      and gear.action_name(gear.ACTION_SPECIAL, gear.DPI_UP) == "DPI up"
      and gear.action_name(gear.ACTION_NONE, 0) == "Disabled",
      "buttons: names (Left button, Button 10) and actions (Left click, Macro, a key, DPI shift, DPI up, Disabled)")
check(gear.choices_for(b_left) == [k for k, _a, _v in gear.ACTIONS] and "disabled" not in gear.choices_for(b_only)
      and gear.choices_for(b_only)[:5] == ["left", "right", "middle", "back", "forward"]
      and gear.choices_for(gear.Button("/x", 0, 0, 0, [])) == [],
      "buttons: the choices follow ActionTypes (no 'Disabled' without NONE, nothing without any type)")
check(gear.dpi_text((800,)) == "800" and gear.dpi_text((1600, 1600)) == "1600" and gear.dpi_text((1600, 800)) ==
      "1600×800" and gear.nearest([400, 800, 1600], 1100) == 800 and gear.nearest([], 5) == 5,
      "DPI: 800, equal X/Y as one value, 1600×800, nearest supported value")

# ------------------------------------------------------------------------------------------- a fake /sys ---
SYS = TMP / "sys"


def write(path: Path, files: dict[str, str]) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (path / name).write_text(text + "\n", encoding="utf-8")
    return path


def input_dev(event: str, hid: Path, bus: str, vendor: str, product: str, uniq: str = "") -> None:
    inp = write(hid / "input" / f"input{event[5:]}", {"uniq": uniq, "name": event})
    write(inp / "id", {"bustype": bus, "vendor": vendor, "product": product})
    (SYS / "class" / "input").mkdir(parents=True, exist_ok=True)
    (SYS / "class" / "input" / event).mkdir()
    (SYS / "class" / "input" / event / "device").symlink_to(inp)


USB = SYS / "devices" / "pci0000:00" / "0000:00:14.0" / "usb1"
g502 = write(USB / "1-2" / "1-2:1.2" / "0003:046D:C08B.0001", {})
input_dev("event5", g502, "0003", "046d", "c08b")
(SYS / "class" / "power_supply").mkdir(parents=True)
(SYS / "class" / "power_supply" / "hidpp_battery_0").mkdir()
(SYS / "class" / "power_supply" / "hidpp_battery_0" / "device").symlink_to(g502)
rival = write(USB / "1-3" / "1-3:1.0" / "0003:1038:1836.0002", {})
input_dev("event11", rival, "0003", "1038", "1836")
btmouse = write(SYS / "devices" / "virtual" / "misc" / "uhid" / "0005:046D:B025.0003", {})
input_dev("event9", btmouse, "0005", "046d", "b025", uniq="aa:bb:cc:dd:ee:02")
(SYS / "class" / "power_supply" / "hidpp_battery_1").mkdir()
(SYS / "class" / "power_supply" / "hidpp_battery_1" / "device").symlink_to(btmouse)
dongle = write(USB / "1-4" / "1-4:1.1" / "0003:1532:0083.0004", {})
input_dev("event13", dongle, "0003", "1532", "0083")
write(SYS / "class" / "input" / "event20" / "device" / "id", {"bustype": "0019", "vendor": "0000", "product": "0001"})

with Real():
    check(bi.vendor_product("event5") == ("usb", "046d", "c08b") and bi.vendor_product("event9") ==
          ("bluetooth", "046d", "b025"), "vendor_product: USB and Bluetooth pointers from /sys/class/input/<event>/device/id")
    check(bi.vendor_product("event20") is None and bi.vendor_product("event99") is None
          and bi.vendor_product("../../etc") is None,
          "vendor_product: vendor 0000 (a built-in button), a missing event and a path trick give None")
    razer = gear.Battery(DEV + "razer", "razer_battery", "Razer Viper Ultimate", "mouse", 30.0, ids=("1532", "0083"))
    named = gear.Battery(DEV + "named", "named_battery", "Glorious Model O", "mouse", 70.0)
    hidpp = gear.Battery(DEV + "hidpp", "hidpp_battery_0", "G502 X", "mouse", 80.0)
    bts = [named, razer, bt_b, hidpp]
    check(gear.battery_for_pointer("event5", "Logitech G502 X", bts) is hidpp,
          "battery of a pointer: the input device sits under the power supply's HID device in /sys")
    check(gear.battery_for_pointer("event9", "MX Anywhere 3", bts) is bt_b,
          "battery of a pointer: a Bluetooth mouse by its address (input 'uniq' = the BlueZ dev_AA_BB_...)")
    check(gear.battery_for_pointer("event13", "Razer Razer Viper Ultimate Dongle", bts) is razer,
          "battery of a pointer: by vendor:product of the power supply's HID device")
    check(gear.battery_for_pointer("event77", "Glorious Model O", bts) is named
          and gear.battery_for_pointer("event11", "SteelSeries Rival 3", bts) is None,
          "battery of a pointer: by name as the last resort; a wired mouse without a battery gets none")
    check(gear._hid_ids("hidpp_battery_0") == ("0003", "046d", "c08b") and gear._hid_ids("../x") is None,
          "a power supply's HID device -> bus, vendor:product ('0003:046D:C08B.0001')")
    bt_kernel = gear.read_battery(DEV + "battery_hidpp_battery_1", {"Type": 5, "Model": "MX Anywhere 3",
                                  "Percentage": 60.0, "NativePath": "hidpp_battery_1"})
    usb_kernel = gear.read_battery(DEV + "battery_hidpp_battery_0", {"Type": 5, "Model": "G502 X",
                                   "Percentage": 80.0, "NativePath": "hidpp_battery_0"})
    check(bt_kernel is not None and bt_kernel.bluetooth and not bt_kernel.bluez and usb_kernel is not None
          and not usb_kernel.bluetooth and usb_kernel.ids == ("046d", "c08b"),
          "the kernel's battery of a Bluetooth mouse (HID bus 0005) counts as Bluetooth; a USB receiver's does not")

# =========================================================================== fake ratbagd and fake UPower ===
FAKE = r'''
import json, os, sys
import gi; gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib
LOG = open(os.environ["FAKE_LOG"], "a", buffering=1)
FAIL = os.environ["FAKE_FAIL"]
which = sys.argv[1]
R = "org.freedesktop.ratbag1"
XML = """<node>
<interface name="org.freedesktop.ratbag1.Manager"><property name="APIVersion" type="i" access="read"/>
 <property name="Devices" type="ao" access="read"/></interface>
<interface name="org.freedesktop.ratbag1.Device"><property name="Model" type="s" access="read"/>
 <property name="Name" type="s" access="read"/><property name="DeviceType" type="u" access="read"/>
 <property name="FirmwareVersion" type="s" access="read"/><property name="Profiles" type="ao" access="read"/>
 <method name="Commit"><arg type="u" direction="out"/></method><signal name="Resync"/></interface>
<interface name="org.freedesktop.ratbag1.Profile"><property name="Index" type="u" access="read"/>
 <property name="Name" type="s" access="readwrite"/><property name="Disabled" type="b" access="readwrite"/>
 <property name="IsActive" type="b" access="read"/><property name="IsDirty" type="b" access="read"/>
 <property name="ReportRate" type="u" access="readwrite"/><property name="ReportRates" type="au" access="read"/>
 <property name="Resolutions" type="ao" access="read"/><property name="Buttons" type="ao" access="read"/>
 <property name="Leds" type="ao" access="read"/><property name="Capabilities" type="au" access="read"/>
 <method name="SetActive"><arg type="u" direction="out"/></method></interface>
<interface name="org.freedesktop.ratbag1.Resolution"><property name="Index" type="u" access="read"/>
 <property name="IsActive" type="b" access="read"/><property name="IsDefault" type="b" access="read"/>
 <property name="IsDisabled" type="b" access="readwrite"/><property name="Resolution" type="v" access="readwrite"/>
 <property name="Resolutions" type="au" access="read"/><property name="Capabilities" type="au" access="read"/>
 <method name="SetActive"><arg type="u" direction="out"/></method>
 <method name="SetDefault"><arg type="u" direction="out"/></method></interface>
<interface name="org.freedesktop.ratbag1.Button"><property name="Index" type="u" access="read"/>
 <property name="Mapping" type="(uv)" access="readwrite"/><property name="ActionTypes" type="au" access="read"/>
 <method name="Disable"><arg type="u" direction="out"/></method></interface>
<interface name="org.freedesktop.UPower"><method name="EnumerateDevices"><arg type="ao" direction="out"/></method>
 <method name="GetDisplayDevice"><arg type="o" direction="out"/></method></interface>
<interface name="org.freedesktop.UPower.Device"><property name="NativePath" type="s" access="read"/>
 <property name="Model" type="s" access="read"/><property name="Type" type="u" access="read"/>
 <property name="PowerSupply" type="b" access="read"/><property name="IsPresent" type="b" access="read"/>
 <property name="State" type="u" access="read"/><property name="Percentage" type="d" access="read"/>
 <property name="BatteryLevel" type="u" access="read"/></interface>
</node>"""
INFO = {i.name: i for i in Gio.DBusNodeInfo.new_for_xml(XML).interfaces}
conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
objects = {}   # path -> (interface short name, committed props, staged props)
SPECIAL = 1 << 30

def obj(path, iface, props):
    objects[path] = [iface, dict(props), dict(props)]

def variant(iface, name, value):
    sig = [p for p in INFO[iface].properties if p.name == name][0].signature
    if sig == "v":
        return GLib.Variant("v", GLib.Variant("(uu)" if isinstance(value, tuple) else "u", value))
    if sig == "(uv)":
        return GLib.Variant("(uv)", (value[0], GLib.Variant("u", value[1])))
    return GLib.Variant(sig, value)

devices = []
if which == "ratbag":
    api = int(os.environ.get("FAKE_API", "2"))
    D1 = "/org/freedesktop/ratbag1/device/hidraw3"
    D2 = "/org/freedesktop/ratbag1/device/hidraw7"
    devices = [D1, D2]
    obj("/org/freedesktop/ratbag1", "Manager", {"APIVersion": api, "Devices": devices})
    dpis = list(range(100, 12001, 100))
    # Mouse 1: Logitech G502 HERO, three profiles (the third disabled), separate X/Y DPI.
    profiles = []
    for i in range(3):
        p = f"{D1}/p{i}"
        profiles.append(p)
        res = [f"{p}/r{j}" for j in range(4)]
        btn = [f"{p}/b{j}" for j in range(7)]
        obj(p, "Profile", {"Index": i, "Name": "", "Disabled": i == 2, "IsActive": i == 0, "IsDirty": False,
                           "ReportRate": 1000, "ReportRates": [125, 250, 500, 1000], "Resolutions": res,
                           "Buttons": btn, "Leds": [f"{p}/l0"], "Capabilities": [101, 102]})
        for j, (x, y) in enumerate(((800, 800), (1600, 1600), (3200, 3200), (6400, 3200))):
            obj(res[j], "Resolution", {"Index": j, "IsActive": j == 1, "IsDefault": j == 1, "IsDisabled": False,
                                       "Resolution": (x, y), "Resolutions": dpis, "Capabilities": [1, 2]})
        maps = [(1, 1), (1, 2), (1, 3), (1, 4), (1, 5), (2, SPECIAL + 9), (4, 0)]
        for j, m in enumerate(maps):
            obj(btn[j], "Button", {"Index": j, "Mapping": m, "ActionTypes": [0, 1, 2, 3, 4]})
    obj(D1, "Device", {"Model": "usb:046d:c08b:0", "Name": "Logitech G502 HERO", "DeviceType": 2,
                       "FirmwareVersion": "1.0", "Profiles": profiles})
    # Mouse 2: SteelSeries Rival 3, one profile, single DPI, buttons only to button or special actions.
    p = f"{D2}/p0"
    res = [f"{p}/r{j}" for j in range(3)]
    btn = [f"{p}/b{j}" for j in range(3)]
    obj(p, "Profile", {"Index": 0, "Name": "", "Disabled": False, "IsActive": True, "IsDirty": False,
                       "ReportRate": 1000, "ReportRates": [125, 250, 500, 1000], "Resolutions": res, "Buttons": btn,
                       "Leds": [], "Capabilities": []})
    for j, d in enumerate((400, 800, 1600)):
        obj(res[j], "Resolution", {"Index": j, "IsActive": j == 1, "IsDefault": j == 1, "IsDisabled": False,
                                   "Resolution": d, "Resolutions": dpis, "Capabilities": []})
    for j in range(3):
        obj(btn[j], "Button", {"Index": j, "Mapping": (1, j + 1), "ActionTypes": [1, 2]})
    obj(D2, "Device", {"Model": "usb:1038:1836:0", "Name": "SteelSeries Rival 3", "DeviceType": 2,
                       "FirmwareVersion": "", "Profiles": [p]})
    owner = R
else:
    U = "/org/freedesktop/UPower/devices/"
    batts = {
        U + "battery_hidpp_battery_0": {"NativePath": "hidpp_battery_0", "Model": "G502 X", "Type": 5,
                                        "Percentage": 80.0, "BatteryLevel": 1, "State": 2},
        U + "headset_arctis": {"NativePath": "arctis_battery", "Model": "Arctis Nova 7", "Type": 17,
                               "Percentage": 55.0, "BatteryLevel": 3, "State": 2},
        U + "gaming_input_ps": {"NativePath": "ps-controller-battery-a0", "Model": "DualSense Wireless Controller",
                                "Type": 12, "Percentage": 40.0, "BatteryLevel": 1, "State": 1},
        U + "mouse_dev_AA_BB_CC_DD_EE_02": {"NativePath": "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_02",
                                            "Model": "MX Anywhere 3", "Type": 5, "Percentage": 60.0,
                                            "BatteryLevel": 1, "State": 2},
        U + "battery_BAT0": {"NativePath": "BAT0", "Model": "5B10W51", "Type": 2, "PowerSupply": True,
                             "Percentage": 91.0, "BatteryLevel": 1, "State": 2},
        U + "line_power_AC": {"NativePath": "AC", "Model": "", "Type": 1, "PowerSupply": True, "Percentage": 0.0,
                              "BatteryLevel": 0, "State": 0},
        U + "DisplayDevice": {"NativePath": "", "Model": "", "Type": 2, "PowerSupply": True, "Percentage": 91.0,
                              "BatteryLevel": 1, "State": 2},
    }
    if os.environ.get("FAKE_UPOWER_EMPTY"):
        batts = {k: v for k, v in batts.items() if v.get("PowerSupply")}
    for path, props in batts.items():
        obj(path, "UPower.Device", {"PowerSupply": False, "IsPresent": True, **props})
    obj("/org/freedesktop/UPower", "UPower", {})
    devices = list(batts)
    owner = "org.freedesktop.UPower"

def full(short):
    return "org.freedesktop." + short if short.startswith("UPower") else f"{R}.{short}"

def commit(device):
    staged = [p for p in objects if p.startswith(device + "/")]
    if os.path.exists(FAIL):
        for p in staged:
            objects[p][2] = dict(objects[p][1])
        LOG.write(f"FAILED {device}\n")
        conn.emit_signal(None, device, f"{R}.Device", "Resync", None)
    else:
        for p in staged:
            objects[p][1] = dict(objects[p][2])
    for p in staged:
        if objects[p][0] == "Profile":
            objects[p][1]["IsDirty"] = objects[p][2]["IsDirty"] = False
    return False

def dirty(path):
    prof = path if objects[path][0] == "Profile" else path.rsplit("/", 1)[0]
    if prof in objects:
        objects[prof][2]["IsDirty"] = True

def method(c, sender, path, iface, name, params, inv):
    LOG.write(f"CALL {path} {name}\n")
    short = objects[path][0]
    if name == "EnumerateDevices":
        inv.return_value(GLib.Variant("(ao)", ([p for p in devices if not p.endswith("DisplayDevice")],)))
        return
    if name == "GetDisplayDevice":
        inv.return_value(GLib.Variant("(o)", ("/org/freedesktop/UPower/devices/DisplayDevice",)))
        return
    if name == "Commit":
        GLib.timeout_add(300, commit, path)
    elif name == "SetActive":
        parent = path.rsplit("/", 1)[0]
        for p, (s, _c, staged) in objects.items():
            if s == short and p.rsplit("/", 1)[0] == parent:
                staged["IsActive"] = p == path
        dirty(path)
    elif name == "Disable":
        objects[path][2]["Mapping"] = (0, 0)
        dirty(path)
    inv.return_value(GLib.Variant("(u)", (0,)))

def get(c, sender, path, iface, name):
    return variant(iface, name, objects[path][2][name])

def set_(c, sender, path, iface, name, value):
    v = value.unpack()
    if name == "Resolution":
        v = tuple(v) if isinstance(v, tuple) else int(v)
    LOG.write(f"SET {path} {name} {json.dumps(v)}\n")
    objects[path][2][name] = v
    dirty(path)
    return True

for path, (short, _c, _s) in objects.items():
    conn.register_object(path, INFO[full(short)], method, get, set_)
Gio.bus_own_name_on_connection(conn, owner, 0, None, None)
LOG.write(f"ready {which}\n")
GLib.MainLoop().run()
'''


def candidates() -> list[str]:
    own = os.environ.get("BUGOS_GI_PYTHON")
    return [own] if own else [sys.executable, "/usr/bin/python3", "python3.12", "python3.13", "python3.11"]


GI_PY = ""
for cand in candidates():
    exe = shutil.which(cand) or cand
    try:
        if subprocess.run([exe, "-c", "import gi; gi.require_version('Gio','2.0'); from gi.repository import Gio"],
                          capture_output=True, timeout=30, check=False).returncode == 0:
            GI_PY = exe
            break
    except (OSError, subprocess.SubprocessError):
        continue

LOG = TMP / "fake.log"
FAIL = TMP / "fail"
(TMP / "fake.py").write_text(FAKE, encoding="utf-8")
fakes: dict[str, subprocess.Popen] = {}
bus: subprocess.Popen | None = None


@atexit.register
def _clean() -> None:
    """Also after a failure: no fake service or private bus left running."""
    for p in [*fakes.values(), bus]:
        if p is not None and p.poll() is None:
            p.kill()


def lines() -> list[str]:
    return LOG.read_text(encoding="utf-8").splitlines() if LOG.exists() else []


def wait_for(cond, seconds: float = 10.0) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return cond()


def start(which: str, **env: str) -> None:
    stop(which)
    before = lines().count(f"ready {which}")
    fakes[which] = subprocess.Popen([GI_PY, str(TMP / "fake.py"), which], env={**os.environ, **env,
                                    "DBUS_SESSION_BUS_ADDRESS": os.environ["DBUS_SYSTEM_BUS_ADDRESS"],
                                    "FAKE_LOG": str(LOG), "FAKE_FAIL": str(FAIL)})
    wait_for(lambda: lines().count(f"ready {which}") > before)
    time.sleep(0.3)   # the name is owned just after 'ready'


def stop(which: str) -> None:
    p = fakes.pop(which, None)
    if p is not None:
        p.terminate()
        p.wait(10)


if not (GI_PY and shutil.which("dbus-daemon") and shutil.which("busctl")):
    print("SKIP  the fake ratbagd and UPower need a python with python3-gi, dbus-daemon and busctl "
          "(set BUGOS_GI_PYTHON)")
else:
    bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, text=True)
    os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = bus.stdout.readline().strip()
    os.environ["BUGOS_GEAR_WAIT"] = "4"
    start("ratbag")
    start("upower")

    print("== bugos_gear against the fake ratbagd and UPower")
    D1, D2 = "/org/freedesktop/ratbag1/device/hidraw3", "/org/freedesktop/ratbag1/device/hidraw7"
    with Real():
        mice = gear.ratbag_devices()
    g502 = next((m for m in mice if m.path == D1), None)
    rival3 = next((m for m in mice if m.path == D2), None)
    check(gear.RATBAG_API == 2 and len(mice) == 2 and g502 is not None and rival3 is not None,
          f"ratbagd APIVersion 2: two mice ({[m.name for m in mice]})")
    if g502 and rival3:
        p = g502.profile
        check(len(g502.profiles) == 3 and [q.index for q in g502.enabled_profiles] == [0, 1] and p.index == 0
              and p.report_rate == 1000 and p.report_rates == [125, 250, 500, 1000] and p.leds == 1,
              "G502: three profiles, the third disabled; profile 1 active at 1000 Hz")
        check([s.dpi for s in p.stages] == [(800, 800), (1600, 1600), (3200, 3200), (6400, 3200)]
              and [s.active for s in p.stages] == [False, True, False, False] and all(s.separate_xy for s in p.stages)
              and p.stages[0].choices[:3] == [100, 200, 300],
              "G502: four stages with separate X/Y DPI (a variant in a variant), stage 2 active, the supported values")
        check([(b.action, b.value) for b in p.buttons] == [(1, 1), (1, 2), (1, 3), (1, 4), (1, 5),
                                                           (2, gear.DPI_UP), (4, 0)],
              "G502: the buttons of the active profile with their mappings ((uv): button, special, macro)")
        check([s.dpi for s in rival3.profile.stages] == [(400,), (800,), (1600,)] and len(rival3.profiles) == 1
              and not rival3.profile.stages[0].separate_xy, "Rival 3: one profile, single DPI values")
        check(any("model=usb:046d:c08b:0" in j and "hidraw3" in j for j in journal()),
              "journal: the device model and object path (journalctl -t bugos-gear)")
        with Real():
            check(gear.match_mouse("event5", "Logitech G502 HERO Gaming Mouse", mice) is g502
                  and gear.match_mouse("event11", "whatever", mice) is rival3
                  and gear.match_mouse("event77", "SteelSeries Rival 3", mice) is rival3
                  and gear.match_mouse("event9", "MX Anywhere 3", mice) is None,
                  "matching a KWin pointer: by vendor:product from /sys, else by name; an unknown mouse has none")

        # A change: set-property / SetActive, then Commit, wait, read back.
        LOG.write_text("")
        changes = [gear.Change("stage", p.stages[2].path, p.path, True, (1600, 1600)),
                   gear.Change("rate", p.path, p.path, 500, 1000),
                   gear.Change("button", p.buttons[5].path, p.path, (gear.ACTION_SPECIAL, gear.DPI_CYCLE_UP),
                               (gear.ACTION_SPECIAL, gear.DPI_UP)),
                   gear.Change("button", p.buttons[4].path, p.path, (gear.ACTION_NONE, 0), (1, 5)),
                   gear.Change("stage_dpi", p.stages[3].path, p.path, (5000, 2500), (6400, 3200))]
        with Real():
            t0 = time.monotonic()
            ok = gear.apply(D1, changes)
            took = time.monotonic() - t0
        calls = [ln for ln in lines() if ln.startswith(("SET", "CALL"))]
        check(ok, "apply: the mouse took the changes")
        check(calls[:5] == [f"CALL {p.path}/r2 SetActive", f"SET {p.path} ReportRate 500",
                            f"SET {p.path}/b5 Mapping [2, {gear.DPI_CYCLE_UP}]", f"CALL {p.path}/b4 Disable",
                            f"SET {p.path}/r3 Resolution [5000, 2500]"] and f"CALL {D1} Commit" in calls
              and calls.index(f"CALL {D1} Commit") == 5,
              f"apply: SetActive, ReportRate, Mapping (uv), Disable, Resolution (uu) in a variant, then one Commit ({calls[:6]})")
        check(0.25 < took < 3.5, f"apply: waits for ratbagd to finish the commit (IsDirty), not longer ({took:.1f} s)")
        with Real():
            after = gear.read_mouse(D1).profile
        check([s.active for s in after.stages] == [False, False, True, False] and after.report_rate == 500
              and (after.buttons[5].action, after.buttons[5].value) == (2, gear.DPI_CYCLE_UP)
              and after.buttons[4].action == gear.ACTION_NONE and after.stages[3].dpi == (5000, 2500),
              "apply: read back from ratbagd, every value stuck")
        check(any(j.startswith("ratbagd: commit rate") and "1000 -> 500" in j for j in journal()),
              "journal: every commit with its old and new value")
        # Single DPI: a plain u in the variant.
        LOG.write_text("")
        with Real():
            ok = gear.apply(D2, [gear.Change("stage_dpi", f"{D2}/p0/r0", f"{D2}/p0", (450,), (400,))])
        check(ok and f"SET {D2}/p0/r0 Resolution 450" in lines(), "apply: a single DPI value is written as u")

        # The mouse refuses: ratbagd reverts and emits Resync.
        FAIL.touch()
        LOG.write_text("")
        with Real():
            ok = gear.apply(D1, [gear.Change("rate", p.path, p.path, 125, 500)])
            again = gear.read_mouse(D1).profile
        FAIL.unlink()
        check(not ok and f"FAILED {D1}" in lines() and again.report_rate == 500,
              "apply: a commit that fails (Resync) -> False, and the mouse keeps 500 Hz")
        check(any("did not stick (Resync)" in j and "125" in j for j in journal()),
              "journal: the change that did not stick")

        # Profile switch.
        with Real():
            ok = gear.apply(D1, [gear.Change("profile", g502.profiles[1].path, g502.profiles[1].path, True, p.path)])
            now = gear.read_mouse(D1)
        check(ok and now.profile.index == 1 and len(now.profile.stages) == 4,
              "apply: another profile becomes active; its stages are read")
        with Real():
            gear.apply(D1, [gear.Change("profile", p.path, p.path, True, g502.profiles[1].path)])

    # Wrong API version and no ratbagd.
    start("ratbag", FAKE_API="3")
    with Real():
        first, second = gear.ratbag_devices(), gear.ratbag_devices()
    api_lines = [j for j in journal() if "APIVersion 3" in j]
    check(first == [] and second == [] and len(api_lines) == 1,
          f"ratbagd APIVersion 3: no gaming mouse, one journal line ({api_lines})")
    stop("ratbag")
    with Real():
        t0 = time.monotonic()
        none = gear.ratbag_devices()
    check(none == [] and time.monotonic() - t0 < 5 and any("ratbagd: not available" in j for j in journal()),
          "no ratbagd on the bus: no gaming mouse, quickly, one journal line")
    start("ratbag")

    with Real():
        batteries = gear.peripheral_batteries()
    names = [(b.model, b.kind, b.bluez) for b in batteries]
    check(sorted(names) == sorted([("G502 X", "mouse", False), ("Arctis Nova 7", "headset", False),
                                   ("DualSense Wireless Controller", "gamepad", False),
                                   ("MX Anywhere 3", "mouse", True)]),
          f"UPower: the mouse, headset, controller and the BlueZ mouse; no laptop battery, AC or DisplayDevice ({names})")
    texts = {b.model: gear.battery_text(b) for b in batteries}
    check(texts.get("Arctis Nova 7") == "Battery low" and texts.get("G502 X") == "Battery 80%"
          and texts.get("DualSense Wireless Controller") == "Charging · 40%", f"UPower: the texts ({texts})")

# ============================================================================================== the pages ===
print("== Settings pages")
loader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files" / "usr" / "bin" / "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
loader.exec_module(mod)
from PySide6.QtCore import QThreadPool  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import bugos_settings_zien as sz  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
window = mod.Instellingen("start")
window.resize(1120, 1000)
window.show()


def settle() -> None:
    for _ in range(8):
        QThreadPool.globalInstance().waitForDone(8000)
        app.processEvents()


home = window.paginas["start"]
for words, page_title in (("dpi", "Mouse and touchpad"), ("polling rate", "Mouse and touchpad"),
                          ("gaming mouse", "Mouse and touchpad"), ("battery of mouse headset controller", "Bluetooth"),
                          ("controller battery", "Bluetooth")):
    home.zoek(words)
    found = [w.titel.text() for w in home.zoek_kaart.findChildren(mod.Rij)]
    check(page_title in found, f"Settings search: '{words}' finds {page_title} ({found})")
home.zoek("")


def rows(widget) -> dict[str, object]:
    return {r.titel.text(): r for r in widget.findChildren(mod.Rij) if r.isVisibleTo(widget)}


# Preview data: the sample Logitech mouse.
window.ga_naar("muis")
settle()
muis = window.paginas["muis"]
card = muis.kaarten.get("event5")
have = rows(card) if card else {}
check(card is not None and {"Pointer speed", "DPI", "Polling rate", "Profile", "Buttons", "DPI stages"} <= set(have)
      and "Lighting" not in have, f"mouse card (preview): DPI, Polling rate, Profile, Buttons, DPI stages; no Lighting row "
      f"until the Lighting page exists ({sorted(have)})")
check(muis.batterij_labels["event5"].text() == "Battery 80%" and muis.batterij_labels["event5"].isVisibleTo(muis)
      and not muis.batterij_labels["event7"].isVisibleTo(muis),
      "mouse card (preview): 'Battery 80%' in the mouse's heading; the touchpad has none")
touch = rows(muis.kaarten["event7"])
check("DPI" not in touch and "Buttons" not in touch, "touchpad card: no gaming rows")
dpi = muis.dpi_keuzes["/org/freedesktop/ratbag1/device/hidraw4"]
check([k.text() for k in dpi.knoppen.values()] == ["800", "1600", "3200", "6400"]
      and dpi.knoppen["/org/freedesktop/ratbag1/device/hidraw4/p0/r1"].isChecked(),
      "DPI: the stages of the active profile, the active one chosen")
dpi.knoppen["/org/freedesktop/ratbag1/device/hidraw4/p0/r3"].click()
check(muis.commit_klok.isActive() and not muis.bezig, "a click queues the change; Commit waits 800 ms for more")
QTest.qWait(1000)
settle()
sample = bi._VB["gear_mice"][0].profiles[0]
check([s.active for s in sample.stages] == [False, False, False, True], "after 800 ms: written (preview data)")
bi._VB["gear_fail"] = True
dpi.knoppen["/org/freedesktop/ratbag1/device/hidraw4/p0/r0"].click()
QTest.qWait(1000)
settle()
check(muis.melding.tekst.text() == "Couldn't save to the mouse.", f"a failed write: '{muis.melding.tekst.text()}'")
bi._VB["gear_fail"] = False
dpi = muis.dpi_keuzes["/org/freedesktop/ratbag1/device/hidraw4"]
check(dpi.knoppen["/org/freedesktop/ratbag1/device/hidraw4/p0/r3"].isChecked()
      and not dpi.knoppen["/org/freedesktop/ratbag1/device/hidraw4/p0/r0"].isChecked(),
      "a failed write: the card shows the mouse's real DPI again (snap-back)")

# The Buttons dialog.
m = bi._VB["gear_mice"][0]
d = sz.ButtonsDialog(window, m.profile, lambda b, a, v: muis.kies_knop(m, m.profile, b, a, v))
labels = {r.titel.text(): r for r in d.findChildren(mod.Rij)}
macro_row = labels.get("Button 11")
check(list(labels)[:6] == ["Left button", "Right button", "Middle button", "Back button", "Forward button", "Button 6"]
      and macro_row is not None and not isinstance(macro_row.rechts, mod.Knop) and macro_row.rechts.text() == "Macro"
      and d.isModal(), "Buttons dialog: one row per button; a macro is shown, not edited")
knop = d.knoppen[m.profile.buttons[3].path]
sz.ButtonsDialog.kies(m.profile.buttons[3], "dpi_cycle", knop,
                      lambda b, a, v: muis.kies_knop(m, m.profile, b, a, v))
check(knop.text() == "DPI cycle" and (m.profile.buttons[3].action, m.profile.buttons[3].value) ==
      (gear.ACTION_SPECIAL, gear.DPI_CYCLE_UP) and muis.wachtend and muis.commit_klok.isActive(),
      "Buttons dialog: choosing 'DPI cycle' for the back button queues the write")
d.close()
QTest.qWait(1000)
settle()

# The DPI stages dialog.
st = sz.StagesDialog(window, m.profile)
check(len(st.balken) == 4 and st.balken[0][1].waarde() == 800 and st.nieuw() == [] and st.isModal(),
      "DPI stages dialog: one slider per stage over the supported values; nothing changed yet")
st.balken[0][1].balk.setValue(st.balken[0][1].keuzes.index(1000))
check(st.nieuw() == [(m.profile.stages[0], (1000,))], "DPI stages dialog: a moved slider is a change")
st.show()
app.processEvents()
stage_rows = [r for r in st.findChildren(mod.Rij)]
heights = [(r.height(), max(r.sizeHint().height(), r.minimumHeight())) for r in stage_rows]
check(stage_rows and all(h <= hint + 2 for h, hint in heights),
      f"DPI stages dialog: 4 stages keep their row height, no rows stretched to fill the list ({heights})")
st.close()
two = copy.deepcopy(m.profile)
two.stages = two.stages[:2]
st2 = sz.StagesDialog(window, two)
st2.show()
app.processEvents()
heights = [(r.height(), max(r.sizeHint().height(), r.minimumHeight())) for r in st2.findChildren(mod.Rij)]
check(len(heights) == 2 and all(h <= hint + 2 for h, hint in heights),
      f"DPI stages dialog: 2 stages, rows at their own height ({heights})")
st2.close()
bd = sz.ButtonsDialog(window, m.profile, lambda *_a: None)
bd.show()
app.processEvents()
check(bd.lijst_vlak.verticalScrollBar().maximum() > 0 and bd.lijst_vlak.height() >= sz.px(300),
      "Buttons dialog: with many buttons the list still scrolls")
bd.close()

# A change made just before leaving the page or closing Settings is not lost (the 800 ms wait is cut short).
sample = bi._VB["gear_mice"][0].profiles[0]
dpi = muis.dpi_keuzes["/org/freedesktop/ratbag1/device/hidraw4"]
dpi.knoppen["/org/freedesktop/ratbag1/device/hidraw4/p0/r1"].click()
window.ga_naar("toetsenbord")
settle()
check([s.active for s in sample.stages] == [False, True, False, False] and not muis.wachtend,
      "a DPI click, then another page within 800 ms: written right away")
window.ga_naar("muis")
settle()
dpi = muis.dpi_keuzes["/org/freedesktop/ratbag1/device/hidraw4"]
dpi.knoppen["/org/freedesktop/ratbag1/device/hidraw4/p0/r2"].click()
window.close()
check([s.active for s in sample.stages] == [False, False, True, False] and not muis.wachtend,
      "a DPI click, then Settings closed within 800 ms: written before the window goes")
window.show()
window.ga_naar("muis")
settle()

# Bluetooth: Other devices (preview).
window.ga_naar("bluetooth")
settle()
bt = window.paginas["bluetooth"]
other = rows(bt.andere)
check(bt.andere_kop.isVisibleTo(bt) and bt.andere_kop.text() == "Other devices"
      and set(other) == {"G502 X", "DualSense Wireless Controller", "Arctis Nova 7"}
      and other["Arctis Nova 7"].uitleg.text() == "Battery low"
      and other["DualSense Wireless Controller"].uitleg.text() == "Charging · 55%",
      f"Bluetooth: 'Other devices' lists the batteries that are not BlueZ devices ({sorted(other)})")
bt.toon_andere([])
check(not bt.andere_kop.isVisibleTo(bt) and not bt.andere.isVisibleTo(bt), "Bluetooth: no other devices -> no section")
bt.toon_andere([gear.Battery("/x", "/org/bluez/hci0/dev_AA", "Headphones", "headphones", 50.0),
                gear.Battery("/y", "hidpp_battery_1", "MX Anywhere 3", "mouse", 60.0, hid_bus="0005")])
check(not bt.andere_kop.isVisibleTo(bt), "Bluetooth: a Bluetooth device's battery (BlueZ's or the kernel's) is not "
                                         "listed again under Other devices")

if bus is not None:
    print("== Mouse and touchpad against the fake ratbagd and UPower")
    pointers = [bi.Aanwijzer("event5", "Logitech G502 HERO Gaming Mouse", False, True, False, False, 50, False,
                             {"snelheid", "linkshandig"}),
                bi.Aanwijzer("event9", "MX Anywhere 3 Mouse", False, True, False, False, 50, False, {"snelheid"}),
                bi.Aanwijzer("event11", "SteelSeries Rival 3", False, True, False, False, 50, False, {"snelheid"}),
                bi.Aanwijzer("event7", "Touchpad", True, True, False, True, 50, True, {"snelheid", "tikken"})]
    real_pointers = bi.aanwijzers
    bi.aanwijzers = lambda: pointers   # KWin is not here; the rest is the fakes
    window.ga_naar("muis")
    LOG.write_text("")
    with Real():
        muis.ververs()
        settle()
        settle()
        g502_card = rows(muis.kaarten["event5"])
        rival_card = rows(muis.kaarten["event11"])
        bt_card = rows(muis.kaarten["event9"])
        check({"DPI", "Polling rate", "Profile", "Buttons", "DPI stages"} <= set(g502_card),
              f"G502 card: DPI, Polling rate, Profile (two enabled profiles), Buttons, DPI stages ({sorted(g502_card)})")
        check({"DPI", "Polling rate", "Buttons"} <= set(rival_card) and "Profile" not in rival_card,
              "Rival 3 card: no Profile row with one profile")
        check("DPI" not in bt_card and muis.batterij_labels["event9"].text() == "Battery 60%"
              and muis.batterij_labels["event5"].text() == "Battery 80%"
              and not muis.batterij_labels["event11"].isVisibleTo(muis),
              "batteries in the headings: the G502 (UPower via /sys), the Bluetooth mouse (its address); the wired "
              "Rival 3 has none")
        keuzes = muis.dpi_keuzes[D1]
        check([k.text() for k in keuzes.knoppen.values()] == ["800", "1600", "3200", "6400×3200"]
              and keuzes.knoppen[f"{D1}/p0/r1"].isChecked(),
              f"G502 card: the DPI stages as the mouse has them, separate X/Y as 6400×3200, 1600 active "
              f"({[k.text() for k in keuzes.knoppen.values()]})")
        muis.melding.hide()
        before = len(lines())
        keuzes.knoppen[f"{D1}/p0/r0"].click()
        keuzes.knoppen[f"{D1}/p0/r2"].click()   # a second click within 800 ms replaces the first
        QTest.qWait(1100)
        settle()
        new = [ln for ln in lines()[before:] if ln.startswith(("SET", "CALL"))]
        check(new == [f"CALL {D1}/p0/r2 SetActive", f"CALL {D1} Commit"],
              f"click DPI 800 then 3200: one SetActive (the last one) and one Commit ({new[:3]})")
        check(muis.melding.isHidden() or muis.melding.tekst.text() != "Couldn't save to the mouse.",
              "click: no error when the mouse takes it")
        # The mouse refuses the next one.
        FAIL.touch()
        muis.dpi_keuzes[D1].knoppen[f"{D1}/p0/r1"].click()
        QTest.qWait(1100)
        settle()
        settle()
        FAIL.unlink()
        check(muis.melding.tekst.text() == "Couldn't save to the mouse." and f"FAILED {D1}" in lines(),
              f"the mouse refuses (Resync): 'Couldn't save to the mouse.' ({muis.melding.tekst.text()})")
        keuzes = muis.dpi_keuzes.get(D1)
        check(keuzes is not None and keuzes.knoppen[f"{D1}/p0/r2"].isChecked()
              and not keuzes.knoppen[f"{D1}/p0/r1"].isChecked(),
              "the mouse refuses: the card is read again and shows 3200, what the mouse really has")
        # No ratbagd: the cards have no gaming rows and nothing is said.
        stop("ratbag")
        muis.melding.hide()
        muis.ververs()
        settle()
        settle()
        check("DPI" not in rows(muis.kaarten["event5"]) and muis.melding.isHidden()
              and muis.batterij_labels["event5"].text() == "Battery 80%",
              "no ratbagd: no gaming rows and no message; the battery still shows")
        # UPower with only the laptop battery: no batteries anywhere, Other devices hidden.
        stop("upower")
        start("upower", FAKE_UPOWER_EMPTY="1")
        window.ga_naar("bluetooth")
        bt.toon_andere(gear.peripheral_batteries())
        check(not bt.andere_kop.isVisibleTo(bt), "Bluetooth: UPower with only the laptop battery -> no Other devices")
        stop("upower")
        bt.toon_andere(gear.peripheral_batteries())
        check(not bt.andere_kop.isVisibleTo(bt), "Bluetooth: no UPower -> no Other devices, no error")
    bi.aanwijzers = real_pointers

window.close()
for which in list(fakes):
    stop(which)
if bus is not None:
    bus.terminate()
    bus.wait(10)

# ============================================================================== four scales, two languages ===
print("== the mouse page at 100, 125, 150 and 200 %, English and Dutch")
for scale in ("1", "1.25", "1.5", "2"):
    for lang in ("en_US.UTF-8", "nl_NL.UTF-8"):
        conf = TMP / f"screen-{scale}.json"
        conf.write_text(json.dumps({"screens": [{"name": "s", "x": 0, "y": 0, "width": 2560, "height": 1600,
                                                 "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
        env = {**os.environ, "QT_QPA_PLATFORM": f"offscreen:configfile={conf}", "QT_SCALE_FACTOR": scale,
               "LC_ALL": lang, "LANG": lang, "HOME": str(TMP / f"home-{scale}-{lang[:2]}")}
        env.pop("DBUS_SYSTEM_BUS_ADDRESS", None)
        Path(env["HOME"]).mkdir(exist_ok=True)
        p = subprocess.run([sys.executable, __file__, "--scale", scale], env=env, capture_output=True, text=True,
                           timeout=300, check=False)
        result = next((ln[7:] for ln in p.stdout.splitlines() if ln.startswith("RESULT ")), None)
        problems = json.loads(result) if result else [f"no result (code {p.returncode}): {p.stderr.strip()[-300:]}"]
        check(not problems, f"mouse page at {scale}x, {lang[:2]}: fits ({problems})")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{failures} failure(s).")
sys.exit(1 if failures else 0)
