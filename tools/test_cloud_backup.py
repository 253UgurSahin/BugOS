#!/usr/bin/env python3
"""Test of Cloud backup (beta): signing in, backing up and restoring, with a fake rclone and a fake cloud.

The fake rclone (written below) speaks the same JSON question-and-answer protocol as the real one
('rclone config create ... --non-interactive', then 'config update --continue --state --result'), logs JSON with
progress lines like the real one, and keeps 'the cloud' in a temporary folder. With a real rclone on this computer
(or BUGOS_TEST_RCLONE=/path/to/rclone), the first sign-in question and a local copy are also checked against it.

Everything happens in a temporary folder; your real files and rclone settings are never touched.
Use:  QT_QPA_PLATFORM=offscreen python3 tools/test_cloud_backup.py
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
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))

TMP = Path(tempfile.mkdtemp(prefix="bugos-cloud-test-"))
HOME = TMP / "home"
os.environ["HOME"] = str(HOME)
os.environ["XDG_CONFIG_HOME"] = str(HOME / ".config")
os.environ["LC_ALL"] = "nl_NL.UTF-8"
os.environ["BUGOS_TAAL"] = "nl"
for naam in ("Documents", "Pictures", "Desktop", "Music"):
    (HOME / naam).mkdir(parents=True)
(HOME / ".config").mkdir(exist_ok=True)
WOLK = TMP / "wolk"     # the fake cloud
WOLK.mkdir()

NEP = TMP / "bin" / "rclone"
NEP.parent.mkdir()
NEP.write_text(f'''#!{sys.executable}
"""A fake rclone for tools/test_cloud_backup.py."""
import json, os, shutil, signal, sys, time
from pathlib import Path
WOLK = Path({str(WOLK)!r})
args = sys.argv[1:]
conf = Path(args[args.index("--config") + 1]) if "--config" in args else Path("rclone.conf")
if "--config" in args:
    i = args.index("--config"); del args[i:i + 2]
log = Path(str(conf) + ".log")
with open(log, "a") as f:
    f.write(json.dumps(args) + "\\n")
remotes = json.loads(conf.read_text()) if conf.exists() else {{}}
def save():
    conf.parent.mkdir(parents=True, exist_ok=True)
    conf.write_text(json.dumps(remotes))
def vraag(state, naam, default, typ="string", examples=None, verplicht=False):
    print(json.dumps({{"State": state, "Option": {{"Name": naam, "Default": default, "DefaultStr": str(default).lower()
                      if isinstance(default, bool) else str(default), "Type": typ, "Examples": examples or [],
                      "Required": verplicht}}, "Error": "", "Result": ""}}, indent=1))
def klaar():
    print(json.dumps({{"State": "", "Option": None, "Error": "", "Result": ""}}))
def pad(spec):
    if ":" in spec and spec.split(":", 1)[0] in remotes:
        return WOLK / spec.split(":", 1)[0] / spec.split(":", 1)[1]
    return Path(spec)
cmd = args[0] if args else ""
if os.environ.get("NEP_RCLONE_GEEN_NET") and cmd != "config":
    print(json.dumps({{"level": "error", "msg": "dial tcp: lookup graph.microsoft.com: no such host"}}), file=sys.stderr)
    sys.exit(1)
if cmd == "config" and args[1] == "create":
    naam, soort = args[2], args[3]
    remotes[naam] = {{"type": soort, "opties": [a for a in args[4:] if "=" in a]}}
    save()
    if soort == "drive":   # rclone 1.76 (Fedora 44): first this, 'no' being its default
        vraag("client_id_warning", "config_shared_client_id", False, "bool")
    else:
        vraag("*oauth-islocal,choose_type,,", "config_is_local", True, "bool")
elif cmd == "config" and args[1] == "update":
    naam = args[2]
    state, result = args[args.index("--state") + 1], args[args.index("--result") + 1]
    if naam not in remotes:
        print("ERROR: no such remote", file=sys.stderr); sys.exit(1)
    if state == "client_id_warning":
        if result == "true":
            vraag("*oauth-islocal,teamdrive,oauth,", "config_is_local", True, "bool")
        else:   # your own Google client id: nothing BugOS can answer
            vraag("client_id_set", "client_id", "", "string", verplicht=True)
        sys.exit(0)
    if state.startswith("*oauth-islocal"):
        if result != "true":
            vraag("*oauth-authorize,,", "config_token", "", "string"); sys.exit(0)
        print("NOTICE: If your browser doesn't open automatically go to the following link: "
              "http://127.0.0.1:53682/auth?state=test123", file=sys.stderr)
        if os.environ.get("NEP_RCLONE_WEIGER"):
            print("CRITICAL: Failed to get token: access_denied", file=sys.stderr); sys.exit(1)
        remotes[naam]["token"] = "geheim"; save()
        if remotes[naam]["type"] == "drive":
            vraag("teamdrive", "config_change_team_drive", False, "bool")
        else:
            vraag("choose_type", "config_type", "onedrive", "string", [{{"Value": "onedrive"}}, {{"Value": "sharepoint"}}])
    elif state == "teamdrive":
        remotes[naam]["team"] = result; save(); klaar()
    elif state == "choose_type":
        remotes[naam]["drive_type"] = result; save()
        vraag("driveid", "config_driveid", "abc123", "string", [{{"Value": "abc123"}}])
    elif state == "driveid":
        remotes[naam]["drive_id"] = result; save()
        vraag("drive_ok", "config_drive_ok", True, "bool")
    elif state == "drive_ok":
        remotes[naam]["ok"] = result; save(); klaar()
elif cmd == "config" and args[1] == "delete":
    remotes.pop(args[2], None); save()
elif cmd == "about":
    print(json.dumps({{"total": 15 * 10**9, "used": 3 * 10**9, "free": 12 * 10**9}}))
elif cmd == "lsjson":
    p = pad(args[1])
    if not p.is_dir():
        print(json.dumps({{"level": "error", "msg": "directory not found"}}), file=sys.stderr); sys.exit(3)
    diep = "--max-depth" in args and args[args.index("--max-depth") + 1] == "2"
    alles = [x for x in sorted(p.rglob("*") if diep else p.iterdir()) if len(x.relative_to(p).parts) <= 2]
    print(json.dumps([{{"Path": str(x.relative_to(p)), "Name": x.name, "IsDir": x.is_dir(),
                       "ModTime": time.strftime("%Y-%m-%dT%H:%M:%S.123456789Z", time.gmtime(x.stat().st_mtime))}}
                      for x in alles if x.is_dir() or "--dirs-only" not in args]))
elif cmd == "touch":
    if os.environ.get("NEP_RCLONE_GEEN_TOUCH"):
        print(json.dumps({{"level": "error", "msg": "failed to touch (create): not allowed"}}), file=sys.stderr); sys.exit(1)
    p = pad(args[1])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.touch()
elif cmd == "copy":
    bron, doel = pad(args[1]), pad(args[2])
    if not bron.is_dir():
        print(json.dumps({{"level": "error", "msg": "directory not found"}}), file=sys.stderr); sys.exit(3)
    if os.environ.get("NEP_RCLONE_VOL"):
        print(json.dumps({{"level": "error", "msg": "Failed to copy: googleapi: Error 403: The user's Drive storage "
                          "quota has been exceeded., storageQuotaExceeded"}}), file=sys.stderr); sys.exit(7)
    nooit_over = "--ignore-existing" in args
    totaal = sum(f.stat().st_size for f in bron.rglob("*") if f.is_file())
    for f in bron.rglob("*"):
        if f.is_file() and not any(f.name.endswith(e.strip("*")) for e in (".part", ".crdownload")):
            d = doel / f.relative_to(bron)
            if nooit_over and d.exists():
                continue
            d.parent.mkdir(parents=True, exist_ok=True)
            if os.environ.get("NEP_RCLONE_SLOW"):
                # As the real one: first to <name>.<hash>.partial, which it removes itself when it is asked to stop.
                half = d.with_name(d.name + ".17ea6442.partial")
                signal.signal(signal.SIGTERM, lambda *_a: (half.unlink(missing_ok=True), sys.exit(143)))
                half.write_bytes(b"half"); time.sleep(30)
            shutil.copy2(f, d)
    print(json.dumps({{"level": "warning", "msg": "Transferred", "stats": {{"bytes": totaal, "totalBytes": totaal}}}}),
          file=sys.stderr)
else:
    print("ERROR: fake rclone does not know " + " ".join(args), file=sys.stderr); sys.exit(2)
''')
NEP.chmod(0o755)
os.environ["BUGOS_RCLONE"] = str(NEP)
METERED = TMP / "metered"   # what the fake busctl says about NetworkManager's Metered (0..4)
METERED.write_text("4")
_busctl = TMP / "fake-system" / "busctl"
_busctl.parent.mkdir()
_busctl.write_text(f'#!/bin/bash\necho "u $(<"{METERED}")"\n')
_busctl.chmod(0o755)
os.environ["PATH"] = f"{_busctl.parent}:{os.environ['PATH']}"

import bugos_cloud as bc  # noqa: E402

bc.HOSTNAME = TMP / "hostname"
bc.HOSTNAME.write_text("woonkamer-pc\n")

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


# 1. Small pieces, no window.
od, gd = bc.PROVIDERS["onedrive"], bc.PROVIDERS["gdrive"]
klopt(bc.RCLONE_CONF == HOME / ".config" / "bugos" / "cloud" / "rclone.conf" and
      bc.sign_in_start(gd)[:3] == [str(NEP), "--config", str(bc.RCLONE_CONF)] and "scope=drive.file" in bc.sign_in_start(gd),
      "own rclone.conf (never the user's own rclone), and Google Drive only asks for its own files (drive.file)")
klopt(bc.answer_for({"Name": "config_is_local", "Default": True, "Type": "bool"}) == "true",
      "sign in: 'use a web browser?' yes")
klopt(bc.answer_for({"Name": "config_change_team_drive", "Default": False, "DefaultStr": "false", "Type": "bool"})
      == "false", "sign in: Google 'shared drive?' no")
klopt(bc.answer_for({"Name": "config_type", "DefaultStr": "onedrive"}) == "onedrive"
      and bc.answer_for({"Name": "config_driveid", "DefaultStr": "", "Examples": [{"Value": "b!x"}]}) == "b!x",
      "sign in: OneDrive's own questions get their default (personal, the first drive)")
klopt(bc.answer_for({"Name": "config_token", "DefaultStr": "", "Required": True, "Type": "string"}) is None,
      "sign in: a question BugOS cannot answer (paste a token) stops instead of guessing")
klopt(bc.browser_link("NOTICE: ... go to the following link: http://127.0.0.1:53682/auth?state=Xy-9 \nmore")
      == "http://127.0.0.1:53682/auth?state=Xy-9", "sign in: the link to the sign-in page is found")
klopt(bc.read_progress('{"level":"warning","stats":{"bytes":50,"totalBytes":200}}') == (50, 200)
      and bc.read_progress('{"level":"info","msg":"Copied (new)"}') is None and bc.read_progress("rubbish") is None,
      "progress: read from rclone's JSON stats lines")
klopt(bc.read_about('{"total": 100, "free": 40}') == (40, 100) and bc.read_about("x") == (None, None),
      "free space: from 'rclone about --json'")
klopt("vol" in bc.explain("googleapi: Error 403: storageQuotaExceeded", gd)
      and "internet" in bc.explain("dial tcp: lookup graph.microsoft.com: no such host", od)
      and "opnieuw aan" in bc.explain("oauth2: cannot fetch token: 400 Bad Request: invalid_grant", od),
      "errors in plain words: cloud full, no internet, signed out")
# B182: a file you may not read, with a word in its name (or in the folder it is in) that BugOS looks for. rclone's own lines.


def _lines(*lines: tuple[str, str]) -> str:
    return "\n".join(json.dumps({"level": "error", "msg": msg, **({"object": name} if name else {})}) for msg, name in lines)


for _name in ("Taxes/401(k) statement.pdf", "Disk quota 2026.xlsx", "Mail/connection refused.eml"):
    _why = f"failed to open source object: open /run/media/x/Storage limit/Documents/{_name}: permission denied"
    _err = bc.error_lines(_lines(("Failed to copy: " + _why, _name), ("Attempt 3/3 failed with 1 errors and: " + _why, "")))
    _said = bc.explain(_err, gd)
    klopt(not bc.is_network_error(_err) and _said.startswith("Dat lukte niet.") and f"“{_name}”: permission denied" in _said,
          f"B182: a word in the name of a file is not the reason: '{_name}' ({_said!r})")
_err = bc.error_lines(_lines(('failed to open directory "Old quota/x": open /home/x/Documents/Old quota/x: permission denied',
                              "Old quota/x"), ("Failed to copy: 401 unauthorized", "a")))
klopt("opnieuw aan" in bc.explain(_err, gd) and "vol" not in bc.explain(_err, gd).split(),
      f"B182: a real reason still counts, next to such a name ({_err!r})")
klopt(bc.computer_name() == "woonkamer-pc"
      and bc.target(od, "Pictures", "woonkamer-pc-0a1b2c3d") == "bugos-onedrive:BugOS-backup/woonkamer-pc-0a1b2c3d/Pictures",
      "the cloud folder: BugOS-backup/<computer>-<id>/<English folder name>")
_cmd = bc.copy_command(od, HOME / "Documents", "x:y")
klopt(_cmd[3] == "copy" and "sync" not in _cmd and "--exclude" in _cmd and "*.part" in _cmd,
      "backing up is 'copy' (never deletes in the cloud), half downloads stay home")
_terug = dict(bc.restore_commands(od, "woonkamer-pc", ["DOCUMENTS"]))["DOCUMENTS"]
klopt("*.partial" in _cmd, "B179: a half file that rclone left behind does not go to the cloud")
klopt("--ignore-existing" in _terug and _terug[4].endswith("BugOS-backup/woonkamer-pc/Documents"),
      "restore: never overwrites a file on your computer")
klopt("OneDrive" in bc.explain('oauth2: "deleted_client" "The OAuth client was deleted."', gd)
      and "opnieuw aan" not in bc.explain("couldn't fetch token: invalid_client", gd)
      and "opnieuw aan" in bc.explain("couldn't fetch token: invalid_client", od),
      "error in plain words: Google no longer accepts rclone's key (signing in again would not help)")
klopt(bc.provider() is None and bc.chosen_folders({}) == ["DOCUMENTS", "PICTURES", "DESKTOP"],
      "not set up yet; Documents, Pictures and Desktop go along by default")
klopt(bc.run_without_window() == 0 and not WOLK.joinpath("bugos-onedrive").exists(),
      "the daily run does nothing when nothing is set up")
with bc.Lock():
    try:
        with bc.Lock():
            _tweede = "binnen"
    except bc.Busy:
        _tweede = "bezig"
klopt(_tweede == "bezig", "one backup at a time (a second one is told it is busy)")

# B168: no BugOS computer gets a name of its own when you install it, so they are all 'bugos'. Two computers of one person
# with the same cloud then wrote to one folder, and the last one won. Each computer has a folder of its own now.
import bugos_base as _base168  # noqa: E402
import bugos_hardware as _hw168  # noqa: E402

_was168 = bc.HOSTNAME, bc.SETTINGS, bc.RCLONE_CONF, bc.MAP, bc.LOCK, bc.local_folder, _hw168.computer_model
bc.HOSTNAME = TMP / "no-hostname"
_hw168.computer_model = lambda: ""


def _computer(name: str, machine: str, last: bool = False, cloud: str = "bugos-onedrive") -> Path:
    """From here on this is another computer (signed in, and with 'every day' on): its own home, machine id and settings.
    'last': it made a backup before B168. Gives its Documents folder."""
    home = TMP / "b168" / name
    (home / "Documents").mkdir(parents=True, exist_ok=True)
    (home / "machine-id").write_text(machine + "\n")
    _base168.MACHINE_ID = home / "machine-id"
    bc.SETTINGS, bc.MAP = home / "cloud-backup.json", home / "cloud"
    bc.RCLONE_CONF, bc.LOCK = bc.MAP / "rclone.conf", bc.MAP / "bezig.lock"
    bc.local_folder = lambda xdg, standard: home / standard
    if not bc.SETTINGS.exists():
        bc.MAP.mkdir()
        bc.RCLONE_CONF.write_text(json.dumps({cloud: {"type": "onedrive"}}))
        data = {"provider": "onedrive", "folders": ["DOCUMENTS"], "daily": True}
        if last:
            data["last"] = {"time": int(time.time()) - 86400, "ok": True, "message": ""}
        bc.write_settings(data)
    return home / "Documents"


def _in_cloud() -> dict[str, str]:
    top = WOLK / "bugos-onedrive" / "BugOS-backup"
    return {p.relative_to(top).parts[0]: p.read_text() for p in sorted(top.rglob("budget.txt"))}


_DESKTOP, _LAPTOP = "1f" * 16, "2e" * 16
(_computer("desktop", _DESKTOP) / "budget.txt").write_text("desktop: two years of accounts")
_codes = [bc.run_without_window()]
(_computer("laptop", _LAPTOP) / "budget.txt").write_text("laptop: shopping list")
_codes += [bc.run_without_window()]
klopt(_codes == [0, 0] and sorted(_in_cloud().values()) == ["desktop: two years of accounts", "laptop: shopping list"],
      f"B168: two computers with one cloud: the files of both are kept ({_in_cloud()})")
klopt(len(_in_cloud()) == 2 and not any(m[:6] in n for m in (_DESKTOP, _LAPTOP) for n in _in_cloud()),
      "B168: each computer has its own folder in the cloud, without the machine id itself in the name")
bc.HOSTNAME = TMP / "new-hostname"
bc.HOSTNAME.write_text("study\n")
klopt(bc.run_without_window() == 0 and len(_in_cloud()) == 2, "B168: another name for the computer goes on in the same folder")
bc.HOSTNAME = TMP / "no-hostname"
shutil.rmtree(WOLK / "bugos-onedrive")

# The folder from before (BugOS-backup/bugos), that two computers both used. The first one that comes along goes on in it.
_top = WOLK / "bugos-onedrive" / "BugOS-backup"
_docs = _computer("desktop2", _DESKTOP, last=True)
(_docs / "budget.txt").write_text("desktop: two years of accounts")
(_top / "bugos" / "Documents").mkdir(parents=True)
shutil.copy2(_docs / "budget.txt", _top / "bugos" / "Documents" / "budget.txt")
klopt(bc.run_without_window() == 0 and list(_in_cloud()) == ["bugos"],
      f"B168: a computer that made backups before goes on in its old folder, and sends nothing twice ({list(_in_cloud())})")
(_computer("laptop2", _LAPTOP, last=True) / "budget.txt").write_text("laptop: shopping list")
klopt(bc.run_without_window() == 0 and _in_cloud().get("bugos") == "desktop: two years of accounts"
      and sorted(_in_cloud().values()) == ["desktop: two years of accounts", "laptop: shopping list"],
      f"B168: the second computer that used the old folder no longer writes in it ({_in_cloud()})")
_r = subprocess.run(bc.list_computers_command(od), capture_output=True, text=True)
_backups = bc.read_computers(_r.stdout)
_names = bc.readable_names(_backups)
klopt([b.folder for b in _backups] == sorted(_in_cloud()) and _names[0].startswith("bugos, vandaag om ")
      and _names[1].startswith("bugos (deze computer), vandaag om "),
      f"B168: restore finds the old and the new folder, with names a person knows ({_names})")
_computer("desktop2", _DESKTOP)
klopt(bc.run_without_window() == 0 and len(_in_cloud()) == 2 and bc.read_settings().get("folder") == "bugos",
      "B168: the first computer stays in the old folder")
klopt(bc.readable_names([bc.CloudBackup("bugos-0a1b2c3d"), bc.CloudBackup("bugos-9f8e7d6c"), bc.CloudBackup("HP-Pavilion-01234567")])
      == ["bugos (bugos-0a1b2c3d)", "bugos (bugos-9f8e7d6c)", "HP-Pavilion"],
      "B168: two backups that would look the same are told apart, the others have no code in their name")
(_computer("new-computer", "3d" * 16) / "budget.txt").write_text("new computer")
klopt(bc.run_without_window() == 0 and _in_cloud().get("bugos") == "desktop: two years of accounts",
      "B168: a computer that never made a backup does not take over an old folder")

# When the cloud cannot say whose the old folder is, nothing is written in it.
shutil.rmtree(WOLK / "bugos-onedrive")
(_top / "bugos" / "Documents").mkdir(parents=True)
(_top / "bugos" / "Documents" / "budget.txt").write_text("somebody else")
(_computer("laptop3", _LAPTOP, last=True) / "budget.txt").write_text("laptop: shopping list")
os.environ["NEP_RCLONE_GEEN_NET"] = "1"
_code = bc.run_without_window()
del os.environ["NEP_RCLONE_GEEN_NET"]
klopt(_code == 1 and _in_cloud() == {"bugos": "somebody else"}, "B168: no internet: nothing happens, systemd tries again later")
os.environ["NEP_RCLONE_GEEN_TOUCH"] = "1"
_code = bc.run_without_window()
del os.environ["NEP_RCLONE_GEEN_TOUCH"]
klopt(_code == 0 and _in_cloud().get("bugos") == "somebody else" and "laptop: shopping list" in _in_cloud().values(),
      f"B168: the old folder cannot be marked as ours: the backup goes to a folder of its own ({_in_cloud()})")
shutil.rmtree(WOLK / "bugos-onedrive")

# B172: Pictures is ticked, but it is on a drive that is not open. It was left out, and that counted as a good backup.
_docs = _computer("closed-drive", "5e" * 16)
(_docs / "budget.txt").write_text("budget")
_pictures = TMP / "second-drive" / "Photos"
bc.local_folder = lambda xdg, standard: _pictures if xdg == "PICTURES" else _docs.parent / standard
bc.write_settings({**bc.read_settings(), "folders": ["DOCUMENTS", "PICTURES"]})
_told: list = []
_was_notify, bc.notify = bc.notify, lambda title, text: _told.append((title, text))
_codes = [bc.run_without_window(), bc.run_without_window()]
_last = bc.last_text()
klopt(_codes == [0, 0] and len(_told) == 1 and _told[0][1] == "Niet gevonden, dus niet meegenomen: Afbeeldingen.",
      f"B172: a ticked folder that is not there: the daily run says so, once ({_told})")
klopt(_last.startswith("Laatste back-up: vandaag om ") and _last.endswith(", zonder Afbeeldingen"),
      f"B172: and the window keeps saying it ({_last!r})")
_pictures.mkdir(parents=True)
(_pictures / "cat.jpg").write_text("cat")
klopt(bc.run_without_window() == 0 and "zonder" not in bc.last_text() and len(_told) == 1, "B172: with the drive open: a full backup again")
shutil.rmtree(_pictures)
bc.write_settings({**bc.read_settings(), "folders": ["PICTURES"]})
klopt(bc.run_without_window() == 0 and not bc.read_settings()["last"]["ok"] and len(_told) == 2,
      f"B172: nothing at all could go along: that is no backup ({bc.last_text()!r})")
bc.notify = _was_notify
shutil.rmtree(WOLK / "bugos-onedrive")
bc.HOSTNAME, bc.SETTINGS, bc.RCLONE_CONF, bc.MAP, bc.LOCK, bc.local_folder, _hw168.computer_model = _was168
_base168.MACHINE_ID = TMP / "machine-id"
_base168.MACHINE_ID.write_text("4c" * 16)

# 2. A real rclone (when there is one): the first question really is 'use a web browser?', and BugOS answers it.
echt = os.environ.get("BUGOS_TEST_RCLONE") or shutil.which("rclone")
if echt:
    _conf = TMP / "echt.conf"
    # B023: rclone 1.76 asks more for Google Drive than 'use a web browser?', and only the real one showed it. So follow
    # BugOS' own answers, for every cloud it offers, up to the step that opens the browser.
    for _p in bc.PROVIDERS.values():
        _opdracht, _gezien, _naam = bc.sign_in_start(_p), [], ""
        for _ in range(8):
            _opdracht[0:3] = [echt, "--config", str(_conf)]
            _vraag = bc.read_question(subprocess.run(_opdracht, capture_output=True, text=True, timeout=60).stdout) or {}
            _optie = _vraag.get("Option") or {}
            _naam, _antwoord = _optie.get("Name", ""), bc.answer_for(_optie) if _optie else None
            _gezien.append(f"{_naam}={_antwoord}")
            if _naam in ("", "config_is_local") or _antwoord is None:
                break
            _opdracht = bc.sign_in_next(_p, _vraag["State"], _antwoord)
        klopt(_naam == "config_is_local" and _antwoord == "true",
              f"real rclone, {_p.name}: BugOS' answers lead to the sign-in in the browser ({', '.join(_gezien)}; {echt})")
    _bron = TMP / "echt-bron"
    (_bron / "sub").mkdir(parents=True)
    (_bron / "sub" / "a.txt").write_text("hallo")
    (_bron / "film.part").write_text("half")
    subprocess.run([echt, "--config", str(_conf), "config", "create", "testwolk", "alias", f"remote={TMP / 'echt-wolk'}",
                    "--non-interactive"], capture_output=True, timeout=60)
    _p = bc.Provider("x", "X", "testwolk", "alias")
    _c = bc.copy_command(_p, _bron, "testwolk:BugOS-backup/pc/Documents")
    _c[0:3] = [echt, "--config", str(_conf)]
    _r = subprocess.run(_c, capture_output=True, text=True, timeout=120)
    _stand = [bc.read_progress(r) for r in _r.stderr.splitlines()]
    klopt(_r.returncode == 0 and (TMP / "echt-wolk/BugOS-backup/pc/Documents/sub/a.txt").read_text() == "hallo"
          and not (TMP / "echt-wolk/BugOS-backup/pc/Documents/film.part").exists() and any(_stand),
          "real rclone: the copy command works, skips half downloads, and gives progress lines")
else:
    print("(no real rclone here: only the fake one)")

# 3. The window, with the fake rclone: sign in, back up, restore.
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
lader = importlib.machinery.SourceFileLoader("cloudbackup", str(ROOT / "system_files/usr/bin/bugos-cloud-backup"))
spec = importlib.util.spec_from_loader("cloudbackup", lader)
cb = importlib.util.module_from_spec(spec)
lader.exec_module(cb)
_ja = QMessageBox.StandardButton.Yes
QMessageBox.question = staticmethod(lambda *a, **k: _ja)   # every 'are you sure?' is answered yes


def wacht(venster, tot=15.0) -> None:
    eind = time.monotonic() + tot
    while time.monotonic() < eind and (venster.proces is not None or venster.klus not in ("",)):
        app.processEvents()
        time.sleep(0.01)
    for _ in range(10):
        app.processEvents()


v = cb.maak_venster()
# The window's own title bar, as Backup's (design step 11): ≡ at x=8, the name 6 px after it and the Beta chip 8 px
# after the name, minimize and close flush right, no hairline.
from PySide6.QtCore import QPoint  # noqa: E402

v.resize(620, 640)
v.show()
app.processEvents()
_bar = v.titlebar
_tx = _bar.title.mapTo(v, QPoint(0, 0)).x()
_chip = v.beta.mapTo(v, QPoint(0, 0))
_last = _bar.window_buttons.buttons()[-1].mapTo(v, QPoint(0, 0))
klopt(_bar.mapTo(v, QPoint(0, 0)) == QPoint(0, 0) and _bar.width() == v.width() and _bar.height() == 38
      and not _bar.line, f"window: title bar on top, full width, 38 px, no hairline ({_bar.height()})")
klopt(_bar.menu_button is v.k_menu and v.k_menu.mapTo(v, QPoint(0, 0)).toTuple() == (8, 6) and _tx == 42,
      f"window: ≡ at x=8 and the name 6 px after it ({_tx})")
klopt(v.beta.parentWidget() is _bar.left_zone and _chip.x() == _tx + _bar.title.width() + 8
      and abs(_chip.y() + v.beta.height() / 2 - 19) <= 1,
      f"window: the Beta chip 8 px after the name, centred in the bar ({_chip.toTuple()}, name ends at "
      f"{_tx + _bar.title.width()})")
klopt([k.objectName() for k in _bar.window_buttons.buttons()] == ["titlebar_min", "titlebar_close"]
      and (_last.x() + 32, _last.y()) == (v.width() - 6, 6),
      f"window: minimize and close flush right ({_last.toTuple()})")
klopt(v.kies_vlak.isVisibleTo(v) and not v.klaar_vlak.isVisibleTo(v), "window: first you choose a cloud")
v.meld_aan(od)
wacht(v)
_rem = json.loads(bc.RCLONE_CONF.read_text())
klopt(bc.provider() == od and _rem.get("bugos-onedrive", {}).get("drive_type") == "onedrive"
      and _rem["bugos-onedrive"].get("ok") == "true" and v.link == "http://127.0.0.1:53682/auth?state=test123",
      f"window: signing in to OneDrive answers every question and remembers the cloud ({_rem})")
klopt(v.klaar_vlak.isVisibleTo(v) and "OneDrive" in v.cloud_naam.text() and "12 GB vrij van 15 GB" in
      v.cloud_ruimte.text(), f"window: connected, with the free space ({v.cloud_ruimte.text()!r})")
klopt([x for x, c in v.vinkjes.items() if c.isChecked()] == ["DOCUMENTS", "PICTURES", "DESKTOP"],
      "window: Documents, Pictures and Desktop are ticked")

(HOME / "Documents" / "brief.txt").write_text("Beste Bugie")
(HOME / "Documents" / "werk").mkdir()
(HOME / "Documents" / "werk" / "plan.txt").write_text("plan")
(HOME / "Documents" / "film.part").write_text("half")
(HOME / "Pictures" / "foto.jpg").write_bytes(b"\xff\xd8" + b"x" * 1000)
(HOME / "Music" / "lied.mp3").write_bytes(b"x" * 10)
v.maak()
wacht(v)
_folder = bc.computer_folder("woonkamer-pc")   # woonkamer-pc-<id>
_doc = WOLK / "bugos-onedrive" / "BugOS-backup" / _folder / "Documents"
klopt((_doc / "brief.txt").read_text() == "Beste Bugie" and (_doc / "werk" / "plan.txt").exists()
      and (_doc.parent / "Pictures/foto.jpg").exists() and not (_doc.parent / "Music").exists(),
      "backup: the ticked folders are in the cloud, Music (not ticked) is not")
klopt(bc.read_settings()["last"]["ok"] and "Laatste back-up: vandaag" in v.wanneer.text() and v.balk.value() == 100,
      f"backup: remembered as done ({v.wanneer.text()!r})")
(HOME / "Documents" / "brief.txt").unlink()
v.maak()
wacht(v)
klopt((_doc / "brief.txt").exists(), "backup: a file deleted on the computer stays in the cloud")
(HOME / "Pictures").rename(HOME / "away")
v.maak()
wacht(v)
(HOME / "away").rename(HOME / "Pictures")
klopt(v.melding.tekst.text() == "Niet gevonden, dus niet meegenomen: Afbeeldingen. De rest staat veilig in OneDrive."
      and v.wanneer.text().endswith(", zonder Afbeeldingen"),
      f"B172: the window says which ticked folder did not go along ({v.melding.tekst.text()!r}, {v.wanneer.text()!r})")

# Restore: the deleted letter comes back; a file that changed on the computer is not overwritten.
(HOME / "Documents" / "werk" / "plan.txt").write_text("nieuwer plan")
_vraag168: list = []
QInputDialog.getItem = staticmethod(lambda _p, _title, _text, namen, begin, *_a: (_vraag168.append(namen), (namen[begin], True))[1])
v.terugzetten()
wacht(v)
klopt(_vraag168 == [], "restore: only the backup of this computer is in the cloud: no question which one")
klopt((HOME / "Documents" / "brief.txt").read_text() == "Beste Bugie"
      and (HOME / "Documents" / "werk" / "plan.txt").read_text() == "nieuwer plan",
      "restore: what is gone comes back, what is on the computer stays as it is")
klopt("weer op je computer" in v.melding.tekst.text(), f"restore: says it is done ({v.melding.tekst.text()!r})")
# B168: more computers in the cloud: you choose, and this computer is the one that is selected.
(_doc.parent.parent / "bugos" / "Documents").mkdir(parents=True)
(_doc.parent.parent / "bugos" / "Documents" / "old.txt").write_text("from before")
v.terugzetten()
wacht(v)
klopt(len(_vraag168) == 1 and _vraag168[0][0] == "bugos" and _vraag168[0][1].startswith("woonkamer-pc (deze computer), vandaag om ")
      and not (HOME / "Documents" / "old.txt").exists(), f"restore: more backups in the cloud: you choose from names ({_vraag168})")
QInputDialog.getItem = staticmethod(lambda _p, _title, _text, namen, *_a: (namen[0], True))
v.terugzetten()
wacht(v)
klopt((HOME / "Documents" / "old.txt").exists(), "restore: the folder from before can still be restored")
shutil.rmtree(_doc.parent.parent / "bugos")

# No internet while it looks which folder is ours: said plainly, and stopping then says 'Stopped'.
os.environ["NEP_RCLONE_GEEN_NET"] = "1"
v.maak()
wacht(v)
del os.environ["NEP_RCLONE_GEEN_NET"]
klopt("Geen verbinding met internet" in v.melding.tekst.text() and v.slot is None and v.maak_knop.isVisibleTo(v),
      f"backup: no internet at the start: said plainly ({v.melding.tekst.text()!r})")
v.maak()
_stop_te_zien = v.stop_knop.isVisibleTo(v)
v.stop()
wacht(v)
klopt(_stop_te_zien and "Gestopt" in v.melding.tekst.text() and v.slot is None and v.zoekt is None,
      f"backup: you can stop it from the first moment ({v.melding.tekst.text()!r})")

# B179: Stop during a restore killed rclone, and its half file with a strange name stayed in your folder.
_slow = _doc.parent.parent / "slow" / "Music"
_slow.mkdir(parents=True)
(_slow / "song.flac").write_text("a long song")
os.environ["NEP_RCLONE_SLOW"] = "1"
v.neem_slot()
v.begin("terug", bc.restore_commands(od, "slow", ["MUSIC"]))
_eind = time.monotonic() + 15
while not (_half := list((HOME / "Music").glob("*.partial"))) and time.monotonic() < _eind:
    app.processEvents()
    time.sleep(0.01)
v.stop()
wacht(v)
del os.environ["NEP_RCLONE_SLOW"]
_left = [x.name for x in (HOME / "Music").glob("song*")]
klopt(len(_half) == 1 and _left == [] and "Gestopt" in v.melding.tekst.text() and v.slot is None,
      f"B179: Stop during a restore leaves no half file behind ({_half}, {_left}, {v.melding.tekst.text()!r})")
shutil.rmtree(_slow.parent)

# A full cloud: said in plain words, and remembered as not done.
os.environ["NEP_RCLONE_VOL"] = "1"
v.maak()
wacht(v)
del os.environ["NEP_RCLONE_VOL"]
klopt("vol" in v.melding.tekst.text() and not bc.read_settings()["last"]["ok"] and "lukte niet" in v.wanneer.text(),
      f"a full cloud: said plainly ({v.melding.tekst.text()!r})")

# Every day by itself: the setting, and the daily run without a window.
v.dagelijks.schuif.click()
klopt(bc.daily_on(), "every day: the switch turns it on")
(HOME / "Desktop" / "notitie.txt").write_text("x")
klopt(bc.run_without_window() == 0 and (_doc.parent / "Desktop/notitie.txt").exists()
      and bc.read_settings()["last"]["ok"], "every day: the run without a window backs up")
# B173: with the phone as hotspot the daily run sent everything over the data plan. NetworkManager: 1 = metered, 3 = probably.
(HOME / "Desktop" / "film.mov").write_text("a big video")
_before, _codes = bc.read_settings()["last"], []
for _m in ("1", "3"):
    METERED.write_text(_m)
    _codes.append(bc.run_without_window())
_unit = (ROOT / "system_files/usr/lib/systemd/user/bugos-cloud-backup.service").read_text().splitlines()
klopt(_codes == [1, 1] and not (_doc.parent / "Desktop/film.mov").exists() and bc.read_settings()["last"] == _before
      and "Restart=on-failure" in _unit and "RestartSec=30min" in _unit,
      f"B173: every day: not over a phone hotspot; systemd tries again in half an hour ({_codes})")
v.maak()
wacht(v)
klopt((_doc.parent / "Desktop/film.mov").exists(), "B173: 'Back up now' does it: you asked for it")
(HOME / "Desktop" / "plan.txt").write_text("x")
METERED.write_text("2")
klopt(bc.run_without_window() == 0 and (_doc.parent / "Desktop/plan.txt").exists(), "B173: on Wi-Fi again: the daily run goes on")

# Signing out: the cloud is forgotten on this computer; the files in the cloud stay.
v.meld_af()
klopt(bc.provider() is None and "bugos-onedrive" not in json.loads(bc.RCLONE_CONF.read_text()) and _doc.exists()
      and not bc.daily_on() and v.kies_vlak.isVisibleTo(v), "sign out: forgotten here, the backup stays in the cloud")

# Google Drive, with a refusal in the browser: nothing is remembered.
os.environ["NEP_RCLONE_WEIGER"] = "1"
v.meld_aan(gd)
wacht(v)
del os.environ["NEP_RCLONE_WEIGER"]
klopt(bc.provider() is None and "bugos-gdrive" not in json.loads(bc.RCLONE_CONF.read_text())
      and v.kies_vlak.isVisibleTo(v), "sign in refused in the browser: nothing remembered, choose again")
v.meld_aan(gd)
wacht(v)
klopt(bc.provider() == gd and json.loads(bc.RCLONE_CONF.read_text())["bugos-gdrive"].get("team") == "false",
      "Google Drive: signing in works, not as a shared drive")
v.close()

shutil.rmtree(TMP, ignore_errors=True)
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
