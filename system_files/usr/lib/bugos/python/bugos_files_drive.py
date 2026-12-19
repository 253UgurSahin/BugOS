"""Files: the top of the system drive, like C:\\ in the Windows Explorer (Beta).

'System drive' in the sidebar does not open the raw Linux root (/bin, /etc, /usr, ...). It opens a short list of
folders, the way C:\\ shows Users, Program Files and Windows:

  Users     the home folders of every account (/home, which is /var/home on Fedora Atomic)
  Programs  the apps installed for everyone (Flatpak's /var/lib/flatpak/app: where the Store installs)
  System    the real root (/), with every Linux folder in it

This level exists only in Files. Nothing on disk changes: on BugOS / is read-only, and other programs rely on its
layout. The path at the top follows the same model: /usr/share reads 'System drive / System / usr / share',
/var/home reads 'System drive / Users', and Up from the top of one of these folders goes back to System drive.

A folder of this level that is not there (no Flatpak apps for everyone yet) is left out, with a line in the
journal (journalctl -t bugos-files), never on screen.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from pathlib import Path

from bugos_ui import t
from bugos_files_plekken import zit_in


# The level itself as a place: in the Back/Forward history and as the folder behind the first piece of the path.
# Never a real path (it is not absolute), so it can not be mistaken for a folder on disk.
DRIVE = Path("::systeemschijf")

# Where the folders of this level are. Module values, so a test can point them at a folder of its own.
USERS_DIR = Path("/home")                    # a link to /var/home on Fedora Atomic: resolved below
PROGRAMS_DIR = Path("/var/lib/flatpak/app")  # Flatpak's apps for every account (the Store installs with --system)
SYSTEM_DIR = Path("/")


@dataclass(frozen=True)
class DriveFolder:
    key: str     # users, programs, system
    name: str    # what Files shows ('Users')
    icon: str    # line icon drawn on the folder ('' for a plain folder)
    path: Path   # the real folder (resolved)


def is_drive(pad) -> bool:
    """Is this the System drive level (and not a real folder)?"""
    return pad is not None and str(pad) == str(DRIVE)


def drive_name() -> str:
    return t("Systeemschijf", "System drive")


@functools.lru_cache(maxsize=None)
def _journal_once(line: str) -> None:
    """One line in the journal (identifier bugos-files), once per window process: the sidebar is checked every few
    seconds and the same missing folder must not fill the journal."""
    try:
        import syslog
        syslog.openlog("bugos-files", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_NOTICE, line)
    except OSError:
        pass


def _real_dir(pad: Path) -> Path | None:
    try:
        echt = pad.resolve()
        return echt if echt.is_dir() else None
    except OSError:
        return None


def drive_folders() -> list[DriveFolder]:
    """The folders of the System drive level that exist here, in the order Files lists them (by name, like any
    folder). System is always there; Users and Programs only when their folder is."""
    uit: list[DriveFolder] = []
    for key, naam, icon, pad in (("users", t("Gebruikers", "Users"), "persoon", USERS_DIR),
                                 ("programs", t("Programma's", "Programs"), "apps", PROGRAMS_DIR)):
        echt = _real_dir(pad)
        if echt is None:
            _journal_once(f"System drive: {key} folder {pad} is missing, so it is not shown")
            continue
        uit.append(DriveFolder(key, naam, icon, echt))
    uit.append(DriveFolder("system", t("Systeem", "System"), "", _real_dir(SYSTEM_DIR) or SYSTEM_DIR))
    return sorted(uit, key=lambda f: f.name.casefold())


def drive_icons() -> dict[str, str]:
    """Path -> line icon, so the Users and Programs folders carry their sign on the tile wherever they show up."""
    return {str(f.path): f.icon for f in drive_folders() if f.icon}


def drive_folder_of(pad: Path, folders: list[DriveFolder] | None = None) -> DriveFolder:
    """Which folder of this level holds this path? The deepest wins: /var/lib/flatpak/app/x is in Programs, not in
    System > var > lib > ...; anything else on the system drive is in System."""
    folders = drive_folders() if folders is None else folders
    beste = next(f for f in folders if f.key == "system")
    for f in folders:
        if f.key == "system" or not (pad == f.path or zit_in(pad, f.path)):
            continue
        if beste.key == "system" or len(str(f.path)) > len(str(beste.path)):
            beste = f
    return beste


def drive_crumbs(pad: Path) -> list[tuple[str, Path]]:
    """The first pieces of the path to a folder on the system drive: System drive, then the folder of this level
    that holds it. The rest of the path follows from there (bugos_files_navigeren.kruimel_delen)."""
    f = drive_folder_of(pad)
    return [(drive_name(), DRIVE), (f.name, f.path)]


def drive_parent(pad: Path) -> Path:
    """Up from this folder: one piece of the path back. The top of Users, Programs or System goes to System drive."""
    try:
        echt = pad.resolve()
    except OSError:
        echt = pad
    if any(echt == f.path for f in drive_folders()):
        return DRIVE
    return pad.parent


def beta_chip():
    """The small 'Beta' pill after the path while it starts at System drive: the same look as Settings' BetaBadge
    (bugos_settings_onderdelen), which Files does not load. Remove it when the owner confirms this level works."""
    from bugos_ui import K, Chip, px

    class BetaChip(Chip):
        def thema_veranderd(self) -> None:
            self.setStyleSheet(f"background:{K['accent_zacht']};color:{K['accent_gekozen']};border-radius:8px;"
                               f"padding:1px 7px;font-size:{px(11)}px;font-weight:600;")

    chip = BetaChip(t("Bèta", "Beta"), "accent")
    chip.setObjectName("beta")
    chip.setAccessibleName(t("Bèta", "Beta"))
    chip.setToolTip(t("Nieuw in Bestanden: de systeemschijf met Gebruikers, Programma's en Systeem",
                      "New in Files: the system drive with Users, Programs and System"))
    return chip


def drive_title(pad: Path) -> str | None:
    """The name of this folder when it is one of this level ('System' for /), for the window title."""
    try:
        echt = pad.resolve()
    except OSError:
        return None
    return next((f.name for f in drive_folders() if echt == f.path), None)
