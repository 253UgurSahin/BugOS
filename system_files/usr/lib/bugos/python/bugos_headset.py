"""BugOS: USB and 2.4 GHz gaming headsets through HeadsetControl (Settings > Devices > Headset).

HeadsetControl (Fedora package 'headsetcontrol', 3.x) talks to a headset's HID interface, the way the maker's app does
on Windows: battery, sidetone, the auto-off timer, the chat-mix dial, equalizer presets and the lights. Its udev rules
(/usr/lib/udev/rules.d/70-headsets.rules) give the person at the computer access to every headset it knows, so nothing
here needs root.

  present()        is a supported headset plugged in? Cheap: the USB ids in /sys against the ids in HeadsetControl's
                   udev rules (no program runs). Settings uses it to show the page at all.
  read()           the first headset as 'headsetcontrol -o json' describes it: name, capabilities, battery, chat-mix.
  apply(cap, v, key)  one change ('headsetcontrol -s 64 -o json'); True when the headset said success.

HeadsetControl can only write sidetone, the lights, the auto-off time and the preset, not read them back. What you
chose is remembered per headset (vendor:product) in ~/.config/bugos/headset.json, so the page shows your choice. (Some
headsets forget a choice when they are switched off; then the page still shows it, and choosing it again sets it.)

Only what the detected headset supports is shown (its "capabilities"); the rest is logged as hidden by Settings.
Tests: BUGOS_HEADSETCONTROL (a fake program), BUGOS_HEADSET_RULES (a rules file), BUGOS_SYS (a fake /sys),
XDG_CONFIG_HOME. Preview (BUGOS_INSTELLINGEN_VOORBEELD=1): SAMPLE below.
"""

from __future__ import annotations

import functools
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import bugos_config as bi

# HeadsetControl's capability names (its JSON "capabilities": the CAP_ enum names).
SIDETONE = "CAP_SIDETONE"
BATTERY = "CAP_BATTERY_STATUS"
LIGHTS = "CAP_LIGHTS"
INACTIVE_TIME = "CAP_INACTIVE_TIME"
CHATMIX = "CAP_CHATMIX_STATUS"
EQUALIZER_PRESET = "CAP_EQUALIZER_PRESET"
# What Settings can show, in the order of the card. Others (voice prompts, rotate to mute, a custom equalizer curve,
# the mic mute LED) are left to the headset's own defaults for now.
SHOWN = (BATTERY, SIDETONE, CHATMIX, INACTIVE_TIME, EQUALIZER_PRESET, LIGHTS)

SIDETONE_MAX = 128           # headsetcontrol -s 0-128
INACTIVE_CHOICES = (0, 5, 15, 30, 60, 90)   # minutes, 0 = never (headsetcontrol -i 0-90)
PRESETS = (0, 1, 2, 3)       # headsetcontrol -p 0-3, 0 = the headset's default

# The command line flag per capability that can be set.
FLAGS = {SIDETONE: "-s", LIGHTS: "-l", INACTIVE_TIME: "-i", EQUALIZER_PRESET: "-p"}
# The key in headset.json per capability.
KEYS = {SIDETONE: "sidetone", LIGHTS: "lights", INACTIVE_TIME: "inactive_time", EQUALIZER_PRESET: "equalizer_preset"}

TIMEOUT = 8   # seconds; a wireless headset that is off makes HeadsetControl wait for its dongle

SAMPLE = {
    "name": "SteelSeries Arctis Nova 7", "vendor_id": "1038", "product_id": "2202",
    "caps": [SIDETONE, BATTERY, INACTIVE_TIME, CHATMIX, EQUALIZER_PRESET, LIGHTS],
    "battery": 80, "charging": False, "chatmix": 64,
}


def log(line: str) -> None:
    """Diagnostics to the journal (journalctl -t bugos-headset), never on screen. BUGOS_HEADSET_LOG: also a file."""
    extra = os.environ.get("BUGOS_HEADSET_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-headset", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001  logging must never break the caller
        pass


log_once = functools.cache(log)   # why the page is hidden: Settings asks every second (B332)


def program() -> str:
    fake = os.environ.get("BUGOS_HEADSETCONTROL", "")
    if fake and os.access(fake, os.X_OK):
        return fake
    return shutil.which("headsetcontrol") or ""


def rules_path() -> Path:
    return Path(os.environ.get("BUGOS_HEADSET_RULES", "/usr/lib/udev/rules.d/70-headsets.rules"))


def _sys() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


# ============================================================================================ which headsets ===

_RULE_IDS = re.compile(r'ATTRS\{idVendor\}=="([0-9a-fA-F]{4})".*?ATTRS\{idProduct\}=="([0-9a-fA-F]{4})"')


def supported_ids(path: Path | None = None) -> set[tuple[str, str]]:
    """(vendor, product) pairs, lower case without 0x, from HeadsetControl's udev rules ('headsetcontrol -u')."""
    try:
        text = (path or rules_path()).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    return {(v.lower(), p.lower()) for v, p in _RULE_IDS.findall(text)}


def usb_ids(root: Path | None = None) -> set[tuple[str, str]]:
    """The (vendor, product) of every USB device plugged in now (/sys/bus/usb/devices/*/idVendor)."""
    found = set()
    base = (root or _sys()) / "bus" / "usb" / "devices"
    try:
        entries = list(base.iterdir())
    except OSError:
        return found
    for d in entries:
        try:
            v = (d / "idVendor").read_text().strip().lower()
            p = (d / "idProduct").read_text().strip().lower()
        except OSError:
            continue
        found.add((v, p))
    return found


def present() -> bool:
    """A headset HeadsetControl supports is plugged in (its USB cable or its 2.4 GHz dongle). Quick: no program."""
    if bi.VOORBEELD:
        return True
    if not program():
        log_once("no headsetcontrol: the Headset page is hidden")
        return False
    return bool(supported_ids() & usb_ids())


# ================================================================================================ reading ===

@dataclass
class Headset:
    name: str
    vendor_id: str = ""             # '1038' (no 0x, lower case)
    product_id: str = ""
    caps: set[str] = field(default_factory=set)
    battery: int | None = None      # percent; None: no battery, or the headset is off
    charging: bool = False
    battery_off: bool = False       # it has a battery, but the headset is off or out of range
    chatmix: int | None = None      # 0 (game) .. 64 (middle) .. 128 (chat)

    @property
    def key(self) -> str:
        return f"{self.vendor_id}:{self.product_id}"

    def can(self, cap: str) -> bool:
        return cap in self.caps


def _bare(id_: str) -> str:
    return (id_ or "").lower().removeprefix("0x").zfill(4) if id_ else ""


def parse(text: str) -> list[Headset]:
    """The headsets in 'headsetcontrol -o json'. HeadsetControl prints strings unescaped: a name with a quote in it
    breaks the JSON, so that is read leniently (no name) instead of failing."""
    try:
        data = json.loads(text)
    except ValueError:
        try:
            data = json.loads(re.sub(r'("(?:device|vendor|product)": )"[^\n]*",', r'\1"",', text))
        except ValueError:
            return []
    out = []
    for d in data.get("devices") or []:
        if not isinstance(d, dict) or d.get("status") not in ("success", "partial"):
            continue
        name = (d.get("device") or "").strip() or f"{d.get('vendor', '')} {d.get('product', '')}".strip()
        h = Headset(name or "Headset", _bare(d.get("id_vendor", "")), _bare(d.get("id_product", "")),
                    {c for c in d.get("capabilities") or [] if isinstance(c, str)})
        bat = d.get("battery")
        errors = d.get("errors") or {}
        if isinstance(bat, dict):
            status = bat.get("status", "")
            try:
                level = int(bat.get("level", -1))
            except (TypeError, ValueError):
                level = -1
            if status in ("BATTERY_AVAILABLE", "BATTERY_CHARGING") and 0 <= level <= 100:
                h.battery = level
                h.charging = status == "BATTERY_CHARGING"
            elif status == "BATTERY_CHARGING":
                h.charging = True
            else:
                h.battery_off = True   # BATTERY_UNAVAILABLE: switched off or out of range of its dongle
        elif "battery" in errors:
            h.battery_off = True   # some headsets do not answer at all when they are off (B315)
        if isinstance(d.get("chatmix"), int):
            h.chatmix = max(0, min(128, d["chatmix"]))
        for source, message in errors.items():
            log(f"{h.name}: {source}: {message}")
        out.append(h)
    return out


def _run(args: list[str]) -> tuple[int, str]:
    prog = program()
    if not prog:
        return 127, ""
    try:
        p = subprocess.run([prog, *args], capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        log(f"headsetcontrol {' '.join(args)}: {e}")
        return 1, ""
    if p.returncode != 0 and p.stderr.strip():
        log(f"headsetcontrol {' '.join(args)}: exit {p.returncode}: {p.stderr.strip()[:300]}")
    return p.returncode, p.stdout


def read() -> Headset | None:
    """The first headset HeadsetControl finds (3.x controls one at a time), or None."""
    if bi.VOORBEELD:
        s = bi._VB.get("headset", SAMPLE)
        if not s:
            return None
        return Headset(s["name"], s["vendor_id"], s["product_id"], set(s["caps"]), s.get("battery"),
                       bool(s.get("charging")), s.get("battery") is None and BATTERY in s["caps"], s.get("chatmix"))
    _code, out = _run(["-o", "json"])
    found = parse(out) if out.strip() else []
    if not found:
        log("headsetcontrol found no headset")
        return None
    return found[0]


def apply(cap: str, value: int | bool, key: str) -> bool:
    """Set one thing on headset 'key' (vendor:product). True when HeadsetControl reported success; only then is the
    choice remembered, so the page shows what the headset really has."""
    flag = FLAGS.get(cap)
    if flag is None:
        raise ValueError(cap)
    v = int(value)
    if bi.VOORBEELD:
        bi._VB.setdefault("headset_set", []).append((cap, v))
        ok = not bi._VB.get("headset_fail")
    else:
        code, out = _run([flag, str(v), "-o", "json"])
        ok = code == 0 and _action_ok(out, cap)
        if not ok:
            log(f"setting {KEYS[cap]}={v} failed (exit {code})")
    if ok:
        remember(key, cap, v)
    return ok


def _action_ok(out: str, cap: str) -> bool:
    """The "actions" list of HeadsetControl's JSON: every action for this capability has status success. Older
    output without actions: the exit code alone counts."""
    try:
        data = json.loads(out)
    except ValueError:
        return True
    actions = data.get("actions")
    if not actions:
        return True
    names = {SIDETONE: "sidetone", LIGHTS: "lights", INACTIVE_TIME: "inactive time", EQUALIZER_PRESET: "equalizer preset"}
    mine = [a for a in actions if isinstance(a, dict) and a.get("capability") in (names[cap], cap)]
    return all(a.get("status") == "success" for a in mine) if mine else True


# ========================================================================================= your choices ===

def config_path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "headset.json"


def choices(key: str) -> dict:
    """What you chose for this headset ('1038:2202'): {'sidetone': 32, 'lights': 1, ...}; {} when nothing yet."""
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    got = data.get(key) if isinstance(data, dict) else None
    return got if isinstance(got, dict) else {}


def remember(key: str, cap: str, value: int) -> None:
    p = config_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data.setdefault(key, {})[KEYS[cap]] = int(value)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(p)
    except OSError as e:
        log(f"could not save {p}: {e}")


# ================================================================================================== texts ===

def sidetone_percent(level: int) -> int:
    return round(100 * max(0, min(SIDETONE_MAX, level)) / SIDETONE_MAX)


def sidetone_level(percent: int) -> int:
    return round(SIDETONE_MAX * max(0, min(100, percent)) / 100)


def chatmix_split(value: int) -> tuple[int, int]:
    """(game %, chat %) from the dial: 0 is all game, 128 all chat, 64 the middle."""
    chat = round(100 * max(0, min(128, value)) / 128)
    return 100 - chat, chat

