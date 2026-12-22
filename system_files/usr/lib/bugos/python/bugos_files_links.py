"""BugOS Files: shortcuts (symbolic links) that lead nowhere.

A shortcut can point to something that is gone (the stick is out, the folder has another name now) or to itself. Qt leaves those out of
every list without a word: a folder with only such shortcuts said that it was empty, and nobody could see or delete them (B630). Files
shows them with a mark. Open says what is wrong, Properties where they point to, and everything else works on the shortcut itself.
"""

from __future__ import annotations

import errno
import os
from pathlib import Path

from bugos_base import visible_name
from bugos_ui import LIJN, t
from bugos_files_plekken import PAD_ROL
from PySide6.QtCore import QDir, QModelIndex, Qt

LIJN.setdefault("link-off", '<path d="M9 17H7A5 5 0 0 1 7 7h2M15 7h2a5 5 0 0 1 0 10h-2M5 20 19 4"/>')

# What a row is. The model knows it from reading the folder; asking the drive again at every paint could wait for that drive.
KIND_ROL = int(Qt.ItemDataRole.UserRole) + 60
FOLDER, FILE, NOWHERE = "folder", "file", "nowhere"


def folder_filter(hidden: bool) -> QDir.Filter:
    """What Files shows of a folder. System: Qt counts shortcuts that lead nowhere among those, with the pipes and sockets of programs
    (which Files does not show, see special_file)."""
    show = QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot | QDir.Filter.System
    return show | QDir.Filter.Hidden if hidden else show


def special_file(model, index: QModelIndex) -> bool:
    """A pipe, a socket or a device: Qt has no size for those, and they do exist."""
    return model.size(index) < 0 and model.fileInfo(index).exists()


def row_kind(model, index: QModelIndex) -> str:
    """What this row of a QFileSystemModel is. (No size: a shortcut that leads nowhere, or a special_file, but those are no rows.)"""
    return FOLDER if model.isDir(index) else FILE if model.size(index) >= 0 else NOWHERE


def item_kind(index: QModelIndex) -> str:
    """The same for a row of any view of Files. The trash and the levels of the System drive have models of their own."""
    kind = index.data(KIND_ROL)
    if kind:
        return kind
    path = index.data(PAD_ROL) or ""
    return FOLDER if path.startswith("::") or os.path.isdir(path) else FILE


def target_of(path: str | Path) -> str:
    """The full path of what this shortcut points to, "" when it is no shortcut."""
    try:
        return os.path.normpath(os.path.join(os.path.dirname(path), os.readlink(path)))
    except OSError:
        return ""


def broken_name() -> str:
    return t("Kapotte snelkoppeling", "Broken shortcut")


def broken_tip(path: str | Path) -> str:
    """The words with the mark: for the mouse on it, for a screen reader and in the preview."""
    return visible_name(t("Kapotte snelkoppeling naar {target}", "Broken shortcut to {target}").format(target=target_of(path)))


def why_nowhere(path: str | Path) -> str:
    """What is wrong with this shortcut, as a sentence. "": it leads somewhere, or it is no shortcut."""
    name = os.path.basename(path)
    try:
        os.stat(path)
    except OSError as e:
        if not os.path.islink(path):
            return ""
        if e.errno == errno.ELOOP:
            return t("'{name}' verwijst naar zichzelf.", "'{name}' points to itself.").format(name=name)
        if e.errno == errno.EACCES:
            return t("'{name}' verwijst naar iets waar je niet bij mag.", "'{name}' points to something you may not open.").format(name=name)
        return t("'{name}' verwijst naar iets dat er niet meer is.", "'{name}' points to something that is no longer there.").format(name=name)
    return ""


def nowhere_text(reasons: list[str]) -> str:
    """The message when you open them: what is wrong with one (why_nowhere), or how many there are."""
    return reasons[0] if len(reasons) == 1 else t(
        "{n} snelkoppelingen verwijzen naar iets dat er niet is.", "{n} shortcuts point to something that is not there.").format(n=len(reasons))
