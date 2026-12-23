"""BugOS Files: drives that can be silent.

A network drive that is off, a phone that is out of reach, a cloud without internet: such a drive does not say "no". Whoever asks it
something waits, sometimes for good, and a window that waits stands still. So the window of Files asks such a drive nothing itself: ask()
does that in a thread, and the window goes on when the answer does not come. Which drives these are, the kernel's own list says, and
follow() finds out whether a path leads to one without asking it anything.

Such a thread uses Python's os module, and never Qt: QStorageInfo, QFileInfo, QDir, QFileSystemWatcher and QMimeDatabase keep every other
thread of the program waiting as well, that of the window too.

itself=True is about a shortcut itself, on the drive where it is, and not about what it points to.
"""

from __future__ import annotations

import errno
import os
import stat
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple

from bugos_drives import koppelingen
from bugos_network_mounts import is_network_fs

PATIENCE = 0.15   # as long as the window waits, in seconds; a drive that works has its answer within a few milliseconds
AT_WORK = 1.0     # ... and for a drive that gave an answer in the last two seconds: that one is only slow
ANSWER = 1.5      # ... and for something that you asked for yourself, when the window has nothing to show without it
SLEEPS = 10.0     # a drive can be asleep: as long as you wait for it to wake up, before a program says that it does not respond
_OF_THE_SYSTEM = ("/proc/", "/sys/", "/boot", "/efi")   # (autofs of the system itself, which always answers)
# How a drive says itself that it is gone: no connection, no answer in time, another drive now.
GONE = {errno.ENOTCONN, errno.EIO, errno.ETIMEDOUT, errno.EHOSTDOWN, errno.EHOSTUNREACH, errno.ESTALE, errno.ENODEV}

_seen: tuple[float, str, dict[str, str]] = (0.0, "", {})
_open: dict[tuple[str, str], float] = {}    # the drives that did not answer in time, and since when
_heard: dict[tuple[str, str], float] = {}   # when a drive gave its last answer
_changed = threading.Condition()            # (guards _open)
_listeners: list[Callable[[], None]] = []


def places() -> dict[str, str]:
    """Where drives are open that can be silent (over the network, a phone, a cloud, another program in between), each with its number."""
    global _seen
    now, source = time.monotonic(), os.environ.get("BUGOS_PROC", "")
    if now - _seen[0] > 1 or source != _seen[1] or not _seen[0]:
        _seen = now, source, {m.plek: m.nummer for m in koppelingen()
                              if (is_network_fs(m.soort) or m.soort in ("9p", "autofs", "fuse") or m.soort.startswith("fuse."))
                              and m.soort != "fuse.portal" and m.plek != "/" and not m.plek.startswith(_OF_THE_SYSTEM)}
    return _seen[2]


def follow(path: str | Path) -> tuple[str, str]:
    """Where this path leads to, through every shortcut on the way, and the place of the drive that can be silent and that this is on ("":
    any other drive). What comes after such a place stays as it is written: only that drive could say more."""
    near, here, links = places(), "/", 0
    left = os.path.abspath(path).split("/")[:0:-1]   # (what is still to come, the next one last)
    while left:
        part = left.pop()
        if part in ("", "."):
            continue
        if part == "..":
            here = os.path.dirname(here)
            continue
        here = os.path.join(here, part)
        if here in near:
            return os.path.normpath(os.path.join(here, *reversed(left))), here
        try:
            target = os.readlink(here)
        except (OSError, ValueError):
            continue
        links += 1
        if links > 40:   # (as the kernel does: it points to itself)
            break
        here = "/" if target.startswith("/") else os.path.dirname(here)
        left += target.split("/")[::-1]
    return here, ""


def drive_of(path: str | Path, itself: bool = False) -> str:
    """The place of the drive that can be silent and that this path leads to; "" for any other drive."""
    near = places()
    if not near or str(path).startswith("::"):   # (a level of Files itself is on no drive)
        return ""
    if not itself:
        return follow(path)[1]
    folder, name = os.path.split(os.path.normpath(path))
    folder, place = follow(folder)
    itself_ = os.path.join(folder, name)   # (/home/you can be /var/home/you, and that is how the list has it)
    return itself_ if itself_ in near else place


def _drive(path: str | Path, itself: bool = False) -> tuple[str, str] | None:
    """That drive with its number: another one can come in its place."""
    place = drive_of(path, itself)
    return (place, places().get(place, "")) if place else None


def real(path: str | Path) -> Path:
    """Path.resolve(), without asking a drive that can be silent."""
    return Path(follow(path)[0] if places() else os.path.realpath(path))


class _Failed(NamedTuple):
    """A mistake of the program itself, in the thread: for whoever asked."""
    error: Exception


def answer_of(work: Callable, path):
    """work(path), or the error."""
    try:
        return work(path)
    except OSError as e:
        return e
    except ValueError as e:   # (a name that cannot be one)
        return OSError(errno.EINVAL, str(e))


def ask(path: str | Path, work: Callable | None = None, patience: float | None = None, itself: bool = False):
    """work(path), or else os.stat(path): the answer or the OSError, or None when the drive that this path leads to does not answer in time.
    Nobody waits for a drive that has a question open; that one gets its answer when the drive is back (see listen)."""
    work, drive = work or os.stat, _drive(path, itself)
    if drive is None:
        return answer_of(work, path)
    if drive in _open:
        return None
    if patience is None:
        patience = AT_WORK if time.monotonic() - _heard.get(drive, -9) < 2 else PATIENCE
    answer, ready = [], threading.Event()

    def read() -> None:
        try:
            found = answer_of(work, path)
        except Exception as e:   # noqa: BLE001
            found = _Failed(e)
        with _changed:
            answer.append(found)
            _heard[drive] = time.monotonic()
            back = _open.pop(drive, None) is not None
            _changed.notify_all()
        ready.set()
        for tell in list(_listeners) if back else ():
            try:
                tell()
            except RuntimeError:   # its window is gone
                _listeners.remove(tell)

    threading.Thread(target=read, daemon=True, name="bugos-ask-drive").start()
    ready.wait(patience)
    with _changed:
        if not answer:
            _open.setdefault(drive, time.monotonic())
            return None
    if isinstance(answer[0], _Failed):
        raise answer[0].error
    return answer[0]


def latest(answers: dict, path: str | Path, work: Callable):
    """work(path) for a list that is made again and again, or None: an error, or a drive that does not answer. Such a drive keeps its last
    answer (in answers) for ten seconds: it can be busy, and what you chose may not go away for that."""
    found = ask(path, work)
    if found is None and 0 < silent_for(path) < SLEEPS:
        return answers.get(path)
    answers[path] = None if isinstance(found, OSError) else found
    return answers[path]


def no_answer(found) -> bool:
    """Is this what ask() says about something on a drive that does not respond?"""
    return found is None or isinstance(found, OSError) and found.errno in GONE


def listen(tell: Callable[[], None]) -> None:
    """tell() when a drive answers again, in the thread that heard it."""
    _listeners.append(tell)


def silent_for(path: str | Path, itself: bool = False) -> float:
    """For how many seconds the drive of this path does not answer by now; 0 when it does, as far as we know."""
    since = _open.get(_drive(path, itself))
    return time.monotonic() - since if since else 0.0


def answers_within(path: str | Path, seconds: float, itself: bool = False) -> bool:
    """Does the drive of this path answer again in this time? For a thread: this one waits."""
    with _changed:
        return _changed.wait_for(lambda: not silent_for(path, itself), seconds)


def silent(paths: Iterable[Path], itself: bool = False, patience: float | None = None) -> list[Path]:
    """Those that are on a drive that does not respond now. Each drive is asked once."""
    drives: dict[str, list[Path]] = {}
    for path in paths:
        if place := drive_of(path, itself):
            drives.setdefault(place, []).append(path)
    return [path for group in drives.values() if no_answer(ask(group[0], os.lstat if itself else None, patience, itself))
            for path in group]


# The questions of the window. When the drive does not answer, it is no folder and no file to do something with, but nothing says that it
# is gone or that you may not come there: what you do with it then says that the drive does not respond.
def is_folder(path: str | Path) -> bool:
    """os.path.isdir()"""
    found = ask(path)
    return isinstance(found, os.stat_result) and stat.S_ISDIR(found.st_mode)


def is_file(path: str | Path) -> bool:
    """os.path.isfile()"""
    found = ask(path)
    return isinstance(found, os.stat_result) and stat.S_ISREG(found.st_mode)


def text_of(path: str | Path) -> str:
    """What is in a small file of text, such as the launcher of an app. An OSError also when its drive does not answer."""
    found = ask(path, lambda p: Path(p).read_text(encoding="utf-8", errors="replace"))
    if isinstance(found, str):
        return found
    raise found or OSError(errno.ETIMEDOUT, os.strerror(errno.ETIMEDOUT), str(path))


def is_there(path: str | Path) -> bool:
    """os.path.lexists()"""
    found = ask(path, os.lstat, itself=True)
    return no_answer(found) or not isinstance(found, OSError)


def allowed(path: str | Path, mode: int) -> bool:
    """os.access()"""
    return ask(path, lambda p: os.access(p, mode)) in (True, None)
