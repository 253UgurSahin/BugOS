"""Files: Windows paths in the address bar, like the address bar of the Windows Explorer.

Someone coming from Windows types what they know: C:\\Users, %APPDATA%\\discord, shell:downloads. Files takes those
to the matching place on BugOS (typed in the address bar, or on the command line: bugos-files 'C:\\Users'):

  C:\\  C:                              the System drive level (bugos_files_drive)
  C:\\Users                             Users (/home)
  C:\\Users\\<you>\\...                  your home folder; Desktop, Documents, ... are your own folders there
  C:\\Users\\<you>\\AppData             App data (bugos_files_appdata): Roaming is Settings, Local is Data and
                                       Local\\Temp is Cache
  C:\\Program Files, C:\\ProgramData    Programs on the System drive (its level of apps, bugos_files_programs)
  C:\\Windows                           System (/)
  %USERPROFILE% %APPDATA% %TEMP% ...   as Windows expands them (see _VARIABLES), then as above
  shell:downloads shell:startup ...    the folders of _SHELL

Case does not matter, \\ and / both work, a trailing \\ too, and quotes around the whole path (Copy as path in
Windows adds them) are dropped. Text that is none of these is no Windows path: Files treats it as it always did. An
unknown %VARIABLE% or shell: name gives UNKNOWN, and the address bar says it does not exist.

windows_target() only maps text to a place; it opens and makes nothing.
"""

from __future__ import annotations

import getpass
import os
import re
from pathlib import Path

from bugos_files_appdata import APPDATA, appdata_folders, cache_dir, config_dir, data_dir
from bugos_files_drive import DRIVE, SYSTEM_DIR, USERS_DIR, drive_folders
from bugos_files_plekken import plekken, thuis


# A Windows name Files does not know (%FOO%, shell:sendto): there is no such place. Not absolute, never on disk.
UNKNOWN = Path("::unknown")
# The trash, as Files keeps it in its Back/Forward history (Navigeren.plek_nu).
TRASH = Path("::prullenbak")

# Windows variables, as Windows expands them. %USERNAME% is the name of your home folder.
_VARIABLES = {
    "userprofile": r"C:\Users\%USERNAME%",
    "homedrive": "C:",
    "systemdrive": "C:",
    "homepath": r"\Users\%USERNAME%",
    "appdata": r"C:\Users\%USERNAME%\AppData\Roaming",
    "localappdata": r"C:\Users\%USERNAME%\AppData\Local",
    "temp": r"C:\Users\%USERNAME%\AppData\Local\Temp",
    "tmp": r"C:\Users\%USERNAME%\AppData\Local\Temp",
    "programfiles": r"C:\Program Files",
    "programfiles(x86)": r"C:\Program Files (x86)",
    "programw6432": r"C:\Program Files",
    "commonprogramfiles": r"C:\Program Files",
    "programdata": r"C:\ProgramData",
    "allusersprofile": r"C:\ProgramData",
    "windir": r"C:\Windows",
    "systemroot": r"C:\Windows",
    "public": r"C:\Users\Public",
}

# shell: folders, by their name in lower case without spaces ('shell:My Pictures' is 'mypictures'): a key of
# plekken() for your own folders, 'startup', 'trash', or a Windows path as above.
_SHELL = {
    "desktop": "bureaublad",
    "downloads": "downloads",
    "documents": "documenten", "personal": "documenten", "mydocuments": "documenten",
    "pictures": "afbeeldingen", "mypictures": "afbeeldingen",
    "music": "muziek", "mymusic": "muziek",
    "videos": "videos", "myvideo": "videos", "myvideos": "videos",
    "profile": r"C:\Users\%USERNAME%",
    "appdata": r"C:\Users\%USERNAME%\AppData\Roaming",
    "localappdata": r"C:\Users\%USERNAME%\AppData\Local",
    "programfiles": r"C:\Program Files",
    "programfilesx86": r"C:\Program Files (x86)",
    "commonappdata": r"C:\ProgramData",
    "windows": r"C:\Windows",
    "userprofiles": r"C:\Users",
    "public": r"C:\Users\Public",
    "startup": "startup",
    "recyclebinfolder": "trash",
}

# Your own folders in C:\Users\<you>, by their English Windows name: a key of plekken().
_HOME_FOLDERS = {"desktop": "bureaublad", "documents": "documenten", "my documents": "documenten",
                 "downloads": "downloads", "pictures": "afbeeldingen", "music": "muziek", "videos": "videos"}

_DRIVE_PATH = re.compile(r"^[cC]:(.*)$")
_VARIABLE = re.compile(r"%([^%\\/]+)%")


def _user_name() -> str:
    return thuis().name


def _is_you(name: str) -> bool:
    names = {_user_name().casefold()}
    try:
        names.add(getpass.getuser().casefold())
    except (KeyError, OSError):
        pass
    return name.casefold() in names


def _place(key: str) -> Path:
    return next(p for k, _n, _i, p in plekken() if k == key)


def _drive_folder(key: str) -> Path | None:
    """A folder of the System drive level by its key (users, programs, system), as bugos_files_drive has it."""
    return next((f.path for f in drive_folders() if f.key == key), None)


def _walk(base: Path, parts: list[str]) -> Path:
    """base / parts, each name matched without regard to case when it is not there as typed (Windows does not mind
    case). A name that is not there at all stays as typed: the address bar then says it does not exist."""
    if parts and not base.is_absolute():
        return UNKNOWN   # a level of Files (no folder on disk) has nothing below it by name
    for part in parts:
        if part == "..":
            base = base.parent
            continue
        nieuw = base / part
        if not os.path.lexists(nieuw):
            try:
                with os.scandir(base) as inhoud:
                    nieuw = next((base / e.name for e in inhoud if e.name.casefold() == part.casefold()), nieuw)
            except OSError:
                pass
        base = nieuw
    return base


def _appdata(parts: list[str]) -> Path:
    """C:\\Users\\<you>\\AppData\\...: Roaming, Local and Local\\Temp as Windows has them, or the names Files shows."""
    if not parts:
        return APPDATA
    head, rest = parts[0].casefold(), parts[1:]
    if head == "local" and rest and rest[0].casefold() == "temp":
        return _walk(cache_dir(), rest[1:])   # %TEMP% is AppData\Local\Temp in Windows
    windows = {"roaming": config_dir, "local": data_dir, "temp": cache_dir}
    if head in windows:
        return _walk(windows[head](), rest)
    for f in appdata_folders():
        if head in (f.key, f.name.casefold()):
            return _walk(f.path, rest)
    return UNKNOWN


def _home(parts: list[str]) -> Path:
    """C:\\Users\\<you>\\..."""
    if not parts:
        return thuis()
    head = parts[0].casefold()
    if head == "appdata":
        return _appdata(parts[1:])
    if head in _HOME_FOLDERS:
        return _walk(_place(_HOME_FOLDERS[head]), parts[1:])
    return _walk(thuis(), parts)


def _drive(parts: list[str]) -> Path:
    """C:\\..."""
    system = _drive_folder("system") or SYSTEM_DIR
    if not parts:
        return DRIVE
    head = parts[0].casefold()
    if head == "users":
        users = _drive_folder("users") or USERS_DIR
        if len(parts) == 1:
            return users
        if _is_you(parts[1]):
            return _home(parts[2:])
        if parts[1].casefold() in ("public", "all users", "default"):
            return _walk(users, parts[2:])   # no shared folder for every account here: Users itself
        return _walk(users, parts[1:])
    if head in ("program files", "program files (x86)", "programdata"):
        programs = _drive_folder("programs")
        return _walk(programs, parts[1:]) if programs is not None else UNKNOWN
    if head == "windows":
        return _walk(system, parts[1:])
    return _walk(system, parts)   # C:\usr\share is /usr/share: the real root is C:\ in Files' own words


def _parts(rest: str) -> list[str]:
    return [p for p in rest.replace("\\", "/").split("/") if p and p != "."]


def _expand(tekst: str) -> str | None:
    """%VARIABLES% as Windows expands them; None when one of them is unknown."""
    onbekend = False

    def vervang(m: re.Match) -> str:
        nonlocal onbekend
        key = m.group(1).casefold()
        if key == "username":
            return _user_name()
        if key not in _VARIABLES:
            onbekend = True
            return m.group(0)
        return _VARIABLES[key].replace("%USERNAME%", _user_name())

    uit = _VARIABLE.sub(vervang, tekst)
    return None if onbekend else uit


def _unquote(tekst: str) -> str:
    tekst = tekst.strip()
    if len(tekst) >= 2 and tekst[0] == tekst[-1] == '"':
        tekst = tekst[1:-1].strip()
    return tekst


def windows_target(tekst: str, base: Path | None = None) -> Path | None:
    """Where this typed Windows path leads: a real folder (or file), a level of Files (DRIVE, APPDATA), TRASH, or
    UNKNOWN for a %VARIABLE% or shell: name Files does not know. None when the text is no Windows path: then it is
    an ordinary path and Files treats it as it always did. Something that is there under exactly this name is an ordinary
    path too: there is no variable in 'My%20Holiday%20Photos'. base: the folder a name without a path is in (without it
    the working directory)."""
    if tekst.startswith(("/", "~/")) and os.path.lexists(os.path.expanduser(tekst)):
        return None
    doel = _target(tekst)
    return None if doel == UNKNOWN and os.path.lexists(os.path.join(base or "", tekst)) else doel


def _target(tekst: str) -> Path | None:
    tekst = _unquote(tekst)
    if tekst[:6].casefold() == "shell:":
        naam, _sep, rest = tekst[6:].replace("\\", "/").partition("/")
        doel = _SHELL.get(re.sub(r"\s+", "", naam).casefold())
        if doel is None:
            return UNKNOWN   # shell:sendto and the rest: no such folder on BugOS
        if doel == "trash":
            return TRASH if not _parts(rest) else UNKNOWN
        if doel == "startup":
            return _walk(config_dir() / "autostart", _parts(rest))
        if not doel.startswith("C:"):
            return _walk(_place(doel), _parts(rest))
        tekst = doel.replace("%USERNAME%", _user_name()) + ("\\" + rest if rest else "")
    if _VARIABLE.search(tekst):
        uitgezet = _expand(tekst)
        if uitgezet is None:
            return UNKNOWN
        tekst = "C:" + uitgezet if uitgezet.startswith(("\\", "/")) else uitgezet
    if tekst == "~" or tekst.startswith("~\\"):
        return _walk(thuis(), _parts(tekst[1:]))
    m = _DRIVE_PATH.match(tekst)
    if m is None:
        return None
    return _drive(_parts(m.group(1)))

