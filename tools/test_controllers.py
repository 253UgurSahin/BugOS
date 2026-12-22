#!/usr/bin/env python3
"""Tests for Settings > Devices > Controllers (bugos_controllers and bugos_settings_controllers).

  * the controllers: from a fake /sys and udev database; keyboards, touchpads and motion sensors are not controllers,
    Steam Input's virtual pads are hidden (and why is logged), the battery comes from the power_supply or UPower,
    paired Bluetooth controllers are merged by address, away ones are listed as not connected;
  * the stack: the page is there with input devices and a gamepad driver, not without;
  * evdev: capability masks, the ioctl numbers, the rumble effect's bytes, the test view's state (buttons, D-pad hat,
    sticks, triggers) and a Reader on a fake device (a FIFO); rumble with a fake ioctl;
  * the overlay's choice: the JSON file the shell reads, defaults for a missing or broken file;
  * the page (preview): one row per controller with Test, the empty state, Pair a controller only with Bluetooth,
    the test dialog (Vibrate only with force feedback, the drawing follows a fake controller, an unplugged controller
    is said), the overlay switch and Guide button choice with their dependency lines, a failed save.

Nothing on the computer is read or changed: everything happens in a temporary folder.
Usage:  python3 tools/test_controllers.py
"""

from __future__ import annotations

import fcntl
import importlib.machinery
import importlib.util
import json
import os
import shutil
import struct
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
PY = SYSTEM / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
TMP = Path(tempfile.mkdtemp(prefix="bugos-controllers-test-"))
assert TMP.is_dir() and str(TMP) not in ("", "/")
SYS, UDEV, DEV = TMP / "sys", TMP / "udev", TMP / "dev-input"
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", HOME=str(TMP),
                  XDG_CONFIG_HOME=str(TMP / "config"), BUGOS_SYS=str(SYS), BUGOS_UDEV_DATA=str(UDEV),
                  BUGOS_DEV_INPUT=str(DEV), BUGOS_MODULES_DEP=str(TMP / "modules.dep"),
                  BUGOS_CONTROLLERS_LOG=str(TMP / "journal.log"), BUGOS_SETTINGS_LOG=str(TMP / "settings.log"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.pop("LANGUAGE", None)
sys.dont_write_bytecode = True

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


import bugos_config as bi  # noqa: E402
import bugos_config_netwerk as net  # noqa: E402
import bugos_controllers as bco  # noqa: E402


class Real:
    """Run a block as on a real computer (not the preview), and put the preview back afterwards."""

    def __enter__(self):
        bi.VOORBEELD = False

    def __exit__(self, *_a):
        bi.VOORBEELD = True


def journal(name: str = "journal.log") -> str:
    try:
        return (TMP / name).read_text(encoding="utf-8")
    except OSError:
        return ""


# ====================================================================================== a fake /sys ===

def device(event: int, name: str, path: str, bus: str, vendor: str, product: str, key: str = "", ff: str = "",
           uniq: str = "", udev: str | None = None, supply: tuple[str, str, str] | None = None) -> None:
    """An input device at /sys/devices/<path>/input/inputN with its eventN in /sys/class/input."""
    dev = SYS / "devices" / path / "input" / f"input{event}"
    (dev / "id").mkdir(parents=True)
    (dev / "capabilities").mkdir()
    (dev / "name").write_text(name + "\n")
    (dev / "uniq").write_text(uniq + "\n")
    (dev / "phys").write_text(f"{path}/input0\n")
    for k, v in (("bustype", bus), ("vendor", vendor), ("product", product)):
        (dev / "id" / k).write_text(v + "\n")
    (dev / "capabilities" / "key").write_text((key or "0") + "\n")
    (dev / "capabilities" / "ff").write_text((ff or "0") + "\n")
    if supply:
        sup = SYS / "devices" / path / "power_supply" / supply[0]
        sup.mkdir(parents=True)
        (sup / "capacity").write_text(supply[1] + "\n")
        (sup / "status").write_text(supply[2] + "\n")
    ev = SYS / "class" / "input" / f"event{event}"
    ev.mkdir(parents=True)
    (ev / "device").symlink_to(dev)
    (ev / "dev").write_text(f"13:{64 + event}\n")
    if udev is not None:
        UDEV.mkdir(exist_ok=True)
        (UDEV / f"c13:{64 + event}").write_text(udev)


GAMEPAD_KEYS = "7cdb000000000000 0 0 0 0"   # BTN_SOUTH..BTN_THUMBR on a 64-bit kernel
RUMBLE = "10000 0"                          # FF_RUMBLE (0x50)
JOYSTICK = "E:ID_INPUT=1\nE:ID_INPUT_JOYSTICK=1\n"

check(sorted(bco.bits(GAMEPAD_KEYS))[:2] == [bco.BTN_SOUTH, bco.BTN_EAST] and bco.BTN_MODE in bco.bits(GAMEPAD_KEYS),
      "bits: a key mask from /sys (highest word first) gives the gamepad buttons")
check(bco.FF_RUMBLE in bco.bits(RUMBLE) and not bco.bits("0") and not bco.bits("zz"), "bits: FF_RUMBLE; empty and junk")

(SYS / "class" / "input").mkdir(parents=True)
check(bco.input_controllers() == [], "no input devices: no controllers")
device(3, "AT Translated Set 2 keyboard", "platform/i8042/serio0", "0011", "0001", "0001", key="ffff 0",
       udev="E:ID_INPUT=1\nE:ID_INPUT_KEYBOARD=1\n")
device(20, "DualSense Wireless Controller", "pci0000:00/usb3/3-2/3-2:1.3/0003:054C:0CE6.0001", "0003", "054c", "0ce6",
       key=GAMEPAD_KEYS, ff=RUMBLE, udev=JOYSTICK,
       supply=("ps-controller-battery-e8:47:3a:00:11:22", "45", "Charging"))
device(21, "DualSense Wireless Controller Touchpad", "pci0000:00/usb3/3-2/3-2:1.3/0003:054C:0CE6.0001/touch",
       "0003", "054c", "0ce6", key="1 0", udev="E:ID_INPUT=1\nE:ID_INPUT_TOUCHPAD=1\n")
device(25, "Xbox Wireless Controller", "pci0000:00/bluetooth/hci0/hci0:256/0005:045E:0B13.0002", "0005", "045e", "0b13",
       key=GAMEPAD_KEYS, ff=RUMBLE, uniq="aa:bb:cc:dd:ee:10")      # no udev data: told by its buttons
device(30, "Microsoft X-Box 360 pad 0", "virtual", "0003", "28de", "11ff", key=GAMEPAD_KEYS, ff=RUMBLE, udev=JOYSTICK)
device(31, "Steam Deck", "virtual/steam", "0003", "28de", "1205", key=GAMEPAD_KEYS, udev=JOYSTICK)

found = bco.input_controllers()
check([c.event for c in found] == ["event20", "event25"],
      f"input: the two controllers; not the keyboard, the touchpad or Steam's virtual pads ({[c.event for c in found]})")
ds, xb = found
check(ds.connection == "usb" and ds.battery == 45 and ds.charging and ds.rumble and ds.key.startswith("input:054c:0ce6:")
      and ds.supply == "ps-controller-battery-e8:47:3a:00:11:22" and ds.device == str(DEV / "event20"),
      "input: the DualSense over USB, its battery from its power_supply, charging, with rumble")
check(xb.connection == "bluetooth" and xb.address == "AA:BB:CC:DD:EE:10" and xb.key == "bt:AA:BB:CC:DD:EE:10"
      and xb.battery is None and xb.rumble, "input: the Xbox controller over Bluetooth, keyed by its address")
check("Microsoft X-Box 360 pad 0 (28de:11ff) hidden: Steam Input's virtual controller" in journal()
      and "Steam Deck (28de:1205) hidden" in journal(), "Steam Input's virtual pads: why they are hidden is logged")
check(bco.is_steam_virtual("Microsoft X-Box 360 pad 3", "045e", True)
      and not bco.is_steam_virtual("Microsoft X-Box 360 pad 0", "045e", False)
      and not bco.is_steam_virtual("Steam Controller", "28de", False),
      "Steam's virtual pads are only virtual devices: a real Steam Controller or Xbox 360 pad stays")

UPOWER = """Device: /org/freedesktop/UPower/devices/battery_BAT0
  native-path:          BAT0
  battery
    percentage:          90%
Device: /org/freedesktop/UPower/devices/gaming_input_dev_AA_BB_CC_DD_EE_10
  native-path:          /org/bluez/hci0/dev_AA_BB_CC_DD_EE_10
  serial:               AA:BB:CC:DD:EE:10
  gaming-input
    percentage:          80%
    state:               discharging
"""
devices = bco.parse_upower(UPOWER)
check(len(devices) == 2 and devices[1]["serial"] == "AA:BB:CC:DD:EE:10" and devices[1]["percentage"] == "80%",
      "upower --dump: one entry per device")
check(bco.upower_battery(devices, xb) == (80, False, "") and bco.upower_battery(devices, ds) is None,
      "upower: the battery of the Bluetooth controller by its address; none for the other")
check(bco.upower_battery(bco.parse_upower("Device: x\n  native-path: ps-controller-battery-e8:47:3a:00:11:22\n"
                                          "    percentage: 44%\n    state: charging\n"), ds) == (44, True, ""),
      "upower: the battery by the power_supply name")
# B373: hid-nintendo only knows a level. UPower makes a percentage of it and says itself that it should be ignored.
PRO = """Device: /org/freedesktop/UPower/devices/gaming_input_nintendo_switch_controller_battery_98o41o5cocco00o60
  native-path:          nintendo_switch_controller_battery_98:41:5c:cc:00:60
  serial:               98:41:5C:CC:00:60
  gaming-input
    state:               {state}
    warning-level:       none
    battery-level:       {level}
    percentage:          55% (should be ignored)
"""


def pro(level: str, state: str = "discharging") -> "bco.Controller":
    c = bco.Controller("bt:98:41:5C:CC:00:60", "Pro Controller", "bluetooth", address="98:41:5C:CC:00:60",
                       supply="nintendo_switch_controller_battery_98:41:5c:cc:00:60")
    keep = bco.input_controllers, bco.bluetooth_controllers, bco.RUN
    bco.input_controllers, bco.bluetooth_controllers = lambda: [c], lambda: []
    bco.RUN = lambda *cmd, timeout=5: (0, PRO.format(state=state, level=level))
    try:
        with Real():
            return bco.controllers()[0]
    finally:
        bco.input_controllers, bco.bluetooth_controllers, bco.RUN = keep


_line = importlib.import_module("bugos_settings_controllers").status_text
seen = [_line(pro(*args)) for args in (("low",), ("normal",), ("full",), ("unknown",), ("normal", "charging"))]
check(seen == ["Bluetooth · battery low", "Bluetooth · battery medium", "Bluetooth · battery full", "Bluetooth",
               "Bluetooth · charging"],
      f"upower: a controller that only knows a level shows that, not a percentage that should be ignored ({seen})")

net_hw, net_devs = net.bt_hardware, net.bt_apparaten
net.bt_hardware = lambda: True
net.bt_apparaten = lambda: [
    SimpleNamespace(adres="aa:bb:cc:dd:ee:10", naam="Xbox Wireless Controller", verbonden=True, batterij=None,
                    soort="input-gaming"),
    SimpleNamespace(adres="11:22:33:44:55:66", naam="8BitDo Pro 2", verbonden=False, batterij=None, soort="input-gaming"),
    SimpleNamespace(adres="22:33:44:55:66:77", naam="Headphones", verbonden=False, batterij=60, soort="audio-headset")]
bco.RUN = lambda *cmd, timeout=5: (0, UPOWER) if cmd[0] == "upower" else (127, "")
with Real():
    every = bco.controllers()
check([(c.name, c.connected, c.battery) for c in every]
      == [("DualSense Wireless Controller", True, 45), ("Xbox Wireless Controller", True, 80), ("8BitDo Pro 2", False, None)],
      f"controllers: connected ones with their battery, then a paired one that is away; no headphones "
      f"({[(c.name, c.connected, c.battery) for c in every]})")
net.bt_apparaten = lambda: (_ for _ in ()).throw(RuntimeError("bluetoothctl hung"))
with Real():
    check(len(bco.controllers()) == 2 and "Bluetooth devices not read" in journal(),
          "controllers: a Bluetooth error is logged and does not stop the list")
net.bt_hardware, net.bt_apparaten = net_hw, net_devs
bco.RUN = lambda *cmd, timeout=5: (127, "")

# ========================================================================================== the stack ===
with Real():
    check(not bco.stack_available(), "stack: input devices but no gamepad driver loaded or installed: no page")
    (TMP / "modules.dep").write_text("kernel/drivers/input/joystick/xpad.ko.xz: kernel/drivers/input/ff-memless.ko.xz\n")
    check(bco.stack_available(), "stack: a gamepad driver in modules.dep: the page")
    (TMP / "modules.dep").unlink()
    (SYS / "module" / "hid_playstation").mkdir(parents=True)
    check(bco.stack_available(), "stack: a loaded gamepad driver: the page")
    os.environ["BUGOS_SYS"] = str(TMP / "empty-sys")
    check(not bco.stack_available(), "stack: no input devices at all: no page")
    os.environ["BUGOS_SYS"] = str(SYS)

# ============================================================================================== evdev ===
check(bco.EVENT.size == struct.calcsize("llHHi") and bco.ABSINFO.size == 24, "evdev: input_event and input_absinfo")
if struct.calcsize("P") == 8:
    check(bco.EVIOCSFF == 0x40304580 and bco.eviocgabs(bco.ABS_X) == 0x80184540 and bco.EVIOCRMFF == 0x40044581,
          "evdev: EVIOCSFF, EVIOCGABS(ABS_X) and EVIOCRMFF as linux/input.h has them on 64-bit")
effect = bco.rumble_effect(0x10000, -5, 600)
check(len(effect) == bco.FF_EFFECT_SIZE and struct.unpack_from("Hh", effect, 0) == (bco.FF_RUMBLE, -1)
      and struct.unpack_from("H", effect, 10)[0] == 600 and struct.unpack_from("HH", effect, 16) == (0xFFFF, 0),
      "rumble effect: FF_RUMBLE, a new id (-1), the length, the strengths clamped, in the union")

pad = bco.PadState()
pad.feed(bco.EV_KEY, bco.BTN_SOUTH, 1)
pad.feed(bco.EV_ABS, bco.ABS_HAT0X, -1)
check(pad.pressed == {bco.BTN_SOUTH, bco.BTN_DPAD_LEFT}, "pad: A and the D-pad's hat to the left")
pad.feed(bco.EV_ABS, bco.ABS_HAT0X, 1)
pad.feed(bco.EV_KEY, bco.BTN_SOUTH, 0)
check(pad.pressed == {bco.BTN_DPAD_RIGHT}, "pad: the hat to the right lets go of left; A released")
pad.feed(bco.EV_ABS, bco.ABS_HAT0X, 0)
pad.feed(bco.EV_ABS, bco.ABS_X, 32767)
pad.feed(bco.EV_ABS, bco.ABS_Y, -32768)
pad.feed(bco.EV_ABS, bco.ABS_RZ, 255)
check(not pad.pressed and pad.stick(False) == (1.0, -1.0) and pad.stick(True) == (0.0, 0.0) and pad.trigger(True) == 1.0
      and pad.trigger(False) == 0.0, "pad: the left stick right and up, the right trigger fully in")
pad.ranges[bco.ABS_X] = (0, 255)
pad.feed(bco.EV_ABS, bco.ABS_X, 0)
check(pad.stick(False)[0] == -1.0, "pad: a stick's range from EVIOCGABS (0..255)")
pad.feed(bco.EV_KEY, bco.BTN_TL2, 1)
check(pad.trigger(False) == 1.0 and not pad.feed(bco.EV_SYN, 0, 0), "pad: a digital trigger (a button only) is full")

fifo = TMP / "event-fake"
os.mkfifo(fifo)
reader = bco.Reader(str(fifo))                 # the ioctls fail on a FIFO: the usual ranges
writer = os.open(fifo, os.O_WRONLY)
check(reader.read() is False, "reader: nothing there yet, without blocking")
os.write(writer, bco.EVENT.pack(0, 0, bco.EV_KEY, bco.BTN_MODE, 1) + bco.EVENT.pack(0, 0, bco.EV_SYN, 0, 0)
         + bco.EVENT.pack(0, 0, bco.EV_ABS, bco.ABS_RX, -32768))
check(reader.read() and reader.state.pressed == {bco.BTN_MODE} and reader.state.stick(True)[0] == -1.0,
      "reader: the Guide button and the right stick from a fake device")
os.close(writer)
reader.close()
check(reader.fd == -1, "reader: closed")

# Where the right stick and the triggers are. Most drivers: the stick on RX and RY, the triggers on Z and RZ. HID and
# Android (Xbox controllers over Bluetooth, 8BitDo): the stick on Z and RZ, the triggers on BRAKE and GAS, or buttons only.
GAS, BRAKE = 0x09, 0x0A
STICK, WORD = (0, 255), (0, 65535)
real_ioctl = fcntl.ioctl
for name, ranges, stick_right, left_trigger, right_trigger in (
        ("Xbox controller over USB", {0: (-32768, 32767), 1: (-32768, 32767), 3: (-32768, 32767), 4: (-32768, 32767),
                                      2: (0, 1023), 5: (0, 1023)}, 3, (bco.EV_ABS, 2, 1023), (bco.EV_ABS, 5, 1023)),
        ("DualSense", {0: STICK, 1: STICK, 3: STICK, 4: STICK, 2: STICK, 5: STICK},
         3, (bco.EV_ABS, 2, 255), (bco.EV_ABS, 5, 255)),
        ("Xbox controller over Bluetooth", {0: WORD, 1: WORD, 2: WORD, 5: WORD, GAS: (0, 1023), BRAKE: (0, 1023)},
         2, (bco.EV_ABS, BRAKE, 1023), (bco.EV_ABS, GAS, 1023)),
        ("8BitDo with triggers that are only buttons", {0: STICK, 1: STICK, 2: STICK, 5: STICK},
         2, (bco.EV_KEY, bco.BTN_TL2, 1), (bco.EV_KEY, bco.BTN_TR2, 1))):

    def axis_info(_fd, request, buf, ranges=ranges):
        """EVIOCGABS as the kernel answers it: zeros for an axis that the controller does not have."""
        lo, hi = ranges.get((request & 0xFF) - 0x40, (0, 0))
        buf[:] = bco.ABSINFO.pack(0, lo, hi, 0, 0, 0)

    fcntl.ioctl = axis_info
    reader = bco.Reader(str(fifo))
    fcntl.ioctl = real_ioctl
    pad = reader.state
    triggers = {left_trigger[1], right_trigger[1]}
    for axis, (lo, hi) in ranges.items():            # nothing touched: the sticks in the middle, the triggers out
        pad.feed(bco.EV_ABS, axis, lo if axis in triggers else (lo + hi + 1) // 2)
    seen = [[round(v, 1) + 0.0 for v in (*pad.stick(True), pad.trigger(False), pad.trigger(True))]]
    for event in ((bco.EV_ABS, stick_right, ranges[stick_right][1]), left_trigger, right_trigger):
        pad.feed(*event)
        seen.append([round(v, 1) + 0.0 for v in (*pad.stick(True), pad.trigger(False), pad.trigger(True))])
    check(seen == [[0, 0, 0, 0], [1, 0, 0, 0], [1, 0, 1, 0], [1, 0, 1, 1]],
          f"pad: {name}: the right stick, the left and the right trigger each move only themselves ({seen})")
    reader.close()

calls: list[tuple] = []


def fake_ioctl(fd, request, arg):
    calls.append(("ioctl", request))
    if request == bco.EVIOCSFF:
        struct.pack_into("h", arg, 2, 7)       # the kernel fills in the effect's id
    return 0


node = TMP / "event-rumble"
node.write_bytes(b"")
ok = bco.rumble(str(node), 10, ioctl=fake_ioctl, write=lambda fd, data: calls.append(("write", bco.EVENT.unpack(data))))
check(ok and calls == [("ioctl", bco.EVIOCSFF), ("write", (0, 0, bco.EV_FF, 7, 1)), ("ioctl", bco.EVIOCRMFF)],
      f"rumble: upload the effect, play it with its id, remove it ({calls})")
check(not bco.rumble(str(TMP / "gone")) and "rumble: cannot open" in journal(), "rumble: a missing device: False, logged")


def refuse(fd, request, arg):
    raise OSError(38, "Function not implemented")


check(not bco.rumble(str(node), 10, ioctl=refuse) and "failed" in journal(), "rumble: a device that refuses: False, logged")

# ================================================================================= the overlay's choice ===
with Real():
    cfg = TMP / "config" / "bugos" / "controller-overlay"
    check(bco.config_file() == cfg and bco.overlay_settings() == {"on": True, "hold": False},
          "overlay: on, press the Guide button, without a file")
    check(bco.save_overlay(hold=True, junk=True) and json.loads(cfg.read_text()) == {"on": True, "hold": True},
          "overlay: the choice is saved as JSON for the shell (instellingen.lees)")
    check(bco.save_overlay(on=False) and bco.overlay_settings() == {"on": False, "hold": True}, "overlay: off, hold kept")
    cfg.write_text("[1, 2]")
    check(bco.overlay_settings() == bco.DEFAULT_OVERLAY, "overlay: a file that is not an object: the defaults")
    cfg.write_text("{broken")
    check(bco.overlay_settings() == bco.DEFAULT_OVERLAY, "overlay: a broken file: the defaults")
    cfg.unlink()

# ============================================================================================== the page ===
from PySide6.QtCore import QThreadPool  # noqa: E402

import bugos_settings_controllers as scon  # noqa: E402

loader = importlib.machinery.SourceFileLoader("instellingen", str(SYSTEM / "usr/bin/bugos-settings"))
mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("instellingen", loader))
sys.modules["instellingen"] = mod
loader.exec_module(mod)
app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])


def settle() -> None:
    for _ in range(6):
        QThreadPool.globalInstance().waitForDone(10000)
        app.processEvents()


window = mod.Instellingen("controllers")
window.show()
settle()
page = window.paginas["controllers"]
check(window.huidige() == "controllers" and page.naam() == "Controllers" and "controllers" in window.nav.delen("apparaten"),
      "page: 'bugos-settings controllers', a sub-page of Devices")
check(page.beta_label is not None and page.beta_label.text() == "Beta", "page: Beta next to the title")
titles = [(r.titel.text(), r.uitleg.text()) for r in page.rows.values()]
check(titles == [("Xbox Wireless Controller", "Bluetooth · battery 80%"),
                 ("DualSense Wireless Controller", "USB · charging, 45%")],
      f"page: one row per controller with its connection and battery ({titles})")
check(all(r.test_button.isVisibleTo(page) and r.test_button.text() == "Test" for r in page.rows.values())
      and page.empty_row.isHidden() and page.pair_row.isVisibleTo(page), "page: Test on each; Pair a controller")
check(scon.status_text(bco.Controller("k", "8BitDo", "bluetooth", False)) == "Not connected"
      and scon.status_text(bco.Controller("k", "Pad", "usb")) == "USB", "page: 'Not connected', and no battery line")
check(page.overlay_switch.isChecked() and page.overlay_row.titel.text() == "Controller overlay"
      and page.guide.knoppen[False].isChecked() and page.guide_row.isEnabled() and page.guide_row.titel.isEnabled(),
      "page: Controller overlay on, Guide button: Press")
steam_line = page.deps.lines["controllers-overlay-steam"]
off_line = page.deps.lines["controllers-guide-overlay-off"]
check(steam_line.isVisibleTo(page) and steam_line.plain == "In Console mode and in games from Steam, Steam's own "
      "overlay opens instead." and not off_line.isVisibleTo(page),
      "dependency: with Steam installed, the overlay row names Console mode and Steam's overlay")

page.guide.knoppen[True].click()
check(bi._VB["controller_overlay"] == {"on": True, "hold": True}, "Guide button: Hold is saved")
page.overlay_switch.click()
settle()
check(bi._VB["controller_overlay"]["on"] is False and not steam_line.isVisibleTo(page) and off_line.isVisibleTo(page)
      and off_line.plain == "Turn on Controller overlay to use this." and not page.guide_row.titel.isEnabled()
      and not page.guide.isEnabled(), "dependency: overlay off: the Guide button row says so and is disabled")
page.overlay_switch.click()
settle()
check(page.guide.isEnabled() and not off_line.isVisibleTo(page), "dependency: overlay on again: the Guide button works")

saved = bco.save_overlay
bco.save_overlay = lambda **_k: False
page.overlay_switch.click()
settle()
check(page.overlay_switch.isChecked() and not page.melding.isHidden()
      and page.melding.tekst.text() == "Couldn't save the setting.", "a failed save: the switch goes back, one message")
bco.save_overlay = saved

# The test dialog.
xbox = page.found[0]
page.open_test(xbox.key)
settle()
dialog = page.dialog
check(dialog is not None and dialog.windowTitle() == "Xbox Wireless Controller" and dialog.vibrate.isVisibleTo(dialog),
      "test: the dialog, with Vibrate for a controller with force feedback")
dialog.vibrate.click()
settle()
check(dialog.vibrate.isEnabled() and dialog.hint.text() == "Press buttons and move the sticks.", "test: vibrate (preview)")
dialog.reject()
plain = bco.Controller("input:x", "Generic USB Joystick", "usb", True, event="event9")
fifo2 = TMP / "event9"
os.mkfifo(fifo2)
reader = bco.Reader(str(fifo2))
writer = os.open(fifo2, os.O_WRONLY)
dialog = scon.TestDialog(window, plain, reader)
dialog.show()
check(not dialog.vibrate.isVisibleTo(dialog) and "Controllers > Generic USB Joystick > Vibrate hidden: the device "
      "reports no FF_RUMBLE" in journal("settings.log"), "test: no force feedback: no Vibrate (why in the journal)")
os.write(writer, bco.EVENT.pack(0, 0, bco.EV_KEY, bco.BTN_SOUTH, 1) + bco.EVENT.pack(0, 0, bco.EV_ABS, bco.ABS_HAT0Y, -1))
for _ in range(20):
    app.processEvents()
    if dialog.view.pressed_names():
        break
check(dialog.view.pressed_names() == ["A", "Up"], f"test: the drawing follows the controller ({dialog.view.pressed_names()})")
dialog.view.grab()                               # paints without errors with buttons held


def unplugged():
    raise OSError(19, "No such device")


reader.read = unplugged
dialog.read()
check(dialog.hint.text() == "The controller is no longer connected." and not dialog.notifier.isEnabled(),
      "test: an unplugged controller is said, and reading stops")
dialog.reject()
os.close(writer)
check(reader.fd == -1, "test: closing the dialog closes the device")

# X and Y. The kernel has one number (0x133) for 'X' and 'the top button', and one (0x134) for 'Y' and 'the left
# button'. The drivers of Xbox controllers mean the letter, those of Sony and Nintendo the place.
DEV.mkdir(exist_ok=True)
for n, (vendor, product, name, first, second) in enumerate((
        ("045e", "02ea", "Xbox controller over USB", "X", "Y"), ("045e", "0b13", "Xbox controller over Bluetooth", "X", "Y"),
        ("2dc8", "6006", "8BitDo controller", "X", "Y"),
        ("054c", "0ce6", "DualSense (triangle, then square)", "Y", "X"),
        ("057e", "2009", "Switch Pro controller (top, then left)", "Y", "X"))):
    node = DEV / f"event{40 + n}"
    os.mkfifo(node)
    page.found = [bco.Controller("input:xy", name, "usb", True, event=node.name, vendor=vendor, product=product)]
    with Real():
        page.open_test("input:xy")
    writer, dialog, lit = os.open(node, os.O_WRONLY), page.dialog, []
    for code in (0x133, 0x134):
        os.write(writer, bco.EVENT.pack(0, 0, bco.EV_KEY, code, 1))
        dialog.read()
        lit += dialog.view.pressed_names()
        os.write(writer, bco.EVENT.pack(0, 0, bco.EV_KEY, code, 0))
        dialog.read()
    check(lit == [first, second] and not dialog.view.pressed_names(),
          f"test: {name}: the button you press is the one that lights up ({', '.join(lit)})")
    dialog.reject()
    os.close(writer)

# Real mode: a device that cannot be opened.
with Real():
    page.found = [bco.Controller("input:gone", "Gone", "usb", True, event="event99")]
    page.open_test("input:gone")
check(page.melding.tekst.text() == "Couldn't open the controller." and not page.melding.isHidden(),
      "test: a controller that cannot be opened: one message")

# The empty state and no Bluetooth.
bi._VB["controllers"] = []
bi._VB["bt"] = False
page.ververs()
settle()
check(not page.rows and page.empty_row.isVisibleTo(page) and page.empty_row.titel.text() == "No controllers connected"
      and page.pair_row.isHidden(), "empty: 'No controllers connected'; no pairing without Bluetooth")
check("Controllers > Pair a controller hidden: this PC has no Bluetooth adapter" in journal("settings.log"),
      "empty: why pairing is hidden is logged")
bi._VB["controllers"] = [bco.SAMPLE[1]]
bi._VB["bt"] = True
page.ververs()
settle()
lay = page.card.lay
order = [lay.itemAt(i).widget() for i in range(lay.count())]
order = [w for w in order if w is not None and w.objectName() != "lijn"]
check(list(page.rows) == [bco.SAMPLE[1].key] and order == [page.rows[bco.SAMPLE[1].key], page.empty_row, page.pair_row]
      and page.empty_row.isHidden() and page.pair_row.isVisibleTo(page),
      "plugged in: its row above the empty state and Pair a controller")
bi._VB.pop("controllers")
bi._VB.pop("bt")

bi._VB["controller_stack"] = False
check(not scon.ControllersPage.shown() and "Controllers page hidden: no input devices or game controller driver"
      in journal("settings.log"), "no controller stack: no page, and why is logged")
plain_window = mod.Instellingen("start")
settle()
check("controllers" not in plain_window.nav.delen("apparaten"), "no controller stack: not under Devices")
bi._VB.pop("controller_stack")
plain_window.close()
window.close()

shutil.rmtree(TMP, ignore_errors=True)
print()
print("All controller checks passed." if not failures else f"{failures} check(s) failed.")
sys.exit(1 if failures else 0)
