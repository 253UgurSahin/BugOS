"""Session restore for the BugOS Text editor (bugos-teksteditor), like Notepad on Windows 11, without a window.

In plain words:
  - You can type without saving. Close the window and everything comes back the next time: every tab, also an
    "Untitled" one you never saved, and changes to a saved file that you did not save yet.
  - The text is kept in your own folder (~/.local/share/bugos/teksteditor/session), never in the real file: the
    real file only changes when you press Save.
  - Every write goes to a file next to it first and then replaces the old one in one go, so a crash or a power cut
    leaves either the old or the new version, never half of one.
  - A text that no tab in the list names (the list is damaged, or the power went between the two) comes back as an
    "Untitled" tab.

The layout on disk:
  session.json      the windows, their tabs in order, the active tab, where the cursor was, ...
  <id>.txt          the text of one tab (UTF-8), only for tabs that are not simply a file on disk
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path

VERSION = 1
SESSION_FILE = "session.json"
_ID = re.compile(r"[0-9a-f]{8,32}")
_DIGEST = re.compile(r"[0-9a-f]{32}")          # = bugos_teksteditor.digest
ENCODINGS = ("utf-8", "utf-8-bom", "utf-16-le", "utf-16-be", "windows-1252")   # = bugos_teksteditor.CODERINGEN
LINE_ENDINGS = ("\n", "\r\n", "\r")


def session_dir() -> Path:
    """~/.local/share/bugos/teksteditor/session (or under $XDG_DATA_HOME)."""
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return Path(base) / "bugos" / "teksteditor" / "session"


def new_tab_id() -> str:
    return secrets.token_hex(8)


def valid_id(tab_id: object) -> bool:
    """Only plain hex ids: a session.json that was tampered with can never point outside the session folder."""
    return isinstance(tab_id, str) and bool(_ID.fullmatch(tab_id))


def _make_dir(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(folder, 0o700)   # only for you: unsaved notes can be private
    except OSError:
        pass


def write_atomic(path: Path, data: bytes) -> None:
    """Write next to the file first, flush it to the disk, then replace the old file in one go."""
    _make_dir(path.parent)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def buffer_path(folder: Path, tab_id: str) -> Path:
    if not valid_id(tab_id):
        raise ValueError(tab_id)
    return folder / f"{tab_id}.txt"


def write_buffer(folder: Path, tab_id: str, text: str) -> None:
    # surrogatepass: a lone surrogate (pasted from somewhere odd) must not make the whole session fail
    write_atomic(buffer_path(folder, tab_id), text.encode("utf-8", "surrogatepass"))


def read_buffer(folder: Path, tab_id: str) -> str | None:
    try:
        data = buffer_path(folder, tab_id).read_bytes()
    except (OSError, ValueError):
        return None
    try:
        return data.decode("utf-8", "surrogatepass")
    except UnicodeDecodeError:
        return data.decode("utf-8", "replace")      # damaged on the disk: what is left of it still comes back


def _int(value: object, default: int = 0) -> int:
    return value if type(value) is int and value >= 0 else default


def clean_tab(raw: object) -> dict | None:
    """One tab from session.json, checked: wrong types get a safe default, a broken entry is skipped."""
    if not isinstance(raw, dict) or not valid_id(raw.get("id")):
        return None
    path = raw.get("path")
    path = path if isinstance(path, str) and path.startswith("/") else None
    stamp = raw.get("stamp")
    if not (isinstance(stamp, list) and len(stamp) == 2 and all(type(x) is int for x in stamp)):
        stamp = None
    tab = {
        "id": raw["id"],
        "path": path,
        "encoding": raw.get("encoding") if raw.get("encoding") in ENCODINGS else "utf-8",
        "eol": raw.get("eol") if raw.get("eol") in LINE_ENDINGS else "\n",
        "modified": raw.get("modified") is True,
        "buffer": raw.get("buffer") is True,
        "cursor": _int(raw.get("cursor")),
        "anchor": _int(raw.get("anchor"), _int(raw.get("cursor"))),
        "scroll": _int(raw.get("scroll")),
        "hscroll": _int(raw.get("hscroll")),
        "stamp": stamp,
        "digest": raw["digest"] if isinstance(raw.get("digest"), str) and _DIGEST.fullmatch(raw["digest"]) else None,
        "language": raw.get("language") if isinstance(raw.get("language"), str) else None,
        "indent": raw.get("indent") if raw.get("indent") in ("  ", "    ", "        ", "\t") else None,
    }
    if path is None and not tab["buffer"]:
        tab["modified"] = False      # an empty Untitled tab: nothing to keep but the tab itself
    return tab


def clean_window(raw: object) -> dict | None:
    if not isinstance(raw, dict):
        return None
    raw_tabs = raw.get("tabs") if isinstance(raw.get("tabs"), list) else []
    tabs = [tab for tab in map(clean_tab, raw_tabs) if tab is not None]
    size = raw.get("size")
    if not (isinstance(size, list) and len(size) == 2 and all(type(x) is int and 200 <= x <= 20000 for x in size)):
        size = None
    active = _int(raw.get("active"))
    return {"tabs": tabs, "active": min(active, max(0, len(tabs) - 1)), "size": size,
            "maximized": raw.get("maximized") is True}


def _read_list(folder: Path) -> list[dict]:
    try:
        windows = json.loads((folder / SESSION_FILE).read_text(encoding="utf-8"))["windows"]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as e:
        print(f"bugos-teksteditor: {SESSION_FILE} could not be read: {type(e).__name__}: {e}", file=sys.stderr)
        return []
    return [w for w in map(clean_window, windows if isinstance(windows, list) else []) if w is not None]


def read_session(folder: Path | None = None) -> list[dict]:
    """The windows of the last session (each with its tabs); [] when there is nothing to bring back. Texts that no tab
    names come after the tabs of the first window: write_session would remove them."""
    folder = folder or session_dir()
    windows = _read_list(folder)
    tabs = [tab for w in windows for tab in w["tabs"]]
    loose = [clean_tab({"id": tab_id, "buffer": True, "modified": True})
             for tab_id in _loose_texts(folder, {tab["id"] for tab in tabs}, {tab["id"] for tab in tabs if tab["buffer"]})]
    if loose and not windows:
        return [clean_window({"tabs": loose, "active": len(loose) - 1})]
    if loose:
        windows[0]["tabs"] += loose
    return windows


def _loose_texts(folder: Path, known: set[str], used: set[str]) -> list[str]:
    """The ids of the texts that no tab names, the oldest first. One with the id of a tab without changes gets its own."""
    found = []
    for path in folder.glob("*.txt"):
        tab_id = path.stem
        try:
            if not valid_id(tab_id) or tab_id in used or not (info := path.stat()).st_size:
                continue
            if tab_id in known:
                tab_id = new_tab_id()
                path.rename(buffer_path(folder, tab_id))
        except OSError:
            continue
        found.append((info.st_mtime_ns, tab_id))
    return [tab_id for _time, tab_id in sorted(found)]


def write_session(folder: Path | None, windows: list[dict]) -> None:
    """Write session.json (atomically), then remove the text files that no tab uses any more.

    Write the tab texts (write_buffer) before this: then session.json never points at a text that is not there."""
    folder = folder or session_dir()
    # (ASCII with escapes: a file name with a byte that is not UTF-8 is half a character here, and only fits that way)
    data = json.dumps({"version": VERSION, "windows": windows}, indent=1)
    write_atomic(folder / SESSION_FILE, data.encode("utf-8"))
    used = {tab["id"] for w in windows for tab in w.get("tabs", []) if tab.get("buffer")}
    remove_unused(folder, used)


def remove_unused(folder: Path, used: set[str]) -> None:
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        stem, dot, ext = name.partition(".")
        if ext == "txt" and valid_id(stem) and stem not in used:
            try:
                os.unlink(folder / name)
            except OSError:
                pass


def clear_session(folder: Path | None = None) -> None:
    """Forget the session (the setting 'Start a new session'). The texts first: one without a list comes back."""
    folder = folder or session_dir()
    remove_unused(folder, set())
    try:
        os.unlink(folder / SESSION_FILE)
    except OSError:
        pass
