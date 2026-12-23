"""BugOS Files: folders that Files reads itself.

Qt reads a folder by asking every item in it what it is, one after the other, in one thread for all folders. One item on a drive that does
not answer (bugos_files_silent), and that folder and every other one after it said "This folder is empty" (B630). So as long as such a
drive is open, OwnRows reads the folders, in threads of its own. What does not answer gets a row that says so, and the right one when the
drive is back. On a computer without such a drive Qt reads them, as in every other program.
"""

from __future__ import annotations

import contextlib
import ctypes
import errno
import os
import stat
import struct
import threading
import time
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from bugos_base import is_damaged
from bugos_files_links import ASKED, FILE, FOLDER, NOWHERE, SILENT, folder_filter, gone_text, silent_text, waiting_text
from bugos_files_plekken import PAD_ROL, schijf_van
from bugos_files_silent import (
    PATIENCE, SLEEPS, answer_of, answers_within, ask, drive_of, follow, is_folder, is_there, listen, no_answer, places, silent, silent_for,
)
from bugos_reader import Reader
from PySide6.QtCore import (
    QDateTime, QMimeData, QMimeDatabase, QMimeType, QModelIndex, QObject, QSocketNotifier, Qt, QTimer, QUrl, Signal,
)
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QFileSystemModel

_ROW_ROL = int(Qt.ItemDataRole.UserRole) + 61


@dataclass(frozen=True)
class Row:
    """What Files knows about one item."""
    name: str
    kind: str                 # see bugos_files_links
    size: int = -1
    time: int | None = None   # of the last change, in nanoseconds
    type: str = ""


# ================================================================ reading, in a thread ===

def mime_of(path: str | Path, look: bool = True) -> QMimeType:
    """QMimeDatabase.mimeTypeForFile(), which must not open a file on a drive that can be silent itself (see bugos_files_silent).
    look=False: only by the name."""
    types, name = QMimeDatabase(), os.path.basename(path)
    if look and len(types.mimeTypesForFileName(name)) != 1:   # (the name says nothing, or too much)
        with contextlib.suppress(OSError), open(path, "rb") as file:
            return types.mimeTypeForFileNameAndData(name, file.read(16384))
    return types.mimeTypeForFile(name, QMimeDatabase.MatchMode.MatchExtension)


def _look(folder: str) -> Iterator[tuple[os.DirEntry, str]]:
    """What is in a folder, each with the place of the drive that can be silent and that it leads to ("": any other drive)."""
    near, (base, here) = places(), follow(folder)
    with contextlib.suppress(OSError), os.scandir(folder) as items:   # (it can be gone, or you may not look in it)
        for item in items:
            path = os.path.join(base, item.name)
            yield item, path if path in near else here or (drive_of(item.path) if near and item.is_symlink() else "")


def leads_away(folder: str) -> bool:
    """Is this folder on a drive that can be silent, or is there something in it that leads to one? Also when it takes long to find out."""
    found, ready = [], threading.Event()

    def look() -> None:
        found.append(bool(drive_of(folder)) or any(place for _item, place in _look(folder)))
        ready.set()

    threading.Thread(target=look, daemon=True, name="bugos-look").start()
    return not ready.wait(PATIENCE) or found[0]


def _row(item: os.DirEntry, found, look: bool, old: Row | None) -> Row | None:
    """The row for what os.stat says about this item. None for a pipe, a socket, a device and what is gone already."""
    if isinstance(found, OSError):
        return Row(item.name, NOWHERE) if item.is_symlink() else None if found.errno == errno.ENOENT else Row(item.name, FILE)
    if stat.S_ISDIR(found.st_mode):
        return Row(item.name, FOLDER, 0, found.st_mtime_ns)
    if not stat.S_ISREG(found.st_mode):
        return None
    if old and (old.kind, old.size, old.time) == (FILE, found.st_size, found.st_mtime_ns):
        return old
    mime = mime_of(item.path, look)
    return Row(item.name, FILE, found.st_size, found.st_mtime_ns, mime.comment() or mime.name())


def read_folder(folder: str, patience: float, before: dict[str, Row]) -> dict[str, Row]:
    """What is in a folder, hidden files too. patience: how long a drive that something in it leads to has for its answer, in seconds.
    before: what was in it the last time."""
    here, rows, known = drive_of(folder), {}, {}
    for item, place in _look(folder):
        if is_damaged(item.name):   # (bugos_files_names counts those)
            continue
        away = place != here
        if away:
            known.setdefault(place, silent_for(place) > 0)
        found = ask(item.path, patience=patience) if away else answer_of(os.stat, item.path)
        if no_answer(found):
            likely = f" {FOLDER}" if not os.path.splitext(item.name)[1] or os.path.basename(place) == item.name else ""
            row = Row(item.name, (SILENT if found or known.get(place, True) else ASKED) + likely)
        else:
            row = _row(item, found, not away, before.get(item.name))
        if row:
            rows[item.name] = row
    return rows


# ================================================================ changes ===

class FolderWatch(QObject):
    """Tells when something changes in these folders. (QFileSystemWatcher asks the drive in the thread of the window.)"""

    changed = Signal(str)
    _EVENTS = 0x0100_0FCC   # a name comes, goes or changes, a file is written, its rights change, the folder itself goes; only for a folder
    _LOST = 0x4000          # more changes than the kernel could keep

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._libc, self._fd = ctypes.CDLL(None, use_errno=True), -1
        self._folders: dict[int, set[str]] = {}

    def start(self) -> None:
        if self._fd >= 0:
            return
        self._fd = fd = self._libc.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
        if fd >= 0:
            self._ready = QSocketNotifier(fd, QSocketNotifier.Type.Read, self)
            self._ready.activated.connect(self._read)
            self._ready.destroyed.connect(lambda: os.close(fd))

    def add(self, folder: str) -> None:
        """For a thread: this one can wait."""
        number = self._libc.inotify_add_watch(self._fd, os.fsencode(folder), self._EVENTS)
        if number >= 0:
            self._folders.setdefault(number, set()).add(folder)

    def keep(self, folders: Collection[str]) -> None:
        """Only these."""
        for number, watched in list(self._folders.items()):
            watched &= set(folders)
            if not watched:
                del self._folders[number]
                self._libc.inotify_rm_watch(self._fd, number)

    def _read(self) -> None:
        with contextlib.suppress(OSError):
            data, at, folders = os.read(self._fd, 1 << 16), 0, set()
            while at < len(data):
                number, events, _move, length = struct.unpack_from("iIII", data, at)
                at += 16 + length
                folders |= set().union(*self._folders.values()) if events & self._LOST else self._folders.get(number, set())
            for folder in folders:
                self.changed.emit(folder)


# ================================================================ the model ===

class OwnRows(QStandardItemModel):
    """The folder that is open (setRootPath) and the ones that you open in it in the columns. It has the calls of QFileSystemModel that
    AppDataProxy passes on."""

    directoryLoaded = Signal(str)
    slow = Signal()                   # nothing after a second (see loading)
    _found = Signal(str, object, int)
    _back = Signal()

    def __init__(self, parent=None):
        super().__init__(0, 4, parent)
        self._root = ""
        self._items: dict[str, QStandardItem] = {}
        self._rows: dict[str, dict[str, Row]] = {}   # per folder that was read: what is in it
        self._reading: dict[str, int] = {}           # the folders that are being read, each with its turn
        self._turn = 0
        self._late: set[str] = set()                 # the folders that take longer than a second
        self._again: set[str] = set()                # the folders that something changed in
        self._read_at = 0.0                          # when that was read the last time
        self._no_row: set[str] = set()               # what find() looked for, and what has no row (a pipe)
        self._found.connect(self._read_done, Qt.ConnectionType.QueuedConnection)
        self._back.connect(self._drive_is_back, Qt.ConnectionType.QueuedConnection)
        self._watch = FolderWatch(self)
        self._watch.changed.connect(self._changed)
        self._pause = self._timer(20, self._read_again)
        self._wait = self._timer(1000, self._no_answer)

    def _timer(self, ms: int, then: Callable[[], None]) -> QTimer:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(ms)
        timer.timeout.connect(then)
        return timer

    # ------------------------------------------------------------ reading
    def setRootPath(self, path: str) -> QModelIndex:  # noqa: N802
        """Open this folder, or read it again. With a drive that works its rows are there when this returns, so nothing flickers.
        "": let go of the one that is open."""
        if path != self._root:
            self.removeRows(0, self.rowCount())
            for known in (self._items, self._rows, self._reading, self._late, self._no_row):   # (last: a view can still ask for a folder)
                known.clear()
            self._root = path
            self._watch.keep(())
            if path:
                self.appendRow(self._item(path, Row(os.path.basename(path) or path, FOLDER, 0)))
        if not path:
            return QModelIndex()
        for folder in self._rows.keys() - {path}:   # (open in the columns)
            self._read(folder)
        self._read(path, wait=PATIENCE)
        return self._items[path].index()

    def _read(self, folder: str, wait: float = 0, patience: float = 0.05) -> None:
        self._turn += 1
        if self._turn == 1:
            listen(self._back.emit)
        turn = self._reading[folder] = self._turn
        found, ready, watch, before = [], threading.Event(), self._watch, self._rows.get(folder, {})
        watch.start()

        def work(answer=self._found) -> None:
            watch.add(folder)   # (first: nothing that changes from now on is missed)
            found.append(read_folder(folder, patience, before))
            ready.set()
            with contextlib.suppress(RuntimeError):   # the window is gone
                answer.emit(folder, found[0], turn)

        threading.Thread(target=work, daemon=True, name="bugos-folder").start()
        if wait and ready.wait(wait):
            self._read_done(folder, found[0], turn)
        else:
            self._wait.start()

    def _read_done(self, folder: str, rows: dict[str, Row], turn: int) -> None:
        self._watch.keep(self._rows.keys() | self._reading.keys())
        if self._reading.get(folder) != turn:   # (we have it, a newer look is on its way, or you are somewhere else)
            return
        del self._reading[folder]
        self._late.discard(folder)
        self._put(folder, rows)
        if any(row.kind.startswith(ASKED) for row in rows.values()):
            self._wait.start()
        self.directoryLoaded.emit(folder)

    def _no_answer(self) -> None:
        """A second later: what has no answer by now is on a drive that does not respond."""
        for folder, rows in list(self._rows.items()):
            self._put(folder, {name: replace(row, kind=row.kind.replace(ASKED, SILENT)) for name, row in rows.items()})
        late = self._reading.keys() - self._rows.keys() - self._late
        if late:
            self._late |= late
            self.slow.emit()

    def _drive_is_back(self) -> None:
        for folder, rows in list(self._rows.items()):
            if any(row.kind.startswith((ASKED, SILENT)) for row in rows.values()):
                self._read(folder, patience=5)

    def _changed(self, folder: str) -> None:
        self._again.add(folder)
        if not self._pause.isActive():   # (at once, but not all the time during a big copy)
            self._pause.start(20 if time.monotonic() - self._read_at > 0.5 else 250)

    def _read_again(self) -> None:
        self._read_at = time.monotonic()
        busy = self._again & self._reading.keys()
        for folder in self._again & (self._rows.keys() - busy):
            self._read(folder)
        self._again = busy
        if busy:
            self._pause.start(250)

    def loading(self, folder: str, slow: bool = False) -> bool:
        """Is the first look in this folder not ready yet? slow: and does it take longer than a second already?"""
        return folder in (self._late if slow else self._reading.keys() - self._rows.keys())

    # ------------------------------------------------------------ rows
    def _put(self, folder: str, rows: dict[str, Row]) -> None:
        """Only what is new, gone or different: what you chose stays chosen."""
        before, self._rows[folder] = self._rows.get(folder, {}), rows
        parent, new = self._items[folder], []
        for name in before:
            path = os.path.join(folder, name)
            if path in self._items and name not in rows:
                self._forget(path)
                parent.removeRow(self._items.pop(path).row())
        for name, row in rows.items():
            path = os.path.join(folder, name)
            item = self._items.get(path)
            if item is None:
                new.append(self._item(path, row))
            elif before.get(name) != row:
                if row.kind != FOLDER:
                    self._forget(path)
                    item.removeRows(0, item.rowCount())
                item.setData(row, _ROW_ROL)
                self.dataChanged.emit(item.index(), item.index().siblingAtColumn(3))
        if new:
            self._add(parent, new)

    def _add(self, parent: QStandardItem, new: list[QStandardItem]) -> None:
        parent.appendRows(new)

    def _item(self, path: str, row: Row) -> QStandardItem:
        item = self._items[path] = QStandardItem(row.name)
        item.setColumnCount(4)
        item.setData(path, PAD_ROL)
        item.setData(row, _ROW_ROL)
        return item

    def _forget(self, folder: str) -> None:
        """This folder is not open any more, nor is what was open in it."""
        for path in [p for p in {**self._rows, **self._reading} if p == folder or p.startswith(folder + "/")]:
            for name in self._rows.pop(path, ()):
                self._items.pop(os.path.join(path, name), None)
            self._reading.pop(path, None)

    # ------------------------------------------------------------ the calls of QFileSystemModel
    def find(self, path: str, column: int = 0) -> QModelIndex:
        """QFileSystemModel.index(path, column). It can be so new that we did not see it yet."""
        folder = os.path.dirname(path)
        if path not in self._items and folder in self._rows and path not in self._no_row and is_there(path):
            self._no_row.add(path)   # (first: who hears that the folder was read can look for it again)
            self._read(folder, wait=PATIENCE)
            if path in self._items or folder in self._reading:
                self._no_row.discard(path)
        item = self._items.get(path)
        return item.index().siblingAtColumn(column) if item else QModelIndex()

    def _row_of(self, index: QModelIndex) -> Row:
        return index.siblingAtColumn(0).data(_ROW_ROL) or Row("", "")

    @staticmethod
    def _row_in(item: QStandardItem) -> Row:
        return item.data(_ROW_ROL)

    def rootPath(self) -> str:  # noqa: N802
        return self._root

    def kind(self, index: QModelIndex) -> str:
        return self._row_of(index).kind

    def isDir(self, index: QModelIndex) -> bool:  # noqa: N802
        return self.kind(index) == FOLDER

    def filePath(self, index: QModelIndex) -> str:  # noqa: N802
        return index.siblingAtColumn(0).data(PAD_ROL) or ""

    def fileName(self, index: QModelIndex) -> str:  # noqa: N802
        return self._row_of(index).name

    def size(self, index: QModelIndex) -> int:
        return self._row_of(index).size

    def type(self, index: QModelIndex) -> str:
        return self._row_of(index).type

    def lastModified(self, index: QModelIndex) -> QDateTime:  # noqa: N802
        changed = self._row_of(index).time
        return QDateTime() if changed is None else QDateTime.fromMSecsSinceEpoch(changed // 1_000_000)

    def hasChildren(self, parent: QModelIndex = QModelIndex()) -> bool:  # noqa: N802,B008
        return not parent.isValid() or parent.column() == 0 and self.isDir(parent)

    def canFetchMore(self, parent: QModelIndex) -> bool:  # noqa: N802
        return parent.isValid() and self.isDir(parent) and self.filePath(parent) not in self._rows.keys() | self._reading.keys()

    def fetchMore(self, parent: QModelIndex) -> None:  # noqa: N802
        self._read(self.filePath(parent))

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDragEnabled

    def mimeTypes(self) -> list[str]:  # noqa: N802
        return ["text/uri-list"]

    def mimeData(self, indexes):  # noqa: N802
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(self.filePath(i)) for i in indexes if i.column() == 0])
        return data


class Folders(QObject):
    """Who reads the folders of a window: Qt, or OwnRows as long as a drive is open that can be silent."""

    directoryLoaded = Signal(str)
    slow = Signal()       # nothing after a second (see loading)
    switched = Signal()   # it is the other one now

    def __init__(self, qt: QFileSystemModel, parent: QObject, only_folders: bool = False):
        super().__init__(parent)
        self.qt, self.own = qt, OwnRows(self)
        qt.setFilter(folder_filter(only_folders))
        self.files, self._near = qt, places()   # files: the model that has the folder that is open now
        for model in (self.qt, self.own):
            model.directoryLoaded.connect(self.directoryLoaded)
        self.own.slow.connect(self.slow)

    def open(self, folder: str) -> QModelIndex:
        """QFileSystemModel.setRootPath()"""
        self._near = places()
        files = self.own if self._near else self.qt
        if files is not self.files:
            self.files.setRootPath("")   # (it keeps an eye on the folder that it has open)
            self.files = files
            self.switched.emit()
        return files.setRootPath(folder)

    def not_for_qt(self, folder: str) -> bool:
        """Was a drive opened since, and does this folder lead to it? Then Qt may not read it any more: open it again."""
        before, self._near = self._near, places()
        return before != self._near and self.files is self.qt and bool(self._near) and leads_away(folder)

    def read_again(self) -> None:
        """The next open() reads the folder again, also when it is the one that is open."""
        if self.files is self.qt:   # (Qt does that only when it was somewhere else in between)
            self.qt.setRootPath("")

    def find(self, path: str, column: int = 0) -> QModelIndex:
        """QFileSystemModel.index(path, column)"""
        return self.own.find(path, column) if self.files is self.own else self.qt.index(path, column)

    def loading(self, folder: str | Path, slow: bool = False) -> bool:
        """See OwnRows.loading. (Qt does not say.)"""
        return self.files is self.own and self.own.loading(str(folder), slow)


# ================================================================ the window ===

class WaitsForDrives:
    """For a window that shows files: what to do with something on a drive that does not answer. The window never stands still for it. And with
    the folder that is open, when that goes away."""

    reader: Reader
    _wait_turn: object = None     # what we are waiting for
    _second_time: bool = False    # the drive answered, and we do now what you asked before
    in_folder = True              # (Files also shows the trash, the drives and the top of a drive)
    _open_one: tuple = ()         # the folder that is open: its path, its drive and its number on that drive

    def look_if_there(self, _read: str = "") -> None:
        """Another program can give the folder that is open another name, throw it away, or put another one in its place. Qt goes on showing what was
        in it. Call this when it opens, when it was read, every few seconds and when you come back to the window."""
        if not self.in_folder:
            return
        folder, before, found = self.huidig, self._open_one, ask(self.huidig)
        if isinstance(found, os.stat_result):
            self._open_one = (folder, found.st_dev, found.st_ino)
            if before[:1] == (folder,) and before != self._open_one:
                self.ververs()
        elif isinstance(found, (FileNotFoundError, NotADirectoryError)):
            if before == (folder, None):   # it was gone the last time already
                self._leave(folder)
            else:                          # a program that writes it anew takes it away for a moment
                self._open_one = (folder, None)
                QTimer.singleShot(300, self, self.look_if_there)

    def _leave(self, folder: Path) -> None:
        """To the nearest one above it that is there. When its drive is gone the list of drives says so (vul_zijbalk)."""
        drive = schijf_van(folder, self.lijst_schijven)
        if drive is None or is_folder(drive.wortel):
            self.ga_naar(next(above for above in folder.parents if is_folder(above)), geschiedenis=False)
            self.melding.toon(gone_text(folder))

    def not_answering(self, paths: Sequence[Path], again: Callable[[list[Path]], None] | None = None, itself: bool = False) -> list[Path]:
        """Those that the window cannot go on with, because their drive does not answer; it says so. A drive can also be asleep: again(those)
        when it wakes up and you did not go on with something else. itself: see bugos_files_silent."""
        self.stop_waiting()
        away = silent(paths, itself)
        if not away:
            return []
        asleep = [p for p in away if 0 < silent_for(p, itself) < SLEEPS]
        if not asleep or self._second_time:   # (it said itself that it is gone, or it had its time)
            self.melding.toon(silent_text(away), "let_op")
            return away
        turn = self._wait_turn = object()
        here = self.plek_nu()
        self.melding.toon(waiting_text(), seconden=0)

        def then(answers: bool) -> None:
            if self._wait_turn is not turn:
                return
            self.stop_waiting()
            if self.plek_nu() != here:
                return
            if not answers:
                self.melding.toon(silent_text(away), "let_op")
            elif again is not None:
                self._second_time = True
                try:
                    again(away)
                finally:
                    self._second_time = False

        self.reader.ask(lambda: all(answers_within(p, SLEEPS, itself) for p in asleep), then)
        return away

    def waits(self) -> bool:
        return self._wait_turn is not None

    def stop_waiting(self) -> None:
        if self.waits():
            self._wait_turn = None
            if self.melding.tekst.text() == waiting_text():
                self.melding.hide()
