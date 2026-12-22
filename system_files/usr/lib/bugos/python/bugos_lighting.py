"""BugOS Lighting: every RGB device in one place, like Dynamic Lighting in Windows 11 (Settings > Devices > Lighting).

OpenRGB (Fedora packages 'openrgb' and 'openrgb-udev-rules') knows the lighting of keyboards, mice, headsets, graphics
cards, memory and motherboards. It runs as the user's own service in server mode (bugos-openrgb.service, only on
127.0.0.1) once you turn Lighting on, and BugOS talks to it with its network SDK (the small binary protocol below,
protocol version 3). Its udev rules give the person at the computer the USB devices. The I2C buses of memory and
motherboard lighting (the chipset's SMBus) stay root's (61-bugos-smbus.rules) until Lighting is turned on: then
/usr/libexec/bugos-lighting-root smbus-on, after an administrator's password, gives them to the person at the
computer (also after a restart), and turning Lighting off takes them back. Without that password USB devices still
work, and the journal says why memory and motherboard lighting do not. i2c-dev itself is already loaded for monitor
brightness (modules-load.d/bugos-ddc.conf).

What you choose is kept in ~/.config/bugos/lighting.json:
  enabled     Lighting on: the service runs and BugOS sets your devices; off: BugOS leaves them alone (they keep the
              lighting their own firmware gives them, as with Dynamic Lighting off in Windows) and the service stops.
  effect      static | breathing | spectrum | off
  color       '#RRGGBB'; accent: true uses the accent colour instead (kdeglobals AccentColor, else BugOS red)
  brightness  0-100
  devices     {device key: false} for a device you turned off here (left alone)

OpenRGB answers before it has looked for the devices: its first list is empty or half, and it only tells that the list
changed (DEVICE_LIST_UPDATED). So bugos-lighting.service ('bugos-lighting watch') runs beside the server: it sets the
saved choice once the list has settled, and again each time it changes; in between it waits on the socket.
'bugos-lighting apply' does it once.

A device has its own modes. The effect is mapped onto them: Static on 'Static' (or 'Direct' with every LED the same
colour), Breathing on 'Breathing', Spectrum on 'Spectrum Cycle' / 'Rainbow' and the like, Off on 'Off' (or all LEDs
black). A device without a mode for the effect gets the static colour; that goes to the journal. Brightness uses the
mode's own brightness where it has one, and otherwise dims the colour.

Tests: BUGOS_OPENRGB_PORT (a fake SDK server), XDG_CONFIG_HOME, BUGOS_LIGHTING_LOG. Preview: SAMPLE_DEVICES.
"""

from __future__ import annotations

import functools
import json
import os
import re
import socket
import struct
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import bugos_config as bi

HOST = "127.0.0.1"
PORT = 6742
CLIENT_NAME = "BugOS Settings"
PROTOCOL = 3                       # the highest SDK protocol this client speaks (brightness per mode)
SERVICE = "bugos-openrgb.service"
SETTLE_QUIET = 2.0                 # the server's list of devices is complete after this many seconds without a change
SETTLE_LIMIT = 15.0                # ... and is taken as it is after this many in all
# Memory and motherboard buses (SMBus) for the person at the computer: the mark 61-bugos-smbus.rules reads, and the
# root helper that sets it.
SMBUS_FLAG_PATH = "/etc/bugos/lighting-smbus"
LIGHTING_ROOT = "/usr/libexec/bugos-lighting-root"

# Packet ids of the OpenRGB SDK (NetworkProtocol.h).
REQUEST_CONTROLLER_COUNT = 0
REQUEST_CONTROLLER_DATA = 1
REQUEST_PROTOCOL_VERSION = 40
SET_CLIENT_NAME = 50
DEVICE_LIST_UPDATED = 100          # from the server, at any time
UPDATELEDS = 1050
SETCUSTOMMODE = 1100
UPDATEMODE = 1101

# Mode flags and colour modes (RGBController.h).
HAS_BRIGHTNESS = 1 << 4
HAS_PER_LED_COLOR = 1 << 5
HAS_MODE_SPECIFIC_COLOR = 1 << 6
COLORS_NONE, COLORS_PER_LED, COLORS_MODE_SPECIFIC, COLORS_RANDOM = 0, 1, 2, 3

EFFECTS = ("static", "breathing", "spectrum", "off")
# Mode names per effect, in order of preference (lower case). OpenRGB's controllers name them this way.
MODE_NAMES = {
    "static": ("static",),
    "breathing": ("breathing",),
    "spectrum": ("spectrum cycle", "spectrum", "rainbow wave", "rainbow", "color cycle", "colour cycle", "cycle"),
    "off": ("off",),
}
DIRECT = ("direct", "custom")
# Device types (RGBController.h device_type), for the icon and the order on the page.
TYPES = {0: "motherboard", 1: "memory", 2: "graphics", 3: "cooler", 4: "ledstrip", 5: "keyboard", 6: "mouse",
         7: "mousemat", 8: "headset", 9: "headset_stand", 10: "gamepad", 11: "light", 12: "speaker", 13: "virtual",
         14: "storage", 15: "case", 16: "microphone", 17: "accessory", 18: "keypad"}

DEFAULTS = {"enabled": False, "effect": "static", "color": "#FFFFFF", "accent": False, "brightness": 100, "devices": {}}
BUGOS_ACCENT = "#DE2F3E"


def log(line: str) -> None:
    """Diagnostics to the journal (journalctl -t bugos-lighting); BUGOS_LIGHTING_LOG: also a file."""
    extra = os.environ.get("BUGOS_LIGHTING_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-lighting", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001
        pass


log_once = functools.cache(log)   # why the page is hidden: Settings asks every second (B332)


def port() -> int:
    try:
        return int(os.environ.get("BUGOS_OPENRGB_PORT", PORT))
    except ValueError:
        return PORT


# ============================================================================================ the SDK client ===

@dataclass
class Mode:
    name: str
    value: int = 0
    flags: int = 0
    speed_min: int = 0
    speed_max: int = 0
    brightness_min: int = 0
    brightness_max: int = 0
    colors_min: int = 0
    colors_max: int = 0
    speed: int = 0
    brightness: int = 0
    direction: int = 0
    color_mode: int = 0
    colors: list[int] = field(default_factory=list)


@dataclass
class Zone:
    name: str
    type: int = 0
    leds_min: int = 0
    leds_max: int = 0
    leds_count: int = 0
    matrix: bytes = b""   # the raw matrix (height, width, map), sent back unchanged


@dataclass
class Controller:
    index: int
    type: int
    name: str
    vendor: str = ""
    description: str = ""
    version: str = ""
    serial: str = ""
    location: str = ""
    active_mode: int = 0
    modes: list[Mode] = field(default_factory=list)
    zones: list[Zone] = field(default_factory=list)
    leds: list[str] = field(default_factory=list)
    colors: list[int] = field(default_factory=list)

    @property
    def key(self) -> str:
        """Stable across restarts: the name with the serial number, or with where it sits (the USB or I2C path)."""
        return f"{self.name}|{self.serial or self.location}"

    @property
    def kind(self) -> str:
        return TYPES.get(self.type, "accessory")

    def mode(self, names: tuple[str, ...]) -> int | None:
        lower = [m.name.strip().lower() for m in self.modes]
        for n in names:
            if n in lower:
                return lower.index(n)
        return None


class Reader:
    """Reads the little-endian fields of a controller description."""

    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def take(self, fmt: str):
        size = struct.calcsize(fmt)
        if self.pos + size > len(self.data):
            raise ValueError("controller data too short")
        (v,) = struct.unpack_from(fmt, self.data, self.pos)
        self.pos += size
        return v

    def u16(self) -> int:
        return self.take("<H")

    def u32(self) -> int:
        return self.take("<I")

    def i32(self) -> int:
        return self.take("<i")

    def raw(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise ValueError("controller data too short")
        b = self.data[self.pos:self.pos + n]
        self.pos += n
        return b

    def string(self) -> str:
        n = self.u16()
        return self.raw(n).rstrip(b"\0").decode("utf-8", "replace")


def parse_controller(index: int, data: bytes, version: int) -> Controller:
    """A controller description (REQUEST_CONTROLLER_DATA reply) as the server writes it for this protocol version."""
    r = Reader(data)
    r.u32()                                  # data_size
    c = Controller(index, r.i32(), r.string())
    if version >= 1:
        c.vendor = r.string()
    c.description, c.version, c.serial, c.location = r.string(), r.string(), r.string(), r.string()
    n_modes = r.u16()
    c.active_mode = r.i32()
    for _ in range(n_modes):
        m = Mode(r.string(), r.i32(), r.u32(), r.u32(), r.u32())
        if version >= 3:
            m.brightness_min, m.brightness_max = r.u32(), r.u32()
        m.colors_min, m.colors_max, m.speed = r.u32(), r.u32(), r.u32()
        if version >= 3:
            m.brightness = r.u32()
        m.direction, m.color_mode = r.u32(), r.u32()
        m.colors = [r.u32() for _ in range(r.u16())]
        c.modes.append(m)
    for _ in range(r.u16()):
        z = Zone(r.string(), r.i32(), r.u32(), r.u32(), r.u32())
        matrix_len = r.u16()
        z.matrix = r.raw(matrix_len) if matrix_len else b""
        c.zones.append(z)
    for _ in range(r.u16()):
        c.leds.append(r.string())
        r.u32()                              # the LED's value
    c.colors = [r.u32() for _ in range(r.u16())]
    return c


def _string(s: str) -> bytes:
    b = s.encode("utf-8") + b"\0"
    return struct.pack("<H", len(b)) + b


def mode_bytes(index: int, m: Mode, version: int) -> bytes:
    """UPDATEMODE's payload: data_size, the mode's index and the mode, as GetModeDescription writes it."""
    body = struct.pack("<i", index) + _string(m.name) + struct.pack("<iIII", m.value, m.flags, m.speed_min, m.speed_max)
    if version >= 3:
        body += struct.pack("<II", m.brightness_min, m.brightness_max)
    body += struct.pack("<III", m.colors_min, m.colors_max, m.speed)
    if version >= 3:
        body += struct.pack("<I", m.brightness)
    body += struct.pack("<II", m.direction, m.color_mode)
    body += struct.pack("<H", len(m.colors)) + b"".join(struct.pack("<I", c) for c in m.colors)
    return struct.pack("<I", len(body) + 4) + body


def colors_bytes(colors: list[int]) -> bytes:
    """UPDATELEDS's payload: data_size, the number of colours and the colours (0x00BBGGRR)."""
    body = struct.pack("<H", len(colors)) + b"".join(struct.pack("<I", c) for c in colors)
    return struct.pack("<I", len(body) + 4) + body


def rgb(hex_color: str) -> tuple[int, int, int]:
    h = (hex_color or "").strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return 255, 255, 255
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def pack_color(r: int, g: int, b: int) -> int:
    return (r & 255) | ((g & 255) << 8) | ((b & 255) << 16)


class Client:
    """One connection to the OpenRGB server."""

    def __init__(self, host: str = HOST, port_: int | None = None, timeout: float = 3.0):
        self.sock = socket.create_connection((host, port_ or port()), timeout=timeout)
        self.changes = self.listed = 0             # how often the list changed, and at which change it was last read
        self.changed_at = time.monotonic()
        self.version = self._negotiate()
        self._send(SET_CLIENT_NAME, CLIENT_NAME.encode() + b"\0")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def _send(self, packet: int, payload: bytes = b"", device: int = 0) -> None:
        self.sock.sendall(struct.pack("<4sIII", b"ORGB", device, packet, len(payload)) + payload)

    def _recv_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("OpenRGB closed the connection")
            buf += chunk
        return buf

    def _message(self) -> tuple[int, bytes]:
        magic, _dev, pid, size = struct.unpack("<4sIII", self._recv_exact(16))
        if magic != b"ORGB":
            raise ConnectionError("not an OpenRGB server")
        payload = self._recv_exact(size) if size else b""
        if pid == DEVICE_LIST_UPDATED:
            self.changes += 1
            self.changed_at = time.monotonic()
        return pid, payload

    def _reply(self, packet: int) -> bytes:
        """The next reply with this packet id (DEVICE_LIST_UPDATED may come in between)."""
        while True:
            pid, payload = self._message()
            if pid == packet:
                return payload

    def _listen(self, seconds: float | None) -> None:
        """Wait on the socket for a message that was not asked for, at most this long (None: for ever)."""
        old = self.sock.gettimeout()
        self.sock.settimeout(seconds)
        try:
            self.sock.recv(1, socket.MSG_PEEK)
        except TimeoutError:
            return
        finally:
            self.sock.settimeout(old)
        self._message()

    def _negotiate(self) -> int:
        """The protocol both sides speak. A server too old to answer (protocol 0) stays silent: then 0."""
        self._send(REQUEST_PROTOCOL_VERSION, struct.pack("<I", PROTOCOL))
        old = self.sock.gettimeout()
        self.sock.settimeout(1.0)
        try:
            (server,) = struct.unpack("<I", self._reply(REQUEST_PROTOCOL_VERSION)[:4])
        except (socket.timeout, struct.error):
            server = 0
        finally:
            self.sock.settimeout(old)
        return min(PROTOCOL, server)

    def settled(self) -> list[Controller]:
        """The devices once the server has looked for them: no change for SETTLE_QUIET seconds and not an empty list, or
        what there is after SETTLE_LIMIT."""
        end = time.monotonic() + SETTLE_LIMIT
        while True:
            now, quiet = time.monotonic(), min(end, self.changed_at + SETTLE_QUIET)
            if now < quiet:
                self._listen(quiet - now)
                continue
            found = self.controllers()
            if now >= end or (found and self.changes == self.listed):
                return found
            if self.changes == self.listed:
                self._listen(end - now)

    def wait_change(self) -> None:
        """Until the list is another one than was read last. ConnectionError when the server is gone."""
        while self.changes == self.listed:
            self._listen(None)

    def controllers(self) -> list[Controller]:
        self.listed = self.changes
        self._send(REQUEST_CONTROLLER_COUNT)
        (count,) = struct.unpack("<I", self._reply(REQUEST_CONTROLLER_COUNT)[:4])
        out = []
        for i in range(count):
            payload = struct.pack("<I", self.version) if self.version else b""
            self._send(REQUEST_CONTROLLER_DATA, payload, i)
            try:
                out.append(parse_controller(i, self._reply(REQUEST_CONTROLLER_DATA), self.version))
            except ValueError as e:
                log(f"device {i}: unreadable description ({e})")
        return out

    def update_mode(self, c: Controller, index: int, m: Mode) -> None:
        self._send(UPDATEMODE, mode_bytes(index, m, self.version), c.index)

    def custom_mode(self, c: Controller) -> None:
        self._send(SETCUSTOMMODE, b"", c.index)

    def update_leds(self, c: Controller, colors: list[int]) -> None:
        self._send(UPDATELEDS, colors_bytes(colors), c.index)


# ============================================================================================ the effects ===

def scaled(color: tuple[int, int, int], brightness: int) -> tuple[int, int, int]:
    f = max(0, min(100, brightness)) / 100
    return tuple(round(v * f) for v in color)  # type: ignore[return-value]


def _all_leds(client: Client, c: Controller, color: int) -> None:
    client.update_leds(c, [color] * max(1, len(c.leds)))


def set_effect(client: Client, c: Controller, effect: str, color: tuple[int, int, int], brightness: int) -> str:
    """Put one device on an effect. Returns the mode it used ('Static', 'Direct', ...), for the journal."""
    want = MODE_NAMES.get(effect, MODE_NAMES["static"])
    index = c.mode(want)
    if index is None and effect in ("breathing", "spectrum"):
        log(f"{c.name}: no mode for {effect}; static colour instead")
        effect, index = "static", c.mode(MODE_NAMES["static"])
    if effect == "off":
        if index is not None:
            m = c.modes[index]
            client.update_mode(c, index, m)
            return m.name
        return _direct(client, c, (0, 0, 0))
    if index is None:   # static without a Static mode
        return _direct(client, c, scaled(color, brightness))
    m = Mode(**vars(c.modes[index]))
    m.colors = list(m.colors)
    full = color
    if m.flags & HAS_BRIGHTNESS and m.brightness_max != m.brightness_min:
        lo, hi = sorted((m.brightness_min, m.brightness_max))
        m.brightness = round(lo + (hi - lo) * max(0, min(100, brightness)) / 100)
    else:
        full = scaled(color, brightness)
    packed = pack_color(*full)
    per_led = False
    if effect != "spectrum":
        if m.flags & HAS_MODE_SPECIFIC_COLOR and m.colors_max >= 1:
            m.color_mode = COLORS_MODE_SPECIFIC
            m.colors = [packed] * max(1, m.colors_min)
        elif m.flags & HAS_PER_LED_COLOR:
            m.color_mode = COLORS_PER_LED
            per_led = True
    client.update_mode(c, index, m)
    if per_led:
        _all_leds(client, c, packed)
    return m.name


def _direct(client: Client, c: Controller, color: tuple[int, int, int]) -> str:
    """Every LED one colour through the device's Direct mode (or OpenRGB's custom mode)."""
    index = c.mode(DIRECT)
    if index is not None:
        m = Mode(**vars(c.modes[index]))
        m.color_mode = COLORS_PER_LED
        client.update_mode(c, index, m)
        name = m.name
    else:
        client.custom_mode(c)
        name = "custom"
    _all_leds(client, c, pack_color(*color))
    return name


# ============================================================================================= your choice ===

def config_path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "lighting.json"


def _valid(data) -> dict:
    """Every setting with a value of its own kind; anything else (a damaged file, or one edited by hand) is its default."""
    data = data if isinstance(data, dict) else {}
    cfg = {key: data[key] if type(data.get(key)) is type(default) else default for key, default in DEFAULTS.items()}
    if cfg["effect"] not in EFFECTS:
        cfg["effect"] = DEFAULTS["effect"]
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", cfg["color"]):
        cfg["color"] = DEFAULTS["color"]
    cfg["brightness"] = max(0, min(100, cfg["brightness"]))
    cfg["devices"] = {key: False for key, on in cfg["devices"].items() if on is False}
    return cfg


def load() -> dict:
    if bi.VOORBEELD:
        return _valid(bi._VB.setdefault("lighting", {"enabled": True}))
    try:
        return _valid(json.loads(config_path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return _valid({})


def save(cfg: dict) -> None:
    if bi.VOORBEELD:
        bi._VB["lighting"] = dict(cfg)
        return
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(p)


def accent_color() -> str:
    """The accent colour: the one chosen in KDE (kdeglobals [General] AccentColor=r,g,b), else BugOS red."""
    p = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kdeglobals"
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return BUGOS_ACCENT
    group = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            group = line
        elif group == "[General]" and line.startswith("AccentColor="):
            parts = line.split("=", 1)[1].split(",")
            try:
                r, g, b = (max(0, min(255, int(x))) for x in parts[:3])
                return f"#{r:02X}{g:02X}{b:02X}"
            except ValueError:
                break
    return BUGOS_ACCENT


def effective_color(cfg: dict) -> str:
    return accent_color() if cfg.get("accent") else (cfg.get("color") or "#FFFFFF")


# ================================================================================================ devices ===

SAMPLE_DEVICES = [
    Controller(0, 5, "Corsair K95 RGB PLATINUM XT", "Corsair", serial="K95XT0001",
               modes=[Mode("Direct", flags=HAS_PER_LED_COLOR, color_mode=COLORS_PER_LED),
                      Mode("Static", flags=HAS_MODE_SPECIFIC_COLOR, colors_min=1, colors_max=1),
                      Mode("Breathing", flags=HAS_MODE_SPECIFIC_COLOR, colors_min=1, colors_max=2),
                      Mode("Spectrum Cycle")], leds=["Key: A"] * 4),
    Controller(1, 6, "Razer Basilisk V3 X HyperSpeed", "Razer", location="HID: /dev/hidraw7",
               modes=[Mode("Direct", flags=HAS_PER_LED_COLOR, color_mode=COLORS_PER_LED),
                      Mode("Off"), Mode("Static", flags=HAS_MODE_SPECIFIC_COLOR, colors_min=1, colors_max=1),
                      Mode("Spectrum Cycle")], leds=["Logo"]),
]


def service_active() -> bool:
    if bi.VOORBEELD:
        return bool(load().get("enabled"))
    try:
        return subprocess.run(["systemctl", "--user", "is-active", "--quiet", SERVICE], timeout=5).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def smbus_flag() -> Path:
    return Path(os.environ.get("BUGOS_SMBUS_FLAG", SMBUS_FLAG_PATH))


def smbus_access(on: bool) -> bool:
    """Give the memory and motherboard buses (SMBus) to the person at the computer, or take them back, through the
    root helper (on asks for an administrator's password). True when it is so afterwards."""
    if on == smbus_flag().exists():
        return True
    args = ["pkexec", LIGHTING_ROOT, "smbus-on" if on else "smbus-off"]
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        log(f"{' '.join(args)}: {e}")
        return False
    if p.returncode != 0:
        log(f"{' '.join(args)}: exit {p.returncode}: {p.stderr.strip()[:300]}")
    return p.returncode == 0


def set_service(on: bool, wanted=lambda: True) -> bool:
    """Start the OpenRGB server for this account (and at every sign-in), or stop it. On: first the memory and
    motherboard buses (an administrator's password); without them USB devices still work. Off: they go back to root.
    wanted: asked again after the password; no longer wanted by then, nothing is started (turning it off comes next)."""
    if bi.VOORBEELD:
        return True
    if on:
        if not smbus_access(True):
            log("memory and motherboard lighting needs the administrator password (SMBus); only USB and graphics card "
                "lighting is set")
        if not wanted():
            return True
    args = ["systemctl", "--user", "enable" if on else "disable", "--now", SERVICE]
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        log(f"{' '.join(args)}: {e}")
        return False
    if p.returncode != 0:
        log(f"{' '.join(args)}: exit {p.returncode}: {p.stderr.strip()[:300]}")
    if not on:
        smbus_access(False)
    return p.returncode == 0


def connect(wait: float = 0.0) -> Client | None:
    """A connection to the server, or None when it does not answer. wait: keep trying this long (it is just started)."""
    end = time.monotonic() + wait
    while True:
        try:
            return Client()
        except (OSError, struct.error) as e:
            if time.monotonic() >= end:
                log(f"OpenRGB server on {HOST}:{port()} does not answer: {e}")
                return None
        time.sleep(0.5)


def devices(wait: float = 0.0, settled: bool = False) -> list[Controller] | None:
    """The RGB devices OpenRGB found, or None when its server does not answer (yet). wait: keep trying this long.
    settled: only when it has looked for them (a few seconds after it started), otherwise what it has now."""
    if bi.VOORBEELD:
        return list(bi._VB.get("lighting_devices", SAMPLE_DEVICES))
    client = connect(wait)
    if client is None:
        return None
    with client:
        try:
            return client.settled() if settled else client.controllers()
        except (OSError, struct.error) as e:
            log(f"OpenRGB server on {HOST}:{port()} stopped answering: {e}")
            return None


def set_all(client: Client, found: list[Controller], cfg: dict) -> tuple[int, int]:
    """Set the choice on each of these devices that is on here. Returns (devices set, devices that failed)."""
    color = rgb(effective_color(cfg))
    done = failed = 0
    for c in found:
        if not cfg["devices"].get(c.key, True):
            continue
        try:
            used = set_effect(client, c, cfg["effect"], color, int(cfg["brightness"]))
            log(f"{c.name}: {cfg['effect']} through mode {used}")
            done += 1
        except (OSError, ValueError) as e:
            log(f"{c.name}: could not set {cfg['effect']}: {e}")
            failed += 1
    return done, failed


def apply(cfg: dict | None = None) -> tuple[int, int]:
    """Set the choice on every device that is there now. Returns (devices set, devices that failed)."""
    cfg = cfg or load()
    if not cfg.get("enabled"):
        return 0, 0
    if bi.VOORBEELD:
        bi._VB.setdefault("lighting_applied", []).append(dict(cfg))
        return len([d for d in SAMPLE_DEVICES if cfg["devices"].get(d.key, True)]), 0
    client = connect()
    if client is None:
        return 0, 1
    with client:
        try:
            return set_all(client, client.controllers(), cfg)
        except (OSError, struct.error) as e:
            log(f"apply: the OpenRGB server stopped answering: {e}")
            return 0, 1


def present() -> bool:
    """Lighting is on the page list when OpenRGB is installed and there is something to light: an RGB device OpenRGB
    knows by its USB id (its udev rules list them), or devices the server found before (a cache of their count)."""
    if bi.VOORBEELD:
        return True
    import shutil
    if not shutil.which("openrgb"):
        log_once("no openrgb: the Lighting page is hidden")
        return False
    if load().get("enabled") or cached_count() > 0:
        return True
    try:
        import bugos_headset as bh
        ids = bh.supported_ids(Path(os.environ.get("BUGOS_OPENRGB_RULES", "/usr/lib/udev/rules.d/60-openrgb.rules")))
        found = bool(ids & bh.usb_ids())
    except OSError:
        found = False
    if not found:
        log_once("no RGB device found by USB id and none seen by OpenRGB: the Lighting page is hidden")
    return found


def cache_path() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "bugos" / "lighting-devices"


def cached_count() -> int:
    try:
        return int(cache_path().read_text().strip() or 0)
    except (OSError, ValueError):
        return 0


def remember_count(n: int) -> None:
    try:
        cache_path().parent.mkdir(parents=True, exist_ok=True)
        cache_path().write_text(f"{n}\n")
    except OSError:
        pass


def main(argv: list[str]) -> int:
    if argv not in (["apply"], ["watch"]):
        import sys
        print("usage: bugos-lighting apply|watch", file=sys.stderr)
        return 2
    watch, tries = argv == ["watch"], 0
    if not load().get("enabled"):
        return 0
    if not smbus_flag().exists():
        log("memory and motherboard lighting is off: their buses (SMBus) are root's until Lighting is turned on "
            "again in Settings (administrator password)")
    while tries < 5 and (client := connect(wait=2.0 if tries else 30.0)) is not None:
        with client:
            try:
                while True:
                    found = client.settled()
                    remember_count(len(found))
                    cfg = load()
                    if not cfg.get("enabled"):
                        return 0
                    done, failed = set_all(client, found, cfg)
                    log(f"{argv[0]}: {done} device(s) set, {failed} failed")
                    if not watch:
                        return 1 if failed else 0
                    tries = 0
                    if load() == cfg:   # else it was changed in Settings in the meantime: once more
                        client.wait_change()
            except (OSError, struct.error) as e:
                log(f"{argv[0]}: the OpenRGB server stopped answering: {e}")
                tries += 1
    return 0 if watch else 1   # watch: the server is gone, and systemd takes this service along
