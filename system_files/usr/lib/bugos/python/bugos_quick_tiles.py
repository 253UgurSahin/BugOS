"""The buttons of the quick menu: which ones exist, which ones you pinned and in what order, and the small parsers
behind the newer buttons (airplane mode, keyboard layout, Project, hotspot, VPN). Qt-free; bugos-start-data uses it.

The choice is kept in ~/.config/bugos/snelmenu.json:

    {"tiles": ["wifi", "bluetooth", "niet_storen", ...], "verborgen": ["spel"]}

"tiles" is what you pinned, in your order (edit mode in the quick menu: unpin, Add, drag). "verborgen" is the list an
older BugOS wrote and read (the six standard buttons you hid); it is still written, so a rollback to an older image
keeps your choice. A file with only "verborgen" (from before this change) becomes the standard buttons minus those.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

# The standard buttons, in the order the menu shows them (Wi-Fi and Bluetooth are the two large tiles).
DEFAULT_TILES = ("wifi", "bluetooth", "niet_storen", "donker", "nachtlicht", "spel")
# The order the old "verborgen" list was written in (kept as it was, for the old reader and the tests).
LEGACY_ORDER = ("wifi", "bluetooth", "niet_storen", "nachtlicht", "donker", "spel")
# Buttons you can add in edit mode. Each one is only offered when the computer supports it.
EXTRA_TILES = ("airplane", "mic_mute", "power_mode", "energy_saver", "keep_awake", "snip", "hotspot", "keyboard",
               "project", "accessibility", "vpn")
ALL_TILES = DEFAULT_TILES + EXTRA_TILES

POWER_MODES = ("power-saver", "balanced", "performance")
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
    pinned = clean(pinned)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"tiles": pinned, "verborgen": hidden_defaults(pinned)}) + "\n", encoding="utf-8")
        tmp.replace(path)
        return True
    except OSError:
        return False


def pinned_from_hidden(current: list[str], hidden_csv: str) -> list[str]:
    """`--zet verborgen a,b` (the old way): the standard buttons minus those, keeping any added buttons."""
    hidden = set(hidden_csv.split(","))
    return [t for t in DEFAULT_TILES if t not in hidden] + [t for t in current if t not in DEFAULT_TILES]


# ------------------------------------------------------------------ airplane mode ----

def airplane_state(rfkill_dir: Path) -> bool | None:
    """On when every radio (Wi-Fi, Bluetooth, mobile) is switched off; None without any radio (rfkill)."""
    radios = []
    try:
        entries = sorted(rfkill_dir.iterdir())
    except OSError:
        return None
    for r in entries:
        try:
            kind = (r / "type").read_text().strip()
            soft = (r / "soft").read_text().strip() == "1"
            hard = (r / "hard").read_text().strip() == "1" if (r / "hard").exists() else False
        except OSError:
            continue
        if kind in ("wlan", "bluetooth", "wwan", "uwb", "nfc"):
            radios.append(soft or hard)
    return all(radios) if radios else None


# ------------------------------------------------------------------ keyboard layout ----

_LAYOUT = re.compile(r"\('((?:[^'\\]|\\.)*)', '((?:[^'\\]|\\.)*)', '((?:[^'\\]|\\.)*)'\)")


def parse_layouts(gdbus_out: str) -> list[dict]:
    """org.kde.KeyboardLayouts.getLayoutsList: "([('us', '', 'English (US)'), ('nl', '', 'Dutch')],)"."""
    return [{"short": m.group(1), "variant": m.group(2), "name": m.group(3) or m.group(1).upper()}
            for m in _LAYOUT.finditer(gdbus_out or "")]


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
                        "priority": int(o.get("priority") or 99), "mirror": o.get("replicationSource") or 0})
    # The main screen first (priority 1), like Settings > Display.
    return sorted(screens, key=lambda s: s["priority"])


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
    if mode == "pc":
        return [f"output.{m}.enable"] + [f"output.{s['name']}.disable" for s in others]
    if mode == "second":
        return [f"output.{s['name']}.enable" for s in others] + [f"output.{s['name']}.mirror.none" for s in others] \
            + [f"output.{m}.disable"]
    if mode == "duplicate":
        return [f"output.{m}.enable"] + [a for s in others for a in (f"output.{s['name']}.enable",
                                                                       f"output.{s['name']}.mirror.{m}")]
    # Extend: the other screens to the right of the main one, side by side, unless they already sit apart.
    args = [f"output.{m}.enable", f"output.{m}.mirror.none"]
    x = main["x"] + max(main["width"], 1)
    apart = len({(s["x"], s["y"]) for s in screens}) == len(screens)
    for s in others:
        args += [f"output.{s['name']}.enable", f"output.{s['name']}.mirror.none"]
        if not apart:
            args.append(f"output.{s['name']}.position.{x},{main['y']}")
            x += max(s["width"], 1)
    return args


# ------------------------------------------------------------------ NetworkManager ----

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
