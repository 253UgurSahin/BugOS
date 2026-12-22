"""Files: App data in your home folder, the place of AppData in Windows (Beta).

Apps keep their settings, saves and caches in hidden folders (~/.config, ~/.local/share, ~/.cache). Someone coming
from Windows looks for them in AppData, so the home folder's own listing has one extra folder 'App data' that holds:

  Settings      ~/.config         (XDG_CONFIG_HOME), what Windows keeps in AppData\\Roaming (%APPDATA%)
  Data          ~/.local/share    (XDG_DATA_HOME), AppData\\Local (%LOCALAPPDATA%)
  Cache         ~/.cache          (XDG_CACHE_HOME), AppData\\Local\\Temp (%TEMP%)
  Flatpak apps  ~/.var/app        the data of apps from the Store (only when it is there)

It is shown with hidden files on and off. App data exists only in Files: nothing on disk is made or moved. Each
folder in it is the real folder, and the path reads 'Home / App data / Settings / discord' for ~/.config/discord. Up
from ~/.config goes to App data, Up from App data goes to the home folder. The Windows names (%APPDATA%,
C:\\Users\\<you>\\AppData\\Roaming, ...) lead here from the address bar (bugos_files_windows_paths).

A folder that is not there is left out, with a line in the journal (journalctl -t bugos-files), never on screen.

AppDataProxy puts the App data row in the home folder: it sits between Files' QFileSystemModel and its Sorteerder
and passes every other row through unchanged. While a drive is open that can be silent, OwnRows (bugos_files_rows) takes
the place of the QFileSystemModel.
"""

from __future__ import annotations

import functools
import os
from dataclasses import dataclass
from pathlib import Path

from bugos_ui import t
from bugos_files_links import FOLDER, row_kind
from bugos_files_plekken import PAD_ROL, thuis, zit_in
from bugos_files_rows import OwnRows
from bugos_files_silent import is_folder, places, real
from PySide6.QtCore import QDateTime, QIdentityProxyModel, QModelIndex, QObject, QPersistentModelIndex, Qt, Signal
from PySide6.QtGui import QAbstractFileIconProvider
from PySide6.QtWidgets import QFileSystemModel


# The App data level as a place: in the Back/Forward history and as the folder behind its piece of the path. Never a
# real path (it is not absolute), like bugos_files_drive.DRIVE.
APPDATA = Path("::appdata")


@dataclass(frozen=True)
class AppDataFolder:
    key: str     # settings, data, cache, flatpak
    name: str    # what Files shows ('Settings')
    path: Path   # the real folder (resolved)


def is_appdata(pad) -> bool:
    """Is this the App data level (and not a real folder)?"""
    return pad is not None and str(pad) == str(APPDATA)


def appdata_name() -> str:
    return t("App-gegevens", "App data")


@functools.lru_cache(maxsize=None)
def _journal_once(line: str) -> None:
    """One line in the journal (identifier bugos-files), once per window process (as in bugos_files_drive)."""
    try:
        import syslog
        syslog.openlog("bugos-files", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_NOTICE, line)
    except OSError:
        pass


def _xdg(variable: str, default: str) -> Path:
    value = os.environ.get(variable, "")
    return Path(value) if value and os.path.isabs(value) else thuis() / default


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share")


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache")


def flatpak_dir() -> Path:
    return thuis() / ".var" / "app"


def _real_dir(pad: Path) -> Path | None:
    try:
        echt = real(pad)
    except OSError:
        return None
    return echt if is_folder(echt) else None


def appdata_folders() -> list[AppDataFolder]:
    """The folders in App data that exist here, by name like any folder."""
    uit: list[AppDataFolder] = []
    for key, naam, pad in (("settings", t("Instellingen", "Settings"), config_dir()),
                           ("data", t("Gegevens", "Data"), data_dir()),
                           ("cache", t("Cache", "Cache"), cache_dir()),
                           ("flatpak", t("Flatpak-apps", "Flatpak apps"), flatpak_dir())):
        echt = _real_dir(pad)
        if echt is None:
            _journal_once(f"App data: {key} folder {pad} is missing, so it is not shown")
            continue
        uit.append(AppDataFolder(key, naam, echt))
    return sorted(uit, key=lambda f: f.name.casefold())


def appdata_folder_of(pad: Path) -> AppDataFolder | None:
    """The folder of App data that holds this path (the deepest wins), or None when it is not in App data."""
    beste = None
    for f in appdata_folders():
        if (pad == f.path or zit_in(pad, f.path)) and (beste is None or len(str(f.path)) > len(str(beste.path))):
            beste = f
    return beste


def appdata_parent(pad: Path) -> Path | None:
    """Up from the top of Settings, Data, Cache or Flatpak apps: App data. None for any other folder."""
    try:
        echt = real(pad)
    except OSError:
        return None
    return APPDATA if any(echt == f.path for f in appdata_folders()) else None


def appdata_title(pad: Path) -> str | None:
    """The name of this folder when it is one of App data ('Settings' for ~/.config), for the window title."""
    try:
        echt = real(pad)
    except OSError:
        return None
    return next((f.name for f in appdata_folders() if echt == f.path), None)


def beta_chip():
    """The 'Beta' pill after the path on the App data level: bugos_files_drive's pill, with its own tip."""
    from bugos_files_drive import beta_chip as drive_beta_chip
    chip = drive_beta_chip()
    chip.setToolTip(t("Nieuw in Bestanden: de instellingen, gegevens en cache van je apps op één plek",
                      "New in Files: the settings, data and cache of your apps in one place"))
    return chip


# ======================================================================= the model ===

@functools.lru_cache(maxsize=4)
def _home_paths(home: str) -> frozenset[str]:
    """The home folder as Files may have opened it: as it is set, and with links resolved (/home is a link to
    /var/home on Fedora Atomic)."""
    return frozenset({home, os.path.realpath(home)})


_VIRTUAL_ID = 1   # internalId of the App data row; a QFileSystemModel index carries a node pointer, never 1
_FILE_NAME_ROLE = int(QFileSystemModel.Roles.FileNameRole)
_to_files = QIdentityProxyModel.mapToSource   # the C++ mapping, for an index that is not the App data row


class AppDataProxy(QIdentityProxyModel):
    """Files' QFileSystemModel with one extra row in the home folder: App data (after the real rows; the Sorteerder
    puts it among the folders). The QFileSystemModel calls Files makes (index(path), setRootPath, filePath, isDir,
    ...) work on this model too, on its own indexes.

    files: the model that has the folder that is open now, Qt's or OwnRows."""

    directoryLoaded = Signal(str)
    not_for_qt = Signal(str)   # you opened this folder in the columns, and OwnRows has to read it by now

    def __init__(self, files: QFileSystemModel, parent: QObject | None = None):
        super().__init__(parent)
        self.qt, self.own = files, OwnRows(self)
        for model in (self.qt, self.own):
            model.directoryLoaded.connect(self.directoryLoaded)
        self._use(self.qt)

    def _use(self, files) -> None:
        self.files = files
        self._home = QPersistentModelIndex()    # the home folder in `files`, once seen
        self._other = QPersistentModelIndex()   # the last other folder asked about (most calls are for one folder)
        self.setSourceModel(files)

    # ------------------------------------------------------------ the App data row
    def is_virtual(self, index: QModelIndex) -> bool:
        return index.internalId() == _VIRTUAL_ID and index.model() is self   # (an invalid index has id 0)

    def _is_home(self, source: QModelIndex) -> bool:
        if not source.isValid() or source.column() != 0:
            return False
        if self._home == source:
            return True
        if self._other == source:
            return False
        if self.files.filePath(source) not in _home_paths(str(thuis())):
            self._other = QPersistentModelIndex(source)
            return False
        self._home = QPersistentModelIndex(source)
        return True

    def _virtual_row(self, source_parent: QModelIndex) -> int:
        """The row of App data under this folder of `files`, or -1 when it has none (any folder but home)."""
        return self.files.rowCount(source_parent) if self._is_home(source_parent) else -1

    # ------------------------------------------------------------ QAbstractItemModel
    # Every call checks for the App data row first, then goes straight to `files` through the C++ mapping
    # (_to_files): a folder with thousands of files is sorted with many of these calls, so none of them takes a
    # second trip through Python.
    def mapToSource(self, index: QModelIndex) -> QModelIndex:  # noqa: N802
        if index.internalId() == _VIRTUAL_ID and index.model() is self:
            return QModelIndex()   # no row in `files`: never hand its index to the QFileSystemModel
        return _to_files(self, index)

    def index(self, row, column=0, parent=None) -> QModelIndex:
        if type(row) is str:   # QFileSystemModel.index(path, column=0)
            return self.mapFromSource(self.own.find(row, column) if self.files is self.own else self.files.index(row, column))
        if parent is None:
            parent = QModelIndex()
        elif parent.internalId() == _VIRTUAL_ID:
            return QModelIndex()   # App data has no rows of its own
        source_parent = _to_files(self, parent)
        if source_parent != self._other and 0 <= column < 4 and row == self._virtual_row(source_parent):
            return self.createIndex(row, column, _VIRTUAL_ID)
        return self.mapFromSource(self.files.index(row, column, source_parent))

    def split(self, index: QModelIndex) -> QModelIndex | None:
        """The index in `files` for this row, or None for the App data row (for the Sorteerder: comparing on
        `files` itself is several times faster in a folder with thousands of files)."""
        return None if index.internalId() == _VIRTUAL_ID else _to_files(self, index)

    def parent(self, child: QModelIndex | None = None):
        if child is None:
            return QObject.parent(self)
        if self.is_virtual(child):
            return self.mapFromSource(QModelIndex(self._home))
        return self.mapFromSource(_to_files(self, child).parent())

    def sibling(self, row: int, column: int, index: QModelIndex) -> QModelIndex:
        if self.is_virtual(index):
            return self.index(row, column, self.parent(index))
        return self.mapFromSource(self.files.sibling(row, column, _to_files(self, index)))

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802,B008
        if self.is_virtual(parent):
            return 0
        source = _to_files(self, parent)
        return self.files.rowCount(source) + (1 if self._is_home(source) else 0)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802,B008
        return self.files.columnCount() if self.is_virtual(parent) else self.files.columnCount(_to_files(self, parent))

    def hasChildren(self, parent: QModelIndex = QModelIndex()) -> bool:  # noqa: N802,B008
        return False if self.is_virtual(parent) else self.files.hasChildren(_to_files(self, parent))

    def canFetchMore(self, parent: QModelIndex) -> bool:  # noqa: N802
        return False if self.is_virtual(parent) else self.files.canFetchMore(_to_files(self, parent))

    def fetchMore(self, parent: QModelIndex) -> None:  # noqa: N802
        if self.is_virtual(parent):
            return
        source = _to_files(self, parent)
        if self.files is self.qt and places():
            self.not_for_qt.emit(self.qt.filePath(source))
        else:
            self.files.fetchMore(source)

    def flags(self, index: QModelIndex):
        if self.is_virtual(index):
            # Open it, choose it; never drag, rename or drop on it (it is no folder on disk).
            return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        return self.files.flags(_to_files(self, index))

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if index.internalId() != _VIRTUAL_ID or index.model() is not self:
            return self.files.data(_to_files(self, index), role)
        if index.column() == 0:
            if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole, Qt.ItemDataRole.AccessibleTextRole,
                        _FILE_NAME_ROLE):
                return appdata_name()
            if role == PAD_ROL:
                return str(APPDATA)
            if role == Qt.ItemDataRole.DecorationRole:
                return self.qt.iconProvider().icon(QAbstractFileIconProvider.IconType.Folder)
        return None

    def mimeData(self, indexes):  # noqa: N802
        echt = [i for i in indexes if not self.is_virtual(i)]
        return super().mimeData(echt) if echt else None

    # ------------------------------------------------------------ the QFileSystemModel calls Files makes
    def setRootPath(self, pad: str) -> QModelIndex:  # noqa: N802
        files = self.own if places() else self.qt
        if files is not self.files:
            self.files.setRootPath("")   # (it keeps an eye on the folder that it has open)
            self._use(files)
        return self.mapFromSource(self.files.setRootPath(pad))

    def read_again(self) -> None:
        """The next setRootPath reads the folder again, also when it is the one that is open."""
        if self.files is self.qt:   # (Qt does that only when it was somewhere else in between)
            self.qt.setRootPath("")

    def rootPath(self) -> str:  # noqa: N802
        return self.files.rootPath()

    def setFilter(self, filters) -> None:  # noqa: N802
        self.qt.setFilter(filters)
        self.own.setFilter(filters)

    def filter(self):
        return self.files.filter()

    def setReadOnly(self, aan: bool) -> None:  # noqa: N802
        self.qt.setReadOnly(aan)

    def loading(self, pad: Path, slow: bool = False) -> bool:
        """See OwnRows.loading. (Qt does not say.)"""
        return self.files is self.own and self.own.loading(str(pad), slow)

    def kind(self, index: QModelIndex) -> str:
        """See bugos_files_links.row_kind."""
        return FOLDER if self.is_virtual(index) else row_kind(self.files, _to_files(self, index))

    def filePath(self, index: QModelIndex) -> str:  # noqa: N802
        return str(APPDATA) if self.is_virtual(index) else self.files.filePath(_to_files(self, index))

    def fileName(self, index: QModelIndex) -> str:  # noqa: N802
        return appdata_name() if self.is_virtual(index) else self.files.fileName(_to_files(self, index))

    def isDir(self, index: QModelIndex) -> bool:  # noqa: N802
        return True if self.is_virtual(index) else self.files.isDir(_to_files(self, index))

    def size(self, index: QModelIndex) -> int:
        return 0 if self.is_virtual(index) else self.files.size(_to_files(self, index))

    def type(self, index: QModelIndex) -> str:
        return t("Bestandsmap", "File folder") if self.is_virtual(index) else self.files.type(_to_files(self, index))

    def lastModified(self, index: QModelIndex) -> QDateTime:  # noqa: N802
        return QDateTime() if self.is_virtual(index) else self.files.lastModified(_to_files(self, index))
