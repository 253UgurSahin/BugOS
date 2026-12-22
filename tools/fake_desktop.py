#!/usr/bin/env python3
"""The desktop around Settings, for tools/test_settings_follow.py: the programs that Settings and the quick menu start
(nmcli, wpctl, kwriteconfig6, ...) and the services on D-Bus behind them (PowerDevil's brightness, UPower, the power modes,
NetworkManager, KDE's screen reader), over one state file. A change does what the real one does, and nothing more: KDE puts
a new settings file in place, KWin writes its screens in kwinoutputconfig.json, and each service sends its own signal. A
page that listens to anything else hears nothing.

    fake_desktop.install(folder, bin)        the state and the log of calls in folder, the programs in bin
    fake_desktop.change(brightness=80)       a key, the charger, another program: straight in the state
    python3 tools/fake_desktop.py            the services, on the two buses of the environment, until those stop
    FAKE_DESKTOP                             the folder
"""

from __future__ import annotations

import fcntl
import json
import os
import pickle
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fake_kconfig

START = {"wifi": True, "hotspot": False, "vpn": False, "bluetooth": True, "volume": 40, "muted": False, "mic_muted": False,
         "sink": 50, "brightness": 4000, "second_screen": 0, "power_mode": "balanced", "layout": 0, "charger": False,
         "minutes_left": 180}
SINKS = {50: ("alsa_output.speakers", "Speakers"), 51: ("alsa_output.headphones", "Headphones")}
SOURCE = "alsa_input.microphone"
LAYOUTS = [("us", "", "English (US)"), ("nl", "", "Dutch")]
CABLE, VPN, HOTSPOT = "00000000-aaaa", "00000000-bbbb", "00000000-cccc"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
SYS = Path(os.environ.get("BUGOS_SYS", "/sys"))
KEEP_AWAKE = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "systemd" / "transient" / "bugos-keep-awake.service"
ORCA = CONFIG / "systemd" / "user" / "graphical-session.target.wants" / "orca.service"


def folder() -> Path:
    return Path(os.environ["FAKE_DESKTOP"])


def read() -> dict:
    return json.loads((folder() / "state.json").read_text())


@contextmanager
def changing():
    """The state, to change: one program at a time."""
    with open(folder() / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = read()
        yield state
        new = folder() / "state.new"
        new.write_text(json.dumps(state))
        os.replace(new, folder() / "state.json")


def change(**values) -> None:
    with changing() as state:
        state.update(values)


def install(where: Path, programs: Path, screens) -> None:
    """screens: a fake_kscreen.Screens."""
    os.environ["FAKE_DESKTOP"] = str(where)
    (where / "state.json").write_text(json.dumps(START))
    (where / "screens").write_bytes(pickle.dumps(screens))
    for name in PROGRAMS:
        (programs / name).write_text(f"#!/bin/sh\nexec '{sys.executable}' -SE '{__file__}' '{name}' \"$@\"\n")
        (programs / name).chmod(0o755)


# --------------------------------------------------------------------------------------------------- programs ---

def value_of(args: list[str], option: str) -> str:
    return args[args.index(option) + 1] if option in args else ""


def nmcli(args: list[str]) -> str:
    state = read()
    if args[:2] == ["radio", "wifi"]:
        rfkill(["block" if args[2] == "off" else "unblock", "wlan"])
        return ""
    if args[:3] == ["device", "wifi", "hotspot"]:
        change(hotspot=True)
        return ""
    if args[:2] in (["connection", "up"], ["connection", "down"]):
        change(**{"vpn" if args[2] == VPN else "hotspot": args[1] == "up"})
        return ""
    fields = (value_of(args, "-f") or value_of(args, "-g")).split(",")
    words = [a for a in args if a not in ("-t", "-s", "-f", "-g", ",".join(fields))]
    if words == ["radio"]:
        rows = [{"WIFI-HW": "enabled", "WIFI": "enabled" if state["wifi"] else "disabled"}]
    elif words == ["device"]:
        rows = [{"DEVICE": "enp3s0", "TYPE": "ethernet", "STATE": "connected"},
                {"DEVICE": "wlp2s0", "TYPE": "wifi", "STATE": "unavailable" if not state["wifi"] else "connected" if state["hotspot"]
                 else "disconnected"}]
    elif words[:3] == ["device", "wifi", "list"]:
        rows = [{"IN-USE": " ", "SSID": "Neighbours", "SIGNAL": "40", "SECURITY": "WPA2"}] if state["wifi"] else []
    elif words[:2] == ["connection", "show"]:
        rows = [{"NAME": "Cable", "UUID": CABLE, "TYPE": "802-3-ethernet", "ACTIVE": "yes", "DEVICE": "enp3s0"},
                {"NAME": "Work", "UUID": VPN, "TYPE": "vpn", "ACTIVE": "yes" if state["vpn"] else "no", "DEVICE": "enp3s0"},
                {"NAME": "Hotspot", "UUID": HOTSPOT, "TYPE": "802-11-wireless", "ACTIVE": "yes" if state["hotspot"] else "no",
                 "DEVICE": "wlp2s0"}]
        if words[2:] == ["--active"]:
            rows = [r for r in rows if r["ACTIVE"] == "yes"]
        elif len(words) > 2:   # one connection: a line for each field
            of = {"802-11-wireless.mode": "ap", "802-11-wireless.ssid": "Hotspot"} if words[-1] == HOTSPOT else {}
            return "".join((f"{f}:" if "-f" in args else "") + of.get(f, "") + "\n" for f in fields)
    else:
        return ""
    return "".join(":".join(r[f] for f in fields) + "\n" for r in rows)


def rfkill(args: list[str]) -> str:
    """The switches of the kernel; NetworkManager and BlueZ follow them."""
    off, found = args[0] == "block", {}
    for switch in (SYS / "class" / "rfkill").iterdir():
        kind = (switch / "type").read_text().strip()
        if args[1] in ("all", kind):
            (switch / "soft").write_text("1\n" if off else "0\n")
            found["wifi" if kind == "wlan" else kind] = not off
    change(**found, **({"hotspot": False} if off and "wifi" in found else {}))
    return ""


def busctl(args: list[str]) -> str:
    """BlueZ, how long the battery lasts and whether the firewall runs; anything else is asked on the bus itself."""
    words = [a for a in args if not a.startswith("--")]
    if words[:2] == ["call", "org.bluez"]:
        adapter = {"org.bluez.Adapter1": {"Powered": {"type": "b", "data": read()["bluetooth"]}}}
        return json.dumps({"type": "a{oa{sa{sv}}}", "data": [{"/org/bluez/hci0": adapter}]})
    if words[:2] == ["set-property", "org.bluez"]:
        change(bluetooth=words[-1] == "true")
        return ""
    if words[-1] == "TimeToFull":
        return f"x {read()['minutes_left'] * 60}\nx 0\n"
    if words[-1] == "org.fedoraproject.FirewallD1":
        return "b true\n"
    return subprocess.run(["/usr/bin/busctl", *args], stdout=subprocess.PIPE, text=True).stdout


def wpctl(args: list[str]) -> str:
    state, mic = read(), args[1] == "@DEFAULT_AUDIO_SOURCE@"
    if args[0] == "get-volume":
        muted = state["mic_muted" if mic else "muted"]
        return f"Volume: {0.8 if mic else state['volume'] / 100:.2f}{' [MUTED]' if muted else ''}\n"
    if args[0] == "set-default":
        change(sink=int(args[1]))
    elif args[0] == "set-mute":
        change(**{"mic_muted" if mic else "muted": args[2] == "1"})
    elif args[0] == "set-volume":
        change(volume=round(float(args[2]) * 100))
    return ""


def pactl(args: list[str]) -> str:
    state = read()
    if args[0] == "get-default-sink":
        return SINKS[state["sink"]][0] + "\n"
    if args[0] == "get-default-source":
        return SOURCE + "\n"
    if args[0] == "set-sink-volume":
        change(volume=int(args[2].rstrip("%")))
        return ""
    if args[-1] == "sinks":
        return json.dumps([{"name": name, "description": title, "mute": state["muted"],
                            "volume": {"front-left": {"value_percent": f"{state['volume']}%"}}} for name, title in SINKS.values()])
    if args[-1] == "sources":
        return json.dumps([{"name": SOURCE, "description": "Microphone", "mute": state["mic_muted"],
                            "volume": {"mono": {"value_percent": "80%"}}}])
    return "[]"


def pw_dump(_args: list[str]) -> str:
    nodes = [{"id": i, "type": "PipeWire:Interface:Node", "info": {"props": {
        "media.class": "Audio/Sink", "node.name": name, "node.description": title}}} for i, (name, title) in SINKS.items()]
    default = {"subject": 0, "key": "default.audio.sink", "value": {"name": SINKS[read()["sink"]][0]}}
    return json.dumps([*nodes, {"id": 30, "type": "PipeWire:Interface:Metadata", "props": {"metadata.name": "default"},
                                "metadata": [default]}])


def kreadconfig6(args: list[str]) -> str:
    group, inside = "".join(f"[{args[i + 1]}]" for i, a in enumerate(args) if a == "--group"), False
    try:
        lines = (CONFIG / value_of(args, "--file")).read_text().splitlines()
    except OSError:
        lines = []
    for line in lines:
        if line.startswith("["):
            inside = line == group
        elif inside and line.startswith(value_of(args, "--key") + "="):
            return line.partition("=")[2] + "\n"
    return value_of(args, "--default") + "\n"


def kwriteconfig6(args: list[str]) -> str:
    fake_kconfig.save(args)
    return ""


def write_screens(state: dict) -> None:
    """KWin writes its screens in its own file after every change, and also after every step of the brightness. In place, not a
    new file."""
    screens = pickle.loads((folder() / "screens").read_bytes())
    data = [{"connectorName": name, "brightness": state["brightness"] / 10000, **o} for name, o in sorted(screens.outputs.items())]
    data.append({"connectorName": "DP-9", "autoRotation": state["second_screen"]})
    (CONFIG / "kwinoutputconfig.json").write_text(json.dumps([{"name": "outputs", "data": data}]))


def kscreen_doctor(args: list[str]) -> str:
    screens = pickle.loads((folder() / "screens").read_bytes())
    if args == ["-j"]:
        return screens.json()
    if args == ["-o"]:
        return screens.text()
    said = screens.apply(args)
    (folder() / "screens").write_bytes(pickle.dumps(screens))
    write_screens(read())
    return said


def systemctl(args: list[str]) -> str:
    if args[-1] == KEEP_AWAKE.name and "stop" in args:
        KEEP_AWAKE.unlink(missing_ok=True)
    return ("active" if KEEP_AWAKE.exists() and args[-1] == KEEP_AWAKE.name else "inactive") + "\n"


def systemd_run(args: list[str]) -> str:
    if f"--unit={KEEP_AWAKE.stem}" in args:
        KEEP_AWAKE.parent.mkdir(parents=True, exist_ok=True)
        KEEP_AWAKE.write_text("")
    return ""


def game_mode(args: list[str]) -> str:
    """Its marker, and what it switches as well: Do not disturb and the power mode."""
    marker = CONFIG / "bugos" / "spelmodus-aan"
    if args in (["aan"], ["uit"]):
        on = args == ["aan"]
        marker.touch() if on else marker.unlink(missing_ok=True)
        fake_kconfig.save(["--file", "plasmanotifyrc", "--group", "DoNotDisturb", "--key", "Until",
                           "2999,12,31,0,0,0" if on else "--delete"])
        change(power_mode="performance" if on else "balanced")
    return {("status",): "aan\n" if marker.exists() else "uit\n", ("overlay", "status"): "fps\n",
            ("overlay", "position", "status"): "top-left\n"}.get(tuple(args), "")


def theme(args: list[str]) -> str:
    """'contrast toggle' is the keyboard shortcut."""
    contrast, scheme = CONFIG / "bugos" / "contrast", {"donker": "BugOSDark", "licht": "BugOSLight"}.get(args[0])
    if args == ["contrast", "toggle"]:
        scheme = "BugOSLight" if contrast.exists() else "BugOSContrastAquatic"
        contrast.unlink() if contrast.exists() else contrast.write_text("aquatic\n")
    if scheme:
        fake_kconfig.save(["--file", "kdeglobals", "--group", "General", "--key", "ColorScheme", scheme])
    return ""


def firewall_cmd(args: list[str]) -> str:
    zone = "FedoraWorkstation"
    return {"--get-default-zone": f"{zone}\n", "--get-active-zones": f"{zone} (default)\n  interfaces: enp3s0\n",
            f"--info-zone={zone}": f"{zone} (default, active)\n  target: default\n  services: ssh\n  ports: \n"}.get(args[0], "")


def nothing(_args: list[str]) -> str:
    return ""


PROGRAMS = {"nmcli": nmcli, "rfkill": rfkill, "busctl": busctl, "wpctl": wpctl, "pactl": pactl, "pw-dump": pw_dump,
            "kreadconfig6": kreadconfig6, "kwriteconfig6": kwriteconfig6, "kscreen-doctor": kscreen_doctor, "systemctl": systemctl,
            "systemd-run": systemd_run, "bugos-game-mode": game_mode, "bugos-theme": theme, "firewall-cmd": firewall_cmd,
            "ip": lambda _args: '[{"dst": "default", "dev": "enp3s0", "metric": 100}]',
            **dict.fromkeys(("pw-metadata", "kde-inhibit", "orca", "ss", "bugos-knip", "systemd-cat", "logger"), nothing)}


def main(name: str, args: list[str]) -> None:
    with open(folder() / "calls", "a") as log:
        log.write(" ".join([name, *args]) + "\n")
    sys.stdout.write(PROGRAMS[name](args))


# --------------------------------------------------------------------------------------------------- services ---

def services() -> None:
    from PySide6.QtCore import QCoreApplication, QFileSystemWatcher
    from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusVariant, QDBusVirtualObject
    app = QCoreApplication(sys.argv)
    session, system = QDBusConnection.sessionBus(), QDBusConnection.systemBus()
    brightness, properties = "org.kde.ScreenBrightness", "org.freedesktop.DBus.Properties"

    def send(bus, path: str, interface: str, name: str, *values) -> None:
        signal = QDBusMessage.createSignal(path, interface, name)
        signal.setArguments(list(values))
        bus.send(signal)

    def changed(path: str, interface: str, values: dict) -> None:
        send(system, path, properties, "PropertiesChanged", interface, values, [])

    def tell(before: dict, now: dict) -> None:
        new = {key for key in now if now[key] != before.get(key)}
        if new & {"brightness", "second_screen"}:
            write_screens(now)
            send(session, "/org/kde/ScreenBrightness", brightness, "BrightnessChanged",
                 "display0" if "brightness" in new else "display1", now["brightness"], "", "")
        if "power_mode" in new:
            changed("/net/hadess/PowerProfiles", "net.hadess.PowerProfiles", {"ActiveProfile": now["power_mode"]})
        if "charger" in new:
            changed("/org/freedesktop/UPower", "org.freedesktop.UPower", {"OnBattery": not now["charger"]})
        if "minutes_left" in new:
            changed("/org/freedesktop/UPower/devices/DisplayDevice", "org.freedesktop.UPower.Device",
                    {"TimeToEmpty": now["minutes_left"] * 60})
        if new & {"wifi", "hotspot", "vpn"}:   # the connection is in the list first, and has its addresses a moment later
            changed("/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager", {"State": 70})
            send(system, "/org/freedesktop/NetworkManager/ActiveConnection/7",
                 "org.freedesktop.NetworkManager.Connection.Active", "StateChanged", 2, 0)

    class Service(QDBusVirtualObject):
        def introspect(self, _path: str) -> str:
            return ""

        def handleMessage(self, msg, conn) -> bool:  # noqa: N802
            what, args, state = msg.member(), msg.arguments(), read()
            answer: list = []
            if what == "Get" and args[1] == "DisplaysDBusNames":
                answer = [QDBusVariant(["display0"])]
            elif what == "GetAll" and args[0] == brightness + ".Display":
                answer = [{"Label": "Built-in", "IsInternal": True, "Brightness": state["brightness"], "MaxBrightness": 10000}]
            elif what == "SetBrightness":
                change(brightness=args[0])
            elif what == "Get" and args[1] == "ActiveProfile":
                answer = [QDBusVariant(state["power_mode"])]
            elif what == "Set" and args[1] == "ActiveProfile":
                change(power_mode=args[2].variant() if hasattr(args[2], "variant") else args[2])
            elif what == "enabled":
                answer = [ORCA.is_symlink()]
            elif what == "setEnabled":   # as 'systemctl --user enable' and 'disable' of Orca's service
                ORCA.unlink(missing_ok=True)
                if args[0]:
                    ORCA.parent.mkdir(parents=True, exist_ok=True)
                    ORCA.symlink_to("/usr/lib/systemd/user/orca.service")
            elif what == "setLayout":
                change(layout=int(args[0]))
            elif what != "reconfigure":
                conn.send(msg.createErrorReply("org.freedesktop.DBus.Error.UnknownMethod", what))
                return True
            reply = msg.createReply()
            reply.setArguments(answer)
            conn.send(reply)
            return True

    service, known = Service(), [read()]
    for bus, names in ((session, (brightness, "org.kde.kded6", "org.kde.keyboard", "org.kde.KWin")),
                       (system, ("org.freedesktop.UPower", "net.hadess.PowerProfiles", "org.freedesktop.NetworkManager"))):
        bus.registerVirtualObject("/", service, QDBusConnection.VirtualObjectRegisterOption.SubPath)
        for name in names:
            if not bus.registerService(name):
                sys.exit(f"fake_desktop: {name}: {bus.lastError().message()}")

    def look(_path: str = "") -> None:
        if not (folder() / "state.json").exists():   # the test is done
            return app.quit()
        now = read()
        before, known[0] = known[0], now
        tell(before, now)

    watcher = QFileSystemWatcher([str(folder())])
    watcher.directoryChanged.connect(look)
    print("ready", flush=True)
    app.exec()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else services()
