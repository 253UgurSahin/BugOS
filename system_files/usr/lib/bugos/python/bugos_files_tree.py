"""BugOS: a folder as a tree, for a window that is not Files: the explorer of the Text editor, and what is in a backup.

The folders are read in threads (OwnRows), so a drive that does not answer never holds up the window (B684). What a shortcut in the folder
leads to on such a drive is grey and says why. Shortcuts that lead nowhere are left out, as are hidden files.
"""

from __future__ import annotations

import functools
import os
from bisect import bisect
from collections.abc import Callable
from pathlib import Path

import bugos_pictures
from bugos_base import visible_name
from bugos_files_links import FILE, FOLDER, NOWHERE, folder_look, silent_text, waiting_text
from bugos_files_rows import PATIENCE, OwnRows, Row, mime_of
from bugos_files_silent import ask, no_answer
from bugos_ui import K, platte_tip
from PySide6.QtCore import QCollator, QModelIndex, QObject, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QStandardItem
from PySide6.QtWidgets import QTreeView


@functools.cache
def _type_icon(name: str, generic: str) -> QIcon:   # (an app can bring one along)
    return bugos_pictures.icon(name) or bugos_pictures.icon(generic)


def file_icon(name: str, folder: bool) -> QIcon:
    """The icon that a file with this name has in every program."""
    if folder:
        return QIcon.fromTheme("folder")
    kind = mime_of(name, look=False)
    return _type_icon(kind.iconName(), kind.genericIconName())


class FileTree(OwnRows):
    """Folders first, and 'part 2' before 'part 10'."""

    trouble = Signal(str)    # why nothing of the folder is there: its drive does not answer. "": it was read.

    def __init__(self, view: QTreeView, icon: Callable[[str, bool], QIcon] = file_icon,
                 leave_out: Callable[[str], bool] = lambda _path: False):
        """icon(name, is it a folder). leave_out(path): not one of your files."""
        super().__init__(view)
        self._view, self._icon, self._leave_out = view, icon, leave_out
        self._order = QCollator()
        self._order.setNumericMode(True)
        self._order.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._sought = ""                     # see choose()
        self.slow.connect(self._say)
        self.directoryLoaded.connect(self._was_read)
        view.setModel(self)
        view.setHeaderHidden(True)
        for column in (1, 2, 3):              # only the name: a size, a kind and a date make it busy
            view.hideColumn(column)

    def open(self, folder: Path | str) -> None:
        """Show this folder ("": none). Its files are there when this returns, unless its drive takes longer."""
        self._sought = ""
        self._view.setRootIndex(self.setRootPath(str(folder)))

    def look_again(self) -> None:
        """For when you come back to the window: its drive said that it is gone. Is it there now?"""
        root = self.rootPath()
        if root and not self._rows.get(root) and not self.loading(root):
            self._read(root, wait=PATIENCE)

    def _drive_is_back(self) -> None:
        super()._drive_is_back()
        self.look_again()

    def choose(self, path: Path | None) -> None:
        """Choose this file in the tree, as soon as the folders on the way to it are read."""
        self._sought = str(path or "")
        self._look()

    def _look(self) -> None:
        folder = self.rootPath()
        if not self._sought.startswith(os.path.join(folder, "")) or not folder:
            return
        for part in Path(self._sought).relative_to(folder).parts:
            folder = os.path.join(folder, part)
            item = self._items.get(folder)
            if item is None:
                return                        # (being read, or not there: it can still come)
            index = item.index()
            if folder != self._sought and self.canFetchMore(index):
                self.fetchMore(index)
        self._sought = ""
        self._view.setCurrentIndex(index)
        self._view.scrollTo(index)

    def _was_read(self, folder: str) -> None:
        if folder == self.rootPath():
            self._say()
        self._look()

    def _say(self) -> None:
        root = self.rootPath()
        if self.loading(root, slow=True):
            self.trouble.emit(waiting_text())
        else:
            self.trouble.emit(silent_text([root]) if not self._rows.get(root) and no_answer(ask(root)) else "")

    # ------------------------------------------------------------ the rows, in order
    def _put(self, folder: str, rows: dict[str, Row]) -> None:
        rows = {name: row for name, row in rows.items()
                if row.kind != NOWHERE and not name.startswith(".") and not self._leave_out(os.path.join(folder, name))}
        for name, row in list(self._rows.get(folder, {}).items()):
            if name in rows and folder_look(row.kind) != folder_look(rows[name].kind):      # (it gets another place)
                super()._put(folder, {n: r for n, r in self._rows[folder].items() if n != name})
        super()._put(folder, rows)

    def _add(self, parent: QStandardItem, new: list[QStandardItem]) -> None:
        keys = [self._key(parent.child(i)) for i in range(parent.rowCount())]
        new.sort(key=self._key)
        if not keys:
            parent.appendRows(new)
            return
        for item in new:
            key = self._key(item)
            at = bisect(keys, key)
            keys.insert(at, key)
            parent.insertRow(at, item)

    def _key(self, item: QStandardItem) -> tuple:
        row = self._row_in(item)
        return not folder_look(row.kind), self._order.sortKey(row.name)

    def _off(self, index: QModelIndex) -> bool:
        """What nobody can open now: it is on a drive that does not answer."""
        return self.kind(index) not in (FILE, FOLDER, "")

    def flags(self, index: QModelIndex):
        if self._off(index) or not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            return visible_name(self.fileName(index))
        if role == Qt.ItemDataRole.DecorationRole:
            return self._icon(self.fileName(index), folder_look(self.kind(index)))
        if role == Qt.ItemDataRole.ToolTipRole:
            return platte_tip(silent_text([self.filePath(index)]) if self._off(index) else "")
        if role == Qt.ItemDataRole.ForegroundRole:
            return QColor(K["text_off"]) if self._off(index) else None
        return super().data(index, role)
