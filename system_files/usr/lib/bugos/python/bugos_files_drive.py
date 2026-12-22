"""Files: the top of the system drive, like C:\\ in the Windows Explorer (Beta).

'System drive' in the sidebar does not open the raw Linux root (/bin, /etc, /usr, ...). It opens a short list of
folders, the way C:\\ shows Users, Program Files and Windows:

  Users     the home folders of every account (/home, which is /var/home on Fedora Atomic)
  Programs  Store apps, System apps, Games and Windows programs, by their real names (bugos_files_programs)
  System    the real root (/), with every Linux folder in it

This level exists only in Files. Nothing on disk changes: on BugOS / is read-only, and other programs rely on its
layout. The path at the top follows the same model: /usr/share reads 'System drive / System / usr / share',
/var/home reads 'System drive / Users', and Up from the top of one of these folders goes back to System drive.

A folder of this level that is not there (no programs anywhere) is left out, with a line in the journal
(journalctl -t bugos-files), never on screen.

In System (/) each Linux folder says in one plain line what it is for (usr: 'Programs and libraries'), in the Type
column and under its tile, and a folder you can not change carries a small lock (system_note, system_locked).
"""

from __future__ import annotations

import functools
import os
from dataclasses import dataclass
from pathlib import Path

from bugos_ui import t
from bugos_files_plekken import zit_in
from bugos_files_silent import allowed, is_folder, real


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
        echt = real(pad)
    except OSError:
        return None
    return echt if is_folder(echt) else None


def drive_folders() -> list[DriveFolder]:
    """The folders of the System drive level that exist here, in the order Files lists them (by name, like any
    folder). System is always there; Users when its folder is, Programs when one of its folders is."""
    from bugos_files_programs import PROGRAMS, programs_folders
    uit = _disk_folders()
    if programs_folders():
        uit.append(DriveFolder("programs", t("Programma's", "Programs"), "apps", PROGRAMS))
    else:
        _journal_once("System drive: no programs folder is here (no Flatpak, apps, Steam or Windows folders), "
                      "so Programs is not shown")
    return sorted(uit, key=lambda f: f.name.casefold())


def _disk_folders() -> list[DriveFolder]:
    """Users (when its folder is there) and System: the folders of this level that are folders on disk."""
    uit: list[DriveFolder] = []
    echt = _real_dir(USERS_DIR)
    if echt is None:
        _journal_once(f"System drive: users folder {USERS_DIR} is missing, so it is not shown")
    else:
        uit.append(DriveFolder("users", t("Gebruikers", "Users"), "persoon", echt))
    uit.append(DriveFolder("system", t("Systeem", "System"), "", _real_dir(SYSTEM_DIR) or SYSTEM_DIR))
    return uit


def is_drive_level(pad) -> bool:
    """The System drive level or one of the levels of Programs (none of them a folder on disk)?"""
    from bugos_files_programs import is_programs_level
    return is_drive(pad) or is_programs_level(pad)


def drive_icons() -> dict[str, str]:
    """Path -> line icon, so the Users and Programs folders carry their sign on the tile wherever they show up."""
    from bugos_files_programs import level_signs
    return {**level_signs(), **{str(f.path): f.icon for f in drive_folders() if f.icon}}


def drive_folder_of(pad: Path, folders: list[DriveFolder] | None = None) -> DriveFolder:
    """Which folder of this level holds this path: Users, or else System (Programs is no folder on disk: its places
    are found by drive_anchor)."""
    folders = _disk_folders() if folders is None else folders
    for f in folders:
        if f.key == "users" and (pad == f.path or zit_in(pad, f.path)):
            return f
    return next(f for f in folders if f.key == "system")


def drive_anchor(pad: Path, programs_only: bool = False) -> tuple[list[tuple[str, Path]], Path] | None:
    """(the first pieces of the path, the real folder the rest of the path counts from) for a folder on the system
    drive. The deepest place wins: a Flatpak app's files folder is 'System drive / Programs / Store apps / Firefox',
    not 'System / var / lib / ...'; anything else is in Users or System. programs_only: only a place in Programs
    (or None), for a folder in Home, which keeps its own path unless it is in Programs (a Steam game)."""
    from bugos_files_programs import program_anchor
    try:
        echt = real(pad)
    except OSError:
        echt = Path(pad)
    gevonden = program_anchor(echt)
    if gevonden is not None or programs_only:
        return gevonden
    f = drive_folder_of(echt)
    return [(drive_name(), DRIVE), (f.name, f.path)], f.path


def drive_crumbs(pad: Path) -> list[tuple[str, Path]]:
    """The first pieces of the path to a folder on the system drive: System drive, then the folder of this level
    that holds it (and for Programs its place there). The rest of the path follows from there
    (bugos_files_navigeren.kruimel_delen)."""
    return drive_anchor(pad)[0]


def drive_chain(pad: Path) -> list[tuple[str, Path]]:
    """The whole path to a folder on the system drive, from System drive, with every piece (never shortened)."""
    pieces, base = drive_anchor(pad)
    try:
        rest = real(pad).relative_to(real(base)).parts
    except (OSError, ValueError):
        rest = ()
    uit = list(pieces)
    p = base
    for deel in rest:
        p = p / deel
        uit.append((deel, p))
    return uit


def drive_parent(pad: Path) -> Path:
    """Up from this folder: one piece of the path back. The top of Users or System goes to System drive, a place
    in Programs to its level there (Firefox to Store apps)."""
    chain = drive_chain(pad)
    return chain[-2][1] if len(chain) > 1 else DRIVE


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
    """The name of this folder when it is the top of a place of this level ('System' for /, 'Firefox' for its
    files folder), for the window title."""
    try:
        echt = real(pad)
    except OSError:
        return None
    anker = drive_anchor(echt)
    if anker is None or echt != anker[1]:
        return None
    return anker[0][-1][0]


# ================================================================ System (/) ===

def system_notes() -> dict[str, str]:
    """What each Linux folder at the top of System is for, in one plain line (the Type column, under the tile)."""
    systeem = t("Gebruikt door het systeem", "Used by the system")
    deel_usr = t("Onderdeel van usr", "Part of usr")
    schijven = t("Andere schijven", "Other drives")
    return {
        "usr": t("Programma's en bibliotheken", "Programs and libraries"),
        "etc": t("Instellingen", "Settings"),
        "var": t("Gegevens van apps en systeem", "App and system data"),
        "home": t("Gebruikers", "Users"),
        "boot": t("Opstartbestanden", "Startup files"),
        "efi": t("Opstartbestanden", "Startup files"),
        "opt": t("Extra programma's", "Extra programs"),
        "tmp": t("Tijdelijke bestanden", "Temporary files"),
        "root": t("Map van de beheerder", "Administrator's folder"),
        "dev": systeem, "proc": systeem, "sys": systeem, "run": systeem, "sysroot": systeem, "ostree": systeem,
        "afs": systeem, "lost+found": systeem,
        "mnt": schijven, "media": schijven,
        "srv": t("Servergegevens", "Server data"),
        "bin": deel_usr, "sbin": deel_usr, "lib": deel_usr, "lib64": deel_usr,
    }


def _system_root() -> str:
    return os.path.realpath(str(SYSTEM_DIR))


def in_system_root(pad: str) -> bool:
    """Is this a folder straight in System (/)?"""
    return bool(pad) and not pad.startswith("::") and os.path.dirname(pad.rstrip("/") or "/") == _system_root() \
        and pad.rstrip("/") != _system_root().rstrip("/")


def system_note(pad: str) -> str:
    """The plain line for a folder straight in System ('' for anything else)."""
    if not in_system_root(pad):
        return ""
    return system_notes().get(os.path.basename(pad.rstrip("/")), "")


def _writable(pad: str) -> bool:
    return allowed(pad, os.W_OK)


def system_locked(pad: str) -> bool:
    """A folder straight in System that you can not change (read-only, or the administrator's): it gets a lock."""
    return in_system_root(pad) and is_folder(pad) and not _writable(pad)
