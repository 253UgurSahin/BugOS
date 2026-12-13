"""Pin to Start and Pin to taskbar from Files (right-click), like the Windows Explorer.

Files does not keep a list of its own: it uses the start menu's own code, bugos-start-data, loaded as a module. So a
pin made here is exactly the pin the start menu makes itself (~/.config/bugos/favorieten.json):

  - an installed app (a .desktop file in one of the app folders): by its desktop id, the same tile as 'Pin to Start'
    in the start menu; it can also go on the taskbar (bugos-panel, through 'bugos-start-data --taakbalk');
  - any other folder or file (also a starter on the desktop): by its absolute path. The start menu shows it as a tile
    that opens the folder or the file.

The start menu reads the list again each time it opens, so the tile is there the next time you open Start."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import shutil
from pathlib import Path

_MODULE: list = []


def start_data_path() -> Path | None:
    """bugos-start-data: in /usr/bin next to this /usr/lib/bugos/python (also in the repository: system_files/usr)."""
    for kandidaat in (Path(__file__).resolve().parents[3] / "bin" / "bugos-start-data",
                      Path("/usr/bin/bugos-start-data")):
        if kandidaat.is_file():
            return kandidaat
    gevonden = shutil.which("bugos-start-data")
    return Path(gevonden) if gevonden else None


def start_data():
    """The bugos-start-data module (loaded once), or None when it is not there."""
    if not _MODULE:
        pad = start_data_path()
        module = None
        if pad is not None:
            try:
                lader = importlib.machinery.SourceFileLoader("bugos_start_data", str(pad))
                spec = importlib.util.spec_from_loader(lader.name, lader)
                module = importlib.util.module_from_spec(spec)
                lader.exec_module(module)
            except Exception:  # noqa: BLE001  (a broken script must never take Files down)
                module = None
        _MODULE.append(module)
    return _MODULE[0]


def pin_id(pad: Path) -> str:
    """What goes in the start menu's list for this folder or file: the desktop id of an installed app, else the
    absolute path. '' when it cannot be pinned (no bugos-start-data, or a path it does not accept)."""
    sd = start_data()
    if sd is None:
        return ""
    if pad.suffix == ".desktop":
        app_id = sd.desktop_id(pad)
        if app_id:
            return app_id
    waarde = os.path.normpath(str(pad.absolute()))
    return waarde if sd.is_pin_path(waarde) else ""


def is_pinned(pad: Path) -> bool:
    """Is it pinned to Start now? An app counts under each of its names (Firefox as rpm or Flatpak)."""
    sd = start_data()
    sleutel = pin_id(pad)
    if sd is None or not sleutel:
        return False
    try:
        ids = sd.favoriet_ids()
    except Exception:  # noqa: BLE001
        return False
    namen = sd.zelfde_namen(sleutel) if not sd.is_pin_path(sleutel) else [sleutel]
    return any(n in ids for n in namen)


def pin_to_start(pad: Path, on: bool = True) -> bool:
    """Pin (on) or unpin it, in the start menu's own list. True when that worked."""
    sd = start_data()
    sleutel = pin_id(pad)
    if sd is None or not sleutel:
        return False
    try:
        return bool(sd.favoriet_zet(sleutel, on))
    except Exception:  # noqa: BLE001
        return False


def taskbar_app_id(pad: Path) -> str:
    """The desktop id when this is an installed app that can go on the taskbar (there is a task list and
    bugos-panel), else ''."""
    sd = start_data()
    if sd is None or pad.suffix != ".desktop" or not shutil.which("bugos-panel"):
        return ""
    app_id = sd.desktop_id(pad)
    try:
        return app_id if app_id and sd.taakbalk_ids() is not None else ""
    except Exception:  # noqa: BLE001
        return ""


def on_taskbar(app_id: str) -> bool:
    sd = start_data()
    if sd is None or not app_id:
        return False
    try:
        lijst = sd.taakbalk_ids() or []
    except Exception:  # noqa: BLE001
        return False
    return any(n in lijst for n in sd.zelfde_namen(app_id))


def taskbar_command(app_id: str, on: bool) -> list[str]:
    """The command that pins (on) or unpins it on the taskbar. It goes through bugos-start-data (it remembers the new
    list until Plasma has written its own file), in the background: bugos-panel can take a few seconds."""
    pad = start_data_path()
    return [str(pad or "bugos-start-data"), "--taakbalk", "vastmaken" if on else "losmaken", app_id]


def display_name(pad: Path) -> str:
    """The name the start menu gives it: an app's own name (from its .desktop file), else the folder or file name."""
    sd = start_data()
    if sd is not None and pad.suffix == ".desktop":
        try:
            info = sd.lees_desktop(pad)
        except Exception:  # noqa: BLE001
            info = None
        if info and info.get("naam"):
            return info["naam"]
    return pad.name or str(pad)
