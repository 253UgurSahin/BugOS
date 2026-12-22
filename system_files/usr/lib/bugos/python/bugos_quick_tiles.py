"""The buttons of the quick menu: which ones exist, which ones you pinned and in what order, and the small parsers
behind the newer buttons (airplane mode, keyboard layout, Project, hotspot, VPN; the power mode comes from
bugos_power). Qt-free; bugos-start-data uses it.

The choice is kept in ~/.config/bugos/snelmenu.json:

    {"tiles": ["wifi", "bluetooth", "niet_storen", ...], "verborgen": ["spel"]}

"tiles" is what you pinned, in your order (edit mode in the quick menu: unpin, Add, drag). "verborgen" is the list an
older BugOS wrote and read (the six standard buttons you hid); it is still written, so a rollback to an older image
keeps your choice. A file with only "verborgen" (from before this change) becomes the standard buttons minus those.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import tempfile
from pathlib import Path

import bugos_screen_order

# The standard buttons, in the order the menu shows them (Wi-Fi and Bluetooth are the two large tiles).
DEFAULT_TILES = ("wifi", "bluetooth", "niet_storen", "donker", "nachtlicht", "spel")
# The order the old "verborgen" list was written in (kept as it was, for the old reader and the tests).
LEGACY_ORDER = ("wifi", "bluetooth", "niet_storen", "nachtlicht", "donker", "spel")
# Buttons you can add in edit mode. Each one is only offered when the computer supports it.
EXTRA_TILES = ("airplane", "mic_mute", "power_mode", "energy_saver", "keep_awake", "snip", "hotspot", "keyboard",
               "project", "accessibility", "vpn")
ALL_TILES = DEFAULT_TILES + EXTRA_TILES

# Power mode and Energy saver: the same backend and the same modes as Settings > Power (bugos_power).
from bugos_power import POWER_MODES, power_mode, set_power_mode  # noqa: E402,F401
# Keep awake: the user service that holds the computer awake while it is on (bugos-start-data starts and stops it).
KEEP_AWAKE_UNIT = "bugos-keep-awake"
PROJECT_MODES = ("pc", "duplicate", "extend", "second")
ACCESSIBILITY = ("magnifier", "large_text", "large_pointer", "sticky_keys", "screen_reader")


# ------------------------------------------------------------------ pinned buttons ----

def clean(names) -> list[str]:
    """Only known buttons, each once, in the order given."""
    out: list[str] = []
    for n in names if isinstance(names, (list, tuple)) else []:
        if isinstance(n, str) and n in ALL_TILES and n not in out:
            out.append(n)
    return out


def read_pinned(path: Path) -> list[str]:
    """The buttons you pinned, in your order. No file (or a broken one): the standard buttons."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return list(DEFAULT_TILES)
    if not isinstance(data, dict):
        return list(DEFAULT_TILES)
    if isinstance(data.get("tiles"), list):
        return clean(data["tiles"])
    hidden = data.get("verborgen") if isinstance(data.get("verborgen"), list) else []
    return [t for t in DEFAULT_TILES if t not in hidden]


def hidden_defaults(pinned: list[str]) -> list[str]:
    """The standard buttons that are not pinned, in the old fixed order (the "verborgen" of the status)."""
    return [t for t in LEGACY_ORDER if t not in pinned]


def write_pinned(path: Path, pinned: list[str]) -> bool:
    """Save the pinned buttons. Edit mode sends a burst of saves (each Ctrl+arrow step or drop is its own
    bugos-start-data process), so each writes its own temporary file and replaces the file in one step, under a lock:
    the file is always whole, and the last save wins."""
    pinned = clean(pinned)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with _locked(path):
            _replace(path, json.dumps({"tiles": pinned, "verborgen": hidden_defaults(pinned)}) + "\n")
        return True
    except OSError:
        return False


def update_pinned(path: Path, change) -> bool:
    """Read, change and save the pinned buttons under the same lock (the old `--zet verborgen`)."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with _locked(path):
            pinned = clean(change(read_pinned(path)))
            _replace(path, json.dumps({"tiles": pinned, "verborgen": hidden_defaults(pinned)}) + "\n")
        return True
    except OSError:
        return False


class _locked:
    """An exclusive lock next to the file (.<name>.lock), for one read-and-write at a time."""

    def __init__(self, path: Path):
        self.lock = path.parent / f".{path.name}.lock"

    def __enter__(self):
        self.fd = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, *_exc):
        os.close(self.fd)   # closing releases the lock


def _replace(path: Path, text: str) -> None:
    """Write to a temporary file of our own in the same folder, flush it to disk, then rename it over the file."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def pinned_from_hidden(current: list[str], hidden_csv: str) -> list[str]:
    """`--zet verborgen a,b` (the old way): the standard buttons minus those, keeping any added buttons."""
    hidden = set(hidden_csv.split(","))
    return [t for t in DEFAULT_TILES if t not in hidden] + [t for t in current if t not in DEFAULT_TILES]


# ------------------------------------------------------------------ airplane mode ----

RADIO_TYPES = ("wlan", "bluetooth", "wwan", "uwb", "nfc")


def radios(rfkill_dir: Path) -> list[dict]:
    """The radios the kernel's rfkill knows (/sys/class/rfkill): type, name, and whether they are switched off in
    software (soft) or by a hardware switch (hard)."""
    out = []
    try:
        entries = sorted(rfkill_dir.iterdir())
    except OSError:
        return out
    for r in entries:
        try:
            kind = (r / "type").read_text().strip()
            soft = (r / "soft").read_text().strip() == "1"
            hard = (r / "hard").read_text().strip() == "1" if (r / "hard").exists() else False
            name = (r / "name").read_text().strip() if (r / "name").exists() else r.name
        except OSError:
            continue
        if kind in RADIO_TYPES:
            out.append({"type": kind, "name": name, "soft": soft, "hard": hard})
    return out


def airplane_state(rfkill_dir: Path) -> bool | None:
    """On when every radio (Wi-Fi, Bluetooth, mobile) is switched off; None without any radio (rfkill)."""
    found = radios(rfkill_dir)
    return all(r["soft"] or r["hard"] for r in found) if found else None


def radio_types_on(found: list[dict]) -> list[str]:
    """The kinds of radio that are on now (switched on in software and by hardware), to give back after airplane
    mode."""
    return [k for k in RADIO_TYPES if any(r["type"] == k and not r["soft"] and not r["hard"] for r in found)]


def radio_types_to_restore(saved) -> list[str] | None:
    """What to switch on again when airplane mode goes off: the kinds that were on before it (saved), or None when
    nothing was saved (airplane mode came on elsewhere) or nothing was on: then every radio, like Windows."""
    if not isinstance(saved, list):
        return None
    kinds = [k for k in RADIO_TYPES if k in saved]
    return kinds or None


# ------------------------------------------------------------------ keyboard layout ----

# One string of GVariant text: GLib prints it in single quotes, or in double quotes when it contains a single quote
# ("Tamil (TamilNet '99)", "N'Ko (AZERTY)").
_STR = r"'((?:[^'\\]|\\.)*)'" + "|" + r'"((?:[^"\\]|\\.)*)"'
_LAYOUT = re.compile(rf"\(\s*(?:{_STR})\s*,\s*(?:{_STR})\s*,\s*(?:{_STR})\s*\)")


def _unescape(single: str | None, double: str | None) -> str:
    return re.sub(r"\\(.)", r"\1", single if single is not None else double or "")


def parse_layouts(gdbus_out: str) -> list[dict]:
    """org.kde.KeyboardLayouts.getLayoutsList, as gdbus prints it:
    "([('us', '', 'English (US)'), ('gn', '', "N'Ko (AZERTY)"), ('nl', '', 'Dutch')],)".

    Each entry is KWin's (shortName, displayName, longName). "index" is its place in KWin's list (what setLayout
    takes); "label" is what the button shows: the display name you gave it, or the short code (US, NL), like the
    taskbar next to the clock. "name" is the full name for the list."""
    out = []
    for i, m in enumerate(_LAYOUT.finditer(gdbus_out or "")):
        short, display, name = (_unescape(m.group(k), m.group(k + 1)) for k in (1, 3, 5))
        out.append({"index": i, "short": short, "display": display, "name": name or short.upper(),
                    "label": display or short.upper()})
    return out


def parse_uint(gdbus_out: str) -> int | None:
    """"(uint32 1,)" -> 1."""
    m = re.search(r"\((?:uint32\s+)?(\d+),?\)", gdbus_out or "")
    return int(m.group(1)) if m else None


# ------------------------------------------------------------------ Project (screens) ----

def connected_outputs(kscreen_json: str) -> list[dict]:
    """The connected screens from `kscreen-doctor -j`: name, enabled, position, logical size, priority, mirror."""
    try:
        data = json.loads(kscreen_json or "{}")
    except ValueError:
        return []
    outs = data.get("outputs") if isinstance(data, dict) else None
    screens = []
    for o in outs if isinstance(outs, list) else []:
        if not isinstance(o, dict) or not o.get("connected") or not o.get("name"):
            continue
        size = o.get("size") if isinstance(o.get("size"), dict) else {}
        scale = o.get("scale") or 1
        try:
            width = round(int(size.get("width", 0)) / float(scale))
        except (TypeError, ValueError, ZeroDivisionError):
            width = 0
        if o.get("rotation") in (2, 8):   # KScreen: Left = 2, Right = 8 (the screen stands upright)
            try:
                width = round(int(size.get("height", 0)) / float(scale))
            except (TypeError, ValueError, ZeroDivisionError):
                pass
        pos = o.get("pos") if isinstance(o.get("pos"), dict) else {}
        screens.append({"id": o.get("id"), "name": str(o["name"]), "enabled": bool(o.get("enabled")),
                        "x": int(pos.get("x", 0) or 0), "y": int(pos.get("y", 0) or 0), "width": width,
                        "priority": bugos_screen_order.number(o), "mirror": o.get("replicationSource") or 0})
    # The main screen first, like Settings > Display; it is also the PC screen while it is off ("Second screen only").
    return sorted(screens, key=lambda s: bugos_screen_order.with_all_on(s["priority"], s["enabled"]))


def project_mode(screens: list[dict]) -> str | None:
    """pc / duplicate / extend / second, or None with fewer than two screens."""
    if len(screens) < 2:
        return None
    main, others = screens[0], screens[1:]
    on = [s for s in screens if s["enabled"]]
    if main["enabled"] and not any(s["enabled"] for s in others):
        return "pc"
    if not main["enabled"] and on:
        return "second"
    if all(s["mirror"] for s in others if s["enabled"]) or len({(s["x"], s["y"]) for s in on}) == 1:
        return "duplicate"
    return "extend"


def project_args(screens: list[dict], mode: str) -> list[str]:
    """The kscreen-doctor arguments for a Win+P choice (one call, so it is applied at once)."""
    if len(screens) < 2 or mode not in PROJECT_MODES:
        return []
    main, others = screens[0], screens[1:]
    m = main["name"]
    names = [s["name"] for s in screens]     # in this order: the main screen stays the main screen
    if mode == "pc":
        return [f"output.{m}.enable"] + [f"output.{s['name']}.disable" for s in others] \
            + bugos_screen_order.steps(names, {m})
    if mode == "second":
        return [f"output.{s['name']}.enable" for s in others] + [f"output.{s['name']}.mirror.none" for s in others] \
            + [f"output.{m}.disable"] + bugos_screen_order.steps(names, set(names) - {m})
    if mode == "duplicate":
        return [f"output.{m}.enable"] + [a for s in others for a in (f"output.{s['name']}.enable",
                                                                       f"output.{s['name']}.mirror.{m}")] \
            + bugos_screen_order.steps(names, names)
    # Extend: the other screens to the right of the main one, side by side, unless they already sit apart.
    args = [f"output.{m}.enable", f"output.{m}.mirror.none"]
    x = main["x"] + max(main["width"], 1)
    apart = len({(s["x"], s["y"]) for s in screens}) == len(screens)
    for s in others:
        args += [f"output.{s['name']}.enable", f"output.{s['name']}.mirror.none"]
        if not apart:
            args.append(f"output.{s['name']}.position.{x},{main['y']}")
            x += max(s["width"], 1)
    return args + bugos_screen_order.steps(names, names)


# ------------------------------------------------------------------ NetworkManager ----

def parse_devices(nmcli_out: str) -> list[dict]:
    """`nmcli -t -f DEVICE,TYPE,STATE device` -> [{device, type, state}]."""
    out = []
    for line in (nmcli_out or "").splitlines():
        parts = re.split(r"(?<!\\):", line.strip())
        if len(parts) >= 3 and parts[0]:
            out.append({"device": parts[0].replace("\\:", ":"), "type": parts[1], "state": parts[2]})
    return out


def parse_connections(nmcli_out: str) -> list[dict]:
    """`nmcli -t -f NAME,UUID,TYPE,ACTIVE connection show` (escaped ':' in names) -> list of dicts."""
    out = []
    for line in (nmcli_out or "").splitlines():
        parts = re.split(r"(?<!\\):", line.strip())
        if len(parts) < 4:
            continue
        name = parts[0].replace("\\:", ":").replace("\\\\", "\\")
        out.append({"name": name, "uuid": parts[1], "type": parts[2], "active": parts[3] == "yes"})
    return out


def vpn_connections(connections: list[dict]) -> list[dict]:
    return [{"id": c["uuid"], "name": c["name"], "active": c["active"]} for c in connections
            if c["type"] in ("vpn", "wireguard") and c["uuid"]]
