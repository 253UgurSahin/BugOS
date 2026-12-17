"""App permissions (Settings > Privacy and security > App permissions, and per app from Settings > Apps): which Flatpak
apps may use the camera, the microphone, your location, take screenshots, send notifications, run in the background
and reach your files outside the app. Only Flatpak apps: a native app is part of the OS and has no sandbox to ask.

The backend is Flatpak's own, nothing of BugOS's: no extra service, no daemon, and the same state Flatpak, the portals
and other tools (Flatseal, GNOME Settings) read and write.

  * The portal permissions live in the permission store (org.freedesktop.impl.portal.PermissionStore on the session
    bus, the xdg-permission-store service). This module reads and writes it with the flatpak CLI, which talks to that
    same D-Bus service: 'flatpak permissions <table>' and 'flatpak permission-set <table> <id> <app> <values>'. An app
    shows up under a permission once it has asked (the portal then stored the answer), as in Windows and GNOME.
  * Files outside the app are not a portal permission but part of the sandbox: the filesystems the app's metadata
    grants (home, host). Turning it off adds a user override ('flatpak override --user --nofilesystem=home', the file
    ~/.local/share/flatpak/overrides/<app>); turning it on again removes only those '!home' entries from that file,
    so other overrides stay. The app sees the change the next time it starts.

What each switch really controls (honest, because a switch that does not do what it says is worse than none):
  camera         devices/camera: the Camera portal (PipeWire) gives or refuses the camera. An app with direct device
                 access (devices=all in its metadata) can still open /dev/video* itself: 'direct' below.
  microphone     devices/microphone: what the Device portal and apps that ask through it respect. Most apps record
                 through the PulseAudio socket (sockets=pulseaudio), which this does not close; closing that socket
                 (flatpak override --nosocket=pulseaudio) would also silence the app's sound, so BugOS does not do it.
                 Such apps are marked 'direct'.
  location       location/location: the Location portal (GeoClue behind it) gives NONE or EXACT accuracy. An app that
                 may talk to GeoClue on the system bus itself is 'direct'.
  screenshot     screenshot/screenshot: screenshots without asking each time (Screenshot portal). Screen sharing and
                 recording (the ScreenCast portal) asks every time on KDE; it has no yes/no to store.
  notifications  notifications/notification: the Notification portal. An app that may talk to
                 org.freedesktop.Notifications on the session bus itself is 'direct'.
  background     background/background: whether the Background portal lets the app run in the background and start
                 when you sign in.
  files          the home/host filesystem grants, as above.

'direct' is read from the app's own metadata ('flatpak info --show-metadata'); the UI says it in one line on that app.
No Qt here: tools/test_app_permissions.py runs it against a fake flatpak.
"""

from __future__ import annotations

import configparser
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from bugos_base import t

APP_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+){2,}$")
# Filesystems that reach your files outside the app. xdg-download and the like are left alone: they are narrow, and
# apps use them for what you asked (saving a download).
BROAD = ("home", "host", "host-os", "host-etc")


def preview() -> bool:
    """Settings' sample mode (bugos_config.VOORBEELD, read once when Settings starts)."""
    import bugos_config
    return bool(bugos_config.VOORBEELD)


@dataclass(frozen=True)
class Permission:
    key: str
    nl: str
    en: str
    icon: str
    table: str = ""          # permission store table ('' for files)
    object: str = ""         # the id in that table
    on: str = "yes"          # the first value when allowed
    off: str = "no"          # ... and when not

    def name(self) -> str:
        return t(self.nl, self.en)

    def allowed(self, values: list[str]) -> bool:
        """The stored values mean 'allowed'? Location stores an accuracy: anything but NONE."""
        first = (values[0] if values else "").strip()
        if self.key == "location":
            return bool(first) and first.upper() != "NONE"
        return first == self.on


PERMISSIONS: list[Permission] = [
    Permission("camera", "Camera", "Camera", "camera", "devices", "camera"),
    Permission("microphone", "Microfoon", "Microphone", "microfoon", "devices", "microphone"),
    Permission("location", "Locatie", "Location", "punaise", "location", "location", "EXACT", "NONE"),
    Permission("screenshot", "Schermafbeeldingen", "Screenshots", "kader", "screenshot", "screenshot"),
    Permission("notifications", "Meldingen", "Notifications", "bel", "notifications", "notification"),
    Permission("background", "Apps op de achtergrond", "Background apps", "aan", "background", "background"),
    Permission("files", "Bestanden buiten de app", "Files outside the app", "map"),
]
BY_KEY = {p.key: p for p in PERMISSIONS}


@dataclass
class State:
    apps: dict[str, str] = field(default_factory=dict)                    # app id -> name
    store: dict[tuple[str, str], list[str]] = field(default_factory=dict)  # (permission key, app) -> stored values
    files: dict[str, list[str]] = field(default_factory=dict)              # app -> broad filesystems in its metadata
    blocked: dict[str, list[str]] = field(default_factory=dict)            # app -> those its user override negates
    direct: set[tuple[str, str]] = field(default_factory=set)              # (permission key, app): bypasses portal

    def apps_for(self, key: str) -> list[str]:
        """The apps listed under one permission, by name."""
        if key == "files":
            ids = [a for a in self.files if a in self.apps]
        else:
            ids = [a for (k, a) in self.store if k == key and a in self.apps]
        return sorted(set(ids), key=lambda a: (self.apps[a].casefold(), a))

    def allowed(self, key: str, app: str) -> bool:
        if key == "files":
            return any(f not in self.blocked.get(app, []) for f in self.files.get(app, []))
        return BY_KEY[key].allowed(self.store.get((key, app), []))

    def permissions_of(self, app: str) -> list[Permission]:
        """The permissions one app has a switch for (the per-app view)."""
        return [p for p in PERMISSIONS if app in self.apps_for(p.key)]


# ----------------------------------------------------------------------------------------------- flatpak ---

def _run(*args: str, timeout: int = 15) -> tuple[int, str]:
    """flatpak <args>: (exit code, stdout). Its errors go to the journal through Settings, not on screen."""
    try:
        r = subprocess.run(["flatpak", *args], capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout or ""
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)


def installed_apps() -> dict[str, str]:
    code, out = _run("list", "--app", "--columns=application,name")
    apps = {}
    for line in out.splitlines() if code == 0 else []:
        parts = [p.strip() for p in line.split("\t")]
        if parts and APP_ID.match(parts[0]):
            apps[parts[0]] = parts[1] if len(parts) > 1 and parts[1] else parts[0].rsplit(".", 1)[-1]
    return apps


def parse_permissions(text: str) -> list[tuple[str, str, str, list[str]]]:
    """Rows of 'flatpak permissions' (tab-separated: table, object, app, permissions, data) as
    (table, object, app, [values]). A header row, if flatpak prints one, and broken rows are skipped."""
    rows = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 4 or parts[0].strip().lower() == "table":
            continue
        table, obj, app, perms = (p.strip() for p in parts[:4])
        if not table or not obj or not APP_ID.match(app):
            continue
        rows.append((table, obj, app, [v.strip() for v in perms.split(",") if v.strip()]))
    return rows


def _keyfile(text: str) -> configparser.ConfigParser:
    cp = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
    cp.optionxform = str
    try:
        cp.read_string(text)
    except configparser.Error:
        pass
    return cp


def _list(cp: configparser.ConfigParser, section: str, key: str) -> list[str]:
    if not cp.has_option(section, key):
        return []
    return [x.strip() for x in cp.get(section, key).split(";") if x.strip()]


def _broad(entries: list[str]) -> list[str]:
    """The broad filesystems in a filesystems= list, without :ro/:rw/:create; negated ('!home') ones left out."""
    out = []
    for e in entries:
        if e.startswith("!"):
            continue
        base = e.split(":", 1)[0]
        if base in BROAD and base not in out:
            out.append(base)
    return out


def overrides_dir() -> Path:
    base = os.environ.get("FLATPAK_USER_DIR") or str(
        Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "flatpak")
    return Path(base) / "overrides"


def _override(app: str) -> configparser.ConfigParser:
    try:
        return _keyfile((overrides_dir() / app).read_text(encoding="utf-8"))
    except OSError:
        return _keyfile("")


def _direct(meta: configparser.ConfigParser) -> set[str]:
    """The permissions this app can use without the portal, from its own metadata."""
    out = set()
    if "all" in _list(meta, "Context", "devices"):
        out.add("camera")
    if "pulseaudio" in _list(meta, "Context", "sockets"):
        out.add("microphone")
    if meta.has_option("Session Bus Policy", "org.freedesktop.Notifications"):
        out.add("notifications")
    if meta.has_option("System Bus Policy", "org.freedesktop.GeoClue2"):
        out.add("location")
    return out


def read_state(only: str | None = None) -> State:
    """Everything the page shows, read at once (on a worker thread: a few flatpak calls). only: one app (the per-app
    view), so only its metadata is read."""
    if preview():
        return _preview_state()
    state = State(apps=installed_apps())
    if only is not None:
        state.apps = {a: n for a, n in state.apps.items() if a == only}
    tables = {(p.table, p.object): p.key for p in PERMISSIONS if p.table}
    for table in sorted({p.table for p in PERMISSIONS if p.table}):
        code, out = _run("permissions", table)
        if code != 0:
            continue
        for tbl, obj, app, values in parse_permissions(out):
            key = tables.get((tbl, obj))
            if key:
                state.store[(key, app)] = values
    for app in state.apps:
        code, out = _run("info", "--show-metadata", app)
        if code != 0:
            continue
        meta = _keyfile(out)
        broad = _broad(_list(meta, "Context", "filesystems"))
        if broad:
            state.files[app] = broad
            negated = [e[1:].split(":", 1)[0] for e in _list(_override(app), "Context", "filesystems")
                       if e.startswith("!")]
            state.blocked[app] = [f for f in broad if f in negated]
        state.direct |= {(k, app) for k in _direct(meta)}
    return state


def set_allowed(key: str, app: str, allowed: bool, state: State | None = None) -> bool:
    """Allow or refuse one permission for one app. True when flatpak did it."""
    if not APP_ID.match(app) or key not in BY_KEY:
        return False
    if preview():
        return _preview_set(key, app, allowed)
    if key == "files":
        return _set_files(app, allowed, state)
    p = BY_KEY[key]
    old = (state.store.get((key, app), []) if state else []) or [p.on]
    values = [p.on if allowed else p.off] + old[1:]   # location keeps its timestamp
    code, _out = _run("permission-set", p.table, p.object, app, *values)
    if code == 0 and state is not None:
        state.store[(key, app)] = values
    return code == 0


def _set_files(app: str, allowed: bool, state: State | None) -> bool:
    broad = (state.files.get(app) if state else None) or list(BROAD[:2])
    if not allowed:
        code, _out = _run("override", "--user", *[f"--nofilesystem={f}" for f in broad], app)
        if code == 0 and state is not None:
            state.blocked[app] = list(broad)
        return code == 0
    # On again: remove only the '!home' / '!host' entries from the user override; everything else in it stays.
    path = overrides_dir() / app
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = []
    except OSError:
        return False
    out, section = [], ""
    for line in lines:
        s = line.strip()
        if s.startswith("["):
            section = s
        elif section == "[Context]" and s.startswith("filesystems="):
            keep = [e for e in s.split("=", 1)[1].split(";")
                    if e and not (e.startswith("!") and e[1:].split(":", 1)[0] in BROAD)]
            if not keep:
                continue
            line = "filesystems=" + ";".join(keep) + ";"
        out.append(line)
    try:
        if lines:
            path.write_text("\n".join(out) + "\n", encoding="utf-8")
    except OSError:
        return False
    if state is not None:
        state.blocked[app] = []
    return True


# ----------------------------------------------------------------------------------------------- preview ---
# Settings' sample mode (website pictures, the settings index, layout tests): a few real apps, nothing asked of
# flatpak. Switches change this in-memory copy only.

_PREVIEW: State | None = None


def _preview_state() -> State:
    global _PREVIEW
    if _PREVIEW is None:
        _PREVIEW = State(
            apps={"org.mozilla.firefox": "Firefox", "us.zoom.Zoom": "Zoom", "com.discordapp.Discord": "Discord",
                  "org.telegram.desktop": "Telegram", "com.spotify.Client": "Spotify",
                  "org.gimp.GIMP": "GIMP"},
            store={("camera", "us.zoom.Zoom"): ["yes"], ("camera", "com.discordapp.Discord"): ["no"],
                   ("microphone", "us.zoom.Zoom"): ["yes"], ("location", "org.mozilla.firefox"): ["EXACT", "0"],
                   ("screenshot", "com.discordapp.Discord"): ["yes"],
                   ("notifications", "org.telegram.desktop"): ["yes"], ("notifications", "us.zoom.Zoom"): ["yes"],
                   ("background", "org.telegram.desktop"): ["yes"], ("background", "com.spotify.Client"): ["no"]},
            files={"org.gimp.GIMP": ["host"], "us.zoom.Zoom": ["home"]},
            blocked={"us.zoom.Zoom": ["home"]},
            direct={("microphone", "us.zoom.Zoom")},
        )
    return _PREVIEW


def _preview_set(key: str, app: str, allowed: bool) -> bool:
    s = _preview_state()
    if key == "files":
        s.blocked[app] = [] if allowed else list(s.files.get(app, []))
    else:
        p = BY_KEY[key]
        old = s.store.get((key, app), [p.on])
        s.store[(key, app)] = [p.on if allowed else p.off] + old[1:]
    return True
