"""A network drive that does not answer, for the tests of everything that shows files (B630, B680).

It is an ordinary folder that the kernel's list of drives calls a network drive. As long as `on` is not set, a thread that asks it something
waits, as with the real thing. The window may not ask it anything at all: that is not held up here, but written down in `questions`.

Only what Python itself asks is watched (os.stat, open, os.scandir, ...). To Qt this is a folder like any other: the Qt calls that ask a
drive keep all other threads waiting too, so a program that shows files has none of them near such a drive (bugos_files_silent).
"""

from __future__ import annotations

import builtins
import io
import os
import threading
import time
from pathlib import Path

import bugos_files_silent

_CALLS = ("stat", "lstat", "access", "scandir", "listdir", "statvfs", "readlink", "open")
_ONLY_THIS = "22 1 0:20 / / rw - ext4 /dev/sda1 rw\n"


class SilentDrive:
    def __init__(self, place: Path, proc: Path):
        """place: the folder that is the drive. proc: where the list of drives is written, in the form of /proc."""
        self.place, self.list = str(place), proc / "self" / "mountinfo"
        self.on = threading.Event()
        self.lag = 0.0                   # how long it takes for every answer when it is on, in seconds
        self.error = 0                   # an errno: it says itself that it is gone
        self.questions: list[str] = []   # what the window asked while it was off
        self._me = threading.local()
        self._real = {name: getattr(os, name) for name in _CALLS}
        self._open, self._proc = builtins.open, None

    def start(self) -> None:
        """From here on it is watched. It is not in the list of drives yet: see mount()."""
        self.list.parent.mkdir(parents=True, exist_ok=True)
        self._proc = os.environ.get("BUGOS_PROC")
        os.environ["BUGOS_PROC"] = str(self.list.parent.parent)
        for name, real in self._real.items():
            watched = self._watched(name, real)
            setattr(os, name, watched)
            for able in (os.supports_follow_symlinks, os.supports_dir_fd, os.supports_fd):   # (shutil looks in there)
                if real in able:
                    able.add(watched)
        builtins.open = io.open = self._watched("open()", self._open)   # (pathlib has the second one)
        self.mount(False)

    def mount(self, there: bool = True) -> None:
        place = self.place.replace(" ", "\\040")
        self.list.write_text(_ONLY_THIS + (f"36 22 0:50 / {place} rw - cifs //nas/all rw\n" if there else ""))
        self._look_again()

    def stop(self) -> None:
        """Everything as it was. Whoever still waits goes on."""
        self.on.set()
        builtins.open = io.open = self._open
        for name, real in self._real.items():
            setattr(os, name, real)
        if self._proc is None:
            os.environ.pop("BUGOS_PROC", None)
        else:
            os.environ["BUGOS_PROC"] = self._proc
        self._look_again()

    def there(self, path: str) -> bool:
        """For the test itself: is this on the drive? (No question.)"""
        self._me.busy = True
        try:
            return os.path.lexists(os.path.join(self.place, path))
        finally:
            self._me.busy = False

    @staticmethod
    def _look_again() -> None:
        bugos_files_silent._seen = (0.0, "", {})   # (it looks at that list once a second)

    def _asks_it(self, path, itself: bool) -> bool:
        """Does the kernel have to ask the drive about this path? itself: about a shortcut itself, and not about what it points to."""
        if getattr(self._me, "busy", False) or not isinstance(path, (str, bytes, os.PathLike)):
            return False
        self._me.busy = True   # (realpath uses the same calls)
        try:
            path = os.path.abspath(os.fsdecode(path))
            where = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path)) if itself else os.path.realpath(path)
        finally:
            self._me.busy = False
        return where == self.place or where.startswith(self.place + "/")

    def _watched(self, name: str, real):
        def asks(path=".", *a, **k):
            itself = name in ("lstat", "readlink") or name == "open" and a[0] & os.O_NOFOLLOW or not k.get("follow_symlinks", True)
            if self._asks_it(path, bool(itself)):
                if self.error:
                    raise OSError(self.error, os.strerror(self.error), os.fspath(path))
                if self.on.is_set():
                    time.sleep(self.lag)
                elif threading.current_thread() is threading.main_thread():
                    self.questions.append(f"{name} {os.path.basename(os.fsdecode(path))}")
                else:
                    self.on.wait(30)
            return real(path, *a, **k)
        return asks
