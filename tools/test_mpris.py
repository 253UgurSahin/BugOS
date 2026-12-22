#!/usr/bin/env python3
"""Test of MPRIS in BugOS on a real, private session bus (dbus-run-session):

  1. bugos_mpris: the properties have the types MPRIS asks for (artist 'as', track id 'o', position 'x'), a call
     (PlayPause) reaches the app, and a change goes out as PropertiesChanged with the signature 'sa{sv}as';
  2. bugos-start-data --snel reads that player for the quick menu's media card, and --zet media sends it a command;
  3. Music (bugos-muziek) shows up as a player: the song, its cover as a file, playing or paused, Next works, and the
     volume can be read and set.

Runs itself again inside dbus-run-session; without it (no D-Bus here) the test says so and passes.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

if not os.environ.get("BUGOS_MPRIS_TEST_BUS"):
    if not shutil.which("dbus-run-session") or not shutil.which("busctl"):
        print("(no dbus-run-session or busctl here: MPRIS test skipped)")
        sys.exit(0)
    r = subprocess.run(["dbus-run-session", "--", sys.executable, __file__],
                       env=dict(os.environ, BUGOS_MPRIS_TEST_BUS="1"), check=False)
    sys.exit(r.returncode)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_AUDIO_BACKEND", "pulseaudio")   # no sound card here: play silently (as test_muziek)
TMP = Path(tempfile.mkdtemp(prefix="bugos-mpris-test-"))
THUIS = TMP / "thuis"
(THUIS / ".config").mkdir(parents=True)
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), XDG_CACHE_HOME=str(THUIS / ".cache"),
                  LC_ALL="nl_NL.UTF-8", LANGUAGE="nl", BUGOS_MEERDERE="1",
                  BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"),
                  XDG_DATA_DIRS=str(ROOT / "system_files/usr/share"))
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))
sys.path.insert(0, str(ROOT / "tools"))

from PySide6.QtCore import QProcess  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def draai(*cmd: str) -> str:
    """Run a command while our own event loop keeps going (it may call us back over D-Bus)."""
    p = QProcess()
    p.start(cmd[0], list(cmd[1:]))
    eind = time.monotonic() + 15
    while p.state() != QProcess.ProcessState.NotRunning and time.monotonic() < eind:
        QTest.qWait(20)
    return bytes(p.readAllStandardOutput()).decode()


def eigenschappen(naam: str, interface: str) -> dict:
    uit = draai("busctl", "--user", "--json=short", "call", naam, "/org/mpris/MediaPlayer2",
                "org.freedesktop.DBus.Properties", "GetAll", "s", interface)
    try:
        return json.loads(uit)["data"][0]
    except (ValueError, KeyError, IndexError):
        return {}


def wacht(voorwaarde, ms: int = 6000) -> bool:
    eind = time.monotonic() + ms / 1000
    while time.monotonic() < eind:
        if voorwaarde():
            return True
        QTest.qWait(30)
    return voorwaarde()


def start_data(*args: str) -> dict:
    uit = draai(sys.executable, str(ROOT / "system_files/usr/bin/bugos-start-data"), *args)
    try:
        return json.loads(uit)
    except ValueError:
        return {}


# ---------------------------------------------------------------------------------------- 1. bugos_mpris
lader = importlib.machinery.SourceFileLoader("muziek_app", str(ROOT / "system_files/usr/bin/bugos-muziek"))
spec = importlib.util.spec_from_loader("muziek_app", lader)
rk = importlib.util.module_from_spec(spec)
lader.exec_module(rk)
app = rk.maak_app("bugos-muziek", "bugos-muziek.desktop", ["test"])

import bugos_mpris  # noqa: E402

gedaan: list[str] = []
m = bugos_mpris.Mpris("bugos_test", "Test", "bugos-muziek",
                      {"PlayPause": lambda: gedaan.append("PlayPause"), "Next": lambda: gedaan.append("Next")},
                      positie=lambda: 1500)
klopt(m.actief and m.dienst == "org.mpris.MediaPlayer2.bugos_test", "mpris: on the session bus")
monitor = subprocess.Popen(["busctl", "--user", "--json=short", "monitor", "--match",
                            "type=signal,member=PropertiesChanged,path=/org/mpris/MediaPlayer2"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
QTest.qWait(400)
m.zet(status="Playing", titel="Zomer", artiest="De Band", album="Plaat", kunst=str(TMP / "hoes 1.png"),
      volgende=True, vorige=False)
p = eigenschappen(m.dienst, "org.mpris.MediaPlayer2.Player")
md = p.get("Metadata", {}).get("data", {})
klopt(p.get("PlaybackStatus", {}).get("data") == "Playing" and md.get("xesam:title", {}).get("data") == "Zomer"
      and md.get("xesam:artist") == {"type": "as", "data": ["De Band"]}
      and md.get("mpris:trackid", {}).get("type") == "o"
      and md.get("mpris:artUrl", {}).get("data") == (TMP / "hoes 1.png").as_uri().replace(" ", "%20")
      and p.get("Position") == {"type": "x", "data": 1500000}
      and p.get("CanGoNext", {}).get("data") is True and p.get("CanGoPrevious", {}).get("data") is False,
      f"mpris: status, title, artist (as), track id (o), cover URL and position (x, microseconds) ({p})")
r = eigenschappen(m.dienst, "org.mpris.MediaPlayer2")
klopt(r.get("Identity", {}).get("data") == "Test" and r.get("DesktopEntry", {}).get("data") == "bugos-muziek"
      and r.get("CanRaise", {}).get("data") is True, "mpris: name, .desktop file and 'can raise'")
draai("busctl", "--user", "call", m.dienst, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", "PlayPause")
klopt(gedaan == ["PlayPause"], f"mpris: a PlayPause from the desktop reaches the app ({gedaan})")
m.zet(status="Paused")
QTest.qWait(400)
monitor.terminate()
signalen = [json.loads(regel) for regel in monitor.communicate(timeout=5)[0].splitlines() if regel.strip()]
handtekeningen = [s.get("payload", {}).get("type") for s in signalen]
klopt(len(signalen) >= 2 and set(handtekeningen) == {"sa{sv}as"}
      and signalen[-1]["payload"]["data"][1] == {"PlaybackStatus": {"type": "s", "data": "Paused"}},
      f"mpris: changes go out as PropertiesChanged 'sa{{sv}}as', only what changed ({handtekeningen})")

# ---------------------------------------------------------------------------------------- 2. bugos-start-data
s = start_data("--snel").get("media") or {}
klopt(s.get("naam") == m.dienst and s.get("titel") == "Zomer" and s.get("artiest") == "De Band"
      and s.get("speelt") is False and s.get("volgende") is True and s.get("kunst", "").startswith("file:///"),
      f"start-data: the quick menu's media card sees the player ({s})")
start_data("--zet", "media", f"Next:{m.dienst}")
klopt(gedaan[-1:] == ["Next"], f"start-data: 'next' from the media card reaches the player ({gedaan})")
m.stop()
klopt(start_data("--snel").get("media") is None, "start-data: player gone: no media card")

# ---------------------------------------------------------------------------------------- 3. Music
import muziek_maker as mm  # noqa: E402

MAP = TMP / "nummers"
MAP.mkdir()
mm.mp3(MAP / "1.mp3", 380, {"TIT2": "Eerste", "TPE1": "Zanger", "TALB": "Album", "TRCK": "1"}, mm.PNG)
mm.mp3(MAP / "2.mp3", 380, {"TIT2": "Tweede", "TPE1": "Zanger", "TALB": "Album", "TRCK": "2"})
v = rk.Muziek([str(MAP / "1.mp3"), str(MAP / "2.mp3")])
v.show()
naam = "org.mpris.MediaPlayer2.bugos_muziek"
klopt(v.mpris.actief and v.mpris.dienst == naam, "music: on the session bus as org.mpris.MediaPlayer2.bugos_muziek")
wacht(lambda: eigenschappen(naam, "org.mpris.MediaPlayer2.Player").get("PlaybackStatus", {}).get("data") == "Playing")
p = eigenschappen(naam, "org.mpris.MediaPlayer2.Player")
md = p.get("Metadata", {}).get("data", {})
kunst = md.get("mpris:artUrl", {}).get("data", "")
hoes = Path(kunst.removeprefix("file://")) if kunst.startswith("file://") else None
klopt(md.get("xesam:title", {}).get("data") == "Eerste" and md.get("xesam:artist", {}).get("data") == ["Zanger"]
      and hoes is not None and hoes.is_file() and hoes.read_bytes() == mm.PNG
      and p.get("PlaybackStatus", {}).get("data") == "Playing",
      f"music: the song, its artist and its cover (saved as a file) while it plays ({md}, {p.get('PlaybackStatus')})")
r = eigenschappen(naam, "org.mpris.MediaPlayer2")
klopt(r.get("Identity", {}).get("data") == "Muziek" and r.get("DesktopEntry", {}).get("data") == "bugos-muziek",
      "music: its name and .desktop file (for the icon)")
draai("busctl", "--user", "call", naam, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", "Next")
klopt(wacht(lambda: eigenschappen(naam, "org.mpris.MediaPlayer2.Player").get("Metadata", {}).get("data", {})
            .get("xesam:title", {}).get("data") == "Tweede"),
      "music: 'next' from the desktop plays the next song")
md = eigenschappen(naam, "org.mpris.MediaPlayer2.Player").get("Metadata", {}).get("data", {})
klopt("mpris:artUrl" not in md and not any((THUIS / ".cache/bugos/muziek-hoes").glob("*.img")),
      "music: a song without a cover sends none, and the old cover file is gone")
# Without a sound card the song may already have stopped here: play/pause must change it either way.


def status() -> str:
    return eigenschappen(naam, "org.mpris.MediaPlayer2.Player").get("PlaybackStatus", {}).get("data", "")


voor = status()
draai("busctl", "--user", "call", naam, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", "PlayPause")
gezien: list[str] = []
wacht(lambda: gezien.append(status()) or gezien[-1] not in ("", voor))
klopt((gezien[-1] == "Playing") == (voor != "Playing") and gezien[-1] not in ("", voor),
      f"music: play/pause from the desktop plays or pauses ({voor} -> {gezien[-1]})")
# B576: a remote control (KDE Connect on a phone) always saw 100%, and its slider did nothing.
def heard() -> float | None:
    return eigenschappen(naam, "org.mpris.MediaPlayer2.Player").get("Volume", {}).get("data")


def remote(value: str) -> None:
    draai("busctl", "--user", "--", "set-property", naam, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player",
          "Volume", "d", value)


saw = [heard()]
monitor = subprocess.Popen(["busctl", "--user", "--json=short", "monitor", "--match",
                            "type=signal,member=PropertiesChanged,path=/org/mpris/MediaPlayer2"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
QTest.qWait(400)
v.volume.zet(30)
saw.append(heard())
remote("0.55")
saw += [v.volume.waarde, heard()]
v.volume.wissel()
saw.append(heard())
remote("0.55")      # the same as before Mute: you hear it again
saw += [v.volume.uit, heard()]
for value in ("-1", "7"):
    remote(value)
    saw.append(heard())
QTest.qWait(400)
monitor.terminate()
told = [json.loads(line)["payload"]["data"][1].get("Volume") for line in monitor.communicate(timeout=5)[0].splitlines()
        if line.strip()]
klopt(saw == [0.7, 0.3, 55, 0.55, 0, False, 0.55, 0, 1],
      f"B576: a remote control sees the volume and Mute, and can change it ({saw})")
klopt([x for x in told if x] == [{"type": "d", "data": n} for n in (0.3, 0.55, 0, 0.55, 0, 1)],
      f"B576: and hears of every change ({told})")
v.close()
QTest.qWait(200)
klopt(not v.mpris.actief, "music: closing the window takes it off the bus")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
