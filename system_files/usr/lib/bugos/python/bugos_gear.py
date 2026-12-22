"""Gaming gear: gaming mouse settings (ratbagd) and the batteries of mice, keyboards, headsets and controllers (UPower).

No Qt: used by Settings > Devices > Mouse and touchpad (the mouse's own card: DPI, polling rate, buttons, profile,
battery) and Settings > Devices > Bluetooth ("Other devices"). Tested in tools/test_gear.py against a fake ratbagd and
a fake UPower on a private system bus.

Backends, both on the system bus and both open to a local user (no root, no network):
- org.freedesktop.ratbag1 (libratbag-ratbagd, D-Bus activated). Its API is not declared stable, so only the version
  in the image is used (RATBAG_API); any other version gives no gaming rows and one journal line. Writes set
  properties, then Device.Commit(). ratbagd commits asynchronously: on failure it re-reads the mouse and emits Resync,
  so after Commit this module waits until the profiles are no longer dirty and reads back what it wrote. A value that
  did not stick means the mouse refused it.
- org.freedesktop.UPower: every device with a battery. The kernel (hid-logitech-hidpp, hid-steelseries, hid-playstation
  and others) reports wired and 2.4 GHz devices; BlueZ devices are listed by the Bluetooth page itself. Low-battery
  notifications already come from PowerDevil.

Everything raw (object paths, models, values, every commit) goes to the journal: journalctl -t bugos-gear.
Test hooks: DBUS_SYSTEM_BUS_ADDRESS (a private bus), BUGOS_SYS (a fake /sys), BUGOS_GEAR_LOG (journal lines also to
this file), BUGOS_GEAR_WAIT (seconds to wait for a commit).
"""

from __future__ import annotations

import copy
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

if __package__ in (None, "") and str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import bugos_config as _c  # noqa: E402
from bugos_base import t  # noqa: E402

RATBAG = "org.freedesktop.ratbag1"
RATBAG_PATH = "/org/freedesktop/ratbag1"
# Manager.APIVersion of libratbag-ratbagd 0.18 (Fedora 44, in the image). tools/test_image.sh checks the image has it.
RATBAG_API = 2
UPOWER = "org.freedesktop.UPower"
UPOWER_PATH = "/org/freedesktop/UPower"

# Button.Mapping action types and the special actions (libratbag's enum ratbag_button_action_special).
ACTION_NONE, ACTION_BUTTON, ACTION_SPECIAL, ACTION_KEY, ACTION_MACRO = 0, 1, 2, 3, 4
SPECIAL = 1 << 30
DOUBLE_CLICK = SPECIAL + 1
WHEEL_LEFT, WHEEL_RIGHT, WHEEL_UP, WHEEL_DOWN = SPECIAL + 2, SPECIAL + 3, SPECIAL + 4, SPECIAL + 5
RATCHET_MODE = SPECIAL + 6
DPI_CYCLE_UP, DPI_CYCLE_DOWN, DPI_UP, DPI_DOWN = SPECIAL + 7, SPECIAL + 8, SPECIAL + 9, SPECIAL + 10
DPI_SHIFT, DPI_DEFAULT = SPECIAL + 11, SPECIAL + 12
PROFILE_CYCLE_UP, PROFILE_CYCLE_DOWN, PROFILE_UP, PROFILE_DOWN = SPECIAL + 13, SPECIAL + 14, SPECIAL + 15, SPECIAL + 16
SECOND_MODE, BATTERY_LEVEL = SPECIAL + 17, SPECIAL + 18
CAP_SEPARATE_XY = 1     # Resolution.Capabilities

# What the Buttons dialog offers, in this order: (key, action type, value).
ACTIONS = (("left", ACTION_BUTTON, 1), ("right", ACTION_BUTTON, 2), ("middle", ACTION_BUTTON, 3),
           ("back", ACTION_BUTTON, 4), ("forward", ACTION_BUTTON, 5), ("dpi_up", ACTION_SPECIAL, DPI_UP),
           ("dpi_down", ACTION_SPECIAL, DPI_DOWN), ("dpi_cycle", ACTION_SPECIAL, DPI_CYCLE_UP),
           ("profile_cycle", ACTION_SPECIAL, PROFILE_CYCLE_UP), ("scroll_left", ACTION_SPECIAL, WHEEL_LEFT),
           ("scroll_right", ACTION_SPECIAL, WHEEL_RIGHT), ("disabled", ACTION_NONE, 0))

# UPower Device.Type -> kind; State and BatteryLevel.
UPOWER_KINDS = {5: "mouse", 6: "keyboard", 8: "phone", 10: "tablet", 12: "gamepad", 13: "pen", 14: "touchpad",
                17: "headset", 18: "speakers", 19: "headphones", 22: "remote", 26: "wearable"}
NOT_PERIPHERALS = {1, 3, 4, 11}           # line power, UPS, monitor, computer
STATE_CHARGING, STATE_FULL = 1, 4
LEVELS = {3: "low", 4: "critical", 6: "medium", 7: "high", 8: "full"}

_logged: set[str] = set()


# ------------------------------------------------------------------------------------------------ journal ---

def log(line: str, once: str = "") -> None:
    """One line for the journal (journalctl -t bugos-gear). once: a key; the same key is logged once per process."""
    if once:
        if once in _logged:
            return
        _logged.add(once)
    extra = os.environ.get("BUGOS_GEAR_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-gear", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001  logging must never break Settings
        pass


# ------------------------------------------------------------------------------------------------ busctl ---

def unwrap(value):
    """busctl --json writes a variant as {"type": "u", "data": 800}; a property of type v is a variant in a variant."""
    while isinstance(value, dict) and set(value) == {"type", "data"}:
        value = value["data"]
    return value


def _busctl(*args: str, timeout: int = 10) -> tuple[bool, list]:
    """busctl --system ... --json=short: (ok, the values of the reply)."""
    code, out = _c.draai("busctl", "--system", f"--timeout={timeout}", *args, "--json=short", timeout=timeout + 5)
    values = []
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                values.append(unwrap(json.loads(line)))
            except ValueError:
                pass
    return code == 0, values


def _get_all(service: str, path: str, interface: str) -> dict:
    ok, values = _busctl("call", service, path, "org.freedesktop.DBus.Properties", "GetAll", "s", interface)
    if not ok or not values or not isinstance(values[0], list) or not values[0] or not isinstance(values[0][0], dict):
        return {}
    return {k: unwrap(v) for k, v in values[0][0].items()}


def _get(service: str, path: str, interface: str, name: str):
    ok, values = _busctl("get-property", service, path, interface, name)
    return values[0] if ok and values else None


# ------------------------------------------------------------------------------------------ gaming mouse ---

@dataclass
class Stage:
    """A DPI stage (ratbag Resolution) of a profile."""
    path: str
    index: int
    dpi: tuple[int, ...]          # (800,) or (800, 400) for separate X and Y
    active: bool = False
    default: bool = False
    disabled: bool = False
    choices: list[int] = field(default_factory=list)   # the DPI values the mouse supports
    separate_xy: bool = False

    @property
    def usable(self) -> bool:
        return not self.disabled and bool(self.dpi) and self.dpi[0] > 0


@dataclass
class Button:
    path: str
    index: int
    action: int                   # ACTION_*
    value: object                 # button number, special or key code; a list of (type, code) for a macro
    types: list[int] = field(default_factory=list)


@dataclass
class Profile:
    path: str
    index: int
    name: str = ""
    active: bool = False
    disabled: bool = False
    report_rate: int = 0
    report_rates: list[int] = field(default_factory=list)
    stages: list[Stage] = field(default_factory=list)
    buttons: list[Button] = field(default_factory=list)
    leds: int = 0


@dataclass
class Mouse:
    """A mouse ratbagd can configure."""
    path: str
    model: str                    # usb:046d:c08b:0
    name: str
    profiles: list[Profile] = field(default_factory=list)

    @property
    def ids(self) -> tuple[str, str] | None:
        """(vendor, product) from Model, lower-case hex."""
        parts = self.model.split(":")
        if len(parts) >= 3 and all(re.fullmatch(r"[0-9a-fA-F]{1,4}", p) for p in parts[1:3]):
            return parts[1].lower().zfill(4), parts[2].lower().zfill(4)
        return None

    @property
    def profile(self) -> Profile | None:
        return next((p for p in self.profiles if p.active), self.profiles[0] if self.profiles else None)

    @property
    def enabled_profiles(self) -> list[Profile]:
        return [p for p in self.profiles if not p.disabled]


def _uint_list(value) -> list[int]:
    return [int(v) for v in value] if isinstance(value, list) else []


def _dpi(value) -> tuple[int, ...]:
    if isinstance(value, list):
        return tuple(int(v) for v in value)
    try:
        return (int(value),)
    except (TypeError, ValueError):
        return ()


def read_stage(path: str, props: dict) -> Stage:
    return Stage(path, int(props.get("Index", 0) or 0), _dpi(props.get("Resolution")), bool(props.get("IsActive")),
                 bool(props.get("IsDefault")), bool(props.get("IsDisabled")), _uint_list(props.get("Resolutions")),
                 CAP_SEPARATE_XY in _uint_list(props.get("Capabilities")))


def read_button(path: str, props: dict) -> Button:
    mapping = props.get("Mapping")
    action, value = ACTION_NONE, 0
    if isinstance(mapping, list) and len(mapping) == 2:
        action, value = int(mapping[0]), unwrap(mapping[1])
    return Button(path, int(props.get("Index", 0) or 0), action, value, _uint_list(props.get("ActionTypes")))


def ratbag_api() -> int | None:
    """Manager.APIVersion, or None when ratbagd is not there."""
    value = _get(RATBAG, RATBAG_PATH, f"{RATBAG}.Manager", "APIVersion")
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def read_mouse(path: str) -> Mouse | None:
    """One ratbag device: every profile, and the stages and buttons of the active profile."""
    dev = _get_all(RATBAG, path, f"{RATBAG}.Device")
    if not dev:
        return None
    mouse = Mouse(path, str(dev.get("Model", "")), str(dev.get("Name", "")))
    for ppath in dev.get("Profiles") or []:
        p = _get_all(RATBAG, ppath, f"{RATBAG}.Profile")
        if not p:
            continue
        mouse.profiles.append(Profile(ppath, int(p.get("Index", 0) or 0), str(p.get("Name", "") or ""),
                                      bool(p.get("IsActive")), bool(p.get("Disabled")),
                                      int(p.get("ReportRate", 0) or 0), _uint_list(p.get("ReportRates")),
                                      leds=len(p.get("Leds") or [])))
        if p.get("IsActive"):
            prof = mouse.profiles[-1]
            for rpath in p.get("Resolutions") or []:
                r = _get_all(RATBAG, rpath, f"{RATBAG}.Resolution")
                if r:
                    prof.stages.append(read_stage(rpath, r))
            for bpath in p.get("Buttons") or []:
                b = _get_all(RATBAG, bpath, f"{RATBAG}.Button")
                if b:
                    prof.buttons.append(read_button(bpath, b))
    mouse.profiles.sort(key=lambda p: p.index)
    return mouse


def ratbag_devices() -> list[Mouse]:
    """The mice ratbagd knows. Not there, or another API version: an empty list (and one journal line)."""
    if _c.VOORBEELD:
        return sample_mice()
    api = ratbag_api()
    if api is None:
        log("ratbagd: not available on the system bus", once="ratbag-missing")
        return []
    if api != RATBAG_API:
        log(f"ratbagd: APIVersion {api}, BugOS supports {RATBAG_API}; gaming mouse settings are off",
            once=f"ratbag-api-{api}")
        return []
    paths = _get(RATBAG, RATBAG_PATH, f"{RATBAG}.Manager", "Devices") or []
    mice = [m for m in (read_mouse(p) for p in paths) if m is not None]
    for m in mice:
        prof = m.profile
        log(f"ratbagd: {m.path} model={m.model} name={m.name!r} profiles={len(m.profiles)} "
            f"active={prof.index if prof else '-'} rate={prof.report_rate if prof else '-'} "
            f"stages={[s.dpi for s in prof.stages] if prof else []}", once=f"mouse-{m.path}-{m.model}")
    return mice


def match_mouse(sysnaam: str, name: str, mice: list[Mouse]) -> Mouse | None:
    """The ratbag device behind a KWin pointer: by vendor:product from /sys, else by name."""
    ids = _c.vendor_product(sysnaam)
    if ids:
        for m in mice:
            if m.ids == (ids[1], ids[2]):
                return m
    wanted = name.strip().lower()
    return next((m for m in mice if wanted and m.name.strip().lower() == wanted), None)


# ---- writes ---

@dataclass
class Change:
    """One write, queued by the page and done by apply(): kind is stage, rate, button, profile or stage_dpi."""
    kind: str
    path: str                     # the object the write is on
    profile: str                  # the profile object it belongs to (to wait for its commit)
    value: object = None
    old: object = None


def _set(path: str, interface: str, name: str, *signature_and_values: str) -> bool:
    code, _out = _c.draai("busctl", "--system", "--timeout=10", "set-property", RATBAG, path, f"{RATBAG}.{interface}",
                          name, *signature_and_values, timeout=15)
    return code == 0


def _call(path: str, interface: str, method: str) -> bool:
    return _busctl("call", RATBAG, path, f"{RATBAG}.{interface}", method)[0]


def _write(ch: Change) -> bool:
    if ch.kind == "stage":
        return _call(ch.path, "Resolution", "SetActive")
    if ch.kind == "profile":
        return _call(ch.path, "Profile", "SetActive")
    if ch.kind == "rate":
        return _set(ch.path, "Profile", "ReportRate", "u", str(int(ch.value)))
    if ch.kind == "button":
        action, value = ch.value
        if action == ACTION_NONE:
            return _call(ch.path, "Button", "Disable")
        return _set(ch.path, "Button", "Mapping", "(uv)", str(int(action)), "u", str(int(value)))
    if ch.kind == "stage_dpi":
        dpi = tuple(int(v) for v in ch.value)
        if len(dpi) == 2:
            return _set(ch.path, "Resolution", "Resolution", "v", "(uu)", str(dpi[0]), str(dpi[1]))
        return _set(ch.path, "Resolution", "Resolution", "v", "u", str(dpi[0]))
    return False


def _stuck(ch: Change) -> bool:
    """Does the mouse have what this change wrote?"""
    iface = {"stage": "Resolution", "stage_dpi": "Resolution", "profile": "Profile", "rate": "Profile",
             "button": "Button"}[ch.kind]
    props = _get_all(RATBAG, ch.path, f"{RATBAG}.{iface}")
    if not props:
        return False
    if ch.kind in ("stage", "profile"):
        return bool(props.get("IsActive"))
    if ch.kind == "rate":
        return int(props.get("ReportRate", 0) or 0) == int(ch.value)
    if ch.kind == "stage_dpi":
        return _dpi(props.get("Resolution")) == tuple(int(v) for v in ch.value)
    b = read_button(ch.path, props)
    action, value = ch.value
    return b.action == action and (action == ACTION_NONE or unwrap(b.value) == value)


def describe(ch: Change) -> str:
    return f"{ch.kind} {ch.path}: {ch.old!r} -> {ch.value!r}"


def apply(mouse: str, changes: list[Change], wait: float | None = None) -> bool:
    """Write the changes, Commit(), wait until ratbagd has written the mouse, and check every value stuck.
    False: a write or the commit failed (ratbagd emitted Resync and the mouse has its old values again)."""
    if not changes:
        return True
    if _c.VOORBEELD:
        return _sample_apply(mouse, changes)
    wait = float(os.environ.get("BUGOS_GEAR_WAIT", "5")) if wait is None else wait
    ok = True
    for ch in changes:
        if not _write(ch):
            log(f"ratbagd: write failed: {describe(ch)}")
            ok = False
    if not _call(mouse, "Device", "Commit"):
        log(f"ratbagd: Commit on {mouse} failed")
        return False
    profiles = {ch.profile for ch in changes if ch.profile}
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if not any(_get(RATBAG, p, f"{RATBAG}.Profile", "IsDirty") for p in profiles):
            break
        time.sleep(0.15)
    else:
        log(f"ratbagd: {mouse} still dirty {wait:g} s after Commit")
        ok = False
    for ch in changes:
        if _stuck(ch):
            log(f"ratbagd: commit {describe(ch)}")
        else:
            log(f"ratbagd: commit did not stick (Resync): {describe(ch)}")
            ok = False
    return ok


# ------------------------------------------------------------------------------------------- batteries ---

@dataclass
class Battery:
    """A device with a battery, as UPower sees it."""
    path: str
    native: str                   # NativePath: hidpp_battery_0, or /org/bluez/hci0/dev_AA_BB_... for BlueZ
    model: str
    kind: str                     # mouse, keyboard, gamepad, headset, ... or other
    percentage: float | None      # None: the device only reports a coarse level
    level: str = ""               # low, critical, medium, high, full (coarse level)
    charging: bool = False
    full: bool = False
    ids: tuple[str, str] | None = None   # (vendor, product) of the HID device behind it
    hid_bus: str = ""             # its bus: 0003 USB (cable or receiver), 0005 Bluetooth

    @property
    def bluez(self) -> bool:
        return self.native.startswith("/org/bluez/")

    @property
    def bluetooth(self) -> bool:
        """A Bluetooth device: BlueZ's own battery, or the kernel's for a HID device on the Bluetooth bus."""
        return self.bluez or self.hid_bus == "0005"

    @property
    def low(self) -> bool:
        return self.level in ("low", "critical") or (self.percentage is not None and self.percentage <= 15)


def kind_name(kind: str) -> str:
    """'Mouse', 'Headset' ... for a device without a model name."""
    return {"mouse": t("Muis", "Mouse"), "keyboard": t("Toetsenbord", "Keyboard"),
            "gamepad": t("Controller", "Controller"), "headset": t("Headset", "Headset"),
            "headphones": t("Koptelefoon", "Headphones"), "speakers": t("Speaker", "Speaker"), "pen": t("Pen", "Pen"),
            "tablet": t("Tekentablet", "Tablet"), "touchpad": t("Touchpad", "Touchpad"),
            "phone": t("Telefoon", "Phone"), "remote": t("Afstandsbediening", "Remote control"),
            "wearable": t("Wearable", "Wearable")}.get(kind, t("Apparaat", "Device"))


KIND_ICONS = {"mouse": "muis", "keyboard": "toetsenbord", "gamepad": "spel", "headset": "geluid", "headphones": "geluid",
              "speakers": "geluid", "pen": "potlood", "tablet": "potlood", "touchpad": "muis", "phone": "telefoon"}


def battery_name(b: Battery) -> str:
    return b.model.strip() or kind_name(b.kind)


def battery_icon(b: Battery) -> str:
    return KIND_ICONS.get(b.kind, "batterij")


def battery_text(b: Battery) -> str:
    """'Battery 80%', 'Battery low', 'Charging · 80%', 'Fully charged'."""
    if b.full and b.percentage is not None and b.percentage >= 99:
        return t("Volledig opgeladen", "Fully charged")
    if b.percentage is not None:
        pct = f"{round(b.percentage)}%"
        return t("Opladen · {pct}", "Charging · {pct}").format(pct=pct) if b.charging else \
            t("Batterij {pct}", "Battery {pct}").format(pct=pct)
    if b.charging:
        return t("Opladen", "Charging")
    return {"low": t("Batterij bijna leeg", "Battery low"), "critical": t("Batterij bijna leeg", "Battery low"),
            "medium": t("Batterij half vol", "Battery medium"), "high": t("Batterij bijna vol", "Battery high"),
            "full": t("Batterij vol", "Battery full")}.get(b.level, t("Batterij", "Battery"))


def _hid_ids(native: str) -> tuple[str, str, str] | None:
    """(bus, vendor, product) of the HID device a kernel power_supply belongs to ('0003:046D:4099.0005')."""
    if not native or "/" in native or native.startswith("."):
        return None
    dev = Path(os.environ.get("BUGOS_SYS", "/sys")) / "class" / "power_supply" / native / "device"
    try:
        name = dev.resolve().name
    except OSError:
        return None
    m = re.match(r"^([0-9A-Fa-f]{4}):([0-9A-Fa-f]{4}):([0-9A-Fa-f]{4})\.", name)
    return (m.group(1), m.group(2).lower(), m.group(3).lower()) if m else None


def read_battery(path: str, props: dict) -> Battery | None:
    """A UPower device -> a peripheral Battery, or None for the laptop battery, line power, a UPS, a monitor..."""
    try:
        kind_code = int(props.get("Type", 0) or 0)
    except (TypeError, ValueError):
        kind_code = 0
    if path.endswith("/DisplayDevice") or kind_code in NOT_PERIPHERALS or props.get("PowerSupply"):
        return None
    if props.get("IsPresent") is False:
        return None
    native = str(props.get("NativePath", "") or "")
    level_code = int(props.get("BatteryLevel", 0) or 0)
    level = LEVELS.get(level_code, "")
    try:
        pct = float(props.get("Percentage"))
    except (TypeError, ValueError):
        pct = None
    if level:                     # a coarse level: the percentage UPower shows is made up from it
        pct = None
    state = int(props.get("State", 0) or 0)
    if pct is None and not level and state not in (STATE_CHARGING, STATE_FULL):
        return None               # nothing to show
    model = str(props.get("Model", "") or "").strip()
    hid = _hid_ids(native)
    return Battery(path, native, model, UPOWER_KINDS.get(kind_code, "other"), pct, level, state == STATE_CHARGING,
                   state == STATE_FULL, hid[1:] if hid else None, hid[0] if hid else "")


def peripheral_batteries() -> list[Battery]:
    """Every mouse, keyboard, headset, controller ... with a battery (Bluetooth devices too: Battery.bluetooth).
    UPower not there: an empty list."""
    if _c.VOORBEELD:
        return sample_batteries()
    ok, values = _busctl("call", UPOWER, UPOWER_PATH, UPOWER, "EnumerateDevices")
    if not ok or not values or not isinstance(values[0], list) or not values[0] or not isinstance(values[0][0], list):
        log("upower: not available on the system bus", once="upower-missing")
        return []
    found = []
    for path in values[0][0]:
        props = _get_all(UPOWER, path, f"{UPOWER}.Device")
        b = read_battery(path, props) if props else None
        if b is not None:
            found.append(b)
            log(f"upower: {path} native={b.native} model={b.model!r} kind={b.kind} bus={b.hid_bus or '-'} "
                f"percentage={b.percentage} level={b.level or '-'} charging={b.charging}",
                once=f"battery-{path}-{b.percentage}-{b.level}-{b.charging}")
    return sorted(found, key=lambda b: (b.kind, battery_name(b).lower()))


def has_peripheral_battery() -> bool:
    """Is there a mouse, keyboard, headset or controller with a battery? A quick look in /sys (scope=Device), for
    Settings while it opens; which ones and how full comes from UPower (peripheral_batteries)."""
    base = Path(os.environ.get("BUGOS_SYS", "/sys")) / "class" / "power_supply"
    try:
        return any((p / "scope").read_text(encoding="utf-8").strip() == "Device"
                   for p in base.iterdir() if (p / "scope").exists())
    except OSError:
        return False


def battery_for_pointer(sysnaam: str, name: str, batteries: list[Battery]) -> Battery | None:
    """The battery of a KWin pointer: the input device sits under the power_supply's HID device in /sys; or a BlueZ
    device with the same address; or the same vendor:product; or the same name."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", sysnaam or ""):
        return None
    base = Path(os.environ.get("BUGOS_SYS", "/sys"))
    inp = base / "class" / "input" / sysnaam / "device"
    try:
        real = str(inp.resolve()) if inp.exists() else ""
    except OSError:
        real = ""
    try:
        uniq = (inp / "uniq").read_text(encoding="utf-8").strip().lower()
    except OSError:
        uniq = ""
    for b in batteries:
        if b.bluez:
            if uniq and b.native.rsplit("/", 1)[-1].replace("dev_", "").replace("_", ":").lower() == uniq:
                return b
            continue
        if real and b.native and "/" not in b.native:
            try:
                dev = str((base / "class" / "power_supply" / b.native / "device").resolve())
            except OSError:
                continue
            if real == dev or real.startswith(dev + "/"):
                return b
    ids = _c.vendor_product(sysnaam)
    if ids:
        for b in batteries:
            if b.ids == (ids[1], ids[2]):
                return b
    wanted = name.strip().lower()
    for b in batteries:
        if b.model and wanted and (b.model.lower() == wanted or wanted.endswith(" " + b.model.lower())):
            return b
    return None


@dataclass
class PointerGear:
    mouse: Mouse | None = None
    battery: Battery | None = None


def pointer_gear(pointers) -> dict[str, PointerGear]:
    """For the mouse cards: per KWin pointer (bugos_config.Aanwijzer) its ratbag mouse and battery. A ratbag mouse
    goes to the first pointer that matches (some mice have two pointer devices)."""
    mice_pointers = [a for a in pointers if not a.touchpad]
    if not mice_pointers:
        return {}
    mice = ratbag_devices()
    batteries = peripheral_batteries()
    result: dict[str, PointerGear] = {}
    used: set[str] = set()
    for a in mice_pointers:
        m = match_mouse(a.sysnaam, a.naam, [m for m in mice if m.path not in used])
        if m is not None:
            used.add(m.path)
        result[a.sysnaam] = PointerGear(m, battery_for_pointer(a.sysnaam, a.naam, batteries))
    return result


# ---------------------------------------------------------------------------------------- display names ---

def physical_button(index: int) -> str:
    """The usual name of buttons 0-4 (as X and the desktops use them), else 'Button 6'."""
    names = {0: t("Linkerknop", "Left button"), 1: t("Rechterknop", "Right button"),
             2: t("Middelste knop", "Middle button"), 3: t("Terug-knop", "Back button"),
             4: t("Vooruit-knop", "Forward button")}
    return names.get(index) or t("Knop {n}", "Button {n}").format(n=index + 1)


def action_label(key: str) -> str:
    """The name of an ACTIONS key."""
    return {"left": t("Linksklik", "Left click"), "right": t("Rechtsklik", "Right click"),
            "middle": t("Middelste klik", "Middle click"), "back": t("Terug", "Back"), "forward": t("Vooruit", "Forward"),
            "dpi_up": t("DPI omhoog", "DPI up"), "dpi_down": t("DPI omlaag", "DPI down"),
            "dpi_cycle": t("DPI wisselen", "DPI cycle"), "profile_cycle": t("Profiel wisselen", "Profile cycle"),
            "scroll_left": t("Scrollen naar links", "Scroll left"),
            "scroll_right": t("Scrollen naar rechts", "Scroll right"), "disabled": t("Uit", "Disabled")}[key]


def special_label(value: int) -> str:
    """The name of a special action the Buttons dialog does not offer (shown as it is)."""
    return {DOUBLE_CLICK: t("Dubbelklik", "Double click"), WHEEL_UP: t("Scrollen omhoog", "Scroll up"),
            WHEEL_DOWN: t("Scrollen omlaag", "Scroll down"), RATCHET_MODE: t("Wielmodus", "Wheel mode"),
            DPI_CYCLE_DOWN: t("DPI terug wisselen", "DPI cycle down"), DPI_SHIFT: t("DPI-shift", "DPI shift"),
            DPI_DEFAULT: t("Standaard-DPI", "Default DPI"),
            PROFILE_CYCLE_DOWN: t("Profiel terug wisselen", "Profile cycle down"),
            PROFILE_UP: t("Volgend profiel", "Next profile"), PROFILE_DOWN: t("Vorig profiel", "Previous profile"),
            SECOND_MODE: t("Tweede functie", "Second function"),
            BATTERY_LEVEL: t("Batterijniveau", "Battery level")}.get(value, t("Speciaal", "Special"))


# Linux key codes (input-event-codes.h) for a key a button sends; others show as "Key 183".
KEY_NAMES = {1: "Esc", 14: "Backspace", 15: "Tab", 28: "Enter", 29: "Ctrl", 42: "Shift", 56: "Alt", 57: "Space",
             97: "Ctrl", 100: "Alt", 125: "Super", 102: "Home", 107: "End", 104: "Page Up", 109: "Page Down",
             103: "Up", 108: "Down", 105: "Left", 106: "Right", 111: "Delete", 110: "Insert",
             113: "Mute", 114: "Volume down", 115: "Volume up", 163: "Next track", 164: "Play/Pause",
             165: "Previous track", 166: "Stop"}
KEY_NAMES.update({2 + i: str((i + 1) % 10) for i in range(10)})
KEY_NAMES.update({16 + i: c for i, c in enumerate("QWERTYUIOP")})
KEY_NAMES.update({30 + i: c for i, c in enumerate("ASDFGHJKL")})
KEY_NAMES.update({44 + i: c for i, c in enumerate("ZXCVBNM")})
KEY_NAMES.update({59 + i: f"F{i + 1}" for i in range(10)})
KEY_NAMES.update({87: "F11", 88: "F12"})


def button_name(b: Button) -> str:
    return physical_button(b.index)


def action_key(action: int, value) -> str:
    """The ACTIONS key of a mapping, or '' when the Buttons dialog does not offer it."""
    for key, a, v in ACTIONS:
        if a == action and (a == ACTION_NONE or v == value):
            return key
    return ""


def action_name(action: int, value) -> str:
    key = action_key(action, value)
    if key:
        return action_label(key)
    if action == ACTION_BUTTON:
        return t("Knop {n}", "Button {n}").format(n=value)
    if action == ACTION_SPECIAL:
        return special_label(value)
    if action == ACTION_KEY:
        name = KEY_NAMES.get(int(value) if isinstance(value, int) else -1)
        return name if name else t("Toets {n}", "Key {n}").format(n=value)
    if action == ACTION_MACRO:
        return t("Macro", "Macro")
    return t("Onbekend", "Unknown")


def choices_for(b: Button) -> list[str]:
    """The ACTIONS keys this button can take (by its ActionTypes)."""
    return [key for key, action, _v in ACTIONS if action in b.types]


def dpi_text(dpi: tuple[int, ...]) -> str:
    if len(dpi) == 2 and dpi[0] != dpi[1]:
        return f"{dpi[0]}×{dpi[1]}"
    return str(dpi[0]) if dpi else "-"


def profile_name(p: Profile) -> str:
    return p.name.strip() or t("Profiel {n}", "Profile {n}").format(n=p.index + 1)


def nearest(choices: list[int], value: int) -> int:
    return min(choices, key=lambda c: (abs(c - value), c)) if choices else value


# ---------------------------------------------------------------------------------------- preview data ---

def sample_mice() -> list[Mouse]:
    """Preview (BUGOS_INSTELLINGEN_VOORBEELD): a Logitech G502 X behind the sample pointer event5."""
    vb = _c._VB
    if vb.get("gear_mice") is None:
        dpis = list(range(100, 25601, 50))
        mice = []
        m = Mouse("/org/freedesktop/ratbag1/device/hidraw4", "usb:046d:c08b:0", "Logitech G502 X")
        for i in range(3):
            p = Profile(f"{m.path}/p{i}", i, "", i == 0, i == 2, 1000, [125, 250, 500, 1000])
            if i < 2:
                for j, d in enumerate((800, 1600, 3200, 6400) if i == 0 else (400, 800, 1600)):
                    p.stages.append(Stage(f"{p.path}/r{j}", j, (d,), j == 1, j == 1, False, dpis))
                mapping = [(ACTION_BUTTON, 1), (ACTION_BUTTON, 2), (ACTION_BUTTON, 3), (ACTION_BUTTON, 4),
                           (ACTION_BUTTON, 5), (ACTION_SPECIAL, WHEEL_LEFT), (ACTION_SPECIAL, WHEEL_RIGHT),
                           (ACTION_SPECIAL, DPI_UP), (ACTION_SPECIAL, DPI_DOWN), (ACTION_SPECIAL, DPI_SHIFT),
                           (ACTION_MACRO, [[1, 29], [1, 46], [2, 46], [2, 29]])]
                for j, (a, v) in enumerate(mapping):
                    p.buttons.append(Button(f"{p.path}/b{j}", j, a, v, [0, 1, 2, 3, 4]))
            m.profiles.append(p)
        mice.append(m)
        vb["gear_mice"] = mice
    # A copy: the page changes its own objects as you click; what the 'mouse' has changes only in _sample_apply.
    return copy.deepcopy(vb["gear_mice"])


def sample_batteries() -> list[Battery]:
    vb = _c._VB
    if vb.get("gear_batteries") is None:
        vb["gear_batteries"] = [
            Battery("/org/freedesktop/UPower/devices/battery_hidpp_battery_0", "hidpp_battery_0", "G502 X", "mouse",
                    80.0, ids=("046d", "c08b")),
            Battery("/org/freedesktop/UPower/devices/gaming_input_ps_controller_battery_a0", "ps-controller-battery-a0",
                    "DualSense Wireless Controller", "gamepad", 55.0, charging=True),
            Battery("/org/freedesktop/UPower/devices/headset_arctis", "arctis_nova_7_battery", "Arctis Nova 7",
                    "headset", None, "low"),
            Battery("/org/freedesktop/UPower/devices/headset_dev_AA_BB_CC_DD_EE_01", "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01",
                    "Bugie's headphones", "headphones", 80.0)]
    return vb["gear_batteries"]


def _sample_apply(mouse: str, changes: list[Change]) -> bool:
    if _c._VB.get("gear_fail"):
        return False
    sample_mice()
    for m in _c._VB["gear_mice"]:
        if m.path != mouse:
            continue
        for ch in changes:
            for p in m.profiles:
                if ch.kind == "profile":
                    p.active = p.path == ch.path
                elif ch.kind == "rate" and p.path == ch.path:
                    p.report_rate = int(ch.value)
                for s in p.stages:
                    if ch.kind == "stage" and p.path == ch.profile:
                        s.active = s.path == ch.path
                    elif ch.kind == "stage_dpi" and s.path == ch.path:
                        s.dpi = tuple(ch.value)
                for b in p.buttons:
                    if ch.kind == "button" and b.path == ch.path:
                        b.action, b.value = ch.value
    return True
