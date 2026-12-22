"""Phone Link and Nearby sharing: KDE Connect (kdeconnectd) as the backend of Settings > Devices > Mobile devices,
Settings > Updates and system > Nearby sharing, the Share picker (bugos-nearby-share) and bugos-phone-link-agent.

What runs, and when:
  * kdeconnectd runs only while Phone Link is on or Nearby sharing is not Off: the user unit bugos-phone-link.service
    (Type=dbus, BusName=org.kde.kdeconnect) with ConditionPathExists on the marker ~/.config/bugos/phone-link.on. KDE's
    own autostart for it is hidden (build_files/style.sh) and its D-Bus activation file goes through that same unit
    (SystemdService=), so nothing else can start it while both features are off.
  * bugos-phone-link-agent.service runs with it (PartOf, WantedBy): received files get a notification with Open,
    pairing requests are declined where the setting says so, and KDE Connect's transfers report their progress to it
    (it is org.kde.JobViewServer where nobody else is, as in the BugOS shell session).
  * The firewall: the shipped firewalld service 'bugos-phone-link' (TCP and UDP 1714-1764, short name "Phone Link")
    is added to the non-public zones (PHONE_LINK_ZONES) while the daemon is wanted and removed from every zone when it
    is not, through /usr/libexec/bugos-firewall-root phone-link on|off (polkit: the active session, no password).

How the settings map onto KDE Connect, honestly:
  * Phone Link off while Nearby sharing is on: the daemon runs, so paired phones would connect. Their plugins are
    paused (the ones that were on are switched off and remembered in phone-link-paused.json) and switched back on
    when Phone Link is turned on again. Pairing requests from phones are declined.
  * Nearby sharing (computers, KDE Connect PC to PC): Off pauses sharing with paired computers (their share plugin
    off) and declines their pairing requests. My devices only: paired computers can share; new pairing requests are
    declined. Everyone nearby: computers on the network can ask to pair (you confirm on both sides; KDE Connect never
    pairs without that). A paired computer only shares files: its other plugins (clipboard, remote input, commands)
    are switched off. KDE Connect has no hidden mode: while the daemon runs, this PC announces itself on the network.
  * The folder for received files is KDE Connect's per-device share setting (incoming_path), written for every
    paired device.

Reads and calls go through busctl --user --auto-start=no (a read never starts the daemon). Every step is one line in
the journal (journalctl -t bugos-phone-link); nothing raw goes on screen. No Qt: the agent imports this.
Test hooks: BUGOS_PHONE_LINK_LOG (journal lines also to this file), BUGOS_KDECONNECTD (the daemon's path),
BUGOS_PHONE_LINK_HELPER (the firewall helper's path), DBUS_SESSION_BUS_ADDRESS (a private bus with a fake daemon).
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from bugos_base import t

SERVICE = "org.kde.kdeconnect"
ROOT_PATH = "/modules/kdeconnect"
DAEMON_IFACE = "org.kde.kdeconnect.daemon"
DEVICE_IFACE = "org.kde.kdeconnect.device"
UNIT = "bugos-phone-link.service"
AGENT_NAME = "org.bugos.PhoneLink"
AGENT_PATH = "/org/bugos/PhoneLink"
AGENT_IFACE = "org.bugos.PhoneLink"
FIREWALL_SERVICE = "bugos-phone-link"
# Zones that get the firewall rule: firewalld's zones for networks you trust (Fedora Workstation is BugOS's default
# zone). Never public, external, dmz, block or drop: on those KDE Connect stays unreachable. 'trusted' allows
# everything anyway.
PHONE_LINK_ZONES = ("FedoraWorkstation", "home", "work", "internal")
PORT = 1716                      # KDE Connect listens on the first free port of 1714-1764, normally this one
MODES = ("off", "mine", "everyone")
PAIRING_WINDOW_S = 300           # Settings' Add dialog lets incoming pairing requests through for this long
PHONE_KINDS = {"phone", "smartphone", "tablet"}
COMPUTER_KINDS = {"desktop", "laptop", "tv"}
# What a paired computer may do under Nearby sharing: share files (and answer a ping).
NEARBY_PLUGINS = ("kdeconnect_share", "kdeconnect_ping")
# The Phone Link features: (key, KDE Connect plugins). A feature's row shows only when the phone supports it.
FEATURES = {
    "notifications": ("kdeconnect_notifications",),
    "clipboard": ("kdeconnect_clipboard",),
    "remote": ("kdeconnect_mousepad", "kdeconnect_presenter"),
    "files": ("kdeconnect_sftp",),
    "ring": ("kdeconnect_findmyphone",),
    "send": ("kdeconnect_share",),
}
PAIR_NONE, PAIR_REQUESTED, PAIR_BY_PEER, PAIR_PAIRED = 0, 1, 2, 3
# kdeconnectd's QGuiApplication::desktopFileName (KAboutData 'kdeconnect.daemon'): its jobs in the job server.
KDECONNECT_ENTRIES = {"org.kde.kdeconnect.daemon", "kdeconnectd", "org.kde.kdeconnect"}
# A share icon for the line-icon set (bugos_ui.LIJN.setdefault("delen", SHARE_ICON)).
SHARE_ICON = ('<circle cx="17.5" cy="5.5" r="2.5"/><circle cx="6.5" cy="12" r="2.5"/><circle cx="17.5" cy="18.5" '
              'r="2.5"/><path d="M8.7 10.7l6.6-3.9M8.7 13.3l6.6 3.9"/>')

SAMPLE = bool(os.environ.get("BUGOS_INSTELLINGEN_VOORBEELD"))


# ------------------------------------------------------------------------------------------------ journal ---

def log(line: str, warning: bool = False) -> None:
    """One line for the journal (journalctl -t bugos-phone-link). BUGOS_PHONE_LINK_LOG: also to this file."""
    extra = os.environ.get("BUGOS_PHONE_LINK_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-phone-link", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_WARNING if warning else syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001  logging never breaks anything
        pass


def run(*cmd: str, timeout: int = 15) -> tuple[int, str, str]:
    """(exit code, stdout, stderr); (127, '', '') when the program is missing."""
    if not shutil.which(cmd[0]):
        return 127, "", ""
    env = {**os.environ, "LC_ALL": "C.UTF-8"}
    env.pop("LANGUAGE", None)
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, env=env, errors="replace",
                           stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout or "", r.stderr or ""
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "", str(e)


# ------------------------------------------------------------------------------------------------ settings ---

def _home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or _home() / ".config") / "bugos"


def config_path() -> Path:
    return config_dir() / "phone-link.json"


def marker_path() -> Path:
    """Exists while kdeconnectd is wanted: bugos-phone-link.service's ConditionPathExists (%E/bugos/phone-link.on)."""
    return config_dir() / "phone-link.on"


def paused_path() -> Path:
    return config_dir() / "phone-link-paused.json"


def pairing_window_path() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "bugos-phone-link-pairing"


DEFAULTS = {"phone_link": False, "nearby": "off", "folder": None}


def _sample_store() -> dict:
    import bugos_config as _c
    return _c._VB.setdefault("phone_link_sample", _sample_data())


def clean(cfg: dict) -> dict:
    out = dict(DEFAULTS)
    if isinstance(cfg, dict):
        out["phone_link"] = bool(cfg.get("phone_link", False))
        out["nearby"] = cfg.get("nearby") if cfg.get("nearby") in MODES else "off"
        folder = cfg.get("folder")
        out["folder"] = folder if isinstance(folder, str) and folder.startswith("/") else None
    return out


def load() -> dict:
    if SAMPLE:
        return clean(_sample_store()["config"])
    try:
        return clean(json.loads(config_path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def wanted(cfg: dict) -> bool:
    """Does kdeconnectd have to run?"""
    return bool(cfg.get("phone_link")) or cfg.get("nearby", "off") != "off"


def save(cfg: dict) -> dict:
    """Write the settings and the marker. Raises OSError when it cannot."""
    cfg = clean(cfg)
    if SAMPLE:
        _sample_store()["config"] = dict(cfg)
        return cfg
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    tmp = config_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=1) + "\n", encoding="utf-8")
    tmp.replace(config_path())
    if wanted(cfg):
        marker_path().touch()
    else:
        marker_path().unlink(missing_ok=True)
    return cfg


def downloads_dir() -> Path:
    """The XDG Downloads folder (~/.config/user-dirs.dirs, in the user's language), else ~/Downloads."""
    conf = Path(os.environ.get("XDG_CONFIG_HOME") or _home() / ".config") / "user-dirs.dirs"
    try:
        for line in conf.read_text(encoding="utf-8").splitlines():
            if line.startswith("XDG_DOWNLOAD_DIR="):
                path = Path(line.split("=", 1)[1].strip().strip('"').replace("$HOME", str(_home())))
                if path != _home():
                    return path
    except OSError:
        pass
    return _home() / "Downloads"


def save_folder(cfg: dict) -> Path:
    return Path(cfg["folder"]) if cfg.get("folder") else downloads_dir()


def display_folder(path: Path) -> str:
    home, text = str(_home()), str(path)
    return "~" + text[len(home):] if text == home or text.startswith(home + "/") else text


def available() -> bool:
    """Is KDE Connect's daemon on this computer? Without it the pages, the Share item and the picker are hidden."""
    if SAMPLE:
        return True
    return Path(os.environ.get("BUGOS_KDECONNECTD", "/usr/bin/kdeconnectd")).is_file()


# ------------------------------------------------------------------------------------------------ busctl ---

def unwrap(value):
    while isinstance(value, dict) and set(value) == {"type", "data"}:
        value = value["data"]
    return value


def busctl(*args: str, timeout: int = 5) -> tuple[bool, list]:
    """busctl --user --auto-start=no ... --json=short: (ok, the values of the reply)."""
    code, out, err = run("busctl", "--user", "--auto-start=no", f"--timeout={timeout}", "--json=short", *args,
                         timeout=timeout + 5)
    values = []
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                v = unwrap(json.loads(line))
                # Each reply value unwrapped again: a variant (Properties.Get) is {"type": "s", "data": ...} itself.
                values.extend([unwrap(x) for x in v] if isinstance(v, list) else [v])
            except ValueError:
                pass
    if code != 0:
        log(f"busctl {' '.join(args[:4])}: exit {code} {' '.join(err.split())[-200:]}")
    return code == 0, values


def call(path: str, iface: str, method: str, sig: str = "", *values: str, timeout: int = 5) -> tuple[bool, list]:
    args = ["call", SERVICE, path, iface, method]
    if sig:
        args += [sig, *values]
    return busctl(*args, timeout=timeout)


def device_path(dev_id: str) -> str:
    return f"{ROOT_PATH}/devices/{dev_id}"


def running() -> bool:
    """Is kdeconnectd on the session bus now?"""
    if SAMPLE:
        return wanted(load())
    ok, values = busctl("call", "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                        "NameHasOwner", "s", SERVICE)
    return ok and bool(values) and values[0] is True


def valid_id(dev_id: str) -> bool:
    """KDE Connect ids are letters, digits and '_' (a UUID with '_' for '-'); they go into object paths."""
    return bool(dev_id) and len(dev_id) <= 128 and all(c.isalnum() or c == "_" for c in dev_id)


# ------------------------------------------------------------------------------------------------ devices ---

@dataclass
class Device:
    id: str
    name: str
    kind: str = ""                   # phone, tablet, desktop, laptop, tv
    reachable: bool = False
    paired: bool = False
    pair_state: int = PAIR_NONE
    verification: str = ""           # the code both sides show while pairing
    supported: list[str] = field(default_factory=list)   # plugins both sides support
    loaded: list[str] = field(default_factory=list)      # supported and switched on
    enabled: dict[str, bool] = field(default_factory=dict)
    battery: int | None = None
    charging: bool = False

    @property
    def phone(self) -> bool:
        return self.kind in PHONE_KINDS

    @property
    def icon(self) -> str:
        return "telefoon" if self.phone else "laptop" if self.kind == "laptop" else "computer"

    def has(self, feature: str) -> bool:
        return any(p in self.supported for p in FEATURES[feature])

    def feature_on(self, feature: str) -> bool:
        plugins = [p for p in FEATURES[feature] if p in self.supported]
        return bool(plugins) and all(self.enabled.get(p, p in self.loaded) for p in plugins)


def _read_device(dev_id: str) -> Device | None:
    path = device_path(dev_id)
    ok, values = call(path, "org.freedesktop.DBus.Properties", "GetAll", "s", DEVICE_IFACE)
    if not ok or not values or not isinstance(values[0], dict):
        return None
    p = {k: unwrap(v) for k, v in values[0].items()}
    d = Device(dev_id, str(p.get("name") or dev_id), str(p.get("type") or ""), bool(p.get("isReachable")),
               bool(p.get("isPaired")), int(p.get("pairState") or 0), str(p.get("verificationKey") or ""),
               list(p.get("supportedPlugins") or []))
    if d.paired:
        ok, values = call(path, DEVICE_IFACE, "loadedPlugins")
        d.loaded = list(values[0]) if ok and values and isinstance(values[0], list) else []
        for plugins in FEATURES.values():
            for plugin in plugins:
                if plugin in d.supported:
                    ok, values = call(path, DEVICE_IFACE, "isPluginEnabled", "s", plugin)
                    d.enabled[plugin] = bool(values[0]) if ok and values else plugin in d.loaded
        if "kdeconnect_battery" in d.loaded:
            ok, values = call(f"{path}/battery", "org.freedesktop.DBus.Properties", "GetAll", "s",
                              "org.kde.kdeconnect.device.battery")
            if ok and values and isinstance(values[0], dict):
                b = {k: unwrap(v) for k, v in values[0].items()}
                if b.get("hasBattery", True) and isinstance(b.get("charge"), int) and b["charge"] >= 0:
                    d.battery, d.charging = int(b["charge"]), bool(b.get("isCharging"))
    return d


def devices() -> list[Device]:
    """Every device kdeconnectd knows: paired ones (also when away) and unpaired ones it can reach now."""
    if SAMPLE:
        return [Device(**x) for x in _sample_store()["devices"]]
    ok, values = call(ROOT_PATH, DAEMON_IFACE, "devices", "bb", "false", "false")
    ids = [i for i in (values[0] if ok and values and isinstance(values[0], list) else []) if valid_id(str(i))]
    with ThreadPoolExecutor(4) as pool:
        found = [d for d in pool.map(_read_device, ids) if d is not None]
    return sorted(found, key=lambda d: (not d.paired, not d.reachable, d.name.lower()))


def this_name() -> str:
    """The name this PC announces (KDE Connect's announcedName)."""
    if SAMPLE:
        return _sample_store()["name"]
    ok, values = call(ROOT_PATH, DAEMON_IFACE, "announcedName")
    return str(values[0]) if ok and values else ""


def set_name(name: str) -> bool:
    name = " ".join(name.split())[:32]
    if not name:
        return False
    if SAMPLE:
        _sample_store()["name"] = name
        return True
    ok, _v = call(ROOT_PATH, DAEMON_IFACE, "setAnnouncedName", "s", name)
    log(f"announced name -> {name!r}" + ("" if ok else " failed"), warning=not ok)
    return ok


def _device_call(dev_id: str, method: str, sig: str = "", *values: str, sub: str = "", iface: str = DEVICE_IFACE,
                 timeout: int = 5) -> tuple[bool, list]:
    if not valid_id(dev_id):
        return False, []
    path = device_path(dev_id) + (f"/{sub}" if sub else "")
    return call(path, iface, method, sig, *values, timeout=timeout)


def _sample_device(dev_id: str) -> dict | None:
    return next((x for x in _sample_store()["devices"] if x["id"] == dev_id), None)


def request_pairing(dev_id: str) -> bool:
    if SAMPLE:
        d = _sample_device(dev_id)
        if d:
            d.update(paired=True, pair_state=PAIR_PAIRED)
        return d is not None
    ok, _v = _device_call(dev_id, "requestPairing")
    log(f"{dev_id}: pairing requested" + ("" if ok else " failed"), warning=not ok)
    return ok


def accept_pairing(dev_id: str) -> bool:
    if SAMPLE:
        return request_pairing(dev_id)
    ok, _v = _device_call(dev_id, "acceptPairing")
    log(f"{dev_id}: pairing accepted" + ("" if ok else " failed"), warning=not ok)
    return ok


def cancel_pairing(dev_id: str) -> bool:
    if SAMPLE:
        return True
    ok, _v = _device_call(dev_id, "cancelPairing")
    log(f"{dev_id}: pairing declined or cancelled" + ("" if ok else " failed"), warning=not ok)
    return ok


def unpair(dev_id: str) -> bool:
    if SAMPLE:
        d = _sample_device(dev_id)
        if d:
            d.update(paired=False, pair_state=PAIR_NONE)
        return True
    ok, _v = _device_call(dev_id, "unpair")
    log(f"{dev_id}: removed (unpaired)" + ("" if ok else " failed"), warning=not ok)
    return ok


def set_plugin(dev_id: str, plugin: str, on: bool) -> bool:
    if not plugin.startswith("kdeconnect_") or not plugin.replace("_", "").isalnum():
        return False
    if SAMPLE:
        d = _sample_device(dev_id)
        if d:
            d["enabled"][plugin] = on
        return d is not None
    ok, _v = _device_call(dev_id, "setPluginEnabled", "sb", plugin, "true" if on else "false")
    log(f"{dev_id}: {plugin} {'on' if on else 'off'}" + ("" if ok else " failed"), warning=not ok)
    return ok


def set_feature(dev_id: str, feature: str, on: bool) -> bool:
    return all([set_plugin(dev_id, p, on) for p in FEATURES[feature]])


def ring(dev_id: str) -> bool:
    if SAMPLE:
        return True
    ok, _v = _device_call(dev_id, "ring", sub="findmyphone", iface="org.kde.kdeconnect.device.findmyphone")
    log(f"{dev_id}: ring" + ("" if ok else " failed"), warning=not ok)
    return ok


def share(dev_id: str, paths: list[str]) -> bool:
    """Send files (KDE Connect's share plugin). Only existing regular files; folders cannot be shared."""
    files = [str(Path(p).resolve()) for p in paths if Path(p).is_file()]
    if not files:
        return False
    if SAMPLE:
        return True
    from urllib.parse import quote
    urls = ["file://" + quote(f) for f in files]
    ok, _v = _device_call(dev_id, "shareUrls", "as", str(len(urls)), *urls, sub="share",
                          iface="org.kde.kdeconnect.device.share", timeout=10)
    log(f"{dev_id}: share {len(urls)} file(s)" + ("" if ok else " failed"), warning=not ok)
    return ok


def browse(dev_id: str) -> str | None:
    """Mount the phone's storage (sshfs, KDE Connect's sftp plugin) and give the folder; None when it did not work."""
    if SAMPLE:
        return str(_home())
    ok, values = _device_call(dev_id, "mountAndWait", sub="sftp", iface="org.kde.kdeconnect.device.sftp", timeout=40)
    if not ok or not values or values[0] is not True:
        _e, err = _device_call(dev_id, "getMountError", sub="sftp", iface="org.kde.kdeconnect.device.sftp")
        log(f"{dev_id}: browse files failed: {err[0] if err else '?'}", warning=True)
        return None
    ok, values = _device_call(dev_id, "mountPoint", sub="sftp", iface="org.kde.kdeconnect.device.sftp")
    point = str(values[0]) if ok and values else ""
    log(f"{dev_id}: files mounted at {point}")
    return point or None


# ------------------------------------------------------------------------------------------------ pairing rules ---

def open_pairing_window() -> None:
    """Settings' Add dialog is open: let incoming pairing requests through (the agent checks this) for a while."""
    try:
        pairing_window_path().touch()
    except OSError:
        pass


def close_pairing_window() -> None:
    try:
        pairing_window_path().unlink(missing_ok=True)
    except OSError:
        pass


def pairing_window_open(now: float | None = None) -> bool:
    try:
        stamp = pairing_window_path().stat().st_mtime
    except OSError:
        return False
    return (now if now is not None else time.time()) - stamp < PAIRING_WINDOW_S


def pairing_allowed(cfg: dict, kind: str, window_open: bool) -> bool:
    """May a device of this kind ask to pair now? Phones while Phone Link is on, computers with Everyone nearby, and
    anything while Settings' Add dialog is open."""
    if window_open:
        return True
    if kind in PHONE_KINDS:
        return bool(cfg.get("phone_link"))
    return cfg.get("nearby") == "everyone"


def device_wanted(cfg: dict, d: Device) -> bool:
    """Should this paired device work now? Phones with Phone Link, computers with Nearby sharing."""
    return bool(cfg.get("phone_link")) if d.phone else cfg.get("nearby", "off") != "off"


# ------------------------------------------------------------------------------------------------ keeping in sync ---

def _ini_quote(value: str) -> str:
    """A string value as QSettings' INI format reads it back as one string (also with ',' or quotes)."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def share_config(dev_id: str) -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or _home() / ".config")
    return base / "kdeconnect" / dev_id / "kdeconnect_share" / "config"


def write_incoming_path(dev_id: str, folder: Path) -> bool:
    """KDE Connect's share plugin reads incoming_path from [General] of its per-device config (it syncs on every
    read, so the running daemon picks it up for the next file)."""
    if not valid_id(dev_id):
        return False
    path = share_config(dev_id)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    out, group, done = [], "", False
    for line in lines:
        s = line.strip()
        if s.startswith("["):
            if group == "General" and not done:
                out.append(f"incoming_path={_ini_quote(str(folder))}")
                done = True
            group = s.strip("[]")
        elif group == "General" and s.split("=", 1)[0].strip() == "incoming_path":
            if not done:
                out.append(f"incoming_path={_ini_quote(str(folder))}")
                done = True
            continue
        out.append(line)
    if not done:
        if "[General]" not in [x.strip() for x in out]:
            out = ["[General]", f"incoming_path={_ini_quote(str(folder))}", *([""] if out else []), *out]
        else:
            out.append(f"incoming_path={_ini_quote(str(folder))}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(out) + "\n", encoding="utf-8")
        return True
    except OSError as e:
        log(f"{dev_id}: cannot write the save folder: {e}", warning=True)
        return False


def _load_paused() -> dict[str, list[str]]:
    try:
        data = json.loads(paused_path().read_text(encoding="utf-8"))
        return {k: [p for p in v if isinstance(p, str)] for k, v in data.items() if valid_id(k) and isinstance(v, list)}
    except (OSError, ValueError, AttributeError):
        return {}


def _save_paused(paused: dict[str, list[str]]) -> None:
    try:
        if paused:
            paused_path().parent.mkdir(parents=True, exist_ok=True)
            paused_path().write_text(json.dumps(paused, indent=1) + "\n", encoding="utf-8")
        else:
            paused_path().unlink(missing_ok=True)
    except OSError as e:
        log(f"cannot write {paused_path()}: {e}", warning=True)


@contextmanager
def _one_at_a_time():
    """Settings and the agent sync at the same moment when the daemon starts. The second one waits for the first: together
    they lost part of the list of plugins to switch on again."""
    try:
        config_dir().mkdir(parents=True, exist_ok=True)
        lock = open(config_dir() / "phone-link.lock", "w")   # noqa: SIM115  (kept open while it is locked)
    except OSError as e:
        log(f"no lock: {e}", warning=True)
        yield
        return
    with lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _switched_on(d: Device) -> list[str]:
    """The plugins that are switched on for a device. Not 'loaded': a device that is away has nothing loaded, and all of
    these start when it comes back (B169)."""
    def on(plugin: str) -> bool:
        if plugin in d.enabled:
            return d.enabled[plugin]
        ok, values = call(device_path(d.id), DEVICE_IFACE, "isPluginEnabled", "s", plugin)
        return bool(values[0]) if ok and values else plugin in d.loaded
    return [p for p in d.supported if on(p)]


def sync_devices(cfg: dict, found: list[Device] | None = None) -> None:
    """Make the paired devices do what the settings say (see the module docstring). Idempotent: Settings runs it
    after a change, the agent when the daemon starts and when a device is paired."""
    if SAMPLE or not running():
        return
    with _one_at_a_time():
        _sync(cfg, devices() if found is None else found)


def _sync(cfg: dict, found: list[Device]) -> None:
    paused = _load_paused()
    folder = save_folder(cfg)
    for d in found:
        if not d.paired:
            continue
        write_incoming_path(d.id, folder)
        if d.phone:
            if not device_wanted(cfg, d):
                was_on = _switched_on(d)
                for p in was_on:
                    set_plugin(d.id, p, False)
                if was_on:
                    paused[d.id] = sorted({*paused.get(d.id, []), *was_on})
                    log(f"{d.id}: phone paused while Phone Link is off ({len(was_on)} plugins)")
            elif d.id in paused:
                for p in paused.pop(d.id):
                    set_plugin(d.id, p, True)
                log(f"{d.id}: phone resumed")
        else:
            share_on = device_wanted(cfg, d)
            if "kdeconnect_share" in d.supported and d.enabled.get("kdeconnect_share", "kdeconnect_share" in d.loaded) \
                    != share_on:
                set_plugin(d.id, "kdeconnect_share", share_on)
            for p in _switched_on(d):
                if p not in NEARBY_PLUGINS:
                    set_plugin(d.id, p, False)
    _save_paused(paused)


# ------------------------------------------------------------------------------------------------ on and off ---

def systemctl(*args: str) -> int:
    code, _out, err = run("systemctl", "--user", *args, timeout=60)
    if code != 0:
        log(f"systemctl --user {' '.join(args)}: exit {code} {' '.join(err.split())[-200:]}", warning=True)
    return code


def firewall(on: bool) -> str:
    """Open or close the Phone Link rule. 'ok', 'cancelled' or 'failed'. Without firewalld: nothing to do."""
    if SAMPLE:
        return "ok"
    helper = os.environ.get("BUGOS_PHONE_LINK_HELPER", "/usr/libexec/bugos-firewall-root")
    if not shutil.which("firewall-cmd") or not shutil.which("pkexec") or not os.access(helper, os.X_OK):
        log("firewall: no firewalld or helper, nothing to change")
        return "ok"
    code, _out, err = run("pkexec", helper, "phone-link", "on" if on else "off", timeout=120)
    log(f"firewall: phone-link {'on' if on else 'off'}: exit {code}" + (f" {' '.join(err.split())[-200:]}" if code
                                                                       else ""), warning=code not in (0, 126))
    return "ok" if code == 0 else "cancelled" if code == 126 else "failed"


def apply(cfg: dict, before: dict | None = None) -> str:
    """Save the settings and make the computer follow them: the daemon (and agent) on or off, the firewall rule, the
    paired devices. 'ok', 'failed' (the daemon did not start) or 'firewall' (it is on or off as asked, but the rule was
    not added or not removed)."""
    before = load() if before is None else before
    cfg = save(cfg)
    folder = "custom" if cfg["folder"] else "default"
    log(f"settings: phone_link={cfg['phone_link']} nearby={cfg['nearby']} folder={folder}")
    if SAMPLE:
        return "ok"
    if wanted(cfg):
        result = "ok"
        if not wanted(before) or not running():
            if systemctl("start", UNIT) != 0 or not running():
                log("the daemon did not start", warning=True)
                return "failed"
            if firewall(True) != "ok":
                result = "firewall"
        sync_devices(cfg)
        return result
    if wanted(before) or running():
        systemctl("stop", UNIT)
        if firewall(False) != "ok":
            return "firewall"
    return "ok"


# ------------------------------------------------------------------------------------------------ firewall reach ---

def firewall_blocks() -> bool:
    """Does the firewall stop KDE Connect on the network you are on now (a public zone, a rule removed)?"""
    if SAMPLE:
        import bugos_config as _c
        return bool(_c._VB.get("phone_link_blocked", False))
    import bugos_firewall as fw
    if fw.state() != "running":
        return False
    _c, dz, _e = fw.run("firewall-cmd", "--get-default-zone")
    _c, az, _e = fw.run("firewall-cmd", "--get-active-zones")
    default_zone = dz.strip()
    st = fw.Status("running", default_zone, connections=fw.connections(fw.parse_active_zones(az), default_zone))
    for z in st.used_zones():
        if fw.valid_zone(z):
            code, out, _e = fw.run("firewall-cmd", f"--info-zone={z}")
            if code == 0:
                st.zones[z] = fw.zone_from_info(z, fw.parse_info_zone(out))
    return fw.reach(fw.Listener("tcp", "*", PORT), st) == "blocked"


# ------------------------------------------------------------------------------------------------ texts ---

def apply_result_text(result: str, on: bool, what: str) -> str:
    """What to say when apply() did not answer 'ok'."""
    if result == "firewall":
        return (t("{w} staat aan, maar de firewallregel kon niet worden toegevoegd.",
                  "{w} is on, but the firewall rule couldn't be added.") if on
                else t("{w} staat uit, maar de firewallregel kon niet worden verwijderd.",
                       "{w} is off, but the firewall rule couldn't be removed.")).format(w=what)
    return (t("Kan {w} niet aanzetten.", "Couldn't turn on {w}.") if on
            else t("Kan {w} niet uitzetten.", "Couldn't turn off {w}.")).format(w=what)


def kind_name(d: Device) -> str:
    return {"phone": t("Telefoon", "Phone"), "smartphone": t("Telefoon", "Phone"), "tablet": t("Tablet", "Tablet"),
            "laptop": t("Laptop", "Laptop"), "desktop": t("Computer", "Computer"),
            "tv": t("Tv", "TV")}.get(d.kind, t("Apparaat", "Device"))


def state_text(d: Device) -> str:
    """'Connected · 82 % battery, charging', 'Not connected', 'Waiting for <name> to accept'."""
    if d.pair_state == PAIR_REQUESTED:
        return t("Wacht tot je het op {n} bevestigt", "Waiting for you to accept on {n}").format(n=d.name)
    if d.pair_state == PAIR_BY_PEER:
        return t("Wil koppelen", "Wants to pair")
    if not d.paired:
        return t("Niet gekoppeld", "Not paired")
    if not d.reachable:
        return t("Niet verbonden", "Not connected")
    parts = [t("Verbonden", "Connected")]
    if d.battery is not None:
        parts.append((t("{p}% batterij, laadt op", "{p}% battery, charging") if d.charging
                      else t("{p}% batterij", "{p}% battery")).format(p=d.battery))
    return " · ".join(parts)


def received_note(url: str, device_name: str) -> tuple[str, str, Path] | None:
    """(title, body, file) for the notification about a received file; None for a link or text (KDE Connect itself
    already says so) or a file that is not there."""
    from urllib.parse import unquote, urlsplit
    parts = urlsplit(url)
    if parts.scheme not in ("file", ""):
        return None
    path = Path(unquote(parts.path))
    if not path.is_absolute() or not path.is_file():
        return None
    body = t("{f} van {d}", "{f} from {d}").format(f=path.name, d=device_name) if device_name else path.name
    return t("Bestand ontvangen", "File received"), body, path


# ------------------------------------------------------------------------------------------------ transfers ---

class Transfers:
    """The job server's bookkeeping (org.kde.JobViewServerV2, in the agent): KDE Connect's sends and receives with
    their progress, and Cancel. Jobs of other apps are accepted and ignored (they get a view, nothing more)."""

    def __init__(self):
        self.jobs: dict[str, dict] = {}
        self.next = 1

    def new(self, desktop_entry: str, capabilities: int, hints: dict) -> str:
        self.prune()   # the agent runs all session: finished jobs go even when the picker never asks
        path = f"/org/kde/JobViewServer/JobView_{self.next}"
        self.next += 1
        self.jobs[path] = {"id": path.rsplit("_", 1)[1], "ours": desktop_entry in KDECONNECT_ENTRIES,
                           "cancel": bool(capabilities & 1), "title": "", "device": "", "file": "", "processed": 0,
                           "total": 0, "percent": 0, "files": 0, "total_files": 0, "done": False, "code": 0,
                           "error": "", "sending": False, "started": time.time(), "ended": 0.0}
        self.update(path, hints)
        return path

    def update(self, path: str, props: dict) -> None:
        job = self.jobs.get(path)
        if job is None or not job["ours"]:
            return
        if "title" in props:
            job["title"] = str(props["title"])
        if "descriptionValue1" in props:
            # KDE Connect's description (KJob::description, sent as one update): receiving has two fields
            # (Source: the device, Destination: the folder), sending one (File: the file's name).
            value = str(props.get("descriptionValue1") or "")
            if props.get("descriptionLabel2"):
                job.update(sending=False, device=value)
            else:
                job.update(sending=True, file=value)
        for key, name in (("processedBytes", "processed"), ("totalBytes", "total"), ("percent", "percent"),
                          ("processedFiles", "files"), ("totalFiles", "total_files")):
            if key in props:
                try:
                    job[name] = int(props[key])
                except (TypeError, ValueError):
                    pass
        if job["total"] and "percent" not in props:
            job["percent"] = min(100, job["processed"] * 100 // max(job["total"], 1))

    def terminate(self, path: str, error_code: int, message: str) -> None:
        job = self.jobs.get(path)
        if job is None:
            return
        if not job["ours"]:
            self.jobs.pop(path, None)
            return
        job.update(done=True, ended=time.time(), code=int(error_code),
                   error="" if not error_code else (message or str(error_code)))
        if not error_code:
            job["percent"] = 100

    def summary(self, now: float | None = None) -> list[dict]:
        """KDE Connect's jobs (finished ones for a minute), newest first, for the picker."""
        self.prune(now)
        out = [dict(j) for j in self.jobs.values() if j["ours"]]
        return sorted(out, key=lambda j: -j["started"])

    def prune(self, now: float | None = None) -> None:
        """Forget the jobs that finished more than a minute ago."""
        now = time.time() if now is None else now
        for path in [p for p, j in self.jobs.items() if j["done"] and now - j["ended"] > 60]:
            self.jobs.pop(path, None)

    def cancellable(self, job_id: str) -> str | None:
        """The view path of a running job of ours with this id."""
        for path, j in self.jobs.items():
            if j["id"] == job_id and j["ours"] and not j["done"]:
                return path
        return None


def transfers() -> list[dict]:
    """The agent's KDE Connect jobs (empty when the agent does not run or is not the job server)."""
    if SAMPLE:
        return list(_sample_store().get("transfers", []))
    code, out, _err = run("busctl", "--user", "--timeout=3", "--json=short", "call", AGENT_NAME, AGENT_PATH,
                          AGENT_IFACE, "Transfers", timeout=8)
    if code != 0:
        return []
    for line in out.splitlines():
        try:
            value = unwrap(json.loads(line))
            value = value[0] if isinstance(value, list) and value else value
            data = json.loads(value) if isinstance(value, str) else []
            return data if isinstance(data, list) else []
        except ValueError:
            continue
    return []


def tracks_transfers() -> bool:
    """Is the agent the job server, so transfers have progress and Cancel?"""
    if SAMPLE:
        return True
    code, out, _err = run("busctl", "--user", "--timeout=3", "--json=short", "call", AGENT_NAME, AGENT_PATH,
                          AGENT_IFACE, "TracksTransfers", timeout=8)
    try:
        return code == 0 and unwrap(json.loads(out.strip().splitlines()[0]))[0] is True
    except (ValueError, IndexError, TypeError, KeyError):
        return False


def cancel_transfer(job_id: str) -> bool:
    if SAMPLE:
        return True
    code, out, _err = run("busctl", "--user", "--timeout=3", "call", AGENT_NAME, AGENT_PATH, AGENT_IFACE, "Cancel",
                          "s", job_id, timeout=8)
    ok = code == 0 and out.strip() == "b true"   # false: the transfer has ended already
    log(f"transfer {job_id}: cancel" + ("" if ok else " failed"), warning=not ok)
    return ok


# ------------------------------------------------------------------------------------------------ sample ---

def _sample_data() -> dict:
    """BUGOS_INSTELLINGEN_VOORBEELD=1 (screenshots, tests): a paired phone that is connected, a paired PC away, a
    laptop nearby that is not paired, and a phone nearby that is not paired."""
    phone_plugins = ["kdeconnect_battery", "kdeconnect_notifications", "kdeconnect_clipboard", "kdeconnect_share",
                     "kdeconnect_findmyphone", "kdeconnect_sftp", "kdeconnect_mousepad", "kdeconnect_presenter",
                     "kdeconnect_ping"]
    return {
        "config": {"phone_link": True, "nearby": "mine", "folder": None},
        "name": "BugOS-PC",
        "devices": [
            {"id": "a1b2c3d4_phone", "name": "Pixel 8", "kind": "phone", "reachable": True, "paired": True,
             "pair_state": PAIR_PAIRED, "supported": phone_plugins, "loaded": phone_plugins,
             "enabled": {p: p != "kdeconnect_mousepad" and p != "kdeconnect_presenter" for p in phone_plugins},
             "battery": 82, "charging": False},
            {"id": "e5f6a7b8_studio", "name": "Studio PC", "kind": "desktop", "reachable": False, "paired": True,
             "pair_state": PAIR_PAIRED, "supported": ["kdeconnect_share", "kdeconnect_ping"],
             "loaded": ["kdeconnect_share", "kdeconnect_ping"], "enabled": {"kdeconnect_share": True}},
            {"id": "c9d0e1f2_laptop", "name": "Sam's laptop", "kind": "laptop", "reachable": True, "paired": False,
             "pair_state": PAIR_NONE, "verification": "4F2A 9C10"},
            {"id": "f3a4b5c6_tablet", "name": "Galaxy Tab", "kind": "tablet", "reachable": True, "paired": False,
             "pair_state": PAIR_NONE, "verification": "77B1 0E3D"},
        ],
        "transfers": [],
    }
