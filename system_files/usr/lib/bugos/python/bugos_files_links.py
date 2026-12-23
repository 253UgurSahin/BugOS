"""BugOS Files: shortcuts (symbolic links) that lead nowhere, and what is on a drive that does not answer.

A shortcut can point to something that is gone (the stick is out, the folder has another name now) or to itself. Qt leaves those out of
every list without a word: a folder with only such shortcuts said that it was empty, and nobody could see or delete them (B630). Files
shows them with a mark. Open says what is wrong, Properties where they point to, and everything else works on the shortcut itself.
What is on a drive that does not answer (bugos_files_silent) has a mark too: nobody can say now what it is.
"""

from __future__ import annotations

import errno
import os
from collections.abc import Collection
from pathlib import Path

from bugos_base import visible_name
from bugos_ui import LIJN, t
from bugos_files_plekken import PAD_ROL
from bugos_files_silent import ask, is_folder, no_answer
from PySide6.QtCore import QDir, QModelIndex, Qt

LIJN.setdefault("link-off", '<path d="M9 17H7A5 5 0 0 1 7 7h2M15 7h2a5 5 0 0 1 0 10h-2M5 20 19 4"/>')

# What a row is. The model knows it from reading the folder; asking the drive again at every paint could wait for that drive.
KIND_ROL = int(Qt.ItemDataRole.UserRole) + 60
FOLDER, FILE, NOWHERE = "folder", "file", "nowhere"
ASKED, SILENT = "asked", "silent"   # no answer yet, and a drive that does not answer; "asked folder" when it most likely is a folder


def folder_filter(only_folders: bool = False) -> QDir.Filter:
    """What Files reads of a folder. System: Qt counts shortcuts that lead nowhere among those, with the pipes and sockets of programs
    (which Files does not show, see row_kind). Hidden: Files leaves those out itself (Sorteerder), because Qt goes on showing a hidden folder
    that was open once."""
    return QDir.Filter.NoDotAndDotDot | QDir.Filter.Hidden | (QDir.Filter.AllDirs if only_folders
                                                              else QDir.Filter.AllEntries | QDir.Filter.System)


def row_kind(model, index: QModelIndex) -> str:
    """What this row of a QFileSystemModel (or AppDataProxy, which can have another one) is; "" for what Files does not show."""
    if hasattr(model, "kind"):
        return model.kind(index)
    if model.isDir(index):
        return FOLDER
    if model.size(index) >= 0:
        return FILE
    info = model.fileInfo(index)   # (Qt has no size for a pipe, a socket, a device and what you may not look at)
    return "" if info.exists() else NOWHERE if info.isSymLink() else FILE


def folder_look(kind: str) -> bool:
    """Is it drawn, and sorted, as a folder?"""
    return kind.endswith(FOLDER)


def item_kind(index: QModelIndex) -> str:
    """The same for a row of any view of Files. The trash and the levels of the System drive have models of their own."""
    kind = index.data(KIND_ROL)
    if kind:
        return kind
    path = index.data(PAD_ROL) or ""
    return FOLDER if path.startswith("::") or is_folder(path) else FILE


def target_of(path: str | Path) -> str:
    """The full path of what this shortcut points to, "" when it is no shortcut."""
    target = ask(path, os.readlink, itself=True)
    return os.path.normpath(os.path.join(os.path.dirname(path), target)) if isinstance(target, str) else ""


def broken_name() -> str:
    return t("Kapotte snelkoppeling", "Broken shortcut")


def broken_tip(path: str | Path) -> str:
    """The words with the mark: for the mouse on it, for a screen reader and in the preview."""
    return visible_name(t("Kapotte snelkoppeling naar {target}", "Broken shortcut to {target}").format(target=target_of(path)))


def silent_name() -> str:
    return t("Schijf reageert niet", "Drive not responding")


def mark_words(path: str | Path, kind: str) -> str:
    """The words with the mark on this one, "" when it has none."""
    return broken_tip(path) if kind == NOWHERE else silent_name() if kind.startswith(SILENT) else ""


def why_nowhere(path: str | Path) -> str:
    """Why this one cannot be opened, as a sentence. "": it can, as far as this goes."""
    name, found = os.path.basename(path), ask(path)
    if no_answer(found):
        return silent_text([path])
    if not isinstance(found, OSError) or not target_of(path):
        return ""
    if found.errno == errno.ELOOP:
        return t("'{name}' verwijst naar zichzelf.", "'{name}' points to itself.").format(name=name)
    if found.errno == errno.EACCES:
        return t("'{name}' verwijst naar iets waar je niet bij mag.", "'{name}' points to something you may not open.").format(name=name)
    return t("'{name}' verwijst naar iets dat er niet meer is.", "'{name}' points to something that is no longer there.").format(name=name)


def nowhere_text(reasons: list[str]) -> str:
    """The message when you open them: what is wrong with one (why_nowhere), or how many there are."""
    return reasons[0] if len(reasons) == 1 else t(
        "{n} snelkoppelingen verwijzen naar iets dat er niet is.", "{n} shortcuts point to something that is not there.").format(n=len(reasons))


def silent_text(paths: Collection[str | Path]) -> str:
    """The same for what is on a drive that does not answer."""
    if len(paths) == 1:
        return t("'{name}' staat op een schijf die niet reageert.", "'{name}' is on a drive that is not responding.").format(
            name=os.path.basename(next(iter(paths))))
    return t("{n} items staan op een schijf die niet reageert.", "{n} items are on a drive that is not responding.").format(n=len(paths))


def gone_text(folder: Path) -> str:
    return t("De map '{name}' bestaat niet (meer).", "The folder '{name}' does not exist.").format(name=folder.name or folder)


def waiting_text() -> str:
    return t("Wachten op de schijf…", "Waiting for the drive…")
