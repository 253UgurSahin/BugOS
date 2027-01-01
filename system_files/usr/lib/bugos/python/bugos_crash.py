"""What to do when a program crashes: the logic behind 'X stopped working' (instead of KDE's DrKonqi).

How a crash reaches us:
  the kernel -> systemd-coredump (saves the core dump) -> drkonqi-coredump-processor (root, sends the journal entry
  of that crash to the user's socket /run/user/UID/drkonqi-coredump-launcher) -> systemd starts
  drkonqi-coredump-launcher@.service for that connection. BugOS replaces only that last program (drop-in
  50-bugos.conf): /usr/libexec/bugos-crash-launcher reads the entry and decides with this module:

  - an app you opened (it has a visible .desktop file) and that is now really gone: the BugOS window
    'X stopped working' (bugos-app-stopped), with Reopen;
  - a background part (kded, a helper, a tab of a browser), a crash from before you signed in (pickup), or the
    same app again within a minute: nothing on screen, only a line in the log;
  - an entry we cannot read: KDE's own launcher gets exactly the same bytes (the safety net).

Only the standard library: the launcher runs before any window exists.
"""
from __future__ import annotations

import configparser
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import bugos_files_silent as silent

# Crashes of these never get a window: they restart by themselves, or they are the desktop itself.
QUIET_EXES = {"plasmashell", "kwin_wayland", "kwin_x11", "kded6", "kded5", "ksmserver", "krunner", "kactivitymanagerd",
              "xdg-desktop-portal", "xdg-desktop-portal-kde", "pipewire", "wireplumber", "Xwayland", "drkonqi",
              "bugos-app-stopped", "bugos-crash-launcher"}
REPEAT_SECONDS = 60          # the same app again within this time: no second window (a crash loop)
# Touched by udev (62-bugos-gpu-reset.rules) each time the kernel says that it reset a graphics card.
GPU_RESET_STAMP = "/run/bugos-gpu-reset"
GPU_RESET_BEFORE = 15        # a program can crash while the reset is still going on
GPU_RESET_AFTER = 60         # or some seconds later, when it first notices


@dataclass
class Crash:
    pid: int = 0
    uid: int = -1
    exe: str = ""            # /usr/bin/kate
    comm: str = ""           # kate (at most 15 characters, from the kernel)
    cmdline: str = ""
    signal: str = ""         # SIGSEGV
    unit: str = ""           # app-org.kde.kate-1a2b3c.scope
    cgroup: str = ""         # /user.slice/user-1000.slice/user@1000.service/app.slice/app-org.kde.kate-1a2b3c.scope
    timestamp: float = 0.0   # seconds since 1970
    pickup: bool = False     # sent again at sign-in, for a crash from an earlier session
    extra: dict = field(default_factory=dict)


@dataclass
class App:
    desktop_id: str          # org.kde.kate
    path: str                # /usr/share/applications/org.kde.kate.desktop
    name: str
    icon: str = ""
    exec_line: str = ""
    uri: str = ""            # what Reopen hands to the app: steam://rungameid/<id> for a Steam game


def _text(v) -> str:
    """Journal fields come as text, or as a list of byte values when they are not valid UTF-8."""
    if v is None:
        return ""
    if isinstance(v, list):
        if v and all(isinstance(x, int) for x in v):
            return bytes(x & 0xFF for x in v).decode("utf-8", "replace")
        return _text(v[0]) if v else ""
    return str(v)


def _int(v, default: int = 0) -> int:
    try:
        return int(_text(v).strip())
    except ValueError:
        return default


def parse_entry(data: bytes | str) -> Crash | None:
    """The JSON of one journal entry (as the processor sends it) -> Crash, or None if it is not a crash entry."""
    try:
        d = json.loads(data)
    except (ValueError, TypeError):
        return None
    if not isinstance(d, dict):
        return None
    if not any(k.startswith("COREDUMP_") for k in d):
        return None
    ts = _int(d.get("COREDUMP_TIMESTAMP"), 0)
    return Crash(
        pid=_int(d.get("COREDUMP_PID")), uid=_int(d.get("COREDUMP_UID"), -1),
        exe=_text(d.get("COREDUMP_EXE")), comm=_text(d.get("COREDUMP_COMM")),
        cmdline=_text(d.get("COREDUMP_CMDLINE")),
        signal=_text(d.get("COREDUMP_SIGNAL_NAME")) or _signal_name(_int(d.get("COREDUMP_SIGNAL"), 0)),
        unit=_text(d.get("COREDUMP_USER_UNIT")) or _text(d.get("COREDUMP_UNIT")),
        cgroup=_text(d.get("COREDUMP_CGROUP")),
        timestamp=ts / 1_000_000 if ts > 10**12 else float(ts),
        pickup=bool(_text(d.get("_DRKONQI_PICKUP"))),
        extra={k: _text(v) for k, v in d.items() if k in ("COREDUMP_FILENAME", "MESSAGE")},
    )


def _signal_name(n: int) -> str:
    return {4: "SIGILL", 5: "SIGTRAP", 6: "SIGABRT", 7: "SIGBUS", 8: "SIGFPE", 11: "SIGSEGV"}.get(n, f"{n}" if n else "")


def _unescape(s: str) -> str:
    """systemd unit name escaping: '\\x2d' -> '-'."""
    raw = re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), s)
    try:
        return raw.encode("latin-1").decode("utf-8")      # escaped bytes of UTF-8 ('\\xc3\\xaf' -> 'ï')
    except (UnicodeEncodeError, UnicodeDecodeError):
        return raw


def desktop_id_from_unit(unit: str) -> str:
    """'app-org.kde.kate-1a2b.scope', 'app-org.kde.kate@1a2b.service', 'app-flatpak-org.gimp.GIMP-1234.scope'
    -> the .desktop id ('' when the unit is not an app started by the desktop, such as a service or a terminal)."""
    unit = unit.rsplit("/", 1)[-1]
    m = re.fullmatch(r"app-(.+?)(?:@[^@]*)?\.(scope|service)", unit)
    if not m:
        return ""
    rest = m.group(1)
    if "@" in unit:
        name = rest                                   # app-<id>@<random>.service
    else:
        name = rest.rsplit("-", 1)[0] if "-" in rest else rest   # app-<id>-<random>.scope
    name = name.removeprefix("flatpak-")
    # A launcher prefix some desktops add: 'app-gnome-<id>-<n>.scope', 'app-kde-<id>'.
    for prefix in ("gnome-", "kde-"):
        if name.startswith(prefix) and "." in name[len(prefix):]:
            name = name[len(prefix):]
    return _unescape(name)


def data_dirs() -> list[Path]:
    home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    rest = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    dirs = [home] + [Path(p) for p in rest.split(":") if p]
    for extra in (Path.home() / ".local/share/flatpak/exports/share", Path("/var/lib/flatpak/exports/share")):
        if extra not in dirs:
            dirs.append(extra)
    return dirs


def _language() -> str:
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        v = os.environ.get(var, "")
        if v:
            return v.split(":")[0].split(".")[0]
    return ""


def read_desktop(path: Path) -> App | None:
    """A visible app (.desktop, Type=Application, not NoDisplay or Hidden) -> App; anything else -> None."""
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    try:
        cp.read_string(silent.text_of(path))
    except (OSError, configparser.Error):
        return None
    if not cp.has_section("Desktop Entry"):
        return None
    e = cp["Desktop Entry"]
    if e.get("Type", "Application") != "Application":
        return None
    if e.get("NoDisplay", "").lower() == "true" or e.get("Hidden", "").lower() == "true":
        return None
    lang = _language()
    name = ""
    for key in (f"Name[{lang}]", f"Name[{lang.split('_')[0]}]", "Name"):
        if lang or key == "Name":
            name = e.get(key, "")
            if name:
                break
    if not name:
        return None
    return App(desktop_id=path.stem, path=str(path), name=name, icon=e.get("Icon", ""),
               exec_line=e.get("TryExec", "") + "\n" + e.get("Exec", ""))


def find_desktop(desktop_id: str) -> App | None:
    if not desktop_id or "/" in desktop_id:
        return None
    for d in data_dirs():
        p = d / "applications" / f"{desktop_id}.desktop"
        if silent.is_file(p):
            return read_desktop(p)
    return None


def _exec_names(exec_line: str) -> set[str]:
    """The program names in Exec/TryExec: 'env FOO=1 /usr/bin/kate -b %U' -> {'kate'}."""
    names = set()
    for line in exec_line.splitlines():
        words = [w for w in line.split() if w and not w.startswith("%")]
        while words and (words[0] == "env" or "=" in words[0]):
            words.pop(0)
        if words:
            names.add(os.path.basename(words[0].strip('"\'')))
    return names - {"", "flatpak", "sh", "bash", "python3", "python"}


def _crash_names(c: Crash) -> set[str]:
    names = {os.path.basename(c.exe), c.comm}
    words = c.cmdline.split()
    if len(words) > 1 and os.path.basename(words[0]).startswith("python"):
        names.add(os.path.basename(words[1]))        # a script: /usr/bin/python3 /usr/bin/bugos-fotos
    return {n for n in names if n}


def find_app_by_exe(c: Crash) -> App | None:
    """Without an app unit (started some other way): the visible app whose Exec is this program."""
    names = _crash_names(c)
    if not names:
        return None
    seen = set()
    for d in data_dirs():
        folder = d / "applications"
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("*.desktop")):
            if p.name in seen:
                continue
            seen.add(p.name)
            app = read_desktop(p)
            if app is None:
                continue
            exe_names = _exec_names(app.exec_line)
            if exe_names & names or any(n[:15] == c.comm for n in exe_names if c.comm and len(c.comm) == 15):
                return app
    return None


def app_still_running(c: Crash, sys_fs: str = "/sys/fs/cgroup") -> bool:
    """Is something of the same app still running? Then only a helper or a tab crashed, not the app itself.
    Only for an app unit: a shared cgroup (the desktop shell, a terminal) says nothing about the app."""
    if not c.cgroup or not desktop_id_from_unit(c.cgroup):
        return False
    procs = Path(sys_fs + c.cgroup) / "cgroup.procs"
    try:
        alive = [int(x) for x in procs.read_text().split() if x.strip()]
    except (OSError, ValueError):
        return False                 # the scope is gone: the whole app is gone
    return any(p != c.pid for p in alive)


# Folders in steamapps/common that hold Steam's own tools, not a game you started.
STEAM_TOOLS = ("Proton", "SteamLinuxRuntime", "Steamworks")
_COMMON = "/steamapps/common/"


def steam_game(c: Crash) -> App | None:
    """The Steam game whose program crashed: Steam runs it in its own unit, but Steam itself did not stop.
    None for anything that is not in a game's folder."""
    before, found, after = c.exe.partition(_COMMON)
    folder, inside, _ = after.partition("/")
    if not found or not inside or folder.startswith(STEAM_TOOLS):
        return None
    name, appid = _manifest(Path(before) / "steamapps", folder)
    if not appid:                       # a path of Steam's sandbox that the host does not have
        import bugos_game_profiles
        for lib in bugos_game_profiles.steam_libraries():
            name, appid = _manifest(lib, folder)
            if appid:
                break
    steam = find_desktop("com.valvesoftware.Steam") or find_desktop("steam")
    return App(desktop_id=f"steam-game-{appid or folder}", name=name or folder,
               path=steam.path if steam and appid else "", icon=steam.icon if steam else "",
               uri=f"steam://rungameid/{appid}" if appid else "")


def _manifest(steamapps: Path, folder: str) -> tuple[str, str]:
    """(name, app id) of the game installed in steamapps/common/<folder>, from its appmanifest ('' when none)."""
    try:
        manifests = sorted(steamapps.glob("appmanifest_*.acf"))
    except OSError:
        return "", ""
    for path in manifests:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        values = dict(re.findall(r'^\s*"(appid|name|installdir)"\s+"([^"]*)"', text, re.M))
        if values.get("installdir") == folder and values.get("appid", "").isdigit():
            return values.get("name", "").strip(), values["appid"]
    return "", ""


@dataclass
class Decision:
    show: bool
    reason: str
    app: App | None = None


def decide(c: Crash | None, uid: int, seen: dict[str, float] | None = None, now: float | None = None,
           sys_fs: str = "/sys/fs/cgroup") -> Decision:
    """Show the window, or stay quiet (with the reason, for the log)?"""
    if c is None:
        return Decision(False, "unreadable")
    if c.uid not in (-1, uid):
        return Decision(False, "other user")
    if c.pickup:
        return Decision(False, "from an earlier session")
    exe = os.path.basename(c.exe) or c.comm
    if exe in QUIET_EXES or c.comm in QUIET_EXES:
        return Decision(False, f"part of the desktop ({exe})")
    app = steam_game(c)
    if app is not None:
        if "crash" in exe.lower():          # a game's own crash reporter: the game itself says what happened
            return Decision(False, f"{app.name}: its crash reporter ({exe})", app)
    else:
        unit_id = desktop_id_from_unit(c.unit or c.cgroup)
        if unit_id:
            app = find_desktop(unit_id)
        if app is None:
            app = find_app_by_exe(c)
        if app is None:
            return Decision(False, f"not an app ({exe})")
        if app_still_running(c, sys_fs):
            return Decision(False, f"{app.name} is still running (a helper or tab crashed)", app)
    now = time.time() if now is None else now
    if seen is not None:
        last = seen.get(app.desktop_id)
        if last is not None and now - last < REPEAT_SECONDS:
            return Decision(False, f"{app.name} crashed again within {REPEAT_SECONDS} s", app)
        seen[app.desktop_id] = now
    return Decision(True, "app", app)


def seen_file() -> Path:
    rt = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(rt) / "bugos-crashes.json"


def load_seen(path: Path) -> dict[str, float]:
    try:
        d = json.loads(path.read_text())
        return {str(k): float(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def save_seen(path: Path, seen: dict[str, float], now: float | None = None) -> None:
    now = time.time() if now is None else now
    keep = {k: v for k, v in seen.items() if now - v < 24 * 3600}
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(keep))
        os.replace(tmp, path)
    except OSError:
        pass


def gpu_was_reset(when: float) -> bool:
    """Was the graphics card reset around this moment? Then that is what closed the program."""
    try:
        reset = os.stat(os.environ.get("BUGOS_GPU_RESET_STAMP") or GPU_RESET_STAMP).st_mtime
    except OSError:
        return False
    return -GPU_RESET_BEFORE <= when - reset <= GPU_RESET_AFTER


def gpu_tuned() -> bool:
    """Custom clocks, voltage or power on a graphics card (a fan curve alone does not hang a card)."""
    import bugos_gpu
    return any(not key.startswith(("fan", "zero")) for values in bugos_gpu.tuned().values() for key in values)


def window_request(c: Crash, app: App) -> dict:
    """What the window needs (one line of JSON on its command line)."""
    request = {"name": app.name, "icon": app.icon, "desktop": app.path, "id": app.desktop_id, "exe": c.exe,
               "signal": c.signal, "pid": c.pid, "time": c.timestamp or time.time()}
    if app.uri:
        request["uri"] = app.uri
    if gpu_was_reset(request["time"]):
        request["gpu_reset"] = True
        request["gpu_tuned"] = gpu_tuned()
    return request


def kde_wanted() -> bool:
    """Always KDE's DrKonqi: BUGOS_CRASH=kde, or the file ~/.config/bugos/drkonqi."""
    if os.environ.get("BUGOS_CRASH") == "kde":
        return True
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return (config / "bugos" / "drkonqi").exists()


SIGNAL_TEXT = {
    "SIGSEGV": ("het las of schreef geheugen dat niet van hem was", "it read or wrote memory that was not its own"),
    "SIGABRT": ("het stopte zichzelf na een fout", "it stopped itself after an error"),
    "SIGBUS": ("een bestand of geheugen was ineens weg", "a file or memory suddenly went away"),
    "SIGFPE": ("een rekenfout (zoals delen door nul)", "a calculation error (like dividing by zero)"),
    "SIGILL": ("een opdracht die de processor niet kent", "an instruction the processor does not know"),
    "SIGTRAP": ("een stop voor foutzoekers", "a stop for debuggers"),
}
