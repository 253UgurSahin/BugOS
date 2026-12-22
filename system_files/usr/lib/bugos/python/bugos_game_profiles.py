"""Game profiles: game mode and HDR per game, and finding the games that run now. No Qt, no GLib: unit-tested in
tools/test_game_profiles.py with a fake /proc and a fake kscreen-doctor.

Used by two programs:

- /usr/libexec/bugos-game-watch (bugos-game-watch.service, a user service): sees a game start and end, turns game
  mode on and off for it (bugos-game-mode aan|uit) and switches HDR for a game that has its own HDR setting.
- Settings > Apps and gaming > Gaming (bugos_settings_systeem.SpelenPagina): 'Turn on with games' and the 'Recent
  games' list, where each game has Game mode (Automatic, Always on, Off) and HDR (Default, On, Off).

How a game is found (the variables the launchers put in a game's environment; checked against their sources,
2026-12). The launcher itself goes before Steam's variables: umu-run gives the games of every launcher a Steam id too.

- Heroic (src/backend/launcher.ts, setupWrapperEnvVars): HEROIC_APP_NAME and HEROIC_APP_SOURCE. Its title is in
  Heroic's own lists.
- Lutris (lutris/game.py): GAME_NAME, with LUTRIS_GAME_UUID for the launch.
- umu-launcher (umu-run): GAMEID, unless it is the generic 'umu-0'. A Windows game that BugOS starts itself (bugos-exe)
  has no id of its own ('umu-default'): there WINEPREFIX tells which one it is, the folder in ~/Games named after it.
- Steam: every process of a game has SteamAppId (or SteamGameId, also for a non-Steam shortcut). Its name is in the
  library's steamapps/appmanifest_<id>.acf. Steam's own tools (the Steam Linux Runtime, Proton, the Steamworks
  redistributables) carry their own id while they run; those are not games (STEAM_TOOLS). Newer Steam clients also run
  a game in a systemd scope of its own, app-steam-app<id>-<n>.scope: that unit appearing wakes the watcher at once.
  A shortcut that BugOS added to Steam (bugos_steam_shortcuts) is the same game as outside Steam: one entry, one set
  of choices.
- Feral's gamemoded: a client that registers (GameRegistered on com.feralinteractive.GameMode) counts as a game too.

Only processes of this account are read (/proc/<pid>/environ of our own uid), each once while it lives.

Files (all in ~/.config/bugos):
  game-profiles.json   {"auto": true, "games": {"steam:394360": {"name", "source", "last", "game_mode", "hdr"}}}
  game-session.json    what the watcher changed for the games that run now (game mode, the screens' HDR before), so
                       a restart of the watcher, or the next sign-in, can put it back.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import bugos_config as _c

GAME_MODE_CHOICES = ("auto", "on", "off")
HDR_CHOICES = ("default", "on", "off")
RECENT = 8                 # games in the Recent games list
KEEP = 40                  # games remembered at most (the oldest without a choice of their own go first)
# Seconds a game may be gone before it counts as ended (a launcher that restarts the game). Tests: BUGOS_GAME_GRACE.
ENDING_GRACE = float(os.environ.get("BUGOS_GAME_GRACE", "8"))

# Steam app ids that are tools, not games: Steam Linux Runtime 1.0/2.0/3.0, Steamworks Common Redistributables and
# the Proton versions (Experimental, Hotfix, 5.0 to 10.0).
STEAM_TOOLS = frozenset({
    "1070560", "1391110", "1628350", "228980", "1493710", "2180100", "1245040", "1420170", "1580130", "1887720",
    "2348590", "2805730", "3658110", "961940", "1054830", "1113280", "858280", "930400", "996510",
})
# Programs that start games: while one runs, the watcher looks a little more often.
LAUNCHERS = frozenset({"steam", "steamwebhelper", "heroic", "lutris", "legendary", "umu-run", "gogdl", "nile"})
# Programs around a game: never its name (without a title from the launcher, a game's name comes from its program).
HELPERS = LAUNCHERS | frozenset({
    "reaper", "pressure-vessel", "pv-adverb", "pv-bwrap", "srt-bwrap", "bwrap", "steam-launch-wr", "steam-runtime-l",
    "python3", "python", "sh", "bash", "wine", "wine64", "wineserver", "wine-preloader", "wine64-preloader",
    "proton", "umu-run", "gamemoderun", "gamescope", "mangohud", "explorer.exe", "services.exe", "winedevice.exe",
    "plugplay.exe", "svchost.exe", "rpcss.exe", "tabtip.exe", "conhost.exe", "start.exe", "steam.exe",
    "steamwebhelper", "steamerrorrepo", "steam", "fossilize_repla", "xdg-dbus-proxy", "gamescopereaper", "flatpak",
    "bugos-exe", "bugos-scope", "timeout", "sleep", "env",
})


def config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos"


def profiles_file() -> Path:
    return config_dir() / "game-profiles.json"


def session_file() -> Path:
    return config_dir() / "game-session.json"


def log(line: str) -> None:
    """One line for the journal (the watcher's stderr: journalctl --user -u bugos-game-watch). BUGOS_GAMES_LOG: also to
    this file (tests)."""
    print(line, file=sys.stderr, flush=True)
    extra = os.environ.get("BUGOS_GAMES_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass


# ------------------------------------------------------------------------------------------------- profiles ---

def _preview_profiles() -> dict:
    """Preview mode (BUGOS_INSTELLINGEN_VOORBEELD): three games, as Settings shows them on a gaming PC."""
    now = time.time()
    return _c._VB.setdefault("game_profiles", {"auto": True, "games": {
        "steam:394360": {"name": "Hearts of Iron IV", "source": "steam", "last": now - 3600,
                         "game_mode": "auto", "hdr": "default"},
        "steam:1091420": {"name": "Cyberpunk 2077", "source": "steam", "last": now - 86400,
                          "game_mode": "on", "hdr": "default"},
        "steam:1086940": {"name": "Baldur's Gate 3", "source": "steam", "last": now - 3 * 86400,
                          "game_mode": "auto", "hdr": "default"},
    }})


def _clean(data) -> dict:
    """A profiles document as we can use it: odd values become the defaults, odd entries go."""
    out = {"auto": True, "games": {}}
    if not isinstance(data, dict):
        return out
    out["auto"] = data.get("auto", True) is not False
    games = data.get("games")
    if isinstance(games, dict):
        for key, g in games.items():
            if not isinstance(key, str) or not valid_key(key) or not isinstance(g, dict):
                continue
            last = g.get("last")
            out["games"][key] = {
                "name": str(g.get("name") or key)[:120],
                "source": str(g.get("source") or key.split(":", 1)[0])[:20],
                "last": float(last) if isinstance(last, (int, float)) and not isinstance(last, bool) else 0.0,
                "game_mode": g.get("game_mode") if g.get("game_mode") in GAME_MODE_CHOICES else "auto",
                "hdr": g.get("hdr") if g.get("hdr") in HDR_CHOICES else "default",
            }
    return out


_KEY = re.compile(r"(steam|heroic|lutris|umu|app):[^\s/]{1,200}")


def valid_key(key: str) -> bool:
    return bool(_KEY.fullmatch(key))


def load(path: Path | None = None) -> dict:
    if _c.VOORBEELD and path is None:
        return _clean(_preview_profiles())
    try:
        data = json.loads((path or profiles_file()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return _clean(data)


def save(data: dict, path: Path | None = None) -> bool:
    data = _clean(data)
    games = data["games"]
    if len(games) > KEEP:
        # The oldest go first, but a game with a choice of its own is kept as long as there is room.
        order = sorted(games, key=lambda k: (games[k]["game_mode"] != "auto" or games[k]["hdr"] != "default",
                                             games[k]["last"]))
        for key in order[:len(games) - KEEP]:
            del games[key]
    if _c.VOORBEELD and path is None:
        _c._VB["game_profiles"] = data
        return True
    path = path or profiles_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".new")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(path)
    except OSError:
        return False
    return True


def profile(data: dict, key: str) -> dict:
    """The choices for one game (the defaults for a game we do not know yet)."""
    g = data.get("games", {}).get(key) or {}
    return {"game_mode": g.get("game_mode", "auto"), "hdr": g.get("hdr", "default")}


def set_choice(key: str, game_mode: str | None = None, hdr: str | None = None, path: Path | None = None) -> bool:
    """Settings: a game's own choice. True when it is saved."""
    if not valid_key(key) or (game_mode is not None and game_mode not in GAME_MODE_CHOICES) or \
            (hdr is not None and hdr not in HDR_CHOICES):
        return False
    data = load(path)
    g = data["games"].get(key)
    if g is None:
        return False
    if game_mode is not None:
        g["game_mode"] = game_mode
    if hdr is not None:
        g["hdr"] = hdr
    return save(data, path)


def set_auto(on: bool, path: Path | None = None) -> bool:
    """Settings: 'Turn on with games'."""
    data = load(path)
    data["auto"] = bool(on)
    return save(data, path)


def remember(key: str, name: str, source: str, when: float, path: Path | None = None) -> dict:
    """The watcher: this game was just played (keeps its choices)."""
    data = load(path)
    g = data["games"].setdefault(key, {"game_mode": "auto", "hdr": "default"})
    g.update(name=name or g.get("name") or key, source=source, last=when)
    save(data, path)
    return data


def recent(data: dict, n: int = RECENT) -> list[tuple[str, dict]]:
    games = data.get("games", {})
    return sorted(games.items(), key=lambda kv: -kv[1].get("last", 0))[:n]


def hdr_overrides(data: dict) -> dict[str, int]:
    """How many games have HDR set to On and to Off of their own (Settings' dependency lines)."""
    counts = {"on": 0, "off": 0}
    for g in data.get("games", {}).values():
        if g.get("hdr") in counts:
            counts[g["hdr"]] += 1
    return counts


def wants_game_mode(data: dict, key: str) -> bool:
    """Should this game turn game mode on? Always on: yes; Off: no; Automatic: when 'Turn on with games' is on."""
    choice = profile(data, key)["game_mode"]
    return choice == "on" or (choice == "auto" and data.get("auto", True))


# --------------------------------------------------------------------------------------------- finding games ---

@dataclass
class Game:
    key: str
    name: str                    # its program's ('' while only helpers run)
    source: str
    pids: set[int] = field(default_factory=set)
    title: str = ""              # what the launcher says about it, when it does


def _digits(value: str | None) -> str:
    value = (value or "").strip()
    return value if value.isdigit() and value.strip("0") else ""


# How Heroic names a store in its links (and bugos_steam_shortcuts in its keys), and in a game's environment.
HEROIC_STORES = {"legendary": "epic", "gog": "gog", "nile": "amazon", "sideload": "sideload"}


def game_from_env(env: dict[str, str]) -> tuple[str, str, str] | None:
    """(key, source, title or '') of the game this environment belongs to, or None for a program that is no game."""
    heroic = (env.get("HEROIC_APP_NAME") or "").strip()
    if heroic:
        store = (env.get("HEROIC_APP_SOURCE") or env.get("HEROIC_APP_RUNNER") or "heroic").strip()
        return f"heroic:{_slug(HEROIC_STORES.get(store, store))}:{_slug(heroic)}", "heroic", ""
    if env.get("LUTRIS_GAME_UUID") and (env.get("GAME_NAME") or "").strip():
        name = env["GAME_NAME"].strip()
        return f"lutris:{_slug(name)}", "lutris", name
    umu = (env.get("GAMEID") or "").strip()
    if umu and umu.lower() not in ("0", "umu-0", "none", "default", "umu-default"):
        return f"umu:{_slug(umu)}", "umu", ""
    folder = _windows_game(env.get("WINEPREFIX") or "") if umu == "umu-default" else ""
    if folder:
        return f"umu:{_slug(folder)}", "umu", folder
    app = _digits(env.get("SteamAppId"))
    if app and len(app) > 10:
        app = ""        # a shortcut's 64-bit id in SteamAppId: use SteamGameId below
    app = app or _digits(env.get("SteamGameId"))
    if app:
        return None if app in STEAM_TOOLS else shortcut_game(app) or (f"steam:{app}", "steam", "")
    return ("umu:umu-default", "umu", "") if umu == "umu-default" else None


def _windows_game(prefix: str) -> str:
    """The folder in ~/Games that BugOS made for a Windows game (bugos-exe: one per game, with its name)."""
    games = Path(os.environ.get("BUGOS_GAMES_DIR") or Path.home() / "Games")
    try:
        folder = Path(prefix).resolve()
        return folder.name if prefix and folder.parent == games.resolve() else ""
    except (OSError, RuntimeError):
        return ""


def _shortcut(app: str) -> int:
    """The app id of a non-Steam shortcut (SteamGameId has it in the top half), or 0 for a game of Steam itself."""
    number = int(app) >> 32 or int(app)
    return number if number >= 2**31 else 0


def shortcut_game(app: str) -> tuple[str, str, str] | None:
    """The game behind a shortcut that BugOS added to Steam: (its key outside Steam, source, title). None when Steam
    is the only place where it is known: a game of Steam itself, a shortcut of your own, a Flatpak game."""
    if not _shortcut(app):
        return None
    import bugos_steam_shortcuts as ss
    game = ss.load_state().games.get(str(_shortcut(app)), {})
    source, _, rest = str(game.get("key") or "").partition(":")
    title = str(game.get("name") or "")
    if source == "heroic":
        runner, _, heroic = rest.partition(":")
        return f"heroic:{HEROIC_STORES.get(runner, runner)}:{_slug(heroic)}", "heroic", title
    if source in ("lutris", "windows") and title:
        source = "umu" if source == "windows" else source
        return f"{source}:{_slug(title)}", source, title
    return None


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", text.strip())[:80].strip("-") or "game"


def read_environ(path: Path) -> dict[str, str] | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    env: dict[str, str] = {}
    for item in raw.split(b"\0"):
        key, eq, value = item.partition(b"=")
        if eq and key in (b"SteamAppId", b"SteamGameId", b"HEROIC_APP_NAME", b"HEROIC_APP_SOURCE",
                          b"HEROIC_APP_RUNNER", b"LUTRIS_GAME_UUID", b"GAME_NAME", b"GAMEID", b"WINEPREFIX"):
            env[key.decode("ascii")] = value.decode("utf-8", "replace")
    return env


def _comm(proc: Path, pid: int) -> str:
    try:
        return (proc / str(pid) / "comm").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


class Scanner:
    """The games that run now, from /proc. Each process is read once while it lives (its environment and name),
    except that a young process is read again on the next two scans: one that was caught between fork and exec still
    had its parent's environment."""

    RECHECK = 2

    def __init__(self, proc: Path | None = None, uid: int | None = None):
        self.proc = proc or Path(os.environ.get("BUGOS_PROC", "/proc"))
        self.uid = os.getuid() if uid is None else uid
        self.cache: dict[int, tuple[tuple[str, str, str] | None, str, int]] = {}

    def look(self, pid: int) -> tuple[tuple[str, str, str] | None, str]:
        base = self.proc / str(pid)
        try:
            if base.stat().st_uid != self.uid:
                return None, ""
        except OSError:
            return None, ""
        env = read_environ(base / "environ")
        return (game_from_env(env) if env else None), _comm(self.proc, pid)

    def scan(self, extra_pids: set[int] | None = None) -> tuple[dict[str, Game], bool]:
        """({key: Game}, a launcher runs). extra_pids: gamemoded's clients (a game even without a launcher's
        variables)."""
        try:
            pids = {int(p.name) for p in self.proc.iterdir() if p.name.isdigit()}
        except OSError:
            return {}, False
        for gone in set(self.cache) - pids:
            del self.cache[gone]
        games: dict[str, Game] = {}
        launcher = False
        for pid in sorted(pids):
            cached = self.cache.get(pid)
            if cached is None or (cached[0] is None and cached[2] < self.RECHECK):
                found, comm = self.look(pid)
                self.cache[pid] = (found, comm, cached[2] + 1 if cached else 0)
            found, comm, _seen = self.cache[pid]
            if comm in LAUNCHERS:
                launcher = True
            if found is None and extra_pids and pid in extra_pids and comm:
                found = (f"app:{_slug(comm)}", "app", comm)
            if found is None:
                continue
            key, source, title = found
            g = games.setdefault(key, Game(key, "", source))
            g.title = g.title or title
            g.pids.add(pid)
            if not g.name and comm and comm.lower() not in HELPERS:
                # Without .exe, also when the kernel cut the name off (it keeps 15 characters).
                g.name = re.sub(r"(?i)\.exe$" if len(comm) < 15 else r"(?i)\.(e(xe?)?)?$", "", comm)
        return games, launcher


# -------------------------------------------------------------------------------------------- Steam names ---

def steam_roots() -> list[Path]:
    """Where Steam keeps its libraries: the Flatpak (how BugOS installs it) and a native Steam."""
    home = Path.home()
    data = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    return [home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
            home / ".var/app/com.valvesoftware.Steam/data/Steam", data / "Steam", home / ".steam/steam"]


def steam_libraries(roots: list[Path] | None = None) -> list[Path]:
    """Every steamapps folder: the roots, and the extra libraries in libraryfolders.vdf ("path" lines)."""
    found: list[Path] = []
    for root in roots if roots is not None else steam_roots():
        apps = root / "steamapps"
        if apps.is_dir() and apps not in found:
            found.append(apps)
        try:
            text = (apps / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in re.finditer(r'"path"\s+"([^"]+)"', text):
            lib = Path(m.group(1).replace("\\\\", "\\")) / "steamapps"
            if lib.is_dir() and lib not in found:
                found.append(lib)
    return found


def steam_name(appid: str, roots: list[Path] | None = None) -> str:
    """The game's name from its appmanifest ('' when we cannot find it)."""
    if not appid.isdigit():
        return ""
    for lib in steam_libraries(roots):
        try:
            text = (lib / f"appmanifest_{appid}.acf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.search(r'^\s*"name"\s+"([^"]*)"', text, re.M)
        if m and m.group(1).strip():
            return m.group(1).strip()
    return ""


_STEAM_UNIT = re.compile(r"app-steam-app(\d+)-[^/]*\.scope")


def steam_unit_app(unit: str) -> str:
    """'app-steam-app394360-1234.scope' -> '394360' ('' for any other unit)."""
    m = _STEAM_UNIT.fullmatch(unit or "")
    return m.group(1) if m else ""


def _number(key: str) -> str:
    """What is left when a game has no name at all: the launcher's id for it."""
    return key.split(":")[-1]


def launcher_title(key: str, roots: list[Path] | None = None) -> str:
    """The game's title in the lists of its launcher: Steam (its games and its non-Steam shortcuts) and Heroic."""
    source, number = key.split(":")[0], _number(key)
    if source == "steam" and not (number.isdigit() and _shortcut(number)):
        return steam_name(number, roots)
    if source not in ("steam", "heroic"):
        return ""
    import bugos_steam_shortcuts as ss
    try:
        if source == "steam":
            return ss.shortcut_name(_shortcut(number))
        return next((g.name for g in ss.heroic_games() if _slug(g.key.split(":", 2)[2]) == number), "")
    except Exception as e:  # noqa: BLE001  odd files of another program never stop the watcher
        log(f"no title for {key}: {e}")
        return ""


def display_name(game: Game, roots: list[Path] | None = None, known: str = "") -> str:
    """The name a person knows: the launcher's title for it, else the name we remembered before ('known'), else that
    of its program. Not the name of a helper, which an earlier version could remember."""
    title, number = launcher_title(game.key, roots) or game.title, _number(game.key)
    if title:
        return title
    if known and known not in (game.key, number) and known not in HELPERS:
        return known
    return game.name or number


# ----------------------------------------------------------------------------------------------- HDR ---

def hdr_switch(want_on: bool, hdr_mod=None) -> tuple[dict[str, bool] | None, str]:
    """Turn HDR on or off on every screen that can do HDR and is on, through the same backend as Settings > Display
    (bugos_display_hdr: kscreen-doctor, HDR together with wide colour gamut). ({monitor: how it was} for the ones we
    changed, by KWin's own name for the monitor or else its connector, or None when it failed; a reason for the journal)."""
    if hdr_mod is None:
        import bugos_display_hdr as hdr_mod
    screens = hdr_mod.read()
    if screens is None:
        return None, "kscreen-doctor did not answer"
    targets = [s for s in screens.values() if s.enabled and s.hdr_capable]
    if not targets:
        return {}, "no screen with HDR"
    change = [s for s in targets if s.hdr_on != want_on]
    if not change:
        return {}, "already " + ("on" if want_on else "off")
    result = hdr_mod.apply([hdr_mod.hdr_step(s.name, want_on) for s in change])
    if not result.ok:
        return None, f"kscreen-doctor: {result.reason}"
    monitors = _monitors()
    return {monitors.get(s.name, s.name): s.hdr_on for s in change}, "switched " + ", ".join(s.name for s in change)


def _monitors() -> dict[str, str]:
    """{connector: KWin's own name for the monitor on it}, as far as it gives one."""
    import bugos_display_revert
    return dict(line.split(".")[1:] for line in bugos_display_revert.monitor_lines())


def _plugged_in() -> set[str]:
    """The connectors with a monitor, by the kernel: nothing has to be started for it."""
    import bugos_display_revert
    return bugos_display_revert._connected()


def hdr_restore(before: dict[str, bool], hdr_mod=None) -> tuple[dict[str, bool], str]:
    """Put the monitors back as they were before a game (as hdr_switch gave them). (The ones that could not go back now,
    such as a television that is off; a line for the journal)."""
    if not before:
        return {}, "nothing to restore"
    if hdr_mod is None:
        import bugos_display_hdr as hdr_mod
    screens = hdr_mod.read()
    if screens is None:
        return before, "kscreen-doctor did not answer"
    connector = {monitor: name for name, monitor in _monitors().items()}
    steps, changed, left = [], [], {}
    for monitor, was in before.items():
        s = screens.get(connector.get(monitor, monitor))
        if s is None:
            left[monitor] = was
        elif s.hdr_capable and s.hdr_on == was:
            changed.append(s.name)     # by hand, while the game ran
        elif s.hdr_capable:
            steps.append(hdr_mod.hdr_step(s.name, was))
    result = hdr_mod.apply(steps)
    if not result.ok:
        return before, f"restore failed ({result.reason}) {' '.join(steps)}"
    return left, (f"restored {' '.join(steps)}" if steps else "nothing to restore") + \
        (f" ({', '.join(changed)} changed meanwhile)" if changed else "") + \
        (f" ({', '.join(left)} not there: once it is back)" if left else "")


# ------------------------------------------------------------------------------------------- the decisions ---

# Seconds until a monitor that could not be put back is tried again: longer and longer, a television can stay off for days.
# As soon as something is plugged in or out it starts again.
HDR_FIRST, HDR_LAST = 30.0, 600.0


class Engine:
    """What the watcher does when games come and go. Everything it touches is injected, so the tests can run it.

    Game mode: a game that wants it (wants_game_mode) turns it on when it starts, unless it is on already (then it is
    yours and stays yours). When the last game that wants it ends, the watcher turns off what it turned on. Turned
    off by hand while a game runs: it stays off for that game.
    HDR: a game with its own HDR setting (On or Off) switches the screens when it starts; when it ends they go back.
    A screen that is off by then goes back once it is there again, also after the next sign-in.
    """

    def __init__(self, game_mode_on, set_game_mode, hdr_switch_fn=hdr_switch, hdr_restore_fn=hdr_restore,
                 clock=time.monotonic, wall=time.time, profiles: Path | None = None, session: Path | None = None,
                 roots: list[Path] | None = None, hdr_allowed=lambda: True):
        self.game_mode_on = game_mode_on
        self.set_game_mode = set_game_mode
        self.hdr_switch_fn = hdr_switch_fn
        self.hdr_restore_fn = hdr_restore_fn
        self.clock = clock
        self.wall = wall
        self.profiles = profiles
        self.session = session or session_file()
        self.roots = roots
        self.hdr_allowed = hdr_allowed
        self.running: dict[str, Game] = {}
        self.missing_since: dict[str, float] = {}
        self.names: dict[str, str] = {}
        self.declined: set[str] = set()
        self.choices: dict[str, dict] = {}                   # each running game's choices, as last applied
        s = self.read_session()
        self.ours: str | None = s.get("game_mode_by")        # the game that turned game mode on
        self.hdr_by: str | None = s.get("hdr_by")             # the game whose HDR setting holds the screens
        self.hdr_before: dict[str, bool] = s.get("hdr_before") or {}
        self.hdr_pause, self.hdr_next = HDR_FIRST, 0.0       # the next try to put them back, when that did not work
        self.hdr_plugs: set[str] | None = None
        self.hdr_said = ""

    # -- the session file: what we changed, for a restart of the watcher ---------------------------------------
    def read_session(self) -> dict:
        try:
            data = json.loads(self.session.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        before = data.get("hdr_before")
        data["hdr_before"] = {str(k): bool(v) for k, v in before.items()} if isinstance(before, dict) else {}
        return data

    def write_session(self) -> None:
        data = {"game_mode_by": self.ours, "hdr_by": self.hdr_by, "hdr_before": self.hdr_before}
        try:
            if not self.ours and not self.hdr_by:
                self.session.unlink(missing_ok=True)
                return
            self.session.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.session.with_name(self.session.name + ".new")
            tmp.write_text(json.dumps(data) + "\n", encoding="utf-8")
            tmp.replace(self.session)
        except OSError as e:
            log(f"cannot write {self.session}: {e}")

    def name(self, key: str) -> str:
        return self.names.get(key, key)

    # -- the steps ---------------------------------------------------------------------------------------------
    def start(self) -> None:
        """At start-up: a previous watcher (or session) left something on for games that no longer run."""
        if self.ours or self.hdr_by:
            log(f"left over from before: game mode by {self.ours}, HDR by {self.hdr_by}; restored if no game runs")
        self.mend_names()

    def mend_names(self) -> None:
        """What an earlier version remembered under the name of a helper ('legendary', 'sleep', 'timeout') gets the
        game's title. Without one it goes, unless you made a choice for it: it is back the next time you play it."""
        data = load(self.profiles)
        games = data["games"]
        wrong = [k for k, g in games.items() if g["name"] in HELPERS]
        for key in wrong:
            old = games.pop(key)
            number = _number(key)
            now = shortcut_game(number) if old["source"] == "steam" and number.isdigit() else None
            game = Game((now or [key])[0], "", now[1] if now else old["source"], title=now[2] if now else "")
            name = display_name(game, self.roots)
            if game.key not in games and (name != number or old["game_mode"] != "auto" or old["hdr"] != "default"):
                games[game.key] = {**old, "name": name, "source": game.source}
            log(f"{key} was remembered as {old['name']}: now {name}")
        if wrong:
            save(data, self.profiles)

    def update(self, games: dict[str, Game]) -> None:
        now = self.clock()
        self.check_user()
        for key, game in games.items():
            self.missing_since.pop(key, None)
            if key not in self.running:
                self.running[key] = game
                self.started(game)
            else:
                self.running[key].pids = game.pids
                if game.name and self.name(key) == _number(key) != game.name:   # until now only helpers ran
                    self.names[key] = game.name
                    remember(key, game.name, game.source, self.wall(), self.profiles)
                    log(f"{key} is {game.name}")
        for key in list(self.running):
            if key in games:
                continue
            since = self.missing_since.setdefault(key, now)
            if now - since >= ENDING_GRACE:
                del self.running[key]
                self.missing_since.pop(key, None)
                self.ended(key)
        # Left over from a previous watcher, or from a screen that was off, for a game that no longer runs.
        if self.ours and self.ours not in self.running and not self.missing_since.get(self.ours):
            self.ended(self.ours, leftover=True)
        if self.hdr_by and self.hdr_by not in self.running and self.hdr_by != self.ours \
                and not self.missing_since.get(self.hdr_by):
            if _plugged_in() != self.hdr_plugs:
                self.end_hdr(self.hdr_by)
            elif now >= self.hdr_next:
                self.end_hdr(self.hdr_by, min(self.hdr_pause * 2, HDR_LAST))

    def check_user(self) -> None:
        """Game mode turned off by hand while our game runs: that is the user's choice for this game now."""
        if self.ours and self.ours in self.running and not self.game_mode_on():
            log(f"game mode turned off by hand while {self.name(self.ours)} runs: it stays off for this game")
            self.declined.update(self.running)
            self.ours = None
            self.write_session()

    def started(self, game: Game) -> None:
        known = (load(self.profiles)["games"].get(game.key) or {}).get("name", "")
        name = display_name(game, self.roots, known)
        self.names[game.key] = name
        data = remember(game.key, name, game.source, self.wall(), self.profiles)
        choice = profile(data, game.key)
        self.choices[game.key] = choice
        log(f"game started: {name} ({game.key}, pids {sorted(game.pids)[:5]}); game mode {choice['game_mode']}, "
            f"HDR {choice['hdr']}, Turn on with games {'on' if data['auto'] else 'off'}")
        self.apply_game_mode(game.key, data)
        self.apply_hdr(game.key, choice["hdr"])

    def apply_game_mode(self, key: str, data: dict) -> None:
        if key in self.declined:
            return
        if not wants_game_mode(data, key):
            log(f"{self.name(key)}: game mode not turned on (its choice: {profile(data, key)['game_mode']}, "
                f"Turn on with games {'on' if data['auto'] else 'off'})")
            return
        if self.game_mode_on():
            log(f"{self.name(key)}: game mode is on already" + (f" (for {self.name(self.ours)})" if self.ours else
                                                                 " (turned on by you: it stays on afterwards)"))
            return
        if self.set_game_mode(True):
            self.ours = key
            self.write_session()
            log(f"{self.name(key)}: game mode turned on")
        else:
            log(f"{self.name(key)}: could not turn game mode on")

    def apply_hdr(self, key: str, choice: str) -> None:
        if choice not in ("on", "off"):
            return
        if not self.hdr_allowed():
            log(f"{self.name(key)}: HDR {choice} not applied (not a desktop session with KWin)")
            return
        if self.hdr_by and self.hdr_by != key and self.hdr_by in self.running:
            log(f"{self.name(key)}: HDR {choice} not applied: {self.name(self.hdr_by)} set HDR first")
            return
        want = choice == "on"
        before, reason = self.hdr_switch_fn(want)
        log(f"{self.name(key)}: HDR {choice}: {reason}")
        if before is None or (not before and not self.hdr_before):
            return      # failed, or nothing changed (and nothing of ours, from before a restart or another game, to keep)
        self.hdr_by = key
        self.hdr_before = {**before, **self.hdr_before}
        self.write_session()

    def ended(self, key: str, leftover: bool = False) -> None:
        name = self.name(key)
        if not leftover:
            log(f"game ended: {name} ({key})")
        self.declined.discard(key)
        if self.ours == key:
            data = load(self.profiles)
            heir = next((k for k in self.running if wants_game_mode(data, k) and k not in self.declined), None)
            if heir:
                self.ours = heir
                log(f"game mode stays on for {self.name(heir)}")
            else:
                self.ours = None
                if self.game_mode_on():
                    ok = self.set_game_mode(False)
                    log(f"{name}: game mode turned off" if ok else f"{name}: could not turn game mode off")
            self.write_session()
        if self.hdr_by == key:
            self.end_hdr(key)
        if not self.running:
            self.declined.clear()

    def end_hdr(self, key: str, pause: float = HDR_FIRST) -> None:
        """The screens go back as they were. What cannot now stays in the session file, and update() tries it again."""
        left, said = self.hdr_restore_fn(self.hdr_before) if self.hdr_allowed() else \
            (self.hdr_before, "not a desktop session with KWin")
        if said != self.hdr_said:
            log(f"{self.name(key)}: HDR back as before: {said}")
        self.hdr_said = said if left else ""
        self.hdr_by, self.hdr_before = key if left else None, left
        self.hdr_plugs, self.hdr_pause, self.hdr_next = _plugged_in(), pause, self.clock() + pause
        self.write_session()

    def profiles_changed(self) -> None:
        """A choice changed in Settings while games run: apply it now. Only what changed for a running game counts
        (the file also changes when a game starts and is remembered)."""
        data = load(self.profiles)
        for key in list(self.running):
            choice = profile(data, key)
            was = self.choices.get(key, choice)
            self.choices[key] = choice
            if choice["game_mode"] != was["game_mode"]:
                log(f"{self.name(key)}: game mode choice is now {choice['game_mode']}")
                self.declined.discard(key)
                if self.ours == key and not wants_game_mode(data, key):
                    heir = next((k for k in self.running if k != key and wants_game_mode(data, k)), None)
                    self.ours = heir
                    if heir is None and self.game_mode_on():
                        self.set_game_mode(False)
                        log(f"{self.name(key)}: game mode turned off")
                    self.write_session()
                elif not self.ours and wants_game_mode(data, key):
                    self.apply_game_mode(key, data)
            if choice["hdr"] != was["hdr"]:
                if self.hdr_by == key:
                    self.end_hdr(key)
                self.apply_hdr(key, choice["hdr"])

    def stop(self) -> None:
        """The watcher stops (sign-out): put the screens back; game mode is put back by the next start."""
        if self.hdr_by:
            self.end_hdr(self.hdr_by)

    def busy(self) -> bool:
        return bool(self.running or self.missing_since)
