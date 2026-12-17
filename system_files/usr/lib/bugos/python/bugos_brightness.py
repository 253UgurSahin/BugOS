"""Screen brightness for the quick menu (bugos-start-data) and Settings > Display: one backend for both.

PowerDevil (Plasma 6.2 and later) owns screen brightness. Its D-Bus API org.kde.ScreenBrightness on the session bus
lists every display whose brightness can change: a laptop panel (backlight) and an external monitor over DDC/CI
(through libddcutil) alike, and on KWin 6.3 and later also a screen KWin dims itself (HDR). When that service is
there, BugOS reads and sets brightness only through it: PowerDevil then stays the single owner (it remembers the
level, dims when idle and restores it), so the quick menu, Settings and the brightness keys never fight over it.
Without it (an older session, a test), the laptop backlight through logind, as before (the callers keep that part).

Like Windows 11, one slider: the built-in screen when there is one, else the first display PowerDevil lists. A
monitor that does not answer DDC/CI is simply not in the list, and then there is no slider (unsupported = hidden).

Every call goes through 'run', a function that runs a command and returns its standard output as text (bugos-start-data
and bugos_config each have their own), so tests can stand in for busctl.
"""

from __future__ import annotations

import json
import re
from typing import Callable

SERVICE = "org.kde.ScreenBrightness"
PATH = "/org/kde/ScreenBrightness"
DISPLAY_INTERFACE = SERVICE + ".Display"
# SetBrightness flags (PowerDevil): no on-screen indicator, the slider itself shows the level.
SUPPRESS_INDICATOR = 1
# A display's D-Bus name ("display0"): it becomes part of an object path, so nothing else.
_DISPLAY_NAME = re.compile(r"^[A-Za-z0-9_]+$")

Run = Callable[..., str]


def _busctl(run: Run, *args: str) -> list:
    """busctl --user --json=short <args>: one JSON value per line of its answer."""
    out = []
    for line in (run("busctl", "--user", "--json=short", "--timeout=2", *args) or "").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _unwrap(value):
    """busctl writes every value as {"type": ..., "data": ...}, also inside a dict of variants (a{sv})."""
    if isinstance(value, dict) and set(value) == {"type", "data"}:
        return _unwrap(value["data"])
    if isinstance(value, dict):
        return {k: _unwrap(v) for k, v in value.items()}
    return value


def displays(run: Run) -> list[dict]:
    """The displays PowerDevil can change: [{"id": "display0", "name": "LG OLED", "internal": False,
    "brightness": 70, "max": 100}], in PowerDevil's order. Empty without the service."""
    answer = _busctl(run, "get-property", SERVICE, PATH, SERVICE, "DisplaysDBusNames")
    names = _unwrap(answer[0]) if answer else []
    out = []
    for name in names if isinstance(names, list) else []:
        if not isinstance(name, str) or not _DISPLAY_NAME.match(name):
            continue
        answer = _busctl(run, "call", SERVICE, f"{PATH}/{name}", "org.freedesktop.DBus.Properties", "GetAll", "s",
                         DISPLAY_INTERFACE)
        try:
            props = _unwrap(answer[0]["data"][0])
            maximum = int(props.get("MaxBrightness", 0))
            level = int(props.get("Brightness", 0))
        except (IndexError, KeyError, TypeError, ValueError, AttributeError):
            continue
        if maximum <= 0:
            continue
        out.append({"id": name, "name": str(props.get("Label", "")), "internal": props.get("IsInternal") is True,
                    "brightness": max(0, min(level, maximum)), "max": maximum})
    return out


def main_display(run: Run) -> dict | None:
    """The display the one slider controls (Windows 11): the built-in screen, else the first one; None: no slider."""
    found = displays(run)
    return next((d for d in found if d["internal"]), found[0] if found else None)


def percent(display: dict) -> int:
    return round(display["brightness"] / max(display["max"], 1) * 100)


def set_percent(run: Run, display: dict, value: int, minimum: int = 5) -> bool:
    """Set the display to 'value' percent (at least 'minimum', so a screen never goes dark by accident)."""
    if not _DISPLAY_NAME.match(str(display.get("id", ""))):
        return False
    value = max(minimum, min(int(value), 100))
    level = max(1, round(display["max"] * value / 100))
    run("busctl", "--user", "--timeout=2", "call", SERVICE, f"{PATH}/{display['id']}", DISPLAY_INTERFACE,
        "SetBrightness", "iu", str(level), str(SUPPRESS_INDICATOR))
    return True
