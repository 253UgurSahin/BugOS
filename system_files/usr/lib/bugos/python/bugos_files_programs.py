"""Files: Programs on the System drive, like Program Files in Windows (Beta).

System drive > Programs is not a folder on disk. It is a short list of the places where programs live on BugOS,
each only when it is there:

  Store apps        the Flatpak apps (/var/lib/flatpak/app for everyone, ~/.local/share/flatpak/app for you)
  System apps       the apps that come with BugOS (the .desktop files in /usr/share/applications)
  Games             the games of every Steam library (steamapps/common; Steam itself or Steam from the Store)
  Windows programs  the C: drive (drive_c) of each Windows folder: BugOS's own, ~/.wine and every bottle of Bottles

Store apps and System apps show each app by its real name and icon, not its id (org.mozilla.firefox). A double-click
opens the app's real folder (a Flatpak's files folder); the right-click menu also starts the app. Games and Windows
programs show the real folders.

Like the rest of the System drive this is a view in Files only: nothing on disk moves or changes. The path at the
top follows it: /var/lib/flatpak/app/org.mozilla.firefox/current/active/files reads 'System drive / Programs /
Store apps / Firefox', and Up from there goes back to Store apps. A place that is not there is left out, with one
line in the journal (journalctl -t bugos-files), never on screen.

The lists are read once per visit (open_drive asks with fresh=True); the path at the top uses what was read last.
Steam libraries on other drives are only looked at when you open Games, so a sleeping disk never holds up the path.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import bugos_files_drive as drive
from bugos_desktop import lees_bureaublad, mooie_naam, vertaald
from bugos_files_silent import ask
from bugos_ui import LIJN, start, t
from PySide6.QtCore import Qt

LIJN.setdefault("winkel", '<path d="M5.5 8.5h13l-1 11.5h-11z"/><path d="M9 10.5V7a3 3 0 0 1 6 0v3.5"/>')

# The levels of Programs as places (in the Back/Forward history, as pieces of the path). Never real paths.
PROGRAMS = Path("::programs")
STORE_APPS = Path("::programs/store")
SYSTEM_APPS = Path("::programs/system")
GAMES = Path("::programs/games")
WINDOWS_PROGRAMS = Path("::programs/windows")

# Where the programs are. Module values, so a test can point them at folders of its own. The system's Flatpak apps
# are bugos_files_drive.PROGRAMS_DIR; the rest is in your home folder (read when asked, so HOME counts).
SYSTEM_APPS_DIR = Path("/usr/share/applications")

# Item roles for the tiles of these levels (next to PAD_ROL, which holds the real folder or the level).
APP_ICON_ROL = int(Qt.ItemDataRole.UserRole) + 50   # QIcon of an app (Store apps, System apps)
TEKEN_ROL = int(Qt.ItemDataRole.UserRole) + 51      # line icon drawn on a folder tile ('' for a plain folder)

# Steam's own tools in steamapps/common: not games, so not in Games (they stay in the real folder).
STEAM_TOOLS = re.compile(r"^(Proton\b|SteamLinuxRuntime|Steam Linux Runtime|Steamworks Shared$)")


@dataclass(frozen=True)
class ProgramItem:
    key: str                     # store:<id>, system:<desktop id>, game:<folder>, windows:<folder>, or a level key
    name: str                    # what Files shows
    path: Path                   # the real folder, or a level of Programs
    sign: str = ""               # line icon on the folder tile
    icon: str = ""               # Icon= of the app's .desktop file (apps only)
    icon_dirs: tuple[Path, ...] = ()   # extra icon folders (a Flatpak's own export/share/icons)
    desktop: Path | None = None  # the .desktop file that starts the app
    flatpak: str = ""            # the Flatpak id (to start it without a .desktop file)
    select: Path | None = None   # the file to choose in the folder (a system app: its program)

    @property
    def is_app(self) -> bool:
        return self.key.startswith(("store:", "system:"))

    @property
    def tile(self) -> Path:
        """What the tile stands for (PAD_ROL), one per tile: a system app's .desktop file (many system apps share
        /usr/bin), anything else its folder."""
        return self.desktop if self.key.startswith("system:") and self.desktop is not None else self.path


def is_programs_level(pad) -> bool:
    return pad is not None and str(pad) in {str(p) for p in LEVELS}


LEVELS = (PROGRAMS, STORE_APPS, SYSTEM_APPS, GAMES, WINDOWS_PROGRAMS)


def level_name(level) -> str:
    return {
        str(PROGRAMS): t("Programma's", "Programs"),
        str(STORE_APPS): t("Winkel-apps", "Store apps"),
        str(SYSTEM_APPS): t("Systeem-apps", "System apps"),
        str(GAMES): t("Games", "Games"),
        str(WINDOWS_PROGRAMS): t("Windows-programma's", "Windows programs"),
    }.get(str(level), "")


def level_signs() -> dict[str, str]:
    """Level -> line icon on its folder tile."""
    return {str(PROGRAMS): "apps", str(STORE_APPS): "winkel", str(SYSTEM_APPS): "computer", str(GAMES): "spel",
            str(WINDOWS_PROGRAMS): "kader"}


def level_crumbs(level) -> list[tuple[str, Path]]:
    """The path to a level of the System drive: 'System drive / Programs / Store apps'."""
    uit = [(drive.drive_name(), drive.DRIVE)]
    if is_programs_level(level):
        uit.append((level_name(PROGRAMS), PROGRAMS))
        if str(level) != str(PROGRAMS):
            uit.append((level_name(level), Path(str(level))))
    return uit


def level_parent(level) -> Path:
    """Up from a level: Store apps > Programs > System drive (the top)."""
    crumbs = level_crumbs(level)
    return crumbs[-2][1] if len(crumbs) > 1 else drive.DRIVE


# ================================================================ where things are ===

def _home() -> Path:
    return Path.home()


def store_dirs() -> list[Path]:
    """Flatpak's app folders: for everyone, then your own."""
    return [Path(drive.PROGRAMS_DIR), _home() / ".local" / "share" / "flatpak" / "app"]


def steam_roots() -> list[Path]:
    """Where Steam keeps its own library: Steam from Fedora, and Steam from the Store (Flatpak)."""
    return [_home() / ".local" / "share" / "Steam",
            _home() / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam"]


def _is_dir(pad: Path) -> bool:
    try:
        return pad.is_dir()
    except OSError:
        return False


def _vdf_paths(vdf: Path) -> list[Path]:
    """The library folders in Steam's libraryfolders.vdf ("path" lines)."""
    try:
        tekst = vdf.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [Path(m.group(1).replace("\\\\", "\\")) for m in re.finditer(r'"path"\s+"((?:[^"\\]|\\.)*)"', tekst)]


def steam_libraries() -> list[Path]:
    """Every Steam library folder (its steamapps/common holds the games), each once. Libraries on other drives come
    from libraryfolders.vdf and are not touched here (no stat): only the folders in your home are checked."""
    uit: dict[str, Path] = {}
    for root in steam_roots():
        if not _is_dir(root / "steamapps"):
            continue
        uit.setdefault(os.path.realpath(root), Path(os.path.realpath(root)))
        for lib in _vdf_paths(root / "steamapps" / "libraryfolders.vdf"):
            if lib.is_absolute():
                uit.setdefault(os.path.normpath(lib), Path(os.path.normpath(lib)))
    return list(uit.values())


def wine_prefixes() -> list[tuple[str, Path]]:
    """(name, drive_c) of the Windows folders in your home: BugOS's own (bugos-exe), ~/.wine and each bottle."""
    uit = [("BugOS", _home() / ".local" / "share" / "bugos" / "windows" / "drive_c"),
           ("Wine", _home() / ".wine" / "drive_c")]
    bottles = _home() / ".var" / "app" / "com.usebottles.bottles" / "data" / "bottles" / "bottles"
    try:
        namen = sorted((d.name for d in bottles.iterdir() if d.is_dir()), key=str.casefold)
    except OSError:
        namen = []
    uit += [(n, bottles / n / "drive_c") for n in namen]
    return uit


# ================================================================ the lists ===

_CACHE: dict[str, list[ProgramItem]] = {}


def _desktop_entry(pad: Path):
    c = lees_bureaublad(pad)
    return c["Desktop Entry"] if c is not None else None


def _hidden(s) -> bool:
    return s.get("NoDisplay", "false").strip().lower() == "true" or s.get("Hidden", "false").strip().lower() == "true"


def _flatpak_app(app_dir: Path) -> ProgramItem:
    """One Flatpak app: its name and icon from its own .desktop file (export/share/applications)."""
    app_id = app_dir.name
    active = app_dir / "current" / "active"
    files = active / "files"
    export = active / "export" / "share"
    desktop = export / "applications" / f"{app_id}.desktop"
    s = _desktop_entry(desktop) if desktop.is_file() else None
    if s is None:
        # No <id>.desktop: the first one it exports that is not hidden (an app can export more than one).
        try:
            andere = sorted(p for p in (export / "applications").glob("*.desktop") if p.is_file())
        except OSError:
            andere = []
        for p in andere:
            e = _desktop_entry(p)
            if e is not None and not _hidden(e):
                desktop, s = p, e
                break
    naam = (vertaald(s, "Name") if s is not None else "") or mooie_naam(app_id)
    return ProgramItem(f"store:{app_id}", naam, files if _is_dir(files) else app_dir,
                       icon=(s.get("Icon", "") if s is not None else "") or app_id, icon_dirs=(export / "icons",),
                       desktop=desktop if s is not None else None, flatpak=app_id)


def store_apps(fresh: bool = False) -> list[ProgramItem]:
    """The Flatpak apps, by name. fresh: read them again (a visit to Store apps); otherwise what was read last."""
    if not fresh and "store" in _CACHE:
        return _CACHE["store"]
    uit: list[ProgramItem] = []
    for d in store_dirs():
        try:
            apps = [p for p in d.iterdir() if p.is_dir()]
        except OSError:
            continue
        uit += [_flatpak_app(p) for p in apps]
    _CACHE["store"] = sorted(uit, key=lambda a: a.name.casefold())
    return _CACHE["store"]


def _program_of(exec_line: str) -> Path | None:
    """The program a .desktop file starts (Exec=, without env and its VAR=value), as a real file."""
    try:
        delen = shlex.split(exec_line)
    except ValueError:
        return None
    while delen and (delen[0] == "env" or ("=" in delen[0] and not delen[0].startswith("/"))):
        delen.pop(0)
    if not delen:
        return None
    gevonden = shutil.which(delen[0])
    return Path(os.path.realpath(gevonden)) if gevonden else None


def system_apps(fresh: bool = False) -> list[ProgramItem]:
    """The apps that come with BugOS: what the start menu shows from /usr/share/applications (no NoDisplay or
    Hidden apps, none whose TryExec is missing, none that are only for another desktop)."""
    if not fresh and "system" in _CACHE:
        return _CACHE["system"]
    uit: list[ProgramItem] = []
    try:
        bestanden = sorted(p for p in SYSTEM_APPS_DIR.glob("*.desktop") if p.is_file())
    except OSError:
        bestanden = []
    for pad in bestanden:
        s = _desktop_entry(pad)
        if s is None or _hidden(s) or s.get("Type", "Application").strip() != "Application":
            continue
        alleen = [x for x in s.get("OnlyShowIn", "").split(";") if x]
        if (alleen and "KDE" not in alleen) or "KDE" in s.get("NotShowIn", "").split(";"):
            continue
        probeer = s.get("TryExec", "").strip()
        if probeer and not shutil.which(probeer):
            continue
        programma = _program_of(s.get("Exec", ""))
        plek, kies = (programma.parent, programma) if programma is not None else (SYSTEM_APPS_DIR, pad)
        naam = vertaald(s, "Name") or pad.stem
        uit.append(ProgramItem(f"system:{pad.name}", naam, plek, icon=s.get("Icon", ""), desktop=pad, select=kies))
    _CACHE["system"] = sorted(uit, key=lambda a: a.name.casefold())
    return _CACHE["system"]


def games() -> list[ProgramItem]:
    """The game folders of every Steam library, by name (Steam's own tools, like Proton, left out). One on a drive that does not answer
    is left out, like one on a drive that is not there."""
    uit: list[ProgramItem] = []
    for lib in steam_libraries():
        mappen = ask(lib / "steamapps" / "common", lambda c: [p for p in c.iterdir() if p.is_dir() and not STEAM_TOOLS.match(p.name)])
        if isinstance(mappen, list):
            uit += [ProgramItem(f"game:{p}", p.name, p) for p in mappen]
    return sorted(uit, key=lambda a: a.name.casefold())


def windows_programs() -> list[ProgramItem]:
    """The C: drive of each Windows folder that is there, by name."""
    uit = [ProgramItem(f"windows:{c}", naam, c) for naam, c in wine_prefixes() if _is_dir(c)]
    return sorted(uit, key=lambda a: a.name.casefold())


def programs_folders() -> list[ProgramItem]:
    """The folders of Programs that are there, in the order Files lists them (by name). A missing one: a line in the
    journal, never on screen."""
    er: dict[Path, bool] = {
        STORE_APPS: any(_is_dir(d) for d in store_dirs()),
        SYSTEM_APPS: _is_dir(SYSTEM_APPS_DIR),
        GAMES: any(_is_dir(r / "steamapps") for r in steam_roots()),
        WINDOWS_PROGRAMS: any(_is_dir(c) for _n, c in wine_prefixes()),
    }
    uit: list[ProgramItem] = []
    tekens = level_signs()
    for level, is_er in er.items():
        if not is_er:
            drive._journal_once(f"System drive: Programs > {str(level).rsplit('/', 1)[-1]} has no folder here, "
                                "so it is not shown")
            continue
        uit.append(ProgramItem(str(level), level_name(level), level, sign=tekens[str(level)]))
    return sorted(uit, key=lambda f: f.name.casefold())


def level_items(level, fresh: bool = True) -> list[ProgramItem]:
    """What a level of Programs shows."""
    s = str(level)
    if s == str(PROGRAMS):
        return programs_folders()
    if s == str(STORE_APPS):
        return store_apps(fresh)
    if s == str(SYSTEM_APPS):
        return system_apps(fresh)
    if s == str(GAMES):
        return games()
    if s == str(WINDOWS_PROGRAMS):
        return windows_programs()
    return []


# ================================================================ the path at the top ===

_ANCHORS: tuple[float, list] | None = None


def forget() -> None:
    """Read the places again for the next path (after a visit to Programs)."""
    global _ANCHORS
    _ANCHORS = None
    _APPS.clear()


def _real(pad: Path) -> Path:
    return Path(os.path.realpath(pad))


def program_anchors() -> list[tuple[list[tuple[str, Path]], Path]]:
    """(the path up to a real folder, that real folder) for every place in Programs: Flatpak's app folders read
    'System drive / Programs / Store apps', a Steam library's common folder 'System drive / Programs / Games', a
    drive_c 'System drive / Programs / Windows programs / Bottle'. Read again after 5 seconds or a visit. Libraries on
    other drives are compared as written (not resolved), so their disk is not woken up. An app's own folder
    (Firefox) is found from its Flatpak folder by program_anchor, without reading every app."""
    global _ANCHORS
    if _ANCHORS is not None and time.monotonic() - _ANCHORS[0] < 5:
        return _ANCHORS[1]
    winkel = level_crumbs(STORE_APPS)
    uit: list[tuple[list[tuple[str, Path]], Path]] = [(winkel, _real(d)) for d in store_dirs()]
    spel = level_crumbs(GAMES)
    thuis = str(_real(_home()))
    for lib in steam_libraries():
        common = lib / "steamapps" / "common"
        uit.append((spel, _real(common) if str(lib).startswith(thuis) else common))
    win = level_crumbs(WINDOWS_PROGRAMS)
    for naam, c in wine_prefixes():
        uit.append((win + [(naam, c)], _real(c)))
    _ANCHORS = (time.monotonic(), uit)
    return uit


_APPS: dict[str, ProgramItem] = {}


def _app_in(app_dir: Path) -> ProgramItem:
    """The Store app of this Flatpak folder: from the last list of Store apps, else read just this one."""
    for app in _CACHE.get("store", []):
        if app.path == app_dir / "current" / "active" / "files" or app.path == app_dir:
            return app
    if str(app_dir) not in _APPS:
        _APPS[str(app_dir)] = _flatpak_app(app_dir)
    return _APPS[str(app_dir)]


def _under(s: str, base: str) -> bool:
    return s == base or s.startswith(base.rstrip("/") + "/")


def program_anchor(echt: Path) -> tuple[list[tuple[str, Path]], Path] | None:
    """The deepest place in Programs that holds this (resolved) path, or None. Inside a Flatpak app's files
    folder, that app by its name: 'System drive / Programs / Store apps / Firefox'."""
    beste = None
    s = str(echt)
    for pieces, base in program_anchors():
        if _under(s, str(base)) and (beste is None or len(str(base)) > len(str(beste[1]))):
            beste = (pieces, base)
    if beste is None or beste[0] != level_crumbs(STORE_APPS) or s == str(beste[1]):
        return beste
    deel = Path(s).relative_to(beste[1]).parts[0]
    for d in store_dirs():
        if _real(d) == beste[1]:
            app = _app_in(d / deel)
            echt_files = str(_real(app.path))
            if app.path.name == "files" and _under(s, echt_files):
                return beste[0] + [(app.name, app.path)], Path(echt_files)
    return beste


# ================================================================ apps ===

def app_icon(item: ProgramItem):
    """The app's icon: a file named in Icon=, the icon theme (Flatpak exports its icons there), the app's own
    export folder, or the generic program icon. A null QIcon when there is none at all."""
    from PySide6.QtGui import QIcon

    import bugos_pictures
    naam = item.icon
    if "/" in naam:
        return bugos_pictures.icon(naam)
    if naam and QIcon.hasThemeIcon(naam):
        return QIcon.fromTheme(naam)
    for d in item.icon_dirs:
        hicolor = d / "hicolor"
        kandidaten = [hicolor / "scalable" / "apps" / f"{naam}.svg"]
        for maat in ("512x512", "256x256", "128x128", "64x64", "48x48"):
            kandidaten.append(hicolor / maat / "apps" / f"{naam}.png")
        bestand = next((k for k in kandidaten if k.is_file()), None)
        if bestand is not None:
            return bugos_pictures.icon(bestand)
    return QIcon.fromTheme("application-x-executable")


def launch(item: ProgramItem) -> bool:
    """Start the app like the start menu does: its .desktop file (kioclient, or gio), else flatpak run."""
    if item.desktop is not None:
        if shutil.which("kioclient"):
            return start("kioclient", "exec", str(item.desktop))
        if shutil.which("gio"):
            return start("gio", "launch", str(item.desktop))
    if item.flatpak:
        return start("flatpak", "run", item.flatpak)
    return False
