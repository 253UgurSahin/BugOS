#!/usr/bin/env python3
"""Tests for Add my other games to Steam (bugos_steam_shortcuts and /usr/libexec/bugos-steam-shortcuts).

  * binary VDF: every value type round-trips byte for byte, a real-shaped shortcuts.vdf too; broken files are refused;
  * merge: the user's own shortcuts stay exactly as they were and where they were, BugOS's are updated in place,
    gone games are removed, a game whose app id is the user's is skipped;
  * the games: Heroic (Epic, GOG, Amazon, sideloaded), Lutris (pga.db), Windows games of bugos-exe --game and Flatpak
    games, from fake folders; launchers and installers are left out;
  * apply: nothing is written while Steam runs (a fake /proc), each Steam account gets the shortcuts, art only from
    local files and never over a picture that is there, the Flatpak's entries go through the launch bridge;
  * a change while Steam runs: one user unit sleeps until Steam has closed, then does it and ends;
  * the bridge: only an app id BugOS added starts a game; anything else in the folder is removed; Stop in Steam ends the
    game with everything it started, and a request has a number that never comes back;
  * the Flatpak override: added once, and only BugOS's entry taken out again.

Nothing on the computer changes: everything happens in a temporary HOME.
Usage:  python3 tools/test_steam_shortcuts.py
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BACKEND = ROOT / "system_files" / "usr" / "libexec" / "bugos-steam-shortcuts"
sys.path.insert(0, str(PY))
TMP = Path(tempfile.mkdtemp(prefix="bugos-steam-shortcuts-"))
HOME = TMP / "home"
HOME.mkdir()
for var in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
    os.environ.pop(var, None)
os.environ.update(HOME=str(HOME), XDG_RUNTIME_DIR=str(TMP / "run"), BUGOS_PROC=str(TMP / "proc"),
                  BUGOS_FLATPAK_SYSTEM=str(TMP / "system-flatpak"), BUGOS_STEAM_SHORTCUTS_LOG=str(TMP / "log"),
                  BUGOS_PYTHON=str(PY), PATH=f"{TMP / 'bin'}:{os.environ.get('PATH', '')}")
(TMP / "run").mkdir(mode=0o700)
(TMP / "proc").mkdir()
(TMP / "bin").mkdir()
sys.dont_write_bytecode = True

import bugos_steam_shortcuts as ss  # noqa: E402

# flatpak and systemctl are not run for real (the image has both): record what would run.
RAN: list[tuple] = []
ss._run = lambda *cmd, timeout=20: (RAN.append(cmd), (0, ""))[1]

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


# ------------------------------------------------------------------------------------------------- VDF ---
sample = {"shortcuts": {
    "0": {"appid": -1234567, "AppName": "Héroes ☃", "Exe": '"/usr/bin/foo"', "StartDir": '"/home/x"',
          "icon": "", "ShortcutPath": "", "LaunchOptions": "--fast", "IsHidden": 0, "AllowDesktopConfig": 1,
          "AllowOverlay": 1, "OpenVR": 0, "Devkit": 0, "DevkitGameID": "", "DevkitOverrideAppID": 0,
          "LastPlayTime": 1700000000, "FlatpakAppID": "", "tags": {"0": "Favorites", "1": "Retro"}},
    "1": {"appid": 2**31 + 5, "AppName": "Other", "f": ss.Float32(1.5), "p": ss.Pointer(7), "c": ss.Color(-1),
          "big": ss.UInt64(2**63 + 3), "neg": ss.Int64(-5), "w": ss.WString("wide ünïcode"), "tags": {}},
}}
blob = ss.dumps(sample)
back = ss.loads(blob)
check(ss.dumps(back) == blob, "vdf: dumps(loads(x)) is the same bytes for every value type")
check(back["shortcuts"]["0"]["AppName"] == "Héroes ☃" and back["shortcuts"]["0"]["tags"] == {"0": "Favorites", "1": "Retro"}
      and isinstance(back["shortcuts"]["1"]["f"], ss.Float32) and back["shortcuts"]["1"]["big"] == 2**63 + 3
      and isinstance(back["shortcuts"]["1"]["w"], ss.WString) and back["shortcuts"]["1"]["neg"] == -5,
      "vdf: names, nested maps and typed values come back with their type")
check(back["shortcuts"]["1"]["appid"] == 2**31 + 5 - 2**32 and ss.entry_appid(back["shortcuts"]["1"]) == 2**31 + 5,
      "vdf: an app id with the top bit set is stored as Steam's signed int32 and read back unsigned")
check(list(back["shortcuts"]["0"]) == list(sample["shortcuts"]["0"]), "vdf: the order of keys is kept")
# The bytes of a minimal file, as Steam writes it.
check(ss.dumps({"shortcuts": {}}) == b"\x00shortcuts\x00\x08\x08", "vdf: an empty shortcuts.vdf is 00 'shortcuts' 08 08")
check(ss.dumps({"shortcuts": {"0": {"appid": 1}}}) ==
      b"\x00shortcuts\x00\x000\x00\x02appid\x00\x01\x00\x00\x00\x08\x08\x08", "vdf: an int32 field, byte for byte")
for bad, why in ((blob[:-1], "a file cut short"), (blob + b"\x00", "bytes after the end"),
                 (b"\x00shortcuts\x00\x09x\x00\x08\x08", "an unknown type"),
                 (b"\x00a\x00\x08\x00a\x00\x08\x08", "a key twice")):
    try:
        ss.loads(bad)
        check(False, f"vdf: refuses {why}")
    except ss.VdfError:
        check(True, f"vdf: refuses {why}")

# --------------------------------------------------------------------------------------------- merge ---
user_a = {"appid": ss.signed32(0x9000_0001), "AppName": "My emulator", "Exe": '"/usr/bin/emu"', "tags": {"0": "Retro"}}
user_b = {"appid": ss.signed32(0x9000_0002), "AppName": "Script", "Exe": '"/bin/x"', "LaunchOptions": "-q"}
g1 = ss.Game("lutris:1", "Celeste", "lutris", ["lutris", "lutris:rungameid/1"], "/games/celeste")
g2 = ss.Game("flatpak:org.example.Game", "Example", "flatpak", ["flatpak", "run", "org.example.Game"])
old_g1 = ss.make_entry(g1, "rpm")
old_g1["IsHidden"] = 1
old_g1["LastPlayTime"] = 42
gone = ss.Game("lutris:9", "Removed game", "lutris", ["lutris", "lutris:rungameid/9"])
current = [user_a, old_g1, user_b, ss.make_entry(gone, "rpm")]
new, ours = ss.merge(current, [g1, g2], {g1.appid, gone.appid}, "rpm")
check(new[0] is user_a and new[2] is user_b and new[0] == {"appid": ss.signed32(0x9000_0001), "AppName": "My emulator",
                                                           "Exe": '"/usr/bin/emu"', "tags": {"0": "Retro"}},
      "merge: your own shortcuts are the same objects, unchanged, in the same place")
check(ss.entry_appid(new[1]) == g1.appid and new[1]["IsHidden"] == 1 and new[1]["LastPlayTime"] == 42,
      "merge: BugOS's entry is updated in place and keeps what Steam or you set (hidden, last played)")
check(ss.entry_appid(new[3]) == g2.appid and len(new) == 4 and ours == {g1.appid, g2.appid},
      "merge: a new game is added at the end, a gone game's entry is removed")
clash = ss.Game("x", "Clash", "flatpak", ["flatpak", "run", "x"])
user_clash = {"appid": ss.signed32(clash.appid), "AppName": "Mine"}
new, ours = ss.merge([user_clash], [clash], set(), "rpm")
check(new == [user_clash] and not ours, "merge: a game whose app id is already your own shortcut is not added")
e = ss.make_entry(g1, "rpm")
check(e["Exe"] == '"lutris"' and e["LaunchOptions"] == "lutris:rungameid/1" and e["StartDir"] == '"/games/celeste"'
      and e["AllowOverlay"] == 1 and ss.entry_appid(e) == g1.appid and g1.appid & 0x80000000,
      "entry (rpm Steam): the launch command runs on the host, quoted as Steam does")
e = ss.make_entry(g1, "flatpak")
check(e["Exe"] == '"/bin/sh"' and e["LaunchOptions"].endswith(f" bugos {g1.appid}") and "%" not in e["LaunchOptions"]
      and "bugos-games" in e["LaunchOptions"] and "lutris" not in e["LaunchOptions"],
      "entry (Steam Flatpak): asks the host through the launch folder, by app id only; no % for Steam to expand")
check(g1.appid == ss.Game("lutris:1", "Celeste", "lutris", ["other"]).appid != g2.appid,
      "app id: stable for the same game, different per game")

# Run the Flatpak's launch script for real, with a fake host that answers: it writes the request and ends with done/.
run = Path(os.environ["XDG_RUNTIME_DIR"]) / "bugos-games"
(run / "requests").mkdir(parents=True)
(run / "done").mkdir()
script = subprocess.Popen(["/bin/sh", "-c", ss.SANDBOX_SCRIPT, "bugos", "12345"])
import time  # noqa: E402
for _ in range(50):
    reqs = list((run / "requests").glob("req-*"))
    if reqs:
        break
    time.sleep(0.1)
check(len(reqs) == 1 and reqs[0].read_text().strip() == "12345", "launch script: writes the app id to requests/")
check(len(reqs) == 1 and len(reqs[0].name) > 30 and str(script.pid) not in reqs[0].name.split("-"),
      f"launch script: its number is not one that comes back, such as its process number ({[r.name for r in reqs]})")
taken = ss.take_requests()
check(taken == [(reqs[0].name[4:], 12345)] and not any((run / "requests").iterdir()),
      "bridge: takes the request and empties the folder")
ss.mark_done(taken[0][0])
try:
    script.wait(timeout=10)
    check(script.returncode == 0 and not any((run / "done").iterdir()), "launch script: ends when the host says done")
except subprocess.TimeoutExpired:
    script.kill()
    check(False, "launch script: ends when the host says done")
# Junk in the folder (a symlink, a folder, a bad name, not a number) is removed and starts nothing.
(run / "requests" / "req-1").write_text("rm -rf /")
(run / "requests" / "evil").symlink_to("/etc/passwd")
(run / "requests" / "req-2").mkdir()
(run / "requests" / "req-3").symlink_to(HOME / "secret")
(HOME / "secret").write_text("777")
check(ss.take_requests() == [] and not any((run / "requests").iterdir()) and (HOME / "secret").exists(),
      "bridge: text, symlinks and folders are removed and start nothing; a symlink is never followed")

# ---------------------------------------------------------------------------------------------- games ---
heroic = HOME / ".config/heroic"
(heroic / "legendaryConfig/legendary").mkdir(parents=True)
(heroic / "legendaryConfig/legendary/installed.json").write_text(json.dumps({
    "Fortnite": {"title": "Fortnite", "install_path": "/g/fn", "is_dlc": False},
    "DLC1": {"title": "Some DLC", "install_path": "/g/dlc", "is_dlc": True}}))
(heroic / "gog_store").mkdir()
(heroic / "gog_store/installed.json").write_text(json.dumps({"installed": [{"appName": "1207", "install_path": "/g/witcher"}]}))
(heroic / "store_cache").mkdir()
(heroic / "store_cache/gog_library.json").write_text(json.dumps({"games": [{"app_name": "1207", "title": "The Witcher"}]}))
(heroic / "nile_config/nile").mkdir(parents=True)
(heroic / "nile_config/nile/installed.json").write_text(json.dumps([{"id": "amzn1", "path": "/g/Amazon Game"}]))
(heroic / "icons").mkdir()
(heroic / "icons/Fortnite.png").write_bytes(b"\x89PNG fake")
lutris = HOME / ".local/share/lutris"
lutris.mkdir(parents=True)
db = sqlite3.connect(lutris / "pga.db")
db.execute("CREATE TABLE games (id INTEGER, name TEXT, slug TEXT, runner TEXT, installed INTEGER, directory TEXT)")
db.executemany("INSERT INTO games VALUES (?,?,?,?,?,?)", [(3, "Celeste", "celeste", "linux", 1, "/g/celeste"),
                                                          (4, "Not installed", "nope", "wine", 0, "")])
db.commit()
db.close()
(lutris / "coverart").mkdir()
(lutris / "coverart/celeste.jpg").write_bytes(b"\xff\xd8 jpeg cover")
(lutris / "banners").mkdir()
(lutris / "banners/celeste.jpg").write_bytes(b"\xff\xd8 jpeg banner")
games_dir = HOME / "Games/Tomb"
(games_dir / "drive_c").mkdir(parents=True)
(games_dir / "tomb.exe").write_text("MZ")
(games_dir / "setup.exe").write_text("MZ")
(HOME / ".local/share/bugos").mkdir(parents=True)
(HOME / ".local/share/bugos/games.list").write_text(f"{games_dir / 'tomb.exe'}\t{games_dir}\n"
                                                    f"{games_dir / 'setup.exe'}\t{games_dir}\n/gone/x.exe\t/gone\n")
fp = HOME / ".local/share/flatpak"
for app_id, cats, extra in (("org.supertux.SuperTux", "Game;ArcadeGame;", ""), ("com.valvesoftware.Steam", "Game;", ""),
                            ("org.kde.kate", "Utility;", ""), ("org.hidden.Game", "Game;", "NoDisplay=true\n")):
    (fp / "app" / app_id / "current").mkdir(parents=True)
    (fp / "exports/share/applications").mkdir(parents=True, exist_ok=True)
    (fp / "exports/share/applications" / f"{app_id}.desktop").write_text(
        f"[Desktop Entry]\nType=Application\nName={app_id.split('.')[-1]}\nCategories={cats}\n{extra}"
        "[Desktop Action x]\nName=Other\n")
(fp / "exports/share/icons/hicolor/128x128/apps").mkdir(parents=True)
(fp / "exports/share/icons/hicolor/128x128/apps/org.supertux.SuperTux.png").write_bytes(b"\x89PNG tux")
(TMP / "bin" / "lutris").write_text("#!/bin/sh\nexit 0\n")
(TMP / "bin" / "lutris").chmod(0o755)

found = {g.key: g for g in ss.find_games()}
check(set(found) == {"heroic:legendary:Fortnite", "heroic:gog:1207", "heroic:nile:amzn1", "lutris:3",
                     f"windows:{games_dir / 'tomb.exe'}", "flatpak:org.supertux.SuperTux"},
      f"games: Heroic (Epic, GOG, Amazon), Lutris, the BugOS Windows game and the Flatpak game; no DLC, installer, "
      f"uninstalled game, Steam itself, non-game or hidden app ({sorted(found)})")
check(found["heroic:gog:1207"].name == "The Witcher" and found["heroic:nile:amzn1"].name == "Amazon Game"
      and found["heroic:legendary:Fortnite"].command[-1] == "heroic://launch/legendary/Fortnite"
      and found["heroic:legendary:Fortnite"].icon.endswith("icons/Fortnite.png"),
      "games: Heroic names from its library cache (else the folder), launched with heroic://launch, its local icon")
cel = found["lutris:3"]
check(cel.command[-1] == "lutris:rungameid/3" and cel.cover.endswith("coverart/celeste.jpg")
      and cel.banner.endswith("banners/celeste.jpg"), "games: Lutris by game id, with its local cover and banner")
tomb = found[f"windows:{games_dir / 'tomb.exe'}"]
check(tomb.name == "Tomb" and tomb.command[1:] == ["--game", str(games_dir / "tomb.exe")] and tomb.start_dir == str(games_dir),
      "games: a Windows game of bugos-exe --game, named after its game folder, started with bugos-exe --game")
tux = found["flatpak:org.supertux.SuperTux"]
check(tux.command == ["flatpak", "run", "org.supertux.SuperTux"] and tux.icon.endswith("org.supertux.SuperTux.png"),
      "games: a Flatpak game with flatpak run and its exported icon")

# ---------------------------------------------------------------------------------------------- apply ---
steam_flat = HOME / ".var/app/com.valvesoftware.Steam/.local/share/Steam"
acct = steam_flat / "userdata/1234/config"
acct.mkdir(parents=True)
(steam_flat / "userdata/0/config").mkdir(parents=True)
acct2 = steam_flat / "userdata/5678/config"
acct2.mkdir(parents=True)
own = {"shortcuts": {"0": user_a, "1": user_b}}
(acct / "shortcuts.vdf").write_bytes(ss.dumps(own))
before = (acct / "shortcuts.vdf").read_bytes()
(acct / "grid").mkdir()
(acct / "grid" / f"{cel.appid}p.png").write_bytes(b"the user's own cover")   # never replaced

# Steam runs: nothing is written, the sync waits.
(TMP / "proc/4242").mkdir()
(TMP / "proc/4242/comm").write_text("steam\n")
check(ss.steam_running(), "Steam running: seen in /proc (a process called steam of this user)")
r = ss.set_enabled(True)
check(r.ok and r.waiting and (acct / "shortcuts.vdf").read_bytes() == before and ss.load_state().pending,
      "while Steam runs nothing is written; the sync waits for Steam to close")
WAIT_UNIT = "bugos-steam-shortcuts-wait.service"
check(("systemctl", "--user", "start", "--no-block", WAIT_UNIT) in RAN,
      "while Steam runs: the unit that waits for it is started (one unit, so never two of them)")
check(("flatpak", "override", "--user", f"--filesystem={ss.OVERRIDE}", ss.STEAM_ID) in RAN
      and ("systemctl", "--user", "start", "bugos-steam-games.path") in RAN and ss.load_state().override_added,
      "on with the Steam Flatpak: the launch folder is shared with it and the bridge's path unit starts")
(TMP / "proc/4242/comm").write_text("bash\n")
r = ss.sync()
data = ss.loads((acct / "shortcuts.vdf").read_bytes())
items = ss.entries(data)
check(r.ok and r.count == 6 and len(items) == 8 and items[0] == user_a and items[1] == user_b,
      f"sync: six BugOS shortcuts after your two, which are unchanged ({r.count}, {len(items)})")
check((acct.with_name("config") / "shortcuts.vdf.bugos-backup").read_bytes() == before,
      "sync: a backup of your shortcuts.vdf is made once before the first change")
check(len(ss.entries(ss.loads((acct2 / "shortcuts.vdf").read_bytes()))) == 6
      and not (steam_flat / "userdata/0/config/shortcuts.vdf").exists(),
      "sync: every Steam account on this PC gets them, the anonymous account 0 not")
byname = {e["AppName"]: e for e in items}
check(all(e["Exe"] == '"/bin/sh"' for e in items[2:]), "Steam Flatpak: every BugOS shortcut goes through the bridge")
check((acct / "grid" / f"{cel.appid}p.png").read_bytes() == b"the user's own cover"
      and not (acct / "grid" / f"{cel.appid}p.jpg").exists()
      and (acct / "grid" / f"{cel.appid}.jpg").read_bytes() == b"\xff\xd8 jpeg banner",
      "art: Lutris's local banner copied; your own cover is never replaced")
check(byname["SuperTux"]["icon"] == str(HOME / ".local/share/Steam/userdata/1234/config/grid" / f"{tux.appid}_icon.png")
      and (acct / "grid" / f"{tux.appid}_icon.png").read_bytes() == b"\x89PNG tux",
      "art: the Flatpak's icon is copied into Steam's grid and named the way the sandbox sees it")
state = ss.load_state()
check(not state.pending and ss.game_for(tux.appid)["command"] == ["flatpak", "run", "org.supertux.SuperTux"]
      and ss.game_for(0x9000_0001) is None, "state: the bridge knows BugOS's games, and only those")
# Steam rewrote the file in between (a new shortcut of yours, a different order, a hidden BugOS game): kept.
items = ss.entries(ss.loads((acct / "shortcuts.vdf").read_bytes()))
user_c = {"appid": ss.signed32(0x9000_0003), "AppName": "Added in Steam", "Exe": '"/x"'}
items[2]["IsHidden"] = 1
hidden_id = ss.entry_appid(items[2])
items = [items[3], user_c] + items[:3] + items[4:]
(acct / "shortcuts.vdf").write_bytes(ss.dumps(ss.with_entries({"shortcuts": {}}, items)))
(fp / "app/org.supertux.SuperTux").rename(fp / "app/removed")    # uninstalled
again = ss.entries(ss.loads((acct / "shortcuts.vdf").read_bytes()))
r = ss.sync()
after = ss.entries(ss.loads((acct / "shortcuts.vdf").read_bytes()))
names = [e["AppName"] for e in after]
check(r.count == 5 and "SuperTux" not in names and user_c in after and user_a in after and user_b in after
      and next(e for e in after if ss.entry_appid(e) == hidden_id)["IsHidden"] == 1
      and names.index("Added in Steam") == 1,
      f"sync again: an uninstalled game leaves, your new shortcut and the order Steam keeps stay ({names})")
check(not (acct / "grid" / f"{tux.appid}_icon.png").exists(), "art: BugOS's picture of a removed game goes with it")
# Turn off: only BugOS's entries leave.
r = ss.set_enabled(False)
after = ss.entries(ss.loads((acct / "shortcuts.vdf").read_bytes()))
check(r.ok and r.count == 0 and after == [user_c, user_a, user_b] and (acct / "grid" / f"{cel.appid}p.png").exists()
      and not (acct / "grid" / f"{cel.appid}.jpg").exists(),
      "off: every BugOS shortcut and picture is removed, yours stay as they are")

# ------------------------------------------------------------------------------- a change while Steam runs ---
# The real 'bugos-steam-shortcuts wait' (what the unit runs), with a real process for Steam and its name in the fake /proc.
for tool in ("systemctl", "flatpak"):      # the backend as a program of its own runs these: only write down what
    (TMP / "bin" / tool).write_text(f'#!/bin/sh\necho "{tool} $*" >>"{TMP}/tools.log"\n')
    (TMP / "bin" / tool).chmod(0o755)


class FakeSteam:
    def __init__(self) -> None:
        self.process = subprocess.Popen(["sleep", "60"])
        self.entry = TMP / "proc" / str(self.process.pid)
        self.entry.mkdir()
        (self.entry / "comm").write_text("steam\n")

    def close(self) -> None:
        (self.entry / "comm").unlink()
        self.entry.rmdir()
        self.process.kill()
        self.process.wait()


def wait_command():
    return subprocess.Popen([sys.executable, str(BACKEND), "wait"], env=dict(os.environ, BUGOS_STEAM_WAIT="1.5"),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ended(process, seconds: float) -> bool:
    try:
        return process.wait(seconds) == 0
    except subprocess.TimeoutExpired:
        return False


def own_and_bugos() -> tuple[int, int]:
    now = ss.entries(ss.loads((acct / "shortcuts.vdf").read_bytes()))
    return sum(e in (user_a, user_b, user_c) for e in now), sum(e not in (user_a, user_b, user_c) for e in now)


def cpu_ticks(pid: int) -> int:
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return int(fields[11]) + int(fields[12])


steam = FakeSteam()
RAN.clear()
r = ss.set_enabled(False)
check(r.ok and not r.waiting and not ss.load_state().pending and not any(WAIT_UNIT in c for c in RAN),
      "off while Steam runs, with nothing of BugOS's in Steam: there is nothing to wait for")
r = ss.set_enabled(True)
waiter = wait_command()
time.sleep(2)
ticks = cpu_ticks(waiter.pid) if waiter.poll() is None else -1
time.sleep(2)
check(r.waiting and waiter.poll() is None and cpu_ticks(waiter.pid) == ticks and own_and_bugos() == (3, 0),
      f"wait: sleeps while Steam runs, without using the processor, and writes nothing ({own_and_bugos()})")
steam.close()
steam = FakeSteam()                          # an update of Steam: it starts again by itself
check(not ended(waiter, 3) and own_and_bugos() == (3, 0), "wait: a Steam that starts again at once is still running")
steam.close()
check(ended(waiter, 15) and own_and_bugos() == (3, 5) and not ss.load_state().pending,
      f"wait: Steam closed: the games are in its list, and the program ends ({own_and_bugos()})")
steam = FakeSteam()
r = ss.set_enabled(False)
st = ss.status()
check(r.ok and r.waiting and not st["on"] and st["pending"] and st["count"] == 5 and own_and_bugos() == (3, 5),
      f"off while Steam runs: the games are still in Steam, and Settings can say so ({st})")
waiter = wait_command()
time.sleep(1)
steam.close()
check(ended(waiter, 15) and own_and_bugos() == (3, 0) and not ss.load_state().pending and not ss.load_state().override_added,
      f"off: they leave Steam when it closes, and the shared folder goes too ({own_and_bugos()})")
check("systemctl --user stop bugos-steam-games.path" in (TMP / "tools.log").read_text().splitlines(),
      "off: and nothing listens for game requests any more")
# A file BugOS cannot read is left alone.
(acct / "shortcuts.vdf").write_bytes(b"\x00shortcuts\x00\x09junk")
r = ss.set_enabled(True)
check(not r.ok and (acct / "shortcuts.vdf").read_bytes() == b"\x00shortcuts\x00\x09junk",
      "a shortcuts.vdf BugOS cannot read is never overwritten (and the action says it failed)")
(acct / "shortcuts.vdf").unlink()
ss.set_enabled(False)

# rpm Steam: direct host commands, the host's icon path.
for p in (HOME / ".var",):
    import shutil  # noqa: E402
    shutil.rmtree(p)
rpm = HOME / ".local/share/Steam/userdata/42/config"
rpm.mkdir(parents=True)
r = ss.set_enabled(True)
items = ss.entries(ss.loads((rpm / "shortcuts.vdf").read_bytes()))
cel_e = next(e for e in items if e["AppName"] == "Celeste")
check(r.ok and cel_e["Exe"] == f'"{TMP / "bin" / "lutris"}"' and cel_e["LaunchOptions"] == "lutris:rungameid/3",
      "rpm Steam: the shortcut runs the launcher on the host directly")
ss.set_enabled(False)

# ------------------------------------------------------------------------------------------- override ---
calls: list[tuple] = []
ov = ss.override_file()
ov.parent.mkdir(parents=True, exist_ok=True)
ov.write_text("[Context]\nfilesystems=xdg-music:ro;\n\n[Environment]\nFOO=1\n")


def fake_run(*cmd, timeout=20):
    calls.append(cmd)
    ov.write_text(f"[Context]\nfilesystems=xdg-music:ro;{ss.OVERRIDE};\n\n[Environment]\nFOO=1\n")
    return 0, ""


check(ss.add_override(run=fake_run) and calls == [("flatpak", "override", "--user", f"--filesystem={ss.OVERRIDE}",
                                                   ss.STEAM_ID)], "override: the launch folder is shared with flatpak override --user")
check(not ss.add_override(run=fake_run) and len(calls) == 1, "override: not added twice")
ss.remove_override()
check(ov.read_text() == "[Context]\nfilesystems=xdg-music:ro;\n\n[Environment]\nFOO=1\n",
      "override: only BugOS's entry is taken out; your other overrides stay")

# ----------------------------------------------------------------------------------------- backend CLI ---
env = dict(os.environ)
out = subprocess.run([sys.executable, str(BACKEND), "status"], capture_output=True, text=True, env=env, timeout=60)
try:
    st = json.loads(out.stdout)
except ValueError:
    st = {}
check(out.returncode == 0 and set(st) == {"on", "count", "pending", "steam"}, f"backend: status as JSON ({out.stdout!r})")
out = subprocess.run([sys.executable, str(BACKEND), "nonsense"], capture_output=True, text=True, env=env, timeout=60)
check(out.returncode == 2, "backend: an unknown command is refused")
# The bridge starts nothing for an app id that is not BugOS's, and tells the script it is done.
(run / "requests" / "req-77").write_text("123\n")
out = subprocess.run([sys.executable, str(BACKEND), "bridge"], capture_output=True, text=True, env=env, timeout=60)
check(out.returncode == 0 and (run / "done" / "req-77").exists() and not any((run / "requests").iterdir()),
      "backend bridge: an unknown app id starts nothing and ends the waiting shortcut")

# Stop in Steam: Steam ends the launch script (here with SIGKILL, so it cannot say anything), and the desktop then ends
# the game. The real script and the real backend; systemd-run is a stand-in that starts the command on its own. The game
# has a helper in a session of its own that does not listen to SIGTERM, as a hanging game has.
(TMP / "bin" / "systemd-run").write_text(f'''#!/bin/bash
echo "systemd-run $*" >>"{TMP}/tools.log"
while [ "$1" != -- ]; do shift; done; shift
setsid "$@" >/dev/null 2>&1 </dev/null &
''')
(TMP / "bin" / "my-game").write_text(f'''#!/bin/bash
setsid bash -c 'trap "" TERM; echo $$ >"{TMP}/game.pids"; exec sleep 60' &
trap 'echo asked >>"{TMP}/game.log"; exit 0' TERM
while [ ! -s "{TMP}/game.pids" ]; do sleep 0.05; done
echo $$ >>"{TMP}/game.pids"
echo start >>"{TMP}/game.log"
while [ ! -e "{TMP}/quit" ]; do sleep 0.1; done
kill -9 $(head -1 "{TMP}/game.pids")
''')
for tool in ("systemd-run", "my-game"):
    (TMP / "bin" / tool).chmod(0o755)
mine = ss.Game("windows:my-game", "My game", "windows", [str(TMP / "bin" / "my-game")])
ss.config_dir().mkdir(parents=True, exist_ok=True)
ss.on_marker().write_text("1\n")
ss.save_state(ss.State(files={"x": [mine.appid]}, games={str(mine.appid): {"key": mine.key, "name": mine.name,
                                                                           "command": mine.command, "start_dir": ""}}))
for f in (run / "done").iterdir():
    f.unlink()


def until(what, seconds: float = 10) -> bool:
    limit = time.monotonic() + seconds
    while not what():
        if time.monotonic() > limit:
            return False
        time.sleep(0.05)
    return True


def game_log() -> list[str]:
    return (TMP / "game.log").read_text().split() if (TMP / "game.log").exists() else []


def game_runs() -> bool:
    return any(Path(f"/proc/{pid}").exists() for pid in (TMP / "game.pids").read_text().split())


def play(bridge: bool = True) -> subprocess.Popen:
    """Press Play in Steam: the script in the sandbox; the path unit then starts the bridge."""
    if (TMP / "game.pids").exists():
        (TMP / "game.pids").unlink()
    starts = game_log().count("start")
    shortcut = subprocess.Popen(["/bin/sh", "-c", ss.SANDBOX_SCRIPT, "bugos", str(mine.appid)], stderr=subprocess.DEVNULL)
    until(lambda: any((run / "requests").glob("req-*")))
    if bridge:
        subprocess.run([sys.executable, str(BACKEND), "bridge"], env=dict(env, BUGOS_STEAM_STOP="1"), timeout=30, check=False)
        until(lambda: game_log().count("start") > starts)
    return shortcut


steam = play()
check(steam.poll() is None and game_runs(), "Play in Steam: the game runs, and Steam sees it as running")
steam.kill()
steam.wait()
check(until(lambda: not game_runs()) and game_log() == ["start", "asked"],
      f"Stop in Steam: the game is asked to end, and what does not listen goes a little later ({game_log()})")
check(until(lambda: not any((run / "done").iterdir()), 3), "Stop in Steam: nothing is left in the launch folder")
steam = play()
check(steam.poll() is None and game_runs(), "Play again: the game runs, and Steam sees it as running")
(TMP / "quit").write_text("")
check(ended(steam, 10) and until(lambda: not game_runs(), 3) and until(lambda: not any((run / "done").iterdir()), 3),
      "the game ends by itself: Steam sees it end, and nothing is left in the launch folder")
(TMP / "quit").unlink()
(TMP / "game.log").unlink()
steam = play(bridge=False)
steam.kill()
steam.wait()
subprocess.run([sys.executable, str(BACKEND), "bridge"], env=env, timeout=30, check=False)
time.sleep(1.5)
check(game_log() == [] and not any((run / "requests").iterdir()) and until(lambda: not any((run / "done").iterdir()), 3),
      f"Stop before the desktop saw the request: the game does not start ({game_log()})")
(TMP / "quit").write_text("")
out = subprocess.run([sys.executable, str(BACKEND), "run", str(mine.appid), "78"], env=env, timeout=30, check=False)
check(game_log() == ["start"] and (run / "done" / "req-78").exists(),
      "a shortcut that an earlier version put in Steam (with a process number) still starts its game and hears its end")

# The units and the Console mode hook.
units = ROOT / "system_files/usr/lib/systemd/user"
path_unit = (units / "bugos-steam-games.path").read_text()
check("DirectoryNotEmpty=%t/bugos-games/requests" in path_unit and "steam-shortcuts.on" in path_unit,
      "units: the path unit watches the launch folder, only while the switch is on")
console = (ROOT / "system_files/usr/libexec/bugos-console").read_text()
check(console.count("update_shortcuts\n") >= 2, "Console mode: the shortcuts are brought up to date before Steam starts")
wait_unit = (units / WAIT_UNIT).read_text().splitlines() if (units / WAIT_UNIT).exists() else []
check("ExecStart=/usr/libexec/bugos-steam-shortcuts wait" in wait_unit and "PartOf=graphical-session.target" in wait_unit
      and "[Install]" not in wait_unit, "units: the unit that waits for Steam ends when you sign out, and never starts by itself")
build = (ROOT / "build_files/build.sh").read_text()
check("bugos-steam-shortcuts.service bugos-steam-games.path" in build, "build: the sign-in service and path unit are enabled")

print()
print("All Steam shortcut checks passed." if not failures else f"{failures} check(s) failed.")
sys.exit(1 if failures else 0)
