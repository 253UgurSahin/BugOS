#!/usr/bin/env python3
"""Tests for RGB lighting (bugos_lighting) and Settings > Devices > Lighting.

- A fake OpenRGB SDK server (TCP on 127.0.0.1, its own encoder written from OpenRGB's NetworkServer and RGBController,
  protocol 4 so the client has to settle on 3): three devices like the owner's (a Corsair keyboard with Direct, Static,
  Breathing with brightness and Spectrum Cycle; a Razer mouse with Direct, Off, a per-LED Static and no Breathing; a
  memory stick with only Direct and four LEDs).
- The client: the negotiated protocol, the client name, every device's name, vendor, modes, zones and LEDs.
- Effects: what is sent per device (UPDATEMODE with the mode as OpenRGB encodes it, UPDATELEDS, SETCUSTOMMODE) for
  static, breathing, spectrum and off, brightness through the mode or by dimming the colour, the fallbacks that go
  to the journal, a device turned off here (nothing sent), the accent colour (kdeglobals), Lighting off (nothing).
- 'bugos-lighting apply' (main) and the device count cache; no server: honest failure; present() by USB id.
- A server that is still looking for its devices, as the real one is right after it starts: an empty list first, then one
  device after another, each with DEVICE_LIST_UPDATED. apply, the page and 'bugos-lighting watch' (bugos-lighting.service)
  wait for them; watch sets the lighting again when the list changes later, and ends with the server.
- The page in preview: devices with a switch each, a change saves and applies, Lighting off disables the rest with a
  line, Beta.

Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_lighting.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-lighting-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", HOME=str(TMP / "home"),
                  XDG_CONFIG_HOME=str(TMP / "config"), XDG_CACHE_HOME=str(TMP / "cache"), BUGOS_SYS=str(TMP / "sys"),
                  BUGOS_LIGHTING_LOG=str(TMP / "lighting.log"), BUGOS_SETTINGS_LOG=str(TMP / "settings.log"),
                  BUGOS_OPENRGB_RULES=str(TMP / "60-openrgb.rules"),
                  QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
os.environ.pop("LANGUAGE", None)
(TMP / "home").mkdir()
(TMP / "config").mkdir()

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


import bugos_config as bi  # noqa: E402
import bugos_lighting as bl  # noqa: E402

# ====================================================================================== a fake OpenRGB server ===
# Mode flags as in RGBController.h.
SPEED, BRIGHT, PER_LED, SPECIFIC = 1 << 0, 1 << 4, 1 << 5, 1 << 6


def s(text: str) -> bytes:
    b = text.encode() + b"\0"
    return struct.pack("<H", len(b)) + b


def mode(name, value, flags, colors_min=0, colors_max=0, bmin=0, bmax=0, bright=0, color_mode=0, colors=()):
    return dict(name=name, value=value, flags=flags, smin=0, smax=0, bmin=bmin, bmax=bmax, cmin=colors_min,
                cmax=colors_max, speed=0, bright=bright, dir=0, cmode=color_mode, colors=list(colors))


def encode_mode(m: dict, version: int) -> bytes:
    out = s(m["name"]) + struct.pack("<iIII", m["value"], m["flags"], m["smin"], m["smax"])
    if version >= 3:
        out += struct.pack("<II", m["bmin"], m["bmax"])
    out += struct.pack("<III", m["cmin"], m["cmax"], m["speed"])
    if version >= 3:
        out += struct.pack("<I", m["bright"])
    out += struct.pack("<II", m["dir"], m["cmode"]) + struct.pack("<H", len(m["colors"]))
    return out + b"".join(struct.pack("<I", c) for c in m["colors"])


def encode_device(d: dict, version: int) -> bytes:
    out = struct.pack("<i", d["type"]) + s(d["name"])
    if version >= 1:
        out += s(d["vendor"])
    out += s(d["description"]) + s("1.0") + s(d["serial"]) + s(d["location"])
    out += struct.pack("<H", len(d["modes"])) + struct.pack("<i", 0)
    out += b"".join(encode_mode(m, version) for m in d["modes"])
    out += struct.pack("<H", 1) + s("Main") + struct.pack("<iIIIH", 1, len(d["leds"]), len(d["leds"]), len(d["leds"]), 0)
    if version >= 4:
        out += struct.pack("<H", 0)       # segments (protocol 4): the client must never ask for these
    out += struct.pack("<H", len(d["leds"])) + b"".join(s(n) + struct.pack("<I", 0) for n in d["leds"])
    out += struct.pack("<H", len(d["leds"])) + b"".join(struct.pack("<I", 0) for _ in d["leds"])
    return struct.pack("<I", len(out) + 4) + out


DEVICES = [
    dict(type=5, name="Corsair K95 RGB PLATINUM XT", vendor="Corsair", description="Corsair Peripheral Device",
         serial="K95XT-1", location="HID: /dev/hidraw3", leds=["Key: A", "Key: B", "Logo"],
         modes=[mode("Direct", 0, PER_LED, color_mode=1), mode("Static", 1, SPECIFIC, 1, 1, color_mode=2),
                mode("Breathing", 2, SPEED | SPECIFIC | BRIGHT, 1, 2, bmin=0, bmax=4, bright=4, color_mode=2),
                mode("Spectrum Cycle", 3, SPEED)]),
    dict(type=6, name="Razer Basilisk V3 X HyperSpeed", vendor="Razer", description="Razer Device", serial="",
         location="HID: /dev/hidraw7", leds=["Scroll Wheel"],
         modes=[mode("Direct", 0, PER_LED, color_mode=1), mode("Off", 1, 0), mode("Static", 2, PER_LED, color_mode=1)]),
    dict(type=1, name="Kingston Fury DDR4 RGB", vendor="Kingston", description="Kingston Fury DRAM Device", serial="",
         location="I2C: /dev/i2c-1, address 0x61", leds=["LED 1", "LED 2", "LED 3", "LED 4"],
         modes=[mode("Direct", 0, PER_LED, color_mode=1)]),
]


class FakeServer:
    """OpenRGB's SDK server, enough of it: protocol version, client name, controller count and data, and the three
    packets that change a device (recorded, decoded by the test)."""

    def __init__(self, version: int = 4, devices: list[dict] | None = None):
        self.version = version
        self.devices = DEVICES if devices is None else devices
        self.clients: list[socket.socket] = []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self.packets: list[tuple[int, int, bytes]] = []
        self.names: list[str] = []
        self.negotiated: list[int] = []
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self) -> None:
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            self.clients.append(conn)
            threading.Thread(target=self.client, args=(conn,), daemon=True).start()

    def finds(self, devices: list[dict]) -> None:
        """The search found something: the list is this now, and every client hears that it changed."""
        self.devices = devices
        for conn in list(self.clients):
            try:
                conn.sendall(struct.pack("<4sIII", b"ORGB", 0, 100, 0))
            except OSError:
                pass   # this one left

    def stop(self) -> None:
        self.sock.shutdown(socket.SHUT_RDWR)
        self.sock.close()
        self.hang_up()

    def hang_up(self) -> None:
        for conn in list(self.clients):
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    @staticmethod
    def recv(conn, n):
        buf = b""
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                raise ConnectionError
            buf += chunk
        return buf

    def client(self, conn) -> None:
        proto = 0
        try:
            while True:
                magic, dev, pid, size = struct.unpack("<4sIII", self.recv(conn, 16))
                payload = self.recv(conn, size) if size else b""
                assert magic == b"ORGB"
                if pid == 40:
                    proto = min(self.version, struct.unpack("<I", payload)[0])
                    self.negotiated.append(proto)
                    # A DEVICE_LIST_UPDATED in between, as a real server may send at any time.
                    conn.sendall(struct.pack("<4sIII", b"ORGB", 0, 100, 0))
                    conn.sendall(struct.pack("<4sIII", b"ORGB", 0, 40, 4) + struct.pack("<I", self.version))
                elif pid == 50:
                    self.names.append(payload.rstrip(b"\0").decode())
                elif pid == 0:
                    conn.sendall(struct.pack("<4sIII", b"ORGB", 0, 0, 4) + struct.pack("<I", len(self.devices)))
                elif pid == 1:
                    asked = struct.unpack("<I", payload)[0] if payload else 0
                    data = encode_device(self.devices[dev], asked)
                    conn.sendall(struct.pack("<4sIII", b"ORGB", dev, 1, len(data)) + data)
                else:
                    self.packets.append((dev, pid, payload))
        except (ConnectionError, OSError, struct.error):
            conn.close()

    def take(self) -> list[tuple[int, int, bytes]]:
        time.sleep(0.2)
        got, self.packets = self.packets, []
        return got


def decode_mode(payload: bytes) -> dict:
    """UPDATEMODE's payload, version 3, read the way OpenRGB's server reads it (SetModeDescription)."""
    size, index = struct.unpack_from("<Ii", payload, 0)
    pos = 8
    (n,) = struct.unpack_from("<H", payload, pos)
    name = payload[pos + 2:pos + 2 + n].rstrip(b"\0").decode()
    pos += 2 + n
    value, flags, smin, smax, bmin, bmax, cmin, cmax, speed, bright, direction, cmode = struct.unpack_from("<iIIIIIIIIIII", payload, pos)
    pos += 48
    (nc,) = struct.unpack_from("<H", payload, pos)
    colors = list(struct.unpack_from(f"<{nc}I", payload, pos + 2))
    assert size == len(payload) == pos + 2 + 4 * nc, (size, len(payload))
    return dict(index=index, name=name, flags=flags, bright=bright, cmode=cmode, colors=colors)


def decode_leds(payload: bytes) -> list[int]:
    size, n = struct.unpack_from("<IH", payload, 0)
    assert size == len(payload) == 6 + 4 * n
    return list(struct.unpack_from(f"<{n}I", payload, 6))


def by_device(packets) -> dict[int, list]:
    out: dict[int, list] = {}
    for dev, pid, payload in packets:
        item = ("mode", decode_mode(payload)) if pid == 1101 else ("leds", decode_leds(payload)) if pid == 1050 else \
            ("custom", None) if pid == 1100 else (pid, payload)
        out.setdefault(dev, []).append(item)
    return out


server = FakeServer()
os.environ["BUGOS_OPENRGB_PORT"] = str(server.port)
bi.VOORBEELD = False

# ============================================================================================ the SDK client ===
found = bl.devices()
check(found is not None and [d.name for d in found] == [d["name"] for d in DEVICES],
      f"client: the three devices ({[d.name for d in found] if found else found})")
check(server.negotiated[-1] == 3 and server.names[-1] == "BugOS Settings",
      f"client: protocol 3 with a protocol 4 server, and its name ({server.negotiated}, {server.names})")
kb, mouse, ram = found
check(kb.vendor == "Corsair" and kb.kind == "keyboard" and [m.name for m in kb.modes] ==
      ["Direct", "Static", "Breathing", "Spectrum Cycle"] and kb.modes[2].brightness_max == 4 and len(kb.leds) == 3,
      "client: vendor, type, modes (with their brightness range) and LEDs")
check(kb.key == "Corsair K95 RGB PLATINUM XT|K95XT-1" and mouse.key == "Razer Basilisk V3 X HyperSpeed|HID: /dev/hidraw7",
      "client: a device key from its serial, or from where it sits")
check(ram.kind == "memory" and len(ram.leds) == 4 and ram.zones[0].leds_count == 4, "client: memory with four LEDs")

# ============================================================================================== the effects ===
cfg = dict(bl.DEFAULTS, enabled=True, effect="static", color="#FF0000", brightness=50)
done, failed = bl.apply(cfg)
sent = by_device(server.take())
check((done, failed) == (3, 0), f"apply: three devices set ({done}, {failed})")
check(sent[0] == [("mode", dict(index=1, name="Static", flags=SPECIFIC, bright=0, cmode=2, colors=[0x000080]))],
      f"static, keyboard: its Static mode with the colour, dimmed to 50 % (no brightness of its own) ({sent[0]})")
check(sent[1][0][1]["name"] == "Static" and sent[1][0][1]["cmode"] == 1 and sent[1][1] == ("leds", [0x000080]),
      f"static, mouse: a per-LED Static mode, then every LED the colour ({sent[1]})")
check(sent[2][0][1]["name"] == "Direct" and sent[2][1] == ("leds", [0x000080] * 4),
      f"static, memory: no Static mode, so Direct with all four LEDs ({sent[2]})")

done, failed = bl.apply(dict(cfg, effect="breathing", color="#00FF00", brightness=50))
sent = by_device(server.take())
check(sent[0] == [("mode", dict(index=2, name="Breathing", flags=SPEED | SPECIFIC | BRIGHT, bright=2, cmode=2,
                                colors=[0x00FF00]))],
      f"breathing, keyboard: Breathing, brightness 2 of 0-4, the colour at full strength ({sent[0]})")
check(sent[1][0][1]["name"] == "Static" and "Razer Basilisk V3 X HyperSpeed: no mode for breathing; static colour instead"
      in (TMP / "lighting.log").read_text(), "breathing, mouse without Breathing: the static colour, and a journal line")

bl.apply(dict(cfg, effect="spectrum"))
sent = by_device(server.take())
check(sent[0] == [("mode", dict(index=3, name="Spectrum Cycle", flags=SPEED, bright=0, cmode=0, colors=[]))],
      f"spectrum, keyboard: Spectrum Cycle, no colour sent ({sent[0]})")

bl.apply(dict(cfg, effect="off"))
sent = by_device(server.take())
check(sent[1] == [("mode", dict(index=1, name="Off", flags=0, bright=0, cmode=0, colors=[]))]
      and sent[0][0][1]["name"] == "Direct" and sent[0][1] == ("leds", [0, 0, 0]),
      f"off: the mouse's Off mode; the keyboard (no Off) all LEDs black ({sent[1]}, {sent[0]})")

bl.apply(dict(cfg, devices={mouse.key: False}))
sent = by_device(server.take())
check(set(sent) == {0, 2}, f"a device turned off here is left alone ({sorted(sent)})")

(TMP / "config" / "kdeglobals").write_text("[General]\nAccentColor=0,128,255\n")
check(bl.accent_color() == "#0080FF", f"accent: kdeglobals AccentColor ({bl.accent_color()})")
bl.apply(dict(cfg, accent=True, brightness=100))
sent = by_device(server.take())
check(sent[0][0][1]["colors"] == [bl.pack_color(0, 128, 255)], "accent: the accent colour instead of the chosen one")
(TMP / "config" / "kdeglobals").unlink()
check(bl.accent_color() == bl.BUGOS_ACCENT, "accent: without a KDE accent colour, BugOS red")

check(bl.apply(dict(cfg, enabled=False)) == (0, 0) and not server.take(), "Lighting off: nothing is sent")

# ===================================================================================== bugos-lighting apply ===
bl.save(dict(cfg, effect="static", color="#FFFFFF", brightness=100))
check(bl.main(["apply"]) == 0 and bl.cached_count() == 3 and len(by_device(server.take())) == 3,
      "bugos-lighting apply: every device, and the count is cached for the page list")
check(json.loads(bl.config_path().read_text())["color"] == "#FFFFFF", "the choice is saved in ~/.config/bugos/lighting.json")

# B381: one value of another kind (a damaged file, or one edited by hand) is that setting's default; the rest stays.
saved, defaults = bl.config_path().read_text(), json.loads(json.dumps(bl.DEFAULTS))
kept = {"enabled": True, "effect": "breathing", "color": "#00FF00", "accent": True, "brightness": 40, "devices": {"one": False}}
wrong = []
for key in defaults:
    for value in (None, 16711680.5, 1e400, "", "x", ["static"], {"a": 1}, *([] if key == "brightness" else [7])):
        bl.config_path().write_text(json.dumps({**kept, key: value}))
        try:
            got = bl.load()
            bl.effective_color(got)
            bl.rgb(got["color"])
        except Exception as e:  # noqa: BLE001
            got = f"{type(e).__name__}: {e}"
        if got != {**kept, key: defaults[key]}:
            wrong.append((key, value, got if isinstance(got, str) else got[key]))
check(not wrong, f"lighting.json: a value of another kind is that setting's default ({wrong})")
bl.config_path().write_text('{"enabled": true}')
bl.load()["devices"]["one"] = False
check(bl.load()["devices"] == {} and bl.DEFAULTS == defaults, "lighting.json: what the page changes in one list of devices "
      "is only that list's")
bl.config_path().write_text(saved)


# ============================================================== a server that is still looking for its devices ===
def searching(*steps: tuple[float, int]) -> FakeServer:
    """A server that has just started: nothing in its list, and after each number of seconds it has found this many."""
    srv = FakeServer(devices=[])
    os.environ["BUGOS_OPENRGB_PORT"] = str(srv.port)

    def search() -> None:
        for seconds, n in steps:
            time.sleep(seconds)
            srv.finds(DEVICES[:n])

    threading.Thread(target=search, daemon=True).start()
    return srv


slow = searching((0.4, 1), (0.6, 2), (0.7, 3))
code = bl.main(["apply"])
check(code == 0 and sorted(by_device(slow.take())) == [0, 1, 2] and bl.cached_count() == 3,
      "apply, while the server is still looking (0, 1, 2 and then 3 devices): every device has the lighting")
slow.stop()
slow = searching((3.0, 3))
got = bl.devices(wait=20.0, settled=True)
check([d.name for d in got or []] == [d["name"] for d in DEVICES],
      f"devices, after a start in which nothing is found for three seconds: the whole list ({[d.name for d in got or []]})")
slow.stop()

# bugos-lighting.service: the lighting is set once the devices are there, and again when the list changes later.
slow = searching((0.3, 1))
ended: list[int] = []
used: list[float] = []


def watching() -> None:
    began = time.thread_time()
    ended.append(bl.main(["watch"]))
    used.append(time.thread_time() - began)


threading.Thread(target=watching, daemon=True).start()
time.sleep(3.2)
first = by_device(slow.take())
bl.save(dict(cfg, effect="static", color="#0000FF", brightness=100))
slow.finds(DEVICES)
time.sleep(2.6)
later = by_device(slow.take())
check(sorted(first) == [0] and first[0][0][1]["colors"] == [0xFFFFFF],
      f"watch: the lighting is set once the first device is found ({first})")
check(sorted(later) == [0, 1, 2] and later[0][0][1]["colors"] == [0xFF0000] and bl.cached_count() == 3,
      f"watch: a device that is found later has the lighting too, the one that is saved then ({sorted(later)})")
quiet = by_device(slow.take())
slow.hang_up()                # the connection breaks, the server goes on: connect again
time.sleep(2.8)
again = by_device(slow.take())
check(sorted(again) == [0, 1, 2] and not ended, f"watch: a broken connection is made again ({sorted(again)} {ended})")
slow.stop()
deadline = time.monotonic() + 8
while not used and time.monotonic() < deadline:
    time.sleep(0.05)
check(quiet == {} and ended == [0] and used and used[0] < 0.5,
      f"watch: nothing is sent again without a change, and it ends with the server ({quiet} {ended} {used})")
bl.save(dict(cfg, effect="static", color="#FFFFFF", brightness=100))

UNITS = ROOT / "system_files/usr/lib/systemd/user"
srv_unit = (UNITS / "bugos-openrgb.service").read_text()
own_unit = (UNITS / "bugos-lighting.service").read_text() if (UNITS / "bugos-lighting.service").exists() else ""
check("\nWants=bugos-lighting.service\n" in srv_unit and "ExecStartPost=" not in srv_unit
      and "\nExecStart=/usr/bin/bugos-lighting watch\n" in own_unit
      and "\nBindsTo=bugos-openrgb.service\n" in own_unit and "\nAfter=bugos-openrgb.service\n" in own_unit
      and "[Install]" not in own_unit,
      "units: the server brings bugos-lighting.service, which runs as long as the server does; a start does not wait")
if shutil.which("systemd-analyze") and own_unit:
    import subprocess
    v = subprocess.run(["systemd-analyze", "verify", "--user", "--man=no", str(UNITS / "bugos-openrgb.service"),
                        str(UNITS / "bugos-lighting.service")], capture_output=True, text=True)
    bad = [x for x in (v.stdout + v.stderr).splitlines() if "bugos-" in x and "is not executable" not in x]
    check(not bad, f"systemd-analyze verify: both units read cleanly ({bad})")

dead = socket.socket()
dead.bind(("127.0.0.1", 0))
os.environ["BUGOS_OPENRGB_PORT"] = str(dead.getsockname()[1])
dead.close()
check(bl.devices() is None and bl.apply(dict(cfg)) == (0, 1), "no server: no devices, and apply says it failed")
os.environ["BUGOS_OPENRGB_PORT"] = str(server.port)

# ================================================================================================= present ===
Path(os.environ["BUGOS_OPENRGB_RULES"]).write_text(
    'SUBSYSTEMS=="usb|hidraw", ATTRS{idVendor}=="1b1c", ATTRS{idProduct}=="1b89", TAG+="uaccess", TAG+="Corsair_K95"\n')
usb = TMP / "sys" / "bus" / "usb" / "devices" / "1-2"
usb.mkdir(parents=True)
(usb / "idVendor").write_text("1b1c\n")
(usb / "idProduct").write_text("1b89\n")
bindir = TMP / "bin"
bindir.mkdir()
(bindir / "openrgb").write_text("#!/bin/sh\n")
(bindir / "openrgb").chmod(0o755)
path = os.environ["PATH"]
os.environ["PATH"] = f"{bindir}:{path}"
bl.cache_path().unlink()
bl.save(dict(cfg, enabled=False))
check(bl.present(), "present: OpenRGB installed and the Corsair keyboard plugged in")
(usb / "idProduct").write_text("0001\n")
check(not bl.present() and not bl.present() and (TMP / "lighting.log").read_text().count("no RGB device found") == 1,
      "present: no RGB device by USB id and none seen before: hidden (logged once: Settings asks every second, B332)")
bl.remember_count(2)
check(bl.present(), "present: devices OpenRGB found before (memory, a graphics card) keep the page")
os.environ["PATH"] = str(TMP / "empty")
check(not bl.present() and "no openrgb" in (TMP / "lighting.log").read_text(), "present: without openrgb: hidden")
os.environ["PATH"] = path
bi.VOORBEELD = True

# ===================================================================== memory and motherboard buses (SMBus) ===
# OpenRGB's own 60-openrgb.rules gives the person at the computer every /dev/i2c-* and /dev/port (uaccess), also
# while Lighting is off: a program could write the memory modules' SPD chips. 61-bugos-smbus.rules takes that back:
# only a graphics card's buses (monitor brightness) stay; the others only while Lighting is on; /dev/port never.
RULES = ROOT / "system_files/usr/lib/udev/rules.d/61-bugos-smbus.rules"
OPENRGB_RULES = 'KERNEL=="i2c-[0-99]*", TAG+="uaccess"\nKERNEL=="port", TAG+="uaccess"\n'


def udev(rule_texts: list[str], dev: dict, flag_exists: bool) -> dict:
    """A small udev for these rules: ==, !=, KERNEL globs, ATTRS{class} over the parents, TEST, TAG+= and TAG-=,
    MODE=, GOTO and LABEL. Returns {'tags': set, 'mode': str|None}."""
    import fnmatch
    import re as _re
    out = {"tags": set(), "mode": None}
    for text in rule_texts:
        lines = [x.strip() for x in text.splitlines() if x.strip() and not x.strip().startswith("#")]
        goto = None
        for line in lines:
            pairs = _re.findall(r'([A-Z]+(?:\{[^}]*\})?)\s*(==|!=|\+=|-=|:=|=)\s*"([^"]*)"', line)
            if goto:
                if pairs and pairs[0][0] == "LABEL" and pairs[0][2] == goto:
                    goto = None
                continue
            ok = True
            for key, op, val in pairs:
                if op not in ("==", "!="):
                    continue
                if key == "SUBSYSTEM":
                    hit = dev["subsystem"] == val
                elif key == "KERNEL":
                    hit = fnmatch.fnmatch(dev["kernel"], val.replace("[0-99]", "[0-9]"))
                elif key == "ATTRS{class}":
                    hit = val in dev.get("parent_classes", [])
                elif key == "TEST":
                    hit = flag_exists and val == "/etc/bugos/lighting-smbus"
                elif key == "ACTION":
                    hit = True
                else:
                    raise ValueError(f"the test's udev does not know {key}")
                ok = ok and (hit if op == "==" else not hit)
            if not ok:
                continue
            for key, op, val in pairs:
                if key == "TAG" and op == "+=":
                    out["tags"].add(val)
                elif key == "TAG" and op == "-=":
                    out["tags"].discard(val)
                elif key == "MODE" and op in ("=", ":="):
                    out["mode"] = val
                elif key == "GOTO":
                    goto = val
    return out


check(RULES.exists() and "60-openrgb.rules" < RULES.name < "70-uaccess.rules",
      "udev: 61-bugos-smbus.rules runs after OpenRGB's rules and before uaccess is applied (73-seat-late)")
rules_text = RULES.read_text() if RULES.exists() else ""
ddc_text = (ROOT / "system_files/usr/lib/udev/rules.d/60-bugos-ddc.rules").read_text()
order = [ddc_text, OPENRGB_RULES, rules_text]
smbus = {"subsystem": "i2c-dev", "kernel": "i2c-0", "parent_classes": ["0x0c0500"]}
gpu = {"subsystem": "i2c-dev", "kernel": "i2c-5", "parent_classes": ["0x030000"]}
touchpad = {"subsystem": "i2c-dev", "kernel": "i2c-1", "parent_classes": []}
port_dev = {"subsystem": "mem", "kernel": "port"}
off = {name: udev(order, d, False) for name, d in (("smbus", smbus), ("gpu", gpu), ("touchpad", touchpad),
                                                  ("port", port_dev))}
check("uaccess" not in off["smbus"]["tags"] and off["smbus"]["mode"] == "0600"
      and "uaccess" not in off["touchpad"]["tags"],
      "udev, Lighting off: the SMBus (memory, motherboard) and other non-graphics I2C buses are root's only")
check("uaccess" in off["gpu"]["tags"], "udev: a graphics card's I2C bus stays with the person at the computer "
      "(monitor brightness over DDC/CI)")
check("uaccess" not in off["port"]["tags"], "udev: /dev/port (raw I/O ports) never goes to the person at the computer")
on = {name: udev(order, d, True) for name, d in (("smbus", smbus), ("gpu", gpu), ("port", port_dev))}
check("uaccess" in on["smbus"]["tags"] and "uaccess" in on["gpu"]["tags"] and "uaccess" not in on["port"]["tags"],
      "udev, Lighting on (/etc/bugos/lighting-smbus): the SMBus buses go to the person at the computer; /dev/port not")

# The root helper: a fake sysfs (an SMBus on the chipset, a graphics card's DisplayPort bus), fake /dev, fake udevadm.
HELPER = ROOT / "system_files/usr/libexec/bugos-lighting-root"
SYS = TMP / "helper-sys"
devices_dir = SYS / "devices" / "pci0000:00"
(devices_dir / "0000:00:1f.4" / "i2c-0").mkdir(parents=True)
(devices_dir / "0000:00:1f.4" / "class").write_text("0x0c0500\n")
(devices_dir / "0000:01:00.0" / "drm" / "card1" / "card1-DP-1" / "i2c-5").mkdir(parents=True)
(devices_dir / "0000:01:00.0" / "class").write_text("0x030000\n")
for name, target in (("i2c-0", devices_dir / "0000:00:1f.4" / "i2c-0"),
                     ("i2c-5", devices_dir / "0000:01:00.0" / "drm" / "card1" / "card1-DP-1" / "i2c-5")):
    (SYS / "class" / "i2c-dev" / name).mkdir(parents=True)
    (SYS / "class" / "i2c-dev" / name / "device").symlink_to(target)
DEV = TMP / "helper-dev"
DEV.mkdir()
for name in ("i2c-0", "i2c-5"):
    (DEV / name).write_text("")
FLAG = TMP / "helper-etc" / "bugos" / "lighting-smbus"
UDEV_LOG = TMP / "udevadm.log"
(TMP / "helper-bin").mkdir()
fake_udevadm = TMP / "helper-bin" / "udevadm"
fake_udevadm.write_text(f"#!/bin/sh\necho \"$*\" >>'{UDEV_LOG}'\n")
fake_udevadm.chmod(0o755)
henv = dict(os.environ, BUGOS_SYS=str(SYS), BUGOS_DEV=str(DEV), BUGOS_SMBUS_FLAG=str(FLAG),
            BUGOS_UDEVADM=str(fake_udevadm), BUGOS_LIGHTING_LOG=str(TMP / "helper.log"), PKEXEC_UID="1000")


def helper(*args: str) -> int:
    import subprocess as sp
    return sp.run([sys.executable, str(HELPER), *args], env=henv, capture_output=True, text=True).returncode


check(HELPER.exists() and helper("smbus-on") == 0 and FLAG.exists()
      and "trigger --action=change --subsystem-match=i2c-dev" in UDEV_LOG.read_text()
      and "settle" in UDEV_LOG.read_text(), "helper smbus-on: marks Lighting on for udev and re-applies the I2C rules")
UDEV_LOG.write_text("")
check(helper("smbus-off") == 0 and not FLAG.exists()
      and "trigger --action=change --subsystem-match=i2c-dev" in UDEV_LOG.read_text(),
      "helper smbus-off: the mark goes and the rules are applied again")
helper_log = (TMP / "helper.log").read_text() if (TMP / "helper.log").exists() else ""
check("access removed from i2c-0" in helper_log and "i2c-5" not in helper_log.split("access removed", 1)[-1],
      "helper smbus-off: every ACL on the SMBus bus is removed, the graphics card's bus is left alone")
check(helper("smbus-on", "extra") == 2 and helper("anything") == 2 and helper() == 2,
      "helper: anything else is refused (exit 2)")
policy = (ROOT / "system_files/usr/share/polkit-1/actions/org.bugos.lighting.policy")
ptext = policy.read_text() if policy.exists() else ""
import xml.etree.ElementTree as ET  # noqa: E402
acts = {a.get("id"): a for a in ET.fromstring(ptext).iter("action")} if ptext else {}


def default(action: str, key: str) -> str:
    a = acts.get(action)
    return a.find(f"defaults/{key}").text if a is not None else ""


check(default("org.bugos.lighting.smbus-on", "allow_active") == "auth_admin_keep"
      and default("org.bugos.lighting.smbus-on", "allow_any") == "auth_admin"
      and default("org.bugos.lighting.smbus-off", "allow_active") == "yes"
      and all(a.find("annotate[@key='org.freedesktop.policykit.exec.path']").text
              == "/usr/libexec/bugos-lighting-root" for a in acts.values()),
      "polkit: giving the SMBus asks for an administrator's password; taking it back does not")

# Lighting on and off: the SMBus step around the service (fake pkexec and systemctl).
CALLS = TMP / "calls.log"
for name, code in (("pkexec", "${FAKE_PKEXEC_EXIT:-0}"), ("systemctl", "0")):
    f = bindir / name
    f.write_text(f'#!/bin/sh\necho "{name} $*" >>"{CALLS}"\nexit {code}\n')
    f.chmod(0o755)
os.environ.update(PATH=f"{bindir}:{path}", BUGOS_SMBUS_FLAG=str(TMP / "flag-absent"))
bi.VOORBEELD = False
CALLS.write_text("")
check(bl.set_service(True) and CALLS.read_text().splitlines()
      == ["pkexec /usr/libexec/bugos-lighting-root smbus-on", "systemctl --user enable --now bugos-openrgb.service"],
      "Lighting on: first the SMBus (administrator password), then the OpenRGB service")
CALLS.write_text("")
os.environ["FAKE_PKEXEC_EXIT"] = "126"
check(bl.set_service(True) and "systemctl --user enable --now bugos-openrgb.service" in CALLS.read_text()
      and "memory and motherboard lighting needs the administrator password" in (TMP / "lighting.log").read_text(),
      "Lighting on, password cancelled: USB devices still light; the journal says memory and motherboard need it")
os.environ.pop("FAKE_PKEXEC_EXIT")
(TMP / "flag-present").write_text("")
os.environ["BUGOS_SMBUS_FLAG"] = str(TMP / "flag-present")
CALLS.write_text("")
check(bl.set_service(True) and "pkexec" not in CALLS.read_text(), "Lighting on with the SMBus already given: no password")
CALLS.write_text("")
check(bl.set_service(False) and CALLS.read_text().splitlines()
      == ["systemctl --user disable --now bugos-openrgb.service", "pkexec /usr/libexec/bugos-lighting-root smbus-off"],
      "Lighting off: the service stops, then the SMBus goes back to root")
bi.VOORBEELD = True
os.environ["PATH"] = path

# ================================================================================================== the page ===
loader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files/usr/bin/bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
loader.exec_module(mod)
from PySide6.QtCore import QThreadPool  # noqa: E402

from bugos_settings_onderdelen import BETA_PAGES  # noqa: E402
from bugos_ui import Rij  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])


def settle(rounds: int = 8) -> None:
    for _ in range(rounds):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


bi._VB["lighting"] = {"enabled": True, "effect": "static", "color": "#FF0000", "brightness": 80, "devices": {}}
win = mod.Instellingen("start")
win.resize(1000, 760)
win.show()
settle()
check(mod.GROEP_VAN["lighting"].sleutel == "apparaten" and "lighting" in BETA_PAGES,
      "Settings: Lighting is a Beta page under Devices")
win.ga_naar("lighting")
settle()
page = win.paginas["lighting"]
rows = [r for r in page.devices_card.findChildren(Rij) if r.objectName() == "lighting_device"]
check([r.titel.text() for r in rows] == ["Corsair K95 RGB PLATINUM XT", "Razer Basilisk V3 X HyperSpeed"]
      and page.devices_card.isVisibleTo(page), "page: the devices, keyboard first, each with its own switch")
check(page.color_row.uitleg.text() == "#FF0000" and page.brightness.balk.value() == 80,
      "page: the saved colour and brightness")
bi._VB["lighting_applied"] = []
page.effect.knoppen["breathing"].click()
settle()
check(bi._VB["lighting"]["effect"] == "breathing" and bi._VB["lighting_applied"][-1]["effect"] == "breathing",
      "page: a new effect is saved and set on the devices")
rows[1].rechts.click()
settle()
check(bi._VB["lighting"]["devices"] == {bl.SAMPLE_DEVICES[1].key: False}, "page: a device switched off is remembered")
page.set_color("#00ff80")
settle()
check(bi._VB["lighting"]["color"] == "#00FF80" and page.color_row.uitleg.text() == "#00FF80",
      "page: a chosen colour is saved (and replaces the accent colour)")

notes = page.deps
page.master.click()
settle()
check(not bi._VB["lighting"]["enabled"] and notes.lines["lighting-off"].isVisibleTo(page)
      and not page.effect_row.titel.isEnabled() and not page.color_row.titel.isEnabled()
      and not page.devices_card.isVisibleTo(page),
      "page: Lighting off: the rest is disabled with a line, the device list goes")
page.master.click()
settle()
page.accent.click()
settle()
check(notes.lines["lighting-colour-accent"].isVisibleTo(page) and not page.color_row.titel.isEnabled()
      and page.accent_row.titel.isEnabled(), "page: Match my accent colour on: the colour row is disabled, with a line")
page.effect.knoppen["spectrum"].click()
settle()
check(notes.lines["lighting-colour-effect"].isVisibleTo(page) and not page.accent_row.titel.isEnabled(),
      "page: Spectrum: no colour, so the colour and the accent colour are disabled")

# The real page while the server is still looking: the list completes itself, also right after Lighting is turned on.
def names() -> list[str]:
    return [r.titel.text() for r in page.devices_card.findChildren(Rij) if r.objectName() == "lighting_device"]


bi.VOORBEELD = False
bl.save(dict(cfg, effect="static", color="#FFFFFF", brightness=100))
slow = searching((0.5, 1), (0.7, 3))
page.ververs()
settle()
deadline = time.monotonic() + 8
while len(names()) < 3 and time.monotonic() < deadline:
    settle(1)
check(len(names()) == 3 and page.devices_card.isVisibleTo(page),
      f"page, opened while the server is still looking: every device is in the list in the end ({names()})")
slow.stop()

# B366: a click on the switch while the administrator password is still asked. Whatever comes last is how it ends.
ANSWER, SERVER = TMP / "password-answered", TMP / "server-on"
FLAG = TMP / "page-smbus"
os.environ.update(PATH=f"{bindir}:{path}", BUGOS_SMBUS_FLAG=str(FLAG))


def fake(name: str, body: str) -> None:
    (bindir / name).write_text(f'#!/bin/sh\necho "{name} $*" >>"{CALLS}"\n{body}\n')
    (bindir / name).chmod(0o755)


fake("pkexec", f'''[ "$2" = smbus-off ] && {{ rm -f "{FLAG}"; exit 0; }}
n=0; while [ ! -e "{ANSWER}" ] && [ $n -lt 200 ]; do sleep 0.05; n=$((n + 1)); done
[ "$(cat "{ANSWER}")" = given ] && touch "{FLAG}" || exit 126''')
fake("systemctl", f'''case "$*" in *"enable --now bugos-openrgb.service") touch "{SERVER}";;
*"disable --now bugos-openrgb.service") rm -f "{SERVER}";; esac''')
real_devices, bl.devices = bl.devices, lambda **_how: []


def until(condition, seconds: float = 5) -> bool:
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    return bool(condition())


def clicks(more: int, answer: str) -> dict:
    """Lighting is off. Turn it on, click so many times more while the password is asked, then answer that."""
    bl.save(dict(cfg, enabled=False))
    for f in (ANSWER, SERVER, FLAG):
        f.unlink(missing_ok=True)
    CALLS.write_text("")
    page.ververs()
    settle()
    page.master.click()
    asked = until(lambda: "smbus-on" in CALLS.read_text())
    for _ in range(more):
        page.master.click()
        app.processEvents()
    ANSWER.write_text(answer)
    settle()
    return {"asked": asked, "switch": page.master.isChecked(), "saved": bl.load()["enabled"], "server": SERVER.exists(),
            "buses": FLAG.exists(), "started": CALLS.read_text().count(" enable --now")}


off = {"asked": True, "switch": False, "saved": False, "server": False, "buses": False, "started": 0}
seen = {answer: clicks(1, answer) for answer in ("given", "cancelled")}
check(seen == {"given": off, "cancelled": off},
      f"page: Lighting turned off while the password is asked: nothing starts, and the buses are root's ({seen})")
seen = clicks(2, "given")
check(seen["switch"] and seen["saved"] and seen["server"] and seen["buses"],
      f"page: off and on again while the password is asked: Lighting is on ({seen})")

# B367: a choice that cannot be saved, and Lighting that cannot be turned off, each with a message that says just that.
def said() -> str:
    text = page.melding.tekst.text() if page.melding.isVisibleTo(page) else ""
    page.melding.hide()
    return text


def shows(on: bool) -> None:
    """The page as it opens, with Lighting on or off and its server the same."""
    bl.save(dict(cfg, enabled=on, effect="static"))
    SERVER.touch() if on else SERVER.unlink(missing_ok=True)
    CALLS.write_text("")
    page.ververs()
    settle()
    said()


bl.devices = lambda **_how: bl.SAMPLE_DEVICES[:1]
applied: list[dict] = []
real_apply, bl.apply = bl.apply, lambda c=None: (applied.append(c), (1, 0))[1]
shows(True)
no_room = bl.config_path().with_suffix(".tmp")
no_room.mkdir()   # writing fails, as on a full disk
page.effect.knoppen["breathing"].click()
settle()
seen = (said(), *(k for k, b in page.effect.knoppen.items() if b.isChecked()), bl.load()["effect"], applied)
check(seen == ("Couldn't save the setting.", "static", "static", []),
      f"page: an effect that cannot be saved: it says so, and shows and sets what is saved ({seen})")
def device_switch():
    return next(r for r in page.devices_card.findChildren(Rij) if r.objectName() == "lighting_device").rechts


device_switch().click()
settle()
seen = (said(), device_switch().isChecked(), bl.load()["devices"], applied)
check(seen == ("Couldn't save the setting.", True, {}, []), f"page: the same for the switch of a device ({seen})")
page.master.click()
settle()
seen = (said(), page.master.isChecked(), SERVER.exists(), CALLS.read_text())
check(seen == ("Couldn't save the setting.", True, True, ""),
      f"page: Lighting off that cannot be saved: it says so, and Lighting is still on ({seen})")
no_room.rmdir()
fake("systemctl", "exit 1")
page.master.click()
settle()
seen = (said(), page.master.isChecked(), bl.load()["enabled"])
check(seen == ("Couldn't turn off Lighting.", True, True),
      f"page: the server cannot be stopped: the message is about turning Lighting off, and it is still on ({seen})")

# B386: when Lighting cannot be turned on, all of it goes back, not only the switch: systemd would start a server that
# crashes again and again, now and at every sign-in, and the buses would stay open to every program.
ANSWER.write_text("given")
seen = {}
for what, code, found in (("systemd cannot start the server", 1, []), ("the server does not answer", 0, None)):
    fake("systemctl", f'''case "$*" in *"enable --now bugos-openrgb.service") touch "{SERVER}"; exit {code};;
*"disable --now bugos-openrgb.service") rm -f "{SERVER}";; esac''')
    bl.devices = lambda found=found, **_how: found
    shows(False)
    page.master.click()
    settle()
    seen[what] = (said(), page.master.isChecked(), bl.load()["enabled"], SERVER.exists(), FLAG.exists(),
                  "smbus-on" in CALLS.read_text())
check(set(seen.values()) == {("Couldn't turn on Lighting.", False, False, False, False, True)},
      f"page: Lighting cannot be turned on: it is off again completely, with its server and the buses ({seen})")
bl.apply = real_apply
bl.devices = real_devices
os.environ["PATH"] = path
bi.VOORBEELD = True

win.close()
shutil.rmtree(TMP, ignore_errors=True)
print(f"{failures} failure(s)." if failures else "All lighting checks passed.")
sys.exit(1 if failures else 0)
