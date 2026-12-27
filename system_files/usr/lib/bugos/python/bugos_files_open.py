"""Where Files shows what Archives extracted or compressed: in the window that you started from, in a new tab there, or in a new window.

Your choice is one word in ~/.config/bugos/files-extracted (Settings > Multitasking). Files asks for it the first time that you choose
Extract all. Archives is another program: show() asks the open windows of Files over their sockets (bugos_files_dbus), the one that shows
the folder of the archive first."""
from __future__ import annotations

import os
from pathlib import Path

from bugos_ui import t

WINDOW, TAB, NEW = "window", "tab", "new"
WAYS = (WINDOW, TAB, NEW)
MOST = 6           # windows that are asked
PATIENCE = 1.0     # seconds for the answer of one window


def _file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "files-extracted"


def chosen_way() -> str:
    """Your choice, "" when you never made one."""
    try:
        way = _file().read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""
    return way if way in WAYS else ""


def keep_way(way: str) -> bool:
    file = _file()
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        new = file.with_name(file.name + ".new")
        new.write_text(way + "\n", encoding="utf-8")
        new.replace(file)
    except OSError:
        return False
    return True


def way_names() -> dict[str, str]:
    return {WINDOW: t("In hetzelfde venster", "Same window"), TAB: t("Nieuw tabblad", "New tab"), NEW: t("Nieuw venster", "New window")}


def ask_way(parent) -> str:
    """The question of the first time. "" when you chose Cancel."""
    from bugos_shell import VraagDialoog
    from PySide6.QtWidgets import QButtonGroup, QDialog, QRadioButton
    d = VraagDialoog(parent, t("Uitgepakte bestanden openen", "Open extracted files"),
                     t("Je kunt dit later wijzigen in Instellingen > Multitasken.", "You can change this later in Settings > Multitasking."),
                     t("Uitpakken", "Extract"))
    group, lay = QButtonGroup(d), d.layout()
    for i, (way, name) in enumerate(way_names().items()):
        b = QRadioButton(name)
        b.setObjectName(way)
        b.setChecked(way == WINDOW)
        group.addButton(b)
        lay.insertWidget(2 + i, b)     # (under the title and the line below it)
    try:
        return group.checkedButton().objectName() if d.exec() == QDialog.DialogCode.Accepted else ""
    finally:
        d.deleteLater()


def show(path: Path, source: Path, start, way: str = "") -> bool:
    """Show this folder, or this file in its folder. source: the folder where you started. start: how a new window starts."""
    from bugos_files_dbus import _ja, open_vensters, vraag_venster
    from bugos_files_silent import is_folder
    way = way or chosen_way() or WINDOW
    if way != NEW:
        folder, choose = (path, []) if is_folder(path) else (path.parent, [str(path)])
        ask = {"vraag": "open", "map": str(folder), "kies": choose, "hoe": way}
        windows = open_vensters()[:MOST]
        for where in (str(source), ""):     # first the one that shows that folder, then the last one that you used
            if any(_ja(vraag_venster(address, {**ask, "van": where}, PATIENCE)) for address in windows):
                return True
    return start("bugos-files", str(path))
