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
import json, os, shutil, sys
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
    print(json.dumps([{{"Name": x.name, "IsDir": True}} for x in sorted(p.iterdir()) if x.is_dir()]))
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
            shutil.copy2(f, d)
    print(json.dumps({{"level": "warning", "msg": "Transferred", "stats": {{"bytes": totaal, "totalBytes": totaal}}}}),
          file=sys.stderr)
else:
    print("ERROR: fake rclone does not know " + " ".join(args), file=sys.stderr); sys.exit(2)
''')
NEP.chmod(0o755)
os.environ["BUGOS_RCLONE"] = str(NEP)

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
klopt(bc.computer_name() == "woonkamer-pc" and bc.target(od, "Pictures") == "bugos-onedrive:BugOS-backup/woonkamer-pc/Pictures",
      "the cloud folder: BugOS-backup/<computer>/<English folder name>")
_cmd = bc.copy_command(od, HOME / "Documents", "x:y")
klopt(_cmd[3] == "copy" and "sync" not in _cmd and "--exclude" in _cmd and "*.part" in _cmd,
      "backing up is 'copy' (never deletes in the cloud), half downloads stay home")
_terug = dict(bc.restore_commands(od, "woonkamer-pc", ["DOCUMENTS"]))["DOCUMENTS"]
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
_doc = WOLK / "bugos-onedrive" / "BugOS-backup" / "woonkamer-pc" / "Documents"
klopt((_doc / "brief.txt").read_text() == "Beste Bugie" and (_doc / "werk" / "plan.txt").exists()
      and (WOLK / "bugos-onedrive/BugOS-backup/woonkamer-pc/Pictures/foto.jpg").exists()
      and not (WOLK / "bugos-onedrive/BugOS-backup/woonkamer-pc/Music").exists(),
      "backup: the ticked folders are in the cloud, Music (not ticked) is not")
klopt(bc.read_settings()["last"]["ok"] and "Laatste back-up: vandaag" in v.wanneer.text() and v.balk.value() == 100,
      f"backup: remembered as done ({v.wanneer.text()!r})")
(HOME / "Documents" / "brief.txt").unlink()
v.maak()
wacht(v)
klopt((_doc / "brief.txt").exists(), "backup: a file deleted on the computer stays in the cloud")

# Restore: the deleted letter comes back; a file that changed on the computer is not overwritten.
(HOME / "Documents" / "werk" / "plan.txt").write_text("nieuwer plan")
QInputDialog.getItem = staticmethod(lambda *a, **k: ("woonkamer-pc", True))
v.terugzetten()
wacht(v)
klopt((HOME / "Documents" / "brief.txt").read_text() == "Beste Bugie"
      and (HOME / "Documents" / "werk" / "plan.txt").read_text() == "nieuwer plan",
      "restore: what is gone comes back, what is on the computer stays as it is")
klopt("weer op je computer" in v.melding.tekst.text(), f"restore: says it is done ({v.melding.tekst.text()!r})")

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
klopt(bc.run_without_window() == 0 and (WOLK / "bugos-onedrive/BugOS-backup/woonkamer-pc/Desktop/notitie.txt").exists()
      and bc.read_settings()["last"]["ok"], "every day: the run without a window backs up")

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
