"""BugOS Cloud backup (beta): a copy of your own folders in OneDrive or Google Drive.

What it does, in plain words:
  - You sign in once, in your browser. BugOS uses rclone for that (the well-known open-source program for cloud
    storage); its settings are kept in a file of its own, ~/.config/bugos/cloud/rclone.conf, apart from any rclone
    setup of your own.
  - 'Back up now' (and, if you want, every day by itself) copies the folders you chose to the folder
    BugOS-backup/<name of this computer>-<id>/ in your cloud. Nothing is ever deleted there: a file you throw away on
    your computer stays in the cloud, like the USB backup.
  - 'Restore' copies the backup back. A file that is already on your computer is never overwritten.
  - Google Drive: BugOS only asks for access to the files it makes itself (scope drive.file). It cannot see the rest
    of your Drive.

This module has no Qt: the window (bugos-cloud-backup) and the daily run without a window both use it, and the test
(tools/test_cloud_backup.py) runs it with a fake rclone.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from bugos_base import computer_folder, computer_id, metered, note_text, t, without_id

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos"
MAP = CONFIG / "cloud"
RCLONE_CONF = MAP / "rclone.conf"
SETTINGS = CONFIG / "cloud-backup.json"
LOCK = MAP / "bezig.lock"
TOP = "BugOS-backup"   # the folder in the cloud
MARK = ".bugos-computer-"   # + the id of a computer: an empty file in the folder it uses (see choose_folder)
HOSTNAME = Path("/etc/hostname")
TIMER = "bugos-cloud-backup.timer"


@dataclass(frozen=True)
class Provider:
    key: str
    name: str
    remote: str               # the name of the rclone remote in BugOS' own rclone.conf
    kind: str                 # the rclone backend
    options: tuple = ()       # extra key=value for 'rclone config create'
    icon: str = "opslag"


PROVIDERS = {
    "onedrive": Provider("onedrive", "OneDrive", "bugos-onedrive", "onedrive"),
    # drive.file: only what BugOS itself puts there, never the rest of your Drive.
    "gdrive": Provider("gdrive", "Google Drive", "bugos-gdrive", "drive", ("scope=drive.file",)),
}

# The folders that can go along (the same ones as the USB backup), by their XDG name. In the cloud each one gets its
# English name, so 'Afbeeldingen' on a Dutch computer and 'Pictures' on an English one land in the same place, and a
# restore puts it in the right folder whatever the language of the new computer.
FOLDERS = [
    ("DOCUMENTS", "Documents"), ("PICTURES", "Pictures"), ("DESKTOP", "Desktop"),
    ("MUSIC", "Music"), ("VIDEOS", "Videos"), ("DOWNLOAD", "Downloads"),
]
DEFAULT_FOLDERS = ["DOCUMENTS", "PICTURES", "DESKTOP"]   # videos and music fill a free cloud quickly

# Never worth sending: half-downloaded files (*.partial: rclone's own) and the lock files of office programs.
EXCLUDE = ["*.part", "*.partial", "*.crdownload", "*.tmp", ".~lock.*#", "~$*", ".Trash-*/**"]


def folder_label(xdg: str) -> str:
    return {
        "DOCUMENTS": t("Documenten", "Documents"), "PICTURES": t("Afbeeldingen", "Pictures"),
        "DESKTOP": t("Bureaublad", "Desktop"), "MUSIC": t("Muziek", "Music"), "VIDEOS": t("Video's", "Videos"),
        "DOWNLOAD": t("Downloads", "Downloads"),
    }.get(xdg, xdg)


def local_folder(xdg: str, standard: str) -> Path:
    """Where for example 'Pictures' is on this computer (xdg-user-dir; the name depends on the language)."""
    if xdg not in dict(FOLDERS):
        return Path.home() / standard
    try:
        uit = subprocess.run(["xdg-user-dir", xdg], capture_output=True, text=True, timeout=5).stdout.strip()
        if uit and Path(uit) != Path.home():
            return Path(uit)
    except (OSError, subprocess.SubprocessError):
        pass
    return Path.home() / standard


def computer_name() -> str:
    """The fixed name of this computer (not the one the network gives: that changes, and then every backup would
    start again in a new folder). Only letters, digits, - and _ in the cloud."""
    try:
        naam = HOSTNAME.read_text(encoding="utf-8").strip()
    except OSError:
        naam = ""
    naam = re.sub(r"[^A-Za-z0-9_.-]+", "-", naam).strip("-.") or "bugos"
    return naam[:60]


# ------------------------------------------------------------------ settings

def read_settings() -> dict:
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_settings(data: dict) -> bool:
    try:
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        nieuw = SETTINGS.with_name(SETTINGS.name + ".nieuw")
        nieuw.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        nieuw.replace(SETTINGS)
        return True
    except OSError:
        return False


def provider() -> Provider | None:
    """The cloud you are signed in to (None: not set up)."""
    return PROVIDERS.get(read_settings().get("provider", ""))


def chosen_folders(data: dict | None = None) -> list[str]:
    data = read_settings() if data is None else data
    gekozen = [x for x in data.get("folders", DEFAULT_FOLDERS) if x in dict(FOLDERS)]
    return gekozen


def has_rclone() -> bool:
    return bool(shutil.which(rclone_program()))


def rclone_program() -> str:
    return os.environ.get("BUGOS_RCLONE") or "rclone"   # (a fake one in the test)


def rclone(*args: str) -> list[str]:
    """An rclone command with BugOS' own settings file."""
    return [rclone_program(), "--config", str(RCLONE_CONF), *args]


# ------------------------------------------------------------------ signing in
# rclone asks its questions as JSON when it runs with --non-interactive: {"State": ..., "Option": {...}, "Error": ...}.
# BugOS answers them itself (the browser sign-in, OneDrive's 'which drive', Google's 'shared drive?'), one step at a
# time, until State is empty: then the remote is ready. The step that answers 'use a web browser' opens the browser
# and waits until you have signed in. tools/test_cloud_backup.py follows these answers with the real rclone too, when
# there is one (in the image).

def sign_in_start(p: Provider) -> list[str]:
    return rclone("config", "create", p.remote, p.kind, *p.options, "--non-interactive")


def sign_in_next(p: Provider, state: str, answer: str) -> list[str]:
    return rclone("config", "update", p.remote, "--continue", "--state", state, "--result", answer,
                  "--non-interactive")


def read_question(uitvoer: str) -> dict | None:
    """The JSON question in rclone's output (it can have log lines around it). None: no question in it."""
    begin = uitvoer.find("{")
    eind = uitvoer.rfind("}")
    if begin < 0 or eind <= begin:
        return None
    try:
        vraag = json.loads(uitvoer[begin:eind + 1])
    except ValueError:
        return None
    return vraag if isinstance(vraag, dict) and "State" in vraag else None


def answer_for(option: dict) -> str | None:
    """What BugOS answers to one of rclone's questions; None when it cannot answer it by itself (then signing in
    stops with an explanation, instead of guessing)."""
    naam = option.get("Name", "")
    if naam == "config_is_local":
        return "true"            # yes: this computer has a browser
    if naam == "config_shared_client_id":
        # rclone 1.76 (Fedora 44): "the shared Google Drive client_id is being retired ... continue anyway?", 'no' being
        # its default. 'No' asks for a Google client id of your own, which nobody has: signing in then got stuck (B023).
        return "true"
    if naam == "config_change_team_drive":
        return "false"           # your own Drive, not a shared one
    standaard = option.get("DefaultStr")
    if standaard is None:
        d = option.get("Default")
        standaard = "" if d is None else (str(d).lower() if isinstance(d, bool) else str(d))
    if standaard != "":
        return standaard         # OneDrive: 'OneDrive Personal or Business', the first drive, 'is that okay: yes'
    voorbeelden = option.get("Examples") or []
    if voorbeelden and isinstance(voorbeelden[0], dict) and voorbeelden[0].get("Value") is not None:
        return str(voorbeelden[0]["Value"])
    if option.get("Type") == "bool":
        return "false"
    if not option.get("Required"):
        return ""
    return None


BROWSER_URL = re.compile(r"http://127\.0\.0\.1:\d+/auth\?state=[^\s\"']+")


def browser_link(uitvoer: str) -> str:
    """The sign-in page rclone opens ('If your browser doesn't open automatically go to ...'): a button can open it
    again when the browser did not come up."""
    m = BROWSER_URL.search(uitvoer)
    return m.group(0) if m else ""


def forget(p: Provider) -> None:
    """Sign out on this computer: the remote out of BugOS' rclone.conf (the files in the cloud stay)."""
    try:
        subprocess.run(rclone("config", "delete", p.remote), capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass


# ------------------------------------------------------------------ backing up

def target(p: Provider, standard: str, folder: str) -> str:
    return f"{p.remote}:{TOP}/{folder}/{standard}"


@dataclass(frozen=True)
class CloudBackup:
    """The folder of one computer in the cloud."""
    folder: str
    owner: str = ""              # the id of the computer that put its mark in it; "" when there is none
    time: float | None = None    # when its last backup began

    @property
    def ours(self) -> bool:
        eigen_id = computer_id()
        return bool(eigen_id) and (self.owner == eigen_id or self.folder.endswith(f"-{eigen_id}"))


def choose_folder(p: Provider):
    """The folder in the cloud this computer backs up to, in steps: a generator that yields an rclone command and wants
    (code, output, errors) back. In the end it returns (folder, ""), or ("", what went wrong). The window and the daily run
    both follow it.

    Every BugOS computer is called 'bugos', so two of them with one cloud wrote over each other's files (B168). That is why
    the folder has the id of the computer in its name. A computer that already made a backup goes on in its old folder, so
    nothing is sent twice: it puts its mark in there, and another computer that sees that mark takes a folder of its own."""
    data, eigen_id, own = read_settings(), computer_id(), computer_folder(computer_name())
    if not eigen_id:
        return computer_name(), ""
    folder = str(data.get("folder") or "")
    marked = folder.endswith(f"-{eigen_id}")   # a folder of our own: no other computer can be in it
    if not marked:
        old, folder = folder or computer_name(), own
        if data.get("last"):
            code, out, err = yield list_computers_command(p)
            if code and "directory not found" not in err.lower():
                return "", _error(code, err)
            owner = next((b.owner for b in read_computers(out) if b.folder == old), None)
            marked = owner == eigen_id
            if marked or (owner == "" and not data.get("folder")):
                folder = old
    code, _out, err = yield rclone("touch", f"{p.remote}:{TOP}/{folder}/{MARK}{eigen_id}", "--use-json-log")
    if code and is_network_error(err):
        return "", _error(code, err)
    if code and not marked:
        folder = own   # an old folder that cannot be marked: the next computer would think that it is free
    if folder != data.get("folder"):
        write_settings({**read_settings(), "folder": folder})
    return folder, ""


def _error(code: int, err: str) -> str:
    return error_lines(err) or err.strip() or f"rclone: exit code {code}"


def copy_command(p: Provider, bron: Path, doel: str) -> list[str]:
    """rclone copy: new and changed files go up, nothing is deleted in the cloud. JSON logs with a progress line
    every second (see read_progress)."""
    cmd = rclone("copy", str(bron), doel, "--use-json-log", "--stats", "1s", "--stats-log-level", "NOTICE",
                 "--transfers", "4", "--checkers", "8", "--retries", "3", "--low-level-retries", "10",
                 "--skip-links")
    for patroon in EXCLUDE:
        cmd += ["--exclude", patroon]
    return cmd


def backup_commands(p: Provider, folder: str, folders: list[str] | None = None) -> list[tuple[str, list[str]]]:
    """(xdg, command) per chosen folder that exists on this computer. 'folder': where they go (see choose_folder)."""
    uit = []
    for xdg, standaard in FOLDERS:
        if xdg not in (chosen_folders() if folders is None else folders):
            continue
        bron = local_folder(xdg, standaard)
        if bron.is_dir():
            uit.append((xdg, copy_command(p, bron, target(p, standaard, folder))))
    return uit


def missing_folders() -> list[str]:
    """The names of the ticked folders that are not on this computer now (Pictures on a drive that is not open)."""
    ticked = chosen_folders()
    return [folder_label(x) for x, standaard in FOLDERS if x in ticked and not local_folder(x, standaard).is_dir()]


def missing_text(names: list[str]) -> str:
    """Said by this backup and by the one on a USB drive; '' when every folder went along."""
    return t("Niet gevonden, dus niet meegenomen: {mappen}.",
             "Not found, so not included: {mappen}.").format(mappen=", ".join(names)) if names else ""


def restore_commands(p: Provider, computer: str, folders: list[str]) -> list[tuple[str, list[str]]]:
    """Back from the cloud: into the matching folder of this computer. --ignore-existing: what is on your computer
    already stays exactly as it is."""
    uit = []
    for xdg, standaard in FOLDERS:
        if xdg not in folders:
            continue
        doel = local_folder(xdg, standaard)
        cmd = rclone("copy", target(p, standaard, computer), str(doel), "--ignore-existing", "--use-json-log",
                     "--stats", "1s", "--stats-log-level", "NOTICE", "--transfers", "4", "--retries", "3")
        uit.append((xdg, cmd))
    return uit


def list_computers_command(p: Provider) -> list[str]:
    """The folders of the computers, and what is directly in them: that is where the marks are."""
    return rclone("lsjson", f"{p.remote}:{TOP}", "--recursive", "--max-depth", "2")


def read_computers(uitvoer: str) -> list[CloudBackup]:
    try:
        alles = sorted((str(x["Path"]), bool(x.get("IsDir")), str(x.get("ModTime") or "")) for x in json.loads(uitvoer))
    except (ValueError, TypeError, KeyError, AttributeError):
        return []
    marks: dict[str, tuple[str, float | None]] = {}
    for pad, is_dir, tijd in alles:
        folder, _, naam = pad.partition("/")
        if naam.startswith(MARK) and not is_dir:
            # Two computers that marked an old folder at the same moment: both see the same first one.
            marks.setdefault(folder, (naam.removeprefix(MARK), _seconds(tijd)))
    return [CloudBackup(pad, *marks.get(pad, ())) for pad, is_dir, _tijd in alles if is_dir and "/" not in pad]


def _seconds(tijd: str) -> float | None:
    try:
        return datetime.fromisoformat(tijd).timestamp()
    except ValueError:
        return None


def readable_names(backups: list[CloudBackup]) -> list[str]:
    """What a person reads in the list of backups: 'bugos (this computer), today at 14:05'."""
    namen = []
    for b in backups:
        naam = without_id(b.folder)
        if b.ours:
            naam = t("{naam} (deze computer)", "{naam} (this computer)").format(naam=naam)
        namen.append(f"{naam}, {when_text(b.time)}" if b.time else naam)
    return [f"{n} ({b.folder})" if namen.count(n) > 1 else n for n, b in zip(namen, backups)]


def about_command(p: Provider) -> list[str]:
    return rclone("about", f"{p.remote}:", "--json")


def read_about(uitvoer: str) -> tuple[int | None, int | None]:
    """(free, total) in bytes from 'rclone about --json' (None when the cloud does not say)."""
    try:
        data = json.loads(uitvoer)
    except ValueError:
        return None, None
    vrij, totaal = data.get("free"), data.get("total")
    return (int(vrij) if isinstance(vrij, (int, float)) else None,
            int(totaal) if isinstance(totaal, (int, float)) else None)


def read_progress(regel: str) -> tuple[int, int] | None:
    """(bytes done, bytes in total) from one JSON log line with stats; None for other lines."""
    try:
        data = json.loads(regel)
    except ValueError:
        return None
    stats = data.get("stats") if isinstance(data, dict) else None
    if not isinstance(stats, dict):
        return None
    try:
        return int(stats.get("bytes") or 0), int(stats.get("totalBytes") or 0)
    except (TypeError, ValueError):
        return None


def error_lines(uitvoer: str) -> str:
    """The error messages in rclone's output (JSON log lines of level error, or plain lines). The names of files are between
    “ ”, so that a word in a name is not taken for the reason of the error (B182, see _reason)."""
    fouten, namen = [], []
    for regel in uitvoer.splitlines():
        try:
            data = json.loads(regel)
        except ValueError:
            if "ERROR" in regel or "CRITICAL" in regel or "Failed" in regel:
                fouten.append(regel)
            continue
        if isinstance(data, dict) and data.get("level") in ("error", "critical", "fatal"):
            tekst, naam = str(data.get("msg", "")), str(data.get("object") or "")
            if naam:
                namen = [naam, *namen[:19]]
            # A line without a file of its own ('Attempt 3/3 failed with 1 errors and: ...') repeats one of the last errors.
            for n in [naam] if naam else sorted(namen, key=len, reverse=True):
                if n in tekst:   # as a whole path (open /home/you/Documents/Taxes/2026.pdf: ...) or between " "
                    tekst = re.sub(r"""(?:/[^\n:"]*/|["/])""" + re.escape(n) + r"""(?:"|(?!\w))""",
                                   lambda _m, n=n: f"“{n}”", tekst)
            fouten.append(tekst)
    return "\n".join(fouten)


def _reason(uitvoer: str) -> str:
    """The text to look for words in: without the names of files."""
    return re.sub("“[^”\n]*”", "", uitvoer).lower()


NETWORK = ("no such host", "dial tcp", "network is unreachable", "connection refused", "i/o timeout",
           "TLS handshake timeout", "temporary failure in name resolution", "connection reset")


def is_network_error(uitvoer: str) -> bool:
    laag = _reason(uitvoer)
    return any(w.lower() in laag for w in NETWORK)


def explain(uitvoer: str, p: Provider | None = None) -> str:
    """rclone's error in plain words."""
    laag = _reason(uitvoer)
    naam = p.name if p else t("de cloud", "the cloud")
    if is_network_error(uitvoer):
        return t("Geen verbinding met internet. Probeer het opnieuw als je weer online bent.",
                 "No connection to the internet. Try again when you are online.")
    if "quota" in laag or "storage limit" in laag or "insufficient storage" in laag or "storagequotaexceeded" in laag:
        return t(f"Je {naam} is vol. Maak ruimte in {naam}, of kies minder mappen.",
                 f"Your {naam} is full. Make room in {naam}, or choose fewer folders.")
    if p is not None and p.kind == "drive" and re.search(r"\b(deleted|disabled|invalid)_client\b", laag):
        # Google stopped the key rclone shares with everyone (announced for 2026): signing in again does not help.
        return t("Google laat BugOS niet meer bij Google Drive. Je bestanden in Google Drive blijven staan. Werk BugOS "
                 "bij, of kies OneDrive of een USB-schijf.",
                 "Google no longer lets BugOS use Google Drive. Your files in Google Drive stay there. Update BugOS, "
                 "or choose OneDrive or a USB drive.")
    if "invalid_grant" in laag or "token expired" in laag or "unauthenticated" in laag \
            or re.search(r"\b(401|unauthorized)\b", laag) or "couldn't fetch token" in laag or "empty token" in laag:
        return t(f"BugOS mag niet meer bij je {naam}. Meld je opnieuw aan (Afmelden, daarna opnieuw kiezen).",
                 f"BugOS may no longer use your {naam}. Sign in again (Sign out, then choose it again).")
    if "directory not found" in laag:
        return t("Er staat nog geen back-up in de cloud.", "There is no backup in the cloud yet.")
    return t("Dat lukte niet.", "That did not work.") + (f" ({uitvoer.strip().splitlines()[-1][:200]})"
                                                         if uitvoer.strip() else "")


def save_result(ok: bool, bericht: str, missing: list[str] | None = None) -> None:
    data = read_settings()
    good = last_good(data)
    data["last"] = {"time": int(time.time()), "ok": ok, "message": bericht, "missing": missing or []}
    data["last_good"] = data["last"]["time"] if ok else good
    write_settings(data)


def last_good(data: dict | None = None) -> float | None:
    """When the last backup that worked was made (`last` is the last try); None: never. Settings > Home shows it."""
    data = read_settings() if data is None else data
    last = data.get("last") or {}
    when = data.get("last_good") or (last.get("time") if last.get("ok") else None)
    return when if isinstance(when, (int, float)) else None


def last_text(data: dict | None = None) -> str:
    """'Last backup: today at 14:05' (or that there was none yet, or that the last one did not work)."""
    data = read_settings() if data is None else data
    laatst = data.get("last") or {}
    tijd = laatst.get("time")
    if not isinstance(tijd, (int, float)):
        return t("Nog geen back-up in de cloud", "No backup in the cloud yet")
    wanneer = when_text(tijd)
    if laatst.get("ok") and laatst.get("missing"):
        return t("Laatste back-up: {wanneer}, zonder {mappen}", "Last backup: {wanneer}, without {mappen}").format(
            wanneer=wanneer, mappen=", ".join(laatst["missing"]))
    if laatst.get("ok"):
        return t(f"Laatste back-up: {wanneer}", f"Last backup: {wanneer}")
    return t(f"De laatste poging ({wanneer}) lukte niet", f"The last try ({wanneer}) did not work")


def when_text(tijd: float) -> str:
    """'today at 14:05' or '03-11-2026 at 09:12'."""
    lt = time.localtime(tijd)
    nu = time.localtime()
    klok = time.strftime("%H:%M", lt)
    if lt.tm_yday == nu.tm_yday and lt.tm_year == nu.tm_year:
        return t("vandaag om {klok}", "today at {klok}").format(klok=klok)
    return t("{datum} om {klok}", "{datum} at {klok}").format(datum=time.strftime("%d-%m-%Y", lt), klok=klok)


# ------------------------------------------------------------------ one at a time

class Busy(Exception):
    """Another backup (the window or the daily one) is running."""


class Lock:
    """Only one cloud backup at a time on this computer (the window and the daily run share this)."""

    def __init__(self) -> None:
        self.f = None

    def __enter__(self) -> "Lock":
        MAP.mkdir(parents=True, exist_ok=True)
        self.f = open(LOCK, "w")   # noqa: SIM115  (kept open while the backup runs)
        try:
            fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.f.close()
            self.f = None
            raise Busy from None
        return self

    def __exit__(self, *_a) -> None:
        if self.f is not None:
            fcntl.flock(self.f, fcntl.LOCK_UN)
            self.f.close()
            self.f = None


# ------------------------------------------------------------------ every day

def daily_on() -> bool:
    return bool(read_settings().get("daily"))


def set_daily(aan: bool) -> bool:
    """Every day by itself: the setting, and the systemd user timer that runs 'bugos-cloud-backup --run'."""
    data = read_settings()
    data["daily"] = bool(aan)
    if not write_settings(data):
        return False
    try:
        subprocess.run(["systemctl", "--user", "enable" if aan else "disable", "--now", TIMER],
                       capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass   # no systemd (a test): the setting itself still counts, --run checks it
    return True


def run_without_window() -> int:
    """The daily run (systemd timer): back up if you set it up and turned 'every day' on. Exit code 1 only when there is
    no network, or one with a data plan (a phone hotspot), so systemd tries again in half an hour; other problems are a
    notification instead."""
    p = provider()
    if p is None or not daily_on() or not has_rclone():
        return 0
    if metered():
        print("cloud backup: this connection is metered; trying again in half an hour", file=sys.stderr)
        return 1
    try:
        with Lock():
            folder, fout = _folder_now(p)
            fouten, net = [fout] if fout else [], is_network_error(fout)
            commands, missing = backup_commands(p, folder) if folder else [], missing_folders()
            for _xdg, cmd in commands:
                try:
                    proces = subprocess.run(cmd, capture_output=True, text=True, timeout=6 * 3600)
                except (OSError, subprocess.SubprocessError) as e:
                    fouten.append(str(e))
                    continue
                if proces.returncode != 0:
                    uitvoer = error_lines(proces.stderr) or proces.stderr
                    net = net or is_network_error(uitvoer)
                    fouten.append(uitvoer)
            if not fouten and (commands or not missing):
                eerder = (read_settings().get("last") or {}).get("missing")
                save_result(True, "", missing)
                if missing and missing != eerder:   # once, not every day
                    notify(t("Niet alles zit in je cloud-back-up", "Not everything is in your cloud backup"),
                           missing_text(missing))
                return 0
            if net:
                return 1   # no internet yet: systemd tries again later, no notification for that
            tekst = explain("\n".join(fouten), p) if fouten else missing_text(missing)
            save_result(False, tekst)
            notify(t("Cloud-back-up lukte niet", "Cloud backup did not work"), tekst)
            return 0
    except Busy:
        return 0


def _folder_now(p: Provider) -> tuple[str, str]:
    """choose_folder without a window: every step right away."""
    stappen, antwoord = choose_folder(p), None
    while True:
        try:
            cmd = stappen.send(antwoord)
        except StopIteration as klaar:
            return klaar.value
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            antwoord = (r.returncode, r.stdout, r.stderr)
        except (OSError, subprocess.SubprocessError) as e:
            antwoord = (1, "", str(e))


def notify(titel: str, tekst: str) -> None:
    if shutil.which("notify-send"):
        try:
            subprocess.run(["notify-send", "-a", t("Cloud-back-up", "Cloud backup"), "-i", "bugos-backup", titel,
                            note_text(tekst)],
                           capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            pass
