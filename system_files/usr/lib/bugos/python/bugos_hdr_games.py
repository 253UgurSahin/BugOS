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

from pathlib import Path

import bugos_config as _c
import bugos_steam_env as _se

VARIABLE = "PROTON_ENABLE_WAYLAND"
FILE_NAME = "80-bugos-hdr-games.conf"
STEAM_ID = _se.STEAM_ID
STEAM_STOP_WAIT = _se.STEAM_STOP_WAIT   # seconds Steam gets to close after 'steam -shutdown'
POLL = _se.POLL                         # seconds between two looks whether Steam is closed (tests: 0)


def env_file() -> Path:
    return _se.env_dir() / FILE_NAME


def file_text() -> str:
    return ("# Made by BugOS Settings (Apps and gaming > HDR in games). Turn it off there, not here.\n"
            f"{VARIABLE}=1\n")


def is_on(path: Path | None = None) -> bool:
    """On when our environment.d file sets the variable to 1."""
    return _se.read_env_file(path or env_file()).get(VARIABLE) == "1"


_run, _start = _se._run, _se._start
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
        _se.session_env({VARIABLE: "1"}, run=RUN)
    else:
        _se.session_env({}, [VARIABLE], run=RUN)
    return is_on(path) == on


def status() -> bool:
    return bool(_c._VB.get("hdr_games", False)) if _c.VOORBEELD else is_on()


# --------------------------------------------------------------------------------------------------- Steam ---
# The Steam helpers live in bugos_steam_env (shared with Upscaling); these keep the names HDR in games always had.

def steam_installed(roots: list[Path] | None = None) -> bool:
    """Steam from the Store (Flatpak), for this account or for everyone."""
    return _se.steam_installed(roots)


def steam_running() -> bool:
    return _se.steam_running(RUN)


def start_command(on: bool) -> list[str]:
    """Steam with the variable set (or set to 0: Proton reads that as off), whatever this session holds."""
    return _se.start_command({VARIABLE: "1" if on else "0"})


def restart_steam(on: bool) -> str:
    """Close Steam nicely and start it again with the setting: 'started', 'still_running' or 'failed'."""
    return _se.restart_steam({VARIABLE: "1" if on else "0"}, run=RUN, start=START, poll=POLL,
                             stop_wait=STEAM_STOP_WAIT)
