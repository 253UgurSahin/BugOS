"""BugOS: a notification when an app's installer finishes downloading (Beta).

You download code-stable-x64-1797643138.tar.gz in the browser. When it is complete, BugOS shows

    Visual Studio Code downloaded
    code-stable-x64-1797643138.tar.gz                             [ Install ]

and Install opens the download window (bugos-download-app): the app from the Store, with updates. Only for files
linux-downloads.txt knows (bugos_download_apps.recognise), once per file, and not for an app you already have.

How (bugos-download-watch.service, a user service in the graphical session): inotify on the Downloads folder
(XDG_DOWNLOAD_DIR from ~/.config/user-dirs.dirs, so also 'Downloads' in another language or a folder you moved).
A systemd .path unit cannot do this: it cannot read where your Downloads folder is, and it would start a program for
every file written there. Browsers write a download as name.part / name.crdownload and rename it when it is done, so
the watcher waits for a close-after-write or a rename (IN_CLOSE_WRITE, IN_MOVED_TO) of the final name, lets it
settle a moment, and checks that no partial file of it is left. Firefox first makes an empty file with the final
name: empty files are skipped. What was notified is kept in ~/.local/state/bugos/download-notices.

No Qt: it runs all session long and needs little.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import select
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

import bugos_download_apps as dl
from bugos_base import note_text, t

IN_CLOSE_WRITE = 0x00000008
IN_MOVED_TO = 0x00000080
IN_DELETE_SELF = 0x00000400
IN_MOVE_SELF = 0x00000800
IN_IGNORED = 0x00008000
EVENT = struct.Struct("iIII")
SETTLE = 2.0              # seconds after the last event before a file is looked at
RECHECK_FOLDER = 300.0    # seconds: where is the Downloads folder now (user-dirs.dirs can change)
MISSING_FOLDER = 60.0     # seconds between looks while there is no Downloads folder
KEEP = 300                # notified files remembered
DOWNLOAD_APP = os.environ.get("BUGOS_DOWNLOAD_APP", "/usr/libexec/bugos-download-app")


def log(text: str) -> None:
    print(f"bugos-download-watch: {text}", file=sys.stderr, flush=True)


def state_path() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "bugos" / "download-notices"


def notify(app: dl.DownloadApp, path: Path) -> None:
    """The notification, with Install (and a click on it) opening the download window. Waits on a thread, as long as
    the notification is under the bell; after a day the signal makes notify-send take it back."""
    def wait() -> None:
        try:
            answer = subprocess.run(
                ["timeout", "--signal=INT", "24h",
                 "notify-send", "--app-name=BugOS", "--icon=bugos-store", "--hint=string:desktop-entry:bugos-store",
                 "--wait", "--action=install=" + t("Installeren", "Install"),
                 "--action=default=" + t("Installeren", "Install"),
                 t("{} gedownload", "{} downloaded").format(app.display), note_text(path.name)],
                capture_output=True, text=True, check=False).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return
        if answer in ("install", "default") and path.is_file():
            try:
                subprocess.Popen([DOWNLOAD_APP, str(path)], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as e:
                log(f"could not start {DOWNLOAD_APP}: {e}")

    threading.Thread(target=wait, daemon=True).start()


class Watcher:
    """Decides which finished downloads get a notification. event(name) for every inotify event in the folder;
    due() looks at the files whose events have settled. notifier(app, path) shows the notification."""

    def __init__(self, folder: Path, notifier: Callable[[dl.DownloadApp, Path], None] = notify,
                 state: Path | None = None, clock: Callable[[], float] = time.monotonic,
                 installed: Callable[[str], object] = dl.installed_desktop):
        self.folder = folder
        self.notifier = notifier
        self.state = state or state_path()
        self.clock = clock
        self.installed = installed
        self.pending: dict[str, float] = {}
        self.seen: list[str] = self._load()

    def _load(self) -> list[str]:
        try:
            return [x for x in self.state.read_text(encoding="utf-8").splitlines() if x][-KEEP:]
        except OSError:
            return []

    def _save(self) -> None:
        try:
            self.state.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state.with_name(f".{self.state.name}.{os.getpid()}")
            tmp.write_text("\n".join(self.seen[-KEEP:]) + "\n", encoding="utf-8")
            os.replace(tmp, self.state)
        except OSError as e:
            log(f"could not save {self.state}: {e}")

    def event(self, name: str) -> None:
        """Something was written or renamed in the folder. A partial download is never looked at."""
        if not name or "/" in name or dl.is_partial(name) or dl.recognise(name) is None:
            return
        self.pending[name] = self.clock()

    def due(self) -> list[Path]:
        """Look at the files that settled; returns the ones that got a notification."""
        now = self.clock()
        out = []
        for name, when in list(self.pending.items()):
            if now - when < SETTLE:
                continue
            del self.pending[name]
            path = self.folder / name
            if self.check(path):
                out.append(path)
        return out

    def check(self, path: Path) -> bool:
        """Notify about this file when it is a complete, recognised download not notified before."""
        app = dl.recognise(path.name)
        if app is None or dl.is_partial(path.name):
            return False
        try:
            st = path.stat()
        except OSError:
            return False
        if not path.is_file() or st.st_size == 0:
            return False   # Firefox's empty placeholder: the real file comes with a rename
        if any((path.parent / (path.name + ext)).exists() for ext in dl.PARTIAL):
            return False   # still downloading
        key = f"{path.name}\t{st.st_size}\t{st.st_mtime_ns}"
        if key in self.seen:
            return False
        self.seen.append(key)
        del self.seen[:-KEEP]   # it runs all session: no more in memory than on disk
        self._save()
        if self.installed(app.id) is not None:
            log(f"{path.name}: {app.id} is installed already, no notification")
            return False
        log(f"{path.name}: {app.id}, notification")
        self.notifier(app, path)
        return True


# ================================================================================================ inotify ===

class Inotify:
    """A small inotify watch on one folder (libc through ctypes)."""

    def __init__(self):
        self.libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
        self.fd = self.libc.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1")
        self.wd = -1

    def watch(self, folder: Path) -> bool:
        if self.wd >= 0:
            self.libc.inotify_rm_watch(self.fd, self.wd)
            self.wd = -1
        wd = self.libc.inotify_add_watch(self.fd, os.fsencode(folder),
                                         IN_CLOSE_WRITE | IN_MOVED_TO | IN_DELETE_SELF | IN_MOVE_SELF)
        if wd < 0:
            return False
        self.wd = wd
        return True

    def read(self, timeout: float) -> tuple[list[str], bool]:
        """(names, gone): the names written or renamed, and whether the folder itself went away."""
        ready, _w, _x = select.select([self.fd], [], [], timeout)
        if not ready:
            return [], False
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return [], False
        names, gone, i = [], False, 0
        while i + EVENT.size <= len(data):
            _wd, mask, _cookie, length = EVENT.unpack_from(data, i)
            raw = data[i + EVENT.size:i + EVENT.size + length].split(b"\0", 1)[0]
            i += EVENT.size + length
            if mask & (IN_DELETE_SELF | IN_MOVE_SELF | IN_IGNORED):
                gone = True
            elif raw:
                names.append(os.fsdecode(raw))
        if gone:
            self.wd = -1
        return names, gone

    def close(self) -> None:
        os.close(self.fd)


def run(stop: Callable[[], bool] = lambda: False, folder_of: Callable[[], Path] = dl.downloads_dir,
        watcher_for: Callable[[Path], Watcher] = Watcher) -> int:
    """Watch the Downloads folder until stop() (the service: until the session ends)."""
    ino = Inotify()
    folder: Path | None = None
    watcher: Watcher | None = None
    next_look = 0.0
    try:
        while not stop():
            now = time.monotonic()
            if now >= next_look:
                want = folder_of()
                if want != folder or ino.wd < 0:
                    if want.is_dir() and ino.watch(want):
                        folder, watcher = want, watcher_for(want)
                        log(f"watching {want}")
                    else:
                        folder, watcher = None, None
                next_look = now + (RECHECK_FOLDER if watcher is not None else MISSING_FOLDER)
            if watcher is None:
                time.sleep(0.5)
                continue
            names, gone = ino.read(0.5)
            for name in names:
                watcher.event(name)
            watcher.due()
            if gone:
                log(f"{folder} went away")
                folder, watcher, next_look = None, None, 0.0
    finally:
        ino.close()
    return 0


def main() -> int:
    try:
        return run()
    except KeyboardInterrupt:
        return 0
    except OSError as e:
        log(f"cannot watch the Downloads folder: {e}")
        return 1
