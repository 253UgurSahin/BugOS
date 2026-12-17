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

    def __init__(self, version: int = 4):
        self.version = version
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
            threading.Thread(target=self.client, args=(conn,), daemon=True).start()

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
                    conn.sendall(struct.pack("<4sIII", b"ORGB", 0, 0, 4) + struct.pack("<I", len(DEVICES)))
                elif pid == 1:
                    asked = struct.unpack("<I", payload)[0] if payload else 0
                    data = encode_device(DEVICES[dev], asked)
                    conn.sendall(struct.pack("<4sIII", b"ORGB", dev, 1, len(data)) + data)
                else:
                    self.packets.append((dev, pid, payload))
        except (ConnectionError, OSError, struct.error):
            conn.close()

    def take(self) -> list[tuple[int, int, bytes]]:
        import time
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
check(not bl.present(), "present: no RGB device by USB id and none seen before: hidden (logged)")
bl.remember_count(2)
check(bl.present(), "present: devices OpenRGB found before (memory, a graphics card) keep the page")
os.environ["PATH"] = str(TMP / "empty")
check(not bl.present() and "no openrgb" in (TMP / "lighting.log").read_text(), "present: without openrgb: hidden")
os.environ["PATH"] = path
bi.VOORBEELD = True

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

win.close()
shutil.rmtree(TMP, ignore_errors=True)
print(f"{failures} failure(s)." if failures else "All lighting checks passed.")
sys.exit(1 if failures else 0)
