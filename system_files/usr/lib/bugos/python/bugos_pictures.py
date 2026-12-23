"""Pictures that come from outside: a file you downloaded, the cover in a song, the icon of a program.

Qt looks at what is in a file, not at its name, and a small file can ask for hours of work or for all memory: an SVG for a
thousand million shapes, an EPS for ghostscript, a JPEG or a TIFF for the same pixels again and again, a PNG for texts that unpack
to gigabytes (B637). So our programs do not read such a picture themselves, not even its size (tools/test_pictures.py looks for
that): bugos_picture_reader is a program that does, with a limit on the work and the memory, and gives them the pixels.

- read() and look(): for a thread that may wait, or a window that needs a small one right now;
- Viewer: the picture that you look at. A slow one never stops the window. Film: one that moves;
- icon(): the icon of a program;
- run(): another program that makes a preview (a page of a PDF, a moment of a film).
"""

from __future__ import annotations

import contextlib
import functools
import glob
import json
import math
import os
import re
import select
import signal
import subprocess
import syslog
import threading
import time
import weakref
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NamedTuple

import bugos_files_silent as silent
from bugos_picture_reader import free, start
from PySide6.QtCore import QObject, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColorSpace, QGuiApplication, QIcon, QIconEngine, QImage, QPainter, QPixmap

LIMIT = 10          # seconds for a preview (of a photo: seconds of work, however slow the drive is)
MOST = 256          # MB for all the pixels of a picture: Qt's own limit
SMALLER, FIT, FILL, ICON, FACTS = "smaller", "fit", "fill", "icon", "facts"   # see look()
NEVER = threading.Event()                                                     # somebody waits until the end
TOO_LONG = {-signal.SIGALRM, -signal.SIGPROF, None}                           # how the program that reads ends then


def log(line: str) -> None:
    """One line for the journal (journalctl -t bugos-pictures); never on screen."""
    syslog.openlog("bugos-pictures", 0, syslog.LOG_USER)
    syslog.syslog(syslog.LOG_WARNING, line.encode("utf-8", "backslashreplace").decode())


class Found(NamedTuple):
    """What is in a file."""
    image: QImage = QImage()   # empty: it cannot be read
    kind: str = ""             # as QImageReader names it
    width: int = 0             # as it is in the file, before it was turned upright and made smaller
    height: int = 0
    megabytes: float = 0       # that all its pixels take
    many: int = 0              # pictures: the pages of a scan, the frames of a film
    moves: bool = False
    loops: int = 0             # how often a film starts again (-1: always)
    delay: int = 0             # until its next frame, in ms


# ======================================================================================================= one picture

_given_up: dict[tuple[str, float, int], tuple[int, int] | None] = {}   # what took too long, as the file was then: not tried again


def _stamp(path: str) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
    except (OSError, ValueError):   # (no file can have that name)
        return None
    return st.st_mtime_ns, st.st_size


def look(path: str | Path | bytes, width: int = 0, height: int = 0, how: str = SMALLER, *, drawings: bool | None = None,
         limit: float = LIMIT, most: int = MOST, memory: int = 4096, stopped: threading.Event = NEVER) -> Found:
    """The picture in this file, or in these bytes (the cover in a song). SMALLER: at most width x height; FIT: just inside that,
    also when it is smaller itself; ICON: FIT for a drawing, SMALLER for a photo; FILL: just around it, or as it is when it is
    smaller; FACTS: no picture, only what there is to say about it. Without a width: as it is. drawings: may it be an SVG? None:
    only when its name says so. The picture is empty when it cannot be read, takes more than `limit` seconds or `most` MB, or
    more than `memory` MB while it is read, and soon after `stopped` is set."""
    if isinstance(path, bytes):
        data, path, stamp = path, f"a picture of {len(path)} bytes", None
    else:
        data, path = b"", os.path.abspath(path)
        stamp = _stamp(path)
        if stamp is None or _given_up.get((path, limit, most)) == stamp:
            return Found()
    if drawings is None:
        drawings = path.lower().endswith((".svg", ".svgz"))
    job = {"path": path, "bytes": len(data), "width": width, "height": height, "how": how, "drawings": drawings, "limit": limit,
           "most": most, "memory": memory, "frame": None}
    for _turn in range(3):
        if stopped.is_set():
            break
        try:
            program = _waiting() or start()
        except OSError as e:
            log(f"cannot start the program that reads {path}: {e}")
            break
        answer = _ask(program, job, stopped, data)
        if answer is not None:
            free.append(program)
            return answer
        code = _end(program)
        if code != 0 and not stopped.is_set():
            log(f"gave up on {path} ({'it took too long' if code in TOO_LONG else f'the reader ended with {code}'})")
            _given_up[path, limit, most] = stamp
            break
        # (Or it ended because it had nothing to do, just when we asked: once more, with another one.)
    return Found()


def read(path: str | Path | bytes, width: int = 0, height: int = 0, how: str = SMALLER, **options) -> QImage:
    """Only the picture: see look()."""
    return look(path, width, height, how, **options).image


def _waiting() -> subprocess.Popen | None:
    with contextlib.suppress(IndexError):   # none is left (another thread can take one at any moment)
        while True:
            if (program := free.pop()).poll() is None:
                return program
    return None


def _end(program: subprocess.Popen) -> int | None:
    """Stop it. How did it end? None: a drive that does not answer still holds it, and nobody waits for that."""
    program.kill()
    program.stdin.close()
    program.stdout.close()
    with contextlib.suppress(subprocess.TimeoutExpired):
        return program.wait(0.5)
    return None


def _ask(program: subprocess.Popen, job: dict, stopped: threading.Event, data: bytes = b"") -> Found | None:
    """What the program makes of it. None: it is gone, or nobody waits for it any more."""
    # It keeps the limit itself; this is for one that does not even start.
    end = time.monotonic() + (job["limit"] + 20 if job["drawings"] else math.inf)
    answer = select.poll()
    answer.register(program.stdout, select.POLLIN)

    def take(into):
        room = memoryview(into)
        while room:
            while not answer.poll(50):
                if stopped.is_set() or time.monotonic() > end:
                    raise TimeoutError
            count = os.readv(program.stdout.fileno(), [room])
            if not count:
                raise EOFError
            room = room[count:]
        return into

    try:
        rest = memoryview(json.dumps(job).encode() + b"\n" + data)
        while rest:
            rest = rest[program.stdin.write(rest):]
        head = json.loads(take(bytearray(int.from_bytes(take(bytearray(4))))))
        image = QImage()
        if "pixels" in head:
            width, height, form, size, profile = head.pop("pixels")
            profile = bytes(take(bytearray(profile)))
            image = QImage(width, height, QImage.Format(form))
            if image.sizeInBytes() != size:
                return None   # no memory for it here
            take(image.bits())
            if colours := head.pop("colours"):
                image.setColorTable(colours)
            if profile:
                image.setColorSpace(QColorSpace.fromIccProfile(profile))
            across, down = head.pop("dots")
            image.setDotsPerMeterX(across)
            image.setDotsPerMeterY(down)
            for key, value in head.pop("texts").items():
                image.setText(key, value)
        return Found(image, **head)
    except (OSError, EOFError, ValueError):
        return None


def run(command: list[str], limit: float = 15, stopped: threading.Event = NEVER) -> None:
    """Another program that makes a preview, for a thread that may wait."""
    if stopped.is_set():
        return
    end = time.monotonic() + limit
    try:
        program = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return
    while True:
        try:
            program.wait(0.05)
            return
        except subprocess.TimeoutExpired:
            if stopped.is_set() or time.monotonic() > end:
                program.kill()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    program.wait(0.5)
                return


# ================================================================================================ what you look at

class _Job(threading.Thread):
    """Each picture has a thread of its own, that nothing waits for: a drive that does not answer can keep it for good."""

    def __init__(self, path: str, make: Callable, ready, first: _Job | None):
        super().__init__(daemon=True, name="bugos-viewer")
        self.path, self.make, self.ready, self.first = path, make, ready, first
        self.stamp: tuple[int, int] | None = None   # of the file, as it was read
        self.stopped, self.done, self.result = threading.Event(), threading.Event(), ()

    def run(self) -> None:
        try:
            if self.first:
                self.first.done.wait()   # (you wait for that one)
                self.first = None
            if not self.stopped.is_set():
                self.stamp = _stamp(self.path)
                self.result = self.make(self.path, self.stopped)
        except Exception as e:  # noqa: BLE001  (then there is nothing to show; the window goes on)
            log(f"cannot read {self.path}: {e!r}")
        self.done.set()
        with contextlib.suppress(RuntimeError):   # the window is closed already
            self.ready.emit(self)


class Viewer(QObject):
    """The picture that you look at, read in a thread: a slow one never stops the window, the next one does not wait for it, and
    closing the window does not either."""

    there = Signal(str)       # now you can get() the picture that you had to wait for
    _ready = Signal(object)

    def __init__(self, make: Callable[[str, threading.Event], object], parent: QObject | None = None):
        """make(path, stopped): read this picture and make of it what you show. It runs in the thread."""
        super().__init__(parent)
        self._make = make
        self._jobs: dict[str, _Job] = {}   # the one that you wait for, and the one after it
        self._early = ""                   # that one after it: read before you asked for it
        self._threads = weakref.WeakSet()  # also those that nobody waits for any more
        self._ready.connect(self._is_ready)
        jobs = self._jobs
        self.destroyed.connect(lambda: [job.stopped.set() for job in jobs.values()])   # (also in a window that did not close())

    def get(self, path: str | Path, moment: float = 0.3):
        """What make() made of this picture; () when it went wrong. None: it takes longer than a moment, and then comes
        `there`. Other pictures do not go on."""
        path = str(path)
        if path == self._early and path in self._jobs and silent.ask(path, lambda path: _stamp(path) != self._jobs[path].stamp):
            self._drop(path)   # another picture since
        self._early = ""
        if path not in self._jobs or not self._jobs[path].done.is_set():
            for other in [p for p, job in self._jobs.items() if p != path and not job.done.is_set()]:
                self._drop(other)
        if not self._read(path).done.wait(moment):
            return None
        return self._jobs.pop(path).result

    def has(self, path: str | Path) -> bool | None:
        """Was this one read already? None: nobody asked for it."""
        return job.done.is_set() if (job := self._jobs.get(str(path))) else None

    def ahead(self, path: str | Path | None) -> None:
        """Read this one too, for when you go on to it (None: there is no next one). Only one: a big photo takes 100 MB."""
        for other in [p for p, job in self._jobs.items() if p != str(path) and job.done.is_set()]:
            self._drop(other)
        if path is not None:
            self._early = str(path)
            self._read(self._early, next((job for job in self._jobs.values() if not job.done.is_set()), None))

    def _read(self, path: str, first: _Job | None = None) -> _Job:
        if path not in self._jobs:
            self._jobs[path] = _Job(path, self._make, self._ready, first)
            self._jobs[path].start()
            self._threads.add(self._jobs[path])
        return self._jobs[path]

    def _drop(self, path: str) -> None:
        job = self._jobs.pop(path)
        job.stopped.set()
        job.done.set()   # (the one after it goes on, also when a drive keeps this one)

    def _is_ready(self, job: _Job) -> None:
        if self._jobs.get(job.path) is job:
            self.there.emit(job.path)

    def stop(self) -> None:
        """Nobody waits for a picture any more."""
        for path in list(self._jobs):
            self._drop(path)

    def close(self) -> None:
        self.stop()
        end = time.monotonic() + 0.5
        for job in list(self._threads):   # (they stop at once, unless a drive does not answer)
            job.join(max(0, end - time.monotonic()))


class Film(QObject):
    """A picture that moves, one frame after the other. (QMovie reads them in the thread of the window.)"""

    frame = Signal(QImage)
    _ready = Signal(object, float)

    def __init__(self, path: str | Path, most: int = MOST, parent: QObject | None = None):
        super().__init__(parent)
        self._job = {"path": os.path.abspath(path), "bytes": 0, "width": 0, "height": 0, "how": SMALLER, "drawings": False,
                     "limit": LIMIT, "most": most, "memory": 4096, "frame": 0}
        self._program: subprocess.Popen | None = None   # one of its own: the file stays open in it
        self._stopped, self._turns = threading.Event(), None
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._ready.connect(self._show)
        self._later = QTimer(self, singleShot=True)
        self._later.timeout.connect(self._next)
        self.destroyed.connect(self._stopped.set)
        self._next()

    def _next(self) -> None:
        self._pool.start(self._read)

    def _read(self) -> None:   # in the thread
        began, found = time.monotonic(), None
        with contextlib.suppress(OSError):
            self._program = self._program or _waiting() or start()
            found = _ask(self._program, self._job, self._stopped)
        with contextlib.suppress(RuntimeError):   # the window is closed already
            self._ready.emit(found, time.monotonic() - began)

    def _show(self, found: Found | None, seconds: float) -> None:
        if self._stopped.is_set():
            return
        if found is None:
            log(f"gave up on frame {self._job['frame'] + 1} of {self._job['path']}")   # (the one before it stays)
            return
        if not found.image.isNull():
            self._turns = found.loops if self._turns is None else self._turns
            self._job["frame"] += 1
            self._later.start(max(10, round(found.delay - seconds * 1000)))
            self.frame.emit(found.image)
        elif self._job["frame"] > 1 and self._turns:
            self._turns -= 1                      # that was the last frame: from the start
            self._job["frame"] = 0
            self._next()

    def close(self) -> None:
        self._stopped.set()
        self._later.stop()
        self._pool.waitForDone(1000)
        if self._program is not None:
            _end(self._program)


# ================================================================================================ the icon of a program

_icons: dict[str, tuple[tuple[int, int], QIcon]] = {}       # by file, as it was when we made it
_engines: list[QIconEngine] = []                            # (a QIcon does not keep the Python side of its engine)
_brought: tuple[str | None, dict, dict] = None, {}, {}      # the theme, the folders as they were, and what _from_apps() found there


def _as_kde(image: QImage) -> QIcon:
    """An icon that looks as KDE draws the ones from the theme: the same on a chosen row, and when it is off grey and half as strong.
    (Qt puts the accent colour over the one, and its grey is as light as the icon was, B675.)"""
    icon, faded = QIcon(QPixmap.fromImage(image)), QPixmap(image.size())
    icon.addPixmap(QPixmap.fromImage(image), QIcon.Mode.Selected)
    grey = image.convertToFormat(QImage.Format.Format_Grayscale8).convertToFormat(QImage.Format.Format_ARGB32)
    grey.setAlphaChannel(image.convertToFormat(QImage.Format.Format_Alpha8))
    faded.fill(Qt.GlobalColor.transparent)
    p = QPainter(faded)
    p.setOpacity(0.5)
    p.drawImage(0, 0, grey)
    p.end()
    icon.addPixmap(faded, QIcon.Mode.Disabled)
    return icon


class _Icon(QIconEngine):
    """The icon in this file: read when it is drawn, at that size, as Qt does it. When that fails, the icon of any program."""

    def __init__(self, path: str):
        super().__init__()
        self.path, self.sizes = path, {}
        _engines.append(self)

    def at(self, size: QSize) -> QIcon:
        side = math.ceil(max(1, size.width(), size.height()) * QGuiApplication.instance().devicePixelRatio())
        if side not in self.sizes:   # the window waits for it: that takes a few milliseconds, and the limit is short
            image = silent.ask(self.path, lambda path: read(path, side, side, ICON, drawings=True, limit=3))
            if image is None:   # (its drive does not answer: tried again the next time that it is drawn)
                return QIcon.fromTheme("application-x-executable")
            self.sizes[side] = QIcon.fromTheme("application-x-executable") if image.isNull() else _as_kde(image)
        return self.sizes[side]

    def actualSize(self, size, mode, state):  # noqa: N802
        return self.at(size).actualSize(size, mode, state)

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1.0)

    def scaledPixmap(self, size, mode, state, scale):  # noqa: N802
        return self.at(size).pixmap(size, scale, mode, state)

    def paint(self, painter, rect, mode, state):
        self.at(rect.size()).paint(painter, rect, Qt.AlignmentFlag.AlignCenter, mode, state)

    def availableSizes(self, mode, state):  # noqa: N802
        return [QSize(side, side) for side in (16, 22, 32, 48, 64, 128, 256)]   # (the icon of a window goes to KWin in each of them)

    def clone(self):
        return _Icon(self.path)


def _files(folder: str, deep: int, folders: dict, size: int = 0) -> Iterator[tuple[str, int]]:
    """The pictures in this folder and so many folders deeper, with their size (a folder is called after it: 48x48)."""
    folders[folder] = _stamp(folder)
    with contextlib.suppress(OSError), os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.endswith((".svg", ".svgz", ".png", ".xpm")):
                yield entry.path, size
            elif deep and os.path.isdir(entry.path):
                yield from _files(entry.path, deep - 1, folders, int((re.match(r"\d+", entry.name) or [size])[0]))


def _from_apps() -> dict[str, tuple[tuple[str, ...], str]]:
    """The icons that apps brought into the icon theme (a Flatpak has a folder that belongs to it), by name: the themes in which
    that name is looked for first, and the file. It looks again when there is something new."""
    global _brought
    theme, folders, icons = _brought
    if theme == QIcon.themeName() and all(_stamp(folder) == was for folder, was in folders.items()):
        return icons
    from bugos_desktop import app_mappen
    data = [str(apps.parent) for apps in app_mappen()]
    tops = dict.fromkeys([*(f"{folder}/icons" for folder in data), f"{Path.home()}/.icons"])
    themes = [QIcon.themeName()]
    for theme in themes:   # and the ones that it builds on
        for top in tops:
            with contextlib.suppress(OSError):
                about = Path(top, theme, "index.theme").read_text("utf-8", "replace")
                themes += [t for line in re.findall("^Inherits=(.*)", about, re.M) for t in re.findall(r"[^,\s]+", line) if t not in themes]
    row = tuple(dict.fromkeys([*themes, "breeze", "hicolor"]))
    places = [(row[:n], f"{top}/{theme}", 3) for n, theme in enumerate(row) for top in tops]
    places += [(row, place, 0) for place in (*tops, *(f"{folder}/pixmaps" for folder in data))]   # (a loose file comes last)
    folders, best = {}, {}
    for before, place, deep in places:
        for path, size in () if place.startswith("/usr/") else _files(place, deep, folders):
            name, kind = os.path.splitext(os.path.basename(path))
            good = -len(before), kind in (".svg", ".svgz"), min(size, 256), -size   # a drawing, or else a picture that is large enough
            if name not in best or good > best[name][0]:
                best[name] = good, before, path
    icons = {name: (before, path) for name, (_good, before, path) in best.items()}
    _brought = themes[0], folders, icons
    return icons


@functools.cache
def _ours(name: str, themes: tuple[str, ...]) -> bool:
    """Does the system have a drawing with this name in one of these themes?"""
    return any(os.path.lexists(f"{folder}{name}.svg") for theme in themes for folder in _in_usr(theme))


@functools.cache
def _in_usr(theme: str) -> list[str]:
    return glob.glob(f"/usr/share/icons/{theme}/*/*/")


def icon(name: str | Path) -> QIcon:
    """The icon that a program asks for (Icon= in its .desktop file): a name in the icon theme, or a file. Empty: there is none, or its
    drive does not answer."""
    name = path = str(name)
    if "/" not in name:
        apps = _from_apps()
        # The theme also takes it without the extension, and then part after part without what stands behind a dash.
        plain = re.sub(r"\.(svgz?|png|xpm)$", "", name)
        for one in (name, *(plain.rsplit("-", n)[0] for n in range(plain.count("-") + 1))):
            if one in apps and not _ours(one, apps[one][0]):
                path = apps[one][1]
                break
            if QIcon.hasThemeIcon(one):
                return QIcon.fromTheme(one)
        else:
            return QIcon()
    if os.path.abspath(path).startswith("/usr/"):   # (our own)
        return QIcon(path)
    stamp = silent.ask(path, _stamp)
    if stamp is None:
        return QIcon()
    if path not in _icons or _icons[path][0] != stamp:
        _icons[path] = stamp, QIcon(_Icon(path))
    return _icons[path][1]
