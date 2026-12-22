#!/usr/bin/env python3
"""Test van 'Haal alles van je oude pc': bestanden slimmer (E) en alles terugdraaien (F).

Wat we testen, met een nep-thuismap in een tijdelijke map en nep-programma's (aan je eigen computer verandert niets):
  - het overzicht noemt de nieuwe onderdelen: andere mappen, lettertypen, e-mail (Thunderbird en Outlook);
  - extra folders go to your home folder under their own name, also one with a no-break space or an emoji in it;
    '.config' never becomes a hidden folder there, and a folder that is not on the stick is named afterwards;
  - a file of an extra folder whose name is taken gets a second name, 'cv (2).txt', and the same file never comes twice;
  - lettertypen in ~/.local/share/fonts/Van Windows, zonder iets te overschrijven;
  - Thunderbird: het profiel zonder wachtwoorden, cookies en ImapMail; Windows-paden uit prefs.js; een nieuw
    profiles.ini met dat profiel als standaard (Thunderbird nog niet geïnstalleerd: 'installeer hem in de Winkel');
  - Outlook-bestanden in Documenten, met eerlijke uitleg; OneDrive-bestanden die niet meekwamen: zeggen welke;
  - Firefox als Flatpak: BugOS vindt het profiel ook in ~/.var/app/org.mozilla.firefox;
  - het logboek: rsync-regels lezen (nooit iets buiten de doelmap), een oude waarde telt maar één keer;
  - terugdraaien: bestanden naar de prullenbak, een bestand dat je zelf veranderde blijft staan, lege mappen weg,
    instellingen terug (taal vóór de notatie), wifi en printers eruit, het Thunderbird-profiel naar de prullenbak en
    profiles.ini zoals het was;
  - het venster: 'Alles terugdraaien' staat er zodra er een logboek is, en werkt;
  - the window: how it went, and what you still do yourself, stays when the stick is out, and can be opened again.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_switch_slimmer.py
"""

from __future__ import annotations

import contextlib
import errno
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TMP = Path(tempfile.mkdtemp(prefix="bugos-switch-slimmer-"))
THUIS = TMP / "thuis"
(THUIS / ".config").mkdir(parents=True)
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), XDG_DATA_HOME=str(THUIS / ".local/share"),
                  XDG_CACHE_HOME=str(THUIS / ".cache"), LC_ALL="nl_NL.UTF-8", LANG="nl_NL.UTF-8", BUGOS_LSBLK="")
os.environ.pop("LANGUAGE", None)
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)
os.environ.pop("XDG_RUNTIME_DIR", None)

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


# ======================================================================= nep-programma's ===
# Alleen wat hier nodig is. Geen flatpak en geen thunderbird in het PATH: Thunderbird is 'nog niet geïnstalleerd'.
NEP = TMP / "nep-bin"
NEP.mkdir()
LOG = TMP / "opdrachten.log"
LOG.write_text("")


def nep(naam: str, inhoud: str) -> None:
    (NEP / naam).write_text("#!/usr/bin/bash\n" + inhoud)
    (NEP / naam).chmod(0o755)


for naam in ("kwriteconfig6", "plasma-apply-wallpaperimage", "fc-cache", "bugos-theme"):
    nep(naam, f'echo "{naam} $*" >> "{LOG}"\nexit 0\n')
nep("kreadconfig6", 'while [ $# -gt 0 ]; do [ "$1" = --default ] && { echo "$2"; exit 0; }; shift; done\n')
nep("xdg-user-dir", "exit 1\n")
nep("nmcli", f'echo "nmcli $*" >> "{LOG}"\nexit 0\n')
nep("lpadmin", f'echo "lpadmin $*" >> "{LOG}"\nexit 0\n')
nep("lpoptions", f'echo "lpoptions $*" >> "{LOG}"\nexit 0\n')
os.environ["PATH"] = f"{NEP}:/usr/bin:/bin"


def log() -> str:
    return LOG.read_text()


import bugos_base  # noqa: E402
import bugos_config as bi  # noqa: E402
import bugos_overstap_bestanden as ob  # noqa: E402
import bugos_overstap_firefox as ff  # noqa: E402
import bugos_overstap_logboek as lb  # noqa: E402
import bugos_overstap_toepassen as ot  # noqa: E402

bi.ben_beheerder = lambda: True   # lpadmin direct, zonder pkexec


def stick(naam: str, data: dict) -> Path:
    """Een nep-stick zoals BugOS Switch (Windows) hem sinds 'bestanden slimmer' maakt."""
    s = TMP / naam / "BugOS-Switch"
    (s / "Documents").mkdir(parents=True)
    (s / "Documents" / "brief.txt").write_text("brief")
    (s / "Extra" / "Foto's 2019" / "Vakantie").mkdir(parents=True)
    (s / "Extra" / "Foto's 2019" / "Vakantie" / "strand.txt").write_text("strand")
    (s / "Extra" / "geheim").mkdir(parents=True)
    (s / "Lettertypen").mkdir()
    (s / "Lettertypen" / "MijnLetter.ttf").write_bytes(b"ttf" * 10)
    (s / "Lettertypen" / "leesmij.txt").write_text("geen lettertype")
    p = s / "Thunderbird" / "abcd.default-release"
    (p / "Mail" / "Local Folders").mkdir(parents=True)
    (p / "ImapMail" / "imap.example.com").mkdir(parents=True)
    (p / "Mail" / "Local Folders" / "Inbox").write_text("From x")
    (p / "ImapMail" / "imap.example.com" / "INBOX").write_text("kopie van de server")
    (p / "prefs.js").write_text('user_pref("mail.server.server1.directory", "C:\\\\Users\\\\x\\\\Mail");\n'
                                'user_pref("mail.server.server1.directory-rel", "[ProfD]Mail/Local Folders");\n')
    for geheim in ("logins.json", "key4.db", "cookies.sqlite"):
        (p / geheim).write_text("GEHEIM")
    (s / "Outlook").mkdir()
    (s / "Outlook" / "thuis.pst").write_bytes(b"pst")
    (s / "bugos-switch.json").write_text(json.dumps(data), encoding="utf-8")
    return s


DATA = {
    "versie": 2, "computer": "LAPTOP-PIET", "gebruiker": "piet", "mappen": ["Documents"],
    "extra": [{"naam": "Foto's 2019", "map": "Extra/Foto's 2019", "van": "D:\\Foto's 2019"},
              {"naam": ".config", "map": "Extra/geheim"},          # verborgen map in je Thuismap: nooit
              {"naam": "Weg", "map": "../../buiten"}],             # buiten de stick: nooit
    "lettertypen": {"map": "Lettertypen", "aantal": 1},
    "thunderbird_profiel": "Thunderbird/abcd.default-release",
    "outlook": {"pst": ["Outlook/thuis.pst", "Documents/bestaat-niet.pst"]},
    "cloud": {"aantal": 3, "bytes": 1000, "voorbeelden": ["foto.jpg", "lijst.xlsx"], "meegenomen": False},
}
S = stick("stick", DATA)
I = ot.info(S)

# ============================================================================== het overzicht ===
delen = [o.sleutel for o in ot.onderdelen(S)]
klopt({"bestanden", "extra", "lettertypen", "mail"} <= set(delen),
      f"overzicht: andere mappen, lettertypen en e-mail staan erin ({delen})")
klopt([n for n, _p in ob.extra_mappen(S, I)] == ["Foto's 2019", "config"],
      "extra folders: a hidden name (.config) loses its dot, a path outside the stick does not count")
uitleg = {o.sleutel: o.uitleg for o in ot.onderdelen(S)}
klopt("Thunderbird" in uitleg["mail"] and "Outlook" in uitleg["mail"] and "wachtwoord" in uitleg["mail"],
      "overzicht: e-mail noemt Thunderbird (zonder wachtwoorden) en Outlook")
klopt([p.name for p in ob.lettertypen_op_stick(S, I)] == ["MijnLetter.ttf"], "lettertypen: alleen echte lettertypen")
# VM-test 2026-11-16: 'lijn:tekst' en 'lijn:mail' bestonden niet: lege tegeltjes. Elk icoon moet echt bestaan.
import re as _re  # noqa: E402
_ui = (PY / "bugos_ui.py").read_text(encoding="utf-8")
_lijn = set(_re.findall(r"^    \"([a-z_]+)\": '<", _ui[_ui.index("LIJN = {"):], _re.M))
_iconen = {o.icoon[5:] for o in ot.onderdelen(S) if o.icoon.startswith("lijn:")}
klopt(_iconen and _iconen <= _lijn, f"overzicht: elk icoon bestaat echt (mist: {sorted(_iconen - _lijn)})")
klopt(next(o.uitleg for o in ot.onderdelen(S) if o.sleutel == "lettertypen").startswith("1 lettertype dat"),
      "overzicht: '1 lettertype' (niet '1 lettertypen')")

# Programma's: een Winkel-app die al op de computer staat, is 'al' (Openen), niet 'In de Winkel' (VM-test).
_regels = [{"patroon": __import__("re").compile("Steam"), "soort": "winkel", "id": "com.valvesoftware.Steam",
            "naam": "Steam", "nl": "x", "en": "x"},
           {"patroon": __import__("re").compile("Spotify"), "soort": "winkel", "id": "com.spotify.Client",
            "naam": "Spotify", "nl": "x", "en": "x"}]
_sug, _rest = ot.suggesties([{"naam": "Steam"}, {"naam": "Spotify"}], _regels, {"com.valvesoftware.Steam"})
klopt([(s.naam, s.soort) for s in _sug] == [("Spotify", "winkel"), ("Steam", "al")],
      "programma's: Steam staat er al ('al', na de Winkel-apps), Spotify nog niet ('winkel')")

# ================================================================================ het logboek ===
lb.ACTIEF = lb.Logboek()
lb.ACTIEF.begin("LAPTOP-PIET", "piet")

# rsync-logboek lezen: nieuw bestand en nieuwe map; '../' en een absoluut pad nooit.
RLOG = TMP / "rsync.log"
RLOG.write_text("2026/11/16 19:30:01 [123] building file list\n"
                "2026/11/16 19:30:01 [123] cd+++++++++ Vakantie/\n"
                "2026/11/16 19:30:01 [123] >f+++++++++ Vakantie/strand.txt\n"
                "2026/11/16 19:30:01 [123] >f+++++++++ ../buiten.txt\n"
                "2026/11/16 19:30:01 [123] >f+++++++++ /etc/passwd\n"
                "2026/11/16 19:30:01 [123] >f..t...... al-er.txt\n")
_b, _m = lb.lees_rsync_log(RLOG, THUIS / "Foto's 2019")
RLOG2 = TMP / "rsync2.log"
RLOG2.write_text("2026/11/16 19:30:01 [123] cd+++++++++ ./\n")
_b2, _m2 = lb.lees_rsync_log(RLOG2, THUIS / "Nieuw")
klopt(_m2 == [THUIS / "Nieuw"], "rsync-logboek: 'cd+++++++++ ./' = de doelmap zelf is nieuw (ook weg bij terugdraaien)")
klopt([str(p) for p in _b] == [str(THUIS / "Foto's 2019" / "Vakantie" / "strand.txt")]
      and [str(p) for p in _m] == [str(THUIS / "Foto's 2019" / "Vakantie")],
      "rsync-logboek: alleen nieuwe bestanden en mappen, nooit iets buiten de doelmap")

# Een oude waarde telt maar één keer (twee keer overzetten: terug naar hoe het vóór de eerste keer was).
lb.onthoud("instelling", naam="donker", oud=False)
lb.onthoud("instelling", naam="donker", oud=True)
klopt([a["oud"] for a in lb.ACTIEF.data["acties"] if a.get("naam") == "donker"] == [False],
      "logboek: van een instelling telt alleen de eerste oude waarde")
lb.ACTIEF.data["acties"].clear()

# ======================================================================= de stappen zelf ===
bo_stappen = None


def laad(naam: str, programma: str):
    lader = importlib.machinery.SourceFileLoader(naam, str(BIN / programma))
    spec = importlib.util.spec_from_loader(naam, lader)
    m = importlib.util.module_from_spec(spec)
    sys.modules[naam] = m
    lader.exec_module(m)
    return m


bo = laad("bugos_overstap_slimmer", "bugos-switch")
bo.gebruikersmap = lambda xdg, standaard: THUIS / standaard
(THUIS / "Documents").mkdir(exist_ok=True)
(THUIS / "Documents" / "brief.txt").write_text("mijn eigen brief")   # bestaat al: nooit overschrijven

for _p in S.rglob("*"):
    _p.chmod(0o755)   # as every file on a stick from Windows looks (exFAT, NTFS)
stappen_ = bo.stappen(S, True, True)
klopt(any(str(THUIS / "Foto's 2019") + "/" == c[-1] for _t, c in stappen_)
      and all(any(x.startswith("--log-file=") for x in c) for _t, c in stappen_),
      "stappen: de extra map gaat naar de Thuismap, en elke rsync schrijft een logboek")
for _t, cmd in stappen_:
    import subprocess
    subprocess.run(cmd, capture_output=True)
    bo.na_rsync(cmd)
klopt((THUIS / "Foto's 2019" / "Vakantie" / "strand.txt").read_text() == "strand"
      and (THUIS / "Documents" / "brief.txt").read_text() == "mijn eigen brief",
      "extra map staat in de Thuismap; je eigen brief is niet overschreven")
klopt(not (THUIS / "Foto's 2019" / "Vakantie" / "strand.txt").stat().st_mode & 0o111,
      "B186: a file from Windows is not a program in BugOS")
_nieuw = [a["pad"] for a in lb.ACTIEF.data["acties"] if a["soort"] == "bestand"]
klopt(str(THUIS / "Foto's 2019" / "Vakantie" / "strand.txt") in _nieuw
      and str(THUIS / "Documents" / "brief.txt") not in _nieuw,
      "logboek: het nieuwe bestand staat erin, je eigen brief (al op BugOS) niet")

# B067: a folder on Windows can have any name. It goes to your home folder under exactly that name; only a name that
# would be hidden there loses its dot (programs read their settings in ~/.config), and too long a name is cut.
FAMILY = "Family \U0001F468\u200D\U0001F469\u200D\U0001F467"
LONG = "\u5199\u771f" * 60   # 120 characters, 360 bytes: more than a file system on Linux takes
ODD = {"Photos\u00a02019": "Photos\u00a02019", FAMILY: FAMILY, "\u5199\u771f\u30002019": "\u5199\u771f\u30002019",
       ".ssh": "ssh", ".config": "config", LONG: LONG[:85]}


def names_stick() -> Path:
    s = TMP / "names" / "BugOS-Switch"
    shutil.rmtree(s, ignore_errors=True)
    extra = [{"naam": n, "map": f"Extra/{n}" if n != LONG else "Extra/long", "van": f"D:\\{n}"} for n in ODD]
    for e in extra:
        (s / e["map"]).mkdir(parents=True)
        (s / e["map"] / "file.txt").write_text(e["naam"])
    extra += [{"naam": "Lost folder", "map": "Extra/Lost folder", "van": "D:\\Lost folder"},
              {"naam": "\0\ud800"}, "junk"]
    (s / "bugos-switch.json").write_text(json.dumps({"versie": 2, "computer": "PC", "extra": extra}), encoding="utf-8")
    return s


NAMES = names_stick()
klopt([n for n, _p in ob.extra_mappen(NAMES, ot.info(NAMES))] == list(ODD.values()),
      f"B067: every extra folder on the stick counts, whatever its name ({ob.extra_mappen(NAMES, ot.info(NAMES))})")
(THUIS / ".config" / "file.txt").unlink(missing_ok=True)
for _t, cmd in bo.stappen(NAMES, False, True):
    subprocess.run(cmd, capture_output=True)
    bo.na_rsync(cmd)
klopt(all((THUIS / home / "file.txt").is_file() and (THUIS / home / "file.txt").read_text() == name
          for name, home in ODD.items()), "B067: each one is in the home folder, under its own name")
klopt(not (THUIS / ".ssh").exists() and not (THUIS / ".config" / "file.txt").exists(),
      "B067: nothing from the stick lands in a hidden folder of your home folder")
klopt({str(THUIS / home / "file.txt") for home in ODD.values()}
      <= {a["pad"] for a in lb.ACTIEF.data["acties"] if a["soort"] == "bestand"},
      "B067: undo knows the files in those folders")
for home in ODD.values():
    shutil.rmtree(THUIS / home, ignore_errors=True)
lb.ACTIEF.data["acties"] = [a for a in lb.ACTIEF.data["acties"] if not a["pad"].startswith(
    tuple(str(THUIS / home) for home in ODD.values()))]

# B068: an extra folder can hold a file with a name that your home folder already has (D:\Documents beside
# C:\Documents). Both stay: the new one becomes 'cv (2).txt', like in Files. The same file does not come twice.
MINE = {"cv.txt": "cv C", "same.txt": "same", "plans/a.txt": "C", "note": "a file", "thing/x.txt": "in a folder"}
THEIRS = {"cv.txt": "cv D", "same.txt": "same", "plans/a.txt": "D", "note/in.txt": "in a folder", "thing": "a file",
          "new.txt": "only D"}
BOTH = {**MINE, "cv (2).txt": "cv D", "plans/a (2).txt": "D", "note (2)/in.txt": "in a folder", "thing (2)": "a file",
        "new.txt": "only D"}


def put_files(folder: Path, files: dict[str, str], when: int) -> None:
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
        os.utime(folder / name, (when, when))


def all_files(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): p.read_text() for p in folder.rglob("*") if p.is_file()}


def run_steps(s: Path, six: bool = False) -> list[str]:
    """The copy steps of the extra folders (or of the six), run like the window does; how each one went."""
    went = []
    for _t, cmd in bo.stappen(s, six, not six):
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        bo.na_rsync(cmd)
        went.append(bo.uitslag(r.returncode, cmd, r.stdout))
    return went


CLASH = TMP / "clash" / "BugOS-Switch"
WORK = THUIS / "Work"
put_files(CLASH / "Extra" / "Work", THEIRS, 1_700_000_000)
(CLASH / "bugos-switch.json").write_text(json.dumps({"versie": 2, "extra": [{"naam": "Work", "map": "Extra/Work"}]}))
put_files(WORK, MINE, 1_600_000_000)
for _p in CLASH.rglob("*"):
    _p.chmod(0o755)   # as every file on a stick from Windows looks (exFAT, NTFS)
_went = run_steps(CLASH)
klopt(all_files(WORK) == BOTH and _went[-1:] == ["goed"],
      f"B068: a file whose name is taken stays beside the other one as '(2)' ({_went}, {sorted(all_files(WORK))})")
_second = {p.name: oct(p.stat().st_mode & 0o777) for p in WORK.rglob("*(2)*") if p.is_file()}
klopt(_second and all(not int(m, 8) & 0o111 for m in _second.values()),
      f"B068: and it is not marked as a program ({_second})")
_undo = {a["pad"] for a in lb.ACTIEF.data["acties"] if a["soort"] == "bestand"}
klopt({str(WORK / n) for n in set(BOTH) - set(MINE)} == {p for p in _undo if p.startswith(str(WORK))},
      "B068: undo knows exactly the files that came from the stick")
_went = run_steps(CLASH)
klopt(all_files(WORK) == BOTH and _went[-1:] == ["goed"],
      f"B068: transferring a second time makes no more copies ({_went}, {sorted(all_files(WORK))})")
_long = "x" * 251 + ".txt"   # as long as a name can be: there is no room for ' (2)'
put_files(CLASH / "Extra" / "Work", {_long: "D"}, 1_700_000_000)
put_files(WORK, {_long: "C"}, 1_600_000_000)
_went = run_steps(CLASH)
klopt((WORK / _long).read_text() == "C" and _went[-1:] == ["deels"],
      f"B068: a file that cannot get a second name counts as left behind ({_went})")
(CLASH / "Extra" / "Work" / _long).unlink()


def full_disk(*_a, **_k):
    raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))


import bugos_files_acties as fa  # noqa: E402
(WORK / "cv (2).txt").unlink()
_cmd, _err, _copy = bo.stappen(CLASH, False, True)[-1][1], io.StringIO(), fa.kopieer_een
fa.kopieer_een = full_disk
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_err):
    _code = ob.main(_cmd[-3:])
fa.kopieer_een = _copy
klopt(bo.uitslag(_code, _cmd, _err.getvalue()) == "vol",
      f"B068: a full disk is told as a full disk, on stderr like rsync does ({_code}, {_err.getvalue()!r})")
shutil.rmtree(WORK)
lb.ACTIEF.data["acties"] = [a for a in lb.ACTIEF.data["acties"] if not a["pad"].startswith(str(WORK))]

# B244: an extra folder with the name of a file of yours goes beside that file, as 'Notes (2)', like in Files. The
# folders after it come along too, and the next time it goes into that same folder.
NOTES = TMP / "notes" / "BugOS-Switch"
_full = "n" * 255   # as long as a name can be
_taken = {"Notes": "Notes (2)", "Gone": "Gone (2)", _full: _full[:251] + " (2)", "Work": "Work"}
for _n in _taken:
    put_files(NOTES / "Extra" / _n, {"a.txt": _n}, 1_700_000_000)
(NOTES / "bugos-switch.json").write_text(json.dumps({"versie": 2, "extra": [
    {"naam": n, "map": f"Extra/{n}"} for n in _taken]}))
(THUIS / "Notes").write_text("a file of mine")
(THUIS / "Gone").symlink_to("not there any more")
(THUIS / _full).write_text("a file of mine")
for _time in ("first", "second"):
    _went = run_steps(NOTES)
    klopt(set(_went) == {"goed"} and all((THUIS / there / "a.txt").is_file() for there in _taken.values())
          and (THUIS / "Notes").read_text() == "a file of mine" and (THUIS / "Gone").is_symlink()
          and not (THUIS / "Notes (3)").exists(),
          f"B244: an extra folder with the name of a file goes beside it, {_time} time ({_went}, "
          f"{sorted(p.name[-20:] for p in THUIS.iterdir())})")
klopt({str(THUIS / there / "a.txt") for there in _taken.values()}
      <= {a["pad"] for a in lb.ACTIEF.data["acties"] if a["soort"] == "bestand"}, "B244: undo knows the files in there")


def tidy_notes() -> None:
    for there in _taken.values():
        shutil.rmtree(THUIS / there, ignore_errors=True)


tidy_notes()
lb.ACTIEF.data["acties"] = [a for a in lb.ACTIEF.data["acties"] if not a["pad"].startswith(
    tuple(str(THUIS / there) for there in _taken.values()))]

# B245: the same for the six folders: a file with a name that you have already stayed on the stick, and nothing said so.
SIX, MUSIC = TMP / "six" / "BugOS-Switch", THUIS / "Music"
put_files(SIX / "Music", THEIRS, 1_700_000_000)
(SIX / "bugos-switch.json").write_text(json.dumps({"versie": 2, "mappen": ["Music"]}))
put_files(MUSIC, MINE, 1_600_000_000)
for _time in ("first", "second"):
    _went = run_steps(SIX, True)
    klopt(all_files(MUSIC) == BOTH and _went[-1:] == ["goed"],
          f"B245: the six folders keep both files too, {_time} time ({_went}, {sorted(all_files(MUSIC))})")
_undo = {a["pad"] for a in lb.ACTIEF.data["acties"] if a["soort"] == "bestand" and a["pad"].startswith(str(MUSIC))}
klopt({str(MUSIC / n) for n in set(BOTH) - set(MINE)} == _undo, "B245: undo knows exactly the files from the stick")
# What came along earlier and what you changed since is yours now: the old one does not come beside it.
put_files(CLASH / "Extra" / "Work", THEIRS, 1_700_000_000)
put_files(WORK, MINE, 1_600_000_000)
run_steps(CLASH)
for _folder, _stick, _six in ((MUSIC, SIX, True), (WORK, CLASH, False)):
    _mine = {**BOTH, "new.txt": "changed since", "cv (2).txt": "changed since, and longer"}
    put_files(_folder, {n: t for n, t in _mine.items() if BOTH[n] != t}, 1_750_000_000)
    _went = run_steps(_stick, _six)
    klopt(all_files(_folder) == _mine and _went[-1:] == ["goed"],
          f"B245: a file that came along earlier and that you changed does not come again ({_folder.name}, "
          f"{sorted(set(all_files(_folder)) - set(_mine))})")
# A folder that is a link to another disk is that folder: the files go in there.
_disk = TMP / "other disk"
_disk.mkdir()
for _folder, _stick, _six in ((MUSIC, SIX / "Music", True), (WORK, CLASH / "Extra" / "Work", False)):
    (_folder / "linked").symlink_to(_disk)
    put_files(_stick / "linked", {f"{_folder.name}.txt": "x"}, 1_700_000_000)
    run_steps(_stick.parent if _six else CLASH, _six)
    shutil.rmtree(_stick / "linked")
klopt(sorted(p.name for p in _disk.iterdir()) == ["Music.txt", "Work.txt"]
      and not (MUSIC / "linked (2)").exists() and not (WORK / "linked (2)").exists(),
      f"B245: files for a folder that is a link go in the folder behind it ({sorted(p.name for p in _disk.iterdir())})")
for _folder in (MUSIC, WORK, _disk):
    shutil.rmtree(_folder)
lb.ACTIEF.data["acties"] = [a for a in lb.ACTIEF.data["acties"] if not a["pad"].startswith((str(MUSIC), str(WORK)))]

u = ob.zet_lettertypen(S, I)
klopt((ob.lettertypen_map() / "MijnLetter.ttf").is_file() and u[0].soort == ot.GOED and "fc-cache" in log(),
      "lettertypen: in ~/.local/share/fonts/Van Windows, en fc-cache kent ze meteen")
klopt(ob.zet_lettertypen(S, I)[0].tekst.startswith("Ze stonden er al"), "lettertypen: een tweede keer: 'stonden er al'")

u = ob.zet_thunderbird(S, I)
# De map van de Thunderbird die de Winkel installeert (sinds 2026 org.mozilla.thunderbird, van Mozilla zelf).
TBMAP = THUIS / ".var" / "app" / "org.mozilla.thunderbird" / ".thunderbird"
_profiel = next(TBMAP.glob("*.van-windows"), None)
klopt(_profiel is not None and (_profiel / "Mail" / "Local Folders" / "Inbox").is_file(),
      "Thunderbird: het profiel staat klaar in de map van de Flatpak (ook al is hij nog niet geïnstalleerd)")
klopt(_profiel is not None and not any((_profiel / n).exists() for n in ("logins.json", "key4.db", "cookies.sqlite",
                                                                          "ImapMail")),
      "Thunderbird: geen wachtwoorden, geen cookies en geen ImapMail")
klopt(_profiel is not None and "C:\\\\" not in (_profiel / "prefs.js").read_text()
      and "directory-rel" in (_profiel / "prefs.js").read_text(),
      "Thunderbird: Windows-paden uit prefs.js weg, de '-rel'-variant blijft")
_ini = ff._ini(TBMAP / "profiles.ini")
klopt(any(_ini[s].get("Default") == "1" and _ini[s].get("Path") == getattr(_profiel, "name", "?")
          for s in _ini.sections()), "Thunderbird: een nieuw profiles.ini met dit profiel als standaard")
klopt(u and u[0].soort == ot.ZELF and "Winkel" in u[0].tekst,
      f"Thunderbird nog niet geïnstalleerd: 'installeer hem in de Winkel' ({u[0].tekst[:60] if u else ''})")
# Wie al een Thunderbird-Flatpak heeft, houdt die (2026-11): de oude org.mozilla.Thunderbird (op Flathub 'end-of-life'),
# de ESR-versie (daar verhuist Flathub de oude naartoe) of de nieuwe. Het profiel hoort dan in de map van díe
# Thunderbird, niet in een lege map van een andere. Een nep-flatpak zegt 'staat erop' voor de ids in NEP_THUNDERBIRD.
nep("flatpak", 'if [ "$1" = info ]; then case " ${NEP_THUNDERBIRD:-} " in *" $2 "*) exit 0 ;; esac; fi\nexit 1\n')
_tb = {}
for _ids in ("org.mozilla.Thunderbird", "org.mozilla.thunderbird_esr", "org.mozilla.thunderbird",
             "org.mozilla.Thunderbird org.mozilla.thunderbird"):
    os.environ["NEP_THUNDERBIRD"] = _ids
    _fp = ob.thunderbird_flatpak()
    _tb[_ids] = (_fp, ob.thunderbird_soort(), ob.thunderbird_map("flatpak", _fp))
os.environ["NEP_THUNDERBIRD"] = ""
_geen_tb = (ob.thunderbird_flatpak(), ob.thunderbird_soort(), ob.thunderbird_map(""))
os.environ.pop("NEP_THUNDERBIRD")
(NEP / "flatpak").unlink()   # de rest van de test gaat weer uit van 'geen flatpak'
_verwacht_tb = {i: (i, "flatpak", THUIS / ".var" / "app" / i / ".thunderbird")
                for i in ("org.mozilla.Thunderbird", "org.mozilla.thunderbird_esr", "org.mozilla.thunderbird")}
_verwacht_tb["org.mozilla.Thunderbird org.mozilla.thunderbird"] = _verwacht_tb["org.mozilla.thunderbird"]
klopt(_tb == _verwacht_tb and _geen_tb == ("", "", TBMAP),
      f"Thunderbird: de oude, de ESR- en de nieuwe Flatpak houden elk hun eigen map; staan er twee, dan wint die uit "
      f"de Winkel; geen: de map van de Winkel-Thunderbird ({_tb}, {_geen_tb})")

u = ob.zet_outlook(S, I, THUIS / "Documents")
klopt((THUIS / "Documents" / "Outlook-bestanden" / "thuis.pst").is_file() and u[0].soort == ot.ZELF
      and "Thunderbird" in u[0].tekst, "Outlook: .pst in Documenten/Outlook-bestanden, met eerlijke uitleg")
u = ob.cloud_uitslag(I)
klopt(u and "3 bestanden" in u[0].tekst and "foto.jpg" in u[0].tekst and "onedrive.live.com" in u[0].tekst,
      "OneDrive: zegt hoeveel er niet meekwamen, welke, en waar ze zijn")
klopt(ob.cloud_uitslag({"cloud": {"aantal": 3, "meegenomen": True}}) == [], "OneDrive: meegenomen = niets te zeggen")
u = ob.windows_deels_uitslag({"deels": ["Pictures", "Thunderbird"], "log": "copy-log.txt"})
klopt(len(u) == 1 and u[0].soort == ot.ZELF and "Thunderbird" in u[0].tekst and "copy-log.txt" in u[0].tekst,
      f"Windows 'deels': BugOS says which parts did not fully reach the stick, and where the file list is ({u})")
_said = {}
for _lang in ("en", "nl"):
    bugos_base.TAAL = _lang
    _said[_lang] = ob.windows_deels_uitslag({"deels": ["Pictures", "Lettertypen", "Work"]})[0].tekst
klopt("from Pictures, Fonts, Work could" in _said["en"] and "uit Afbeeldingen, Lettertypen, Work niet" in _said["nl"],
      f"B247: every part has its name in your language, the fonts too ({_said})")
klopt(ob.windows_deels_uitslag({"deels": []}) == [] and ob.windows_deels_uitslag({}) == []
      and ob.windows_deels_uitslag({"deels": "x"}) == [], "Windows 'deels': nothing (or junk) means nothing to say")

# Firefox als Flatpak: het profiel staat in ~/.var/app/org.mozilla.firefox/.mozilla/firefox.
FXF = THUIS / ".var" / "app" / "org.mozilla.firefox" / ".mozilla" / "firefox"
(FXF / "xyz.default-release").mkdir(parents=True)
(FXF / "profiles.ini").write_text("[Profile0]\nName=default-release\nIsRelative=1\nPath=xyz.default-release\nDefault=1\n")
klopt(ff.standaard_profiel() == FXF / "xyz.default-release",
      "Firefox als Flatpak: BugOS vindt het profiel in ~/.var/app/org.mozilla.firefox")

# Instellingen, wifi en printers: wat erbij kwam, in het logboek (met de oude waarde).
lb.onthoud("instelling", naam="regio", oud="nl_NL")
lb.onthoud("instelling", naam="taal", oud="nl")
lb.onthoud("wifi", naam="Thuis-5G", uuid="01234567-89ab-cdef-0123-456789abcdef")
lb.onthoud("printer", wachtrij="HP_LaserJet", naam="HP LaserJet")
lb.ACTIEF.uitslagen([ot.Uitslag("bestanden", ot.GOED, "Je bestanden staan op hun plek.")])
klopt("Thunderbird" in lb.Logboek().samenvatting() and "Firefox" not in lb.Logboek().samenvatting(),
      "logboek: de samenvatting noemt Thunderbird (niet 'Firefox of Thunderbird')")
klopt("LAPTOP-PIET" in lb.Logboek().samenvatting() and "wifi" in lb.Logboek().samenvatting(),
      f"logboek: de samenvatting noemt de computer en wat er kwam ({lb.Logboek().samenvatting()})")
lb.ACTIEF = None

# ============================================================================== terugdraaien ===
# Een bestand dat je na het overzetten zelf veranderde, blijft staan.
time.sleep(0.05)
_veranderd = THUIS / "Foto's 2019" / "Vakantie" / "strand.txt"
_veranderd.write_text("strand, met mijn eigen aantekening")
os.utime(_veranderd, (time.time() + 10, time.time() + 10))
_zet = []
bi.zet_taal = lambda c: _zet.append(("taal", c)) or True
bi.zet_regio = lambda c: _zet.append(("regio", c)) or True
LOG.write_text("")
uit = lb.terugdraaien()
_teksten = " | ".join(f"{x.deel}:{x.soort}:{x.tekst}" for x in uit)
PRUL = THUIS / ".local" / "share" / "Trash" / "files"
klopt(not (ob.lettertypen_map() / "MijnLetter.ttf").exists() and (PRUL / "MijnLetter.ttf").exists(),
      "terugdraaien: het lettertype staat in de prullenbak (niet echt weg)")
klopt(_veranderd.exists() and "strand.txt" in _teksten,
      "terugdraaien: een bestand dat je zelf veranderde, blijft staan (en dat staat erbij)")
klopt((THUIS / "Documents" / "brief.txt").read_text() == "mijn eigen brief",
      "terugdraaien: je eigen brief (stond er al) blijft precies zo")
klopt(not (THUIS / "Documents" / "Outlook-bestanden").exists(), "terugdraaien: de lege map Outlook-bestanden is weg")
klopt(_zet == [("taal", "nl"), ("regio", "nl_NL")], f"terugdraaien: eerst de taal, dan de notatie ({_zet})")
klopt("nmcli connection delete uuid 01234567-89ab-cdef-0123-456789abcdef" in log(),
      "terugdraaien: het wifi-netwerk van de stick gaat eruit (precies dat profiel, op uuid)")
klopt("lpadmin -x HP_LaserJet" in log(), "terugdraaien: de printer van je oude pc gaat eruit")
klopt(_profiel is not None and not _profiel.exists() and not (TBMAP / "profiles.ini").exists(),
      "terugdraaien: het Thunderbird-profiel naar de prullenbak, profiles.ini zoals het was (er was er geen)")
klopt(not lb.pad().exists() and any(lb.map_().glob("logboek-teruggedraaid-*.json")),
      "terugdraaien: het logboek heeft een andere naam (de volgende overstap begint schoon)")
klopt(lb.terugdraaien()[0].soort == ot.NIET, "terugdraaien zonder logboek: 'er is niets om terug te draaien'")
# VM-test 2026-11-16: na terugdraaien bleven lege mappen staan die BugOS zelf had gemaakt.
klopt(not (THUIS / ".local" / "share" / "fonts").exists() and not TBMAP.exists()
      and not (THUIS / ".var" / "app" / "org.mozilla.thunderbird").exists(),
      "terugdraaien: geen lege mappen van BugOS over (fonts, de Thunderbird-map)")
klopt("mail:goed:Je Thunderbird van Windows" in _teksten and "Taal en notatie" in _teksten,
      "terugdraaien: Thunderbird heet Thunderbird (niet 'Firefox'); taal teruggezet: 'zie je na opnieuw inloggen'")

# ============================================================================== the background ===
# B481: the BugOS desktop has no Plasma, so plasma-apply-wallpaperimage did nothing there: your Windows wallpaper never came and
# undo had nothing to put back. Now both go the way of Settings, on both desktops, and the picture that you had is kept for undo.
from PySide6.QtGui import QColor, QImage  # noqa: E402


def picture(path: Path, colour: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = QImage(64, 36, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    assert image.save(str(path))
    return path


def shown() -> str:
    """The colour of the background now (a JPEG gives #0000fe for blue), or 'own' for BugOS's own."""
    now = Path(bi.background_in_use())
    if not now.is_file():
        return "own" if now == _own else str(now)
    c = QImage(str(now)).pixelColor(9, 9)
    return {(1, 0, 0): "red", (0, 1, 0): "lime", (0, 0, 1): "blue", (1, 1, 0): "yellow"}[
        tuple(round(v) for v in (c.redF(), c.greenF(), c.blueF()))]


_appletsrc = THUIS / ".config" / "plasma-org.kde.plasma.desktop-appletsrc"
nep("plasma-apply-wallpaperimage", f"""echo "plasma-apply-wallpaperimage $*" >> "{LOG}"
[ -n "$BUGOS_SCHIL" ] && {{ echo "No such method evaluateScript"; exit 1; }}
printf '[Containments][1][Wallpaper][org.kde.image][General]\nImage=file://%s\n' "${{1// /%20}}" > "{_appletsrc}"
""")
_own = Path("/usr/share")   # stands in for BugOS's own package, /usr/share/wallpapers/bugos: a folder under /usr that is there
os.environ["BUGOS_ACHTERGRONDEN"] = str(_own / "contents")
_drive = picture(TMP / "drive" / "achtergrond.jpg", "blue").parent
for _desktop in ("the BugOS desktop", "BugOS classic"):
    os.environ.pop("BUGOS_SCHIL", None)
    if _desktop == "the BugOS desktop":
        os.environ["BUGOS_SCHIL"] = "1"
    for _before in ("own", "red", "lime"):
        for _p in (THUIS / ".config" / "bugos" / "achtergrond", _appletsrc, lb.pad()):
            _p.unlink(missing_ok=True)
        shutil.rmtree(bi.eigen_achtergrond_map(), ignore_errors=True)
        if _before != "own":   # a photo of your own, once with a space in its name
            assert bi.zet_achtergrond(str(picture(TMP / ("my photo.png" if _before == "red" else "photo.png"), _before)))
        LOG.write_text("")
        lb.ACTIEF = lb.Logboek()
        _seen = []
        for _windows in ("blue", "yellow"):   # a second transfer, from another computer: undo goes back to before the first
            picture(_drive / "achtergrond.jpg", _windows)
            _said = bo.achtergrond_zetten(_drive)
            _seen.append((_said[0].soort, shown()))
        lb.ACTIEF = None
        klopt(_seen == [(ot.GOED, "blue"), (ot.GOED, "yellow")] and ("plasma-apply" in log()) == (_desktop == "BugOS classic"),
              f"B481: {_desktop}, first {_before}: your Windows wallpaper is the background ({_seen}, {log()[:28]!r})")
        _said = [u.tekst for u in lb.terugdraaien() if u.deel == "achtergrond"]
        klopt(_said == ["Je vorige achtergrond is terug."] and shown() == _before and not list(lb.map_().glob("background*")),
              f"B481: {_desktop}: undo puts it back ({_before}: {_said}, {shown()}, {list(lb.map_().glob('background*'))})")
# A picture that cannot be shown (a drive that was pulled out too early) does not become an empty desktop.
os.environ["BUGOS_SCHIL"] = "1"
(_drive / "achtergrond.jpg").write_bytes(b"broken off")
_said = bo.achtergrond_zetten(_drive)
klopt(_said[0].soort == ot.ZELF and shown() == "lime", f"B481: a broken picture changes nothing ({_said[0].tekst}, {shown()})")
os.environ.pop("BUGOS_SCHIL")
os.environ.pop("BUGOS_ACHTERGRONDEN")

# ================================================================================= het venster ===
import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-test", "bugos-test", ["test"])
bugos_ui.maak_app = lambda *a, **k: app
_gevangen: list = []
bugos_ui.uitvoeren = lambda _app, w: _gevangen.append(w) or 0


def wacht(voorwaarde, ms: int = 15000) -> bool:
    klok = QElapsedTimer()
    klok.start()
    while not voorwaarde() and klok.elapsed() < ms:
        app.processEvents()
    return voorwaarde()


os.environ["BUGOS_SCHIJVEN"] = str(TMP / "geen-schijven")
bo.venster()
w = _gevangen[-1]
w.show()
app.processEvents()
klopt(not w.terug.isVisibleTo(w), "venster: zonder logboek geen 'Alles terugdraaien'")
w.close()


def lines(widget) -> list[str]:
    """The texts that you see in there (rows that were taken out are hidden, and go away a little later)."""
    return [x.text() for x in widget.findChildren(QLabel) if x.text().strip() and x.isVisibleTo(widget)]


def transfer(s: Path, only: set[str] | None = None):
    """The window with this stick, after a transfer of everything, or of these parts only."""
    os.environ["BUGOS_SCHIJVEN"] = str(s.parent)
    bo.venster()
    w = _gevangen[-1]
    w.show()
    app.processEvents()
    for part, switch in w.schakelaars.items():
        switch.setChecked(only is None or part in only)
    w.begin()
    wacht(lambda: not w.bezig() and (w.samenvatting.isVisibleTo(w) or not w.wachtrij))
    return w


NAMES = names_stick()
w = transfer(NAMES)
_l = " | ".join(lines(w.samenvatting))
klopt("Lost folder staat niet op de schijf" in _l and (THUIS / FAMILY / "file.txt").is_file() and w.af,
      f"B067: window: an extra folder that is not on the stick is named in the summary ({_l})")
w.close()
shutil.rmtree(NAMES / "Extra")
w = transfer(NAMES)
_l = " | ".join(lines(w.samenvatting)) if w.samenvatting.isVisibleTo(w) else w.melding.tekst.text()
klopt("Er is niets om over te zetten" in _l, f"B067: window: none of them on the stick: nothing to transfer ({_l})")
w.close()
for home in ODD.values():
    shutil.rmtree(THUIS / home, ignore_errors=True)
lb.pad().unlink(missing_ok=True)

# B068: D:\Documents beside C:\Documents, and a folder in it with the name of a file that you have.
put_files(CLASH / "Documents", {"cv.txt": "cv C"}, 1_600_000_000)
put_files(CLASH / "Extra" / "Documents", {"cv.txt": "cv D"}, 1_700_000_000)
put_files(WORK, MINE, 1_600_000_000)
(CLASH / "bugos-switch.json").write_text(json.dumps({"versie": 2, "mappen": ["Documents"], "extra": [
    {"naam": "Documents", "map": "Extra/Documents"}, {"naam": "Work", "map": "Extra/Work"}]}))
w = transfer(CLASH)
_l = " | ".join(lines(w.samenvatting))
_cv = [THUIS / "Documents" / "cv.txt", THUIS / "Documents" / "cv (2).txt"]
klopt([p.read_text() if p.is_file() else None for p in _cv] == ["cv C", "cv D"] and all_files(WORK) == BOTH
      and "(2) achter de naam" in _l and w.titel.text() == "Alles staat op BugOS",
      f"B068: window: both files are there, and the summary says why one has (2) ({w.titel.text()} | {_l})")
klopt("Je bestanden staan op hun plek." in lines(w.samenvatting), "B245: window: and only in the row it is about")
w.close()
put_files(MUSIC, MINE, 1_600_000_000)
w = transfer(SIX)
_l = lines(w.samenvatting)
klopt(all_files(MUSIC) == BOTH and "Je bestanden staan op hun plek. Bestanden met een naam die er al was, hebben (2) "
      "achter de naam." in _l and w.titel.text() == "Alles staat op BugOS",
      f"B245: window: the six folders keep both files, and the summary says why one has (2) ({w.titel.text()} | {_l})")
w.close()
# B248: the button with the keyboard is off during a transfer, and afterwards nothing had the keyboard.
_steps, bo.stappen = bo.stappen, lambda *_a: [("x", ["/usr/bin/false", "/from/", "/to/"])]
bo.venster()
w = _gevangen[-1]
w.show()
w.knop.setFocus()
w.knop.click()
bo.stappen = _steps
klopt(not w.knop.isEnabled() and wacht(lambda: not w.bezig()) and "Het lukte niet" in w.melding.tekst.text()
      and w.focusWidget() is w.knop,
      f"B248: window: after a transfer that failed the button has the keyboard: Enter tries again ({w.focusWidget()})")
w.knop.click()
wacht(lambda: not w.bezig() and w.samenvatting.isVisibleTo(w))
klopt(w.focusWidget() is w.knop and w.knop.text() == "Klaar",
      f"B248: window: after a transfer 'Done' has the keyboard ({w.focusWidget()})")
w.close()
shutil.rmtree(MUSIC)
put_files(MUSIC, {**MINE, _long: "C"}, 1_600_000_000)
put_files(SIX / "Music", {_long: "D"}, 1_700_000_000)
_err, _said = io.StringIO(), io.StringIO()
with contextlib.redirect_stderr(_err), contextlib.redirect_stdout(_said):
    _code = bo.zonder_venster(SIX)
klopt(all_files(MUSIC) == {**BOTH, _long: "C"} and _code == 2 and _err.getvalue().count("Muziek") == 1
      and "(2) achter de naam" in _said.getvalue(),
      f"B245: without a window too, and what could not come along is named once ({_code}, {_err.getvalue()!r}, "
      f"{_said.getvalue()!r})")
shutil.rmtree(MUSIC)
(SIX / "Music" / _long).unlink()
shutil.rmtree(WORK)
for p in _cv:
    p.unlink(missing_ok=True)
lb.pad().unlink(missing_ok=True)

w = transfer(NOTES)
_l = " | ".join(lines(w.samenvatting)) if w.samenvatting.isVisibleTo(w) else w.melding.tekst.text()
klopt("Notes (2), Gone (2)" in _l and (THUIS / "Work" / "a.txt").is_file() and w.titel.text() == "Alles staat op BugOS",
      f"B244: window: the folder with the name of a file is there under its new name, and so are the others ({_l})")
w.close()
tidy_notes()
for _n in ("Notes", "Gone", _full):
    (THUIS / _n).unlink()
lb.pad().unlink(missing_ok=True)

# B070: what Windows wrote down as not (completely) on the stick is in the summary, whatever is switched on.
_info = json.loads((CLASH / "bugos-switch.json").read_text())
_info |= {"deels": ["Work", "Thunderbird"], "log": "copy-log.txt",
          "cloud": {"aantal": 2, "voorbeelden": ["thesis.docx"], "meegenomen": False}}
(CLASH / "bugos-switch.json").write_text(json.dumps(_info))
for _only in ({"extra"}, {"bestanden"}):
    w = transfer(CLASH, _only)
    _l = " | ".join(lines(w.samenvatting))
    klopt("uit Work, Thunderbird" in _l and "copy-log.txt" in _l and "thesis.docx" in _l
          and w.titel.text() == "Bijna alles staat op BugOS",
          f"B070: window: only {_only} switched on: the summary says what Windows left out ({w.titel.text()} | {_l})")
    if _only == {"extra"}:
        w.timer.stop()
        shutil.move(CLASH, TMP / "stick-is-out")   # the last part (settings, a password) can take longer than that
        w.afgerond([])
        app.processEvents()
        shutil.move(TMP / "stick-is-out", CLASH)
        _l = " | ".join(lines(w.samenvatting))
        klopt("copy-log.txt" in _l and "thesis.docx" in _l and "Ze staan in je Thuismap: Documents, Work" in _l,
              f"B070: window: also when the stick is out before everything is done ({_l})")
    w.close()
_err = io.StringIO()
with contextlib.redirect_stderr(_err):
    bo.zonder_venster(CLASH)
klopt("copy-log.txt" in _err.getvalue() and "thesis.docx" in _err.getvalue(),
      f"B070: without a window it says both too ({_err.getvalue()!r})")

# B071: how it went, and what you still have to do yourself, stays when the stick is out, and can be opened again.
AWAY = TMP / "stick-is-out"


def look(w) -> tuple[str, str, bool, list[str]]:
    """The window as you see it after it looked at the drives again: title, red button (on?), and the summary."""
    w.ververs()
    app.processEvents()
    return (w.titel.text(), w.knop.text(), w.knop.isEnabled(),
            lines(w.samenvatting) if w.samenvatting.isVisibleTo(w) else [])


put_files(CLASH / "Extra" / "Work", {_long: "D"}, 1_700_000_000)   # this one cannot come along (see B068)
put_files(WORK, {_long: "C"}, 1_600_000_000)
w = transfer(CLASH, {"extra"})
_done = look(w)
klopt(_done[:3] == ("Bijna alles staat op BugOS", "Klaar", True) and "thesis.docx" in " ".join(_done[3])
      and "Een paar bestanden uit Work konden niet mee" in " ".join(_done[3]),
      f"B071: window: everything that is left to do is in the summary ({_done})")
shutil.move(CLASH, AWAY)
_out = look(w)
klopt(_out == _done and not w.kiezer.isVisibleTo(w), f"B071: window: the stick is out, the summary stays ({_out})")
shutil.move(AWAY, CLASH)
_in = look(w)
klopt(_in == _done, f"B071: window: the same stick back in (for copy-log.txt): the summary stays ({_in})")
os.utime(CLASH / "bugos-switch.json", (1, 1))
_other = look(w)
klopt(_other == ("Haal alles van je oude pc", "Overzetten", True, []) and not w.melding.isVisibleTo(w),
      f"B071: window: another stick: its overview, and no 'Done' any more ({_other}, {w.melding.tekst.text()!r})")
w.close()
shutil.move(CLASH, AWAY)
bo.venster()
w = _gevangen[-1]
w.show()
_new = look(w)
klopt(_new == ("Haal alles van je oude pc", "Overzetten", False, []) and w.last_time_knop.isVisibleTo(w),
      f"B071: window: opened again: ready for a drive, with a button for how it went ({_new})")
w.last_time_knop.setFocus()
w.last_time_knop.click()
_again = look(w)
klopt(_again == _done and not w.kiezer.isVisibleTo(w) and not w.last_time_knop.isVisibleTo(w),
      f"B071: window: that button opens the same summary ({_again})")
klopt(w.focusWidget() is w.knop, f"B071: window: and the keyboard is on 'Done' then ({w.focusWidget()})")
shutil.move(AWAY, CLASH)
_plug = look(w)
klopt(_plug == ("Haal alles van je oude pc", "Overzetten", True, []) and w.overzicht.isVisibleTo(w)
      and w.kiezer.isVisibleTo(w) and not w.melding.isVisibleTo(w),
      f"B071: window: a stick goes in: the overview of that stick, without the old summary ({_plug})")
for _part, _switch in w.schakelaars.items():
    _switch.setChecked(_part == "extra")
w.begin()
klopt(w.bezig() and not w.last_time_knop.isEnabled(), "B071: window: that button is off during a transfer")
wacht(lambda: not w.bezig() and w.samenvatting.isVisibleTo(w))
w.close()
bo.venster()
w = _gevangen[-1]
w.show()
klopt(w.overzicht.isVisibleTo(w) and w.last_time_knop.isVisibleTo(w) and w.last_time_knop.isEnabled(),
      "B071: window: opened again with the stick in: the overview, and that button")
w.teruggedraaid([ot.Uitslag("firefox", ot.ZELF, "Kies je vorige profiel.")])
app.processEvents()
shutil.move(CLASH, AWAY)
_out = look(w)
klopt("Kies je vorige profiel" in " ".join(_out[3]) and _out[0] == "Bijna alles staat op BugOS"
      and not w.overzicht.isVisibleTo(w),
      f"B071: window: after an undo, what is left to do stays too when the stick is out ({_out})")
shutil.move(AWAY, CLASH)
w.close()
_log = json.loads(lb.pad().read_text(encoding="utf-8"))
for _rows in (None, 5, ["x"]):
    lb.pad().write_text(json.dumps(dict(_log, uitslagen=_rows)), encoding="utf-8")
    try:
        _n, _error = lb.Logboek().oude_uitslagen(), ""
    except Exception as e:  # noqa: BLE001
        _n, _error = None, type(e).__name__
    klopt(_n == [], f"B071: a damaged list in the log ({_rows}): nothing to show, and no error ({_error or _n})")
_info = (CLASH / "bugos-switch.json").read_bytes()
(CLASH / "bugos-switch.json").unlink()
put_files(TMP / "second" / "BugOS-Switch" / "Documents", {"letter.txt": "letter"}, 1_600_000_000)
w = transfer(CLASH, {"extra"})
_done = look(w)
klopt("niet compleet" in " ".join(_done[3]) and not w.kiezer.isVisibleTo(w),
      "B071: window: a drive with half a copy: the summary says so")
os.environ["BUGOS_SCHIJVEN"] = str(TMP / "second")
_swap = look(w)
klopt(_swap == _done and w.kiezer.isVisibleTo(w) and w.kiezer_kop.isVisibleTo(w) and len(w.kiezer.kaarten) == 1,
      f"B071: window: swapped for another drive: the summary stays, and you can choose that drive ({_swap})")
os.environ["BUGOS_SCHIJVEN"] = str(CLASH.parent)
look(w)
next(iter(w.kiezer.kaarten.values())).click()
_first = look(w)
klopt(_first == _done and not w.kiezer.isVisibleTo(w),
      f"B071: window: the first drive again: nothing new, only the summary ({_first})")
for _how in ("swapped", "out, then in"):
    if _how == "swapped":
        os.environ["BUGOS_SCHIJVEN"] = str(TMP / "second")
        look(w)
        next(iter(w.kiezer.kaarten.values())).click()
    else:
        w = transfer(CLASH, {"extra"})
        os.environ["BUGOS_SCHIJVEN"] = str(TMP / "nothing")
        look(w)
        os.environ["BUGOS_SCHIJVEN"] = str(TMP / "second")
    _second = look(w)
    klopt(_second == ("Haal alles van je oude pc", "Overzetten", True, []) and w.overzicht.isVisibleTo(w)
          and w.melding.isVisibleTo(w) and "niet compleet" in w.melding.tekst.text(),
          f"B071: window: another drive with half a copy ({_how}): its overview, and it says so again ({_second}, "
          f"{w.melding.isVisibleTo(w)}, {w.melding.tekst.text()!r})")
    w.close()
(CLASH / "bugos-switch.json").write_bytes(_info)
shutil.rmtree(TMP / "second")
(CLASH / "Extra" / "Work" / _long).unlink()
shutil.rmtree(WORK)
for p in _cv:
    p.unlink(missing_ok=True)
lb.pad().unlink(missing_ok=True)
os.environ["BUGOS_SCHIJVEN"] = str(TMP / "geen-schijven")

# B634: a transfer that could not go on kept the title "Transferring…" and its progress bar.
os.environ["BUGOS_SCHIJVEN"] = str(CLASH.parent)
nep("rsync", 'echo "rsync: write failed: No space left on device (28)"\nexit 11\n')
w = transfer(CLASH, {"extra"})
_full = look(w)
klopt(_full == ("Nog niet alles staat op BugOS", "Overzetten", True, []) and "computer is vol" in w.melding.tekst.text()
      and not w.balk.isVisibleTo(w) and w.uitleg.text().startswith("Wat er al staat, blijft staan."),
      f"B634: window: the computer is full: the title says that not everything is here ({_full}, {w.uitleg.text()!r}, "
      f"progress bar {w.balk.isVisibleTo(w)})")
nep("rsync", "exec sleep 30\n")
w.begin()
_busy = w.titel.text()
w.gestopt = True                        # as 'Stop now' does
w.wachtrij.clear()
w.proces.terminate()
wacht(lambda: not w.bezig())
_stopped = look(w)
klopt(_busy == "Bezig met overzetten…" and _stopped == _full and "Gestopt" in w.melding.tekst.text(),
      f"B634: window: and the same after a stop ({_busy}, {_stopped})")
(NEP / "rsync").unlink()
w.begin()
wacht(lambda: not w.bezig() and w.samenvatting.isVisibleTo(w))
klopt(w.titel.text() == "Bijna alles staat op BugOS", f"B634: window: once more, and then it is done ({w.titel.text()})")
w.close()
for p in _cv:
    p.unlink(missing_ok=True)
shutil.rmtree(WORK, ignore_errors=True)
lb.pad().unlink(missing_ok=True)
os.environ["BUGOS_SCHIJVEN"] = str(TMP / "geen-schijven")

# B633: what could not go back is named in your language, in the words of Settings.
_names = {"taal": "nl", "regio": "nl_NL", "tijdzone": "Europe/Amsterdam", "toetsenborden": [["us", ""]], "donker": True}
_setters = {n: getattr(bi, n) for n in ("zet_taal", "zet_regio", "zet_tijdzone", "zet_toetsenborden", "zet_donker",
                                        "zet_aanwijzer", "zet_schaal")}
_said = {}
for _lang in ("en", "nl"):
    for _name in _setters:
        setattr(bi, _name, lambda *a: False)
    lb.ACTIEF = lb.Logboek()
    for _name, _old in _names.items():
        lb.onthoud("instelling", naam=_name, oud=_old)
    lb.onthoud("muis", sysnaam="event5", wat="snelheid", oud=0.0)
    lb.onthoud("schaal", oud=1.0, scherm="DP-1")
    lb.ACTIEF = None
    bugos_base.TAAL = _lang
    _said[_lang] = [u.tekst for u in lb.terugdraaien() if u.deel == "instellingen"]
bugos_base.TAAL = "nl"
for _name, _setter in _setters.items():
    setattr(bi, _name, _setter)
klopt(_said == {
    "en": ["Not everything could go back (date and time format, keyboard, language, light or dark, mouse, scale, time zone). "
           "Check Settings."],
    "nl": ["Niet alles kon terug (licht of donker, muis, notatie van datum en tijd, schaal, taal, tijdzone, toetsenbord). "
           "Kijk in Instellingen."]},
      f"B633: undo names the settings that could not go back in your language ({_said})")

# Een logboek met één bestand: dan staat het blok er, en de knop werkt.
_los = THUIS / "Documents" / "van-windows.txt"
_los.write_text("x")
boek = lb.Logboek()
boek.begin("WOONKAMER", "an")
boek.bestand_erbij(_los)
bo.venster()
w = _gevangen[-1]
w.show()
app.processEvents()
klopt(w.terug.isVisibleTo(w) and "WOONKAMER" in w.terug_tekst.text() and w.terug_knop.isEnabled(),
      f"venster: met een logboek staat 'Alles terugdraaien' er, met wat erin staat ({w.terug_tekst.text()[:70]})")
w.terug_knop.setFocus()
w.start_terugdraaien()
klopt(wacht(lambda: not w.bezig() and w.samenvatting.isVisibleTo(w)) and not _los.exists()
      and "Teruggedraaid" in w.melding.tekst.text() and not w.terug.isVisibleTo(w),
      "venster: terugdraaien zet het bestand in de prullenbak, zegt 'Teruggedraaid', en het blok verdwijnt")
klopt(w.focusWidget() is w.knop, f"B248: window: after an undo the main button has it too ({w.focusWidget()})")
w.close()

# B249: a damaged list of steps stopped the window, the end of a transfer and undo. Now the steps that make sense count.
_step = {"soort": "bestand", "pad": str(_los), "grootte": 1}
for _odd in (5, None, [], {"soort": []}, {"soort": "instelling", "naam": []}, "deep"):
    _los.write_text("x")
    lb.pad().write_text("[" * 200_000 if _odd == "deep" else json.dumps(
        {"computer": "WOONKAMER", "acties": [_step | {"tijd": _los.stat().st_mtime}, _odd]}))
    _error, _shown = "", False
    try:
        bo.venster()
        w = _gevangen[-1]
        w.show()
        _shown = w.terug.isVisibleTo(w)
        w.close()
        lb.terugdraaien()
    except Exception as e:  # noqa: BLE001
        _error = repr(e)
    if isinstance(_odd, dict):
        lb.pad().write_text(json.dumps({"acties": [_odd]}))
        lb.ACTIEF = lb.Logboek()
        lb.onthoud("schaal", oud=1.0, scherm="DP-1")
        lb.ACTIEF = None
        klopt("DP-1" in lb.pad().read_text(), f"B249: and what a new transfer changes is still written down ({_odd})")
        lb.pad().unlink()
    klopt(not _error and _shown == (_odd != "deep") and _los.exists() == (_odd == "deep"),
          f"B249: a log with a step {str(_odd)[:40]!r}: the window opens, and undo works ({_error[:60]}, {_shown}, "
          f"{_los.exists()})")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{fouten} fout(en)")
sys.exit(1 if fouten else 0)
