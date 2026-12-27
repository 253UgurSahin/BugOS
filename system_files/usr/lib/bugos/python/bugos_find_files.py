"""Search in Start: your files and folders.

Looks through your home folder by name while you type, the places where you keep things first (Desktop, Downloads, Documents, ...).
There is no index that has to be kept up to date and reads your files all day: names are quick to read, and it stops after TIME.
A word is in the name or says what kind of file it is ('zip', 'photo', 'budget excel': bugos_file_kinds). The best names come
first, then the newest; for only a kind, simply the newest.

Not looked in: hidden folders, folders full of parts of programs (node_modules, ...), and drives that can be silent (a network
drive that is off): Start never waits for one of those.

No Qt: bugos-start-data --find runs this.
"""

from __future__ import annotations

import os
import re
import time
from collections import deque
from pathlib import Path
from typing import NamedTuple

from bugos_base import is_damaged, t, visible_name, zoeksleutel
from bugos_file_kinds import KIND_OF, KINDS, extension, found_by, icon_name, type_name
from bugos_files_silent import drive_of, places

TIME = 1.2         # seconds to look
SHOWN = 8          # how many Start shows
LOOKED_AT = 400    # of how many that fit the date is asked
PARTS_OF_PROGRAMS = frozenset({"node_modules", "__pycache__", "venv", "site-packages", "vendor", "target", "build", "dist"})
PLACES = (("DESKTOP", "Desktop"), ("DOWNLOAD", "Downloads"), ("DOCUMENTS", "Documents"), ("PICTURES", "Pictures"),
          ("MUSIC", "Music"), ("VIDEOS", "Videos"))
DAY = 86400


class Found(NamedTuple):
    path: str
    name: str
    folder: bool
    place: int    # how well the name fits: 0 is best
    depth: int


def _key(name: str) -> str:
    return name.lower() if name.isascii() else zoeksleutel(name)


def own_places(home: Path) -> list[str]:
    """Desktop, Downloads, ...: where user-dirs.dirs says that they are, also on another drive."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    try:
        lines = dict(re.findall(r'^XDG_(\w+)_DIR="(.*)"', (config / "user-dirs.dirs").read_text(encoding="utf-8"), re.M))
    except (OSError, ValueError):
        lines = {}
    found = [lines.get(key, "").replace("$HOME", str(home)) or str(home / name) for key, name in PLACES]
    return [p for p in dict.fromkeys(found) if os.path.normpath(p) != str(home)]


def how_well(typed: str, words: list[str], key: str, folder: bool) -> int | None:
    """0: the name starts with what you typed, 1: words of the name do, 2: it is somewhere in the name, 3: only the kind fits. None: no."""
    ext = "" if folder else extension(key)
    if not found_by(words, key, ext):
        return None
    stem = key[:-len(ext) - 1] if ext else key
    if stem.startswith(typed) or key == typed:
        return 0
    parts = re.split(r"[\W_]+", stem)
    if all(any(part.startswith(word) for part in parts) for word in words):
        return 1
    return 2 if all(word in stem for word in words) else 3


def one_mistake(word: str) -> str:
    """A pattern for a word with one letter wrong, missing, too many or swapped ('factur' finds 'factuur'), at the start of a word of the
    name. Short words must be right. The same rule as oneMistake() in StartMenu.qml."""
    e = re.escape
    forms = [e(word)]
    for i in range(1, len(word) if len(word) > 3 else 0):
        forms += [e(word[:i]) + ".?" + e(word[i + 1:]), e(word[:i]) + "." + e(word[i:])]
        if i + 1 < len(word):
            forms.append(e(word[:i] + word[i + 1] + word[i] + word[i + 2:]))
    return r"(?:^|[\W_])(?:" + "|".join(forms) + ")"


def look(text: str, home: Path, seconds: float = TIME) -> list[Found]:
    """Everything that fits, the folders of your own places first, and higher folders before deeper ones."""
    typed = _key(text.strip())
    words = typed.split()
    if len(typed) < 2:
        return []
    until, near = time.monotonic() + seconds, places()
    home = Path(os.path.realpath(home))
    roots = [os.path.realpath(p) for p in own_places(home) if not drive_of(p)] + [str(home)]
    todo, seen, found, nearly = deque((p, 0) for p in dict.fromkeys(roots)), set(roots), [], []
    # Kept apart, for when nothing has the name: a typing mistake.
    mistakes = [re.compile(one_mistake(word)) for word in words] if any(len(word) > 3 for word in words) else []
    while todo and time.monotonic() < until:
        folder, depth = todo.popleft()
        try:
            entries = os.scandir(folder)
        except OSError:
            continue
        with entries:
            try:
                for entry in entries:
                    name = entry.name
                    if name.startswith(".") or is_damaged(name):
                        continue
                    try:
                        is_folder = entry.is_dir(follow_symlinks=False)
                    except OSError:
                        continue
                    if is_folder and entry.path not in seen and entry.path not in near and name not in PARTS_OF_PROGRAMS:
                        seen.add(entry.path)
                        todo.append((entry.path, depth + 1))
                    key = _key(name)
                    place = how_well(typed, words, key, is_folder)
                    if place is not None:
                        found.append(Found(entry.path, name, is_folder, place, depth))
                    elif mistakes and not found and all(m.search(key) for m in mistakes):
                        nearly.append(Found(entry.path, name, is_folder, 2, depth))
            except OSError:
                continue   # (the folder went away while it was read)
    return found or nearly


def kind_words() -> list[str]:
    """The words that ask for a type of file ('zip', 'pdf', 'archive'): Start then shows files before an app that only has to do with it."""
    return sorted({ext for ext in KIND_OF if len(ext) > 2} | set(KINDS["archive"].words))


def _changed(path: str) -> float:
    try:
        return os.lstat(path).st_mtime
    except OSError:
        return 0.0


def when(changed: float, now: float) -> str:
    """'today', 'yesterday', or the date."""
    day, today = time.localtime(changed), time.localtime(now)
    if day[:3] == today[:3]:
        return t("vandaag", "today")
    if day[:3] == time.localtime(now - DAY)[:3]:
        return t("gisteren", "yesterday")
    return time.strftime("%d-%m-%Y", day)


def find(text: str, home: Path, folder_name, shown: int = SHOWN, seconds: float = TIME) -> list[dict]:
    """The best ones, as Start wants them. folder_name(path): how a folder is called on the screen."""
    now = time.time()
    fits = sorted(look(text, home, seconds), key=lambda f: (f.place, f.depth))[:LOOKED_AT]

    def rank(f: Found) -> tuple:
        # Of names that fit equally well, what you used last. (A folder with the name comes just before a file of the same day.)
        return f.place, int((now - dates[f.path]) // DAY), not f.folder, -dates[f.path]

    dates = {f.path: _changed(f.path) for f in fits}
    answer = []
    for f in sorted(fits, key=rank)[:shown]:
        kind = t("Map", "Folder") if f.folder else t(*type_name(f.name))
        answer.append({"id": f.path, "pad": f.path, "naam": visible_name(f.name), "soort": "map" if f.folder else "bestand",
                       "uitleg": " · ".join((kind, folder_name(Path(f.path).parent), when(dates[f.path], now))),
                       "icoon": "folder" if f.folder else icon_name(f.name), "gevonden": True})
    return answer
