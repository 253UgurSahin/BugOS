"""VS Code with the developer tools of BugOS: the integrated terminal of Visual Studio Code and VSCodium opens a shell
on the host, where git, node, npm, python3, pip, gcc, make, cmake and gh are (build_files/packages.txt). No Qt here.

Both come from Flathub (com.visualstudio.code, com.vscodium.codium) and run sandboxed: their own terminal sees the
Flatpak runtime, not the host's tools. Both apps may talk to org.freedesktop.Flatpak, so `flatpak-spawn --host` starts
a program on the host; this is the setup Flathub's own notes for these apps describe. BugOS writes it into the app's
user settings.json, as a default that the user can change in VS Code like any other setting:

    "terminal.integrated.defaultProfile.linux": "host"
    "terminal.integrated.profiles.linux": {"host": {"path": "/usr/bin/flatpak-spawn",
                                                    "args": ["--host", "--env=TERM=xterm-256color", "bash", "-l"],
                                                    "icon": "terminal-linux"}}

Rules: only keys that are missing are added (a "host" profile goes into an existing profiles object when it has
none); an existing value is never changed. settings.json is JSONC (comments, trailing commas): a file that is not
plain JSON is left untouched, with one line in the journal, and so is one that is read-only. The file keeps its rights.

When: right after the Store installs one of the two apps (bugos-store), and once per account at sign-in for an app
that is already installed (bugos-vscode-host.service, `/usr/libexec/bugos-vscode-host login`; a marker in
~/.local/state/bugos/vscode-host/ makes it once, so a user who removes the profile keeps it removed).

Everything goes to the journal: journalctl -t bugos-vscode-host. Tests: tools/test_dev_tools.py.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

TAG = "bugos-vscode-host"

# Flatpak id -> its settings.json under ~/.var/app/<id>/ (XDG_CONFIG_HOME inside the sandbox is <that>/config).
APPS: dict[str, str] = {
    "com.visualstudio.code": "config/Code/User/settings.json",
    "com.vscodium.codium": "config/VSCodium/User/settings.json",
}
DEFAULT_KEY = "terminal.integrated.defaultProfile.linux"
PROFILES_KEY = "terminal.integrated.profiles.linux"
PROFILE_NAME = "host"
PROFILE: dict = {"path": "/usr/bin/flatpak-spawn", "args": ["--host", "--env=TERM=xterm-256color", "bash", "-l"],
                 "icon": "terminal-linux"}
# Where Flatpak keeps installed apps: for every account (the Store installs with --system) and per user.
SYSTEM_APPS = Path("/var/lib/flatpak/app")


def log(line: str, warning: bool = False) -> None:
    """One line for the journal. BUGOS_VSCODE_HOST_LOG: also to this file (tests). Never fails."""
    extra = os.environ.get("BUGOS_VSCODE_HOST_LOG")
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
    except Exception:  # noqa: BLE001  logging never stops anything
        pass


def add_host_terminal(text: str | None) -> tuple[str, str | None]:
    """The pure part: the text of a settings.json (None: no file) -> (status, new text).

    status: 'written' (new text to save), 'complete' (nothing missing, None), 'jsonc' (not plain JSON: comments or
    trailing commas; leave it, None) or 'invalid' (JSON, but not an object; leave it, None)."""
    if text is None or not text.strip():
        data: object = {}
    else:
        try:
            data = json.loads(text)
        except ValueError:
            return "jsonc", None
    if not isinstance(data, dict):
        return "invalid", None
    changed = False
    if DEFAULT_KEY not in data:
        data[DEFAULT_KEY] = PROFILE_NAME
        changed = True
    profiles = data.get(PROFILES_KEY)
    if PROFILES_KEY not in data:
        data[PROFILES_KEY] = {PROFILE_NAME: json.loads(json.dumps(PROFILE))}
        changed = True
    elif isinstance(profiles, dict) and PROFILE_NAME not in profiles:
        profiles[PROFILE_NAME] = json.loads(json.dumps(PROFILE))
        changed = True
    if not changed:
        return "complete", None
    return "written", json.dumps(data, indent=4, ensure_ascii=False) + "\n"


def home_dir() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def settings_path(app_id: str, home: Path | None = None) -> Path:
    return (home or home_dir()) / ".var/app" / app_id / APPS[app_id]


def state_dir(home: Path | None = None) -> Path:
    state = os.environ.get("XDG_STATE_HOME") or str((home or home_dir()) / ".local/state")
    return Path(state) / "bugos" / "vscode-host"


def installed(app_id: str, home: Path | None = None, system_apps: Path | None = None) -> bool:
    """Is this Flatpak installed, for every account or for this user?"""
    roots = [system_apps or SYSTEM_APPS, (home or home_dir()) / ".local/share/flatpak/app"]
    return any((r / app_id / "current").exists() for r in roots)


def apply(app_id: str, home: Path | None = None) -> str:
    """Add the host terminal to this app's settings.json: 'written', 'complete', 'jsonc', 'invalid' or 'error'."""
    if app_id not in APPS:
        return "error"
    path = settings_path(app_id, home)
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else None
    except (OSError, UnicodeDecodeError) as e:
        log(f"{app_id}: could not read {path}: {e}", warning=True)
        return "error"
    status, new_text = add_host_terminal(text)
    if status == "jsonc":
        log(f"{app_id}: {path} is not plain JSON (comments or trailing commas); left as it is, terminal not set up")
    elif status == "invalid":
        log(f"{app_id}: {path} is not a JSON object; left as it is", warning=True)
    if new_text is None:
        return status
    if path.is_symlink():   # a settings.json kept elsewhere (dotfiles): write the file it points to
        path = path.resolve()
    if text is not None and not os.access(path, os.W_OK):
        log(f"{app_id}: {path} is read-only; left as it is")
        return "error"
    tmp = path.with_name(path.name + ".bugos-new")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.unlink(missing_ok=True)
        tmp.touch(0o666 if text is None else 0o600)      # (settings can hold keys: not open to others for a moment)
        tmp.write_text(new_text, encoding="utf-8", errors="backslashreplace")    # (half an emoji: \ud83d, as it was)
        if text is not None:
            shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except OSError as e:
        log(f"{app_id}: could not write {path}: {e}", warning=True)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return "error"
    log(f"{app_id}: the integrated terminal opens a host shell (flatpak-spawn --host), written to {path}")
    return "written"


def _mark(app_id: str, home: Path | None = None) -> None:
    try:
        d = state_dir(home)
        d.mkdir(parents=True, exist_ok=True)
        (d / app_id).touch()
    except OSError as e:
        log(f"{app_id}: could not write the marker: {e}", warning=True)


def store_installed(app_id: str, home: Path | None = None) -> str:
    """The Store just installed app_id: set up the host terminal (a no-op for any other app)."""
    if app_id not in APPS:
        return ""
    status = apply(app_id, home)
    if status != "error":
        _mark(app_id, home)
    return status


def login(home: Path | None = None, system_apps: Path | None = None) -> dict[str, str]:
    """At sign-in: once per account, each of the apps that is installed (also outside the Store) gets the host
    terminal. Returns {app_id: status} for the apps it looked at."""
    results: dict[str, str] = {}
    for app_id in APPS:
        if (state_dir(home) / app_id).exists() or not installed(app_id, home, system_apps):
            continue
        results[app_id] = apply(app_id, home)
        if results[app_id] != "error":
            _mark(app_id, home)
    return results
