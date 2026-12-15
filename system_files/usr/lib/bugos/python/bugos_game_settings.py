"""Settings > Apps and gaming: what game mode holds off right now, and games in gamescope. No Qt: unit-tested in
tools/test_settings_gaming.py.

Three things the Settings page needs from the parts of Game mode 2.0 (docs/GAME_MODE.md):

- What game mode paused right now. bugos-game-mode writes it to ~/.config/bugos/game-mode-paused, one line per thing,
  "<kind>\\t<unit>"; here each unit gets a name a person understands ("Cloud backup").
- The render size for bugos-scope: BUGOS_SCOPE_RENDER in ~/.config/environment.d (a preset: quality, balanced,
  performance or ultra-performance, the FSR 1 ratios in bugos_scope.PRESETS), the way 'HDR in games' writes its
  variable. bugos-scope reads it when a game starts.
- The launch options to paste in Steam. Steam from Flathub (how BugOS installs it) cannot see /usr/bin/bugos-scope
  inside its sandbox, so it gets the gamescope line bugos-scope would run (bugos_scope.steam_launch_options, for the
  screen as it is now). That needs the Flathub add-on org.freedesktop.Platform.VulkanLayer.gamescope, in the branch of
  Steam's own runtime (Steam's manifest: org.freedesktop.Platform 26.08 in 2026-12); Settings can install it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import bugos_config as _c
import bugos_display_hdr as _hdr
import bugos_scope as _scope
from bugos_base import t

STEAM_ID = "com.valvesoftware.Steam"
LAYER = "org.freedesktop.Platform.VulkanLayer.gamescope"
RENDER_VARIABLE = "BUGOS_SCOPE_RENDER"
RENDER_FILE_NAME = "80-bugos-scope.conf"
# "" is the screen's own size (no FSR); the others are bugos_scope's presets, smallest step first.
RENDER_CHOICES = ("", "quality", "balanced", "performance", "ultra-performance")
LAYER_INSTALL_TIMEOUT = 30 * 60   # seconds: a slow connection, but never forever


def _run(*cmd: str, timeout: int = 10) -> tuple[int, str]:
    if not shutil.which(cmd[0]):
        return 127, ""
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, check=False)
        return r.returncode, r.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return 1, ""


RUN = _run   # tests put a fake here


def config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


# ------------------------------------------------------------------------------------- what game mode paused ---

# The units bugos-game-mode pauses (GAME_TIMERS, GAME_SERVICES and Baloo), by the name a person knows them by. A
# timer and its service are one thing for the user.
UNITS = ("bugos-updatecheck", "bugos-update-doosjes", "flatpak-user-update", "bugos-cloud-backup", "kde-baloo")


def unit_name(base: str) -> str:
    """A paused unit (without .timer/.service) in plain words; '' for one we do not know."""
    return {"bugos-updatecheck": t("Zoeken naar updates", "Checking for updates"),
            "bugos-update-doosjes": t("Updates van .rpm- en .deb-programma's", "Updates of .rpm and .deb programs"),
            "flatpak-user-update": t("App-updates", "App updates"),
            "bugos-cloud-backup": t("Cloudback-up", "Cloud backup"),
            "kde-baloo": t("Bestanden indexeren (zoeken)", "File indexing (search)")}.get(base, "")


def paused_file() -> Path:
    return config_dir() / "bugos" / "game-mode-paused"


def paused_now(path: Path | None = None) -> list[str]:
    """What game mode holds off right now, in plain words, each once. Empty when nothing is paused (or game mode is
    off: then the file is gone)."""
    if _c.VOORBEELD:
        return [unit_name(u) for u in _c._VB.get("game_mode_paused", ())]
    try:
        lines = (path or paused_file()).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    names: list[str] = []
    for line in lines:
        _kind, _tab, unit = line.partition("\t")
        name = unit_name(unit.strip().rsplit(".", 1)[0])
        if name and name not in names:
            names.append(name)
    return names


# ------------------------------------------------------------------------------------------- render size ---

def render_file() -> Path:
    return config_dir() / "environment.d" / RENDER_FILE_NAME


def render_preset(path: Path | None = None) -> str:
    """The chosen render size ('' when games render at the screen's own size)."""
    if _c.VOORBEELD:
        return str(_c._VB.get("scope_render", ""))
    try:
        lines = (path or render_file()).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return ""
    for line in lines:
        key, _eq, value = line.strip().partition("=")
        if key == RENDER_VARIABLE and value in RENDER_CHOICES:
            return value
    return ""


def set_render_preset(value: str, path: Path | None = None) -> bool:
    """Save the render size for bugos-scope (and tell the systemd user manager, for programs it starts from now on).
    True when it is now as asked."""
    if value not in RENDER_CHOICES:
        return False
    if _c.VOORBEELD:
        _c._VB["scope_render"] = value
        return True
    path = path or render_file()
    try:
        if value:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".new")
            tmp.write_text("# Made by BugOS Settings (Apps and gaming > Games in gamescope). Change it there.\n"
                           f"{RENDER_VARIABLE}={value}\n", encoding="utf-8")
            tmp.replace(path)
        else:
            path.unlink(missing_ok=True)
    except OSError:
        return False
    if value:
        RUN("systemctl", "--user", "set-environment", f"{RENDER_VARIABLE}={value}")
    else:
        RUN("systemctl", "--user", "unset-environment", RENDER_VARIABLE)
    return render_preset(path) == value


def render_label(value: str) -> str:
    return {"": t("Scherm", "Screen"), "quality": t("Kwaliteit", "Quality"), "balanced": t("Gebalanceerd", "Balanced"),
            "performance": t("Prestaties", "Performance"),
            "ultra-performance": t("Ultraprestaties", "Ultra performance")}.get(value, value)


# --------------------------------------------------------------------------------------- Steam and gamescope ---

def flatpak_roots() -> list[Path]:
    system = Path(os.environ.get("BUGOS_FLATPAK_SYSTEM_DIR") or "/var/lib/flatpak")
    user = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "flatpak"
    return [system, user]


def steam_kind() -> str:
    """'flatpak' (Steam from the Store, the BugOS way), 'native' (a base with the steam package: it sees bugos-scope)
    or '' (no Steam)."""
    if _c.VOORBEELD:
        return str(_c._VB.get("steam_kind", "flatpak"))
    if any((r / "app" / STEAM_ID / "current" / "active" / "metadata").is_file() for r in flatpak_roots()):
        return "flatpak"
    return "native" if shutil.which("steam") else ""


def launch_options(kind: str, render: str, doc=None) -> str:
    """What to paste in a game's launch options in Steam. Native Steam sees bugos-scope (which reads the screen and
    the render size itself when the game starts); Steam from Flathub gets the gamescope line for the screen as it is
    now (doc: 'kscreen-doctor -j'), with the render size in it."""
    if kind == "native":
        return "bugos-scope -- %command%"
    opts = _scope.Options(render=render)
    screen = _scope.pick_screen(doc) if isinstance(doc, dict) else None
    try:
        return _scope.steam_launch_options(screen, opts)
    except _scope.UsageError:
        return _scope.steam_launch_options(screen, _scope.Options())


def steam_runtime() -> tuple[str, str] | None:
    """(arch, branch) of Steam's runtime ('flatpak info --show-runtime' says org.freedesktop.Platform/x86_64/26.08):
    the gamescope add-on must be the same branch. None without the Steam Flatpak."""
    if _c.VOORBEELD:
        return ("x86_64", "26.08")
    code, out = RUN("flatpak", "info", "--show-runtime", STEAM_ID)
    parts = out.strip().split("/") if code == 0 else []
    if len(parts) != 3 or parts[0] != "org.freedesktop.Platform" or not all(parts):
        return None
    return parts[1], parts[2]


def layer_ref(runtime: tuple[str, str]) -> str:
    return f"runtime/{LAYER}/{runtime[0]}/{runtime[1]}"


def layer_installed(runtime: tuple[str, str] | None, roots: list[Path] | None = None) -> bool:
    """Is the gamescope add-on there for this runtime? File checks only (flatpak deploys it under runtime/)."""
    if _c.VOORBEELD:
        return bool(_c._VB.get("gamescope_layer", False))
    if runtime is None:
        return False
    return any((r / "runtime" / LAYER / runtime[0] / runtime[1] / "active" / "metadata").is_file()
               for r in (roots if roots is not None else flatpak_roots()))


def scope_status() -> dict:
    """All the 'Games in gamescope' card shows, read in one go (on a background thread)."""
    kind = steam_kind()
    render = render_preset()
    runtime = steam_runtime() if kind == "flatpak" else None
    return {"kind": kind, "render": render, "options": launch_options(kind, render, _hdr.read_doc()),
            "runtime": runtime, "layer": kind != "flatpak" or layer_installed(runtime)}


def install_layer(runtime: tuple[str, str] | None) -> str:
    """Install the gamescope add-on for Steam from Flathub, for the whole computer like the Store does (polkit lets an
    administrator do that without a password). 'installed', 'no_steam' or 'failed'.

    Without --noninteractive, like the Store's own install: then polkit may ask for an administrator's password. With
    it, a family member who is not an administrator is never asked and the install fails."""
    if _c.VOORBEELD:
        _c._VB["gamescope_layer"] = True
        return "installed"
    if runtime is None:
        return "no_steam"
    code, _out = RUN("flatpak", "install", "--system", "-y", "flathub", layer_ref(runtime),
                     timeout=LAYER_INSTALL_TIMEOUT)
    return "installed" if code == 0 or layer_installed(runtime) else "failed"
