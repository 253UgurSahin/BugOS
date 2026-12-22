"""The files you opened, as BugOS's own apps and Start remember them: Settings > Privacy and security > Remember the files
you opened, and Clear recent files. The Text editor keeps its list with its settings; the PDF reader and Videos keep where you
were in each file. Without Qt and without other BugOS modules, because Start's data script asks it every time."""

from __future__ import annotations

import os
from pathlib import Path


def remembers_recent() -> bool:
    """Is "Remember the files you opened" on (kdeglobals [RecentDocuments] UseRecent, which KDE's apps look at too)? Off:
    nobody writes a name down, and nobody shows one, also not from a list that was there before."""
    path = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kdeglobals"
    group = ""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return True
    for line in lines:
        line = line.strip()
        if line.startswith("["):
            group = line
        elif group == "[RecentDocuments]" and line.replace(" ", "").lower().startswith("userecent="):
            return line.split("=", 1)[1].strip().lower() != "false"
    return True


def with_own_changes(stored: dict, data: dict, changed: set[str]) -> dict:
    """What is in the file of an app now (`stored`), with only what this window changed on top of it. Settings can have
    emptied the file while the window was open: its copy (`data`) must not bring the names back."""
    if not remembers_recent():
        changed.clear()
        return {}
    return {k: v for k, v in stored.items() if k not in changed} | {k: data[k] for k in changed if k in data}
