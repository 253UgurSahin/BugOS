"""Steam and the session environment: shared by 'HDR in games' (bugos_hdr_games) and 'Upscaling' (bugos_upscaling).

No Qt. Both settings are environment variables that Proton reads from the game's environment. Settings writes them to
a file in ~/.config/environment.d (systemd reads it at sign-in), tells the systemd user manager (for programs it
starts from now on) and can restart Steam with the variables set, so they apply at once.

Restarting Steam passes every BugOS Proton variable that is on (STEAM_ENV_FILES), plus the ones the caller sets or
clears: Steam started from Settings gets Settings' own environment, which may predate a change, so restarting it for
one setting must not drop another.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

import bugos_config as _c
import bugos_steam_setup as _steam_setup

STEAM_ID = "com.valvesoftware.Steam"
STEAM_STOP_WAIT = 30         # seconds Steam gets to close after 'steam -shutdown'
POLL = 1.0                   # seconds between two looks whether Steam is closed (tests: 0)
# The environment.d files of BugOS settings that Proton reads (HDR in games, Upscaling).
STEAM_ENV_FILES = ("80-bugos-hdr-games.conf", "80-bugos-upscaling.conf")


def env_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "environment.d"


def read_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE lines of an environment.d file (comments and odd lines skipped)."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return {}
    values: dict[str, str] = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key and key.replace("_", "").isalnum() and not key[0].isdigit():
            values[key] = value
    return values


def write_env_file(path: Path, header: str, values: dict[str, str]) -> bool:
    """Write the file atomically, or remove it when there is nothing to set. True when it is now as asked."""
    try:
        if values:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".new")
            tmp.write_text(header + "".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
            tmp.replace(path)
        else:
            path.unlink(missing_ok=True)
    except OSError:
        return False
    return read_env_file(path) == values


def bugos_steam_env() -> dict[str, str]:
    """The Proton variables the BugOS settings set now (from their environment.d files)."""
    values: dict[str, str] = {}
    for name in STEAM_ENV_FILES:
        values.update(read_env_file(env_dir() / name))
    return values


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


def session_env(set_values: dict[str, str], unset: list[str] | tuple[str, ...] = (), run=None) -> None:
    """Tell the systemd user manager, for the programs it starts from now on."""
    run = run or RUN
    if set_values:
        run("systemctl", "--user", "set-environment", *(f"{k}={v}" for k, v in set_values.items()))
    if unset:
        run("systemctl", "--user", "unset-environment", *unset)


def steam_installed(roots: list[Path] | None = None) -> bool:
    """Steam from the Store (Flatpak), for this account or for everyone."""
    if _c.VOORBEELD:
        return True
    roots = roots if roots is not None else [Path.home() / ".local/share/flatpak", Path("/var/lib/flatpak")]
    return any((r / "app" / STEAM_ID / "current").exists() for r in roots)


def steam_running(run=None) -> bool:
    if _c.VOORBEELD:
        return bool(_c._VB.get("steam_running", True))
    code, out = (run or RUN)("flatpak", "ps", "--columns=application")
    return code == 0 and any(line.strip() == STEAM_ID for line in out.splitlines())


def start_command(overrides: dict[str, str]) -> list[str]:
    """Steam with every BugOS Proton variable that is on, and the caller's values on top ('0' means off to Proton,
    whatever this session still holds)."""
    values = {**bugos_steam_env(), **overrides}
    return ["flatpak", "run", *(f"--env={k}={v}" for k, v in values.items()), STEAM_ID]


def restart_steam(overrides: dict[str, str], *, run=None, start=None, poll: float | None = None,
                  stop_wait: float | None = None) -> str:
    """Close Steam nicely ('steam -shutdown', as its own menu does) and start it again with the variables.
    Returns 'started', 'still_running' (Steam did not close: a game or a download may hold it) or 'failed'."""
    if _c.VOORBEELD:
        return "started"
    run, start = run or RUN, start or START
    poll = POLL if poll is None else poll
    stop_wait = STEAM_STOP_WAIT if stop_wait is None else stop_wait
    if steam_running(run):
        run("flatpak", "run", STEAM_ID, "-shutdown", timeout=20)
        deadline = time.monotonic() + stop_wait
        while steam_running(run):
            if time.monotonic() >= deadline:
                return "still_running"
            time.sleep(poll)
    # In a scope of its own (app-bugos-steam-*.scope), as KDE starts apps: started straight from Settings it would land
    # in Settings' own scope, so the Task Manager would show it as part of Settings, and stopping Settings there would
    # also stop Steam and the game that runs in it.
    return "started" if start(*_steam_setup.own_scope(tuple(start_command(overrides)))) else "failed"
