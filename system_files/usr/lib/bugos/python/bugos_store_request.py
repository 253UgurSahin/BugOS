"""Installs that another BugOS program asked the Store for, and how they are going.

Why: some BugOS programs need an app from Flathub because of a choice you made, for example Steam after "I'm going to
play games" in BugOS Welcome. They never install it themselves. They ask the Store (`bugos-store --install <id>`), so
it goes through the Store's one install queue: the same progress, Cancel and Try again as when you click Install, and
never two flatpak installs at once.

The Store writes the state of such a request to a small file, one per app, so the program that asked can follow it:
'queued', 'running', 'done', 'failed' or 'cancelled' (the states of the Store's QueueItem). The files live in the
session's runtime folder ($XDG_RUNTIME_DIR, gone after signing out): a state from an earlier session means nothing.

No Qt here: the program that follows a request may run without a window.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

# A valid Flathub id (org.example.App), as APP_ID in bugos_apps.py: never a path or anything else in a file name.
APP_ID = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+){2,}$")
STATES = ("queued", "running", "done", "failed", "cancelled")


def folder() -> Path:
    """Where the request states live: the session's runtime folder, or the cache folder without one."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if runtime and os.path.isdir(runtime):
        return Path(runtime) / "bugos" / "store-requests"
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "bugos" / "store-requests"


def _path(app_id: str) -> Path | None:
    return folder() / app_id if APP_ID.match(app_id or "") else None


def write_state(app_id: str, state: str) -> bool:
    """Write the state of a request (atomically: a reader never sees half a word). False when it could not."""
    pad = _path(app_id)
    if pad is None or state not in STATES:
        return False
    try:
        pad.parent.mkdir(parents=True, exist_ok=True)
        tijdelijk = pad.with_name(f".{pad.name}.{os.getpid()}")
        tijdelijk.write_text(state + "\n", encoding="utf-8")
        os.replace(tijdelijk, pad)
        return True
    except OSError:
        return False


def read_state(app_id: str) -> str:
    """The state of a request, or '' when there is none (or it cannot be read)."""
    pad = _path(app_id)
    if pad is None:
        return ""
    try:
        state = pad.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return state if state in STATES else ""


def clear_state(app_id: str) -> None:
    """Forget a request (before asking again, so an old 'failed' is not read as the answer to the new one)."""
    pad = _path(app_id)
    if pad is None:
        return
    try:
        pad.unlink()
    except OSError:
        pass
