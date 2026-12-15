"""'HDR in games' (Settings > Apps and gaming): lets Windows games in Steam (Proton) use HDR on the desktop. No Qt:
unit-tested in tools/test_settings_gaming.py.

How (GE-Proton's README, "HDR", checked 2026-12-15): HDR is detected automatically per monitor when the game runs on
Wine's native Wayland driver, which PROTON_ENABLE_WAYLAND=1 selects. The older PROTON_ENABLE_HDR=1, PROTON_USE_HDR=1
and DXVK_HDR=1 are no longer needed and should be left out for that automatic detection, so we only set
PROTON_ENABLE_WAYLAND. Valve's own Proton does not document the variable; GE-Proton (ProtonUp-Qt in the Store) does.

We write it the way bugos-game-mode writes its MangoHud file: a file in ~/.config/environment.d, which systemd reads
when you sign in. Programs that run already (Steam, the BugOS shell that starts Steam) keep their old environment, so
it takes effect after the next sign-in; or at once for a Steam that Settings (re)starts itself with the variable.
Proton reads '0' as off, so turning it off restarts Steam with PROTON_ENABLE_WAYLAND=0 (the session can still hold
the 1 until you sign in again).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

import bugos_config as _c
import bugos_steam_setup as _steam_setup

VARIABLE = "PROTON_ENABLE_WAYLAND"
FILE_NAME = "80-bugos-hdr-games.conf"
STEAM_ID = "com.valvesoftware.Steam"
STEAM_STOP_WAIT = 30         # seconds Steam gets to close after 'steam -shutdown'
POLL = 1.0                   # seconds between two looks whether Steam is closed (tests: 0)


def env_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "environment.d" / FILE_NAME


def file_text() -> str:
    return ("# Made by BugOS Settings (Apps and gaming > HDR in games). Turn it off there, not here.\n"
            f"{VARIABLE}=1\n")


def is_on(path: Path | None = None) -> bool:
    """On when our environment.d file sets the variable to 1."""
    path = path or env_file()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return False
    return any(line.strip() == f"{VARIABLE}=1" for line in lines)


def _run(*cmd: str, timeout: int = 10) -> tuple[int, str]:
    if not shutil.which(cmd[0]):
        return 127, ""
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, check=False)
        return r.returncode, r.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def _start(*cmd: str) -> bool:
    """Start a program on its own (it keeps running when Settings closes)."""
    if not shutil.which(cmd[0]):
        return False
    try:
        subprocess.Popen(list(cmd), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except OSError:
        return False


RUN, START = _run, _start   # tests put fakes here


def set_on(on: bool, path: Path | None = None) -> bool:
    """Write or remove the file, and tell the systemd user manager too (for programs it starts from now on).
    True when the file is now as asked."""
    path = path or env_file()
    if _c.VOORBEELD:
        _c._VB["hdr_games"] = on
        return True
    try:
        if on:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".new")
            tmp.write_text(file_text(), encoding="utf-8")
            tmp.replace(path)
        else:
            path.unlink(missing_ok=True)
    except OSError:
        return False
    if on:
        RUN("systemctl", "--user", "set-environment", f"{VARIABLE}=1")
    else:
        RUN("systemctl", "--user", "unset-environment", VARIABLE)
    return is_on(path) == on


def status() -> bool:
    return bool(_c._VB.get("hdr_games", False)) if _c.VOORBEELD else is_on()


# --------------------------------------------------------------------------------------------------- Steam ---

def steam_installed(roots: list[Path] | None = None) -> bool:
    """Steam from the Store (Flatpak), for this account or for everyone."""
    if _c.VOORBEELD:
        return True
    roots = roots if roots is not None else [Path.home() / ".local/share/flatpak", Path("/var/lib/flatpak")]
    return any((r / "app" / STEAM_ID / "current").exists() for r in roots)


def steam_running() -> bool:
    if _c.VOORBEELD:
        return bool(_c._VB.get("steam_running", True))
    code, out = RUN("flatpak", "ps", "--columns=application")
    return code == 0 and any(line.strip() == STEAM_ID for line in out.splitlines())


def start_command(on: bool) -> list[str]:
    """Steam with the variable set (or set to 0: Proton reads that as off), whatever this session holds."""
    return ["flatpak", "run", f"--env={VARIABLE}={'1' if on else '0'}", STEAM_ID]


def restart_steam(on: bool) -> str:
    """Close Steam nicely ('steam -shutdown', as its own menu does) and start it again with the setting.
    Returns 'started', 'still_running' (Steam did not close: a game or a download may hold it) or 'failed'."""
    if _c.VOORBEELD:
        return "started"
    if steam_running():
        RUN("flatpak", "run", STEAM_ID, "-shutdown", timeout=20)
        deadline = time.monotonic() + STEAM_STOP_WAIT
        while steam_running():
            if time.monotonic() >= deadline:
                return "still_running"
            time.sleep(POLL)
    # In a scope of its own (app-bugos-steam-*.scope), as KDE starts apps: started straight from Settings it would land
    # in Settings' own scope, so the Task Manager would show it as part of Settings, and stopping Settings there would
    # also stop Steam and the game that runs in it.
    return "started" if START(*_steam_setup.own_scope(tuple(start_command(on)))) else "failed"
