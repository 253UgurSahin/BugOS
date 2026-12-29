"""The files you opened, as BugOS's own apps and Start remember them: Settings > Privacy and security > Remember the files
you opened, and Clear recent files. The Text editor keeps its list with its settings; the PDF reader and Videos keep where you
were in each file. Without Qt and without other BugOS modules, because Start's data script asks it every time."""

from __future__ import annotations

import fcntl
import mimetypes
import os
import threading
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote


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


NAMESPACES = {"bookmark": "http://www.freedesktop.org/standards/desktop-bookmarks",
              "mime": "http://www.freedesktop.org/standards/shared-mime-info"}
MOST = 500   # files in the list


def recent_list() -> Path:
    """The list of recent files that every app uses (GTK, KDE and LibreOffice write in it)."""
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "recently-used.xbel"


def remember_file(path: str | Path, app: str) -> None:
    """You opened this file in this app of BugOS (its desktop id without '.desktop'): Start and the app's button on the taskbar
    show it. Not in the way of the window: in a thread."""
    path = os.path.abspath(path)
    if remembers_recent():
        threading.Thread(target=write_recent, args=(path, app), daemon=True).start()


def write_recent(path: str, app: str) -> bool:
    from bugos_base import in_place_of, to_journal
    xbel = recent_list()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    tag = f"{{{NAMESPACES['bookmark']}}}"
    try:
        xbel.parent.mkdir(parents=True, exist_ok=True)
        with open(xbel.with_name(".recently-used.lock"), "w", encoding="ascii") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)   # (two apps of BugOS at once)
            for prefix, uri in NAMESPACES.items():
                ET.register_namespace(prefix, uri)
            root = ET.parse(xbel).getroot() if xbel.exists() and xbel.stat().st_size else ET.Element("xbel", version="1.0")
            href = "file://" + quote(os.fsencode(path))
            mark = next((b for b in root.iter("bookmark") if b.get("href") == href), None)
            if mark is None:
                mark = ET.SubElement(root, "bookmark", href=href, added=now)
                meta = ET.SubElement(ET.SubElement(mark, "info"), "metadata", owner="http://freedesktop.org")
                ET.SubElement(meta, f"{{{NAMESPACES['mime']}}}mime-type", type=mimetypes.guess_type(path)[0] or "application/octet-stream")
            mark.set("modified", now)
            mark.set("visited", now)
            meta = mark.find("info/metadata")
            if meta is None:
                return False
            apps = meta.find(tag + "applications")
            if apps is None:
                apps = ET.SubElement(meta, tag + "applications")
            mine = next((a for a in apps if a.get("name") == app), None)
            if mine is None:
                mine = ET.SubElement(apps, tag + "application", name=app, exec=f"'{app} %u'", count="0")
            mine.set("modified", now)
            mine.set("count", str(int(mine.get("count") if (mine.get("count") or "").isdigit() else 0) + 1))
            marks = sorted(root.findall("bookmark"), key=lambda b: b.get("modified") or "")
            for old in marks[:max(0, len(marks) - MOST)]:
                root.remove(old)
            with in_place_of(xbel) as new:
                ET.ElementTree(root).write(new, encoding="UTF-8", xml_declaration=True)
                os.chmod(new, 0o600)
        return True
    except (OSError, ET.ParseError, ValueError) as e:
        to_journal(f"recent files: {type(e).__name__}: {e}")
        return False
