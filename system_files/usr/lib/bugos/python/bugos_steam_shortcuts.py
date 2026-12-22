"""Add my other games to Steam (beta): the owner's games from outside Steam as non-Steam shortcuts in Steam's library,
the way Steam Deck users add them, so Console mode (Steam's Big Picture in gamescope) shows them too.

No Qt: unit-tested in tools/test_steam_shortcuts.py. The Settings row is on Console mode (bugos_settings_console); the
backend is /usr/libexec/bugos-steam-shortcuts (sync at sign-in, before Console mode starts Steam and when Steam closes,
the launch bridge for the Steam Flatpak).

What is added (only games that are installed now; an uninstalled game leaves Steam at the next sync):
  * Heroic (Epic through legendary, GOG, Amazon through nile, sideloaded): launched with heroic://launch/<runner>/<app>
  * Lutris (installed games in pga.db): launched with lutris:rungameid/<id>
  * Windows games installed through BugOS (bugos-exe --game, ~/.local/share/bugos/games.list; each game has its own
    umu/Proton prefix folder): launched with bugos-exe --game <exe>
  * Flatpak apps whose desktop file is in the Game category (not launchers such as Steam, Heroic or Lutris themselves)

Where it writes: Steam's userdata/<account>/config/shortcuts.vdf (binary VDF, read and written by loads()/dumps()
below), only while Steam is not running (Steam keeps its own copy in memory and writes it back when it closes). A change
while Steam runs waits for that: the user unit bugos-steam-shortcuts-wait.service sleeps until Steam has closed. The
user's own shortcuts are never changed; their order is kept. BugOS's entries are the app ids listed in its state file
(~/.local/state/bugos/steam-shortcuts.json); only those are updated or removed. Artwork comes only from files on this
PC (Lutris covers and banners, icons of Heroic, Lutris and Flatpak); it goes to userdata/<account>/config/grid/
under the shortcut's app id, never over a picture that is already there.

The Steam Flatpak cannot start programs on the host (BugOS never gives it org.freedesktop.Flatpak). Its shortcuts
run /bin/sh in the sandbox, which writes the shortcut's app id to $XDG_RUNTIME_DIR/bugos-games/requests (the only
folder shared with it, through a user override BugOS adds while this is on) and waits; bugos-steam-games.path sees
it and the host starts that game, and only a game BugOS itself added (the app id must be in the state file). While it
waits, the script holds a pipe open, done/<request>. A line in it says that the game has ended: then the script ends
too, so Steam shows the game as running meanwhile. And when the script is gone first, because of Stop in Steam, the
host ends the game. The rpm Steam runs on the host: its shortcuts run the launch command directly.

Every step goes to the journal: journalctl -t bugos-steam-shortcuts.
"""

from __future__ import annotations

import configparser
import json
import os
import re
import select
import shlex
import shutil
import signal
import sqlite3
import struct
import subprocess
import time
import zlib
from dataclasses import asdict, dataclass, field
from pathlib import Path

TAG = "bugos-steam-shortcuts"
STEAM_ID = "com.valvesoftware.Steam"
HEROIC_ID = "com.heroicgameslauncher.hgl"
LUTRIS_ID = "net.lutris.Lutris"
BRIDGE = "bugos-games"               # $XDG_RUNTIME_DIR/bugos-games, shared with the Steam Flatpak
OVERRIDE = f"xdg-run/{BRIDGE}:create"
BACKEND = "/usr/libexec/bugos-steam-shortcuts"
WAIT_UNIT = "bugos-steam-shortcuts-wait.service"
# Flatpak apps in the Game category that are launchers or tools, not games.
NOT_GAMES = frozenset({STEAM_ID, HEROIC_ID, LUTRIS_ID, "com.usebottles.bottles", "io.itch.itch",
                       "net.davidotek.pupgui2", "com.github.Matoking.protontricks", "io.github.sharkwouter.Minigalaxy",
                       "com.vysp3r.ProtonPlus", "io.github.benjamimgois.goverlay", "com.github.tchx84.Flatseal",
                       "page.kramo.Cartridges", "net.retrodeck.retrodeck.Manager"})


def log(line: str, warning: bool = False) -> None:
    """One line for the journal. BUGOS_STEAM_SHORTCUTS_LOG: also to this file (tests)."""
    extra = os.environ.get("BUGOS_STEAM_SHORTCUTS_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog(TAG, 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_WARNING if warning else syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001  logging never stops a sync
        pass


# ============================================================================================ binary VDF ===
# Steam's binary KeyValues: a map is a list of (type byte, NUL-terminated name, value) ended by 0x08. The file is the
# root map. Types: 0x00 map, 0x01 string (NUL-terminated UTF-8), 0x02 int32, 0x03 float32, 0x04 pointer (int32),
# 0x05 wide string (UTF-16LE, ended by two NULs), 0x06 colour (int32), 0x07 uint64, 0x0A int64. A value keeps its
# type through loads() and dumps(): plain str and int are 0x01 and 0x02, the rest have a small wrapper class.

class VdfError(ValueError):
    """The file is not binary VDF as this module knows it: it is left alone."""


class Float32(float):
    pass


class Pointer(int):
    pass


class WString(str):
    pass


class Color(int):
    pass


class UInt64(int):
    pass


class Int64(int):
    pass


def _cstr(data: bytes, pos: int) -> tuple[str, int]:
    end = data.find(b"\x00", pos)
    if end < 0:
        raise VdfError(f"unterminated string at {pos}")
    return data[pos:end].decode("utf-8", "surrogateescape"), end + 1


def _need(data: bytes, pos: int, n: int) -> None:
    if pos + n > len(data):
        raise VdfError(f"file ends inside a value at {pos}")


def _read_map(data: bytes, pos: int, depth: int) -> tuple[dict, int]:
    if depth > 32:
        raise VdfError("maps nested too deep")
    out: dict = {}
    while True:
        _need(data, pos, 1)
        kind = data[pos]
        pos += 1
        if kind == 0x08:
            return out, pos
        name, pos = _cstr(data, pos)
        if name in out:
            raise VdfError(f"key {name!r} twice in one map")
        if kind == 0x00:
            value, pos = _read_map(data, pos, depth + 1)
        elif kind == 0x01:
            value, pos = _cstr(data, pos)
        elif kind in (0x02, 0x04, 0x06):
            _need(data, pos, 4)
            raw = struct.unpack_from("<i", data, pos)[0]
            value = {0x02: int, 0x04: Pointer, 0x06: Color}[kind](raw)
            pos += 4
        elif kind == 0x03:
            _need(data, pos, 4)
            value = Float32(struct.unpack_from("<f", data, pos)[0])
            pos += 4
        elif kind == 0x05:
            end = pos
            while True:
                _need(data, end, 2)
                if data[end:end + 2] == b"\x00\x00":
                    break
                end += 2
            value = WString(data[pos:end].decode("utf-16-le", "surrogatepass"))
            pos = end + 2
        elif kind in (0x07, 0x0A):
            _need(data, pos, 8)
            value = UInt64(struct.unpack_from("<Q", data, pos)[0]) if kind == 0x07 \
                else Int64(struct.unpack_from("<q", data, pos)[0])
            pos += 8
        else:
            raise VdfError(f"unknown value type 0x{kind:02x} at {pos - 1}")
        out[name] = value


def loads(data: bytes) -> dict:
    """Binary VDF to nested dicts (in file order)."""
    root, pos = _read_map(bytes(data), 0, 0)
    if pos != len(data):
        raise VdfError(f"{len(data) - pos} bytes after the end")
    return root


def _name(name) -> bytes:
    if not isinstance(name, str) or "\x00" in name:
        raise VdfError(f"bad key {name!r}")
    return name.encode("utf-8", "surrogateescape") + b"\x00"


def _write_map(obj: dict, out: bytearray) -> None:
    for name, value in obj.items():
        if isinstance(value, dict):
            out += b"\x00" + _name(name)
            _write_map(value, out)
        elif isinstance(value, WString):
            out += b"\x05" + _name(name) + value.encode("utf-16-le", "surrogatepass") + b"\x00\x00"
        elif isinstance(value, str):
            if "\x00" in value:
                raise VdfError(f"NUL in the value of {name!r}")
            out += b"\x01" + _name(name) + value.encode("utf-8", "surrogateescape") + b"\x00"
        elif isinstance(value, Float32):
            out += b"\x03" + _name(name) + struct.pack("<f", value)
        elif isinstance(value, UInt64):
            out += b"\x07" + _name(name) + struct.pack("<Q", value)
        elif isinstance(value, Int64):
            out += b"\x0a" + _name(name) + struct.pack("<q", value)
        elif isinstance(value, bool) or not isinstance(value, int):
            raise VdfError(f"value of {name!r} has no VDF type: {type(value).__name__}")
        else:
            kind = b"\x04" if isinstance(value, Pointer) else b"\x06" if isinstance(value, Color) else b"\x02"
            if not -2**31 <= value < 2**32:
                raise VdfError(f"value of {name!r} does not fit in 32 bits")
            out += kind + _name(name) + struct.pack("<i", value - 2**32 if value >= 2**31 else value)
    out += b"\x08"


def dumps(obj: dict) -> bytes:
    out = bytearray()
    _write_map(obj, out)
    return bytes(out)


# =============================================================================================== shortcuts ===

def shortcut_appid(key: str, name: str) -> int:
    """The app id of a BugOS shortcut (unsigned, as the grid file names use it): stable per game, always with the top
    bit set like every non-Steam shortcut (Steam's own algorithm is the same CRC over exe and name)."""
    return (zlib.crc32(f"{key}\x00{name}".encode("utf-8", "surrogateescape")) & 0xFFFFFFFF) | 0x80000000


def signed32(value: int) -> int:
    return value - 2**32 if value >= 2**31 else value


def unsigned32(value: int) -> int:
    return value & 0xFFFFFFFF


def entries(root: dict) -> list[dict]:
    """The shortcuts of a loaded shortcuts.vdf, in order."""
    sc = root.get("shortcuts")
    if sc is None:
        return []
    if not isinstance(sc, dict) or not all(isinstance(v, dict) for v in sc.values()):
        raise VdfError("'shortcuts' is not a map of maps")
    return list(sc.values())


def with_entries(root: dict, items: list[dict]) -> dict:
    """The same file with this list of shortcuts (numbered 0, 1, 2, ... as Steam does), other top keys kept."""
    new = dict(root) if root else {}
    new["shortcuts"] = {str(i): e for i, e in enumerate(items)}
    return new


def entry_appid(entry: dict) -> int | None:
    v = entry.get("appid")
    return unsigned32(v) if isinstance(v, int) and not isinstance(v, bool) else None


@dataclass
class Game:
    key: str                  # heroic:<runner>:<app>, lutris:<id>, windows:<exe>, flatpak:<app id>
    name: str
    source: str               # heroic, lutris, windows, flatpak
    command: list[str]        # how the host starts it
    start_dir: str = ""
    icon: str = ""            # local files only
    cover: str = ""           # portrait (600 x 900 like Steam's library), for grid/<appid>p
    banner: str = ""          # wide, for grid/<appid>

    @property
    def appid(self) -> int:
        return shortcut_appid(self.key, self.name)


# The script a shortcut of the Steam Flatpak runs in the sandbox: make a pipe (done/) and hold it open for as long as the
# script lives, however it ends; ask the host for the game (the app id in requests/); wait until the host took the
# request (20 s at most), then for the line in the pipe that says that the game has ended. A request has a number that
# never comes back, as a process number in the sandbox does. No '%' in it: Steam reads %command% and friends in launch
# options.
SANDBOX_SCRIPT = ('r="$XDG_RUNTIME_DIR/' + BRIDGE + '"; read -r i </proc/sys/kernel/random/uuid; '
                  'q="$r/requests/req-$i"; d="$r/done/req-$i"; mkdir -p "$r/done"; mkfifo "$d" && exec 9<>"$d" && '
                  'echo "$1" >"$r/requests/.n-$i" && mv -f "$r/requests/.n-$i" "$q" || exit 1; n=0; '
                  'while [ -e "$q" ]; do sleep 1 9<&-; n=$((n+1)); '
                  'if [ "$n" -ge 20 ]; then rm -f "$q" "$d"; exit 1; fi; done; read -r n <&9')
# A request's number. Only digits: a shortcut that an earlier version put in Steam; it has no pipe, and waits for a file.
REQUEST = re.compile(r"\d{1,10}|[0-9a-f-]{36}")


def quoted(path: str) -> str:
    return f'"{path}"'


def make_entry(game: Game, steam_kind: str, old: dict | None = None, icon: str = "") -> dict:
    """A shortcuts.vdf entry for a game. An entry BugOS made before keeps what Steam or the user put in it (hidden,
    last played, collections); the launch fields, the name and the icon are BugOS's. icon: a file Steam can read."""
    appid = game.appid
    if steam_kind == "flatpak":
        exe, start = "/bin/sh", "/"
        options = f"-c {shlex.quote(SANDBOX_SCRIPT)} bugos {appid}"
    else:
        exe, start = game.command[0], game.start_dir or str(home())
        options = shlex.join(game.command[1:])
    entry = dict(old) if old else {
        "appid": 0, "AppName": "", "Exe": "", "StartDir": "", "icon": "", "ShortcutPath": "", "LaunchOptions": "",
        "IsHidden": 0, "AllowDesktopConfig": 1, "AllowOverlay": 1, "OpenVR": 0, "Devkit": 0, "DevkitGameID": "",
        "DevkitOverrideAppID": 0, "LastPlayTime": 0, "FlatpakAppID": "", "tags": {}}
    entry.update({"appid": signed32(appid), "AppName": game.name, "Exe": quoted(exe), "StartDir": quoted(start),
                  "LaunchOptions": options})
    if icon:
        entry["icon"] = icon
    return entry


def merge(current: list[dict], games: list[Game], ours: set[int], steam_kind: str,
          icons: dict[int, str] | None = None) -> tuple[list[dict], set[int]]:
    """The new list of shortcuts: the user's own entries exactly as they were and where they were, BugOS's entries
    updated in place, new games at the end, BugOS's entries of games that are gone removed. Returns (list, the app
    ids that are BugOS's now). A game whose app id is already the user's own shortcut is skipped."""
    wanted = {g.appid: g for g in games}
    user_ids = {a for a in (entry_appid(e) for e in current) if a is not None and a not in ours}
    out: list[dict] = []
    placed: set[int] = set()
    for e in current:
        a = entry_appid(e)
        if a is None or a not in ours:
            out.append(e)                       # the user's: untouched
        elif a in wanted and a not in placed:
            out.append(make_entry(wanted[a], steam_kind, e, (icons or {}).get(a, "")))
            placed.add(a)
        # else: BugOS's entry of a game that is gone (or a duplicate): dropped
    for a, g in wanted.items():
        if a in placed:
            continue
        if a in user_ids:
            log(f"{g.name}: app id {a} is already a shortcut of your own; not added", warning=True)
            continue
        out.append(make_entry(g, steam_kind, None, (icons or {}).get(a, "")))
        placed.add(a)
    return out, placed


# ================================================================================================== Steam ===

def home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def xdg(name: str, default: str) -> Path:
    v = os.environ.get(name)
    return Path(v) if v else home() / default


@dataclass
class Steam:
    kind: str     # flatpak or rpm
    root: Path    # the folder with userdata/


def steam_installs(base: Path | None = None) -> list[Steam]:
    """Steam's folders on this PC: the Flatpak's (in its own home) first, then the rpm's. Each once."""
    base = base or home()
    found: list[Steam] = []
    seen: set[str] = set()
    for kind, path in (("flatpak", base / ".var/app" / STEAM_ID / ".local/share/Steam"),
                       ("flatpak", base / ".var/app" / STEAM_ID / "data/Steam"),
                       ("rpm", base / ".local/share/Steam"), ("rpm", base / ".steam/steam")):
        try:
            real = str(path.resolve())
        except OSError:
            continue
        if real in seen or not (path / "userdata").is_dir():
            continue
        seen.add(real)
        found.append(Steam(kind, path))
    return found


def account_dirs(steam: Steam) -> list[Path]:
    """userdata/<account id>/config for every account that signed in on this PC (not the anonymous 0)."""
    out = []
    try:
        for d in sorted((steam.root / "userdata").iterdir()):
            if d.name.isdigit() and d.name != "0" and (d / "config").is_dir() and not d.is_symlink():
                out.append(d / "config")
    except OSError:
        pass
    return out


def proc_root() -> Path:
    return Path(os.environ.get("BUGOS_PROC", "/proc"))


def steam_pids() -> list[int]:
    """The Steam client of this user (the rpm one, or the Flatpak's: both are a process called steam)."""
    uid, out = os.getuid(), []
    try:
        pids = [p for p in proc_root().iterdir() if p.name.isdigit()]
    except OSError:
        return []
    for p in pids:
        try:
            if (p / "comm").read_text().strip() in ("steam", "steamwebhelper") and p.stat().st_uid == uid:
                out.append(int(p.name))
        except OSError:
            continue
    return out


def steam_running() -> bool:
    return bool(steam_pids())


def wait_for_steam() -> None:
    """Sleep until Steam has closed: the kernel says when its processes have ended. Then look again a few seconds later,
    because Steam starts again by itself after an update."""
    while pids := steam_pids():
        for pid in pids:
            try:
                fd = os.pidfd_open(pid)
            except OSError:
                continue      # ended meanwhile
            try:
                select.select([fd], [], [])
            finally:
                os.close(fd)
        time.sleep(float(os.environ.get("BUGOS_STEAM_WAIT", 5)))


# ================================================================================================= games ===

def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _which(name: str) -> str:
    return shutil.which(name) or ""


def flatpak_roots() -> list[Path]:
    return [xdg("XDG_DATA_HOME", ".local/share") / "flatpak", Path(os.environ.get("BUGOS_FLATPAK_SYSTEM",
                                                                                   "/var/lib/flatpak"))]


def flatpak_installed(app_id: str) -> bool:
    return any((r / "app" / app_id / "current").exists() for r in flatpak_roots())


def _heroic_dirs() -> list[tuple[Path, list[str]]]:
    """(Heroic's config folder, how to start Heroic) for the Flatpak and the host install."""
    out = []
    flat = home() / ".var/app" / HEROIC_ID / "config/heroic"
    if flat.is_dir() and flatpak_installed(HEROIC_ID):
        out.append((flat, ["flatpak", "run", HEROIC_ID, "--no-gui"]))
    host = xdg("XDG_CONFIG_HOME", ".config") / "heroic"
    exe = _which("heroic")
    if host.is_dir():
        out.append((host, [exe, "--no-gui"] if exe else ["xdg-open"]))
    return out


def _library_titles(path: Path, id_key: str = "app_name") -> dict[str, str]:
    data = _read_json(path)
    games = data.get("games", data.get("library", [])) if isinstance(data, dict) else data if isinstance(data, list) else []
    titles = {}
    for g in games if isinstance(games, list) else []:
        if isinstance(g, dict) and g.get(id_key) and g.get("title"):
            titles[str(g[id_key])] = str(g["title"])
    return titles


def _local_icon(*candidates: Path) -> str:
    for c in candidates:
        if c.is_file() and c.suffix.lower() in (".png", ".jpg", ".jpeg", ".ico") and not c.is_symlink():
            return str(c)
    return ""


def heroic_games() -> list[Game]:
    out: list[Game] = []
    for config, launcher in _heroic_dirs():
        def add(runner: str, app: str, title: str, folder: str) -> None:
            if not app or not title:
                return
            url = f"heroic://launch/{runner}/{app}"
            cmd = launcher + [url] if launcher[0] != "xdg-open" else ["xdg-open", url]
            icon = _local_icon(config / "icons" / f"{app}.png", config / "icons" / f"{app}.jpg")
            out.append(Game(f"heroic:{runner}:{app}", title, "heroic", cmd, folder, icon))
        legendary = _read_json(config / "legendaryConfig/legendary/installed.json")
        if isinstance(legendary, dict):
            for app, info in legendary.items():
                if isinstance(info, dict) and not info.get("is_dlc"):
                    add("legendary", str(app), str(info.get("title") or ""), str(info.get("install_path") or ""))
        gog = _read_json(config / "gog_store/installed.json")
        titles = _library_titles(config / "store_cache/gog_library.json")
        for info in (gog.get("installed", []) if isinstance(gog, dict) else []):
            if isinstance(info, dict) and not info.get("is_dlc"):
                app = str(info.get("appName") or "")
                folder = str(info.get("install_path") or "")
                add("gog", app, titles.get(app) or Path(folder).name, folder)
        nile = _read_json(config / "nile_config/nile/installed.json")
        titles = _library_titles(config / "store_cache/nile_library.json")
        for info in (nile if isinstance(nile, list) else []):
            if isinstance(info, dict):
                app = str(info.get("id") or "")
                folder = str(info.get("path") or "")
                add("nile", app, titles.get(app) or Path(folder).name, folder)
        side = _read_json(config / "sideload_apps/library.json")
        for info in (side.get("games", []) if isinstance(side, dict) else []):
            if isinstance(info, dict) and info.get("is_installed", True):
                add("sideload", str(info.get("app_name") or ""), str(info.get("title") or ""),
                    str(info.get("folder_name") or ""))
    return out


def _lutris_dirs() -> list[tuple[Path, Path, list[str]]]:
    """(Lutris's data folder, its cache folder, how to start Lutris)."""
    out = []
    flat = home() / ".var/app" / LUTRIS_ID
    if (flat / "data/lutris/pga.db").is_file() and flatpak_installed(LUTRIS_ID):
        out.append((flat / "data/lutris", flat / "cache/lutris", ["flatpak", "run", LUTRIS_ID]))
    data = xdg("XDG_DATA_HOME", ".local/share") / "lutris"
    exe = _which("lutris")
    if (data / "pga.db").is_file():
        out.append((data, xdg("XDG_CACHE_HOME", ".cache") / "lutris", [exe] if exe else ["xdg-open"]))
    return out


def lutris_games() -> list[Game]:
    out: list[Game] = []
    for data, cache, launcher in _lutris_dirs():
        try:
            db = sqlite3.connect(f"file:{data / 'pga.db'}?mode=ro", uri=True, timeout=2)
            try:
                rows = db.execute("SELECT id, name, slug, directory FROM games WHERE installed = 1").fetchall()
            finally:
                db.close()
        except sqlite3.Error as e:
            log(f"Lutris: cannot read {data / 'pga.db'}: {e}", warning=True)
            continue
        for gid, name, slug, folder in rows:
            if not name:
                continue
            slug = str(slug or "")
            cover = _local_icon(data / "coverart" / f"{slug}.jpg", cache / "coverart" / f"{slug}.jpg") if slug else ""
            banner = _local_icon(data / "banners" / f"{slug}.jpg", cache / "banners" / f"{slug}.jpg") if slug else ""
            icon = _local_icon(xdg("XDG_DATA_HOME", ".local/share") / "icons/hicolor/128x128/apps" / f"lutris_{slug}.png",
                               data.parent / "icons/hicolor/128x128/apps" / f"lutris_{slug}.png") if slug else ""
            out.append(Game(f"lutris:{gid}", str(name), "lutris", launcher + [f"lutris:rungameid/{gid}"],
                            str(folder or ""), icon, cover, banner))
    return out


def games_list() -> Path:
    return xdg("XDG_DATA_HOME", ".local/share") / "bugos/games.list"


def windows_games() -> list[Game]:
    """Windows games installed through BugOS (bugos-exe --game remembers them: '<exe><TAB><game folder>')."""
    try:
        lines = games_list().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    exe = _which("bugos-exe") or "/usr/bin/bugos-exe"
    out = []
    for line in lines:
        path, _, folder = line.partition("\t")
        p = Path(path)
        low = p.name.lower()
        if not path or "setup" in low or "install" in low or not p.is_file():
            continue
        name = Path(folder).name if folder else p.stem
        out.append(Game(f"windows:{path}", name, "windows", [exe, "--game", path], str(p.parent)))
    return out


def _desktop_entry(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return values
    section = ""
    for line in lines:
        line = line.strip()
        if line.startswith("["):
            section = line
        elif section == "[Desktop Entry]" and "=" in line:
            k, v = line.split("=", 1)
            values.setdefault(k.strip(), v.strip())
    return values


def _flatpak_icon(root: Path, app_id: str) -> str:
    icons = root / "exports/share/icons/hicolor"
    for size in ("512x512", "256x256", "128x128", "96x96", "64x64"):
        found = _local_icon(icons / size / "apps" / f"{app_id}.png")
        if found:
            return found
    return ""


def flatpak_games() -> list[Game]:
    out: list[Game] = []
    seen: set[str] = set()
    for root in flatpak_roots():
        apps = root / "exports/share/applications"
        try:
            files = sorted(apps.glob("*.desktop"))
        except OSError:
            continue
        for f in files:
            app_id = f.stem
            if app_id in seen or app_id in NOT_GAMES:
                continue
            d = _desktop_entry(f)
            cats = [c for c in d.get("Categories", "").split(";") if c]
            if "Game" not in cats or d.get("NoDisplay", "").lower() == "true" or d.get("Type", "Application") != "Application":
                continue
            if not (root / "app" / app_id / "current").exists():
                continue
            seen.add(app_id)
            out.append(Game(f"flatpak:{app_id}", d.get("Name") or app_id, "flatpak", ["flatpak", "run", app_id], "",
                            _flatpak_icon(root, app_id)))
    return out


def find_games() -> list[Game]:
    """Every game this PC has outside Steam, each once (by key)."""
    found: dict[str, Game] = {}
    for source in (heroic_games, lutris_games, windows_games, flatpak_games):
        try:
            for g in source():
                found.setdefault(g.key, g)
        except Exception as e:  # noqa: BLE001  one launcher with odd files never stops the others
            log(f"{source.__name__}: {e}", warning=True)
    return list(found.values())


# ================================================================================================= state ===

def config_dir() -> Path:
    return xdg("XDG_CONFIG_HOME", ".config") / "bugos"


def on_marker() -> Path:
    """Settings writes it; the sign-in service and the bridge's path unit only act while it exists."""
    return config_dir() / "steam-shortcuts.on"


def state_path() -> Path:
    return xdg("XDG_STATE_HOME", ".local/state") / "bugos/steam-shortcuts.json"


@dataclass
class State:
    """What BugOS put where: per shortcuts.vdf the app ids, per app id what the bridge starts, the grid files BugOS
    wrote, whether BugOS added the Flatpak override, and whether a sync waits for Steam to close."""
    files: dict[str, list[int]] = field(default_factory=dict)
    games: dict[str, dict] = field(default_factory=dict)       # str(appid) -> {key, name, command, start_dir}
    grid: list[str] = field(default_factory=list)
    override_added: bool = False
    pending: bool = False

    def ours(self, path: Path) -> set[int]:
        return set(self.files.get(str(path), []))


def load_state() -> State:
    data = _read_json(state_path())
    if not isinstance(data, dict):
        return State()
    try:
        return State(files={str(k): [int(x) for x in v] for k, v in dict(data.get("files", {})).items()},
                     games={str(k): dict(v) for k, v in dict(data.get("games", {})).items()},
                     grid=[str(x) for x in data.get("grid", [])], override_added=bool(data.get("override_added")),
                     pending=bool(data.get("pending")))
    except (TypeError, ValueError, AttributeError):
        log("state file unreadable: starting a new one", warning=True)
        return State()


def save_state(state: State) -> bool:
    return _write_atomic(state_path(), json.dumps(asdict(state), indent=1).encode())


def _write_atomic(path: Path, data: bytes) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.bugos-{os.getpid()}")
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        return True
    except OSError as e:
        log(f"cannot write {path}: {e}", warning=True)
        return False


def is_on() -> bool:
    return on_marker().exists()


# ============================================================================================ the override ===

def override_file() -> Path:
    return xdg("XDG_DATA_HOME", ".local/share") / "flatpak/overrides" / STEAM_ID


def _override_config() -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None, delimiters=("=",))
    cfg.optionxform = str
    try:
        cfg.read(override_file(), encoding="utf-8")
    except (OSError, configparser.Error):
        pass
    return cfg


def override_present() -> bool:
    cfg = _override_config()
    fs = cfg.get("Context", "filesystems", fallback="")
    return OVERRIDE in [x for x in fs.split(";") if x]


def add_override(run=None) -> bool:
    """Share $XDG_RUNTIME_DIR/bugos-games with the Steam Flatpak (only that folder). True: BugOS added it now."""
    if override_present():
        return False
    code = (run or _run)("flatpak", "override", "--user", f"--filesystem={OVERRIDE}", STEAM_ID)[0]
    if code != 0:
        log("could not add the Steam Flatpak override for the launch folder", warning=True)
        return False
    log(f"Steam Flatpak: shares {OVERRIDE} now (flatpak override --user)")
    return True


def remove_override() -> None:
    """Take out only BugOS's entry; every other override of Steam stays as it is."""
    path = override_file()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return
    lines, changed, section = [], False, ""
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("["):
            section = s
        if section == "[Context]" and s.startswith("filesystems="):
            items = [x for x in s.split("=", 1)[1].split(";") if x and x != OVERRIDE]
            changed = True
            if not items:
                continue
            line = "filesystems=" + ";".join(items) + ";"
        lines.append(line)
    if changed and _write_atomic(path, ("\n".join(lines) + "\n").encode()):
        log("Steam Flatpak: launch folder override removed")


def _run(*cmd: str, timeout: int = 20) -> tuple[int, str]:
    if not shutil.which(cmd[0]):
        return 127, ""
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, check=False)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


# ============================================================================================ sync, remove ===

@dataclass
class Result:
    ok: bool
    count: int = 0            # BugOS's shortcuts in Steam now (the first account's file)
    waiting: bool = False     # Steam is running: nothing written, done when it closes
    reason: str = ""          # no-steam, failed


GRID_KINDS = (("cover", "p"), ("banner", ""), ("icon", "_icon"))


def _copy_art(game: Game, grid: Path, state: State) -> dict[str, Path]:
    """Copy the game's local pictures into Steam's grid folder. Returns what is there now, by kind."""
    there: dict[str, Path] = {}
    for attr, suffix in GRID_KINDS:
        src = getattr(game, attr)
        if not src:
            continue
        ext = Path(src).suffix.lower() if Path(src).suffix.lower() in (".png", ".jpg", ".jpeg") else ".png"
        target = grid / f"{game.appid}{suffix}{ext}"
        others = [grid / f"{game.appid}{suffix}{e}" for e in (".png", ".jpg", ".jpeg")]
        if any(o.exists() and str(o) not in state.grid for o in others):
            continue   # a picture Steam or the user put there: never replaced
        try:
            grid.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
        except OSError as e:
            log(f"{game.name}: artwork not copied: {e}", warning=True)
            continue
        there[attr] = target
        if str(target) not in state.grid:
            state.grid.append(str(target))
    return there


def sandbox_path(path: Path, steam: Steam) -> str:
    """Where the Steam Flatpak sees a file of its own folder: its home (~/.var/app/<id>) is $HOME inside."""
    if steam.kind != "flatpak":
        return str(path)
    try:
        return str(home() / path.relative_to(home() / ".var/app" / STEAM_ID))
    except ValueError:
        return str(path)


def _drop_art(appids: set[int], state: State) -> None:
    keep = []
    for f in state.grid:
        m = re.match(r"^(\d+)", Path(f).name)
        if m and int(m.group(1)) in appids:
            try:
                Path(f).unlink()
            except FileNotFoundError:
                pass
            except OSError as e:
                log(f"cannot remove {f}: {e}", warning=True)
                keep.append(f)
        else:
            keep.append(f)
    state.grid = keep


def _read_vdf(path: Path) -> dict:
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return {"shortcuts": {}}
    return loads(data) if data else {"shortcuts": {}}


def shortcut_name(appid: int) -> str:
    """The name of a non-Steam shortcut, BugOS's or the user's own ('' when no account on this PC has it)."""
    for steam in steam_installs():
        for config in account_dirs(steam):
            try:
                names = [e.get("AppName") or e.get("appname") for e in entries(_read_vdf(config / "shortcuts.vdf"))
                         if entry_appid(e) == appid]
            except (OSError, VdfError):
                continue
            if names and names[0]:
                return str(names[0])
    return ""


def _backup_once(path: Path) -> None:
    backup = path.with_name(path.name + ".bugos-backup")
    if path.exists() and not backup.exists():
        try:
            shutil.copy2(path, backup)
        except OSError as e:
            log(f"no backup of {path}: {e}", warning=True)


def apply(games: list[Game], installs: list[Steam] | None = None, state: State | None = None) -> Result:
    """Write BugOS's shortcuts for these games into every Steam account on this PC (an empty list removes them).
    Never while Steam runs."""
    installs = steam_installs() if installs is None else installs
    state = state or load_state()
    if not installs:
        log("no Steam folder with an account on this PC")
        return Result(False, reason="no-steam")
    if steam_running():
        state.pending = bool(games or state.files)      # off, and none of BugOS's in Steam: nothing to wait for
        save_state(state)
        if state.pending:
            log("Steam is running: the shortcuts are written when it has closed")
            _run("systemctl", "--user", "start", "--no-block", WAIT_UNIT)
        return Result(True, len(next(iter(state.files.values()), [])), waiting=state.pending)
    first_count, ok = None, True
    for steam in installs:
        for config in account_dirs(steam):
            path = config / "shortcuts.vdf"
            try:
                root = _read_vdf(path)
                current = entries(root)
            except (OSError, VdfError) as e:
                log(f"{path}: not changed, cannot read it: {e}", warning=True)
                ok = False
                continue
            ours = state.ours(path)
            _, now_ours = merge(current, games, ours, steam.kind)
            icons: dict[int, str] = {}
            for g in games:
                if g.appid in now_ours:
                    art = _copy_art(g, config / "grid", state)
                    if steam.kind == "flatpak" and "icon" in art:
                        icons[g.appid] = sandbox_path(art["icon"], steam)   # the sandbox cannot read host icons
                    elif steam.kind != "flatpak" and g.icon:
                        icons[g.appid] = g.icon
            new_list, now_ours = merge(current, games, ours, steam.kind, icons)
            if new_list != current or now_ours != ours:
                _backup_once(path)
                if not _write_atomic(path, dumps(with_entries(root, new_list))):
                    ok = False
                    continue
                log(f"{path}: {len(now_ours)} BugOS shortcuts ({len(now_ours - ours)} new, {len(ours - now_ours)} "
                    f"removed), {len(new_list) - len(now_ours)} of your own kept")
            _drop_art(ours - now_ours, state)
            if now_ours:
                state.files[str(path)] = sorted(now_ours)
            else:
                state.files.pop(str(path), None)
            if first_count is None:
                first_count = len(now_ours)
    state.games = {str(g.appid): {"key": g.key, "name": g.name, "command": g.command, "start_dir": g.start_dir}
                   for g in games}
    state.pending = not ok
    save_state(state)
    return Result(ok, first_count or 0, reason="" if ok else "failed")


def sync() -> Result:
    """Make Steam's list match: on, the games of now; off, none of BugOS's."""
    on = is_on()
    games = find_games() if on else []
    log(f"sync: {'on' if on else 'off'}, {len(games)} games found")
    result = apply(games)
    if not on and result.ok and not result.waiting:
        state = load_state()
        if state.override_added:      # off and nothing of BugOS's left in Steam: the shared folder goes too
            remove_override()
            state.override_added = False
            save_state(state)
    if not on and not result.waiting:
        _run("systemctl", "--user", "stop", "bugos-steam-games.path")
    return result


def set_enabled(on: bool) -> Result:
    """The Settings switch."""
    try:
        if on:
            config_dir().mkdir(parents=True, exist_ok=True)
            on_marker().write_text("1\n", encoding="utf-8")
        else:
            on_marker().unlink(missing_ok=True)
    except OSError as e:
        log(f"cannot save the choice: {e}", warning=True)
        return Result(False, reason="failed")
    state = load_state()
    installs = steam_installs()
    if on and any(s.kind == "flatpak" for s in installs):
        if add_override():
            state.override_added = True
            save_state(state)
        _run("systemctl", "--user", "start", "bugos-steam-games.path")
    return sync()


def status() -> dict:
    """For Settings: on or off, how many games are in Steam (or would be), and whether a sync waits for Steam."""
    state = load_state()
    on = is_on()
    count = len(next(iter(state.files.values()), [])) if state.files else 0
    if on and not count:
        count = len(find_games())
    return {"on": on, "count": count, "pending": state.pending, "steam": bool(steam_installs())}


# ================================================================================ the Flatpak's launch bridge ===

def bridge_dir() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / BRIDGE


def _open_dir(parent_fd: int | None, name: str) -> int:
    """A folder of the bridge, never through a symlink the sandbox may have put there."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        return os.open(name, flags, dir_fd=parent_fd)
    except FileNotFoundError:
        os.mkdir(name, 0o700, dir_fd=parent_fd)
        return os.open(name, flags, dir_fd=parent_fd)


def take_requests() -> list[tuple[str, int]]:
    """Empty requests/: every 'req-<n>' with an app id in it, as (n, app id). Anything else there is removed."""
    out: list[tuple[str, int]] = []
    base = bridge_dir()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    root_fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        req_fd = _open_dir(root_fd, "requests")
        try:
            for name in os.listdir(req_fd):
                try:
                    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=req_fd)
                except OSError:
                    fd = -1
                text = ""
                if fd >= 0:
                    try:
                        import stat
                        if stat.S_ISREG(os.fstat(fd).st_mode):
                            text = os.read(fd, 64).decode("ascii", "replace").strip()
                    finally:
                        os.close(fd)
                try:
                    os.unlink(name, dir_fd=req_fd)
                except IsADirectoryError:
                    shutil.rmtree(name, dir_fd=req_fd, ignore_errors=True)
                except OSError:
                    pass
                if name.startswith("req-") and REQUEST.fullmatch(name[4:]) and text.isdigit():
                    out.append((name[4:], int(text)))
                elif not name.startswith(".n-"):
                    log(f"bridge: ignored {name!r}", warning=True)
        finally:
            os.close(req_fd)
    finally:
        os.close(root_fd)
    return out


def _done(request: str, use):
    """use(folder, name) for this request in done/ (never through a symlink the sandbox may have put there)."""
    root_fd = os.open(bridge_dir(), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        done_fd = _open_dir(root_fd, "done")
        try:
            return use(done_fd, f"req-{request}")
        finally:
            os.close(done_fd)
    finally:
        os.close(root_fd)


def mark_done(request: str) -> None:
    """The game has ended: tell the shortcut in Steam, and leave nothing of this request behind."""
    def tell(folder: int, name: str) -> None:
        flags = os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC
        if request.isdigit():          # an earlier version: it waits for the file, and takes it away itself
            os.close(os.open(name, flags | os.O_CREAT | os.O_TRUNC, 0o600, dir_fd=folder))
            return
        try:
            fd = os.open(name, flags | os.O_NONBLOCK, dir_fd=folder)
            try:
                os.write(fd, b"\n")
            finally:
                os.close(fd)
        except OSError:
            pass                       # the shortcut is gone
        try:
            os.unlink(name, dir_fd=folder)
        except OSError:
            pass
    if REQUEST.fullmatch(request):
        _done(request, tell)


def shortcut_pipe(request: str) -> int:
    """The pipe that the shortcut in Steam holds open while it waits. -1: an earlier version has none."""
    def open_it(folder: int, name: str) -> int:
        import stat
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=folder)
        except OSError:
            return -1
        if stat.S_ISFIFO(os.fstat(fd).st_mode):
            return fd
        os.close(fd)
        return -1
    return _done(request, open_it) if REQUEST.fullmatch(request) else -1


def shortcut_gone(pipe: int) -> bool:
    """Is the shortcut in Steam gone already: nobody holds the other side of its pipe?"""
    try:
        return pipe >= 0 and os.read(pipe, 1) == b""
    except BlockingIOError:
        return False


def wait_for_game(pid: int, pipe: int) -> bool:
    """Sleep until the game has ended (True), or until the shortcut in Steam is gone (False: Stop was pressed)."""
    waiting, game = select.poll(), os.pidfd_open(pid)
    try:
        waiting.register(game, select.POLLIN)
        if pipe >= 0:
            waiting.register(pipe, 0)      # wakes up only when nobody holds the other side any more
        return game in dict(waiting.poll())
    finally:
        os.close(game)


def _with_children(pid: int) -> list[int]:
    """This process and everything below it, the top first; also what runs in the sandbox of a Flatpak."""
    below: dict[int, list[int]] = {}
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            parent = int(stat.read_text(errors="replace").rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            continue                       # ended meanwhile
        below.setdefault(parent, []).append(int(stat.parent.name))
    found = [pid]
    for p in found:                        # it grows while it is read
        found += below.get(p, [])
    return found


def end_game(pid: int) -> None:
    """Stop in Steam, for a game that runs outside it: ask the game and everything it started to end, and make what is
    still there after a while."""
    left = []
    for p in _with_children(pid):
        try:
            left.append(os.pidfd_open(p))
        except OSError:
            continue
    for sig, seconds in ((signal.SIGTERM, float(os.environ.get("BUGOS_STEAM_STOP", 10))), (signal.SIGKILL, 5)):
        for fd in left:
            try:
                signal.pidfd_send_signal(fd, sig)
            except OSError:
                pass
        limit = time.monotonic() + seconds
        while left and (rest := limit - time.monotonic()) > 0:
            for fd in select.select(left, [], [], rest)[0]:      # readable: that process has ended
                left.remove(fd)
                os.close(fd)


def game_for(appid: int, state: State | None = None) -> dict | None:
    """What the host starts for a request: only a game BugOS itself put in Steam."""
    state = state or load_state()
    g = state.games.get(str(appid))
    if not g or not isinstance(g.get("command"), list) or not g["command"]:
        return None
    if not any(appid in ids for ids in state.files.values()):
        return None
    return g
