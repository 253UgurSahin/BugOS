"""BugOS Settings: 'Often used' on Home, tiles to the pages that you open the most.

The last pages you opened are in ~/.config/bugos/settings-pages, only while Privacy > 'Remember the files you opened' is on;
otherwise that file is removed, and the tiles are the pages that most people look for."""

from __future__ import annotations

import contextlib
import json
import os
from collections import Counter
from pathlib import Path

import bugos_config as bi

DEFAULTS = ("bluetooth", "scherm", "geluid", "uiterlijk", "mijnapps", "printers", "taakbalk", "energie")
TILES = 6
KEEP = 60        # the last pages that count
STAYS_MS = 3000  # a page counts once you have been on it this long


def _file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "settings-pages"


def opened() -> list[str]:
    """The last pages you opened, the newest last."""
    try:
        found = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [k for k in found if isinstance(k, str)][-KEEP:] if isinstance(found, list) else []


def remember(page: str) -> None:
    if bi.VOORBEELD:
        return
    path = _file()
    with contextlib.suppress(OSError):
        if not bi.onthoud_recent():
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_name(path.name + ".new")
        new.write_text(json.dumps([*opened(), page][-KEEP:]), encoding="utf-8")
        new.replace(path)


def often(there: set[str]) -> list[str]:
    """The pages for the tiles: opened the most first (at the same number: the newest), then the defaults. there: the pages that
    this computer has."""
    if bi.VOORBEELD:
        pages = []
    else:
        pages = opened() if bi.onthoud_recent() else []
    count, last = Counter(pages), {p: i for i, p in enumerate(pages)}
    ranked = sorted((p for p in count if count[p] > 1), key=lambda p: (-count[p], -last[p]))
    return [p for p in dict.fromkeys([*ranked, *DEFAULTS]) if p in there][:TILES]
