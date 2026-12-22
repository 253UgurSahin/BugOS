"""Game controllers (beta): what Settings > Devices > Controllers shows and does, without Qt.

Unit-tested in tools/test_controllers.py with a fake /sys, a fake udev database and fake evdev devices (FIFOs).
The page is bugos_settings_controllers; the controller overlay itself is in the shell (shell/src/gamepads.cpp).

Where it reads:
  * the controllers: the kernel's input devices (/sys/class/input/event*) that udev marks as a joystick
    (ID_INPUT_JOYSTICK in /run/udev/data/c13:<minor>; without that file: a gamepad's south button or a joystick
    trigger). One device per controller (a DualSense's touchpad and motion nodes are not joysticks). Steam Input's
    virtual controllers (made by Steam while it runs, under /devices/virtual) are left out: they are the same
    controller again. Why a device is left out goes to the journal.
  * Bluetooth: the paired devices of BlueZ with the icon input-gaming (bugos_config_netwerk), also when
    they are not connected now; matched to the input device by address (its 'uniq').
  * the battery: UPower ('upower --dump': the device with the same native-path as the controller's power_supply, or
    the BlueZ device with its address), else the power_supply in /sys itself.
  * vibration: the device's force feedback bits (FF_RUMBLE). The test view plays one short rumble (EVIOCSFF, a write
    of EV_FF, EVIOCRMFF); /dev/input/event* of a joystick is the signed-in user's through udev's uaccess tag
    (systemd's 70-uaccess.rules, and steam-devices), so no extra rules are needed.

The overlay's choice (on, and press or hold the Guide button) is ~/.config/bugos/controller-overlay (JSON); the shell
reads it with instellingen.lees("controller-overlay") and follows changes at once.
"""

from __future__ import annotations

import errno
import json
import os
import re
import shutil
import struct
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

TAG = "bugos-controllers"

# linux/input-event-codes.h
EV_KEY, EV_ABS, EV_FF, EV_SYN = 0x01, 0x03, 0x15, 0x00
BTN_JOYSTICK, BTN_SOUTH, BTN_EAST, BTN_NORTH, BTN_WEST = 0x120, 0x130, 0x131, 0x133, 0x134
BTN_X, BTN_Y = BTN_NORTH, BTN_WEST      # the same numbers: which of the two is meant depends on the driver
BTN_TL, BTN_TR, BTN_TL2, BTN_TR2 = 0x136, 0x137, 0x138, 0x139
BTN_SELECT, BTN_START, BTN_MODE, BTN_THUMBL, BTN_THUMBR = 0x13A, 0x13B, 0x13C, 0x13D, 0x13E
BTN_DPAD_UP, BTN_DPAD_DOWN, BTN_DPAD_LEFT, BTN_DPAD_RIGHT = 0x220, 0x221, 0x222, 0x223
ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ, ABS_HAT0X, ABS_HAT0Y = 0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x10, 0x11
ABS_GAS, ABS_BRAKE = 0x09, 0x0A
FF_RUMBLE = 0x50
BUS_USB, BUS_BLUETOOTH = 0x03, 0x05
VALVE, SONY, NINTENDO = "28de", "054c", "057e"

# The buttons the test view shows, by position (Xbox letters, as Windows and Steam label them).
BUTTONS = {BTN_SOUTH: "A", BTN_EAST: "B", BTN_WEST: "X", BTN_NORTH: "Y", BTN_TL: "LB", BTN_TR: "RB", BTN_TL2: "LT",
           BTN_TR2: "RT", BTN_SELECT: "View", BTN_START: "Menu", BTN_MODE: "Guide", BTN_THUMBL: "LS", BTN_THUMBR: "RS",
           BTN_DPAD_UP: "Up", BTN_DPAD_DOWN: "Down", BTN_DPAD_LEFT: "Left", BTN_DPAD_RIGHT: "Right"}


def log(line: str, warning: bool = False) -> None:
    """One line for the journal (journalctl -t bugos-controllers). BUGOS_CONTROLLERS_LOG: also to this file."""
    extra = os.environ.get("BUGOS_CONTROLLERS_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog(TAG, 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_WARNING if warning else syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001
        pass


_logged: set[str] = set()


def log_once(line: str) -> None:
    if line not in _logged:
        _logged.add(line)
        log(line)


def sys_root() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


def udev_data() -> Path:
    return Path(os.environ.get("BUGOS_UDEV_DATA", "/run/udev/data"))


def dev_input() -> Path:
    return Path(os.environ.get("BUGOS_DEV_INPUT", "/dev/input"))


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except (OSError, ValueError):
        return ""


# ------------------------------------------------------------------------------------------- capabilities ---

def bits(text: str) -> set[int]:
    """A capability bitmask as /sys writes it ('1 0 7fff0000 0': words of the machine's long, the highest first)."""
    words = text.split()
    width = struct.calcsize("l") * 8
    out: set[int] = set()
    for i, word in enumerate(reversed(words)):
        try:
            value = int(word, 16)
        except ValueError:
            continue
        b = 0
        while value:
            if value & 1:
                out.add(i * width + b)
            value >>= 1
            b += 1
    return out


def is_steam_virtual(name: str, vendor: str, virtual: bool) -> bool:
    """Steam Input's own controllers (Steam makes them with uinput while it runs): the same controller again."""
    if not virtual:
        return False
    return vendor.lower() == VALVE or name.startswith("Steam ") or bool(re.fullmatch(r"Microsoft X-Box 360 pad \d+", name))


def udev_props(dev_numbers: str) -> dict[str, str]:
    """udev's properties of a device node from its database file (c<major>:<minor>)."""
    out: dict[str, str] = {}
    for line in _read(udev_data() / f"c{dev_numbers}").splitlines():
        if line.startswith("E:") and "=" in line:
            k, v = line[2:].split("=", 1)
            out[k] = v
    return out


@dataclass
class Controller:
    key: str                     # 'bt:<address>' or 'input:<vendor>:<product>:<phys>'
    name: str
    connection: str              # usb, bluetooth or other
    connected: bool = True
    battery: int | None = None
    charging: bool = False
    event: str = ""              # event12: its node in /dev/input (empty when not connected)
    rumble: bool = False
    address: str = ""            # Bluetooth address (upper case), when it has one
    vendor: str = ""
    product: str = ""
    supply: str = ""             # its power_supply name in /sys (for UPower)
    level: str = ""              # low, critical, normal, high, full: for one that does not measure a percentage

    @property
    def device(self) -> str:
        return str(dev_input() / self.event) if self.event else ""

    @property
    def letters(self) -> bool:
        """Does it report X and Y by their letter (X is BTN_X, so also 'the top button')? The drivers of Xbox
        controllers do, over USB and over Bluetooth, and so do controllers that follow the HID and Android numbers;
        those of Sony and Nintendo report the place. SDL, and with it games, tells them apart by the maker as well."""
        return self.vendor.lower() not in (SONY, NINTENDO)


def _power_supply(device_dir: Path) -> tuple[str, int | None, bool]:
    """The power_supply next to an input device (hid-playstation, hid-nintendo, xpadneo, xpad...): (name, %, charging)."""
    try:
        node = Path(os.path.realpath(device_dir))
    except OSError:
        return "", None, False
    for _ in range(4):
        ps = node / "power_supply"
        try:
            for sup in sorted(ps.iterdir()):
                cap = _read(sup / "capacity")
                status = _read(sup / "status").lower()
                return sup.name, int(cap) if cap.isdigit() else None, status == "charging"
        except OSError:
            pass
        node = node.parent
    return "", None, False


def input_controllers() -> list[Controller]:
    """The controllers the kernel has now, one per joystick node."""
    root = sys_root() / "class" / "input"
    try:
        events = sorted((p for p in root.iterdir() if re.fullmatch(r"event\d+", p.name)), key=lambda p: int(p.name[5:]))
    except OSError:
        return []
    out: list[Controller] = []
    for ev in events:
        dev = ev / "device"
        name = _read(dev / "name")
        vendor, product = _read(dev / "id" / "vendor"), _read(dev / "id" / "product")
        try:
            bus = int(_read(dev / "id" / "bustype") or "0", 16)
        except ValueError:
            bus = 0
        keys = bits(_read(dev / "capabilities" / "key"))
        props = udev_props(_read(ev / "dev"))
        if props:
            joystick = props.get("ID_INPUT_JOYSTICK") == "1"
        else:
            joystick = BTN_SOUTH in keys or any(BTN_JOYSTICK <= k < BTN_JOYSTICK + 16 for k in keys)
        if not joystick:
            continue
        real = os.path.realpath(dev)
        virtual = "/devices/virtual/" in real
        if is_steam_virtual(name, vendor, virtual):
            log_once(f"{name} ({vendor}:{product}) hidden: Steam Input's virtual controller")
            continue
        uniq = _read(dev / "uniq")
        address = uniq.upper() if re.fullmatch(r"(?i)[0-9a-f]{2}(:[0-9a-f]{2}){5}", uniq) else ""
        connection = "bluetooth" if bus == BUS_BLUETOOTH else "usb" if bus == BUS_USB else "other"
        supply, battery, charging = _power_supply(dev)
        ff = bits(_read(dev / "capabilities" / "ff"))
        key = f"bt:{address}" if address else f"input:{vendor}:{product}:{_read(dev / 'phys') or ev.name}"
        out.append(Controller(key, name or "Controller", connection, True, battery, charging, ev.name,
                              FF_RUMBLE in ff, address, vendor, product, supply))
    return out


def parse_upower(text: str) -> list[dict[str, str]]:
    """'upower --dump': one dict per device (native-path, serial, model, percentage, state, ...)."""
    devices: list[dict[str, str]] = []
    cur: dict[str, str] | None = None
    for line in text.splitlines():
        if line.startswith("Device:"):
            cur = {"path": line.split(":", 1)[1].strip()}
            devices.append(cur)
        elif cur is not None and ":" in line:
            k, v = line.strip().split(":", 1)
            cur.setdefault(k.strip(), v.strip())
    return devices


def upower_battery(devices: list[dict[str, str]], c: Controller) -> tuple[int | None, bool, str] | None:
    """(percentage, charging, level). With a level, as a Switch Pro Controller gives, the percentage is made up from it:
    upower itself prints '55% (should be ignored)' then."""
    for d in devices:
        native = d.get("native-path", "")
        serial = d.get("serial", "").upper()
        if (c.supply and native == c.supply) or (c.address and (serial == c.address
                                                               or native.upper().endswith(c.address.replace(":", "_")))):
            level, charging = d.get("battery-level", ""), d.get("state", "") == "charging"
            m = re.match(r"(\d+)", d.get("percentage", ""))
            if level or m:
                return None if level else int(m.group(1)), charging, level
    return None


def _run(*cmd: str, timeout: int = 5) -> tuple[int, str]:
    if not shutil.which(cmd[0]):
        return 127, ""
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, check=False)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError):
        return 1, ""


RUN = _run


def bluetooth_controllers() -> list[Controller]:
    """Paired Bluetooth controllers (BlueZ's icon input-gaming), connected or not."""
    try:
        import bugos_config_netwerk as net
        if not net.bt_hardware():
            return []
        devices = net.bt_apparaten()
    except Exception as e:  # noqa: BLE001  Bluetooth is a bonus here: never stop the page
        log(f"Bluetooth devices not read: {e}", warning=True)
        return []
    return [Controller(f"bt:{d.adres.upper()}", d.naam, "bluetooth", d.verbonden, d.batterij, False, "", False,
                       d.adres.upper()) for d in devices if d.soort == "input-gaming"]


SAMPLE = [Controller("bt:AA:BB:CC:DD:EE:10", "Xbox Wireless Controller", "bluetooth", True, 80, False, "", True,
                     "AA:BB:CC:DD:EE:10", "045e", "0b13"),
          Controller("input:054c:0ce6:usb-0000:0c:00.3-2/input3", "DualSense Wireless Controller", "usb", True, 45,
                     True, "", True, "", "054c", "0ce6")]


def controllers() -> list[Controller]:
    """Every controller: the connected ones first (with their battery), then paired Bluetooth ones that are away."""
    import bugos_config as bi
    if bi.VOORBEELD:
        return [Controller(**c.__dict__) for c in bi._VB.get("controllers", SAMPLE)]
    found = input_controllers()
    by_address = {c.address: c for c in found if c.address}
    for b in bluetooth_controllers():
        c = by_address.get(b.address)
        if c is None:
            if not b.connected:
                found.append(b)
            continue
        c.name = b.name or c.name
        if c.battery is None:
            c.battery = b.battery
    code, out = RUN("upower", "--dump")
    devices = parse_upower(out) if code == 0 else []
    for c in found:
        if not c.connected:
            continue
        up = upower_battery(devices, c)
        if up is not None:
            c.battery, c.charging, c.level = up
    return found


# ----------------------------------------------------------------------------------------- is there a stack ---

GAMEPAD_MODULES = ("xpad", "hid_playstation", "hid_sony", "hid_nintendo", "hid_microsoft", "hid_xpadneo", "hid_steam",
                   "usbhid", "hid_generic", "joydev")


def stack_available() -> bool:
    """Can this PC use a game controller at all: input devices and a gamepad driver (loaded, or in modules.dep)?"""
    import bugos_config as bi
    if bi.VOORBEELD:
        return bool(bi._VB.get("controller_stack", True))
    root = sys_root()
    if not (root / "class" / "input").is_dir():
        return False
    if any((root / "module" / m).is_dir() for m in GAMEPAD_MODULES):
        return True
    dep = Path(os.environ.get("BUGOS_MODULES_DEP", f"/lib/modules/{os.uname().release}/modules.dep"))
    text = _read(dep)
    return any(f"/{m.replace('_', '-')}.ko" in text or f"/{m}.ko" in text for m in ("xpad", "hid-playstation", "usbhid"))


# ------------------------------------------------------------------------------------- the overlay's choice ---

def config_file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "controller-overlay"


DEFAULT_OVERLAY = {"on": True, "hold": False}


def overlay_settings() -> dict:
    import bugos_config as bi
    if bi.VOORBEELD:
        return dict(bi._VB.setdefault("controller_overlay", dict(DEFAULT_OVERLAY)))
    try:
        data = json.loads(config_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(DEFAULT_OVERLAY)
    if not isinstance(data, dict):
        return dict(DEFAULT_OVERLAY)
    return {"on": bool(data.get("on", True)), "hold": bool(data.get("hold", False))}


def save_overlay(**changes) -> bool:
    import bugos_config as bi
    s = {**overlay_settings(), **{k: bool(v) for k, v in changes.items() if k in DEFAULT_OVERLAY}}
    if bi.VOORBEELD:
        bi._VB["controller_overlay"] = s
        return True
    path = config_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_text(json.dumps(s) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError as e:
        log(f"cannot save the overlay choice: {e}", warning=True)
        return False


# --------------------------------------------------------------------------------------- reading a controller ---
# struct input_event: a struct timeval (two longs), __u16 type, __u16 code, __s32 value.
EVENT = struct.Struct("llHHi")
ABSINFO = struct.Struct("iiiiii")      # value, minimum, maximum, fuzz, flat, resolution


def _ioc(direction: int, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord("E") << 8) | nr


def eviocgabs(axis: int) -> int:
    return _ioc(2, 0x40 + axis, ABSINFO.size)


# struct ff_effect: type, id, direction, trigger (button, interval), replay (length, delay), then a union aligned like
# a pointer (the periodic effect has one): 16 bytes of header, then 32 (64-bit) or 28 (32-bit) bytes of union.
FF_UNION = 32 if struct.calcsize("P") == 8 else 28
FF_EFFECT_SIZE = 16 + FF_UNION
EVIOCSFF = _ioc(1, 0x80, FF_EFFECT_SIZE)
EVIOCRMFF = _ioc(1, 0x81, struct.calcsize("i"))


def rumble_effect(strong: int, weak: int, length_ms: int) -> bytearray:
    head = struct.pack("HhHHHHH", FF_RUMBLE, -1, 0, 0, 0, max(0, min(length_ms, 0xFFFF)), 0)
    body = struct.pack("HH", max(0, min(strong, 0xFFFF)), max(0, min(weak, 0xFFFF)))
    return bytearray(head + b"\x00" * (16 - len(head)) + body + b"\x00" * (FF_UNION - len(body)))


@dataclass
class PadState:
    """What the test view draws: the buttons held (by place), the sticks (-1..1) and the triggers (0..1)."""
    ranges: dict[int, tuple[int, int]] = field(default_factory=dict)      # of the axes that the controller has
    pressed: set[int] = field(default_factory=set)
    axes: dict[int, float] = field(default_factory=dict)
    letters: bool = False        # Controller.letters

    @property
    def right_stick(self) -> tuple[int, int]:
        """The axes of the right stick (x, y). Most drivers: RX and RY, and the triggers on Z and RZ. HID and Android
        (Xbox controllers over Bluetooth, 8BitDo): Z and RZ, and the triggers on BRAKE and GAS or only as buttons."""
        z = ABS_Z in self.ranges and ABS_RZ in self.ranges and not (ABS_RX in self.ranges and ABS_RY in self.ranges)
        return (ABS_Z, ABS_RZ) if z else (ABS_RX, ABS_RY)

    @property
    def triggers(self) -> tuple[int, int]:
        """The axes of the triggers (left, right)."""
        gas = ABS_GAS in self.ranges or ABS_BRAKE in self.ranges or self.right_stick == (ABS_Z, ABS_RZ)
        return (ABS_BRAKE, ABS_GAS) if gas else (ABS_Z, ABS_RZ)

    def norm(self, axis: int, value: int) -> float:
        lo, hi = self.ranges.get(axis, (-32768, 32767) if axis not in self.triggers else (0, 255))
        if hi <= lo:
            return 0.0
        if axis in self.triggers and lo >= 0:
            return max(0.0, min(1.0, (value - lo) / (hi - lo)))
        return max(-1.0, min(1.0, (2 * (value - lo) / (hi - lo)) - 1))

    def feed(self, kind: int, code: int, value: int) -> bool:
        """One evdev event. True when something the view shows changed."""
        if kind == EV_KEY:
            if self.letters:
                code = {BTN_X: BTN_WEST, BTN_Y: BTN_NORTH}.get(code, code)
            before = code in self.pressed
            (self.pressed.add if value else self.pressed.discard)(code)
            return before != bool(value)
        if kind == EV_ABS:
            if code in (ABS_HAT0X, ABS_HAT0Y):
                neg, pos = (BTN_DPAD_LEFT, BTN_DPAD_RIGHT) if code == ABS_HAT0X else (BTN_DPAD_UP, BTN_DPAD_DOWN)
                self.pressed.discard(neg)
                self.pressed.discard(pos)
                if value < 0:
                    self.pressed.add(neg)
                elif value > 0:
                    self.pressed.add(pos)
                return True
            self.axes[code] = self.norm(code, value)
            return True
        return False

    def stick(self, right: bool) -> tuple[float, float]:
        x, y = self.right_stick if right else (ABS_X, ABS_Y)
        return self.axes.get(x, 0.0), self.axes.get(y, 0.0)

    def trigger(self, right: bool) -> float:
        v = self.axes.get(self.triggers[right], 0.0)
        held = BTN_TR2 if right else BTN_TL2
        return 1.0 if held in self.pressed and v == 0.0 else max(0.0, v)


class Reader:
    """A controller's event node, read without blocking (the test view polls fileno() with a QSocketNotifier).
    Never grabbed: the game and Steam keep getting every press."""

    def __init__(self, path: str, letters: bool = False):
        self.path = path
        self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        self.state = PadState(letters=letters)
        import fcntl
        for axis in (ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ, ABS_GAS, ABS_BRAKE):
            buf = bytearray(ABSINFO.size)
            try:
                fcntl.ioctl(self.fd, eviocgabs(axis), buf)
            except OSError:
                continue   # not an evdev node with this axis (or a test's FIFO): the usual ranges
            _v, lo, hi, *_ = ABSINFO.unpack(buf)
            if hi > lo:    # the kernel answers with zeros for an axis that the controller does not have
                self.state.ranges[axis] = (lo, hi)

    def fileno(self) -> int:
        return self.fd

    def read(self) -> bool:
        """Read what is there. True when the view should redraw. Raises OSError when the device went away."""
        changed = False
        while True:
            try:
                data = os.read(self.fd, EVENT.size * 64)
            except BlockingIOError:
                return changed
            if not data:
                return changed
            for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
                _s, _us, kind, code, value = EVENT.unpack_from(data, i)
                changed = self.state.feed(kind, code, value) or changed

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1


def rumble(path: str, length_ms: int = 600, ioctl=None, write=None) -> bool:
    """One short rumble on the controller. False (and why in the journal) when it cannot."""
    import fcntl
    ioctl = ioctl or fcntl.ioctl
    write = write or os.write
    try:
        fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
    except OSError as e:
        log(f"rumble: cannot open {path}: {os.strerror(e.errno or errno.EIO)}", warning=True)
        return False
    try:
        effect = rumble_effect(0xC000, 0xC000, length_ms)
        ioctl(fd, EVIOCSFF, effect)
        effect_id = struct.unpack_from("h", effect, 2)[0]
        write(fd, EVENT.pack(0, 0, EV_FF, effect_id, 1))
        import time
        time.sleep(length_ms / 1000)
        try:
            ioctl(fd, EVIOCRMFF, effect_id)
        except OSError:
            pass
        return True
    except OSError as e:
        log(f"rumble on {path} failed: {e}", warning=True)
        return False
    finally:
        os.close(fd)
