#!/usr/bin/env python3
"""Tests for game mode and HDR per game (bugos_game_profiles and /usr/libexec/bugos-game-watch).

1. Finding games: the launchers' variables (Steam, Heroic, Lutris, umu-run), Steam's tools that are no game, a fake
   /proc (only this account's processes, each read once, a process caught before exec read again, gamemoded's
   clients), Steam's library names and the app-steam-app<id>-<n>.scope units. One game is one entry with the title of
   its launcher (Heroic, a Windows game BugOS started, a game BugOS added to Steam), never the name of a helper.
2. The profiles file: odd content, choices, 'Turn on with games', the recent list and the limit.
3. The decisions (Engine) with a fake game mode and the real bugos_display_hdr on a fake kscreen-doctor: game mode on
   when a game starts and off after it ends, left alone when you turned it on, off for good when you turn it off
   during a game, two games, HDR on/off per game and back afterwards (not when you changed it meanwhile), a restart of
   the watcher, and a choice changed in Settings while the game runs.
4. The watcher itself on a private session bus (dbus-run-session, a python with gi): a fake /proc, a fake
   bugos-game-mode and a fake kscreen-doctor; a game starts and ends.
5. The unit and its place in the image.

Nothing on your computer changes. Usage:  python3 tools/test_game_profiles.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
WATCH = ROOT / "system_files" / "usr" / "libexec" / "bugos-game-watch"
sys.path.insert(0, str(PY))
TMP = Path(tempfile.mkdtemp(prefix="bugos-game-profiles-test-"))
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)
os.environ.update(HOME=str(TMP / "home"), XDG_CONFIG_HOME=str(TMP / "home" / ".config"),
                  XDG_DATA_HOME=str(TMP / "home" / ".local" / "share"), BUGOS_GAMES_LOG=str(TMP / "games.log"),
                  XDG_STATE_HOME=str(TMP / "home" / ".local" / "state"),
                  BUGOS_DISPLAY_LOG=str(TMP / "display.log"))

import bugos_config as bi  # noqa: E402
import bugos_display_hdr as hdr  # noqa: E402
import bugos_game_profiles as gp  # noqa: E402
import bugos_steam_shortcuts as ss  # noqa: E402

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


# ------------------------------------------------------------------------------------------ 1. finding games ---
check(gp.game_from_env({"SteamAppId": "394360", "SteamGameId": "394360"}) == ("steam:394360", "steam", ""),
      "Steam: SteamAppId is the game")
check(gp.game_from_env({"SteamAppId": "0", "SteamGameId": "13871234567890123456"})
      == ("steam:13871234567890123456", "steam", ""), "Steam: a non-Steam shortcut (SteamAppId 0) by its SteamGameId")
check(gp.game_from_env({"SteamAppId": "1628350"}) is None and gp.game_from_env({"SteamAppId": "228980"}) is None
      and gp.game_from_env({"SteamAppId": "1493710"}) is None,
      "Steam: the Steam Linux Runtime, the redistributables and Proton are no game")
check(gp.game_from_env({"HEROIC_APP_NAME": "Fortnite", "HEROIC_APP_SOURCE": "epic", "GAMEID": "umu-0"})
      == ("heroic:epic:Fortnite", "heroic", ""), "Heroic: HEROIC_APP_NAME and its store (not umu's generic umu-0)")
check(gp.game_from_env({"GAME_NAME": "Diablo II", "LUTRIS_GAME_UUID": "abc"}) == ("lutris:Diablo-II", "lutris",
                                                                                  "Diablo II"),
      "Lutris: GAME_NAME with LUTRIS_GAME_UUID")
check(gp.game_from_env({"GAME_NAME": "Something"}) is None, "Lutris: GAME_NAME alone (any program could set it) is not")
check(gp.game_from_env({"GAMEID": "umu-1086940"}) == ("umu:umu-1086940", "umu", "")
      and gp.game_from_env({"GAMEID": "umu-0"}) is None and gp.game_from_env({"GAMEID": "0"}) is None,
      "umu-run: GAMEID, but not the generic umu-0")
check(gp.game_from_env({"PATH": "/usr/bin"}) is None and gp.game_from_env({}) is None, "an ordinary program is no game")

PROC = TMP / "proc"


def proc(pid: int, comm: str, env: dict[str, str] | None = None) -> None:
    d = PROC / str(pid)
    d.mkdir(parents=True, exist_ok=True)
    (d / "comm").write_text(comm + "\n")
    data = b"".join(f"{k}={v}".encode() + b"\0" for k, v in (env or {"HOME": "/home/x"}).items())
    (d / "environ").write_bytes(data)


def gone(pid: int) -> None:
    shutil.rmtree(PROC / str(pid), ignore_errors=True)


PROC.mkdir()
(PROC / "self").mkdir()
proc(10, "systemd")
proc(20, "steam")
proc(30, "reaper", {"SteamAppId": "394360"})
proc(31, "hoi4.exe", {"SteamAppId": "394360", "STEAM_COMPAT_DATA_PATH": "/x"})
proc(40, "wineserver", {"SteamAppId": "1628350"})
scanner = gp.Scanner(PROC)
games, launcher = scanner.scan()
check(set(games) == {"steam:394360"} and games["steam:394360"].pids == {30, 31} and launcher,
      f"/proc: one game with its two processes, Proton's runtime is not a game, Steam runs ({sorted(games)})")
check(games["steam:394360"].name == "hoi4", "/proc: without a manifest the name is the game's program, not a wrapper")
reads = []
real_read = gp.read_environ
gp.read_environ = lambda path: (reads.append(path), real_read(path))[1]
scanner.scan()
scanner.scan()
check(sorted({p.parent.name for p in reads}) == ["10", "20", "40"] and len(reads) == 6,
      f"/proc: a young process that is no game is read again on the next {gp.Scanner.RECHECK} scans")
reads.clear()
scanner.scan()
scanner.scan()
check(reads == [], "/proc: after that, each process is read once while it lives (later scans read nothing)")
proc(50, "steam-launch-wr", {"HOME": "/h"})          # caught between fork and exec: no game yet
scanner.scan()
proc(50, "Cyberpunk2077.e", {"SteamAppId": "1091420"})
games, _l = scanner.scan()
check("steam:1091420" in games, "/proc: a young process is read again (its environment after exec)")
gp.read_environ = real_read
gone(30)
gone(31)
gone(50)
games, _l = scanner.scan()
check(games == {} and 30 not in scanner.cache, "/proc: a process that ended is forgotten")
check(gp.Scanner(PROC, uid=os.getuid() + 1).scan()[0] == {}, "/proc: processes of another account are not read")
proc(60, "dosbox")
games, _l = gp.Scanner(PROC).scan({60})
check(set(games) == {"app:dosbox"} and games["app:dosbox"].name == "dosbox",
      "gamemoded: a registered client is a game even without a launcher's variables")
gone(60)
gone(20)
check(gp.Scanner(PROC).scan()[1] is False, "/proc: no launcher, no game: the watcher can look less often")

# Steam's names: the Flatpak's library and a second library from libraryfolders.vdf.
flat = Path(os.environ["HOME"]) / ".var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps"
flat.mkdir(parents=True)
extra = TMP / "games-disk" / "SteamLibrary"
(extra / "steamapps").mkdir(parents=True)
(flat / "libraryfolders.vdf").write_text('"libraryfolders"\n{\n "0"\n {\n  "path"  "%s"\n }\n "1"\n {\n  "path"  "%s"\n }\n}\n'
                                        % (flat.parent, extra))
(flat / "appmanifest_394360.acf").write_text('"AppState"\n{\n\t"appid"\t\t"394360"\n\t"name"\t\t"Hearts of Iron IV"\n}\n')
(extra / "steamapps" / "appmanifest_1091420.acf").write_text('"AppState"\n{\n\t"name"\t\t"Cyberpunk 2077"\n}\n')
check(gp.steam_name("394360") == "Hearts of Iron IV" and gp.steam_name("1091420") == "Cyberpunk 2077"
      and gp.steam_name("1") == "" and gp.steam_name("../x") == "",
      "Steam: the name from appmanifest_<id>.acf, also in a second library (libraryfolders.vdf)")
check(gp.steam_unit_app("app-steam-app394360-12345.scope") == "394360" and gp.steam_unit_app("app-steam-1.scope") == ""
      and gp.steam_unit_app("app-flatpak-com.valvesoftware.Steam-9.scope") == "",
      "units: app-steam-app<id>-<n>.scope names the game")

# One game, one entry, with its own title. The variables are what the launchers set: Heroic (launcher.ts), umu-run
# (umu_run.py: the game itself also gets a Steam id, made from GAMEID), and the shortcuts that BugOS adds to Steam.
EPIC = {"HEROIC_APP_NAME": "Calluna", "HEROIC_APP_RUNNER": "legendary", "HEROIC_APP_SOURCE": "epic",
        "GAMEID": "umu-870780"}
GOG = {"HEROIC_APP_NAME": "1207664643", "HEROIC_APP_RUNNER": "gog", "HEROIC_APP_SOURCE": "gog", "GAMEID": "umu-0"}
FROM_UMU = {"SteamAppId": "870780", "SteamGameId": "870780"}
check(gp.game_from_env({**EPIC, **FROM_UMU}) == gp.game_from_env(EPIC) == ("heroic:epic:Calluna", "heroic", ""),
      "Heroic: a game that umu-run gives a Steam id as well is still that one game")
LUTRIS = {"GAME_NAME": "Control", "LUTRIS_GAME_UUID": "abc", "GAMEID": "umu-870780"}
check(gp.game_from_env({**LUTRIS, **FROM_UMU}) == gp.game_from_env(LUTRIS) == ("lutris:Control", "lutris", "Control"),
      "Lutris: the same")
check(gp.game_from_env({"GAMEID": "umu-870780", **FROM_UMU}) == ("umu:umu-870780", "umu", ""), "umu-run: the same")


def windows(folder: Path) -> dict[str, str]:
    """A Windows game that bugos-exe starts: every game has the same GAMEID and a folder of its own."""
    return {"GAMEID": "umu-default", "WINEPREFIX": str(folder)}


GAMES = Path(os.environ["HOME"]) / "Games"
QUEST = GAMES / "Hollow Quest"
check(gp.game_from_env(windows(QUEST)) == ("umu:Hollow-Quest", "umu", "Hollow Quest")
      and gp.game_from_env({**windows(QUEST), "SteamAppId": "default", "SteamGameId": "default"})
      == gp.game_from_env(windows(QUEST)) != gp.game_from_env(windows(GAMES / "Star Fall")),
      "Windows games that BugOS starts: each its own entry, named after its folder")
check(gp.game_from_env(windows(TMP / "elsewhere")) == gp.game_from_env({"GAMEID": "umu-default"})
      == ("umu:umu-default", "umu", ""), "umu-run without a GAMEID: a game, with the name of its program")


def in_steam(appid: int) -> dict[str, str]:
    """What Steam gives a non-Steam shortcut: SteamGameId is its app id in the top half."""
    return {"SteamAppId": "0", "SteamGameId": str((appid << 32) | 0x02000000)}


heroic = Path(os.environ["XDG_CONFIG_HOME"]) / "heroic"
for f, content in ((heroic / "legendaryConfig/legendary/installed.json",
                    {"Calluna": {"title": "Control", "install_path": "/games/Control", "is_dlc": False}}),
                   (heroic / "gog_store/installed.json",
                    {"installed": [{"appName": "1207664643", "install_path": "/games/The Witcher 3", "is_dlc": False}]}),
                   (heroic / "store_cache/gog_library.json",
                    {"games": [{"app_name": "1207664643", "title": "The Witcher 3: Wild Hunt"}]}),
                   (Path(os.environ["XDG_STATE_HOME"]) / "bugos/steam-shortcuts.json", {"games": {
                       str(0x80000001): {"key": "heroic:legendary:Calluna", "name": "Control", "command": ["true"]},
                       str(0x80000002): {"key": f"windows:{QUEST}/drive_c/q.exe", "name": "Hollow Quest", "command": ["true"]},
                       str(0x80000003): {"key": "flatpak:org.supertuxproject.SuperTux", "name": "SuperTux",
                                         "command": ["true"]},
                       str(0x80000004): {"key": "lutris:12", "name": "Diablo II", "command": ["true"]}}})):
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps(content))
account = flat.parent / "userdata/123/config"
account.mkdir(parents=True)
(account / "shortcuts.vdf").write_bytes(ss.dumps({"shortcuts": {
    "0": {"appid": ss.signed32(0x90000000), "AppName": "Doom II", "Exe": '"/usr/bin/chocolate-doom"'},
    "1": {"appid": ss.signed32(0x80000003), "AppName": "SuperTux", "Exe": '"/bin/sh"'}}}))
check(gp.game_from_env(in_steam(0x80000001)) == ("heroic:epic:Calluna", "heroic", "Control")
      and gp.game_from_env(in_steam(0x80000002)) == ("umu:Hollow-Quest", "umu", "Hollow Quest")
      and gp.game_from_env(in_steam(0x80000004)) == ("lutris:Diablo-II", "lutris", "Diablo II"),
      "a game BugOS added to Steam is the same game as outside Steam, with its title")
TUX, OWN = (gp.game_from_env(in_steam(n))[0] for n in (0x80000003, 0x90000000))
check(TUX == f"steam:{(0x80000003 << 32) | 0x02000000}" and OWN == f"steam:{(0x90000000 << 32) | 0x02000000}"
      and gp.launcher_title(TUX) == "SuperTux" and gp.launcher_title(OWN) == "Doom II"
      and gp.launcher_title("steam:394360", [flat.parent]) == "Hearts of Iron IV"
      and gp.launcher_title(gp.game_from_env(in_steam(0xA0000000))[0]) == "",
      "a Flatpak game that BugOS added and a shortcut of your own: the name they have in Steam")

# ------------------------------------------------------------------------------------------ 2. profiles file ---
PROFILES = gp.profiles_file()
PROFILES.parent.mkdir(parents=True, exist_ok=True)
PROFILES.write_text("not json")
check(gp.load() == {"auto": True, "games": {}}, "profiles: an unreadable file is the defaults (Turn on with games on)")
PROFILES.write_text(json.dumps({"auto": False, "games": {"steam:1": {"name": "A", "game_mode": "maybe", "hdr": 3,
                                                                     "last": "x"}, "../evil": {}, "steam:2": "x"}}))
data = gp.load()
check(data == {"auto": False, "games": {"steam:1": {"name": "A", "source": "steam", "last": 0.0, "game_mode": "auto",
                                                    "hdr": "default"}}},
      "profiles: odd values become the defaults, odd entries go")
gp.remember("steam:394360", "Hearts of Iron IV", "steam", 100.0)
check(gp.set_choice("steam:394360", game_mode="on", hdr="off") and gp.profile(gp.load(), "steam:394360")
      == {"game_mode": "on", "hdr": "off"}, "profiles: a game's own choice is saved")
check(not gp.set_choice("steam:394360", game_mode="sometimes") and not gp.set_choice("steam:999", hdr="on")
      and not gp.set_choice("../x", hdr="on"), "profiles: a wrong value, an unknown game or an odd key is refused")
gp.remember("steam:394360", "Hearts of Iron IV", "steam", 200.0)
check(gp.profile(gp.load(), "steam:394360")["game_mode"] == "on" and gp.load()["games"]["steam:394360"]["last"] == 200,
      "profiles: playing again keeps the choices")
check(gp.set_auto(True) and gp.load()["auto"] is True, "profiles: Turn on with games")
for i in range(gp.KEEP + 5):
    gp.remember(f"steam:{5000 + i}", f"Game {i}", "steam", 300.0 + i)
data = gp.load()
check(len(data["games"]) == gp.KEEP and "steam:394360" in data["games"] and "steam:5000" not in data["games"],
      f"profiles: at most {gp.KEEP} games, the oldest without a choice go first")
check([k for k, _g in gp.recent(data, 3)] == [f"steam:{5000 + gp.KEEP + 4}", f"steam:{5000 + gp.KEEP + 3}",
                                              f"steam:{5000 + gp.KEEP + 2}"], "profiles: recent games, last played first")
check(gp.hdr_overrides(data) == {"on": 0, "off": 1}, "profiles: games with their own HDR setting are counted")
check(gp.wants_game_mode({"auto": False, "games": {"steam:1": {"game_mode": "on"}}}, "steam:1")
      and not gp.wants_game_mode({"auto": False, "games": {}}, "steam:1")
      and gp.wants_game_mode({"auto": True, "games": {}}, "steam:1")
      and not gp.wants_game_mode({"auto": True, "games": {"steam:1": {"game_mode": "off"}}}, "steam:1"),
      "profiles: Always on ignores Turn on with games, Automatic follows it, Off never")
PROFILES.unlink()

# ----------------------------------------------------------------------------------------------- 3. decisions ---


class FakeKscreen:
    """kscreen-doctor: -j gives the outputs, steps change them. One HDR monitor and one SDR monitor."""

    def __init__(self):
        self.outputs = [{"name": "DP-1", "connected": True, "enabled": True, "hdr": False, "wcg": False,
                         "sdr-brightness": 200},
                        {"name": "HDMI-A-1", "connected": True, "enabled": True}]
        self.steps: list[str] = []
        self.answers, self.reads = True, 0
        self.monitors: dict[str, str] = {}

    def __call__(self, *cmd, timeout=0):
        if cmd[0] != "kscreen-doctor":
            return 127, ""
        if not self.answers:
            return 124, ""
        if cmd[1:] == ("-o",):
            return 0, "".join(f"\x1b[01;32mOutput: \x1b[0;0m{n} {name} {uuid}\n"
                              for n, (name, uuid) in enumerate(self.monitors.items(), 1))
        if cmd[1:] == ("-j",):
            self.reads += 1
            return 0, json.dumps({"outputs": self.outputs})
        for step in cmd[1:]:
            self.steps.append(step)
            _o, name, kind, value = step.split(".", 3)
            for o in self.outputs:
                if o["name"] == name and kind == "hdrAndWcg":
                    o["hdr"] = o["wcg"] = value == "enable"
        return 0, ""

    def hdr_on(self) -> bool:
        return self.outputs[0]["hdr"] and self.outputs[0]["wcg"]


ks = FakeKscreen()
hdr.RUN = ks
hdr.REREAD_WAIT = 0


class GameMode:
    def __init__(self):
        self.on = False
        self.calls: list[bool] = []

    def is_on(self) -> bool:
        return self.on

    def set(self, on: bool) -> bool:
        self.calls.append(on)
        self.on = on
        return True


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


SESSION = TMP / "session.json"


def end(e, clock: Clock, still: dict | None = None) -> None:
    """The game(s) not in 'still' are gone, and stay gone past the grace time."""
    e.update(still or {})
    clock.now += gp.ENDING_GRACE + 1
    e.update(still or {})


def engine(gm: GameMode, clock: Clock, allowed=True):
    return gp.Engine(gm.is_on, gm.set, clock=clock, wall=lambda: 1.7e9 + clock.now, session=SESSION,
                     roots=[flat.parent], hdr_allowed=lambda: allowed)


HOI = gp.Game("steam:394360", "", "steam", {31})
CP = gp.Game("steam:1091420", "", "steam", {50})
gm, clock = GameMode(), Clock()
e = engine(gm, clock)
e.update({HOI.key: HOI})
check(gm.on and gm.calls == [True] and e.ours == HOI.key, "Automatic: game mode goes on when the game starts")
check(gp.load()["games"][HOI.key]["name"] == "Hearts of Iron IV", "the game is remembered with its Steam name")
clock.now += 3
e.update({})
check(gm.on, f"a game gone for less than {gp.ENDING_GRACE:g} s still runs (a launcher restarting it)")
clock.now += gp.ENDING_GRACE
e.update({})
check(not gm.on and gm.calls == [True, False] and e.ours is None and not SESSION.exists(),
      "the game ended: game mode goes off again")
log_text = Path(os.environ["BUGOS_GAMES_LOG"]).read_text()
check("game started: Hearts of Iron IV" in log_text and "game mode turned on" in log_text
      and "game ended: Hearts of Iron IV" in log_text, "every decision is in the journal")

gm, clock = GameMode(), Clock()
gm.on = True
e = engine(gm, clock)
e.update({HOI.key: HOI})
end(e, clock)
check(gm.on and gm.calls == [], "game mode turned on by you: a game leaves it on, also after it ends")


def names() -> dict[str, str]:
    return {k: g["name"] for k, g in gp.load()["games"].items() if k != HOI.key}


# The names in Recent games, with the processes in the order in which they appear.
clock, scanner = Clock(), gp.Scanner(PROC)
e = engine(GameMode(), clock)
proc(100, "legendary", EPIC)
proc(110, "gogdl", GOG)
proc(120, "timeout", windows(QUEST))
proc(130, "sh", in_steam(0x80000003))
proc(131, "sleep", in_steam(0x80000003))
proc(135, "chocolate-doom", in_steam(0x90000000))
proc(140, "legendary", {**EPIC, "HEROIC_APP_NAME": "Unknown1"})
e.update(scanner.scan()[0])
proc(101, "Control_DX12.ex", {**EPIC, **FROM_UMU})
proc(111, "witcher3.exe", GOG)
proc(121, "q.exe", windows(QUEST))
proc(132, "sleep", in_steam(0x80000001))         # the same Control, started in Steam
proc(141, "Cyberpunk2077.e", {**EPIC, "HEROIC_APP_NAME": "Unknown1"})   # the kernel keeps 15 characters
e.update(scanner.scan()[0])
check(names() == {"heroic:epic:Calluna": "Control", "heroic:gog:1207664643": "The Witcher 3: Wild Hunt",
                  "umu:Hollow-Quest": "Hollow Quest", TUX: "SuperTux", OWN: "Doom II",
                  "heroic:epic:Unknown1": "Cyberpunk2077"},
      f"Recent games: one entry per game, with its title; without one, its program and not a helper ({names()})")
for pid in (100, 101, 110, 111, 120, 121, 130, 131, 132, 135, 140, 141):
    gone(pid)
end(e, clock)
# Names that an earlier version remembered: a helper of the launcher.
data = gp.load()
data["games"] = {"heroic:epic:Calluna": {"name": "legendary", "game_mode": "on", "last": 5.0},
                 f"steam:{(0x80000002 << 32) | 0x02000000}": {"name": "sleep", "hdr": "on", "last": 4.0},
                 "umu:umu-default": {"name": "timeout", "last": 3.0}, "heroic:epic:Old": {"name": "legendary", "last": 2.0},
                 "steam:77": {"name": "Reaper", "last": 1.0}}
gp.save(data)
engine(GameMode(), Clock()).start()
now = gp.load()["games"]
check({k: g["name"] for k, g in now.items()} == {"heroic:epic:Calluna": "Control", "umu:Hollow-Quest": "Hollow Quest",
                                                 "steam:77": "Reaper"}
      and now["heroic:epic:Calluna"]["game_mode"] == "on" and now["umu:Hollow-Quest"]["hdr"] == "on",
      f"Recent games: a helper's name from before gets the game's title and keeps your choices; without a title it "
      f"goes ({ {k: g['name'] for k, g in now.items()} })")
gp.save({"auto": True, "games": {}})
gp.remember(HOI.key, "Hearts of Iron IV", "steam", 100.0)

gm, clock = GameMode(), Clock()
e = engine(gm, clock)
gp.set_choice(HOI.key, game_mode="off")
e.update({HOI.key: HOI})
check(not gm.on and gm.calls == [], "a game set to Off does not turn game mode on")
end(e, clock)
gp.set_auto(False)
gp.set_choice(HOI.key, game_mode="auto")
e.update({HOI.key: HOI})
check(not gm.on, "Turn on with games off: a game on Automatic leaves game mode off")
end(e, clock)
gp.set_choice(HOI.key, game_mode="on")
e.update({HOI.key: HOI})
check(gm.on, "Always on: game mode goes on even with Turn on with games off")
end(e, clock)
check(not gm.on, "Always on: and off again when the game ends")
gp.set_auto(True)
gp.set_choice(HOI.key, game_mode="auto")

gm, clock = GameMode(), Clock()
e = engine(gm, clock)
e.update({HOI.key: HOI})
gm.on = False                                   # turned off by hand in the quick menu
e.update({HOI.key: HOI})
e.update({HOI.key: HOI})
check(not gm.on and gm.calls == [True], "turned off by hand during the game: it stays off")
end(e, clock)
check(gm.calls == [True], "... and nothing is switched when that game ends")
e.update({HOI.key: HOI})
check(gm.on, "the next time the game starts, game mode goes on again")
end(e, clock)

gm, clock = GameMode(), Clock()
e = engine(gm, clock)
e.update({HOI.key: HOI})
e.update({HOI.key: HOI, CP.key: CP})
end(e, clock, {CP.key: CP})
check(gm.on and e.ours == CP.key, "two games: the first ends, game mode stays on for the second")
end(e, clock)
check(not gm.on and gm.calls == [True, False], "two games: off when the last one ends")

# HDR per game, on the real bugos_display_hdr with a fake kscreen-doctor.
gm, clock = GameMode(), Clock()
e = engine(gm, clock)
gp.set_choice(HOI.key, hdr="on")
e.update({HOI.key: HOI})
check(ks.hdr_on() and ks.steps == ["output.DP-1.hdrAndWcg.enable"],
      f"HDR On: the HDR screen gets HDR and wide colour gamut, as on Display ({ks.steps})")
check(json.loads(SESSION.read_text())["hdr_before"] == {"DP-1": False}, "HDR On: what it was is kept for a restart")
end(e, clock)
check(not ks.hdr_on() and ks.steps[-1] == "output.DP-1.hdrAndWcg.disable", "HDR On: back off when the game ends")
ks.outputs[0].update(hdr=True, wcg=True)
ks.steps.clear()
gp.set_choice(HOI.key, hdr="off")
e.update({HOI.key: HOI})
check(not ks.hdr_on(), "HDR Off: HDR goes off for the game")
ks.outputs[0].update(hdr=True, wcg=True)       # you turn it on again in Display while the game runs
end(e, clock)
check(ks.hdr_on() and ks.steps == ["output.DP-1.hdrAndWcg.disable"],
      "HDR Off: changed by hand during the game: it stays as you set it")
gp.set_choice(HOI.key, hdr="default")
e.update({HOI.key: HOI})
check(ks.steps == ["output.DP-1.hdrAndWcg.disable"], "HDR Default: the screens are left alone")
end(e, clock)
ks.outputs[0].update(hdr=False, wcg=False)
gp.set_choice(HOI.key, hdr="on")
e = engine(GameMode(), Clock(), allowed=False)
e.update({HOI.key: HOI})
check(not ks.hdr_on(), "HDR: not switched outside the desktop session (Console mode's gamescope does HDR itself)")
e.running.clear()
ks_sdr = FakeKscreen()
ks_sdr.outputs = [{"name": "HDMI-A-1", "connected": True, "enabled": True}]
hdr.RUN = ks_sdr
e = engine(GameMode(), Clock())
e.update({HOI.key: HOI})
check(ks_sdr.steps == [] and e.hdr_by is None, "HDR: a screen without HDR is left alone")
hdr.RUN = ks

# B369: the screen is off (or kscreen-doctor does not answer) as the game ends: it goes back when it is there again.
def plug(name: str, there: bool) -> None:
    """What the kernel says about a connector (/sys/class/drm)."""
    status = TMP / "sys" / "class" / "drm" / f"card1-{name}" / "status"
    status.parent.mkdir(parents=True, exist_ok=True)
    status.write_text("connected\n" if there else "disconnected\n")
    for o in ks.outputs:
        if o["name"] == name:
            o["connected"] = there


def leftover(how: str):
    """HOI turned HDR on; it ends while the screen cannot be put back."""
    ks.outputs[0].update(hdr=False, wcg=False)
    ks.steps.clear()
    clock = Clock()
    e = engine(GameMode(), clock)
    e.update({HOI.key: HOI})
    if how == "screen off":
        plug("DP-1", False)
    else:
        ks.answers = False
    return e, clock


def back() -> None:
    plug("DP-1", True)
    ks.answers = True


def games_log() -> list[str]:
    return Path(os.environ["BUGOS_GAMES_LOG"]).read_text().splitlines()


os.environ["BUGOS_SYS"] = str(TMP / "sys")
back()
seen = {}
for how, later in (("screen off", 3), ("no answer", 31)):
    e, clock = leftover(how)
    end(e, clock)
    kept = SESSION.exists()
    back()
    clock.now += later
    e.update({})
    seen[how] = (kept, ks.hdr_on(), SESSION.exists())
check(set(seen.values()) == {(True, False, False)},
      f"HDR On: the screen is off as the game ends: it goes back once the screen is there again ({seen})")
e, clock = leftover("no answer")
e.stop()
back()
e = engine(GameMode(), Clock())
e.start()
e.update({})
check(not ks.hdr_on() and not SESSION.exists(), "HDR On: signing out while the screen cannot be put back: the next sign-in does it")
e, clock = leftover("screen off")
end(e, clock)
ks.reads, lines = 0, len(games_log())
for _ in range(1200):
    clock.now += 3
    e.update({})
check(1 <= ks.reads <= 12 and len(games_log()) == lines,
      f"HDR On: a screen that stays off: kscreen-doctor is asked a few times an hour, without a line in the journal each time "
      f"({ks.reads} times, {len(games_log()) - lines} lines)")
back()
gp.remember(CP.key, "Cyberpunk 2077", "steam", 1.0)
gp.set_choice(CP.key, hdr="on")
e.update({CP.key: CP})
during = (ks.hdr_on(), e.hdr_by)
end(e, clock)
check(during == (True, CP.key) and not ks.hdr_on() and not SESSION.exists(),
      f"HDR On: another game with HDR starts before that: HDR is its own now, and goes back when it ends ({during})")
gp.set_choice(CP.key, hdr="default")

# The screen is known by KWin's own name for the monitor: it can come back on another connector, with another one in its place.
real_run, bi.draai = bi.draai, ks
ks.monitors.update({"DP-1": "11111111-aaaa", "HDMI-A-1": "22222222-bbbb"})
e, clock = leftover("screen off")
end(e, clock)
ks.monitors.update({"DP-1": "33333333-cccc", "HDMI-A-1": "11111111-aaaa"})
ks.outputs[0].update(hdr=True, wcg=True)                    # another HDR monitor, with HDR on by your own choice
ks.outputs[1].update(hdr=True, wcg=True)                    # the one of the game
back()
plug("HDMI-A-1", True)
clock.now += 3
e.update({})
check(ks.hdr_on() and not ks.outputs[1]["hdr"] and not SESSION.exists(),
      f"HDR On: the screen comes back on another connector: that one goes back, not the monitor that is in its place ({ks.steps})")
bi.draai = real_run
ks.outputs[0].update(hdr=False, wcg=False)
del ks.outputs[1]["hdr"], ks.outputs[1]["wcg"]

# A restart of the watcher: what the previous one turned on for a game that no longer runs goes back.
gm, clock = GameMode(), Clock()
e = engine(gm, clock)
e.update({HOI.key: HOI})
check(gm.on and ks.hdr_on(), "restart: a game turned game mode and HDR on")
e2 = engine(gm, Clock())
e2.start()
e2.update({})
check(not gm.on and not ks.hdr_on() and not SESSION.exists(),
      "restart: the new watcher puts game mode and HDR back when the game no longer runs")
gm, clock = GameMode(), Clock()
e = engine(gm, clock)
e.update({HOI.key: HOI})
e3 = engine(gm, clock)
e3.update({HOI.key: HOI})
check(gm.on and gm.calls == [True] and e3.ours == HOI.key, "restart: while the game still runs, it stays as it is")
end(e3, clock)
check(not gm.on and not ks.hdr_on(), "restart: and goes back when it ends")

# A choice changed in Settings while the game runs.
gm, clock = GameMode(), Clock()
gp.set_choice(HOI.key, game_mode="auto", hdr="default")
e = engine(gm, clock)
e.update({HOI.key: HOI})
gp.set_choice(HOI.key, game_mode="off")
e.profiles_changed()
check(not gm.on, "Settings: Off while the game runs turns game mode off at once")
gp.set_choice(HOI.key, game_mode="on", hdr="on")
e.profiles_changed()
check(gm.on and ks.hdr_on(), "Settings: Always on and HDR On while the game runs apply at once")
gp.set_choice(HOI.key, hdr="default")
e.profiles_changed()
check(not ks.hdr_on(), "Settings: HDR back to Default puts the screen back at once")
gm.on = False                                   # turned off by hand; then the file changes for another reason
gp.remember("steam:7", "Other", "steam", 1.0)
e.update({HOI.key: HOI})
e.profiles_changed()
check(not gm.on, "Settings: a change that is not this game's choice does not turn game mode back on")
e.stop()
end(e, clock)
gp.set_choice(HOI.key, game_mode="auto", hdr="default")

# --------------------------------------------------------------------------- 4. the watcher on its own bus ---


def gi_python() -> str | None:
    for py in (os.environ.get("BUGOS_GI_PYTHON"), sys.executable, "/usr/bin/python3", "/usr/bin/python3.12"):
        if not py or not Path(py).exists():
            continue
        r = subprocess.run([py, "-c", "import gi; gi.require_version('Gio', '2.0'); from gi.repository import Gio"],
                           capture_output=True, check=False)
        if r.returncode == 0:
            return py
    return None


py = gi_python()
if py is None or not shutil.which("dbus-run-session"):
    check(False, f"the watcher test needs python3-gi and dbus-run-session (python with gi: {py})")
else:
    W = TMP / "watch"
    (W / "bin").mkdir(parents=True)
    home = W / "home"
    config = home / ".config"
    (config / "bugos").mkdir(parents=True)
    marker = config / "bugos" / "spelmodus-aan"
    fake_gm = W / "bin" / "bugos-game-mode"
    fake_gm.write_text(f'#!/bin/sh\necho "$1" >>"{W}/game-mode.log"\n'
                       f'if [ "$1" = aan ]; then touch "{marker}"; else rm -f "{marker}"; fi\n')
    fake_gm.chmod(0o755)
    state = W / "kscreen.json"
    state.write_text(json.dumps({"outputs": [{"name": "DP-1", "connected": True, "enabled": True, "hdr": False,
                                              "wcg": False, "sdr-brightness": 200}]}))
    fake_ks = W / "bin" / "kscreen-doctor"
    fake_ks.write_text(f"""#!{sys.executable}
import json, os, sys
p = "{state}"
d = json.load(open(p))
if sys.argv[1:] == ["-j"]:
    print(json.dumps(d))
    sys.exit(0)
for step in sys.argv[1:]:
    _o, name, kind, value = step.split(".", 3)
    for o in d["outputs"]:
        if o["name"] == name and kind == "hdrAndWcg":
            o["hdr"] = o["wcg"] = value == "enable"
    open("{W}/kscreen.log", "a").write(step + "\\n")
open(p + ".new", "w").write(json.dumps(d))   # the test reads it all the time: never half a file
os.replace(p + ".new", p)
""")
    fake_ks.chmod(0o755)
    wproc = W / "proc"
    wproc.mkdir()
    (config / "bugos" / "game-profiles.json").write_text(json.dumps(
        {"auto": True, "games": {"steam:394360": {"name": "Hearts of Iron IV", "game_mode": "auto", "hdr": "on"}}}))
    env = {**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(config), "BUGOS_PROC": str(wproc),
           "BUGOS_GAME_MODE_CMD": str(fake_gm), "PATH": f"{W / 'bin'}:{os.environ.get('PATH', '')}",
           "BUGOS_PYTHON": str(PY), "BUGOS_GAME_WATCH_BUSY": "0.3", "BUGOS_GAME_WATCH_IDLE": "0.3",
           "BUGOS_GAME_GRACE": "1", "BUGOS_GAMES_LOG": str(W / "games.log"), "XDG_CURRENT_DESKTOP": "KDE",
           "G_ENABLE_DIAGNOSTIC": "1"}
    env.pop("BUGOS_DISPLAY_LOG", None)
    child = subprocess.Popen(["dbus-run-session", "--", py, str(WATCH)], env=env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.PIPE, text=True, start_new_session=True)

    def wait_for(what, seconds: float = 15) -> bool:
        end = time.time() + seconds
        while time.time() < end:
            if what():
                return True
            time.sleep(0.1)
        return False

    def wproc_add(pid: int, env_vars: dict[str, str]) -> None:
        d = wproc / str(pid)
        d.mkdir()
        (d / "comm").write_text("hoi4\n")
        (d / "environ").write_bytes(b"".join(f"{k}={v}".encode() + b"\0" for k, v in env_vars.items()))

    try:
        time.sleep(1.0)
        wproc_add(4242, {"SteamAppId": "394360"})
        check(wait_for(marker.exists), "watcher: a Steam game starts, game mode goes on (bugos-game-mode aan)")
        check(wait_for(lambda: json.loads(state.read_text())["outputs"][0]["hdr"]),
              "watcher: the game's HDR On turns HDR on (kscreen-doctor output.DP-1.hdrAndWcg.enable)")
        shutil.rmtree(wproc / "4242")
        check(wait_for(lambda: not marker.exists()), "watcher: the game ends, game mode goes off (bugos-game-mode uit)")
        check(wait_for(lambda: not json.loads(state.read_text())["outputs"][0]["hdr"]),
              "watcher: and HDR is back off")
        wlog = (W / "games.log").read_text() if (W / "games.log").exists() else ""
        check("game started: Hearts of Iron IV" in wlog and "game ended" in wlog and "/proc only" in wlog,
              "watcher: the journal says what happened (and that this bus has no systemd user manager)")
    finally:
        os.killpg(child.pid, 15)
        try:
            _out, err = child.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, 9)
            _out, err = child.communicate()
    check("Traceback" not in (err or ""), f"watcher: no Python error ({(err or '').strip()[-300:]})")
    check("deprecated" not in (err or ""), "watcher: no warning in the journal about an old name of GLib (B390)")

# --------------------------------------------------------------------------------- 5. the unit and the image ---
unit = (ROOT / "system_files/usr/lib/systemd/user/bugos-game-watch.service").read_text()
build = (ROOT / "build_files/build.sh").read_text()
check("ExecStart=/usr/libexec/bugos-game-watch" in unit and "WantedBy=graphical-session.target" in unit
      and "PartOf=graphical-session.target" in unit and "systemctl --global enable bugos-game-watch.service" in build,
      "the user service starts with every desktop session (enabled for every user in build.sh)")
check(os.access(WATCH, os.X_OK), "bugos-game-watch is executable")
check("GLib.unix_signal_add" not in WATCH.read_text(), "bugos-game-watch: GLib 2.88 writes a warning for this old name (B390)")
if shutil.which("systemd-analyze"):
    r = subprocess.run(["systemd-analyze", "verify", "--user", "--man=no",
                        str(ROOT / "system_files/usr/lib/systemd/user/bugos-game-watch.service")],
                       capture_output=True, text=True, check=False)
    bad = [line for line in (r.stderr or "").splitlines() if "bugos-game-watch.service" in line
           and "Command /usr/libexec/bugos-game-watch is not executable" not in line
           and "No such file" not in line]
    check(not bad, f"systemd-analyze verify: no complaints about the unit ({bad[:2]})")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("All game profile checks passed." if not failures else f"{failures} check(s) FAILED.")
sys.exit(1 if failures else 0)
