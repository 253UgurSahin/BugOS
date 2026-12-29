#!/usr/bin/env python3
"""A page of Settings that is open follows what changes outside it (B600): everything the quick menu can change, by its own
command (bugos-start-data --zet), the keys for sound and brightness, BugOS's own shortcuts, and the charger. It reads again only
when something changed and while you look at it, and never undoes what you are changing on the page.

The real Settings and the real command, on two D-Bus buses of their own, with stand-ins for the programs and the services of the
desktop (fake_desktop.py). The list of what the quick menu can change comes from the command itself: a new button fails here
until the tables below say which page shows it, and that page follows.

Run: python3 tools/test_settings_follow.py [page ...]   (needs PySide6, dbus-daemon, busctl and gdbus)
"""

from __future__ import annotations

import ast
import ctypes
import importlib.machinery
import importlib.util
import inspect
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY, BIN = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python", ROOT / "system_files" / "usr" / "bin"
sys.dont_write_bytecode = True
sys.path[:0] = [str(PY), str(ROOT / "tools")]
TMP = Path(tempfile.mkdtemp(prefix="bugos-follow-"))
SYS, CONFIG = TMP / "sys" / "class", TMP / "config"


def put(folder: Path, **files) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, value in files.items():
        (folder / name).write_text(f"{value}\n")


def battery(percent: int = 60, charger: bool = False) -> None:
    put(SYS / "power_supply" / "BAT0", type="Battery", capacity=percent, status="Charging" if charger else "Discharging")
    put(SYS / "power_supply" / "AC0", type="Mains", online=int(charger))


battery()
put(SYS / "rfkill" / "rfkill0", type="wlan", name="phy0", soft=0, hard=0)
put(SYS / "rfkill" / "rfkill1", type="bluetooth", name="hci0", soft=0, hard=0)
put(SYS / "bluetooth" / "hci0")
put(SYS / "net" / "wlp2s0" / "wireless")
put(TMP / "resolve", **{"stub-resolv.conf": ""})
for _folder in ("home", "config/bugos", "data", "state", "run/systemd/private", "bin", "desktop"):
    (TMP / _folder).mkdir(parents=True)
(TMP / "run").chmod(0o700)
for _name in ("BUGOS_THEMA", "BUGOS_INSTELLINGEN_VOORBEELD", "LANGUAGE", "WAYLAND_DISPLAY", "DISPLAY"):
    os.environ.pop(_name, None)
os.environ.update(QT_QPA_PLATFORM="offscreen", LC_ALL="en_US.UTF-8", HOME=str(TMP / "home"), XDG_CONFIG_HOME=str(TMP / "config"),
                  XDG_DATA_HOME=str(TMP / "data"), XDG_RUNTIME_DIR=str(TMP / "run"), BUGOS_SYS=str(TMP / "sys"),
                  BUGOS_STATE_DIR=str(TMP / "state"), BUGOS_SETTINGS_LOG=str(TMP / "settings.log"),
                  BUGOS_FAMILY_RESOLVED=str(TMP / "family-dns.conf"), BUGOS_FAMILY_RESOLVED_RUN=str(TMP / "resolve"),
                  PATH=f"{TMP / 'bin'}:/usr/bin:/bin", QT_LOGGING_RULES="qt.qpa.*=false")

import fake_desktop  # noqa: E402  (looks at the environment)
import fake_kconfig  # noqa: E402
import fake_kscreen  # noqa: E402

fake_desktop.install(TMP / "desktop", TMP / "bin", fake_kscreen.Screens(
    [fake_kscreen.output(1, "eDP-1", 1), fake_kscreen.output(2, "HDMI-A-1", 2, x=1920)]))


def beside(*command: str) -> str:
    """Start this next to the test, for as long as the test runs, however it ends. The first line that it says."""
    return subprocess.Popen(command, stdout=subprocess.PIPE, text=True, preexec_fn=lambda: ctypes.CDLL(None).prctl(1, signal.SIGKILL)
                            ).stdout.readline().strip()


def bus(name: str) -> str:
    """The address of a D-Bus daemon of our own, that starts nothing by itself."""
    config = TMP / f"{name}.conf"
    config.write_text(f"""<busconfig><listen>unix:path={TMP}/{name}.bus</listen><auth>EXTERNAL</auth><policy context="default">
<allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>""")
    return beside("dbus-daemon", f"--config-file={config}", "--nofork", "--print-address")


os.environ.update(DBUS_SESSION_BUS_ADDRESS=bus("session"), DBUS_SYSTEM_BUS_ADDRESS=bus("system"))
assert beside(sys.executable, str(ROOT / "tools" / "fake_desktop.py")) == "ready"

import bugos_config as bi  # noqa: E402
import bugos_family as fam  # noqa: E402
import bugos_quick_tiles as tiles  # noqa: E402
import bugos_settings_onderdelen as parts  # noqa: E402

(TMP / "family-dns.conf").write_text(fam.resolved_text("cloudflare"))
fam.HELPER = "/bin/true"   # there, so that the Family page is there
parts.Follow.EVERY_MS = 400
_loader = importlib.machinery.SourceFileLoader("instellingen", str(BIN / "bugos-settings"))
settings = importlib.util.module_from_spec(importlib.util.spec_from_loader("instellingen", _loader))
import bugos_settings_often  # noqa: E402

bugos_settings_often.STAYS_MS = 50   # a page counts for 'Often used' at once: that is no part of what is counted below
sys.modules["instellingen"] = settings
_loader.exec_module(settings)

from PySide6.QtCore import QEventLoop, QThreadPool, QTimer  # noqa: E402

app = settings.maak_app("bugos-settings", "bugos-settings", ["test"])
window = settings.Instellingen("start")
window.resize(1100, 1000)
window.show()
failed = 0


def check(good: bool, what: str) -> None:
    global failed
    failed += not good
    print(("OK    " if good else "FAIL  ") + what, flush=True)


def pause(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def settle() -> None:
    """Until everything that a page asks for when it opens is there."""
    for _ in range(4):
        QThreadPool.globalInstance().waitForDone(20000)
        pause(20)


def until(look, wanted, seconds: float = 8):
    """What look() gives once it is what is wanted, or after so many seconds."""
    end = time.monotonic() + seconds
    while (now := look()) != wanted and time.monotonic() < end:
        pause(20)
    return now


def kde(file: str, group: str, key: str, value: str) -> None:
    """A program of KDE saves this."""
    fake_kconfig.save(["--file", file, "--group", group, "--key", key, value])


def quick_menu(name: str, value: str) -> None:
    subprocess.run([sys.executable, str(BIN / "bugos-start-data"), "--zet", name, value], timeout=60, check=True, stdout=subprocess.DEVNULL)


def calls() -> list[str]:
    """Every program that was started, in order."""
    return (TMP / "desktop" / "calls").read_text().splitlines()


# ------------------------------------------------------------------------------- what can change, and where you see it ---

def on(switch: str):
    return lambda page: getattr(page, switch).isChecked()


def button(choices: str):
    """The value of the button that is pressed."""
    return lambda page: next((value for value, b in getattr(page, choices).knoppen.items() if b.isChecked()), None)


def line(key: str):
    """Does the page say this about another setting?"""
    return lambda page: page.deps.lines[key].isVisibleTo(page)


def wifi_card(page) -> str:
    return page.stats["wifi"].waarde.text()


def networks(page) -> set[str]:
    return {row.titel.text() for row in page.network_rows} - {"Cable"}


def screens(page) -> str | None:
    return next((value for value, b in page.stand.inhoud.knoppen.items() if b.isChecked()), None)


def power_mode(page) -> str | None:
    return next((mode for mode, card in page.profielen.items() if card.isChecked()), None)


def output(page) -> str | None:
    return next((row.titel.text() for row in page.lijst.findChildren(settings.Rij) if row.property("klikbaar") != "true"), None)


# A name of the quick menu's own command (bugos-start-data --zet): the values it gets one after the other, and the pages that show
# it, with what they show then.
SHOWN = {
    "wifi": (("uit", "aan"), {"wifi": (on("schakel"), (False, True)), "start": (wifi_card, ("Off", "Not connected"))}),
    "bluetooth": (("uit", "aan"), {"bluetooth": (on("schakel"), (False, True))}),
    "airplane": (("aan", "uit"), {"wifi": (on("schakel"), (False, True)), "bluetooth": (on("schakel"), (False, True)),
                                  "start": (wifi_card, ("Off", "Not connected"))}),
    "spel": (("aan", "uit"), {"spelen": (lambda page: page.schakels["bugos-game-mode", ()].isChecked(), (True, False)),
                              "meldingen": (line("notifications-dnd-game-mode"), (True, False)),
                              "energie": (line("power-mode-game-mode"), (True, False))}),
    "donker": (("aan", "uit"), {"uiterlijk": (lambda page: page.thema[True].isChecked(), (True, False))}),
    "volume": (("63", "40"), {"geluid": (lambda page: page.regelaar.balk.value(), (63, 40))}),
    "stil": (("aan", "uit"), {"geluid": (on("stil"), (True, False))}),
    "output": (("51", "50"), {"geluid": (output, ("Headphones", "Speakers"))}),
    "mic_mute": (("aan", "uit"), {"geluid": (on("mic_uit"), (True, False))}),
    "helderheid": (("80", "40"), {"scherm": (lambda page: page.helder.balk.value(), (80, 40))}),
    "nachtlicht": (("aan", "uit"), {"scherm": (on("nacht"), (True, False))}),
    "project": (("duplicate", "second", "extend"), {"scherm": (screens, ("kopie", "alleen:HDMI-A-1", "uitbreiden"))}),
    "niet_storen": (("aan", "uit"), {"meldingen": (on("storen"), (True, False))}),
    "power_mode": (("performance", "balanced"), {"energie": (power_mode, ("performance", "balanced"))}),
    "energy_saver": (("aan", "uit"), {"energie": (power_mode, ("power-saver", "balanced"))}),
    "keep_awake": (("aan", "uit"), {"energie": (lambda page: (page.awake.isChecked(), line("power-screen-off-keep-awake")(page)),
                                                ((True, True), (False, False))),
                                    "inloggen": (line("signin-lock-keep-awake"), (True, False))}),
    "hotspot": (("aan", "uit"), {"firewall": (networks, ({"Hotspot"}, set()))}),
    "vpn": ((fake_desktop.VPN, fake_desktop.VPN), {"firewall": (networks, ({"Work"}, set())),
                                                   "family": (line("family-dns-connection"), (True, False))}),
    **{f"accessibility:{name}": (("aan", "uit"), {"zien": (on(switch), (True, False))}) for name, switch in (
        ("large_text", "tekst"), ("large_pointer", "aanwijzer"), ("sticky_keys", "plak"), ("screen_reader", "lezer"))},
}
# What no page of Settings shows, and why.
NOWHERE = {
    "snip": "makes a picture and changes nothing",
    "media": "the player's own buttons",
    "tiles": "the quick menu's own buttons",
    "verborgen": "the quick menu's own buttons",
    "wifi_list": "looks and changes nothing",
    "bluetooth_list": "looks and changes nothing",
    "app_volumes": "looks and changes nothing",
    "wifi_connect": "the Wi-Fi page asks again every few seconds (B325); this computer has no network to connect to",
    "wifi_disconnect": "the same",
    "bluetooth_connect": "the Bluetooth page asks again every few seconds (B311); this computer has no device to connect to",
    "bluetooth_disconnect": "the same",
    "app_volume": "the Sound page asks again every few seconds (B277); nothing plays on this computer",
    "keyboard": "Settings lists the layouts there are; the one in use stands next to the clock",
    "accessibility:magnifier": "KWin does not tell how far it is zoomed in; Settings has only buttons for closer and further",
}
# A key of the keyboard, the charger, the battery: (what it does, the pages that show it and what they show then).
CONTRAST_KEY = "bugos-theme contrast toggle"
KEYS = {
    CONTRAST_KEY: (lambda: subprocess.run(CONTRAST_KEY.split(), check=True),
                   {"contrast": (lambda page: next(key for key, p in page.previews.items() if p.isChecked()), "aquatic")}),
    "the volume keys": (lambda: fake_desktop.change(volume=55), {"geluid": (lambda page: page.regelaar.balk.value(), 55)}),
    "the mute key": (lambda: fake_desktop.change(muted=True), {"geluid": (on("stil"), True)}),
    "the microphone key": (lambda: fake_desktop.change(mic_muted=True), {"geluid": (on("mic_uit"), True)}),
    "the brightness keys": (lambda: fake_desktop.change(brightness=9000), {"scherm": (lambda page: page.helder.balk.value(), 90)}),
    "the charger goes in": (lambda: (battery(charger=True), fake_desktop.change(charger=True)),
                            {"energie": (lambda page: page.batterij.uitleg.text(), "60% · charging"),
                             "start": (lambda page: page.stats["batterij"].waarde.text(), "60% · charging")}),
    "the charger goes out": (lambda: (battery(), fake_desktop.change(charger=False)),
                             {"energie": (lambda page: page.batterij.uitleg.text(), "60% · on battery · about 3 h left"),
                              "start": (lambda page: page.stats["batterij"].waarde.text(), "60% · 3 h")}),
    "the battery drains": (lambda: (battery(55), fake_desktop.change(minutes_left=150)),
                           {"energie": (lambda page: page.batterij.uitleg.text(), "55% · on battery · about 2 h 30 min left"),
                            "start": (lambda page: page.stats["batterij"].waarde.text(), "55% · 2 h 30 min")}),
}


# What BugOS's own shortcuts start, other than an app.
SHORTCUTS = {
    CONTRAST_KEY: "in KEYS",
    "bugos-game-mode overlay toggle": "shows or hides it; Settings has its level and its place, and they stay",
    "bugos-captures replay": "makes a video",
    "bugos-captures record": "makes a video",
    "bugos-tekens --emoji": "opens a window",
}


def shortcut_commands() -> set[str]:
    """What X-KDE-Shortcuts in a .desktop file starts, when it is more than a program by itself."""
    parts = [part for file in (ROOT / "system_files/usr/share/applications").glob("*.desktop")
             for part in file.read_text(encoding="utf-8").split("\n[") if re.search(r"^X-KDE-Shortcuts=", part, re.M)]
    return {found[1] for part in parts for found in [re.search(r"^Exec=(\S+ [^%].*)", part, re.M)] if found}


def quick_menu_names() -> set[str]:
    """Everything that snel_zet() in bugos-start-data knows: every word that it compares with its first argument."""
    source = ast.parse((BIN / "bugos-start-data").read_text(encoding="utf-8"))
    body = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == "snel_zet")
    names = {word.value for test in ast.walk(body) if isinstance(test, ast.Compare) and ast.unparse(test.left) == body.args.args[0].arg
             for other in test.comparators for word in ast.walk(other) if isinstance(word, ast.Constant)}
    return names - {"accessibility"} | {f"accessibility:{name}" for name in tiles.ACCESSIBILITY if "accessibility" in names}


_names = quick_menu_names()
check(_names == set(SHOWN) | set(NOWHERE) and not set(SHOWN) & set(NOWHERE) and set(tiles.ALL_TILES) <= _names | {"accessibility"},
      f"B600: this test knows everything that the quick menu can change (not here: {sorted(_names - set(SHOWN) - set(NOWHERE))}; no longer "
      f"there: {sorted((set(SHOWN) | set(NOWHERE)) - _names)}; a button without a command: "
      f"{sorted(set(tiles.ALL_TILES) - _names - {'accessibility'})})")

_different = sorted(shortcut_commands() ^ set(SHORTCUTS))
check(not _different, f"B600: and every shortcut that BugOS brings along ({_different})")

# Every page that asks the computer for one of these shows it, so it is in the table.
ASKS = {"niet_storen": r"bi\.niet_storen\b", "nachtlicht": r"bi\.nachtlicht\b", "helderheid": r"bi\.helderheid\b",
        "power_mode": r"bi\.energieprofiel\b", "volume": r"bi\.geluid\b", "mic_mute": r"bi\.microfoon\b", "wifi": r"bi\.wifi_radio\b",
        "bluetooth": r"bi\.bt_objecten\b", "project": r"bi\.beeldschermen\b", "vpn": r"fam\.dns_bypass\b|fw\.status\b",
        "the charger goes in": r"bi\.batterij\b", CONTRAST_KEY: r"bi\.contrast\b",
        "accessibility:large_text": r"bi\.grote_tekst\b", "accessibility:large_pointer": r"bi\.grote_aanwijzer\b",
        "accessibility:sticky_keys": r"bi\.toetshulp\(\"plaktoetsen\"\)",
        "accessibility:screen_reader": r"bi\.toetshulp\(\"schermlezer\"\)"}
_asking = {name: {page.sleutel for page in settings.PAGINAS if re.search(asks, inspect.getsource(page))} for name, asks in ASKS.items()}
_other = {name: sorted(pages ^ set((SHOWN | KEYS)[name][1])) for name, pages in _asking.items() if pages != set((SHOWN | KEYS)[name][1])}
check(not _other, f"B600: every page that shows one of them is in the table ({_other})")


# -------------------------------------------------------------------------------- the open page shows it, by itself ---

def follows(key: str, what: str, look, steps: list[tuple], first=None) -> None:
    """steps: (change it, what the page must say then). first: what it says before that."""
    seen = [look(window.paginas[key]) if first is None else until(lambda: look(window.paginas[key]), first)]
    good = first is None or seen[0] == first
    for change, wanted in steps:
        change()
        seen.append(until(lambda: look(window.paginas[key]), wanted, 8 if good else 1))
        good = good and seen[-1] == wanted
    check(good, f"B600: {key}: the open page follows {what}: {', '.join(map(str, seen))}"
                + ("" if good else f" (wanted: {', '.join(str(wanted) for _change, wanted in steps)})"))


# These ask again every few seconds while they are open: PipeWire has no signal, and the networks and devices nearby are not a
# setting (B277, B311, B325).
ASK_AGAIN = {"geluid", "wifi", "bluetooth"}
PAGES = sys.argv[1:] or [page.sleutel for page in settings.PAGINAS]
for _key in PAGES:
    _here = [(name, values, pages[_key]) for name, (values, pages) in SHOWN.items() if _key in pages]
    _keys = [(name, change, pages[_key]) for name, (change, pages) in KEYS.items() if _key in pages]
    if _here or _keys:
        battery()
        fake_desktop.change(**fake_desktop.START)
        window.ga_naar(_key)
        settle()
    for _name, _values, (_look, _wanted) in _here:
        _command, _, _which = _name.partition(":")
        follows(_key, f"{_name} of the quick menu", _look, [
            (lambda v=value, c=_command, w=_which: quick_menu(c, f"{w}:{v}" if w else v), wanted)
            for value, wanted in zip(_values, _wanted)], first=_wanted[-1])
    for _name, _change, (_look, _wanted) in _keys:
        follows(_key, _name, _look, [(_change, _wanted)])
    if (_here or _keys) and _key not in ASK_AGAIN:
        settle()
        pause(300)
        _before = len(calls())
        for _i in range(3):   # another program saves something, and KDE writes a file that says the same
            (CONFIG / "katerc").write_text(f"[General]\nTimes={_i}\n")
            for _file in ("kwinrc", "kdeglobals", "kcminputrc", "kaccessrc", "plasmanotifyrc"):
                (CONFIG / "again").write_bytes((CONFIG / _file).read_bytes() if (CONFIG / _file).exists() else b"")
                (CONFIG / "again").replace(CONFIG / _file)
            pause(parts.Follow.EVERY_MS)
        check(calls()[_before:] == [], f"B600: {_key}: nothing runs as long as nothing changes ({calls()[_before:][:5]})")


# ------------------------------------------------------------------------- only on screen, and never over your own change ---

def shows_other(change, page, look) -> object:
    """What the page shows in the next second, other than now, while change() comes from outside all the time."""
    mine = look(page)
    for i in range(20):
        if i % 8 == 0:
            change(i)
        pause(50)
        if look(page) != mine:
            return look(page)
    return None


if "energie" in PAGES:   # B717: the switch that a line about Keep awake leads to does the same as the button of the quick menu
    window.ga_naar("energie")
    settle()
    _power, _said = window.paginas["energie"], []
    for _on in (True, False):
        _power.awake.click()
        _line = until(lambda: line("power-sleep-keep-awake")(_power), _on)
        _said.append((fake_desktop.KEEP_AWAKE.exists(), _line, _power.awake.isChecked()))
    check(_power.awake_row.isVisible() and _said == [(True, True, True), (False, False, False)],
          f"B717: Keep awake on the Power page starts and stops the service, and the rows that it stops say so ({_said})")

if "scherm" in PAGES:
    fake_desktop.change(**fake_desktop.START)
    window.ga_naar("scherm")
    settle()
    _page, _slider = window.paginas["scherm"], window.paginas["scherm"].helder
    for _what, _leave, _return in (("another page is open", lambda: window.ga_naar("uiterlijk"), lambda: window.ga_naar("scherm")),
                                   ("the window is minimised", window.showMinimized, window.showNormal)):
        _leave()
        settle()
        pause(300)
        _before = len(calls())
        fake_desktop.change(brightness=2000, power_mode="performance")
        kde("kwinrc", "NightColor", "Active", "true")
        pause(3 * parts.Follow.EVERY_MS)
        _read = calls()[_before:]
        _return()
        _seen = until(lambda: (_slider.balk.value(), _page.nacht.isChecked()), (20, True))
        check(_read == [] and _seen == (20, True),
              f"B600: nothing is read while {_what}, and it is right when you are back ({_read}, {_seen})")
        fake_desktop.change(brightness=4000)
        kde("kwinrc", "NightColor", "Active", "false")
        until(lambda: (_slider.balk.value(), _page.nacht.isChecked()), (40, False))
    settle()
    pause(300)
    _slider.balk.setSliderDown(True)
    _before = len(calls())
    _seen = shows_other(lambda i: fake_desktop.change(brightness=2000 + i), _page, lambda page: page.helder.balk.value())
    check(_seen is None and calls()[_before:] == [],
          f"B600: a slider that you hold stays where you hold it, and nothing is read for it ({_seen}, {calls()[_before:]})")
    _slider.balk.setSliderDown(False)
    check(until(_slider.balk.value, 20) == 20, f"B600: let go: it shows how bright it is now ({_slider.balk.value()})")
    settle()
    _before = len(calls())
    _began = time.monotonic()
    for _i in range(40):   # a key that is held down
        fake_desktop.change(brightness=3000 + 100 * _i)
        pause(25)
    _took = time.monotonic() - _began
    _seen = until(_slider.balk.value, 69)
    pause(500)
    _read = [c.split()[0] for c in calls()[_before:]]
    check(_seen == 69 and 0 < _read.count("busctl") <= 2 * (_took / 0.15 + 3) and set(_read) == {"busctl"},
          f"B600: 40 steps of the brightness in {_took:.1f} s: the last one is there, with a few reads and no kscreen-doctor "
          f"({_seen}, { {name: _read.count(name) for name in _read} })")

# Two changes of your own, one right after the other, while the page is asking how it is after the first one. (page, its Follow, the
# place in its answer, the name, how you set it, what shows it, the two values, the same setting changed by somebody else, and
# something else that changes all the time.)
YOURS = [
    ("scherm", "light", None, "the brightness", lambda page, v: page.helder.balk.setValue(v), lambda page: page.helder.balk.value(),
     (75, 45), lambda v: fake_desktop.change(brightness=100 * v), lambda i: fake_desktop.change(second_screen=i)),
    ("scherm", "night", None, "Night light", lambda page, _v: page.nacht.click(), on("nacht"), (True, False),
     lambda v: kde("kwinrc", "NightColor", "Active", str(v).lower()), lambda i: kde("kwinrc", "Other", "Key", str(i))),
    ("scherm", "screens", 0, "the size", lambda page, v: page.grootte.knoppen[v].click(), button("grootte"), (1.25, 1.0),
     lambda v: subprocess.run(["kscreen-doctor", f"output.eDP-1.scale.{v}"], stdout=subprocess.DEVNULL),
     lambda i: fake_desktop.change(second_screen=i)),
    ("energie", "follow", 1, "the power mode", lambda page, v: page.profielen[v].click(), power_mode, ("performance", "balanced"),
     lambda v: fake_desktop.change(power_mode=v), lambda i: fake_desktop.change(minutes_left=100 + i)),
    ("energie", "follow", 2, "Screen off", lambda page, v: page.scherm_uit.knoppen[v].click(), button("scherm_uit"), (1800, 300),
     lambda v: (kde("powerdevilrc", "Battery][Display", "TurnOffDisplayIdleTimeoutSec", str(v)), fake_desktop.change(minutes_left=99)),
     lambda i: fake_desktop.change(minutes_left=100 + i)),
    ("meldingen", "dnd", None, "Do not disturb", lambda page, _v: page.storen.click(), on("storen"), (True, False),
     lambda v: kde("plasmanotifyrc", "DoNotDisturb", "Until", "2999,12,31,0,0,0" if v else "--delete"),
     lambda i: kde("plasmanotifyrc", "Other", "Key", str(i))),
    ("zien", "quick", 0, "Big letters", lambda page, _v: page.tekst.click(), on("tekst"), (True, False),
     lambda v: kde("kdeglobals", "General", "font", f"Noto Sans,{13 if v else 10}"), lambda i: kde("kdeglobals", "Other", "Key", str(i))),
    ("zien", "quick", 2, "Sticky keys", lambda page, _v: page.plak.click(), on("plak"), (True, False),
     lambda v: kde("kaccessrc", "Keyboard", "StickyKeys", str(v).lower()), lambda i: kde("kaccessrc", "Other", "Key", str(i))),
]


def after_two_changes(page, follow, place, do, look, values: tuple, other, late: bool) -> tuple:
    """Is there an answer that says how it was after the first change; what the page shows after the second one; what else it shows
    when that answer comes in (late: once the second change is saved; otherwise before that) and after it."""
    first, second = values
    read, change, there, answer_now, save_now = follow.read, follow.change, *(threading.Event() for _ in range(3))

    def slowly():
        answer = read()
        if (answer if place is None else answer[place]) == first and not answer_now.is_set():
            there.set()
            answer_now.wait(30)
        return answer
    follow.read = slowly
    do(page, first)
    for i in range(100, 120):
        if not there.is_set():
            pause(400)
            other(i)
    follow.change = lambda work, *done: change(lambda: (save_now.wait(30), work())[1], *done)
    if late:
        save_now.set()
    do(page, second)
    shown = look(page)
    pause(200)   # a slider waits a moment before it saves
    if late:
        until(lambda: follow.changing, 0)
    answer_now.set()
    before = shows_other(other, page, look)
    save_now.set()
    after = shows_other(other, page, look)
    follow.read, follow.change = read, change
    return there.is_set(), shown, before, after


for _i, (_key, _follow, _place, _name, _do, _look, _values, _same, _other) in enumerate(YOURS):
    if _key in PAGES:
        window.ga_naar(_key)
        settle()
        _page = window.paginas[_key]
        _same(_values[1])
        until(lambda: _look(_page), _values[1])
        _seen = after_two_changes(_page, getattr(_page, _follow), _place, _do, _look, _values, _other, late=_i % 2 == 0)
        _same(_values[0])
        _then = until(lambda: _look(_page), _values[0])
        check(_seen == (True, _values[1], None, None) and _then == _values[0],
              f"B600: {_key}: you change {_name} twice: the last one stays, whatever else changes, until somebody else changes it "
              f"({_seen}, {_then})")

shutil.rmtree(TMP, True)
print(f"\n{failed} failed" if failed else "\nAll good", flush=True)
os._exit(1 if failed else 0)
