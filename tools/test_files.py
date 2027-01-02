#!/usr/bin/env python3
"""Test of BugOS Bestanden veilig met je bestanden omgaat.

Alles gebeurt in een tijdelijke map; je echte bestanden worden niet aangeraakt.
Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_files.py
"""

from __future__ import annotations

import ast
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))

TMP = Path(tempfile.mkdtemp(prefix="bugos-files-test-"))
os.environ["HOME"] = str(TMP / "thuis")
os.environ["XDG_DATA_HOME"] = str(TMP / "thuis" / ".local" / "share")
os.environ["XDG_CONFIG_HOME"] = str(TMP / "thuis" / ".config")
os.environ["BUGOS_LSBLK"] = ""  # geen echte schijven in de test
os.environ["LC_ALL"] = "nl_NL.UTF-8"  # de test kijkt naar de Nederlandse teksten
(TMP / "thuis" / ".config").mkdir(parents=True)

lader = importlib.machinery.SourceFileLoader("bestanden", str(ROOT / "system_files" / "usr" / "bin" / "bugos-files"))
spec = importlib.util.spec_from_loader("bestanden", lader)
b = importlib.util.module_from_spec(spec)
sys.modules["bestanden"] = b  # nodig voor @dataclass
lader.exec_module(b)
import bugos_drives as sch  # noqa: E402  (schijven herkennen en beheren)
# The System drive level (Users, Programs, System) points at folders of the test, not at /home and Flatpak's apps.
import bugos_files_drive as _drv  # noqa: E402

_DRV_USERS = TMP / "Gebruikers-test"
_DRV_PROGRAMS = TMP / "flatpak" / "app"
(_DRV_USERS / "bugie").mkdir(parents=True)
(_DRV_PROGRAMS / "org.example.App").mkdir(parents=True)
_drv.USERS_DIR, _drv.PROGRAMS_DIR = _DRV_USERS, _DRV_PROGRAMS
# Programs shows Store apps (the Flatpak folder above) and nothing of this computer's own apps (test_files_programs.py
# tests the rest of Programs).
import bugos_files_programs as _prg  # noqa: E402
_prg.SYSTEM_APPS_DIR = TMP / "geen-apps"

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


thuis = TMP / "thuis"
docs = thuis / "Documenten"
docs.mkdir()
(docs / "brief.txt").write_text("hallo bugie")
(docs / "map").mkdir()
(docs / "map" / "binnen.txt").write_text("binnenin")

# 1. vrije namen: nooit overschrijven
klopt(b.vrije_naam(docs / "nieuw.txt") == docs / "nieuw.txt", "vrije naam: bestaat niet, blijft gelijk")
klopt(b.vrije_naam(docs / "brief.txt") == docs / "brief (2).txt", "vrije naam: bestaat al, wordt 'brief (2).txt'")
klopt(b.vrije_naam(docs / "map") == docs / "map (2)", "vrije naam: map bestaat al, wordt 'map (2)'")

# 2. naar de prullenbak en weer terug
bestand, info = b.naar_prullenbak(docs / "brief.txt")
klopt(not (docs / "brief.txt").exists(), "prullenbak: bestand is weg uit Documenten")
klopt(bestand.exists() and info.exists(), "prullenbak: bestand en info staan in de prullenbak")
klopt(b.lees_herkomst(info) == docs / "brief.txt", "prullenbak: weet waar het vandaan kwam")
inhoud = b.prullenbak_inhoud()
klopt(len(inhoud) == 1 and inhoud[0][0] == bestand, "prullenbak: inhoud toont het bestand")
terug = b.terugzetten(bestand, info)
klopt(terug == docs / "brief.txt" and terug.read_text() == "hallo bugie", "terugzetten: weer op de oude plek, inhoud heel")
klopt(not info.exists(), "terugzetten: info-bestand opgeruimd")

# 3. twee keer hetzelfde weggooien: geen botsing
(docs / "kopie.txt").write_text("een")
b1, i1 = b.naar_prullenbak(docs / "kopie.txt")
(docs / "kopie.txt").write_text("twee")
b2, i2 = b.naar_prullenbak(docs / "kopie.txt")
klopt(b1 != b2 and b1.read_text() == "een" and b2.read_text() == "twee", "prullenbak: twee keer dezelfde naam, allebei bewaard")

# 4. terugzetten als er inmiddels iets anders staat: niets overschrijven
(docs / "kopie.txt").write_text("nieuw")
t1 = b.terugzetten(b1, i1)
klopt((docs / "kopie.txt").read_text() == "nieuw" and t1.read_text() == "een", "terugzetten: bestaand bestand blijft heel")

# 5. een oud bestand in de prullenbak zonder info wordt niet overschreven
wees = thuis / ".local" / "share" / "Trash" / "files" / "wees.txt"
wees.write_text("oud")
(docs / "wees.txt").write_text("nieuw")
b3, _i3 = b.naar_prullenbak(docs / "wees.txt")
klopt(wees.read_text() == "oud" and b3.read_text() == "nieuw", "prullenbak: los bestand zonder info blijft heel")

# 6. kopiëren en verplaatsen
doel = thuis / "Bureaublad"
doel.mkdir()
k = b.kopieer_een(docs / "map", doel, verplaats=False)
klopt(k == doel / "map" and (doel / "map" / "binnen.txt").read_text() == "binnenin", "kopiëren: map met inhoud gekopieerd")
k2 = b.kopieer_een(docs / "map", doel, verplaats=False)
klopt(k2 == doel / "map (2)", "kopiëren: tweede keer wordt 'map (2)'")
v = b.kopieer_een(docs / "kopie.txt", doel, verplaats=True)
klopt(v == doel / "kopie.txt" and not (docs / "kopie.txt").exists(), "verplaatsen: bestand verplaatst")
zelfde = b.kopieer_een(doel / "kopie.txt", doel, verplaats=True)
klopt(zelfde == doel / "kopie.txt" and zelfde.exists(), "verplaatsen naar dezelfde map: er gebeurt niets")
try:
    b.kopieer_een(docs / "map", docs / "map", verplaats=False)
    klopt(False, "map in zichzelf kopiëren wordt geweigerd")
except ValueError:
    klopt(True, "map in zichzelf kopiëren wordt geweigerd")
# 6b. gaat het halverwege mis (schijf vol, stick eruit), dan blijft er geen halve kopie achter
import shutil as _sh  # noqa: E402
_echt_copy2 = _sh.copy2


def _halverwege(bron, doel_, **kw):
    _echt_copy2(bron, doel_, **kw)
    if Path(bron).name == "binnen.txt":
        raise OSError(28, "No space left on device")


_echt_copytree = _sh.copytree
_sh.copytree = lambda s, d, **kw: _echt_copytree(s, d, copy_function=_halverwege, **kw)
voor = sorted(p.name for p in doel.iterdir())
try:
    b.kopieer_een(docs / "map", doel, verplaats=False)
    klopt(False, "kopie mislukt halverwege: fout gemeld")
except (OSError, _sh.Error):
    klopt(sorted(p.name for p in doel.iterdir()) == voor, "kopie mislukt halverwege: geen halve map achtergebleven")
_sh.copytree = _echt_copytree
# 6c. verplaatsen naar een andere schijf: eerst helemaal kopiëren, dan pas het origineel weg
_echt_rename = os.rename
_keer = []


def _andere_schijf(a, c):
    if not _keer:  # alleen de eerste poging (het verplaatsen zelf) zegt: andere schijf
        _keer.append(1)
        raise OSError(18, "Invalid cross-device link")
    return _echt_rename(a, c)


os.rename = _andere_schijf
import bugos_files_acties as _ac0  # noqa: E402
_ac = _ac0

_echt_hv0 = _ac0.hernoem_veilig
_ac0.hernoem_veilig = lambda a, c: (_andere_schijf(a, c), c)[1] if not _keer else _echt_hv0(a, c)   # (U384: renameat2)
(docs / "verhuis").mkdir()
(docs / "verhuis" / "a.txt").write_text("a")
v2 = b.kopieer_een(docs / "verhuis", doel, verplaats=True)
os.rename = _echt_rename
_ac0.hernoem_veilig = _echt_hv0
klopt(v2 == doel / "verhuis" and (v2 / "a.txt").read_text() == "a" and not (docs / "verhuis").exists()
      and not any(p.name.endswith(".bugos-bezig") for p in doel.iterdir()),
      "verplaatsen naar een andere schijf: alles over, origineel weg, geen tijdelijke map over")


# B076: only what is still what was copied is deleted from the old place. A file that arrived in the folder while it was
# moved, a file that was saved again and a file that a program is still writing stay there, and the message names them.
def _move_far(source: Path, meanwhile) -> tuple:
    """Move 'source' to 'doel' as if that is another drive; meanwhile() runs during 'Writing to the stick...'."""
    def far(a, c):
        if a == source:
            raise OSError(18, "Invalid cross-device link")
        return _echt_hv0(a, c)

    behind: list = []
    flush = _ac0.schrijf_weg
    _ac0.hernoem_veilig, _ac0.schrijf_weg = far, lambda p: (meanwhile(), flush(p))[1]
    try:
        return b.kopieer_een(source, doel, verplaats=True, achter=behind), behind
    finally:
        _ac0.hernoem_veilig, _ac0.schrijf_weg = _echt_hv0, flush


_project = docs / "project"
(_project / "sub").mkdir(parents=True)
(_project / "empty").mkdir()
for _n in ("a.txt", "report.odt", "sub/b.txt", "recording.mkv"):
    (_project / _n).write_text("version 1")


def _meanwhile() -> None:
    (_project / "download.pdf").write_text("just downloaded")
    (_project / "report.odt").write_text("version 2, an hour of work")
    (_project / "sub" / "new").mkdir()
    (_project / "sub" / "new" / "c.txt").write_text("new folder")


with open(_project / "recording.mkv", "ab"):   # a program that is still recording
    _moved, _behind = _move_far(_project, _meanwhile)
_left = {str(p.relative_to(_project)): p.read_text() for p in _project.rglob("*") if p.is_file()}
klopt(_left == {"download.pdf": "just downloaded", "report.odt": "version 2, an hour of work",
                "sub/new/c.txt": "new folder", "recording.mkv": "version 1"},
      f"B076: moving to another drive only deletes what is still what was copied ({_left})")
klopt(not (_project / "empty").exists() and (_moved / "empty").is_dir() and (_moved / "sub" / "b.txt").read_text() == "version 1",
      "B076: what did not change is in the new place and gone from the old one, empty folders too")
klopt(sorted(n for _p, n, _r in _behind) == ["project/download.pdf", "project/recording.mkv", "project/report.odt",
                                             "project/sub/new/c.txt"]
      and "ander programma" in dict((n, r) for _p, n, r in _behind).get("project/recording.mkv", ""),
      f"B076: ... and what stayed is named, with the reason ({_behind})")
_film = docs / "opname.mkv"
_film.write_text("minute one")
_moved, _behind = _move_far(_film, lambda: _film.write_text("minute one, minute two"))
klopt(_film.exists() and _film.read_text() == "minute one, minute two" and [n for _p, n, _r in _behind] == ["opname.mkv"],
      f"B076: one file that grew while it was moved stays too, with the message ({_behind})")
_film.write_text("minute one, minute two")
_moved, _behind = _move_far(_film, lambda: None)
klopt(not _film.exists() and _moved.read_text() == "minute one, minute two" and _behind == [],
      "B076: a file that did not change is moved like always")
_sh.rmtree(_project)
# ... and before an original is deleted, its copy has to be there, completely.
_project.mkdir()
for _n in ("a.txt", "b.txt", "c.txt"):
    (_project / _n).write_text("version 1")


def _lose_copies() -> None:
    (doel / "project" / "b.txt").unlink()
    (doel / "project" / "c.txt").write_text("vers")


_sh.rmtree(doel / "project", ignore_errors=True)
_moved, _behind = _move_far(_project, _lose_copies)
klopt(sorted(p.name for p in _project.glob("*")) == ["b.txt", "c.txt"] and sorted(n for _p, n, _r in _behind)
      == ["project/b.txt", "project/c.txt"], f"B126: an original is only deleted when its copy is there, completely ({_behind})")
_sh.rmtree(_project, ignore_errors=True)
_sh.rmtree(_moved)
klopt("staat nog op de oude plek" in _ac0.achter_uitleg([(_film, "opname.mkv", "x")], True)
      and "staan nog op de oude plek" in _ac0.achter_uitleg([(_film, "opname.mkv", "x")] * 2, True),
      "B076: the message is right for one file and for two")
# A translator gets the sentences about what stayed behind: the template only has whole texts, no choice inside t().
_spec_ct = importlib.util.spec_from_loader("collect", importlib.machinery.SourceFileLoader(
    "collect", str(ROOT / "tools" / "collect-translations.py")))
_collect = importlib.util.module_from_spec(_spec_ct)
_spec_ct.loader.exec_module(_collect)
_missing = {" It is still in its old place.", " They are still in their old place.",
            "1 item could not be deleted. It is still in the trash.",
            "{n} items could not be deleted. They are still in the trash."} - _collect.uit_python(Path(_ac0.__file__)) \
    - _collect.uit_python(Path(_ac0.__file__).with_name("bugos_files_bewerken.py"))
klopt(not _missing, f"B076, B119: the sentences about what stayed behind can be translated (not: {sorted(_missing)})")

# B086: one thing in a folder that cannot be copied (a socket or a pipe of a program, a file or folder you may not read)
# stays behind with its name and the true reason; the rest is copied. What was deleted while it was copied is no error.
import builtins as _builtins  # noqa: E402
import socket as _socket  # noqa: E402

_odd = docs / "odd"
_locked = (_odd / "secret.txt", _odd / "private")


def _make_odd() -> None:
    (_odd / "sub").mkdir(parents=True)
    (_odd / "private").mkdir()
    for n in ("a.jpg", "z.jpg", "sub/b.jpg", "secret.txt", "private/x.txt", "gone.lock"):
        (_odd / n).write_text("photo")
    os.mkfifo(_odd / "steam.pipe")
    sock = _socket.socket(_socket.AF_UNIX)
    sock.bind(str(_odd / "agent.sock"))
    sock.close()
    for p in _locked:
        p.chmod(0)


def _gone_first() -> bool:
    """Used as 'was Stop pressed?': a program deletes its lock file as soon as the copy starts."""
    (_odd / "gone.lock").unlink(missing_ok=True)
    return False


def _denied(real):
    """root may read everything: then these calls say no for the locked ones, like they do for an ordinary user."""
    def call(path=".", *a, **k):
        if not isinstance(path, int) and Path(os.fspath(path)) in _locked:
            if real is _real_calls[2]:
                return False
            raise PermissionError(13, "Permission denied", os.fspath(path))
        return real(path, *a, **k)
    return call


_real_calls = (_builtins.open, os.scandir, os.access)
if os.getuid() == 0:
    _builtins.open, os.scandir, os.access = map(_denied, _real_calls)
_make_odd()
_behind = []
try:
    _copy = b.kopieer_een(_odd, doel, verplaats=False, achter=_behind, stop=_gone_first)
    _said = {n: r for _p, n, r in _behind}
except OSError as e:
    _copy, _said = None, {"error": e.strerror or str(e)}
_there = sorted(str(p.relative_to(_copy)) for p in _copy.rglob("*") if p.is_file()) if _copy else []
klopt(_there == ["a.jpg", "sub/b.jpg", "z.jpg"] and sorted(_said) == ["odd/agent.sock", "odd/private", "odd/secret.txt",
                                                                      "odd/steam.pipe"]
      and all("speciaal bestand" in _said[f"odd/{n}"] for n in ("agent.sock", "steam.pipe"))
      and all("toestemming" in _said[f"odd/{n}"] for n in ("private", "secret.txt")),
      f"B086: a folder with a socket, a pipe and things you may not read: the rest is copied, those are named ({_there}, {_said})")
_alone = {}
for _n in ("secret.txt", "private", "agent.sock", "steam.pipe"):
    _behind = []
    try:
        _alone[_n] = (b.kopieer_een(_odd / _n, doel, verplaats=False, achter=_behind, stop=lambda: False),
                      [r for _p, _n2, r in _behind])
    except OSError as e:
        _alone[_n] = (e.strerror or str(e), [])
klopt(all(new is None and len(why) == 1 and ("toestemming" if n in ("secret.txt", "private") else "speciaal bestand") in why[0]
          for n, (new, why) in _alone.items()), f"B086: one of those on its own: named, with the same reason ({_alone})")
_moved, _behind = _move_far(_odd, lambda: None)
for _p in _locked:
    _p.chmod(0o700)
klopt(sorted(p.name for p in _odd.iterdir()) == ["agent.sock", "private", "secret.txt", "steam.pipe"]
      and (_moved / "sub" / "b.jpg").exists() and len(_behind) == 4,
      f"B086: moved to another drive: only those stay in the old place ({sorted(p.name for p in _odd.iterdir())})")
_builtins.open, os.scandir, os.access = _real_calls
_sh.rmtree(_odd)

# B087: a CD, a DVD or an ISO file opens with folders that you may only look into (0500) and files that you may only read.
# The copy stayed like that: you could not put anything in it, Delete said 'Permission denied', and with such a folder
# in it the trash could never be emptied.
import stat as _stat  # noqa: E402
import types as _types  # noqa: E402


def _read_only(folder: Path) -> Path:
    (folder / "Lesson 1").mkdir(parents=True)
    for p in (folder / "readme.txt", folder / "Lesson 1" / "a.pdf"):
        p.write_text("x")
        p.chmod(0o400)
    (folder / "Lesson 1").chmod(0o500)
    folder.chmod(0o500)
    return folder


def _rights(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): f"{_stat.S_IMODE(os.lstat(p).st_mode):o}" for p in (folder, *folder.rglob("*"))}


_kept = {".": "500", "Lesson 1": "500", "readme.txt": "400", "Lesson 1/a.pdf": "400"}
_cd = _read_only(TMP / "cd" / "Course")
_real_statvfs = os.statvfs
os.statvfs = lambda p: _types.SimpleNamespace(f_flag=os.ST_RDONLY) if str(p).startswith(str(_cd)) else _real_statvfs(p)
_from_cd, _file_from_cd = b.kopieer_een(_cd, doel, verplaats=False), b.kopieer_een(_cd / "readme.txt", doel, verplaats=False)
os.statvfs = _real_statvfs
klopt(_rights(_from_cd) == {".": "700", "Lesson 1": "700", "readme.txt": "600", "Lesson 1/a.pdf": "600"}
      and _rights(_file_from_cd) == {".": "600"},
      f"B087: a copy from a CD: you may change it ({_rights(_from_cd)}, {_rights(_file_from_cd)})")
_from_disk = b.kopieer_een(_cd, doel, verplaats=False)
klopt(_rights(_from_disk) == _kept, f"B087: a copy from an ordinary drive keeps its rights ({_rights(_from_disk)})")
for _p in (_from_cd, _from_disk):
    _ac0.delete_tree(_p)
_file_from_cd.unlink()


def _with_read_only_folders(home: Path) -> dict:
    """Everything that takes a folder away from its place, with a folder of yours that is read-only."""
    os.environ["XDG_DATA_HOME"] = str(home / "data")
    said: dict = {}

    def attempt(what: str, do) -> None:
        course = _read_only(home / what / "Course")
        try:
            said[what] = do(course)
        except OSError as e:
            said[what] = e.strerror

    def trash_and_back(course: Path):
        back = _ac0.terugzetten(*_ac0.naar_prullenbak(course))
        return back == course and _rights(back) == _kept and not _ac0.prullenbak_inhoud()

    def move(course: Path, far: bool = False):
        (home / "there" / course.parent.name).mkdir(parents=True)
        behind: list = []
        if far:
            _ac0.hernoem_veilig = lambda a, c: _other_drive(course, a, c)
        try:
            new = _ac0.kopieer_een(course, home / "there" / course.parent.name, True, behind)
        finally:
            _ac0.hernoem_veilig = _echt_hv0
        return _rights(new) == _kept and not course.exists() and not behind

    attempt("delete and put back", trash_and_back)
    attempt("move", move)
    attempt("move to another drive", lambda course: move(course, far=True))
    attempt("delete for good", lambda course: _ac0._delete_for_good(course) is None and not course.exists())
    attempt("clean up a half copy", lambda course: _ac0.ruim_op(course) is None and not course.exists())
    attempt("empty the trash", lambda course: bool(_ac0.naar_prullenbak(course.parent)) and _ac0.prullenbak_legen() == 0
            and not list((home / "data" / "Trash" / "files").iterdir()))
    return said


def _other_drive(source: Path, a: Path, c: Path) -> Path:
    if a == source:
        raise OSError(18, "Invalid cross-device link")
    return _echt_hv0(a, c)


_mine, _data_home = TMP / "mine", os.environ["XDG_DATA_HOME"]
_mine.mkdir()
if os.getuid() == 0:   # root may do everything: do this as somebody for whom the rights count
    TMP.chmod(0o711)
    os.chown(_mine, 54321, 54321)
    os.seteuid(54321)
try:
    _said = _with_read_only_folders(_mine)
finally:
    if os.getuid() == 0:
        os.seteuid(0)
        TMP.chmod(0o700)
    os.environ["XDG_DATA_HOME"] = _data_home
klopt(len(_said) == 6 and all(v is True for v in _said.values()),
      f"B087: a folder of yours that is read-only can be deleted, put back, moved and removed for good ({_said})")

# B122: cut and paste photos from an SD card with its lock on, or from a CD: they arrive, only the originals cannot go.
# That is not '0 of 3 moved' (do it again and you have everything twice): they were copied, and the originals stay.
import errno as _errno  # noqa: E402

_card = docs / "card"
_card.mkdir()
for _i in (1, 2, 3):
    (_card / f"IMG_{_i}.jpg").write_text(f"photo {_i}")
_real_unlink = os.unlink


def _locked_card(path, *a, **k):
    if Path(os.fspath(path)).parent == _card:
        raise OSError(_errno.EROFS, "Read-only file system", os.fspath(path))
    return _real_unlink(path, *a, **k)


def _from_card(source: Path) -> tuple:
    os.unlink = _locked_card
    try:
        new, behind = _move_far(source, lambda: None)
    except OSError as e:
        new, behind = None, [(source, source.name, f"raised: {e.strerror}")]
    finally:
        os.unlink = _real_unlink
    return new, behind


_new122, _behind = _from_card(_card / "IMG_1.jpg")
_one122 = _ac0.achter_uitleg(_behind, True)
klopt(_new122 is not None and _new122.read_text() == "photo 1" and (_card / "IMG_1.jpg").exists()
      and _one122 == "1 bestand is gekopieerd, maar het origineel kon niet weg: de schijf is alleen-lezen.",
      f"B122: a photo cut from a locked card: copied, the original stays, and that is what the message says ({_one122!r})")
_new122b, _behind = _from_card(_card)
_all122 = _ac0.achter_uitleg(_behind + [(_card / "x", "x:y", "een reden")], True)
klopt(_new122b is not None and sorted(p.name for p in _new122b.iterdir()) == ["IMG_1.jpg", "IMG_2.jpg", "IMG_3.jpg"]
      and _all122.startswith("3 bestanden zijn gekopieerd, maar de originelen konden niet weg: de schijf is alleen-lezen.")
      and "1 bestand kon niet mee: 'x:y': een reden" in _all122,
      f"B122: a whole folder from it too; what really could not go along is still named ({_all122!r})")
for _p in (_card, _new122b):
    _sh.rmtree(_p, ignore_errors=True)
(doel / "IMG_1.jpg").unlink(missing_ok=True)

# B099: a name may be 255 bytes long (a saved web page, or 82 Chinese characters). The hidden name of a copy that is being
# made was longer than that, so the copy failed with 'File name too long', while the name itself is fine.
_long = docs / "long"
_long.mkdir()
_names99 = ("a" * 241 + ".pdf", "文" * 82 + ".pdf", "b" * 255, "c" * 251 + ".pdf")


def _try99(do) -> object:
    try:
        return do()
    except (OSError, ValueError) as e:
        return f"{type(e).__name__}: {str(e)[:50]}"


_wrong99: list = []
for _n in _names99:
    _p = _long / _n
    _short = (len(_n.encode()), _n[:2])
    _p.write_text("new")
    _new = _try99(lambda p=_p: b.kopieer_een(p, doel, False))
    if _new != doel / _n or _new.read_text() != "new":
        _wrong99.append((_short, "copy", _new))
    _new = _try99(lambda p=_p: b.kopieer_een(p, _long, False))   # beside it, like Keep both
    if not isinstance(_new, Path) or _new == _p or _new.parent != _long or " (2)" not in _new.name or _new.suffix != _p.suffix:
        _wrong99.append((_short, "a copy beside it", _new))
    (doel / _n).write_text("old")
    _new = _try99(lambda p=_p: _ac0.replace_one(p, doel, False, []))
    if _new != doel / _n or _new.read_text() != "new":
        _wrong99.append((_short, "replace", _new))
    (doel / _n).unlink(missing_ok=True)
    _p.unlink()
    (_p / "in it").mkdir(parents=True)
    _new = _try99(lambda p=_p: _move_far(p, lambda: None)[0])
    if _new != doel / _n or not (_new / "in it").is_dir() or _p.exists():
        _wrong99.append((_short, "move a folder to another drive", _new))
klopt(not _wrong99, f"B099: names up to 255 bytes can be copied, replaced and moved ({_wrong99})")
klopt(not [p for m in (doel, _long) for p in m.iterdir() if "bugos" in p.name],
      "B099: ... and nothing hidden is left behind")


def _too_long(*_a, **_k):
    raise OSError(_errno.ENAMETOOLONG, "File name too long")


# A drive that allows longer names (a stick from Windows) can have a file whose name really does not fit here.
(_long / "x.txt").write_text("x")
_was99, _ac0._kopieer_bestand, _behind = _ac0._kopieer_bestand, _too_long, []
b.kopieer_een(_long / "x.txt", doel, False, _behind)
_ac0._kopieer_bestand = _was99
_said99 = (_ac0.achter_uitleg(_behind, False), _ac0.leesbare_fout(_errno.ENAMETOOLONG, "x.txt"))
klopt(all("de naam is te lang voor deze schijf" in s for s in _said99),
      f"B099: a name that is really too long: that is the reason, not 'a character' ({_said99})")
# The same for a name from an old computer that is not UTF-8: measuring its length failed.
_bytes99 = _long / os.fsdecode(b"caf\xe9.txt")
(doel / _bytes99.name).write_text("old")
_bytes99.write_text("new")
_trashed99: list = []
_new = _try99(lambda: _ac0.replace_one(_bytes99, doel, False, [], trashed=_trashed99))
_back99 = _try99(lambda: _ac0.terugzetten(*_trashed99[0])) if _trashed99 else None
klopt(_new == doel / _bytes99.name and _new.read_text() == "new" and isinstance(_back99, Path)
      and _back99.name == os.fsdecode(b"caf\xe9 (2).txt") and _back99.read_text() == "old",
      f"B099: a name that is not UTF-8 can go to the trash and come back ({ascii(_new)}, {ascii(_back99)})")
for _p in (_new, _back99):
    if isinstance(_p, Path):
        _p.unlink(missing_ok=True)
_sh.rmtree(_long)
for _n in _names99:
    _sh.rmtree(doel / _n, ignore_errors=True)

# 7. prullenbak legen
b.prullenbak_legen()
klopt(b.prullenbak_inhoud() == [], "prullenbak legen: leeg")
klopt((docs / "kopie.txt").exists() is False and (doel / "kopie.txt").exists(), "prullenbak legen: rest blijft heel")
# 7b. kan iets niet weg, dan blijft het zichtbaar in de prullenbak (geen verborgen restjes)
(docs / "vast").mkdir()
(docs / "vast" / "x.txt").write_text("x")
(docs / "los.txt").write_text("l")
b.naar_prullenbak(docs / "vast")
b.naar_prullenbak(docs / "los.txt")
_echt_rmtree = _sh.rmtree


def _weigert(p, *a, **kw):
    if Path(p).name == "vast":
        raise PermissionError(13, "Permission denied")
    return _echt_rmtree(p, *a, **kw)


_sh.rmtree = _weigert
mislukt = b.prullenbak_legen()
_sh.rmtree = _echt_rmtree
klopt(mislukt == 1 and [x[0].name for x in b.prullenbak_inhoud()] == ["vast"],
      "prullenbak legen: wat niet weg kan, telt als mislukt en blijft zichtbaar; de rest is weg")
b.prullenbak_legen()

# B126: every copy first removes the hidden half copies of yesterday (power failure) from its folder. It looked at the date
# of the top folder only, and so deleted the work of another window that had been busy in one subfolder for a day.
import threading as _thr126  # noqa: E402

for _n in ("2024/a.mkv", "2025/b.mkv"):
    (docs / "Films" / _n).parent.mkdir(parents=True, exist_ok=True)
    (docs / "Films" / _n).write_text("film")
_old = time.time() - 50 * 3600
_seen126: list = []


def _day_later() -> bool:
    """Used as 'was Stop pressed?', so while the copy runs: its hidden folder looks two days old, and another window starts a
    copy to the same folder."""
    for half in doel.glob(".Films.bugos-bezig"):
        for p in (*half.rglob("*"), half):
            os.utime(p, (_old, _old))
        t_ = _thr126.Thread(target=_ac.ruim_oude_halve_op, args=(doel,))
        t_.start()
        t_.join(10)
        _seen126.append(half.exists())
    return False


try:
    _copy = b.kopieer_een(docs / "Films", doel, verplaats=False, stop=_day_later)
    _there = sorted(str(p.relative_to(_copy)) for p in _copy.rglob("*.mkv"))
except OSError as e:
    _there = [e.strerror or str(e)]
klopt(_seen126 and all(_seen126) and _there == ["2024/a.mkv", "2025/b.mkv"],
      f"B126: the hidden folder of a copy that is still busy is not removed, however old it looks ({_seen126}, {_there})")
for _name, _date in (("busy", time.time() - 60), ("clock ahead", time.time() + 7200), ("yesterday", _old)):
    _half = doel / f".{_name}.bugos-bezig"
    (_half / "2024").mkdir(parents=True)
    (_half / "2024" / "a.mkv").write_text("half a film")
    os.utime(_half / "2024" / "a.mkv", (_date, _date))
    for _p in (_half / "2024", _half):
        os.utime(_p, (_old, _old))
_ac.ruim_oude_halve_op(doel)
_left126 = sorted(p.name for p in doel.glob(".*.bugos-bezig"))
klopt(_left126 == [".busy.bugos-bezig", ".clock ahead.bugos-bezig"],
      f"B126: nor one in which something was written lately, by another computer on a network drive ({_left126})")
for _p in (*doel.glob(".*.bugos-bezig"), docs / "Films", doel / "Films"):
    _sh.rmtree(_p, ignore_errors=True)

# B119: a cloud or network drive is open in a folder in your home folder (rclone, sshfs, a NAS). Deleting that folder may
# not delete what is on the drive: not to the trash (Empty trash would walk into it), and never crossing over.
_cloud = docs / "My cloud" / "OneDrive"
_proc_dir = TMP / "proc-b119"
(_proc_dir / "self").mkdir(parents=True)


def _open_drive(*places: Path) -> None:
    """The kernel's list of what is open where, with a cloud drive on these places (a space is written as \\040)."""
    (_proc_dir / "self" / "mountinfo").write_text("22 1 0:21 / / rw - btrfs /dev/sda3 rw\n" + "".join(
        f"90 22 0:77 / {os.path.realpath(p).replace(' ', chr(92) + '040')} rw - fuse.rclone OneDrive: rw\n" for p in places))


def _fill_cloud() -> None:
    (_cloud / "Photos").mkdir(parents=True, exist_ok=True)
    (_cloud / "Photos" / "wedding.jpg").write_text("photo")
    (_cloud.parent / "readme.txt").write_text("my cloud drives")


_before_proc = os.environ.get("BUGOS_PROC")
os.environ["BUGOS_PROC"] = str(_proc_dir)
_said = {}
_fill_cloud()
_open_drive(_cloud)
try:
    b.naar_prullenbak(_cloud.parent)
    _said["trash"] = "in the trash"
except OSError as e:
    _said["trash"] = e.strerror
klopt((_cloud / "Photos" / "wedding.jpg").exists() and "een schijf open" in _said["trash"],
      f"B119: a folder with an open cloud drive in it does not go to the trash, with the reason ({_said})")
_fill_cloud()
_open_drive()   # an older BugOS (or another program) put it in the trash
_in_bak, _info = b.naar_prullenbak(_cloud.parent)
_open_drive(_in_bak / "OneDrive")
(docs / "gewoon.txt").write_text("x")
b.naar_prullenbak(docs / "gewoon.txt")
_not = b.prullenbak_legen()
klopt(_not == 1 and [x[0].name for x in b.prullenbak_inhoud()] == ["My cloud"]
      and (_in_bak / "OneDrive" / "Photos" / "wedding.jpg").exists() and (_in_bak / "readme.txt").exists(),
      f"B119: Empty trash leaves a folder with an open drive in it completely alone, and empties the rest ({_not})")
_open_drive()
b.prullenbak_legen()
for _what in (_cloud.parent, _cloud):   # 'Really delete?' on another drive: the folder around it, and the drive's own folder
    _fill_cloud()
    _open_drive(_cloud)
    _wg = _ac.Weggooien([_what])
    _wg.klaar.connect(lambda n, f, w=_what.name: _said.update({w: (n, f)}))
    _wg.run()
    klopt((_cloud / "Photos" / "wedding.jpg").exists() and _said.get(_what.name, (1, ""))[0] == 0
          and "een schijf open" in _said[_what.name][1],
          f"B119: deleting '{_what.name}' for good stops too ({_said.get(_what.name)})")
_moved, _behind = _move_far(_cloud.parent, lambda: None)
klopt((_cloud / "Photos" / "wedding.jpg").exists() and not (_cloud.parent / "readme.txt").exists()
      and [n for _p, n, _r in _behind] == ["My cloud/OneDrive"] and (_moved / "OneDrive" / "Photos" / "wedding.jpg").exists(),
      f"B119: moved to another drive: the files on the cloud drive are copied, not deleted ({_behind})")
_sh.rmtree(_cloud.parent)
_sh.rmtree(_moved)

# B240: exFAT, NTFS and a Windows share do not remember which files are programs: Linux shows every file there as one (0755).
# A photo that you copied from such a drive stayed a program, and so did a launcher: on the desktop it started without a question.
_stick = docs / "From the stick"
(_stick / "sub").mkdir(parents=True)
for _n, _text in (("photo.jpg", "photo"), ("sub/notes.py", "print('hello')"), ("sub/start.sh", "#!/bin/sh\n./game\n"),
                  ("game", "\x7fELF"), ("Photo.desktop", "#!/usr/bin/env xdg-open\n[Desktop Entry]\nExec=/bin/true\n")):
    (_stick / _n).write_text(_text)
    (_stick / _n).chmod(0o755)


def _copies_from(kind: str) -> dict[str, list[str]]:
    """What is marked as a program after each way of copying from a drive of this kind."""
    dev = os.lstat(_stick).st_dev
    (_proc_dir / "self" / "mountinfo").write_text(
        f"90 22 {os.major(dev)}:{os.minor(dev)} / {TMP} rw,nosuid shared:7 - {kind} /dev/sdb1 rw\n")
    copies = {"a folder": [b.kopieer_een(_stick, doel, False)], "a folder, with Stop": [b.kopieer_een(_stick, doel, False, stop=lambda: False)],
              "files": [b.kopieer_een(p, doel, False, stop=lambda: False) for p in sorted(_stick.rglob("*")) if p.is_file()]}
    _sh.copytree(_stick, docs / "To move")
    copies["moved to another drive"] = [_move_far(docs / "To move", lambda: None)[0]]
    marked = {}
    for way, there in copies.items():
        marked[way] = sorted(p.name for top in there for p in (top, *top.rglob("*")) if p.is_file() and p.stat().st_mode & 0o111)
        for top in there:
            _ac._delete_for_good(top)
    return marked


for _kind in ("exfat", "ntfs3", "fuseblk", "cifs"):
    _marked = _copies_from(_kind)
    klopt(all(x == ["game", "start.sh"] for x in _marked.values()),
          f"B240: copied from {_kind}: only a real program is marked as a program, not a photo or a launcher ({_marked})")
_marked = _copies_from("ext4")
klopt(all(len(x) == 5 for x in _marked.values()), f"B240: ... from a drive that remembers it, everything stays as it was ({_marked})")
_sh.rmtree(_stick)
if _before_proc is None:
    del os.environ["BUGOS_PROC"]
else:
    os.environ["BUGOS_PROC"] = _before_proc

# U244: prullenbak legen en 'echt weggooien' halen ook de bewaarde voorbeeldjes weg (daar staat de naam in).
import bugos_files_tegels as _tg  # noqa: E402

_cache = Path(os.environ.get("XDG_CACHE_HOME", TMP / "thuis" / ".cache")) / "thumbnails"


def _maak_thumb(pad: Path, maat: str = "large") -> Path:
    _u, _n, _c = _tg._thumb_plek(str(pad))
    (_c / maat).mkdir(parents=True, exist_ok=True)
    (_c / maat / _n).write_bytes(b"png")
    return _c / maat / _n


(docs / "geheim (1).pdf").write_text("p")
(docs / "map met foto's").mkdir()
(docs / "map met foto's" / "a.jpg").write_text("j")
_t1 = _maak_thumb(docs / "geheim (1).pdf")
_t2 = _maak_thumb(docs / "map met foto's" / "a.jpg", "normal")
_in_bak, _info = b.naar_prullenbak(docs / "geheim (1).pdf")
_t4 = _maak_thumb(_in_bak)   # U255: een voorbeeldje gemaakt in de prullenbak (tegels)
b.naar_prullenbak(docs / "map met foto's")
b.prullenbak_legen()
(docs / "op-stick.png").write_text("s")
_t3 = _maak_thumb(docs / "op-stick.png", "x-large")
_wg = _ac.Weggooien([docs / "op-stick.png"])
_wg.run()
klopt(not _t1.exists() and not _t2.exists() and not _t3.exists() and not _t4.exists(),
      "U244: een gewist bestand (prullenbak geleegd, of echt weggegooid) laat geen voorbeeldje met zijn naam achter")

# U256: een grote map in de prullenbak: niet voor elk bestand vier keer 'bestaat niet' weghalen (dat maakte legen traag).
_groot = TMP / "groot-weg"
_groot.mkdir()
for _i in range(500):
    (_groot / f"f{_i}.txt").write_text("x")
_tel_weg = []
_echt_unlink = Path.unlink
Path.unlink = lambda self, *a, **k: (_tel_weg.append(self), _echt_unlink(self, *a, **k))[1]
_ac.vergeet_voorbeelden(TMP / "ergens" / "groot-weg", _groot)
Path.unlink = _echt_unlink
klopt(len(_tel_weg) <= 1, f"U256: vergeten van voorbeeldjes van een grote map haalt alleen weg wat er is ({len(_tel_weg)} keer)")

# U269: een prullenbak met veel losse dingen: de voorbeeldjes-mappen maar één keer lezen (niet per ding).
for _i in range(30):
    (docs / f"los{_i}.txt").write_text("x")
    b.naar_prullenbak(docs / f"los{_i}.txt")
_lees = []
_echt_listdir = os.listdir
os.listdir = lambda p=".": (_lees.append(str(p)) if "thumbnails" in str(p) else None, _echt_listdir(p))[1]
b.prullenbak_legen()
os.listdir = _echt_listdir
klopt(len(_lees) <= 4 and b.prullenbak_inhoud() == [],
      f"U269: prullenbak met 30 dingen legen leest de voorbeeldjes-mappen één keer ({len(_lees)} keer)")

# U309/U310: wat bij elk inloggen draait, laadt geen Qt: bugos_drives (bugos-open-drives) en 'Welkom' als hij al klaar is.
import subprocess as _sp2  # noqa: E402

_lib = str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python")
_r = _sp2.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {_lib!r}); import bugos_drives; print('PySide6' in sys.modules)"],
              capture_output=True, text=True)
_nep_qt = TMP / "geen-qt"
(_nep_qt / "PySide6").mkdir(parents=True)
(_nep_qt / "PySide6" / "__init__.py").write_text("raise ImportError('Qt geladen')\n")
_thuis2 = TMP / "welkom-thuis"
(_thuis2 / ".config" / "bugos").mkdir(parents=True)
(_thuis2 / ".config" / "bugos" / "welkom-klaar").write_text("")
_w = _sp2.run([sys.executable, str(ROOT / "system_files/usr/bin/bugos-welcome"), "--eerste-keer"], capture_output=True, text=True,
              env=dict(os.environ, PYTHONPATH=str(_nep_qt), HOME=str(_thuis2), XDG_CONFIG_HOME=str(_thuis2 / ".config")))
klopt(_r.stdout.strip() == "False" and _w.returncode == 0,
      f"U309/U310: bij elk inloggen geen Qt laden: bugos_drives zonder PySide6 ({_r.stdout.strip()}), Welkom stopt meteen ({_w.returncode})")
# B026: without a user, KDE's wizard (plasma-setup) makes one before the sign-in screen, in a session of its own system
# account. Welcome opened there too, on top of the wizard, and set everything for the wrong account.
_thuis3 = TMP / "setup-thuis"
_thuis3.mkdir()
_uid = {}
for _id in (968, 1000):
    _w = _sp2.run([sys.executable, "-c", f"import os, runpy, sys; os.getuid = lambda: {_id}; sys.argv[:] = "
                   f"[{str(ROOT / 'system_files/usr/bin/bugos-welcome')!r}, '--eerste-keer']; "
                   "runpy.run_path(sys.argv[0], run_name='__main__')"], capture_output=True, text=True,
                  env=dict(os.environ, PYTHONPATH=f"{_nep_qt}:{ROOT / 'system_files/usr/lib/bugos/python'}",
                           HOME=str(_thuis3), XDG_CONFIG_HOME=str(_thuis3 / ".config")))
    _uid[_id] = (_w.returncode, "Qt geladen" in _w.stderr)
klopt(_uid == {968: (0, False), 1000: (1, True)},
      f"Welcome: not in the session of a system account (KDE's account wizard), but it does open for a new user ({_uid})")

# U384: komt er tijdens het kopiëren een ander bestand met dezelfde naam (een tweede venster, een download), dan wordt
# dat niet overschreven: de kopie krijgt een vrije naam.
import bugos_files_acties as _ac2  # noqa: E402

_race_bron = TMP / "race-bron"
_race_bron.mkdir()
(_race_bron / "IMG_0001.JPG").write_bytes(b"A" * 300_000)
_race_doel = TMP / "race-doel"
_race_doel.mkdir()
_gemaakt = []


def _stop():
    if not _gemaakt:
        (_race_doel / "IMG_0001.JPG").write_bytes(b"van telefoon B")
        _gemaakt.append(1)
    return False


_klaar = _ac2.kopieer_een(_race_bron / "IMG_0001.JPG", _race_doel, verplaats=False, stop=_stop)
klopt((_race_doel / "IMG_0001.JPG").read_bytes() == b"van telefoon B" and _klaar is not None and _klaar.name != "IMG_0001.JPG"
      and _klaar.read_bytes() == b"A" * 300_000,
      f"U384: een bestand dat tijdens het kopiëren dezelfde naam kreeg, wordt niet overschreven ({_klaar and _klaar.name})")

# 7c. snelkoppelingen: telt waar de koppeling zelf staat (kapot of naar een andere schijf)
(docs / "kapot").symlink_to(TMP / "bestaat-niet")
klopt(b.zelfde_schijf(docs / "kapot", thuis), "snelkoppeling: een kapotte koppeling in Documenten mag naar de prullenbak")

# 8. namen tonen
klopt(b.toon_naam("Recept.odt", False) == "Recept", "naam: bekende extensie verborgen")
klopt(b.toon_naam("SpotifySetup.exe", False) == "SpotifySetup.exe", "naam: programma houdt zijn extensie")
klopt(b.toon_naam("foto.jpg", True) == "foto.jpg", "naam: map houdt zijn naam")
# D-15: één regel voor extensies. Gewone dingen (ook een webpagina) zonder; programma's, pakketten en archieven altijd
# met, ook een vermomd programma ('foto.jpg.exe').
klopt(b.toon_naam("notitie.txt", False) == "notitie" and b.toon_naam("pagina.html", False) == "pagina"
      and b.toon_naam("spel.deb", False) == "spel.deb" and b.toon_naam("Setup.exe", False) == "Setup.exe"
      and b.toon_naam("foto.jpg.exe", False) == "foto.jpg.exe" and b.toon_naam("app.AppImage", False) == "app.AppImage"
      and b.toon_naam("map.zip", False) == "map.zip",
      "D-15: extensies: verborgen bij documenten, webpagina's en media; altijd zichtbaar bij programma's en pakketten")
# B128: 'Invoice_<U+202E>fdp.exe' looked like 'Invoice_exe.pdf'. Each character that changes the reading direction is a mark now.
_turned = "\u200e\u200f\u061c\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
klopt(b.toon_naam("Invoice_\u202efdp.exe", False) == "Invoice_\ufffdfdp.exe"
      and b.toon_naam("Invoice_\u202efdp.txt", False) == "Invoice_\ufffdfdp" and b.toon_naam("map\u202efdp", True) == "map\ufffdfdp"
      and b.toon_naam(_turned + ".exe", False) == "\ufffd" * len(_turned) + ".exe",
      f"B128: a character that turns a name around is shown as a mark ({ascii(b.toon_naam('Invoice_' + chr(0x202e) + 'fdp.exe', False))})")
import bugos_files_plekken as _pl15  # noqa: E402

klopt(not (_pl15.VERBERG_EXT & _pl15.TOON_ALTIJD_EXT),
      "D-15: geen programma of pakket in de lijst van te verbergen extensies")
import bugos_ui as _ui15  # noqa: E402

klopt("doos" in _ui15.LIJN and _pl15.SOORTEN["exe"][1] == "doos" and _pl15.SOORTEN["deb"][1] == "doos",
      "D-15: een .exe of .deb krijgt een doos op het papiertje, geen map")
_klipper15 = (ROOT / "system_files/etc/xdg/klipperrc").read_text(encoding="utf-8")
klopt("[General]" in _klipper15 and "KeepClipboardContents=false" in _klipper15,
      "D-15: het klembord onthoudt niets van een vorige sessie (dan geen 'Plakken' als je nog niets kopieerde)")

# 9. schijven herkennen (een nep-lijstje, zoals lsblk het geeft)
# U139: een stick die er net in zit, wordt opengezet (KDE doet dat niet vanzelf), zodat Back-up en Overstap hem zien.
# U142: de vaste stukjes van eMMC-geheugen (mmcblk0boot0) zijn geen 'SD-kaart', en ingebouwd eMMC is 'intern'.
_ub = TMP / "nep-udisks"
_ub.mkdir()
(_ub / "udisksctl").write_text(f"#!/usr/bin/bash\necho \"$*\" >>{_ub}/log\n")
(_ub / "udisksctl").chmod(0o755)
_oud_pad = os.environ["PATH"]
os.environ["PATH"] = f"{_ub}:{_oud_pad}"
_n = sch.losse_openen([sch.Schijf(apparaat="/dev/sdb1", naam="Stick", soort="stick", station="/dev/sdb", fs="vfat"),
                        sch.Schijf(apparaat="/dev/sdc1", naam="Al open", soort="stick", station="/dev/sdc", fs="vfat",
                                   wortel="/run/media/x/A"),
                        sch.Schijf(apparaat="/dev/sda2", naam="D", soort="intern", station="/dev/sda", fs="ntfs")])
_log1 = (_ub / "log").read_text()
_n2 = sch.losse_openen([sch.Schijf(apparaat="/dev/sdb1", naam="Stick", soort="stick", station="/dev/sdb", fs="vfat")])
_log2 = (_ub / "log").read_text()
sch.losse_openen([sch.Schijf(apparaat="/dev/sda2", naam="D", soort="intern", station="/dev/sda", fs="ntfs")])   # eruit gehaald
_n3 = sch.losse_openen([sch.Schijf(apparaat="/dev/sdb1", naam="Stick", soort="stick", station="/dev/sdb", fs="vfat")])
os.environ["PATH"] = _oud_pad
klopt(_n == 1 and _log1.split() == ["mount", "-b", "/dev/sdb1", "--no-user-interaction"],
      "U139: een dichte USB-stick gaat vanzelf open (zonder te vragen); open en interne schijven niet")
klopt(_n2 == 0 and _log2.count("mount") == 1,
      "U164: weer dicht ('Veilig verwijderen') of lukte openen niet: niet elke 3 seconden opnieuw openzetten")
klopt(_n3 == 1, "U183: dezelfde stick eruit en weer erin (Back-up blijft open): hij gaat weer vanzelf open")
# U200: open is de grootte anders (bestandssysteem) dan dicht (partitie): weer dichtgezet, dan niet opnieuw openen.
_ub2 = (_ub / "log").read_text().count("mount")
os.environ["PATH"] = f"{_ub}:{_oud_pad}"
sch.losse_openen([sch.Schijf(apparaat="/dev/sdb1", naam="Stick", soort="stick", station="/dev/sdb", fs="vfat",
                             wortel="/run/media/x/Stick", grootte=31_000)])   # nu open
_oud_lsblk = os.environ.get("BUGOS_LSBLK")
os.environ["BUGOS_LSBLK"] = ""                                                 # lsblk gaf even niets
sch.losse_openen()
if _oud_lsblk is None:
    del os.environ["BUGOS_LSBLK"]
else:
    os.environ["BUGOS_LSBLK"] = _oud_lsblk
sch.losse_openen([sch.Schijf(apparaat="/dev/sdb1", naam="Stick", soort="stick", station="/dev/sdb", fs="vfat",
                             grootte=32_000)])                                 # zelf weer dichtgezet
os.environ["PATH"] = _oud_pad
klopt((_ub / "log").read_text().count("mount") == _ub2,
      "U200: een stick die je zelf weer dichtzette, gaat niet opnieuw open (ook niet na een lege lsblk)")
# U214: alleen de BugOS-schijf (geen andere schijf meer in de lijst): stick eruit en weer erin gaat weer open.
_ub3 = (_ub / "log").read_text().count("mount")
os.environ["PATH"] = f"{_ub}:{_oud_pad}"
sch.losse_openen([sch.Schijf(apparaat="/dev/sdd1", naam="S2", soort="stick", station="/dev/sdd", fs="vfat")])
sch.losse_openen([])                                                           # eruit: geen losse schijf meer
sch.losse_openen([sch.Schijf(apparaat="/dev/sdd1", naam="S2", soort="stick", station="/dev/sdd", fs="vfat")])
os.environ["PATH"] = _oud_pad
klopt((_ub / "log").read_text().count("mount") == _ub3 + 2,
      "U214: op een laptop met alleen de BugOS-schijf gaat een stick die eruit en weer erin ging, weer open")
_sys = TMP / "sys-mmc"
for _d, _t in (("mmcblk0", "MMC"), ("mmcblk1", "SD")):
    (_sys / "block" / _d / "device").mkdir(parents=True)
    (_sys / "block" / _d / "device" / "type").write_text(_t + "\n")
os.environ["BUGOS_SYS"] = str(_sys)
_emmc = [{"name": "mmcblk0boot0", "path": "/dev/mmcblk0boot0", "type": "disk", "size": 4194304, "rm": False},
         {"name": "mmcblk0", "path": "/dev/mmcblk0", "type": "disk", "size": 64000000000, "rm": False, "children": [
             {"name": "mmcblk0p1", "path": "/dev/mmcblk0p1", "type": "part", "size": 64000000000, "fstype": "ntfs",
              "label": "Data", "mountpoints": [None]}]},
         {"name": "mmcblk1", "path": "/dev/mmcblk1", "type": "disk", "size": 32000000000, "rm": True, "children": [
             {"name": "mmcblk1p1", "path": "/dev/mmcblk1p1", "type": "part", "size": 32000000000, "fstype": "exfat",
              "mountpoints": [None]}]}]
_lijst = sch.schijven(_emmc)
del os.environ["BUGOS_SYS"]
klopt(not any("boot0" in x.apparaat for x in _lijst) and [x.soort for x in _lijst] == ["intern", "kaart"],
      f"U142: eMMC: geen nep-'SD-kaart (4,2 MB)', ingebouwd geheugen is intern, een echte SD-kaart is een kaart ({[(x.apparaat, x.soort) for x in _lijst]})")
LINUX = "0fc63daf-8483-4772-8e79-3d69d8477de4"
NEP = [
    {"name": "nvme0n1", "path": "/dev/nvme0n1", "type": "disk", "size": 512110190592, "rm": False, "hotplug": False,
     "tran": "nvme", "mountpoints": [None], "children": [
         {"name": "nvme0n1p1", "path": "/dev/nvme0n1p1", "type": "part", "size": 629145600, "fstype": "vfat",
          "parttype": "c12a7328-f81f-11d2-ba4b-00a0c93ec93b", "mountpoints": ["/boot/efi"]},
         {"name": "nvme0n1p2", "path": "/dev/nvme0n1p2", "type": "part", "size": 1073741824, "fstype": "ext4",
          "label": "boot", "parttype": LINUX, "mountpoints": ["/boot"]},
         {"name": "nvme0n1p3", "path": "/dev/nvme0n1p3", "type": "part", "size": 255000000000, "fstype": "btrfs",
          "label": "fedora", "parttype": LINUX, "mountpoints": ["/var/home", "/var", "/sysroot", "/etc"]},
         {"name": "nvme0n1p4", "path": "/dev/nvme0n1p4", "type": "part", "size": 16777216, "fstype": None,
          "parttype": "e3c9e316-0b5c-4db8-817d-f92df00215ae", "mountpoints": [None]},
         {"name": "nvme0n1p5", "path": "/dev/nvme0n1p5", "type": "part", "size": 254000000000, "fstype": "ntfs",
          "label": None, "parttype": "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7", "mountpoints": [None]},
         {"name": "nvme0n1p6", "path": "/dev/nvme0n1p6", "type": "part", "size": 700000000, "fstype": "ntfs",
          "parttype": "de94bba4-06d1-4d40-a16a-bfd50179d6ac", "mountpoints": [None]}]},
    {"name": "sda", "path": "/dev/sda", "type": "disk", "size": 1000204886016, "rm": False, "hotplug": False,
     "tran": "sata", "mountpoints": [None], "children": [
         {"name": "sda1", "path": "/dev/sda1", "type": "part", "size": 1000202788864, "fstype": "ntfs", "label": "Data",
          "fsavail": 612000000000, "fssize": 1000202788864, "mountpoints": ["/run/media/bugie/Data"]}]},
    {"name": "sdb", "path": "/dev/sdb", "type": "disk", "size": 15931539456, "rm": True, "hotplug": True,
     "tran": "usb", "mountpoints": [None], "children": [
         {"name": "sdb1", "path": "/dev/sdb1", "type": "part", "size": 15930490880, "fstype": "vfat", "label": "BUGIE",
          "fsavail": 11800000000, "fssize": 15926000000, "mountpoints": ["/run/media/bugie/BUGIE"]}]},
    {"name": "sdc", "path": "/dev/sdc", "type": "disk", "size": 2000398934016, "rm": False, "hotplug": True,
     "tran": "usb", "mountpoints": [None], "children": [
         {"name": "sdc1", "path": "/dev/sdc1", "type": "part", "size": 2000397795328, "fstype": "crypto_LUKS",
          "mountpoints": [None]}]},
    {"name": "sdd", "path": "/dev/sdd", "type": "disk", "size": 4026531840, "rm": True, "hotplug": True,
     "tran": "usb", "fstype": "vfat", "label": "NO NAME", "mountpoints": [None]},
    {"name": "sde", "path": "/dev/sde", "type": "disk", "size": 500107862016, "rm": False, "hotplug": True,
     "tran": "usb", "mountpoints": [None], "children": [
         {"name": "sde1", "path": "/dev/sde1", "type": "part", "size": 250000000000, "fstype": "crypto_LUKS",
          "mountpoints": [None], "children": [
              {"name": "luks-1234", "kname": "dm-0", "path": "/dev/mapper/luks-1234", "type": "crypt",
               "size": 249983000000,
               "fstype": "ext4", "label": "Back-up", "fsavail": 180000000000, "fssize": 245000000000,
               "mountpoints": ["/run/media/bugie/Back-up"]}]},
         {"name": "sde2", "path": "/dev/sde2", "type": "part", "size": 250000000000, "fstype": "exfat",
          "label": "Films", "mountpoints": [None]}]},
    {"name": "sdf", "path": "/dev/sdf", "type": "disk", "size": 1000204886016, "rm": False, "hotplug": False,
     "tran": "sata", "mountpoints": [None]},
    {"name": "sdg", "path": "/dev/sdg", "type": "disk", "size": 2000398934016, "rm": False, "hotplug": False,
     "tran": "sata", "mountpoints": [None], "children": [
         {"name": "sdg1", "path": "/dev/sdg1", "type": "part", "size": 2000397795328, "fstype": "LVM2_member",
          "mountpoints": [None]}]},
    {"name": "sr0", "path": "/dev/sr0", "type": "rom", "size": 700000000, "rm": True, "fstype": "iso9660",
     "label": "Vakantie 2019", "mountpoints": [None]},
    {"name": "zram0", "path": "/dev/zram0", "type": "disk", "size": 8589934592, "fstype": "swap",
     "mountpoints": ["[SWAP]"]},
    {"name": "loop0", "path": "/dev/loop0", "type": "loop", "size": 100000, "fstype": "squashfs",
     "mountpoints": ["/var/lib/iets"]},
]
lijst = sch.schijven(NEP)
per = {x.apparaat: x for x in lijst}
klopt(sorted(per) == ["/dev/sda1", "/dev/sdb1", "/dev/sdc1", "/dev/sdd", "/dev/sde1", "/dev/sde2", "/dev/sdf",
                      "/dev/sr0"],
      "schijven: de schijf van BugOS zelf (met alles erop), LVM, swap en loop zie je niet")
f = per["/dev/sdf"]
klopt(f.nieuw and f.soort == "intern" and f.naam == "Nieuwe schijf" and not f.los,
      "nieuwe schijf in de computer: 'Nieuwe schijf' (no size in the name: Files shows it next to it), not in use yet")
st = sch.klaarmaak_stappen(f, "Opslag")
klopt(st[0][st[0].index("--object-path") + 1].endswith("/sdf") and st[0][-3].endswith("Block.Format")
      and st[0][-2] == "'gpt'",
      "in gebruik nemen (in de computer): eerst een nieuwe indeling (GPT)")
klopt(st[1][-8].endswith("CreatePartitionAndFormat") and st[1][-7:-5] == ["1048576", "0"] and st[1][-2] == "'ext4'"
      and "take-ownership" in st[1][-1] and "'Opslag'" in st[1][-1],
      "in gebruik nemen: één stuk over de hele schijf, ext4, en van jou")
klopt(st[2] == ["udisksctl", "mount", "-b", "/dev/sdf1"], "in gebruik nemen: daarna meteen open")
nieuwe_stick = sch.Schijf(apparaat="/dev/sdh", naam="USB-stick (16 GB)", soort="stick", station="/dev/sdh", nieuw=True)
st = sch.klaarmaak_stappen(nieuwe_stick, "USB-stick")
klopt(st[0][-2] == "'dos'" and st[1][-5] == "'0x07'" and st[1][-2] == "'exfat'",
      "in gebruik nemen (stick): exFAT, zodat hij ook op Windows, Mac en tv's werkt")
_groot4 = sch.Schijf(apparaat="/dev/sdh", naam="Externe schijf (4 TB)", soort="extern", station="/dev/sdh", nieuw=True,
                     grootte=4_000_787_030_016)
st = sch.klaarmaak_stappen(_groot4, "Backup")
klopt(st[0][-2] == "'gpt'" and st[1][-5] == "'ebd0a0a2-b9e5-4433-87c0-68b6b72699c7'" and st[1][-2] == "'exfat'",
      f"B085: Set up of an external drive of 4 TB: GPT, the old table stops at 2.2 TB ({st[0][-2]}, {st[1][-5]})")
klopt(sch.eerste_deel("/dev/nvme1n1") == "/dev/nvme1n1p1" and sch.eerste_deel("/dev/sdb") == "/dev/sdb1",
      "eerste stuk: sdb1, maar nvme1n1p1")
proef = [sch.Schijf("/dev/sdx1", "Data", "intern", "/dev/sdx", "/dev/sdx1", fs="ntfs"),
         sch.Schijf("/dev/sdy1", "Open", "intern", "/dev/sdy", "/dev/sdy1", wortel="/run/media/bugie/Open", fs="ext4"),
         sch.Schijf("/dev/sdz1", "Stick", "stick", "/dev/sdz", "/dev/sdz1", fs="vfat"),
         sch.Schijf("/dev/sdw1", "Slot", "intern", "/dev/sdw", "/dev/sdw1", op_slot=True, fs="crypto_LUKS"),
         sch.Schijf("/dev/sdv", "Nieuw", "intern", "/dev/sdv", nieuw=True)]
klopt(sch.auto_open_stappen(proef) == [["udisksctl", "mount", "-b", "/dev/sdx1", "--no-user-interaction"]],
      "bij het opstarten: alleen dichte schijven in de computer gaan vanzelf open (geen sticks, slot of nieuw)")
# VM test 2026-12-12: a second disk with the same UUID as the system (a copied disk) was opened at login, and
# udisks mounted it on top of / (fstab: 'UUID=... / btrfs subvol=root,ro'). Then no sandboxed service could start,
# and updating was impossible. A filesystem of BugOS itself is never a drive to open, also not when fstab names it.
import tempfile as _tf  # noqa: E402
_etc = Path(_tf.mkdtemp())
(_etc / "fstab").write_text("UUID=ED89A195-0000 / btrfs subvol=root,compress=zstd:1,ro 0 0\n"
                            "UUID=ed89a195-0000 /var btrfs subvol=var 0 0\n"
                            "LABEL=Spullen /var/mnt/spullen ext4 defaults 0 0\n"
                            "UUID=abcd-1234 /boot ext4 defaults 1 2\n", encoding="utf-8")
_oud_etc = os.environ.get("BUGOS_ETC")
os.environ["BUGOS_ETC"] = str(_etc)
_kloon = [
    {"name": "vda", "path": "/dev/vda", "type": "disk", "size": 80 * 10**9, "rm": False, "hotplug": False,
     "tran": None, "mountpoints": [None], "children": [
         {"name": "vda3", "path": "/dev/vda3", "type": "part", "size": 79 * 10**9, "fstype": "btrfs",
          "uuid": "ed89a195-0000", "mountpoints": ["/sysroot", "/var", "/var/home"]}]},
    {"name": "vdb", "path": "/dev/vdb", "type": "disk", "size": 80 * 10**9, "rm": False, "hotplug": False,
     "tran": None, "mountpoints": [None], "children": [
         {"name": "vdb2", "path": "/dev/vdb2", "type": "part", "size": 10**9, "fstype": "ext4",
          "uuid": "abcd-1234", "mountpoints": [None]},
         {"name": "vdb3", "path": "/dev/vdb3", "type": "part", "size": 79 * 10**9, "fstype": "btrfs",
          "uuid": "ed89a195-0000", "mountpoints": [None]}]},
    {"name": "vdc", "path": "/dev/vdc", "type": "disk", "size": 500 * 10**9, "rm": False, "hotplug": False,
     "tran": None, "mountpoints": [None], "children": [
         {"name": "vdc1", "path": "/dev/vdc1", "type": "part", "size": 500 * 10**9, "fstype": "ext4",
          "uuid": "1111-2222", "label": "Spullen", "mountpoints": [None]}]},
]
_kl = sch.schijven(_kloon)
_kl_per = {x.apparaat: x for x in _kl}
klopt("/dev/vdb3" not in _kl_per and "/dev/vdb2" not in _kl_per,
      f"copied system disk: a filesystem with the system's UUID, or that fstab mounts on /boot, is not a drive ({sorted(_kl_per)})")
klopt("/dev/vdc1" in _kl_per and sch.auto_open_stappen(_kl) == [["udisksctl", "mount", "-b", "/dev/vdc1", "--no-user-interaction"]],
      "copied system disk: a normal second disk (also one fstab mounts under /var/mnt) still opens at login, the copy never")
if _oud_etc is None:
    os.environ.pop("BUGOS_ETC", None)
else:
    os.environ["BUGOS_ETC"] = _oud_etc
klopt(per["/dev/sda1"].naam == "Data" and per["/dev/sda1"].soort == "intern" and per["/dev/sda1"].vrij == 612000000000,
      "schijven: tweede schijf in de computer, open, met vrije ruimte")
klopt(per["/dev/sdb1"].soort == "stick" and per["/dev/sdb1"].wortel == "/run/media/bugie/BUGIE" and per["/dev/sdb1"].los,
      "schijven: USB-stick, open, uit te werpen")
c = per["/dev/sdc1"]
klopt(c.soort == "extern" and c.op_slot and c.naam == "Externe schijf",
      "schijven: externe schijf op slot heet 'Externe schijf'")
klopt(per["/dev/sdd"].naam == "USB-stick" and per["/dev/sdd"].station == "/dev/sdd",
      "schijven: stick zonder indeling en zonder naam heet 'USB-stick' (no size in the name)")
e = per["/dev/sde1"]
klopt(e.naam == "Back-up" and e.versleuteld and not e.op_slot and e.fs_apparaat == "/dev/mapper/luks-1234",
      "schijven: geopende versleutelde schijf houdt zijn naam")
klopt(per["/dev/sr0"].soort == "cd" and per["/dev/sr0"].naam == "Vakantie 2019", "schijven: cd met naam")
stappen, laatste = sch.uitwerp_stappen(lijst, "/dev/sde")
klopt(stappen == [["udisksctl", "unmount", "-b", "/dev/mapper/luks-1234"], ["udisksctl", "lock", "-b", "/dev/sde1"]]
      and laatste == ["udisksctl", "power-off", "-b", "/dev/sde"],
      "veilig verwijderen: eerst alle delen dicht (ook op slot), dan de stroom eraf")
klopt(sch.openen_stappen(c)[:2] == ["solid-hardware6", "mount"] and c.apparaat.endswith("sdc1"),
      "openen: schijf op slot via KDE (die vraagt het wachtwoord)")
klopt(sch.openen_stappen(per["/dev/sdd"]) == ["udisksctl", "mount", "-b", "/dev/sdd"], "openen: gewone stick via udisks")
klopt(b.schijf_van(Path("/run/media/bugie/BUGIE/Foto's"), lijst) is per["/dev/sdb1"], "schijf_van: map op de stick")
klopt(sch.systeem_plek("/var/home") and not sch.systeem_plek("/var/mnt/data") and not sch.systeem_plek("/run/media/bugie/x"),
      "systeemplekken: /var/home wel, /var/mnt en /run/media niet")
klopt(e.udisks_fs.endswith("/block_devices/dm_2d0") and e.udisks_deel.endswith("/block_devices/sde1"),
      "udisks: 'dm-0' wordt 'dm_2d0' (zo heet hij daar)")
klopt(sch.gvariant_tekst("Bugie's stick") == "'Bugie\\'s stick'", "naam wijzigen: een ' in de naam gaat goed mee")
bugie = per["/dev/sdb1"]
st = sch.hernoem_stappen(bugie, "Foto's")
klopt(st[0] == ["udisksctl", "unmount", "-b", "/dev/sdb1"] and "Filesystem.SetLabel" in st[1][-3]
      and st[1][-2] == "'Foto\\'s'" and st[2] == ["udisksctl", "mount", "-b", "/dev/sdb1"],
      "naam wijzigen: dicht, naam erop, weer open")
st = sch.leegmaak_stappen(e, "Back-up")
klopt(st[0] == ["udisksctl", "unmount", "-b", "/dev/mapper/luks-1234"] and st[1] == ["udisksctl", "lock", "-b", "/dev/sde1"]
      and st[2][st[2].index("--object-path") + 1].endswith("/sde1") and "'exfat'" in st[2]
      and st[3] == ["udisksctl", "mount", "-b", "/dev/sde1"],
      "leegmaken: dicht, op slot, het hele stuk opnieuw (exFAT), weer open")
klopt(sch.repareer_stappen(per["/dev/sdd"])[0][-2].endswith("Filesystem.Repair"),
      "repareren: een dichte stick hoeft niet eerst dicht")

(TMP / "tel" / "binnen").mkdir(parents=True)
(TMP / "tel" / "a.bin").write_bytes(b"x" * 100_000)
(TMP / "tel" / "binnen" / "b.bin").write_bytes(b"x" * 50_000)
klopt(b.mapgrootte(TMP / "tel") >= 150_000, "ruimte tellen: ook wat in submappen staat telt mee")

# 10. het venster start en toont de mappen (zonder scherm)
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or b.maak_app("bugos-files", "bugos-files", ["test"])
venster = b.Bestanden(docs)
# A name clash asks a question (bugos_files_move.ClashDialog). A test must never wait for a dialog nobody answers: by
# default the answer is 'Keep both' (what BugOS always did), and every question is noted so a test can check it.
import bugos_files_acties as _ac_clash  # noqa: E402
_clash_questions: list = []
venster.ask_clash = lambda source, there, rest: (_clash_questions.append((source, there, rest)),
                                                 (_ac_clash.KEEP_BOTH, False))[1]
for _ in range(50):
    app.processEvents()
klopt(venster.huidig == docs, "venster: opent in Documenten")
klopt(venster.plek_naam() == docs.name, "venster: het pad bovenin eindigt bij Documenten")
venster.ververs()
for _ in range(50):
    app.processEvents()
venster.selecteer(docs / "map")
klopt(venster.gekozen() == [docs / "map"], "kiezen: één map gekozen")
# U506: Ctrl+A (alles kiezen) kiest elk bestand één keer, niet vier keer (één per kolom).
venster.lijst.selectAll()
for _ in range(20):
    app.processEvents()
_alles506 = venster.gekozen()
_echt506 = sorted(p.name for p in docs.iterdir() if not p.name.startswith("."))
klopt(len(_alles506) >= 2 and len(_alles506) == len(set(_alles506)) and set(p.name for p in _alles506) <= set(_echt506),
      f"U506: Ctrl+A kiest elk bestand één keer ({len(_alles506)} gekozen, {len(set(_alles506))} verschillend)")
# U507-U509: hernoemen houdt de verborgen extensie, foutmeldingen in gewone woorden, geen map '.' of '..'.
_d507 = Path(tempfile.mkdtemp(prefix="bugos-hernoem-"))
(_d507 / "Recept.odt").write_text("x")
venster.ga_naar(_d507)
for _ in range(50):
    app.processEvents()
venster.selecteer(_d507 / "Recept.odt")
for _ in range(20):
    app.processEvents()
_oud507 = venster.vraag_tekst
_gevraagd507 = []
venster.vraag_tekst = lambda *a, **kw: (_gevraagd507.append(kw.get("kies_tot")), "Taart")[1]
venster.hernoem()
# U515: 'Taart v1.2' houdt ook .odt; '..' als naam geeft geen verborgen bestand.
venster.ga_naar(_d507)
for _ in range(30):
    app.processEvents()
venster.selecteer(_d507 / "Taart.odt")
for _ in range(10):
    app.processEvents()
venster.vraag_tekst = lambda *a, **kw: "Taart v1.2"
venster.hernoem()
venster.selecteer(_d507 / "Taart v1.2.odt")
for _ in range(10):
    app.processEvents()
venster.vraag_tekst = lambda *a, **kw: ".."
venster.hernoem()
(_d507 / "notes.txt").write_text("x")
venster.ververs()
for _ in range(30):
    app.processEvents()
venster.selecteer(_d507 / "notes.txt")
for _ in range(10):
    app.processEvents()
venster.vraag_tekst = lambda *a, **kw: "index.html"
venster.hernoem()
_html527 = (_d507 / "index.html").exists() and not (_d507 / "index.html.txt").exists()
for _p in ("index.html", "index.html.txt", "notes.txt"):
    (_d507 / _p).unlink(missing_ok=True)
klopt(_html527, "U527: hernoemen naar 'index.html' houdt .html (geen 'index.html.txt')")
klopt(sorted(p.name for p in _d507.iterdir()) == ["Taart v1.2.odt"],
      f"U515: 'Taart v1.2' wordt 'Taart v1.2.odt', en '..' maakt niets verborgens ({sorted(p.name for p in _d507.iterdir())})")
# B128: a name that is shown with a mark hides no extension, so none is added.
(_d507 / "Invoice_\u202efdp.exe").write_text("x")
venster.ververs()
for _ in range(30):
    app.processEvents()
venster.selecteer(_d507 / "Invoice_\u202efdp.exe")
for _ in range(10):
    app.processEvents()
venster.vraag_tekst = lambda *a, **kw: "Invoice"
venster.hernoem()
klopt((_d507 / "Invoice").exists(), f"B128: renamed as typed ({ascii(sorted(p.name for p in _d507.iterdir()))})")
(_d507 / "Invoice").unlink(missing_ok=True)
(_d507 / "Taart v1.2.odt").rename(_d507 / "Taart.odt")
venster.vraag_tekst = lambda *a, **kw: "."
venster.nieuwe_map()
_punt509 = venster.melding.tekst.text()
venster.vraag_tekst = _oud507
klopt((_d507 / "Taart.odt").exists() and not (_d507 / "Taart").exists() and _gevraagd507 == [len("Recept")],
      f"U507: 'Recept' hernoemen naar 'Taart' wordt 'Taart.odt' ({sorted(p.name for p in _d507.iterdir())}, {_gevraagd507})")
klopt(not (_d507.parent / f"{_d507.name} (2)").exists() and ("punten" in _punt509 or "dots" in _punt509),
      f"U509: een map '.' maakt geen map naast deze ({_punt509!r})")
# B090: F2 and Rename on the desktop: the same question and the same rules, without the window of Files (bugos-files --rename).
import contextlib as _ctx90
import io as _io90
import json as _json90
import subprocess as _sp90


def _rename90(name: str, answer) -> tuple:
    """What bugos-files --rename answers about this file when you type this name (None: Cancel), and what it asks."""
    asked, said = [], _io90.StringIO()
    b.vraag_tekst = lambda *a, **k: (asked.append((a[3], k.get("kies_tot"))), answer)[1]
    with _ctx90.redirect_stdout(said):
        code = b.rename_one(str(_d507 / name))
    uit = _json90.loads(said.getvalue())
    return code, [Path(p).name for p in uit["nieuw"]], uit.get("kop", ""), uit.get("tekst", ""), asked


(_d507 / "Brief.odt").write_text("letter")
_all90 = [_rename90(*x) if hasattr(b, "rename_one") else () for x in (
    ("Taart.odt", "Soep"), ("Soep.odt", None), ("Soep.odt", "Soep"), ("Soep.odt", "Brief"), ("Soep.odt", "a/b"),
    ("Soep.odt", " Taart.odt "))]
klopt(_all90[:3] == [(0, ["Soep.odt"], "", "", [("Taart.odt", 5)]), (0, [], "", "", [("Soep.odt", 4)]),
                     (0, [], "", "", [("Soep.odt", 4)])] and _all90[5:] == [(0, ["Taart.odt"], "", "", [("Soep.odt", 4)])],
      f"B090: Rename from the desktop: the new name, and nothing when you cancel ({_all90})")
klopt([x[:3] for x in _all90[3:5]] == [(0, [], "Naam wijzigen")] * 2 and "'Brief.odt'" in _all90[3][3] and "/" in _all90[4][3]
      and (_d507 / "Brief.odt").read_text() == "letter", f"B090: ... a name that cannot be used is said ({_all90[3:5]})")
_code90 = """import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("files", sys.argv[1])
files = importlib.util.module_from_spec(importlib.util.spec_from_loader("files", loader))
loader.exec_module(files)
files.vraag_tekst = lambda *a, **k: "Cake"
files.Bestanden = None   # no window
sys.argv = ["bugos-files", "--rename", sys.argv[2]]
sys.exit(files.main())"""
_run90 = _sp90.run([sys.executable, "-c", _code90, str(ROOT / "system_files/usr/bin/bugos-files"), str(_d507 / "Taart.odt")],
                   capture_output=True, text=True, timeout=60,
                   env=dict(os.environ, PYTHONPATH=str(ROOT / "system_files/usr/lib/bugos/python")))
klopt(_run90.returncode == 0 and _json90.loads(_run90.stdout or "{}") == {"nieuw": [str(_d507 / "Cake.odt")]},
      f"B090: bugos-files --rename asks without opening a window of Files ({_run90.stdout!r}, {_run90.stderr[-200:]!r})")
_made90 = [_sp90.run([sys.executable, "-c", _code90.replace('"--rename"', f'"{_how}"'), str(ROOT / "system_files/usr/bin/bugos-files"),
                      str(_d507)], capture_output=True, text=True, timeout=60,
                     env=dict(os.environ, PYTHONPATH=str(ROOT / "system_files/usr/lib/bugos/python"))) for _how in ("--new-folder", "--new-text")]
_new90 = [Path(_json90.loads(r.stdout or "{}").get("nieuw", ["?"])[0]) for r in _made90]
klopt([p.name for p in _new90] == ["Cake", "Cake.txt"] and _new90[0].is_dir() and _new90[1].is_file(),
      f"desktop: New folder and New text file ask Files for a name ({_new90}, {[r.stderr[-200:] for r in _made90]})")
for _p in _new90:
    if _p.exists() and _p.parent == _d507:
        _p.rmdir() if _p.is_dir() else _p.unlink()
if (_d507 / "Cake.odt").exists():
    (_d507 / "Cake.odt").rename(_d507 / "Taart.odt")
(_d507 / "Brief.odt").unlink()
# B128: the tiles had a mark for a character that turns a name around, but everything else in Files still showed
# 'Invoice_exe.pdf': the messages and questions, the window title, the path, the sidebar, the columns, Move to and the tips.
import bugos_files_move as _move128  # noqa: E402
import bugos_shell as _shell128  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton as _Button128, QDialog as _Dialog128, QLabel as _Label128,  # noqa: E402
                               QLineEdit as _Line128, QMenu as _Menu128, QWidget as _Widget128)

_raw128, _step128 = [], ""


def _look128(top) -> None:
    """Every text of this window, question or menu that still has such a character in it goes in _raw128."""
    texts = []
    for w in (top, *top.findChildren(_Widget128)):
        texts += [w.windowTitle(), w.toolTip()]
        if isinstance(w, (_Label128, _Button128, _Line128)) and w is not venster.pad_invoer:   # (that is the path itself)
            texts.append(w.text())
        if isinstance(w, _Menu128):
            texts += [x for a in w.actions() for x in (a.text(), a.toolTip())]
    if top is venster:
        rows = [venster.zijbalk.item(i) for i in range(venster.zijbalk.count())]
        rows += [venster.bak_model.item(i) for i in range(venster.bak_model.rowCount())] if venster.in_prullenbak else []
        texts += [x for r in rows for x in (r.toolTip(), "" if venster.in_prullenbak else r.text())]
    _raw128.extend((_step128, ascii(x)) for x in dict.fromkeys(texts) if set(x) & set(_turned))


def _wait128(n: int = 40) -> None:
    for _ in range(n):
        app.processEvents()
        time.sleep(0.002)


_photos128 = _d507 / "Photos \u202egpj"
_exe128, _note128 = _photos128 / "Invoice_\u202efdp.exe", _photos128 / "Note_\u202efdp.txt"
_photos128.mkdir()
_exe128.write_text("x")
_note128.write_text("x")
_exec128, _shell128.VraagDialoog.exec = _shell128.VraagDialoog.exec, lambda q: (_look128(q), _Dialog128.DialogCode.Rejected)[1]
venster.ga_naar(_photos128)
_wait128()
venster.selecteer(_exe128)
_wait128()
_look128(venster)
for _step128, _do128 in {
        "columns": lambda: (venster.zet_weergave("kolommen"), venster.selecteer(_exe128)),
        "tiles": lambda: (venster.zet_weergave("tegels"), venster.selecteer(_exe128)),
        "rename": venster.hernoem,
        "properties": venster.eigenschappen,
        "name taken": lambda: (setattr(venster, "vraag_tekst", lambda *a, **k: _note128.name), venster.hernoem()),
        "pinned": lambda: venster.zet_snel(_photos128),
        "menu": lambda: _look128(venster.maak_menu(None, True)),
        "clash": lambda: _look128(_move128.ClashDialog(venster, _exe128, _exe128)),
        "gone": lambda: venster.ga_naar(_photos128 / "Old \u202egpj"),
        "trash": lambda: (venster.weggooien(), venster.klus and venster.klus.wait(5000), _wait128(), venster.open_prullenbak()),
}.items():
    _do128()
    _wait128()
    _look128(venster)
_shell128.VraagDialoog.exec, venster.vraag_tekst = _exec128, _oud507
klopt(not _raw128, f"B128: no text in Files has a name that turns itself around ({_raw128})")
venster.ongedaan()
venster.klus and venster.klus.wait(5000)
venster.zet_snel(_photos128, False)
_wait128()
_same128 = _rename90(f"{_photos128.name}/{_exe128.name}", "Invoice_\ufffdfdp.exe") if _exe128.exists() else ()
_new128 = _rename90(f"{_photos128.name}/{_exe128.name}", "Bill.exe") if _exe128.exists() else ()
klopt(_same128 == (0, [], "", "", [("Invoice_\ufffdfdp.exe", len("Invoice_\ufffdfdp"))]) and _new128[1] == ["Bill.exe"],
      f"B128: Rename shows the name with the mark; without a change the file keeps its name ({ascii(_same128)}, {ascii(_new128)})")
# B395: Hebrew and Arabic names really have such characters. Another name for one of those put the mark itself in the name. A mark that
# you leave is again the character that it stands for; one that you delete, or that comes from somewhere else, is not in the name.
_marks395 = {}
for _p395 in _photos128.iterdir():
    _p395.unlink()
venster.ga_naar(_photos128)
_wait128()
for _why395, _old395, _typed395, _want395 in (
        ("text after it", "\u05d3\u05d5\u05d7\u200f 2026.txt", "\u05d3\u05d5\u05d7\ufffd 2027.txt", "\u05d3\u05d5\u05d7\u200f 2027.txt"),
        ("text before it", "Note 1\u061c.txt", "My note 2\ufffd.txt", "My note 2\u061c.txt"),
        ("two of them", "\u202bshalom\u202c - 1.txt", "\ufffdalom\ufffd - 22.txt", "\u202balom\u202c - 22.txt"),
        ("the last of two", "b\u202bb\u202c", "b 2 b\ufffd", "b 2 b\u202c"),
        ("one deleted", "\u202bshalom\u202c.txt", "shalom\ufffd 2.txt", "shalom\u202c 2.txt"),
        ("all deleted", "\u202bshalom\u202c.txt", "shalom.txt", "shalom.txt"),
        ("from somewhere else", "Bill.txt", "Bill\ufffd 2.txt", "Bill 2.txt"),
        ("really in the name", "Caf\ufffd 1.txt", "Caf\ufffd\ufffd 2.txt", "Caf\ufffd 2.txt"),
        ("nothing but a mark", "Bill.txt", "\ufffd", "Bill.txt")):
    for _where395 in ("desktop", "Files"):
        (_photos128 / _old395).write_text("x")
        if _where395 == "desktop":
            _said395 = _rename90(f"{_photos128.name}/{_old395}", _typed395)[2:4]
        else:
            venster.ververs()
            for _ in range(200):
                venster.selecteer(_photos128 / _old395)
                _wait128(5)
                if venster.gekozen() == [_photos128 / _old395]:
                    break
            venster.vraag_tekst = lambda *a, **k: _typed395
            venster.hernoem()
        _got395 = sorted(p.name for p in _photos128.iterdir())
        if _got395 != [_want395]:
            _marks395[f"{_why395}, {_where395}"] = ascii(_got395)
        for _p395 in _photos128.iterdir():
            _p395.unlink()
venster.vraag_tekst = _oud507
klopt(not _marks395, f"B395: another name keeps the characters behind the marks that you left, and never has a mark ({_marks395})")
venster.melding.hide()
venster.ga_naar(_d507)
_wait128()
_sh.rmtree(_photos128)
# B112: the disk of a virtual machine is mostly empty, and those parts take no space. A copy to another drive wrote them out
# in full: a disk of 20 GB with 1 GB in it did not fit on a drive with 10 GB free.
_vm112 = Path(tempfile.mkdtemp(prefix="bugos-holes-"))
_sizes112 = {}
for _name, _parts, _length in (("disk.img", {0: b"a", 5 << 20: b"bc", 63 << 20: b"d"}, 80 << 20), ("empty.img", {}, 30 << 20),
                               ("full.bin", {0: os.urandom(3 << 20)}, 3 << 20), ("nothing.txt", {}, 0)):
    with open(_vm112 / _name, "wb") as _f:
        for _at, _data in _parts.items():
            _f.seek(_at)
            _f.write(_data)
        _f.truncate(_length)
(_vm112 / "there").mkdir()
for _fast in (True, False):   # with the kernel's own copy, and on a drive that cannot do that
    _cfr112 = os.copy_file_range
    if not _fast:
        os.copy_file_range = lambda *a, **k: (_ for _ in ()).throw(OSError(18, "Invalid cross-device link"))
    try:
        for _name in ("disk.img", "empty.img", "full.bin", "nothing.txt"):
            _job112 = b.Klus([_vm112 / _name], _vm112 / "there", False)
            _job112.run()
            _new = _vm112 / "there" / _name
            _sizes112[_name, _fast] = (_new.exists() and _new.read_bytes() == (_vm112 / _name).read_bytes(),
                                       _new.exists() and _new.stat().st_blocks * 512 <= (_vm112 / _name).stat().st_blocks * 512 + 65536,
                                       _job112.bytes_done == _job112.bytes_total == (_vm112 / _name).stat().st_size)
            _new.unlink(missing_ok=True)
    finally:
        os.copy_file_range = _cfr112
_holes112 = (_vm112 / "disk.img").stat().st_blocks * 512 < 1 << 20   # (this drive keeps empty parts)
klopt(all(same for same, _small, _count in _sizes112.values()), f"B112: every copy is the same as the original ({_sizes112})")
klopt(_holes112 and all(small for _same, small, _count in _sizes112.values()),
      f"B112: the empty parts of a file take no space in the copy either ({_sizes112})")
klopt(all(count for _same, _small, count in _sizes112.values()), f"B112: ... and the progress still counts them ({_sizes112})")
import shutil as _sh112
_sh112.rmtree(_vm112)
# B115: the picture in a document (an .odt keeps one of its first page) was unpacked without a look at its size: a document
# of 300 kB took 600 MB as soon as you opened the folder it is in.
import struct as _struct115
import tracemalloc as _mem115
import zipfile as _zip115
from PySide6.QtCore import QBuffer as _QBuffer115, QByteArray as _QByteArray115
from PySide6.QtGui import QImage as _QImage115


def _png115(width: int, height: int) -> bytes:
    picture, data = _QImage115(width, height, _QImage115.Format.Format_Grayscale8), _QByteArray115()
    picture.fill(0)
    out = _QBuffer115(data)
    out.open(_QBuffer115.OpenModeFlag.WriteOnly)
    picture.save(out, "PNG")
    return bytes(data)


def _open115(name: str, picture: bytes, how: int = _zip115.ZIP_DEFLATED, said: int | None = None) -> tuple[int, int]:
    """Make this document, and its thumbnail: (how wide that is, how many MB it took). said: the size the file gives itself."""
    odt = _d507 / name
    with _zip115.ZipFile(odt, "w", how) as z:
        z.writestr("Thumbnails/thumbnail.png", picture)
    if said is not None:
        raw = bytearray(odt.read_bytes())
        _struct115.pack_into("<I", raw, raw.rindex(b"PK\x01\x02") + 24, said)
        odt.write_bytes(raw)
    _mem115.start()
    try:
        try:
            width = b.maak_voorbeeld(str(odt)).width()
        except _zip115.BadZipFile:
            width = 0
        return width, _mem115.get_traced_memory()[1] >> 20
    finally:
        _mem115.stop()
        odt.unlink()


_page115 = _png115(181, 256)
_docs115 = {"letter.odt": _open115("letter.odt", _page115),
            "invoice.odt": _open115("invoice.odt", _page115 + bytes(60 << 20)),
            "bill.odt": _open115("bill.odt", _page115 + bytes(60 << 20), said=1000),   # (the size it gives is a lie)
            "sums.ods": _open115("sums.ods", _page115 + bytes(60 << 20), _zip115.ZIP_LZMA, 1000),
            "talk.odp": _open115("talk.odp", _png115(7000, 7000))}
klopt(_docs115["letter.odt"] == (181, 0), f"B115: the picture of a document is shown ({_docs115})")
klopt(all(width == 0 and used < 10 for width, used in list(_docs115.values())[1:]),
      f"B115: ... but not one that is far too large: it would fill the memory ((width, MB): {_docs115})")
import errno as _errno508
klopt("teken" in venster.naam_fout(OSError(_errno508.EINVAL, "Invalid argument")) or
      "character" in venster.naam_fout(OSError(_errno508.EINVAL, "Invalid argument")),
      "U508: een naam die de stick niet kent, in gewone woorden (niet 'Invalid argument')")
# U510: een map waar je niet in mag kijken (thuismap van een ander account) is geen 'lege map'.
_nav510 = sys.modules["bugos_files_navigeren"]
_oud510 = _nav510.os.access
_nav510.os.access = lambda p, m: False if str(p) == str(_d507) else _oud510(p, m)
venster.ga_naar(docs)
venster.ga_naar(_d507)
_nav510.os.access = _oud510
klopt(venster.huidig == docs and ("mag je niet" in venster.melding.tekst.text() or "may not" in venster.melding.tekst.text()),
      f"U510: een map zonder leesrechten opent niet als 'lege map' ({venster.melding.tekst.text()!r})")
from PySide6.QtCore import Qt  # noqa: E402
# U511: de plekken links openen ook met Enter (itemActivated), en een klik opent maar één keer.
_it511 = next(venster.zijbalk.item(i) for i in range(venster.zijbalk.count())
              if (venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) or "").startswith("plek:"))
venster.zijbalk.itemActivated.emit(_it511)
klopt(venster.huidig != docs, f"U511: Enter op een plek links opent die plek ({venster.huidig})")
klopt("self.volgnummer" in (ROOT / "system_files/usr/lib/bugos/python/bugos_files_tegels.py").read_text(),
      "U512: voorbeelden: de nieuwste vraag eerst (wat je nu ziet)")
# U519: een bestand op een map in hetzelfde venster slepen (binnenkomen boven het bestand zelf, loslaten op de map).
from PySide6.QtCore import QMimeData as _QMD519, QPointF as _QPF519, QUrl as _QU519
from PySide6.QtGui import QDragEnterEvent as _QDE519, QDragMoveEvent as _QDM519, QDropEvent as _QDR519
_d519 = Path(tempfile.mkdtemp(prefix="bugos-slepen-"))
(_d519 / "brief.txt").write_text("x")
(_d519 / "Werk").mkdir()
venster.show()
venster.ga_naar(_d519)
for _ in range(80):
    app.processEvents()
def _plek519(naam):
    idx = venster.sorteer.mapFromSource(venster.model.index(str(_d519 / naam)))
    return _QPF519(venster.lijst.visualRect(idx).center())
_md519 = _QMD519()
_md519.setUrls([_QU519.fromLocalFile(str(_d519 / "brief.txt"))])
_vp519 = venster.lijst.viewport()
_A = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
_in519 = _QDE519(_plek519("brief.txt").toPoint(), _A, _md519, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
app.sendEvent(_vp519, _in519)
_mv519 = _QDM519(_plek519("Werk").toPoint(), _A, _md519, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
app.sendEvent(_vp519, _mv519)
_dr519 = _QDR519(_plek519("Werk"), _A, _md519, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
app.sendEvent(_vp519, _dr519)
for _ in range(100):
    app.processEvents()
    if (_d519 / "Werk" / "brief.txt").exists():
        break
    __import__("time").sleep(0.02)
klopt(_in519.isAccepted() and (_d519 / "Werk" / "brief.txt").exists(),
      f"U519: een bestand op een map in hetzelfde venster slepen werkt ({_in519.isAccepted()}, {sorted(p.name for p in (_d519 / 'Werk').iterdir())})")
# U521: plakken terwijl er nog iets loopt: niet stil niets doen.
class _Bezig521:
    def isRunning(self):  # noqa: N802
        return True
_oud_klus521 = venster.klus
venster.klus = _Bezig521()
from PySide6.QtWidgets import QApplication as _QA521
_QA521.clipboard().setMimeData(_md519)
(_d519 / "brief.txt").write_text("y")
_md521 = _QMD519()
_md521.setUrls([_QU519.fromLocalFile(str(_d519 / "brief.txt"))])
_QA521.clipboard().setMimeData(_md521)
venster.plak()
_t521 = venster.melding.tekst.text()
venster.klus = _oud_klus521
_QA521.clipboard().clear()
klopt("Even wachten" in _t521 or "One moment" in _t521, f"U521: plakken tijdens een klus zegt 'even wachten' ({_t521!r})")
# U522: een plaatje uit Firefox (https, geen bestand) loslaten: zeggen hoe het wel kan.
_md522 = _QMD519()
_md522.setUrls([_QU519("https://example.org/foto.jpg")])
app.sendEvent(_vp519, _QDE519(_plek519("brief.txt").toPoint(), _A, _md522, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
app.sendEvent(_vp519, _QDR519(_plek519("brief.txt"), _A, _md522, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
_t522 = venster.melding.tekst.text()
klopt("internet" in _t522, f"U522: iets van internet loslaten zegt hoe je het bewaart ({_t522[:50]!r})")
# U520/U523: Ctrl+klik (met 'enkele klik opent') opent niet; Enter met meer gekozen opent alles.
_geopend = []
_oud_open = venster.openen
venster.openen = lambda index=None: _geopend.append("index" if index is not None else "alles")
_idx = venster.sorteer.mapFromSource(venster.model.index(str(_d519 / "brief.txt")))
_oud_mod = _QA521.keyboardModifiers
venster._laatste_muis = __import__("time").monotonic()
_QA521.keyboardModifiers = staticmethod(lambda: Qt.KeyboardModifier.ControlModifier)
venster.geactiveerd(_idx)
_QA521.keyboardModifiers = _oud_mod
_na_ctrl = list(_geopend)
venster._laatste_muis = 0.0
venster.lijst.selectAll()
venster.geactiveerd(_idx)
venster.openen = _oud_open
klopt(_na_ctrl == [] and _geopend == ["alles"], f"U520/U523: Ctrl+klik opent niet; Enter met meer gekozen opent alles ({_geopend})")
venster.hide()
venster.ga_naar(docs)
venster.selecteer(docs / "map")
_cmd = venster.commands.buttons
klopt(all(_cmd[_k].isEnabled() for _k in ("cut", "copy", "rename", "delete")), "something chosen: Cut, Copy, Rename and Delete in the bar can be used")
klopt(_cmd["restore"].isHidden() and _cmd["empty"].isHidden(), "no Restore and Empty trash outside the trash")
venster.ga_naar(thuis)
klopt(venster.gekozen() == [] and not any(_cmd[_k].isEnabled() for _k in ("cut", "copy", "rename", "delete")) and _cmd["new"].isEnabled(),
      "another folder: nothing stays chosen, and the bar has only what you can do then")


class _BezigeKlus:
    def isRunning(self):  # noqa: N802
        return True


venster.show()
venster.klus = _BezigeKlus()
venster.close()
klopt(venster.isVisible() and venster.sluit_na_klus, "sluiten tijdens kopiëren: venster wacht tot het klaar is")
venster.klus = None
venster._klus_klaar(1, "", False)
for _ in range(20):
    app.processEvents()
klopt(not venster.isVisible(), "sluiten tijdens kopiëren: na het kopiëren gaat het venster vanzelf dicht")
venster.sluit_na_klus = False
venster.show()
# ongedaan maken dat niet lukt (het ding is intussen weg uit de prullenbak): geen 'Teruggezet.'
venster.laatst_weg = [(thuis / ".local" / "share" / "Trash" / "files" / "bestaat-niet.txt",
                       thuis / ".local" / "share" / "Trash" / "info" / "bestaat-niet.txt.trashinfo")]
venster.ongedaan()
klopt("niet terug" in venster.melding.tekst.text(), "ongedaan maken dat mislukt: zegt dat het niet lukte")

# kopiëren en plakken via het venster
klopt(not _cmd["paste"].isEnabled(), "Paste is grey as long as nothing is copied")
venster.ga_naar(docs)
for _ in range(50):
    app.processEvents()
venster.selecteer(docs / "map")
venster.kopieer()
app.processEvents()
klopt(_cmd["paste"].isEnabled(), "Paste can be used after Copy")
venster.ga_naar(doel)
venster.plak()
if venster.klus:
    venster.klus.wait(10000)
for _ in range(20):
    app.processEvents()
klopt((doel / "map (3)" / "binnen.txt").read_text() == "binnenin" and (docs / "map").exists(),
      "plakken: kopie als 'map (3)', het origineel blijft staan")
venster.terug()
venster.open_prullenbak()
klopt(venster.in_prullenbak and venster.lijst.model() is venster.bak_model, "venster: prullenbak opent")
venster.terug()
klopt(not venster.in_prullenbak and venster.huidig == docs, "venster: terug uit de prullenbak")

# 11. een USB-stick in het venster (nep-lijstje dat naar een echte map wijst)
import json  # noqa: E402

stick = TMP / "stick"
(stick / "Foto's").mkdir(parents=True)
nep_bestand = TMP / "lsblk.json"
nep_bestand.write_text(json.dumps({"blockdevices": [
    {"name": "sdx", "path": "/dev/sdx", "type": "disk", "size": 16000000000, "rm": True, "hotplug": True,
     "tran": "usb", "children": [
         {"name": "sdx1", "path": "/dev/sdx1", "type": "part", "size": 16000000000, "fstype": "exfat",
          "label": "Stick van Bugie", "fsavail": 12000000000, "fssize": 16000000000, "mountpoints": [str(stick)]}]}]}))
os.environ["BUGOS_LSBLK"] = str(nep_bestand)
venster.vul_zijbalk()
klopt([x.naam for x in venster.lijst_schijven] == ["Stick van Bugie"], "venster: de stick staat in de zijbalk")
# The sidebar shows each drive with its size at the right, starting with the system drive; 'Deze computer' is no
# longer one of the drives: it is 'Opslag' at the bottom, next to the trash.
from bugos_files_onderdelen import EXTRA_ROL  # noqa: E402

_z = {venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole): venster.zijbalk.item(i)
      for i in range(venster.zijbalk.count())}
_stick_item = _z.get("schijf:/dev/sdx1")
klopt("systeem" in _z and _z["systeem"].text() == "Systeemschijf" and bool(_z["systeem"].data(EXTRA_ROL))
      and _stick_item is not None and _stick_item.data(EXTRA_ROL) == "12 GB vrij" and "computer" not in _z,
      f"zijbalk: Systeemschijf and the stick, each with its free space ({_stick_item.data(EXTRA_ROL) if _stick_item else None}); "
      "no 'Deze computer' among the drives")
klopt([venster.bak_lijst.item(i).text() for i in range(venster.bak_lijst.count())] == ["Opslag", "Prullenbak"],
      "zijbalk: Opslag and Prullenbak at the bottom")
venster.zijbalk_klik(_z["systeem"])
klopt(venster.in_drive and [it.data(Qt.ItemDataRole.UserRole) for it in venster.zijbalk.selectedItems()]
      == ["systeem"], "zijbalk: the system drive opens its top level (Users, Programs, System), and lights up there")
venster.onder_klik(venster.bak_lijst.item(0))
klopt(venster.in_computer and [it.text() for it in venster.bak_lijst.selectedItems()] == ["Opslag"],
      "zijbalk: Opslag at the bottom opens the storage page and lights up")
venster.onder_klik(venster.bak_lijst.item(1))
klopt(venster.in_prullenbak and [it.text() for it in venster.bak_lijst.selectedItems()] == ["Prullenbak"],
      "zijbalk: Prullenbak at the bottom still opens the trash")
from PySide6.QtCore import QEventLoop as _QEL, QTimer as _QT  # noqa: E402
venster.open_computer()
_lus0 = _QEL()   # a real event loop: the storage page made above is really deleted (deleteLater) by now
_QT.singleShot(100, _lus0.quit)
_lus0.exec()
klopt(venster.in_computer and venster.stapel.currentWidget() is venster.computer
      and venster.plek_naam() == "Opslag", "Opslag (was Deze computer): de pagina opent")
tegels = [x for x in venster.computer.widget().findChildren(b.SchijfRij) if x.property("systeem") != "true"]
klopt(len(tegels) == 1 and tegels[0].uitwerp_knop is not None and tegels[0].meer is not None,
      "Deze computer: de stick, met 'Veilig verwijderen' en een knop voor meer")
# B097: a drive with an old system on it. In the computer you can erase it and use it as extra storage. In a USB case that
# is not possible here (it always said no), but you can take it out.
_old97 = {kind: sch.Schijf("/dev/sdo2", "Oude schijf", kind, "/dev/sdo", "/dev/sdo2", grootte=250 * 10**9,
                           inhoud="oud_systeem", systeem_naam="Ubuntu") for kind in ("intern", "extern")}
_menu97 = {kind: venster.schijf_menu(x) for kind, x in _old97.items()}
_texts97 = {kind: [a.text() for a in m.actions() if a.text()] for kind, m in _menu97.items()}
_out97: list = []
_was97, venster.uitwerpen = venster.uitwerpen, lambda *a: _out97.append(a)
for _a in _menu97["extern"].actions():
    if _a.text() == "Veilig verwijderen":
        _a.trigger()
del venster.uitwerpen
klopt("Wissen en als extra opslag gebruiken…" in _texts97["intern"] and "Veilig verwijderen" not in _texts97["intern"]
      and "Wissen en als extra opslag gebruiken…" not in _texts97["extern"]
      and _out97 == [("/dev/sdo", _old97["extern"])],
      f"B097: an old system in a USB case: safely remove, and nothing that is not possible ({_texts97})")
klopt("wissen" in venster.schijf_uitleg(_old97["intern"]) and "wissen" not in venster.schijf_uitleg(_old97["extern"]),
      f"B097: ... and its tooltip does not offer it either ({venster.schijf_uitleg(_old97['extern'])!r})")
menu = venster.schijf_menu(venster.lijst_schijven[0])
# Where bugos-disks is installed (in the built image), the menu ends with the Disks app; in the repo it is not on PATH.
import shutil as _sh  # noqa: E402
klopt([a.text() for a in menu.actions() if a.text()] == ["Openen", "Naam wijzigen…", "Controleren en repareren",
                                                          "Leegmaken (alles wissen)…", "Veilig verwijderen"]
      + (["Schijven (meer mogelijkheden)…"] if _sh.which("bugos-disks") else []),
      "beheer: openen, naam wijzigen, repareren, leegmaken, veilig verwijderen (and Disks when it is installed)")
windows = sch.Schijf("/dev/nvme0n1p3", "Windows", "intern", "/dev/nvme0n1", "/dev/nvme0n1p3", fs="ntfs")
klopt("Leegmaken (alles wissen)…" not in [a.text() for a in venster.schijf_menu(windows).actions()],
      "beheer: een interne schijf (Windows) kun je hier niet wissen")
_gewist: list = []
_oud_vraag, _oud_beheer = venster.vraag_ja, venster.beheer
venster.vraag_ja = lambda *a, **kw: True
_stappen: list = []
venster.beheer = lambda x, *a, **kw: (_gewist.append(x.apparaat), _stappen.append(str(a[0]) if a else ""))
andere = sch.Schijf("/dev/sdq1", "Andere stick", "stick", "/dev/sdq", "/dev/sdq1", fs="vfat")
venster.leegmaak_schijf(andere)                     # zit er niet (meer) in
venster.leegmaak_schijf(windows)                    # intern: nooit
venster.leegmaak_schijf(venster.lijst_schijven[0])  # de stick die er echt in zit
venster.vraag_ja, venster.beheer = _oud_vraag, _oud_beheer
klopt(_gewist == ["/dev/sdx1"], "leegmaken: alleen de stick die er nu echt in zit (geen andere, geen interne)")
# U386: 'Veilig verwijderen' terwijl dit venster nog kopieert: wachten. U387: een schijf die een ander account opende.
class _BezigeKlus:
    def isRunning(self):  # noqa: N802
        return True


_oud_klus = venster.klus
venster.klus = _BezigeKlus()
_bezig_voor = set(venster.bezig)
venster.uitwerpen("/dev/sdx")
_uit_bezig = "/dev/sdx" in venster.bezig
venster.klus = _oud_klus
klopt(not _uit_bezig and "Even wachten" in venster.melding.tekst.text(),
      f"U386: 'Veilig verwijderen' tijdens het kopiëren wacht ({venster.melding.tekst.text()!r})")
venster.ga_naar(Path("/run/media/iemand-anders/FOTOS"))
klopt("iemand-anders" in venster.melding.tekst.text(),
      f"U387: een stick die een ander account opende: dat wordt gezegd ({venster.melding.tekst.text()!r})")
# U369: 'In gebruik nemen': terwijl je een naam kiest, zit er een andere stick op dezelfde plek (sdx, met bestanden):
# niets wissen.
_leeg = sch.Schijf("/dev/sdx", "USB-stick (16 GB)", "stick", "/dev/sdx", "/dev/sdx", grootte=16000000000, nieuw=True)
_oud_vt, _oud_beheer2 = venster.vraag_tekst, venster.beheer
venster.vraag_tekst = lambda *a, **kw: "Nieuw"
_klaar: list = []
venster.beheer = lambda x, *a, **kw: _klaar.append(x.station)
venster.neem_in_gebruik(_leeg)
venster.vraag_tekst, venster.beheer = _oud_vt, _oud_beheer2
klopt(_klaar == [], f"U369: 'In gebruik nemen' wist geen andere stick die intussen op dezelfde plek zit ({_klaar})")
# B093: sticks are sold in packs of two or three. Take one out and plug in its twin, and that one has the same place, size
# and name. Whatever you do with a drive: BugOS only touches the one you chose, also when they are swapped before the
# click (in an open menu), while the question is open, or while the first one is being closed.
import bugos_files_schijven as bfs  # noqa: E402

_bin93, _log93, _twin93 = TMP / "bin-b093", TMP / "b093.log", TMP / "b093-twin.json"
_bin93.mkdir()
for _p in ("udisksctl", "gdbus", "pkexec"):
    (_bin93 / _p).write_text(f'#!/bin/sh\necho "{_p} $*" >> "{_log93}"\n'
                             'if [ "$1" = unmount ] && [ -n "$SWAP93" ]; then cp "$SWAP93" "$BUGOS_LSBLK"; fi\n')
    (_bin93 / _p).chmod(0o755)
_was93 = (os.environ["PATH"], nep_bestand.read_text(), venster.vraag_ja, venster.vraag_tekst, bfs.EIGEN_HULP)
os.environ["PATH"] = f"{_bin93}:{os.environ['PATH']}"
bfs.EIGEN_HULP = str(_bin93 / "pkexec")   # the helper itself is not on this computer


def _stick93(number: int, empty: bool, clone: bool = False) -> str:
    """One of the sticks. clone: an exact copy of stick 1, also its serial number: only the kernel's own number differs."""
    what = 1 if clone else number
    return json.dumps({"blockdevices": [
        {"name": "sdx", "path": "/dev/sdx", "type": "disk", "size": 16_000_000_000, "rm": True, "hotplug": True,
         "tran": "usb", "serial": f"4C5300{what}", "disk-seq": number, "children": [] if empty else [
             {"name": "sdx1", "path": "/dev/sdx1", "type": "part", "size": 16_000_000_000, "fstype": "exfat",
              "label": "STICK", "uuid": f"0000-{what}", "mountpoints": [str(stick)]}]}]})


def _do93(what: str, swap: str = "", clone: bool = False) -> list[str]:
    """Do this with stick 1, and plug in the other one: "" (not at all), "before", "question" or "closing".
    Returns what was sent to udisks."""
    empty = what == "set up"
    other = _stick93(2, empty, clone)
    nep_bestand.write_text(_stick93(1, empty))
    venster.vul_zijbalk()
    x = venster.lijst_schijven[0]
    _log93.write_text("")
    _twin93.write_text(other)
    os.environ["SWAP93"] = str(_twin93) if swap == "closing" else ""

    def answer(given):
        if swap == "question":
            nep_bestand.write_text(other)
        return given

    venster.vraag_ja = lambda *a, **kw: answer(True)
    venster.vraag_tekst = lambda *a, **kw: answer("Photos")
    venster.melding.hide()
    if swap == "before":
        nep_bestand.write_text(other)
    {"erase": venster.leegmaak_schijf, "rename": venster.hernoem_schijf, "repair": venster.repareer_schijf,
     "make it mine": venster.maak_eigen, "set up": venster.neem_in_gebruik,
     "safely remove": lambda x: venster.uitwerpen(x.station)}[what](x)
    clock = time.monotonic()
    while venster.bezig and time.monotonic() - clock < 10:
        app.processEvents()
        time.sleep(0.005)
    return [c.replace("gdbus call --system --interactive --timeout 3600 --dest org.freedesktop.UDisks2 --object-path "
                      "/org/freedesktop/UDisks2/block_devices/", "gdbus ").replace("--method org.freedesktop.UDisks2.", "")
            for c in _log93.read_text().splitlines()]


_all93 = ("erase", "rename", "repair", "make it mine", "safely remove", "set up")
_own93 = {w: _do93(w) for w in _all93}
klopt(all(any(c.startswith("pkexec" if w == "make it mine" else "udisksctl power-off" if w == "safely remove" else "gdbus")
              for c in done) for w, done in _own93.items()), f"B093: the stick you chose: everything works ({_own93})")
_before93 = {(w, clone): _do93(w, "before", clone) for w in _all93 for clone in (False, True)}
klopt(not any(_before93.values()) and "zit er niet meer in" in venster.melding.tekst.text(),
      f"B093: its twin was plugged in before the click: nothing happens, and BugOS says so "
      f"({ {k: v for k, v in _before93.items() if v} }, {venster.melding.tekst.text()!r})")
_question93 = {(w, clone): _do93(w, "question", clone) for w in ("erase", "rename", "make it mine", "set up")
               for clone in (False, True)}
klopt(not any(_question93.values()),
      f"B093: ... while the question was open: nothing happens ({ {k: v for k, v in _question93.items() if v} })")
_closing93 = {(w, clone): _do93(w, "closing", clone) for w in ("erase", "rename", "repair") for clone in (False, True)}
klopt(all(v and not any(c.startswith("gdbus") for c in v) for v in _closing93.values()),
      f"B093: ... while the first one was being closed: the twin is not erased, renamed or repaired ({_closing93})")
# A menu or a page of before the swap: the drives on the page are made again, also when the twin looks the same.
nep_bestand.write_text(_stick93(1, False))
venster.vul_zijbalk()
venster.open_computer()
_rows93 = venster.computer.widget().findChildren(b.SchijfRij)
nep_bestand.write_text(_stick93(2, False))
venster.vul_zijbalk()
klopt(any(x not in _rows93 for x in venster.computer.widget().findChildren(b.SchijfRij)),
      "B093: Storage shows the twin as a new drive, so its buttons are about that one")
os.environ["PATH"], _t, venster.vraag_ja, venster.vraag_tekst, bfs.EIGEN_HULP = _was93
del os.environ["SWAP93"]
nep_bestand.write_text(_t)
venster.vul_zijbalk()
venster.open_computer()
_lus0 = _QEL()   # the rows made above are really gone by now
_QT.singleShot(100, _lus0.quit)
_lus0.exec()
tegels = [x for x in venster.computer.widget().findChildren(b.SchijfRij) if x.property("systeem") != "true"]
# U058: exFAT kent hoogstens 11 tekens; "Stick van Bugie" (15) zou het wissen laten mislukken, dus een kortere naam.
klopt(_stappen and "Stick van Bugie" not in _stappen[0] and "USB-stick" in _stappen[0],
      "U058: leegmaken van een stick met een lange naam (15 tekens) gebruikt een naam die exFAT kent")
_sys = [x for x in venster.computer.widget().findChildren(b.SchijfRij) if x.property("systeem") == "true"]
klopt(venster.ruimte_balk is not None and venster.status.text() == "1 USB-stick of schijf aangesloten",
      "Deze computer: ruimte bovenaan, en 1 aangesloten (C-09a: zegt wat er aangesloten is)")
from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402

klopt(tegels[0].focusPolicy() == Qt.FocusPolicy.StrongFocus and tegels[0].accessibleName() == "Stick van Bugie",
      "toetsenbord: de stick-rij is met Tab te bereiken en heeft een naam voor schermlezers")
_geopend = []
tegels[0].geklikt.connect(lambda: _geopend.append(1))
tegels[0].keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
klopt(_geopend == [1] and venster.huidig == stick, "toetsenbord: Enter op de stick-rij opent hem")
venster.open_computer()
tegels = [x for x in venster.computer.widget().findChildren(b.SchijfRij) if x.property("systeem") != "true"]
tegels[0].geklikt.emit()
klopt(venster.huidig == stick and not venster.in_computer and not venster.uitwerp_knop.isHidden()
      and venster.plek_naam() == "Stick van Bugie", "stick openen: naam bovenin en 'Veilig verwijderen'")
venster.terug()
klopt(venster.in_computer, "terug: weer op Deze computer")
venster.ga_naar(stick / "Foto's")
nep_bestand.write_text(json.dumps({"blockdevices": []}))
venster.vul_zijbalk()
klopt(venster.huidig == thuis and "eruit gehaald" in venster.melding.tekst.text(),
      "stick eruit getrokken: terug naar Thuis, met een melding")
# B094: lsblk can take seconds (a disk that wakes up, a big stick whose free space is counted). The window does not stand
# still for it, and when there is no answer the stick you are in is still there.
_bin94, _list94, _wait94 = TMP / "bin-b094", TMP / "b094.json", TMP / "b094-wait"
_bin94.mkdir()
(_bin94 / "lsblk").write_text(f'#!/bin/sh\nlist=$(cat "{_list94}") || exit 1\nsleep "$(cat "{_wait94}")"\necho "$list"\n')
(_bin94 / "lsblk").chmod(0o755)


def _sticks94(*names: str) -> str:
    return json.dumps({"blockdevices": [
        {"name": f"sd{c}", "path": f"/dev/sd{c}", "type": "disk", "size": 128_000_000_000, "rm": True, "hotplug": True,
         "tran": "usb", "children": [{"name": f"sd{c}1", "path": f"/dev/sd{c}1", "type": "part", "size": 128_000_000_000,
                                      "fstype": "vfat", "label": n, "mountpoints": [str(stick)] if c == "x" else []}]}
        for c, n in zip("xyz", names, strict=False)]})


def _names94(want: list | None = None, seconds: float = 4) -> list:
    """The drives in the sidebar, once they are these (or after so many seconds)."""
    till = time.monotonic() + seconds
    while time.monotonic() < till and [x.naam for x in venster.lijst_schijven] != want:
        app.processEvents()
        time.sleep(0.01)
    return [x.naam for x in venster.lijst_schijven]


_old94 = os.environ["PATH"]
os.environ["PATH"] = f"{_bin94}:{_old94}"
del os.environ["BUGOS_LSBLK"]
venster.apparaten.start()   # an earlier test closed this window, and that stops it
_list94.write_text(_sticks94("STICK"))
_wait94.write_text("0")
venster.vul_zijbalk()
venster.ga_naar(stick / "Foto's")
_list94.write_text(_sticks94("STICK", "SECOND"))
_wait94.write_text("1")
_t94 = time.monotonic()
venster.apparaten.timeout.emit()   # what happens every 3 seconds
_t94 = time.monotonic() - _t94
klopt(_t94 < 0.5 and _names94(["STICK", "SECOND"]) == ["STICK", "SECOND"],
      f"B094: a slow lsblk does not hold up the window ({_t94:.1f} s), and what is new shows up ({_names94(seconds=0)})")
_list94.unlink()   # from now on lsblk fails, like when it takes too long
venster.apparaten.timeout.emit()
_names94(seconds=0.4)
venster.vul_zijbalk()
klopt(venster.huidig == stick / "Foto's" and _names94(seconds=0) == ["STICK", "SECOND"],
      f"B094: no answer from lsblk: you stay in the stick and the drives stay ({venster.huidig}, {_names94(seconds=0)}, "
      f"{venster.melding.tekst.text()!r})")
_list94.write_text(_sticks94("STICK"))
_wait94.write_text("0.5")
venster.apparaten.timeout.emit()
_names94(seconds=0.2)   # lsblk has read the list by now, but is not ready yet
_wait94.write_text("0")
_list94.write_text(_sticks94("STICK", "SECOND", "THIRD"))
venster.vul_zijbalk()
klopt(_names94(["never"], 0.8) == ["STICK", "SECOND", "THIRD"],
      f"B094: an answer from before what you just did does not count any more ({_names94(seconds=0)})")
venster.apparaten.stop()
os.environ["PATH"] = _old94
venster.ga_naar(thuis)
os.environ["BUGOS_LSBLK"] = ""
venster.vul_zijbalk()
venster.open_computer()
for _ in range(20):
    app.processEvents()
leeg = [x for x in venster.computer.widget().findChildren(b.SchijfRij) if x.property("leeg") == "true"]
klopt(len(leeg) == 1, "Deze computer zonder stick: 'Steek een USB-stick in' (en verder niets)")
# U077: 'Ruimte maken > Prullenbak leegmaken' op Deze computer: je blijft op Deze computer, en Terug klopt.
(thuis / "weg-ermee.txt").write_text("x")
b.naar_prullenbak(thuis / "weg-ermee.txt")
_terug_voor = list(venster.terug_lijst)
venster.vraag_ja = lambda *a, **kw: True
venster.leegmaken()
klopt(venster.in_computer and not venster.in_prullenbak and venster.terug_lijst == _terug_voor
      and not b.prullenbak_inhoud(), "U077: prullenbak leegmaken vanaf Deze computer: je blijft daar, Terug klopt")

# 12. opdrachten op de achtergrond (openen, veilig verwijderen): het venster loopt niet vast
from PySide6.QtCore import QElapsedTimer  # noqa: E402


def wacht_op(stappen, laatste=None):
    uitslag = []
    venster.draai(stappen, lambda ok, _uit: uitslag.append(ok), laatste)
    klok = QElapsedTimer()
    klok.start()
    while not uitslag and klok.elapsed() < 10000:
        app.processEvents()
    return uitslag[0] if uitslag else None


klopt(wacht_op([["true"], ["true"]], ["false"]) is True, "achtergrond: alles gelukt (de laatste stap mag mislukken)")
klopt(wacht_op([["true"], ["false"], ["true"]]) is False, "achtergrond: stopt bij een stap die mislukt")
klopt(wacht_op([["bestaat-niet-bugos"]]) is False, "achtergrond: een programma dat er niet is, geeft netjes 'mislukt'")
# U207: het venster sluiten terwijl een schijf klaargemaakt of gewist wordt: wachten, daarna vanzelf dicht.
venster.show()
venster.bezig.add("/dev/sdq1")
venster.close()
_bleef = venster.isVisible()
venster.bezig.discard("/dev/sdq1")
venster._na_schijfklus(True)
app.processEvents()
klopt(_bleef and not venster.isVisible(), "U207: sluiten tijdens een schijfklus: eerst afmaken, dan vanzelf dicht")
venster.sluit_na_klus = False
venster.show()
# U141: naam wijzigen of repareren mislukt: de schijf gaat toch weer open (de laatste stap draait altijd).
_teken = TMP / "weer-open"
_uit: list = []
venster.draai([["false"]], lambda ok, _u: _uit.append(ok), altijd=["touch", str(_teken)])
_k = QElapsedTimer()
_k.start()
while not _uit and _k.elapsed() < 10000:
    app.processEvents()
klopt(_uit == [False] and _teken.exists(), "U141: mislukt het hernoemen of repareren, dan gaat de schijf toch weer open")

# ============================================================== C: bevindingen uit de VM-test (tester C2) ===
from PySide6.QtCore import QPoint, QPointF, QTimer  # noqa: E402
from PySide6.QtGui import QContextMenuEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

_c = TMP / "c-test"
(_c / "Map A").mkdir(parents=True)
(_c / "brief.txt").write_text("hallo")
(_c / "foto.jxl").write_bytes(b"\xff\x0a")   # geen echte JPEG XL: alleen de naam telt hier
venster.resize(1120, 740)
venster.show()
venster.ga_naar(_c)
for _ in range(80):
    app.processEvents()


def _teksten(m) -> list[str]:
    return [a.text() for a in m.actions() if a.text()]


def _idx(naam):
    return venster.sorteer.mapFromSource(venster.model.index(str(_c / naam)))


# B420: the menu of a right click goes away when it closes. All of them stayed in memory, for as long as the window was open.
_there = len(venster.findChildren(_Menu128))
for _ in range(3):
    QTimer.singleShot(0, lambda: app.activePopupWidget().close())
    venster.menu(venster.lijst.visualRect(_idx("brief.txt")).center())
for _ in range(5):
    app.processEvents()
_there = len(venster.findChildren(_Menu128)) - _there
klopt(_there == 0, f"B420: three right clicks leave no menu in memory ({_there} left)")


# C-01: het menu op een tegel en op het lege vlak, zoals in de Verkenner van Windows.
_punt = venster.lijst.visualRect(_idx("brief.txt")).center()
_m = venster.maak_menu(_punt)
import bugos_phone_link as _pl_c01  # noqa: E402  (Share only where KDE Connect is installed, as in the image)
_delen = ["Delen"] if _pl_c01.available() else []
klopt(_teksten(_m) == ["Openen", "Openen met", "Inpakken als zip", "Inpakken als…", *_delen, "Knippen", "Kopiëren",
                       "Pad kopiëren", "Verplaatsen naar", "Kopiëren naar",
                       "Naam wijzigen", "Vastmaken aan Start", "Weggooien", "Eigenschappen"]
      and venster.gekozen() == [_c / "brief.txt"],
      f"C-01: rechts op een bestand: Openen, Openen met, Inpakken als zip, Inpakken als…, Knippen, Kopiëren, "
      f"Verplaatsen naar, Kopiëren naar, Naam wijzigen, Vastmaken aan Start, "
      f"Prullenbak, Eigenschappen ({_teksten(_m)})")
# Een zip: ook 'Alles uitpakken' (zoals Windows). Beide gaan naar bugos-uitpakken.
import zipfile as _zipfile  # noqa: E402
with _zipfile.ZipFile(_c / "pakket.zip", "w") as _z:
    _z.writestr("a.txt", "a")
for _ in range(40):
    app.processEvents()
_m = venster.maak_menu(venster.lijst.visualRect(_idx("pakket.zip")).center())
klopt(_teksten(_m)[:4] == ["Openen", "Openen met", "Alles uitpakken", "Inpakken als zip"],
      f"rechts op een zip: 'Alles uitpakken' ({_teksten(_m)})")
import bugos_files_bewerken as _bew_zip  # noqa: E402
import bugos_files_open as _open_zip  # noqa: E402
_open_zip.keep_way(_open_zip.WINDOW)   # (else the first time asks where to open it, see test_files_tabs.py)
_zip_gestart: list = []
_zip_oud = _bew_zip.start
_bew_zip.start = lambda *cmd: _zip_gestart.append(cmd) or True
_acties = {a.text(): a for a in _m.actions()}
_acties["Alles uitpakken"].trigger()
_acties["Inpakken als zip"].trigger()
_acties["Inpakken als…"].trigger()
_bew_zip.start = _zip_oud
klopt(_zip_gestart == [("bugos-uitpakken", "--uitpakken", str(_c / "pakket.zip")),
                       ("bugos-uitpakken", "--inpakken", str(_c / "pakket.zip")),
                       ("bugos-uitpakken", "--inpakken-als", str(_c / "pakket.zip"))],
      f"'Alles uitpakken', 'Inpakken als zip' and 'Inpakken als…' start Archives ({_zip_gestart})")
(_c / "pakket.zip").unlink()
for _ in range(40):
    app.processEvents()

# Games with Proton: on an .exe, "Start as game (Proton)" (bugos-exe --game) when umu-run is there; a remembered game
# (games.list) gets "Start as program (Wine)" (bugos-exe --wine) instead. Without umu-run: neither.
import shutil as _shutil_game  # noqa: E402
(_c / "Spel.exe").write_bytes(b"MZ")
for _ in range(40):
    app.processEvents()
_which_oud = _shutil_game.which
_shutil_game.which = lambda naam, *a, **k: "/usr/bin/umu-run" if naam == "umu-run" else _which_oud(naam, *a, **k)
_m = venster.maak_menu(venster.lijst.visualRect(_idx("Spel.exe")).center())
_acties = {a.text(): a for a in _m.actions()}
_game_gestart: list = []
_bew_zip.start = lambda *cmd: _game_gestart.append(cmd) or True
if "Starten als game (Proton)" in _acties:
    _acties["Starten als game (Proton)"].trigger()
klopt(_game_gestart == [("bugos-exe", "--game", str((_c / "Spel.exe").resolve()))]
      and "Starten als programma (Wine)" not in _acties,
      f"an .exe: 'Starten als game (Proton)' starts bugos-exe --game ({_teksten(_m)}, {_game_gestart})")
_lijst_game = Path(os.environ["XDG_DATA_HOME"]) / "bugos" / "games.list"
_lijst_game.parent.mkdir(parents=True, exist_ok=True)
_lijst_game.write_text(f"{(_c / 'Spel.exe').resolve()}\t{TMP / 'Games' / 'Spel'}\n")
_m = venster.maak_menu(venster.lijst.visualRect(_idx("Spel.exe")).center())
_acties = {a.text(): a for a in _m.actions()}
_game_gestart.clear()
if "Starten als programma (Wine)" in _acties:
    _acties["Starten als programma (Wine)"].trigger()
klopt(_game_gestart == [("bugos-exe", "--wine", str((_c / "Spel.exe").resolve()))]
      and "Starten als game (Proton)" not in _acties,
      f"a remembered game: 'Starten als programma (Wine)' starts bugos-exe --wine ({_teksten(_m)})")
_shutil_game.which = lambda naam, *a, **k: None if naam == "umu-run" else _which_oud(naam, *a, **k)
_m = venster.maak_menu(venster.lijst.visualRect(_idx("Spel.exe")).center())
klopt(not any("Proton" in x or "(Wine)" in x for x in _teksten(_m)),
      f"without umu-run: no game choice in the menu ({_teksten(_m)})")
_shutil_game.which = _which_oud
_bew_zip.start = _zip_oud
_lijst_game.unlink()
(_c / "Spel.exe").unlink()
for _ in range(40):
    app.processEvents()
QApplication.clipboard().clear()
_leeg_punt = QPoint(venster.lijst.viewport().width() - 5, venster.lijst.viewport().height() - 5)
_m = venster.maak_menu(_leeg_punt)
_rest = [x for x in ("Ongedaan maken",) if venster.laatst_weg or venster.last_job]
klopt(_teksten(_m) == ["Nieuwe map", "Nieuw tekstbestand", "Openen in Terminal", "Pad kopiëren",
                       "Vastmaken aan Snelle toegang",
                       "Sorteren op"] + _rest + ["Verborgen bestanden tonen", "Vernieuwen", "Nieuw tabblad", "Nieuw venster"]
      and venster.gekozen() == [],
      f"C-01: rechts op het lege vlak: Nieuwe map, Nieuw tekstbestand, Openen in Terminal, Vastmaken, Sorteren "
      f"(zonder Plakken), then what the old ≡ menu had: Undo, Show hidden files, Refresh, New window "
      f"({_teksten(_m)})")
_verborgen = next(a for a in _m.actions() if a.text() == "Verborgen bestanden tonen")
klopt(_verborgen.isCheckable() and not _verborgen.isChecked() and _verborgen.shortcut().toString() == "Ctrl+H",
      "the empty area's menu: Show hidden files is a check with its shortcut Ctrl+H")
# "Open in Terminal" (like Windows): the BugOS Terminal in the folder you are in, or in the folder you right-clicked.
_term_gestart: list = []
_bew_zip.start = lambda *cmd: _term_gestart.append(cmd) or True
next(a for a in _m.actions() if a.text() == "Openen in Terminal").trigger()
_m_map = venster.maak_menu(venster.lijst.visualRect(_idx("Map A")).center())
_term_map = [a for a in _m_map.actions() if a.text() == "Openen in Terminal"]
if _term_map:
    _term_map[0].trigger()
klopt(_term_gestart == [("bugos-terminal", "--map", str(venster.huidig)), ("bugos-terminal", "--map", str(_c / "Map A"))]
      and _teksten(_m_map)[:4] == ["Openen", "Openen in nieuw tabblad", "Openen in nieuw venster", "Openen in Terminal"],
      f"Open in Terminal: on the empty area for this folder, on a folder for that folder ({_term_gestart}, "
      f"{_teksten(_m_map)})")
# "Copy as path" (like Windows): the full path as plain text on the clipboard.
next(a for a in _m_map.actions() if a.text() == "Pad kopiëren").trigger()
klopt(QApplication.clipboard().text() == str(_c / "Map A"),
      f"Copy as path: the full path of the folder is on the clipboard ({QApplication.clipboard().text()!r})")
QApplication.clipboard().clear()
venster.lijst.clearSelection()
venster.lijst.setCurrentIndex(_idx("Map A"))
venster.kopieer()
app.processEvents()
_m = venster.maak_menu(_leeg_punt)
klopt("Plakken" in _teksten(_m), f"C-01: met iets gekopieerd staat Plakken in het menu van het lege vlak ({_teksten(_m)})")
venster.open_prullenbak()
klopt(_teksten(venster.maak_menu(QPoint(5, 5))) == ["Zet terug", "Prullenbak leegmaken"],
      "C-01: in de prullenbak: Zet terug en Leegmaken")
venster.ga_naar(_c)
for _ in range(40):
    app.processEvents()
# C-01: het menu komt bij het LOSLATEN van de rechterknop (op Wayland ging een menu bij het indrukken meteen dicht);
# Qt's eigen muis-contextmenu (bij het indrukken) wordt ingeslikt.
_gevraagd: list = []
_oud_menu = venster.menu
venster.menu = lambda punt, toetsenbord=False, globaal=None: _gevraagd.append((punt, globaal))
_vp = venster.lijst.viewport()
_cm = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, _punt, _vp.mapToGlobal(_punt))
QApplication.sendEvent(_vp, _cm)
_na_indrukken = list(_gevraagd)
for _soort in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
    QApplication.sendEvent(_vp, QMouseEvent(_soort, QPointF(_punt), QPointF(_vp.mapToGlobal(_punt)),
                                            Qt.MouseButton.RightButton,
                                            Qt.MouseButton.RightButton if _soort == QEvent.Type.MouseButtonPress
                                            else Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
for _ in range(10):
    app.processEvents()
venster.menu = _oud_menu
klopt(_na_indrukken == [] and len(_gevraagd) == 1 and _gevraagd[0][0] == _punt,
      f"C-01: het menu opent bij het loslaten van de rechterknop, niet bij het indrukken ({_na_indrukken}, {_gevraagd})")
# C-01: ook het lege vlak van een lege map heeft een menu.
_l = TMP / "c-leeg"
_l.mkdir()
venster.ga_naar(_l)
for _ in range(40):
    app.processEvents()
_gevraagd.clear()
venster.menu = lambda punt, toetsenbord=False, globaal=None: _gevraagd.append((punt, globaal))
for _soort in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
    QApplication.sendEvent(venster.leeg, QMouseEvent(_soort, QPointF(20, 20), QPointF(20, 20),
                                                     Qt.MouseButton.RightButton, Qt.MouseButton.NoButton,
                                                     Qt.KeyboardModifier.NoModifier))
for _ in range(10):
    app.processEvents()
venster.menu = _oud_menu
klopt(venster.stapel.currentWidget() is venster.leeg and len(_gevraagd) == 1 and _gevraagd[0][0] is None,
      f"C-01: rechts in een lege map: het menu van de map ({_gevraagd})")
# C-01: Sorteren op grootte: mappen vooraan, dan het grootste bestand.
venster.ga_naar(_c)
(_c / "groot.txt").write_text("x" * 50000)
for _ in range(60):
    app.processEvents()
venster.sorteer_op("grootte")
_volgorde = [venster.sorteer.index(i, 0, venster.lijst.rootIndex()).data() for i in
             range(venster.sorteer.rowCount(venster.lijst.rootIndex()))]
venster.sorteer_op("naam")
klopt(_volgorde[:2] == ["Map A", "groot.txt"], f"C-01: Sorteren op grootte: mappen eerst, dan het grootste ({_volgorde})")
# C-01: Openen met: apps uit mimeinfo.cache die dit soort bestand kunnen openen (geen verborgen apps).
_apps = thuis / ".local" / "share" / "applications"
_apps.mkdir(parents=True, exist_ok=True)
(_apps / "mimeinfo.cache").write_text("[MIME Cache]\ntext/plain=kladblok.desktop;geheim.desktop;\n")
(_apps / "kladblok.desktop").write_text("[Desktop Entry]\nType=Application\nName=Kladblok\nExec=kladblok %f\n")
(_apps / "geheim.desktop").write_text("[Desktop Entry]\nType=Application\nName=Geheim\nNoDisplay=true\nExec=g\n")
from bugos_files_bewerken import openen_met_apps  # noqa: E402

_om = [n for n, _p in openen_met_apps(_c / "brief.txt")]
klopt("Kladblok" in _om and "Geheim" not in _om, f"C-01: Openen met: de apps voor tekst, zonder verborgen ({_om})")
# B393: an & in a name is an & on the screen. Qt takes a single one in the text of a menu entry or a button as 'the next letter
# is the Alt key', so the folder 'R&D' was 'RD' in Move to. QAction.iconText() is the text as Qt shows it.
from PySide6.QtGui import QAction as _Action393  # noqa: E402
from PySide6.QtWidgets import QMenu as _Menu393  # noqa: E402
from bugos_files_navigeren import TitleCrumb as _Kruimel393  # noqa: E402
from bugos_titlebar import text_width as _tw393  # noqa: E402
import bugos_files_plekken as _pl393  # noqa: E402


def _shown_in(menu) -> list[str]:
    return [_Action393(a.text()).iconText() for a in menu.actions() if a.text()]


_rd = thuis / "R&D"
_rd.mkdir()
klopt(_pl393.zet_vast(_rd, True), "B393: a folder with an & in its name is pinned")
(_apps / "cartoons.desktop").write_text("[Desktop Entry]\nType=Application\nName=Tom & Jerry\nExec=cartoons %f\n")
(_apps / "mimeinfo.cache").write_text("[MIME Cache]\ntext/plain=kladblok.desktop;cartoons.desktop;\n")
_m = _Menu393()
venster.move_copy_menus(_m, [_c / "brief.txt"])
_in_menus = {a.menu().objectName(): _shown_in(a.menu()) for a in _m.actions() if a.menu()}
klopt(set(_in_menus) == {"move_to", "copy_to"} and all("R&D" in x for x in _in_menus.values()),
      f"B393: Move to and Copy to show the folder 'R&D' by its name ({_in_menus})")
_m = venster.maak_menu(venster.lijst.visualRect(_idx("brief.txt")).center())
_in_open = next(_shown_in(a.menu()) for a in _m.actions() if a.menu() and a.text() == "Openen met")
klopt("Tom & Jerry" in _in_open, f"B393: Open with shows the app 'Tom & Jerry' by its name ({_in_open})")
_was_393 = venster.huidig
venster.ga_naar(_rd)
_crumb_393 = venster.findChildren(_Kruimel393)[-1]
klopt(_Action393(_crumb_393.text()).iconText() == "R&D" and abs(_crumb_393.text_width() - _tw393("R&D", _crumb_393.weight())) < 0.01,
      f"B393: and so does the path ({_crumb_393.text()!r})")
venster.ga_naar(_was_393)
_pl393.zet_vast(_rd, False)
_rd.rmdir()
(_apps / "cartoons.desktop").unlink()
# D-01: een .exe (of .msi/.deb/.rpm) dubbelklikken gaat rechtstreeks naar BugOS' eigen helper, niet via kde-open
# (KIO weigerde: "het starten van uitvoerbare bestanden is niet toegestaan"). En 'Openen met' noemt die helper, ook al
# is zijn .desktop-bestand verborgen voor het startmenu.
import bugos_files_venster as _fv  # noqa: E402

(_c / "npp.8.7.1.Installer.x64.exe").write_bytes(b"MZ")
(_c / "hello_2.10_amd64.DEB").write_bytes(b"!<arch>")
for _ in range(80):   # het model ziet nieuwe bestanden pas na een paar rondjes van de event-loop
    app.processEvents()
_gestart: list = []
_oud_start, _oud_open = _fv.start, _fv.QDesktopServices.openUrl
_fv.start = lambda *cmd: (_gestart.append(cmd), True)[1]
_fv.QDesktopServices.openUrl = staticmethod(lambda url: _gestart.append(("openUrl", url.toLocalFile())))
for _naam in ("npp.8.7.1.Installer.x64.exe", "hello_2.10_amd64.DEB", "brief.txt"):
    _idx_ = venster.sorteer.mapFromSource(venster.model.index(str(_c / _naam)))
    venster.openen(_idx_)
_fv.start, _fv.QDesktopServices.openUrl = _oud_start, _oud_open
klopt(_gestart == [("bugos-exe", str(_c / "npp.8.7.1.Installer.x64.exe")),
                   ("bugos-package", str(_c / "hello_2.10_amd64.DEB")),
                   ("openUrl", str(_c / "brief.txt"))],
      f"D-01: .exe naar bugos-exe, .deb naar bugos-package, de rest zoals altijd ({_gestart})")
(_apps / "mimeinfo.cache").write_text("[MIME Cache]\ntext/plain=kladblok.desktop;geheim.desktop;\n"
                                      "application/x-msdownload=bugos-exe.desktop;\n"
                                      "application/vnd.microsoft.portable-executable=bugos-exe.desktop;\n"
                                      "application/x-ms-dos-executable=bugos-exe.desktop;\n")
(_apps / "bugos-exe.desktop").write_text((ROOT / "system_files/usr/share/applications/bugos-exe.desktop").read_text())
_om = [n for n, _p in openen_met_apps(_c / "npp.8.7.1.Installer.x64.exe")]
klopt(any("Windows" in n for n in _om), f"D-01: Openen met bij een .exe: Windows-programma (BugOS) staat erbij ({_om})")
# Weer weg: de tests hierna tellen wat er in deze map staat.
(_c / "npp.8.7.1.Installer.x64.exe").unlink()
(_c / "hello_2.10_amd64.DEB").unlink()
for _ in range(40):
    app.processEvents()
_sd = (ROOT / "system_files/usr/bin/bugos-start-data").read_text(encoding="utf-8")
klopt('".exe": "bugos-exe"' in _sd and '".deb": "bugos-package"' in _sd,
      "D-01: ook een .exe uit 'Recent' in het startmenu gaat naar bugos-exe (niet via xdg-open)")
# C-02: een nieuw tekstbestand (leeg, .txt erbij), en nooit een bestaand bestand overschrijven.
_oud_vt = venster.vraag_tekst
_vragen: list = []
venster.vraag_tekst = lambda titel, vraag, tekst, ok="", kies_tot=None: (_vragen.append((tekst, kies_tot)),
                                                                        "Boodschappen")[1]
venster.nieuw_tekstbestand()
venster.nieuw_tekstbestand()
venster.vraag_tekst = _oud_vt
klopt((_c / "Boodschappen.txt").read_text() == "" and (_c / "Boodschappen (2).txt").exists()
      and _vragen[0] == ("Nieuw tekstbestand.txt", len("Nieuw tekstbestand")),
      f"C-02: Nieuw tekstbestand: leeg, .txt erbij, naam vooraf gekozen, en geen overschrijven ({_vragen[:1]})")
klopt("Nieuw tekstbestand" in _teksten(venster.maak_menu(QPoint(venster.lijst.viewport().width() - 5,
                                                                   venster.lijst.viewport().height() - 5))),
      "C-02: 'Nieuw tekstbestand' in the menu of the empty area (the title bar has no text buttons, canvas step 3)")
# The new file is chosen a moment later; if you went to another folder meanwhile, nothing is chosen there.
from PySide6.QtCore import QEventLoop as _Lus, QTimer as _Klok  # noqa: E402
_terug_naar = venster.huidig
venster.ga_naar(docs)
_l = _Lus()
_Klok.singleShot(600, _l.quit)
_l.exec()
klopt(venster.gekozen() == [], f"a late choice of a new file does not land in another folder ({venster.gekozen()})")
venster.ga_naar(_terug_naar)
for _ in range(40):
    app.processEvents()
# C-03: in a normal window (1120 px).
venster.resize(1120, 740)
for _ in range(20):
    app.processEvents()
venster.pas_knoppen()
klopt(_cmd["paste"].isEnabled() and _cmd["paste"].accessibleName() == "Plakken" and _cmd["paste"].toolTip() == "Plakken (Ctrl+V)",
      f"C-03: 'Paste' in the bar, its name as tip and for the screen reader ({_cmd['paste'].toolTip()!r})")
from bugos_files_navigeren import TitleCrumb as _Kruimel  # noqa: E402
_kruimel_x = min(k.mapTo(venster, QPoint(0, 0)).x() for k in venster.findChildren(_Kruimel) if k.isVisible()) \
    + _Kruimel.PAD
_wk = [k.mapTo(venster, QPoint(0, 0)).x() for k in venster.titlebar.window_buttons.buttons()]
klopt(_wk[1] - _wk[0] == 44 and _wk[2] - _wk[1] == 44,
      f"the window buttons touch ({_wk})")
venster.open_prullenbak()
for _ in range(10):
    app.processEvents()
klopt(not venster.leeg_knop.isHidden() and venster.leeg_knop.text() == venster.leeg_knop.accessibleName() == "Prullenbak leegmaken"
      and _cmd["new"].isHidden() and _cmd["cut"].isHidden(), f"C-03: 'Empty trash' in the bar, with its word "
      f"({venster.leeg_knop.accessibleName()!r})")
_titel_x = venster.titel.mapTo(venster, QPoint(0, 0)).x() + venster.titel.margin_left
klopt(venster.titel.isVisible() and _titel_x == _kruimel_x,
      f"Trash: its name starts where the folder names' text starts, so it does not jump ({_titel_x} vs {_kruimel_x})")
venster.ga_naar(_c)
# C-04: een melding van de ene map staat niet meer in de volgende.
venster.melding.toon("2 items gekopieerd.")
venster.ga_naar(_c / "Map A")
klopt(venster.melding.isHidden(), "C-04: naar een andere map: de melding van de vorige map is weg")
venster.melding.toon("Iets")
venster.open_computer()
klopt(venster.melding.isHidden(), "C-04: ook naar Deze computer")
venster.ga_naar(_c)
# C-05: JPEG XL heet net als andere foto's zonder extensie, en krijgt (als Qt hem kan lezen) een voorbeeldje.
klopt(b.toon_naam("vakantie.jxl", False) == "vakantie" and ".jxl" in b.AFBEELDING,
      "C-05: een .jxl-foto toont zijn naam zonder extensie, net als een .jpg")
# C-06: window titles: the place alone, with the name from the sidebar (the app icon in the title bar says it is
# Files, so no ' - Bestanden').
venster.ga_naar(thuis)
_t_thuis = venster.windowTitle()
venster.open_prullenbak()
_t_bak = venster.windowTitle()
venster.open_computer()
_t_pc = venster.windowTitle()
venster.ga_naar(_c)
klopt((_t_thuis, _t_bak, _t_pc, venster.windowTitle()) ==
      ("Thuis", "Prullenbak", "Opslag", "c-test"),
      f"C-06: window titles, the place alone ({_t_thuis!r}, {_t_bak!r}, {_t_pc!r}, {venster.windowTitle()!r})")
# C-08: na een vraag staat de focus weer op de tegels (niet op 'Thuis' in het pad).
import bugos_shell  # noqa: E402

venster.activateWindow()
for _ in range(10):
    app.processEvents()
_oud_exec = bugos_shell.VraagDialoog.exec
bugos_shell.VraagDialoog.exec = lambda self: 0
venster.pad_lay.itemAt(0).widget().setFocus()
import bugos_files_bewerken as _bew8  # noqa: E402

_bew8.Bewerken.vraag_ja(venster, "Echt?", "Zeker weten?", "Ja")   # (venster.vraag_ja is hierboven vervangen)
bugos_shell.VraagDialoog.exec = _oud_exec
klopt(venster.focusWidget() is venster.lijst, f"C-08: na een vraag de focus op de tegels ({venster.focusWidget()})")
# C-07: een BugOS-vraag is een dialoog met alleen een kruisje, en een vaste maat (dan geen 'maximaliseren').
_vd = bugos_shell.VraagDialoog(venster, "Nieuwe map", "Naam van de map:", "Maken", veld=True, waarde="x")
_vl = _vd.windowFlags()
_vd.show()
app.processEvents()
klopt(bool(_vl & Qt.WindowType.WindowCloseButtonHint) and not _vl & Qt.WindowType.WindowMinimizeButtonHint
      and not _vl & Qt.WindowType.WindowMaximizeButtonHint and _vd.minimumSize() == _vd.maximumSize(),
      f"C-07: een vraag heeft alleen een kruisje en een vaste maat ({_vd.minimumSize()}, {_vd.maximumSize()})")
_vd.close()
# C-09: Deze computer.
venster.open_computer()
for _ in range(20):
    app.processEvents()
from PySide6.QtCore import QEvent as _QE  # noqa: E402

app.sendPostedEvents(None, _QE.Type.DeferredDelete.value)   # the rows of earlier visits are still waiting to go
_sys = [x for x in venster.computer.widget().findChildren(b.SchijfRij) if x.property("systeem") == "true"]
klopt(len(_sys) == 1 and _sys[0].meer is None and _sys[0].balk is not None,
      "This computer: BugOS itself is the first drive (like C: in Windows), with a usage bar")
_sys[0].geklikt.emit()
klopt(venster.in_drive and not venster.in_computer, "This computer: clicking the system drive opens its top level")
venster.open_computer()
from PySide6.QtWidgets import QLabel  # noqa: E402

klopt(venster.status.text() == "" and any(lb.text() == "Geen USB-stick aangesloten"
                                          for lb in venster.computer.widget().findChildren(QLabel)),
      f"C-09a: geen 'Niets aangesloten' onder de titel; 'Geen USB-stick aangesloten' in het kopje ({venster.status.text()!r})")
venster.ruimte = {"afbeeldingen": 0, "videos": 0, "documenten": 0, "muziek": 0, "downloads": 0, "prullenbak": 0}
venster.toon_ruimte()
_leg = [k.text() for k in venster.legenda.items]
klopt(any(x.startswith("Al het andere") for x in _leg) and not any(x.startswith("BugOS en apps") for x in _leg),
      f"C-09b: de grijze rest heet 'Al het andere', niet nog een keer 'BugOS en apps' ({_leg})")
_gestart: list = []
import bugos_files_computer as _bfc  # noqa: E402

_oud_start = _bfc.start
_bfc.start = lambda *a: _gestart.append(a)
from bugos_ui import Knop  # noqa: E402

_ak = next(k for k in venster.computer.widget().findChildren(Knop) if k.text() == "Apps verwijderen die je niet gebruikt")
_ak.click()
_bfc.start = _oud_start
klopt(_gestart == [("bugos-store", "--mijn-apps")], f"C-09e: 'Apps verwijderen' opent de Winkel bij Mijn apps ({_gestart})")
# Stond de Winkel al open, dan bleef hij op Wayland achter Bestanden staan (de knop 'deed niets'): zonder startbewijs
# haalt een KWin-scriptje het open venster naar voren.
import bugos_base as _bb  # noqa: E402
_ui = (ROOT / "system_files/usr/lib/bugos/python/bugos_ui.py").read_text(encoding="utf-8")
_vs = _bb.naar_voren_script(4321)
klopt("naar_voren_script(os.getpid())" in _ui and "w.pid === 4321" in _vs and "workspace.activeWindow = w" in _vs,
      "C-09e: een open Winkel komt naar voren, ook zonder startbewijs (KWin-script)")
_oud_tel = venster.tel_grootste
venster.tel_grootste = lambda opnieuw=False: None
venster.toon_grootste()
venster.tel_grootste = _oud_tel
klopt(venster.grootste_kaart.property("uitgelicht") == "true",
      "C-09d: 'Zien wat ruimte inneemt' laat de lijst oplichten (en schuift erheen)")
# C-09c: niets op de pagina houdt het muiswiel tegen (geen schuifje, keuzelijst of eigen schuifvlak): het wiel boven
# een regel of kaart schuift zo de hele pagina. (Een nagemaakt wiel-event gaat in Qt niet naar de ouder, dus we kijken
# naar wat er op de pagina staat.)
from PySide6.QtWidgets import QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox, QComboBox, QWidget  # noqa: E402,E501

_pagina = venster.computer.widget()
_eters = [w for w in _pagina.findChildren(QWidget) if isinstance(w, (QAbstractScrollArea, QAbstractSlider,
                                                                     QAbstractSpinBox, QComboBox))]
klopt(not _eters, f"C-09c: niets op Deze computer vangt het muiswiel zelf ({_eters})")
venster.resize(1120, 740)

# Mooier (2026-12): vaste mappen met hun naam uit de zijbalk, en een lege map met een plaatje en een knop.
_foto = thuis / "Pictures"   # zonder user-dirs.dirs: de standaardnaam
_foto.mkdir(exist_ok=True)
(_foto / "Zomer").mkdir(exist_ok=True)
(thuis / "Agenda").mkdir(exist_ok=True)
klopt(b.plek_namen().get(str(_foto)) == "Afbeeldingen", "Pictures heet in beeld 'Afbeeldingen'")
klopt(str(thuis) not in b.plek_namen(), "Thuis staat er niet in (die heet al zo in het pad)")
venster.ga_naar(_foto)
for _ in range(50):
    app.processEvents()
klopt(venster.plek_naam() == "Afbeeldingen", f"het pad bovenin zegt 'Afbeeldingen' ({venster.plek_naam()})")
klopt(_foto.name == "Pictures", "de map zelf houdt zijn echte naam")
venster.ga_naar(thuis)
for _ in range(80):
    app.processEvents()
_rijen = [venster.sorteer.index(i, 0, venster.lijst.rootIndex()).data(b.PAD_ROL)
          for i in range(venster.sorteer.rowCount(venster.lijst.rootIndex()))]
_rijen = [Path(r).name for r in _rijen if r]
klopt("Pictures" in _rijen and "Agenda" in _rijen and _rijen.index("Pictures") < _rijen.index("Agenda"),
      f"sorteren op de naam in beeld: Afbeeldingen voor Agenda ({_rijen})")
venster.zoek.setText("afbeel")
for _ in range(50):
    app.processEvents()
_gevonden = [Path(venster.sorteer.index(i, 0, venster.lijst.rootIndex()).data(b.PAD_ROL) or "").name
             for i in range(venster.sorteer.rowCount(venster.lijst.rootIndex()))]
klopt(_gevonden == ["Pictures"], f"zoeken op 'afbeel' vindt Pictures ({_gevonden})")
venster.zoek.clear()
# Column view (like the Finder on a Mac): an option next to the tiles, kept for the next window.
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QListView  # noqa: E402

from bugos_files_plekken import PAD_ROL  # noqa: E402

(docs / "map" / "binnen.txt").write_text("hallo")
venster.ga_naar(docs)
for _ in range(50):
    app.processEvents()
klopt(venster.stapel.currentWidget() is venster.lijst and venster.weergave_keuze.nummer() == 0,
      "view: tiles by default")
# List view (like the details view of the Windows Explorer): the second button. Name, Date modified, Type, Size.
_kfile = TMP / "thuis" / ".config" / "bugos" / "bestanden-weergave"
(docs / "groot.bin").write_bytes(b"x" * 300_000)
(docs / "klein.txt").write_text("x")
venster.weergave_keuze.knoppen[1].click()
_eind_d = __import__("time").monotonic() + 10
while __import__("time").monotonic() < _eind_d and venster.sorteer.rowCount(venster.details.rootIndex()) < 4:
    app.processEvents()
for _ in range(30):
    app.processEvents()
klopt(venster.stapel.currentWidget() is venster.details and venster.weergave() is venster.details
      and _kfile.read_text().strip() == "details", "list view: the second button shows the list and keeps the choice")
_kop = venster.details.header()
klopt([venster.sorteer.headerData(_kop.logicalIndex(i), Qt.Orientation.Horizontal) for i in range(_kop.count())]
      == ["Naam", "Gewijzigd", "Soort", "Grootte"], "list view: the columns are Naam, Gewijzigd, Soort, Grootte")


def _details_rijen() -> list[str]:
    _w = venster.details.rootIndex()
    return [Path(venster.sorteer.index(i, 0, _w).data(PAD_ROL) or "").name for i in range(venster.sorteer.rowCount(_w))]


def _cel(naam: str, kolom: int) -> str:
    _w = venster.details.rootIndex()
    for i in range(venster.sorteer.rowCount(_w)):
        if Path(venster.sorteer.index(i, 0, _w).data(PAD_ROL) or "").name == naam:
            return venster.sorteer.index(i, kolom, _w).data() or ""
    return "?"



klopt(_cel("groot.bin", 1) == "300 kB" and _cel("map", 1) == "" and _cel("map", 2) == "Bestandsmap"
      and _cel("klein.txt", 3) != "", f"list view: size in BugOS units, no size for a folder, folders are "
      f"'Bestandsmap' ({_cel('groot.bin', 1)!r}, {_cel('map', 2)!r}, {_cel('klein.txt', 3)!r})")
_kop.sectionClicked.emit(1)   # Size
for _ in range(20):
    app.processEvents()
_r = _details_rijen()
klopt(venster.sorteer.sleutel == "grootte" and _r[0] == "map" and _r.index("groot.bin") < _r.index("klein.txt")
      and _kop.sortIndicatorSection() == 1, f"list view: a click on Grootte sorts the biggest first, folders stay in "
      f"front ({_r})")
_kop.sectionClicked.emit(1)   # Size again: the other way round
for _ in range(20):
    app.processEvents()
_r = _details_rijen()
klopt(venster.sorteer.omgekeerd and _r[0] == "map" and _r.index("klein.txt") < _r.index("groot.bin"),
      f"list view: a second click turns the order around, folders still in front ({_r})")
_kop.sectionClicked.emit(0)   # back to the name, A to Z
for _ in range(20):
    app.processEvents()
klopt(venster.sorteer.sleutel == "naam" and not venster.sorteer.omgekeerd and _kop.sortIndicatorSection() == 0,
      "list view: a click on Naam sorts on the name again, A to Z")
venster.selecteer(docs / "groot.bin")
for _ in range(20):
    app.processEvents()
_gr_idx = venster.details.currentIndex()
_gr_rect = venster.details.visualRect(venster.sorteer.index(_gr_idx.row(), 3, _gr_idx.parent()))
klopt(venster.gekozen() == [docs / "groot.bin"], f"list view: choosing a file chooses it once ({venster.gekozen()})")
_m_d = venster.maak_menu(_gr_rect.center())   # right-click in the Date column of that row
klopt("Naam wijzigen" in _teksten(_m_d) and venster.gekozen() == [docs / "groot.bin"],
      f"list view: right-click anywhere on a row gives the menu of that file ({_teksten(_m_d)})")
venster.sorteer_op("datum")
klopt(_kop.sortIndicatorSection() == 3, "list view: 'Sorteren op > Gewijzigd' moves the arrow to that column")
venster.sorteer_op("naam")
venster.weergave_keuze.knoppen[2].click()
for _ in range(50):
    app.processEvents()
klopt(venster.stapel.currentWidget() is venster.kolommen and _kfile.read_text().strip() == "kolommen",
      "view: the columns button shows the columns and keeps the choice")
klopt(venster.kolommen.rootIndex().data(PAD_ROL) == str(docs), "columns: the first column is the open folder")
# A real event loop (with deferred deletes): Qt deletes the first column's own selection model there, never the
# shared one of the window.
from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
_lus = QEventLoop()
QTimer.singleShot(150, _lus.quit)
_lus.exec()
venster.ga_naar(docs)
klopt(venster.kolommen.selectionModel() is not None, "columns: the window's selection survives going to a folder")
# Wait until the folder is loaded (slow on CI), then choose: the row of 'map' must exist before it can be chosen.
import time as _tijd  # noqa: E402
_eind = _tijd.monotonic() + 10
while _tijd.monotonic() < _eind and venster.sorteer.rowCount(venster.kolommen.rootIndex()) < 3:
    app.processEvents()
for _ in range(20):
    app.processEvents()
venster.selecteer(docs / "map")
_eind = _tijd.monotonic() + 5
while _tijd.monotonic() < _eind and venster.gekozen() != [docs / "map"]:
    app.processEvents()
for _ in range(80):
    app.processEvents()
_kol = [k.rootIndex().data(PAD_ROL) for k in venster.kolommen.findChildren(QListView)]
klopt(venster.gekozen() == [docs / "map"] and str(docs / "map") in _kol,
      f"columns: choosing a folder opens it in the next column ({_kol[-3:]}, {venster.gekozen()})")
# Real clicks through the columns, with real time in between (Qt makes a column active after a short animation and
# then hands the selection over; giving columns the view's selection ourselves made a click in the third column
# choose nothing, seen in the VM).
from PySide6.QtCore import Qt as _Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

(docs / "map" / "diep").mkdir(exist_ok=True)
(docs / "map" / "diep" / "onder.txt").write_text("x")
venster.show()


def _klik_kolom(ouder: Path, naam: str) -> bool:
    for k in venster.kolommen.findChildren(QListView):
        if k.isVisible() and k.rootIndex().data(PAD_ROL) == str(ouder):
            _eind = _tijd.monotonic() + 5
            while _tijd.monotonic() < _eind:
                for r in range(venster.sorteer.rowCount(k.rootIndex())):
                    idx = venster.sorteer.index(r, 0, k.rootIndex())
                    if idx.data(PAD_ROL) == str(ouder / naam):
                        QTest.mouseClick(k.viewport(), _Qt.MouseButton.LeftButton, _Qt.KeyboardModifier.NoModifier,
                                         k.visualRect(idx).center())
                        QTest.qWait(700)
                        return True
                app.processEvents()
    return False


venster.ga_naar(docs)
QTest.qWait(300)
_stappen = [(docs, "map"), (docs / "map", "diep"), (docs / "map" / "diep", "onder.txt")]
_uitkomst = [(_klik_kolom(o, n), venster.gekozen()) for o, n in _stappen]
klopt([g for _, g in _uitkomst] == [[docs / "map"], [docs / "map" / "diep"], [docs / "map" / "diep" / "onder.txt"]]
      and all(k for k, _ in _uitkomst),
      f"columns: clicking through three columns opens each folder and chooses only the last thing ({_uitkomst})")
klopt(venster.plek_naam() == "diep" and venster.huidig == docs,
      f"columns: the path at the top follows the folder you clicked into ({venster.plek_naam()!r})")
venster.zet_weergave("tegels")
klopt(venster.plek_naam() == docs.name or venster.plek_naam() == "Documenten" or venster.plek_naam() == "Documents",
      f"tiles again: the path shows the open folder ({venster.plek_naam()!r})")
venster.zet_weergave("kolommen")
venster.hide()
import shutil as _sh  # noqa: E402
_sh.rmtree(docs / "map" / "diep")
(docs / "leeg_map").mkdir()
for _ in range(50):
    app.processEvents()
_leeg_idx = venster.sorteer.mapFromSource(venster.model.index(str(docs / "leeg_map")))
klopt(_leeg_idx.isValid() and venster.sorteer.hasChildren(_leeg_idx), "columns: an empty folder still gets its own column")
(docs / "leeg_map").rmdir()
_menu = venster.maak_menu(QPoint(5, 5), toetsenbord=True)
klopt(len(_menu.actions()) > 3, f"columns: the right-click menu works the same ({len(_menu.actions())} items)")
if os.environ.get("BUGOS_FILES_FOTO"):
    venster.resize(1100, 640)
    for _ in range(30):
        app.processEvents()
    venster.grab().save(os.environ["BUGOS_FILES_FOTO"])
_tweede = b.Bestanden(docs)
for _ in range(30):
    app.processEvents()
klopt(_tweede.stapel.currentWidget() is _tweede.kolommen, "view: a new window opens with the columns again")
_tweede.close()
venster.weergave_keuze.knoppen[0].click()
for _ in range(30):
    app.processEvents()
klopt(venster.stapel.currentWidget() is venster.lijst and _kfile.read_text().strip() == "tegels",
      "view: back to the tiles")

_leeg = thuis / "Agenda"
venster.ga_naar(_leeg)
for _ in range(80):
    app.processEvents()
klopt(venster.stapel.currentWidget() is venster.leeg and not venster.leeg_nieuw.isHidden(),
      "lege map: het lege vlak met de knop 'Nieuwe map'")
klopt(venster.leeg_beeld.pixmap() is not None and not venster.leeg_beeld.pixmap().isNull(), "lege map: een plaatje")
venster.open_prullenbak()
for _ in range(50):
    app.processEvents()
if venster.stapel.currentWidget() is venster.leeg:
    klopt(venster.leeg_nieuw.isHidden(), "lege prullenbak: geen knop 'Nieuwe map'")

# Quick access: pin a folder to the sidebar (like Windows), click it, unpin it. Stored in the GTK bookmarks file.
_snel = thuis / "Projecten" / "Mijn plan"
_snel.mkdir(parents=True, exist_ok=True)
venster.ga_naar(_snel.parent)
for _ in range(60):
    app.processEvents()


def _zijbalk_sleutels() -> list[str]:
    return [venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) or "" for i in range(venster.zijbalk.count())]


def _zijbalk_teksten() -> list[str]:
    return [venster.zijbalk.item(i).text() for i in range(venster.zijbalk.count())]


klopt(not any(k.startswith("vast:") for k in _zijbalk_sleutels()) and "Snelle toegang" not in _zijbalk_teksten(),
      "quick access: nothing pinned, no 'Snelle toegang' heading")
for _ in range(100):
    app.processEvents()
    if venster.sorteer.mapFromSource(venster.model.index(str(_snel))).isValid():
        break
_ri = venster.sorteer.mapFromSource(venster.model.index(str(_snel)))
_m = venster.maak_menu(venster.lijst.visualRect(_ri).center())
_acties = {a.text(): a for a in _m.actions()}
klopt("Vastmaken aan Snelle toegang" in _acties, f"quick access: right-click on a folder offers pinning ({list(_acties)})")
if "Vastmaken aan Snelle toegang" in _acties:
    _acties["Vastmaken aan Snelle toegang"].trigger()
for _ in range(20):
    app.processEvents()
_bw = thuis / ".config" / "gtk-3.0" / "bookmarks"
klopt(_bw.is_file() and _snel.as_uri() in _bw.read_text(),
      "quick access: the pin is stored in ~/.config/gtk-3.0/bookmarks (as file:// with %20 for spaces)")
klopt(f"vast:{_snel}" in _zijbalk_sleutels() and "Snelle toegang" in _zijbalk_teksten()
      and "Mijn plan" in _zijbalk_teksten(), f"quick access: the sidebar shows the folder under 'Snelle toegang' "
      f"({_zijbalk_teksten()})")
klopt(_zijbalk_teksten().index("Snelle toegang") < _zijbalk_teksten().index("Schijven"),
      "quick access: the section sits above 'Schijven', like in Windows")
_m = venster.maak_menu(venster.lijst.visualRect(_ri).center())
klopt("Losmaken uit Snelle toegang" in _teksten(_m) and "Vastmaken aan Snelle toegang" not in _teksten(_m),
      "quick access: a pinned folder offers 'Losmaken' instead")
# A second pin of the same folder does not make a double entry; other lines in the file are kept.
_bw.write_text(_bw.read_text() + "sftp://server/home Server\n")
venster.zet_snel(_snel)
klopt(_bw.read_text().count(_snel.as_uri()) == 1 and "sftp://server/home Server" in _bw.read_text(),
      "quick access: no double pin, and other bookmarks (sftp) stay in the file")
# Home places like Documenten are already in the sidebar: no pin offered there.
import bugos_files_plekken as _pl_snel  # noqa: E402
klopt(not venster.kan_vast(_pl_snel.thuis()) and venster.kan_vast(_snel) and not venster.kan_vast(_c / "brief.txt"),
      "quick access: no pin for Thuis (already there) or for a file")
# Click: go there, and the item lights up (also inside a subfolder of the pin).
venster.ga_naar(_pl_snel.thuis())
for _ in range(30):
    app.processEvents()
_it = next(venster.zijbalk.item(i) for i in range(venster.zijbalk.count())
           if venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) == f"vast:{_snel}")
venster.zijbalk_klik(_it)
for _ in range(30):
    app.processEvents()
klopt(venster.huidig == _snel, f"quick access: a click opens the pinned folder ({venster.huidig})")
(_snel / "binnen").mkdir(exist_ok=True)
venster.ga_naar(_snel / "binnen")
for _ in range(30):
    app.processEvents()
_kies = [venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) for i in range(venster.zijbalk.count())
         if venster.zijbalk.item(i).isSelected()]
klopt(_kies == [f"vast:{_snel}"], f"quick access: inside a pinned folder its item is selected ({_kies})")
# The sidebar menu on the pin: Open and Unpin.
klopt(_teksten(venster.vast_menu(_snel)) == ["Openen", "Openen in nieuw tabblad", "Openen in nieuw venster", "Losmaken uit Snelle toegang"],
      "quick access: right-click on the pin in the sidebar: Open, Unpin")
# A pinned folder that is gone (deleted elsewhere) does not show up.
_weg = thuis / "Weg"
_weg.mkdir(exist_ok=True)
venster.zet_snel(_weg)
_weg.rmdir()
venster._zijbalk_sleutels = None
venster.vul_zijbalk()
klopt(f"vast:{_weg}" not in _zijbalk_sleutels(), "quick access: a pinned folder that no longer exists is not shown")
_unpin = {a.text(): a for a in venster.vast_menu(_snel).actions()}
_unpin["Losmaken uit Snelle toegang"].trigger()
for _ in range(20):
    app.processEvents()
klopt(f"vast:{_snel}" not in _zijbalk_sleutels() and "Snelle toegang" not in _zijbalk_teksten()
      and _snel.is_dir() and _snel.as_uri() not in _bw.read_text() and "sftp://server/home Server" in _bw.read_text(),
      "quick access: unpin removes it from the sidebar and the file; the folder itself stays")

# ===== Zoom like the Windows Explorer (Ctrl + mouse wheel, Ctrl+Plus/Minus/0, the slider at the bottom right) =====
import json as _json_z  # noqa: E402
import bugos_files_zoom as _zm  # noqa: E402
from PySide6.QtCore import QPoint as _QPz, QPointF as _QPFz  # noqa: E402
from PySide6.QtGui import QImage as _QIz, QWheelEvent as _QWz  # noqa: E402

klopt(_zm.step_zoom("tegels", 1.0, 1) == 1.125 and _zm.step_zoom("tegels", 1.0, -1) == 0.875
      and _zm.step_zoom("tegels", 3.0, 4) == 3.0 and _zm.step_zoom("tegels", 0.5, -9) == 0.5
      and _zm.step_zoom("details", 1.0, 99) == max(_zm.ZOOM_STEPS["details"]),
      "zoom: one step bigger or smaller, never past the smallest or biggest size")
klopt(_zm.nearest_step("tegels", 1.1) == _zm.ZOOM_STEPS["tegels"].index(1.125)
      and _zm.nearest_step("tegels", float("nan")) == _zm.ZOOM_STEPS["tegels"].index(1.0)
      and _zm.nearest_step("tegels", "x") == _zm.ZOOM_STEPS["tegels"].index(1.0),
      "zoom: an odd value lands on the nearest step (nonsense: the normal size)")
_zpad = _zm.zoom_path()
_zpad.parent.mkdir(parents=True, exist_ok=True)
_zpad.write_text("{kapot")
_z_kapot = _zm.read_zoom()
_zpad.write_text(_json_z.dumps({"tegels": 7, "details": "groot", "kolommen": True}))
_z_raar = _zm.read_zoom()
_zpad.unlink()
klopt(_z_kapot == {"tegels": 1.0, "details": 1.0, "kolommen": 1.0}
      and _z_raar == {"tegels": 3.0, "details": 1.0, "kolommen": 1.0},
      f"zoom: a broken or hand-edited file gives normal sizes, too big is the biggest ({_z_kapot}, {_z_raar})")
venster.zet_weergave("tegels")
venster.set_zoom(1.0, "tegels")
venster.set_zoom(1.0, "details")
venster.set_zoom(1.0, "kolommen")
venster.ga_naar(_c)
for _ in range(30):
    app.processEvents()
_g1 = venster.lijst.gridSize()
venster.zoom_step(1)
_g2 = venster.lijst.gridSize()
klopt(_g2.width() > _g1.width() and _g2.height() > _g1.height() and venster.zoom_levels["tegels"] == 1.125,
      f"zoom: Ctrl+Plus makes the tiles bigger ({_g1.width()}x{_g1.height()} -> {_g2.width()}x{_g2.height()})")
klopt(_json_z.loads(_zpad.read_text()).get("tegels") == 1.125, "zoom: the size is kept in ~/.config/bugos/bestanden-zoom")
_view = [a.menu() for a in venster.view_menu().actions()]
venster.size_menu.popup(venster.mapToGlobal(venster.rect().center()))
for _ in range(10):
    app.processEvents()
klopt(venster.size_menu in _view and venster.zoom_balk.isVisible() and venster.zoom_balk.value() == 1.125
      and venster.zoom_balk.schuif.maximum() == len(_zm.ZOOM_STEPS["tegels"]) - 1,
      "zoom: the slider under View > Icon size shows the size of the tiles")
# B666: the app-wide style made these two buttons 32 px high beside a slider of 25, so their icons were 3 px lower than the slider.
_bar = venster.zoom_balk
klopt(all(_bar.rect().contains(_k.geometry()) and abs(_k.geometry().center().y() - _bar.schuif.geometry().center().y()) <= 1
          and _k.width() == _k.height() == _zm.px(28) for _k in (_bar.kleiner, _bar.groter)),
      f"zoom: the two buttons fit beside the slider, at its height ({_bar.height()}, "
      f"{[(_k.geometry().y(), _k.height()) for _k in (_bar.kleiner, _bar.schuif, _bar.groter)]})")
venster.size_menu.close()


def _wiel(dy: int, ctrl: bool = True) -> None:
    _vp = venster.lijst.viewport()
    _e = _QWz(_QPFz(20, 20), _QPFz(_vp.mapToGlobal(_QPz(20, 20))), _QPz(0, 0), _QPz(0, dy), Qt.MouseButton.NoButton,
              Qt.KeyboardModifier.ControlModifier if ctrl else Qt.KeyboardModifier.NoModifier,
              Qt.ScrollPhase.NoScrollPhase, False)
    app.sendEvent(_vp, _e)


_wiel(120)
_na_wiel = venster.zoom_levels["tegels"]
_wiel(120, ctrl=False)
_zonder_ctrl = venster.zoom_levels["tegels"]
_wiel(-120)
_wiel(-120)
klopt((_na_wiel, _zonder_ctrl, venster.zoom_levels["tegels"]) == (1.25, 1.25, 1.0),
      f"zoom: Ctrl + mouse wheel up is bigger, down smaller; without Ctrl it scrolls ({_na_wiel}, {_zonder_ctrl}, "
      f"{venster.zoom_levels['tegels']})")
for _ in range(2):
    _wiel(40)   # a touchpad: small bits that add up
_tussen = venster.zoom_levels["tegels"]
_wiel(40)
klopt(_tussen == 1.0 and venster.zoom_levels["tegels"] == 1.125,
      f"zoom: a touchpad's small bits add up to one step ({_tussen}, {venster.zoom_levels['tegels']})")
for _ in range(30):
    venster.zoom_step(-1)
_klein = venster.lijst.gridSize()
klopt(venster.zoom_levels["tegels"] == 0.5 and not venster.zoom_balk.kleiner.isEnabled() and _klein.width() >= _zm.px(100),
      f"zoom: the smallest tiles stop at 50 % ('Smaller' greyed out), still wide enough for a name ({_klein.width()})")
venster.zoom_balk.groter.click()
klopt(venster.zoom_levels["tegels"] == 0.625, "zoom: the + button next to the slider makes it one step bigger")
venster.zoom_balk.schuif.setValue(venster.zoom_balk.schuif.maximum())
klopt(venster.zoom_levels["tegels"] == 3.0 and not venster.zoom_balk.groter.isEnabled(),
      "zoom: the slider all the way right: extra large tiles")
_sc = {tuple(k.toString() for k in sc.keys()): sc for sc in venster.zoom_toetsen}
_alle = [k for ks in _sc for k in ks]
klopt("Ctrl++" in _alle and "Ctrl+=" in _alle and "Ctrl+-" in _alle and "Ctrl+0" in _alle,
      f"zoom: the keys are Ctrl+Plus (also Ctrl+=), Ctrl+Minus and Ctrl+0 ({_alle})")
next(sc for ks, sc in _sc.items() if "Ctrl+0" in ks).activated.emit()
klopt(venster.zoom_levels["tegels"] == 1.0 and venster.lijst.gridSize() == _g1,
      "zoom: Ctrl+0 brings the tiles back to the normal size")
# Each view keeps its own size: the list can be big while the tiles stay normal.
venster.zet_weergave("details")
for _ in range(30):
    app.processEvents()
_r1 = venster.details.visualRect(venster.sorteer.mapFromSource(venster.model.index(str(_c / "brief.txt")))).height()
venster.zoom_step(2)
for _ in range(10):
    app.processEvents()
_r2 = venster.details.visualRect(venster.sorteer.mapFromSource(venster.model.index(str(_c / "brief.txt")))).height()
klopt(_r2 > _r1 and venster.zoom_levels["details"] == 1.5 and venster.zoom_levels["tegels"] == 1.0
      and venster.zoom_balk.value() == 1.5,
      f"zoom: in the list it makes the rows taller ({_r1} -> {_r2}); the tiles keep their own size")
venster.zet_weergave("kolommen")
for _ in range(20):
    app.processEvents()
klopt(venster.zoom_balk.value() == 1.0 and venster.zoom_view() == "kolommen", "zoom: the columns have their own size too")
venster.zoom_step(1)
klopt(venster.kolommen.tekenaar.zoom == 1.25 and venster.kolommen.columnWidths()[0] > _zm.px(210),
      "zoom: bigger columns: taller rows and wider columns")
venster.zoom_step(-1)
# Every zoom step of the columns (the Finder view), the way the owner zooms: Ctrl+Plus and Ctrl+Minus, Ctrl + mouse
# wheel over a column, and the slider. Seen on the owner's screen: after zooming, a column kept its old place while it
# got wider, so its names, its highlight and its arrows ran under the next column's icons.
from PySide6.QtCore import QRect as _QRk  # noqa: E402
from PySide6.QtGui import QColor as _QCk, QPainter as _QPk  # noqa: E402
from PySide6.QtWidgets import QHeaderView, QStyle as _QSk, QStyleOptionViewItem as _QSOk  # noqa: E402

_kz = _c / "Kolom zoom"
for _n in ("MobaXterm_Portable_v24_with_a_very_long_name", "code", "curseforge", "backup"):
    (_kz / _n).mkdir(parents=True, exist_ok=True)
(_kz / "Bladwijzers-van-Windows-Explorer-2024.html").write_text("x")
for _n in ("Windows XP retro games", "watsappsv2", "UgurSahin", "School-CMDB", "OLD", "New folder", "flappy bird"):
    (_kz / "code" / _n).mkdir(exist_ok=True)
(_kz / "code" / "School-CMDB" / "an extra long file name that never fits in one column.txt").write_text("x")
(_kz / "code" / "School-CMDB" / "sub" / "level4" / "level5").mkdir(parents=True, exist_ok=True)
_kv = venster.kolommen
venster.resize(1120, 740)
venster.show()
venster.ga_naar(_kz)
QTest.qWait(400)
for _p in (_kz / "code", _kz / "code" / "School-CMDB"):
    venster.selecteer(_p)
    QTest.qWait(500)


def _row_overflow(kolom, idx, rect) -> int:
    """How many pixels the row's painter puts outside the row (chosen and under the mouse: the widest it draws)."""
    _margin = 24
    _img = _QIz(rect.width() + 2 * _margin, rect.height() + 2 * _margin, _QIz.Format.Format_ARGB32_Premultiplied)
    _img.fill(0)
    _o = _QSOk()
    _o.rect = _QRk(_margin, _margin, rect.width(), rect.height())
    _o.state |= _QSk.StateFlag.State_Selected | _QSk.StateFlag.State_MouseOver
    _o.font = kolom.font()
    _pt = _QPk(_img)
    _kv.tekenaar.paint(_pt, _o, idx)
    _pt.end()
    return sum(1 for y in range(_img.height()) for x in range(_img.width())
               if not _o.rect.contains(x, y) and _QCk.fromRgba(_img.pixel(x, y)).alpha() > 0)


def _column_errors() -> list[str]:
    """Everything that is out of place in the columns now: columns over each other, a row wider than its column,
    a column wider than the view, the deepest column out of sight, a chosen row on the way scrolled away."""
    QTest.qWait(350)   # Qt slides the view to the new column with a short animation
    _errs = []
    _cols = _kv.open_columns()
    _vpw = _kv.viewport().width()
    for _a, _b in zip(_cols, _cols[1:]):
        if _a.x() + _a.width() != _b.x():
            _errs.append(f"{_a.rootIndex().data()} {_a.geometry().getRect()} / {_b.rootIndex().data()} "
                            f"{_b.geometry().getRect()}")
    for _k in _cols:
        if not isinstance(_k, QListView):
            continue
        if _k.width() > _vpw or _k.width() < _kv.tekenaar.min_width():
            _errs.append(f"{_k.rootIndex().data()} {_k.width()} wide in a view of {_vpw}")
        _m, _r = _k.model(), _k.rootIndex()
        for _i in range(_m.rowCount(_r)):
            _rr = _k.visualRect(_m.index(_i, 0, _r))
            if _rr.left() < 0 or _rr.right() >= _k.viewport().width():
                _errs.append(f"row {_m.index(_i, 0, _r).data()} {_rr.getRect()} in {_k.viewport().width()}")
        _h = _k.currentIndex()
        if _h.isValid() and _h.parent() == _r and not _k.viewport().rect().intersects(_k.visualRect(_h)):
            _errs.append(f"chosen row {_h.data()} out of sight")
    # The deepest column and the column of the chosen row stand in the view as a whole.
    _current_cols = [_k for _k in _cols if _k.rootIndex() == _kv.currentIndex().parent()]
    for _k in set(_cols[-1:] + _current_cols):
        if _k.x() < 0 or _k.x() + _k.width() > _vpw:
            _errs.append(f"column {_k.rootIndex().data()} {_k.geometry().getRect()} not in the view ({_vpw})")
    _total = sum(_k.width() for _k in _cols)
    if _kv.horizontalScrollBar().maximum() != max(0, _total - _vpw):
        _errs.append(f"scroll range {_kv.horizontalScrollBar().maximum()} for {_total} in {_vpw}")
    return _errs


_col_steps = _zm.ZOOM_STEPS["kolommen"]
_col_errs = {}
for _zz in _col_steps:   # the slider, from the smallest to the biggest
    venster.zoom_balk.schuif.setValue(_col_steps.index(_zz))
    _col_errs[f"slider {_zz}"] = _column_errors()
for _ in _col_steps:   # Ctrl+Minus down to the smallest
    next(sc for ks, sc in _sc.items() if "Ctrl+-" in ks).activated.emit()
    _col_errs[f"Ctrl+Minus {_kv.tekenaar.zoom}"] = _column_errors()
_kvp = _kv.open_columns()[0].viewport()
for _ in _col_steps:   # Ctrl + mouse wheel over the first column, up to the biggest
    app.sendEvent(_kvp, _QWz(_QPFz(20, 20), _QPFz(_kvp.mapToGlobal(_QPz(20, 20))), _QPz(0, 0), _QPz(0, 120),
                             Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier,
                             Qt.ScrollPhase.NoScrollPhase, False))
    _col_errs[f"wheel {_kv.tekenaar.zoom}"] = _column_errors()
_col_errs = {k: v for k, v in _col_errs.items() if v}
klopt(not _col_errs and _kv.tekenaar.zoom == max(_col_steps),
      f"columns zoom: at every step the columns stand side by side, every row inside its own column, the deepest "
      f"column and the chosen rows in sight ({_col_errs})")
# Zoomed in, a deeper folder gets a column as wide as the others (Qt gave it the old width).
venster.selecteer(_kz / "code" / "OLD")
QTest.qWait(500)
_col_widths = {_k.rootIndex().data(): _k.width() for _k in _kv.open_columns() if isinstance(_k, QListView)}
klopt(len(set(_col_widths.values())) == 1 and not _column_errors(),
      f"columns zoom: a column opened after zooming is as wide as the others ({_col_widths})")
# The painter never draws outside its row: the highlight, the name and the arrow stay in their own column.
_row_out = {}
for _zz in (min(_col_steps), 1.0, max(_col_steps)):
    venster.set_zoom(_zz, "kolommen")
    QTest.qWait(200)
    for _k in _kv.open_columns():
        if isinstance(_k, QListView):
            _m, _r = _k.model(), _k.rootIndex()
            for _i in range(min(3, _m.rowCount(_r))):
                _ix = _m.index(_i, 0, _r)
                _n = _row_overflow(_k, _ix, _k.visualRect(_ix))
                if _n:
                    _row_out[f"{_zz} {_ix.data()}"] = _n
klopt(not _row_out, f"columns zoom: a row draws nothing outside its own rectangle ({_row_out})")


def _click_row(path: Path) -> None:
    """Click the row of path with the mouse, in the column that shows it (Qt then slides to the next column)."""
    for _k in _kv.open_columns():
        if not isinstance(_k, QListView):
            continue
        _m, _r = _k.model(), _k.rootIndex()
        for _i in range(_m.rowCount(_r)):
            _ix = _m.index(_i, 0, _r)
            if _ix.data(b.PAD_ROL) == str(path):
                _k.scrollTo(_ix)
                QTest.mouseClick(_k.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                                 _k.visualRect(_ix).center())
                return


# Zooming while Qt still slides the view to the column just opened: its slide was worked out from the old widths
# and overruled the new layout, so the deepest columns stood past the right edge until the next click.
venster.set_zoom(1.0, "kolommen")
venster.selecteer(_kz / "code" / "School-CMDB")
QTest.qWait(500)
_race = {}
for _zz, _p in ((1.5, "sub"), (2.0, "sub/level4"), (1.0, "sub/level4/level5"), (1.75, "sub"),
                (1.25, "an extra long file name that never fits in one column.txt")):
    _click_row(_kz / "code" / "School-CMDB" / _p)
    QTest.qWait(40)
    venster.set_zoom(_zz, "kolommen")
    _e = _column_errors()
    if _e:
        _race[f"{_zz} {_p}"] = _e
klopt(not _race, f"columns zoom: zooming right after a click (while Qt slides) keeps the deepest column in the view "
                 f"({_race})")
# The preview has its own minimum width (360 px with large letters): the chosen file's column and the preview stand
# side by side in the view as a whole at every step, not cut off by 16 px. A wide preview stands in for large letters.
_click_row(_kz / "code" / "School-CMDB" / "an extra long file name that never fits in one column.txt")
QTest.qWait(400)
_pv_col = next(_k for _k in _kv.open_columns() if not isinstance(_k, QListView))
_pv_min = (_kv.voorbeeld.minimumWidth(), _pv_col.minimumWidth())
_pv_wide = _kv.viewport().width() * 5 // 8
_kv.voorbeeld.setMinimumWidth(_pv_wide)
_pv_col.setMinimumWidth(_pv_wide)
_pv_errs = {}
for _zz in reversed(_col_steps):
    venster.set_zoom(_zz, "kolommen")
    _e = _column_errors()
    if _e or _kv.horizontalScrollBar().value() != _kv.horizontalScrollBar().maximum():
        _pv_errs[_zz] = _e or [f"scrolled to {_kv.horizontalScrollBar().value()}, not the end"]
_kv.voorbeeld.setMinimumWidth(_pv_min[0])
_pv_col.setMinimumWidth(_pv_min[1])
_pv_col.resize(max(_kv.column_px, _pv_min[1]), _pv_col.height())   # a minimum that got smaller leaves the width
_kv.relayout_columns()
klopt(not _pv_errs, f"columns zoom: with a wide preview the chosen file's column and the preview both fit, scrolled "
                    f"to the end ({_pv_errs})")
# A narrow window (large letters, zoomed in): a column is never wider than the view, so its icons are not cut off.
venster.resize(700, 600)
QTest.qWait(300)
_narrow = _column_errors()
klopt(not _narrow and all(_k.width() <= _kv.viewport().width() for _k in _kv.open_columns()
                          if isinstance(_k, QListView)),
      f"columns zoom: in a narrow window no column is wider than the view ({_narrow})")
# The list: in a narrow window the Name column keeps room for its (zoomed) icon and a name.
venster.zet_weergave("details")
_list_narrow = {}
for _zz in _zm.ZOOM_STEPS["details"]:
    venster.set_zoom(_zz, "details")
    QTest.qWait(30)
    _ns = venster.details.header().sectionSize(0)
    if _ns < venster.details.name_min_width():
        _list_narrow[_zz] = (_ns, venster.details.name_min_width())
venster.resize(1120, 740)
QTest.qWait(100)
klopt(not _list_narrow and venster.details.header().sectionResizeMode(0) == QHeaderView.ResizeMode.Stretch,
      f"list zoom: the Name column never gets narrower than its icon and a name; in a wide window it stretches "
      f"again ({_list_narrow})")
# The tiles in a narrow view (large letters, a small window, zoomed in): a tile is never wider than the view, so no
# picture cut in half and no name cut off by the edge; in a wide view they get the chosen size again.
_tile_zoom = venster.zoom_levels["tegels"]
venster.zet_weergave("tegels")
venster.ga_naar(_kz / "code")
QTest.qWait(200)
venster.lijst.setMaximumWidth(420)
QTest.qWait(100)
_tile_errs = {}
for _zz in _zm.ZOOM_STEPS["tegels"]:
    venster.set_zoom(_zz, "tegels")
    QTest.qWait(30)
    _L = venster.lijst
    _m, _r = _L.model(), _L.rootIndex()
    _out = [_L.visualRect(_m.index(_i, 0, _r)).getRect() for _i in range(_m.rowCount(_r))
            if _L.visualRect(_m.index(_i, 0, _r)).right() >= _L.viewport().width()]
    if _L.gridSize().width() > _L.viewport().width() or _out or _L.horizontalScrollBar().maximum() > 0:
        _tile_errs[_zz] = (_L.gridSize().width(), _L.viewport().width(), _out[:2])
_fit_w = venster.lijst.gridSize().width()
venster.lijst.setMaximumWidth(16777215)
QTest.qWait(100)
klopt(not _tile_errs and _fit_w < b.TegelTekenaar.maat(3.0).width()
      and venster.lijst.gridSize() == b.TegelTekenaar.maat(3.0),
      f"tiles zoom: in a narrow view every tile fits, zoomed in they are as big as fits; in a wide view the chosen "
      f"size again ({_tile_errs}, {_fit_w})")
venster.set_zoom(_tile_zoom, "tegels")
venster.set_zoom(1.5, "details")
venster.zet_weergave("kolommen")
venster.set_zoom(1.0, "kolommen")
venster.hide()
_sh.rmtree(_kz)
venster.open_computer()
klopt(venster.commands.isHidden(), "zoom: no View menu, so no slider, on Storage (nothing to zoom there)")
venster.zet_weergave("tegels")
venster.ga_naar(_c)
klopt(not venster.commands.isHidden() and venster.zoom_balk.value() == 1.0, "zoom: back in a folder, the slider shows its size again")
# Kept for the next window, per view.
venster.set_zoom(2.0, "tegels")
_w2 = b.Bestanden(_c)
klopt(_w2.zoom_levels == {"tegels": 2.0, "details": 1.5, "kolommen": 1.0}
      and _w2.lijst.gridSize() == b.TegelTekenaar.maat(2.0) and _w2.details.itemDelegate().zoom == 1.5,
      f"zoom: a new window opens with the sizes of the last one ({_w2.zoom_levels})")
_w2.close()
_w2.deleteLater()
# HiDPI: thumbnails are asked for at the size they are drawn, times the screen's pixel ratio.
klopt([_zm.thumbnail_bucket(x) for x in (100, 256, 257, 600, 5000)] == [256, 256, 512, 1024, 1024],
      "HiDPI: thumbnails come in the freedesktop sizes 256, 512 and 1024")
venster.devicePixelRatioF = lambda: 2.0   # a 5K2K screen at 200 %
_maten = []
for _zz in (1.0, 1.5, 3.0):
    venster.set_zoom(_zz, "tegels")
    _maten.append(venster.voorbeelden.maat)
del venster.devicePixelRatioF
venster.set_zoom(1.0, "tegels")
klopt(_maten == [256, 512, 1024] and venster.voorbeelden.maat == 256,
      f"HiDPI: at 200 % a normal tile asks for 256 px thumbnails, bigger tiles for 512 and 1024 ({_maten})")
_foto = _c / "groot.png"
_qi = _QIz(2000, 1000, _QIz.Format.Format_RGB32)
_qi.fill(0x3366AA)
_qi.save(str(_foto))
_v512 = b.maak_voorbeeld(str(_foto), 512)
klopt((_v512.width(), _v512.height()) == (512, 256) and (b.maak_voorbeeld(str(_foto)).width()) == 256,
      f"HiDPI: a photo's thumbnail is read at the size asked for ({_v512.width()}x{_v512.height()})")
# A small cached thumbnail (Dolphin's 'normal', 128 px) is not used when a bigger one is there or can be made.
_pdf = _c / "boek.pdf"
_pdf.write_text("%PDF")
import bugos_files_tegels as _tgz  # noqa: E402
_uz, _nz, _cz = _tgz._thumb_plek(str(_pdf))
for _soort, _px in (("normal", 128), ("large", 256)):
    (_cz / _soort).mkdir(parents=True, exist_ok=True)
    _ti = _QIz(_px, _px, _QIz.Format.Format_RGB32)
    _ti.fill(0x22AA22)
    _ti.save(str(_cz / _soort / _nz))
_fd = b.freedesktop_voorbeeld(str(_pdf), 256)
(_cz / "large" / _nz).unlink()
_fd_klein = b.freedesktop_voorbeeld(str(_pdf), 256)
klopt(_fd.width() == 256 and _fd_klein.width() == 128,
      f"HiDPI: the cached thumbnail that is big enough wins; a small one only when there is nothing else "
      f"({_fd.width()}, {_fd_klein.width()})")
(_cz / "normal" / _nz).unlink()
# Zooming in: the thumbnail on screen stays until the sharper one is ready (no flicker), then it is replaced.
_vz = b.Voorbeelden()
_vz._klaar(str(_foto), b.maak_voorbeeld(str(_foto)), _vz.generatie, 256)
_oud_pm = _vz.pixmap(str(_foto))
_vz.zet_maat(512)
_nog = _vz.pixmap(str(_foto))
klopt(_nog is _oud_pm and str(_foto) in _vz.bezig, "HiDPI: zoomed in, the old thumbnail stays while a sharper one is made")
import time as _tijd_z  # noqa: E402
for _ in range(300):
    app.processEvents()
    if str(_foto) not in _vz.bezig:
        break
    _tijd_z.sleep(0.01)
klopt(_vz.pixmap(str(_foto)) is not None and _vz.pixmap(str(_foto)).width() == 512 and _vz.cache_maat[str(_foto)] == 512,
      "HiDPI: ... and then the 512 px one is used")
_vz.stop()
_foto.unlink()
_pdf.unlink()

# B113: crop or turn a photo while its folder is open: the tile kept the old picture until you left the folder. The same for
# a photo that was still being downloaded when it was drawn for the first time (then it never got one).
_pics = _c / "Pics"
_pics.mkdir()


def _photo113(path: Path, colour: int, how: str = "replace") -> None:
    image = _QIz(200, 150, _QIz.Format.Format_RGB32)
    image.fill(colour)
    beside = path.with_name(".new.png")
    image.save(str(beside if how == "replace" else path))
    if how == "replace":   # how Photos and most programs save
        os.replace(beside, path)


def _tile113(path: Path) -> str:
    """The colour of its thumbnail, asked for by drawing the tiles."""
    venster.lijst.viewport().grab()
    pm = venster.voorbeelden.cache.get(str(path))
    return "none" if pm is None else {0xFFCC0000: "red", 0xFF0000CC: "blue", 0xFF00CC00: "green"}.get(
        pm.toImage().pixel(5, 5), "?")


def _becomes113(path: Path, want: str, seconds: float = 6.0) -> str:
    end = _tijd_z.monotonic() + seconds
    while _tijd_z.monotonic() < end and _tile113(path) != want:
        app.processEvents()
        _tijd_z.sleep(0.02)
    return _tile113(path)


_a113, _b113, _c113 = _pics / "a.png", _pics / "b.png", _pics / "c.png"
_photo113(_a113, 0xCC0000)
_photo113(_b113, 0xCC0000)
_c113.write_bytes(_a113.read_bytes()[:60])   # a download that is still running
venster.ga_naar(_pics)
_seen113 = [_becomes113(p, "red") for p in (_a113, _b113)] + [_tile113(_c113)]
_photo113(_a113, 0x0000CC)
_photo113(_b113, 0x0000CC, "in place")
_photo113(_c113, 0x00CC00, "in place")
_now113 = [_becomes113(p, w) for p, w in ((_a113, "blue"), (_b113, "blue"), (_c113, "green"))]
klopt(_seen113 == ["red", "red", "none"] and _now113 == ["blue", "blue", "green"],
      f"B113: a photo that was changed gets its new picture, in the folder that is open ({_seen113}, {_now113})")
_a113.write_text("not a photo any more")
klopt(_becomes113(_a113, "none") == "none" and _tile113(_b113) == "blue",
      "B113: ... and what is not a photo any more loses it, the others keep theirs")
# Looking at the date of the files happens in the background: a drive on the network can take its time.
_stamp113 = getattr(_tgz, "file_stamp", None)
_slow113: list = []
_tgz.file_stamp = lambda pad: (_slow113.append(pad), _tijd_z.sleep(0.4), _stamp113(pad))[2]
_longest113, _end = 0.0, _tijd_z.monotonic() + 1.5
while _tijd_z.monotonic() < _end:
    _t0 = _tijd_z.monotonic()
    _tile113(_b113)
    app.processEvents()
    _longest113 = max(_longest113, _tijd_z.monotonic() - _t0)
    _tijd_z.sleep(0.01)
_tgz.file_stamp = _stamp113
klopt(_slow113 != [] and _longest113 < 0.3 and len(_slow113) <= 6, f"B113: ... without holding up the window ({_longest113:.2f} s, {len(_slow113)} times)")
# ... and not again and again while a download or a recording is still running (for a film that is a lot of work each time).
_made113: list = []
_real113 = _tgz.maak_voorbeeld
_tgz.maak_voorbeeld = lambda pad, *rest: (_made113.append(pad), _real113(pad, *rest))[1]
_end = _tijd_z.monotonic() + 2.5
while _tijd_z.monotonic() < _end:
    with open(_b113, "ab") as _f:
        _f.write(b"more")
    _tile113(_b113)
    app.processEvents()
    _tijd_z.sleep(0.03)
_during113 = len(_made113)
_photo113(_b113, 0x00CC00, "in place")
_after113 = _becomes113(_b113, "green")
_tgz.maak_voorbeeld = _real113
klopt(_during113 == 0 and _after113 == "green",
      f"B113: ... a file that is being written all the time gets it when it is ready ({_during113} times during, {_after113})")
venster.ga_naar(_c)
venster.voorbeelden.pool.waitForDone(3000)
_sh.rmtree(_pics)

# B637: an SVG of 2 kB kept the processor busy for good as soon as you opened its folder, no other photo there or anywhere else got a
# preview, and the program stayed after its window was closed. (In a program of its own: this one has to go on when that happens.)
_hostile = r"""
import os, sys, time
from pathlib import Path
sys.path[:0] = sys.argv[1:3]
folder = Path(sys.argv[3])
os.environ.update(XDG_CACHE_HOME=str(folder / "cache"), PATH=str(folder / "bin") + ":" + os.environ["PATH"])
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
app = QApplication([])
import bugos_files_kolommen, bugos_files_tegels as tiles, hostile_pictures

def ours():     # this program, and what it started: (number, name, seconds on the processor)
    found = []
    for p in Path("/proc").glob("[0-9]*/stat"):
        try:
            name, rest = p.read_text().split("(", 1)[1].rsplit(")", 1)
        except OSError:
            continue
        rest = rest.split()
        if rest[0] != "Z" and str(os.getpid()) in (p.parent.name, rest[1]):
            found.append((int(p.parent.name), name, (int(rest[11]) + int(rest[12])) / os.sysconf("SC_CLK_TCK")))
    return found

def wait(ready, seconds):
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        QTest.qWait(20)
    return ready()

def timed(what):
    start = time.monotonic(); what(); return round(time.monotonic() - start, 2)

said = {}
photo, slow = str(folder / "photo.png"), [str(folder / f"{n}.svg") for n in "abc"]
for path in slow:
    Path(path).write_bytes(hostile_pictures.svg())
previews = tiles.Voorbeelden()
for path in (*slow, photo):
    previews.pixmap(path)
said["photo"] = wait(lambda: previews.cache.get(photo) is not None, 10)
said["ordinary drawing"] = tiles.maak_voorbeeld(str(folder / "good.svg")).size().toTuple()
previews.vergeet()
QTest.qWait(500)
before = sum(s for _pid, _name, s in ours()); QTest.qWait(1000)
said["busy"] = round(sum(s for _pid, _name, s in ours()) - before, 1)
column = bugos_files_kolommen.Voorbeeld()
column.show()
said["column view"] = timed(lambda: column.toon(Path(slow[0]))), timed(lambda: column.toon(Path(photo)))
said["the next photo"] = wait(lambda: column.beeld.pixmap().toImage().pixelColor(5, 5).name() == "#cc0000", 10)
column.toon(Path(slow[1]))
said["closing it"] = timed(column.pictures.close)
previews.pixmap(slow[0]); previews.pixmap(str(folder / "book.pdf"))
said["a page of a PDF"] = wait(lambda: any(name == "sleep" for _pid, name, _s in ours()), 10)
said["closing"] = timed(previews.stop)
said["still there"] = [name for _pid, name, _s in ours() if name == "sleep"]
print(said, flush=True)
del previews, column
"""
_h637 = TMP / "hostile"
(_h637 / "bin").mkdir(parents=True)
(_h637 / "bin" / "pdftoppm").write_text("#!/bin/sh\nexec sleep 60\n")
(_h637 / "bin" / "pdftoppm").chmod(0o755)
(_h637 / "book.pdf").write_text("%PDF")
(_h637 / "good.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24"><rect width="24" height="24" fill="red"/></svg>')
_photo113(_h637 / "photo.png", 0xCC0000)
_t0, _said637 = _tijd_z.monotonic(), {}
try:
    _run637 = subprocess.run([sys.executable, "-c", _hostile, str(ROOT / "system_files/usr/lib/bugos/python"), str(ROOT / "tools"), str(_h637)],
                             capture_output=True, text=True, timeout=60)
    _said637 = ast.literal_eval(_run637.stdout.strip().rpartition("\n")[2] or repr(_run637.stderr[-900:]))
except subprocess.TimeoutExpired:
    _said637 = "the program never ended"
_ok637 = isinstance(_said637, dict)
klopt(_ok637 and _said637["photo"] and _said637["ordinary drawing"] == (24, 24),
      f"B637: next to a drawing that asks for a thousand million shapes, the other files get their preview ({_said637})")
klopt(_ok637 and _said637["busy"] < 0.4, "B637: when you leave the folder, nothing goes on with it")
klopt(_ok637 and max(_said637["column view"]) < 1.5 and _said637["the next photo"] and _said637["closing it"] < 1.5,
      "B637: beside the columns too: the window goes on, and the next photo is there")
klopt(_ok637 and _said637["a page of a PDF"] and _said637["closing"] < 1.5 and not _said637["still there"],
      "B637: closing waits for no preview, and stops the program that makes one")

# ===== Pin to Start / Pin to taskbar (right-click), the same lists as the start menu =====
import bugos_files_pin as _pin  # noqa: E402
_favz = thuis / ".config" / "bugos" / "favorieten.json"
klopt(_pin.start_data() is not None, "pin: Files uses bugos-start-data itself (the start menu's own code)")
venster.ga_naar(_c)
for _ in range(30):
    app.processEvents()
_mz = venster.maak_menu(venster.lijst.visualRect(_idx("Map A")).center())
_az = {a.text(): a for a in _mz.actions()}
klopt("Vastmaken aan Start" in _az and "Losmaken van Start" not in _az,
      f"pin: right-click on a folder offers 'Pin to Start' ({list(_az)})")
_az["Vastmaken aan Start"].trigger()
klopt(_favz.is_file() and str(_c / "Map A") in _json_z.loads(_favz.read_text())
      and "bugos-files.desktop" in _json_z.loads(_favz.read_text()),
      "pin: the folder goes in the start menu's favorieten.json (by its path), the pinned apps stay")
klopt("startmenu" in venster.melding.tekst.text() or "Start" in venster.melding.tekst.text(),
      f"pin: a short message says it is pinned ({venster.melding.tekst.text()!r})")
_mz = venster.maak_menu(venster.lijst.visualRect(_idx("Map A")).center())
_az = {a.text(): a for a in _mz.actions()}
klopt("Losmaken van Start" in _az and "Vastmaken aan Start" not in _az, "pin: a pinned folder offers 'Unpin from Start'")
_az["Losmaken van Start"].trigger()
klopt(str(_c / "Map A") not in _json_z.loads(_favz.read_text()) and (_c / "Map A").is_dir(),
      "pin: unpin takes it out of the start menu; the folder itself stays")
_mz = venster.maak_menu(venster.lijst.visualRect(_idx("brief.txt")).center())
_az = {a.text(): a for a in _mz.actions()}
_az["Vastmaken aan Start"].trigger()
klopt(str(_c / "brief.txt") in _json_z.loads(_favz.read_text()), "pin: a file can be pinned to Start too")
klopt(_pin.is_pinned(_c / "brief.txt") and not _pin.is_pinned(_c / "Map A"), "pin: is_pinned follows the list")
_pin.pin_to_start(_c / "brief.txt", False)
# An installed app (.desktop in an app folder): pinned by its desktop id, the same tile as from the start menu.
_appmap = thuis / ".local" / "share" / "applications"
_appmap.mkdir(parents=True, exist_ok=True)
(_appmap / "test-tekenen.desktop").write_text("[Desktop Entry]\nType=Application\nName=Tekenen\nExec=true\n")
klopt(_pin.pin_id(_appmap / "test-tekenen.desktop") == "test-tekenen.desktop"
      and _pin.pin_id(_c / "Map A") == str(_c / "Map A") and _pin.display_name(_appmap / "test-tekenen.desktop") == "Tekenen",
      "pin: an installed app by its desktop id (and its own name), a folder by its path")
# Pin to taskbar: only for an installed app, when there is a task list on the taskbar and bugos-panel.
_nepbin = TMP / "nep-bin"
_nepbin.mkdir(exist_ok=True)
(_nepbin / "bugos-panel").write_text("#!/bin/sh\necho ok:\n")
(_nepbin / "bugos-panel").chmod(0o755)
(thuis / ".config" / "plasma-org.kde.plasma.desktop-appletsrc").write_text(
    "[Containments][2][Applets][5]\nplugin=org.kde.plasma.icontasks\n\n"
    "[Containments][2][Applets][5][Configuration][General]\nlaunchers=applications:bugos-files.desktop\n")
_oud_path = os.environ["PATH"]
os.environ["PATH"] = f"{_nepbin}:{_oud_path}"
_gestart_pin: list = []
_bw_mod = sys.modules["bugos_files_bewerken"]
_oud_start_pin = _bw_mod.start
_bw_mod.start = lambda *cmd: _gestart_pin.append(cmd) or True
try:
    venster.ga_naar(_appmap)
    for _ in range(60):
        app.processEvents()
        if venster.sorteer.mapFromSource(venster.model.index(str(_appmap / "test-tekenen.desktop"))).isValid():
            break
    _ri = venster.sorteer.mapFromSource(venster.model.index(str(_appmap / "test-tekenen.desktop")))
    _mz = venster.maak_menu(venster.lijst.visualRect(_ri).center())
    _az = {a.text(): a for a in _mz.actions()}
    klopt("Vastmaken aan Start" in _az and "Vastmaken aan taakbalk" in _az,
          f"pin: right-click on an app offers 'Pin to Start' and 'Pin to taskbar' ({list(_az)})")
    if "Vastmaken aan Start" in _az:
        _az["Vastmaken aan Start"].trigger()
    if "Vastmaken aan taakbalk" in _az:
        _az["Vastmaken aan taakbalk"].trigger()
    klopt("test-tekenen.desktop" in _json_z.loads(_favz.read_text())
          and str(_appmap / "test-tekenen.desktop") not in _json_z.loads(_favz.read_text()),
          "pin: an app is pinned to Start by its desktop id")
    klopt(len(_gestart_pin) == 1 and list(_gestart_pin[0][1:]) == ["--taakbalk", "vastmaken", "test-tekenen.desktop"]
          and _gestart_pin[0][0].endswith("bugos-start-data"),
          f"pin: 'Pin to taskbar' goes through bugos-start-data --taakbalk, in the background ({_gestart_pin})")
    venster.ga_naar(_c)
    for _ in range(30):
        app.processEvents()
    _mz = venster.maak_menu(venster.lijst.visualRect(_idx("brief.txt")).center())
    klopt("Vastmaken aan taakbalk" not in _teksten(_mz), "pin: no 'Pin to taskbar' for a file that is not an app")
finally:
    _bw_mod.start = _oud_start_pin
    os.environ["PATH"] = _oud_path
    _pin.pin_to_start(_appmap / "test-tekenen.desktop", False)

# ===== Keys Windows users expect: Ctrl+L / Alt+D (type a path), Alt+Enter (Properties), Ctrl+N, F5, Alt+Up =====
from PySide6.QtGui import QShortcut as _QSz  # noqa: E402
_toetsen = {k.toString() for sc in venster.findChildren(_QSz) for k in sc.keys()}
klopt({"Ctrl+L", "Alt+D", "Alt+Return", "Ctrl+N", "Alt+Up", "F2", "Ctrl+H"} <= _toetsen
      and any(k in _toetsen for k in ("F5", "Ctrl+R")),
      f"keys: Ctrl+L, Alt+D, Alt+Enter, Ctrl+N, F5, Alt+Up, F2 and Ctrl+H are there ({sorted(_toetsen)})")
venster.ga_naar(_c)
venster.start_path_edit()
klopt(not venster.pad_invoer.isHidden() and venster.pad_vak.isHidden() and venster.pad_invoer.text() == str(_c)
      and venster.pad_invoer.selectedText() == str(_c),
      "path: Ctrl+L turns the path into a text field with the whole path, selected")
venster.pad_invoer.setText(str(_c / "Map A"))
venster.finish_path_edit()
klopt(venster.huidig == _c / "Map A" and venster.pad_invoer.isHidden() and not venster.pad_vak.isHidden(),
      f"path: Enter goes to the typed folder and the folder names come back ({venster.huidig})")
venster.start_path_edit()
venster.pad_invoer.setText(str(_c / "bestaat-niet"))
venster.finish_path_edit()
klopt(venster.huidig == _c / "Map A" and not venster.pad_invoer.isHidden()
      and ("bestaat niet" in venster.melding.tekst.text() or "does not exist" in venster.melding.tekst.text()),
      "path: a folder that does not exist: a message, and the text stays to fix it")
venster.escape()
klopt(venster.pad_invoer.isHidden() and not venster.pad_vak.isHidden(), "path: Esc puts the folder names back")
venster.start_path_edit()
venster.pad_invoer.setText("~")
venster.finish_path_edit()
klopt(venster.huidig == thuis, f"path: ~ is your home folder ({venster.huidig})")
venster.start_path_edit()
venster.pad_invoer.setText(str(_c / "brief.txt"))
venster.finish_path_edit()
klopt(venster.huidig == _c, "path: a file: its folder opens (with the file chosen)")
venster.open_prullenbak()
venster.start_path_edit()
klopt(venster.pad_invoer.isHidden(), "path: no path to type in the trash")
venster.ga_naar(_c)


# lost+found at the top of a drive is hidden like Windows' own system folders; Ctrl+H shows it (2026-12-13).
import os.path as _op  # noqa: E402
_schijf = TMP / "schijf-lf"
(_schijf / "lost+found").mkdir(parents=True, exist_ok=True)
(_schijf / "Games").mkdir(exist_ok=True)
(_schijf / "Games" / "lost+found").mkdir(exist_ok=True)
_echt_ismount = _op.ismount
_op.ismount = lambda p, _e=_echt_ismount: str(p) == str(_schijf) or _e(p)
try:
    klopt(_pl15.systeem_map(str(_schijf / "lost+found")) and not _pl15.systeem_map(str(_schijf / "Games" / "lost+found"))
          and not _pl15.systeem_map(str(_schijf / "Games")),
          "lost+found: a system folder only straight at the top of a drive")
    venster.ga_naar(_schijf)
    _lus_lf = _QEL()
    _QT.singleShot(600, _lus_lf.quit)
    _lus_lf.exec()

    def _namen_lf() -> list[str]:
        bron = venster.model
        ouder = bron.index(str(_schijf))
        return sorted(bron.fileName(bron.index(i, 0, ouder)) for i in range(bron.rowCount(ouder))
                      if venster.sorteer.filterAcceptsRow(i, ouder))
    _zonder = _namen_lf()
    venster.wissel_verborgen()
    _met = _namen_lf()
    venster.wissel_verborgen()
    klopt(_zonder == ["Games"] and _met == ["Games", "lost+found"],
          f"lost+found: hidden at the top of a drive, shown with Ctrl+H ({_zonder}, {_met})")
finally:
    _op.ismount = _echt_ismount

# ===== Moving and copying like the Windows Explorer (bugos_files_move): drag and drop, name clashes, Undo, =====
# ===== Move to / Copy to, and progress in bytes.                                                             =====
import time as _time_mv  # noqa: E402
import warnings as _warn_mv  # noqa: E402

import bugos_base as _base_mv  # noqa: E402
import bugos_files_move as _mv  # noqa: E402
from bugos_files_onderdelen import DROP_ROL  # noqa: E402
from PySide6.QtCore import QMimeData as _QMDmv, QPoint as _QPmv, QPointF as _QPFmv, QUrl as _QUmv  # noqa: E402
from PySide6.QtGui import QDragEnterEvent as _QDEmv, QDragMoveEvent as _QDMmv, QDropEvent as _QDRmv  # noqa: E402
from PySide6.QtWidgets import QPushButton as _QPBmv  # noqa: E402

_KEEP, _REPL, _SKIP = _ac_clash.KEEP_BOTH, _ac_clash.REPLACE, _ac_clash.SKIP
_NO = Qt.KeyboardModifier.NoModifier
_CTRL, _SHIFT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
_BOTH = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
_w = Path(tempfile.mkdtemp(prefix="bugos-move-", dir=thuis))   # on the same drive as the trash (the home folder)


def _settle(n: int = 40) -> None:
    for _ in range(n):
        app.processEvents()


def _wait_job(timeout: float = 15.0) -> None:
    """Wait until the job of the window (started now or by a deferred drop) is done and its message is shown."""
    end = _time_mv.monotonic() + timeout
    _settle(5)
    while _time_mv.monotonic() < end:
        app.processEvents()
        if not (venster.klus and venster.klus.isRunning()):
            break
        _time_mv.sleep(0.01)
    _settle(20)


def _mime(*paths: Path) -> _QMDmv:
    md = _QMDmv()
    md.setUrls([_QUmv.fromLocalFile(str(p)) for p in paths])
    return md


def _drag(target, point: _QPmv, md, mods=_NO, actions=_BOTH):
    """Enter, move and drop on 'target' (a viewport or a button). Returns (move event, drop event)."""
    with _warn_mv.catch_warnings():   # Qt 6 only has the old constructors with a QPoint for these two
        _warn_mv.simplefilter("ignore", DeprecationWarning)
        app.sendEvent(target, _QDEmv(point, actions, md, Qt.MouseButton.LeftButton, mods))
        mv = _QDMmv(point, actions, md, Qt.MouseButton.LeftButton, mods)
    app.sendEvent(target, mv)
    dr = _QDRmv(_QPFmv(point), actions, md, Qt.MouseButton.LeftButton, mods)
    app.sendEvent(target, dr)
    return mv, dr


def _drag_move(target, point: _QPmv, md, mods=_NO, actions=_BOTH):
    with _warn_mv.catch_warnings():
        _warn_mv.simplefilter("ignore", DeprecationWarning)
        app.sendEvent(target, _QDEmv(point, actions, md, Qt.MouseButton.LeftButton, mods))
        mv = _QDMmv(point, actions, md, Qt.MouseButton.LeftButton, mods)
    app.sendEvent(target, mv)
    return mv


# 1. The Windows rule: same drive moves, another drive copies; Ctrl copies, Shift moves.
(_w / "a.txt").write_text("a")
(_w / "Dest").mkdir()
_real_same = _mv.zelfde_schijf
klopt(_mv.drop_moves([_w / "a.txt"], _w / "Dest", _NO) and not _mv.drop_moves([_w / "a.txt"], _w / "Dest", _CTRL)
      and _mv.drop_moves([_w / "a.txt"], _w / "Dest", _SHIFT),
      "drag: on the same drive a drop moves; Ctrl copies, Shift moves")
_mv.zelfde_schijf = lambda a, b_: False
klopt(not _mv.drop_moves([_w / "a.txt"], _w / "Dest", _NO) and _mv.drop_moves([_w / "a.txt"], _w / "Dest", _SHIFT),
      "drag: to another drive (a USB stick) a drop copies; Shift still moves")
_mv.zelfde_schijf = _real_same
_trash_file, _trash_info = b.naar_prullenbak(_w / "a.txt")
klopt(not _mv.drop_moves([_trash_file], _w / "Dest", _NO), "drag: something dragged out of the trash is copied, not moved")
b.terugzetten(_trash_file, _trash_info)
klopt(not _mv.can_drop_in([_w / "Dest"], _w / "Dest") and not _mv.can_drop_in([_w / "a.txt"], _w)
      and _mv.can_drop_in([_w / "a.txt"], _w / "Dest"),
      "drag: not a folder into itself, not where it already is; a folder next to it is fine")

# 1b. Dragging over the tiles: the cursor says Move or Copy, the folder tile under the mouse lights up, the drop moves
# (same drive) and is still reported to the other program as Copy.
venster.show()
venster.ga_naar(_w)
_settle(80)


def _tile(name: str) -> _QPmv:
    idx = venster.sorteer.mapFromSource(venster.model.index(str(_w / name)))
    return venster.lijst.visualRect(idx).center()


_vp = venster.lijst.viewport()
_mv1 = _drag_move(_vp, _tile("Dest"), _mime(_w / "a.txt"))
_lit = venster.lijst.property("drop_target")
_mv2 = _drag_move(_vp, _tile("Dest"), _mime(_w / "a.txt"), _CTRL)
_mv3 = _drag_move(_vp, _tile("a.txt"), _mime(_w / "a.txt"))   # over the file itself: the open folder, nothing to do
klopt(_mv1.isAccepted() and _mv1.dropAction() == Qt.DropAction.MoveAction and _mv2.dropAction() == Qt.DropAction.CopyAction,
      f"drag: while dragging the cursor shows Move (same drive) or Copy (Ctrl) ({_mv1.dropAction()}, {_mv2.dropAction()})")
klopt(_lit == str(_w / "Dest") and not venster.lijst.property("drop_target") and not _mv3.isAccepted(),
      f"drag: the folder tile under the mouse lights up, and goes dark elsewhere ({_lit!r})")
_ino = (_w / "a.txt").stat().st_ino
_m, _d = _drag(_vp, _tile("Dest"), _mime(_w / "a.txt"))
_wait_job()
klopt(_d.isAccepted() and _d.dropAction() == Qt.DropAction.CopyAction and (_w / "Dest" / "a.txt").exists()
      and not (_w / "a.txt").exists() and (_w / "Dest" / "a.txt").stat().st_ino == _ino,
      "drag: a drop on the same drive moves it (a rename: the same file), reported to the other program as Copy")
klopt(not venster.lijst.property("drop_target"), "drag: after the drop no tile stays lit")
# Another drive: a drop copies (the original stays).
(_w / "b.txt").write_text("b")
_settle(40)
_mv.zelfde_schijf = lambda a, b_: False
_m, _d = _drag(_vp, _tile("Dest"), _mime(_w / "b.txt"))
_mv.zelfde_schijf = _real_same
_wait_job()
klopt(_m.dropAction() == Qt.DropAction.CopyAction and (_w / "Dest" / "b.txt").exists() and (_w / "b.txt").exists(),
      "drag: a drop on another drive copies it (the original stays)")
# Ctrl on the same drive copies; Shift moves.
_m, _d = _drag(_vp, _tile("Dest"), _mime(_w / "b.txt"), _CTRL)
_wait_job()
klopt((_w / "b.txt").exists() and (_w / "Dest" / "b (2).txt").exists(), "drag: Ctrl+drop on the same drive copies")
(_w / "Dest" / "b (2).txt").unlink()
# A program that only offers Copy: never a move.
_m = _drag_move(_vp, _tile("Dest"), _mime(_w / "b.txt"), _NO, Qt.DropAction.CopyAction)
klopt(_m.dropAction() == Qt.DropAction.CopyAction, "drag: when the other program only offers Copy, it is a copy")

# 2. Drop targets in the sidebar (Home, pinned folders, drives) and in the path at the top.
_settle(20)
_home_item = next(venster.zijbalk.item(i) for i in range(venster.zijbalk.count())
                  if venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) == "plek:thuis")
_sb = venster.zijbalk.viewport()
_pt = venster.zijbalk.visualItemRect(_home_item).center()
_m = _drag_move(_sb, _pt, _mime(_w / "b.txt"))
_lit_sb = bool(_home_item.data(DROP_ROL))
_m, _d = _drag(_sb, _pt, _mime(_w / "b.txt"))
_wait_job()
klopt(_lit_sb and _m.dropAction() == Qt.DropAction.MoveAction and (thuis / "b.txt").exists() and not (_w / "b.txt").exists()
      and not _home_item.data(DROP_ROL),
      "sidebar: a file dropped on Home moves there; Home lights up while you drag over it")
(thuis / "b.txt").rename(_w / "b.txt")
(_w / "Pinned").mkdir()
venster.zet_snel(_w / "Pinned")
_settle(20)
_pin_item = next(venster.zijbalk.item(i) for i in range(venster.zijbalk.count())
                 if venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) == f"vast:{_w / 'Pinned'}")
_m, _d = _drag(_sb, venster.zijbalk.visualItemRect(_pin_item).center(), _mime(_w / "b.txt"), _CTRL)
_wait_job()
klopt((_w / "Pinned" / "b.txt").exists() and (_w / "b.txt").exists(),
      "sidebar: a pinned folder in Quick access is a drop target (Ctrl: a copy)")
venster.zet_snel(_w / "Pinned", False)
_fake_drive = sch.Schijf("/dev/sdz1", "Stick", "stick", "/dev/sdz", "/dev/sdz1", wortel=str(_w / "Dest"))
_old_schijf = venster.schijf
venster.schijf = lambda app_: _fake_drive if app_ == "/dev/sdz1" else None
from PySide6.QtWidgets import QListWidgetItem as _QLWImv  # noqa: E402
_drive_item, _locked_item = _QLWImv("Stick"), _QLWImv("Kluis")
_drive_item.setData(Qt.ItemDataRole.UserRole, "schijf:/dev/sdz1")
_locked_item.setData(Qt.ItemDataRole.UserRole, "schijf:/dev/sdq1")
klopt(venster.sidebar_folder(_drive_item) == _w / "Dest" and venster.sidebar_folder(_locked_item) is None
      and venster.sidebar_folder(None) is None,
      "sidebar: an open drive is a drop target (its folder); a closed one is not")
venster.schijf = _old_schijf
# The path at the top: 'Thuis › bugos-move-… › Dest › Sub': drop on 'Dest'.
(_w / "Dest" / "Sub").mkdir()
venster.ga_naar(_w / "Dest" / "Sub")
_settle(40)
_crumb = next((w for w in venster.pad_vak.findChildren(_QPBmv) if w.property("pad") == str(_w / "Dest")
               and venster.pad_lay.indexOf(w) >= 0), None)
_m = _drag_move(_crumb, _QPmv(3, 3), _mime(_w / "b.txt")) if _crumb else None
_lit_crumb = _crumb is not None and _crumb.property("drop") == "true"
_dark_after = False
if _crumb is not None:
    _m, _d = _drag(_crumb, _QPmv(3, 3), _mime(_w / "b.txt"))
    _dark_after = _crumb.property("drop") != "true"
_wait_job()
klopt(_crumb is not None and _lit_crumb and _dark_after and not (_w / "b.txt").exists()
      and (_w / "Dest" / "b (2).txt").read_text() == "b",
      "path: a file dropped on a piece of the path ('Dest') moves into that folder; the piece lights up while dragging")
klopt(bool(_clash_questions) and _clash_questions[-1][1] == _w / "Dest" / "b.txt",
      "path: the drop on 'Dest' asked about the name that was already there (b.txt)")
venster.ga_naar(_w)
_settle(40)

# 3. Name clashes: Replace, Skip, Keep both, 'the same for the next', and Merge for a folder.
for _p in list((_w / "Dest").iterdir()):
    _ac_clash.ruim_op(_p)
(_w / "x.txt").write_text("new x")
(_w / "y.txt").write_text("new y")
(_w / "Dest" / "x.txt").write_text("old x")
(_w / "Dest" / "y.txt").write_text("old y")
klopt(_ac_clash.find_clashes([_w / "x.txt", _w / "y.txt", _w / "Pinned"], _w / "Dest", True)
      == [(_w / "x.txt", _w / "Dest" / "x.txt"), (_w / "y.txt", _w / "Dest" / "y.txt")]
      and _ac_clash.find_clashes([_w / "x.txt"], _w, False) == [],
      "clash: finds the names that are taken (not something copied onto itself)")
_dlg = _mv.ClashDialog(venster, _w / "x.txt", _w / "Dest" / "x.txt", 2)
klopt(_dlg.ja.text() == "Vervangen" and _dlg.nee.text() == "Overslaan" and _dlg.both.text() == "Allebei houden"
      and not _dlg.for_all.isHidden() and _dlg.both.isDefault() and "prullenbak" in _dlg.uitleg.text(),
      "clash: the question has Replace, Skip and Keep both (Enter keeps both), 'the same for the next 2', and says "
      "the old file goes to the trash")
_dlg.both.click()
klopt(_dlg.choice == _KEEP, "clash: a button gives its choice")
_dlg = _mv.ClashDialog(venster, _w / "x.txt", _w / "Dest" / "x.txt", 0)
_dlg.reject()
klopt(_dlg.choice is None and _dlg.for_all.isHidden(), "clash: closing the question cancels; no check box for one clash")
_dlg = _mv.ClashDialog(venster, _w / "Pinned", _w / "Dest" / "x.txt", 0)
klopt(_dlg.ja.isHidden(), "clash: a folder cannot replace a file: no Replace button")
(_w / "Dest" / "Pinned").mkdir()
_dlg = _mv.ClashDialog(venster, _w / "Pinned", _w / "Dest" / "Pinned", 0)
klopt(_dlg.ja.text() == "Samenvoegen" and not _dlg.ja.isHidden(), "clash: a folder onto a folder offers Merge")
(_w / "Dest" / "Pinned").rmdir()
_answers: list = []
_old_ask = venster.ask_clash


def _answer(*choice):
    def ask(source, there, rest):
        _answers.append((source.name, rest))
        return choice
    return ask


# Cancel: nothing happens.
venster.ask_clash = _answer(None, False)
venster.send_to([_w / "x.txt"], _w / "Dest", True)
_wait_job()
klopt((_w / "x.txt").exists() and (_w / "Dest" / "x.txt").read_text() == "old x", "clash: Cancel does nothing at all")
# Skip with 'the same for the next': asked once for two clashes, nothing moved.
_answers.clear()
venster.ask_clash = _answer(_SKIP, True)
venster.send_to([_w / "x.txt", _w / "y.txt"], _w / "Dest", True)
_wait_job()
klopt(_answers == [("x.txt", 1)] and (_w / "x.txt").exists() and (_w / "y.txt").exists()
      and (_w / "Dest" / "x.txt").read_text() == "old x",
      f"clash: Skip for all: asked once, nothing moved ({_answers})")
klopt("overgeslagen" in venster.melding.tekst.text(), f"clash: says everything was skipped ({venster.melding.tekst.text()!r})")
# Replace: the old one goes to the trash (it can come back), the new one takes its place.
venster.ask_clash = _answer(_REPL, True)
venster.send_to([_w / "x.txt"], _w / "Dest", True)
_wait_job()
_in_trash = [(f, h) for f, _i, h in b.prullenbak_inhoud() if h == _w / "Dest" / "x.txt"]
klopt((_w / "Dest" / "x.txt").read_text() == "new x" and not (_w / "x.txt").exists() and _in_trash
      and _in_trash[0][0].read_text() == "old x" and not list((_w / "Dest").glob(".*bugos*")),
      "clash: Replace puts the new file in place and the old one in the trash (never just deleted)")
# Undo of that Replace: the new one goes back, the old one comes back out of the trash.
venster.ongedaan()
_wait_job()
klopt((_w / "x.txt").read_text() == "new x" and (_w / "Dest" / "x.txt").read_text() == "old x"
      and not [1 for _f, _i, h in b.prullenbak_inhoud() if h == _w / "Dest" / "x.txt"],
      "undo: after Replace, the moved file goes back and the replaced one comes back from the trash")
# Keep both: 'x (2).txt', as always.
venster.ask_clash = _answer(_KEEP, False)
venster.send_to([_w / "x.txt"], _w / "Dest", False)
_wait_job()
klopt((_w / "Dest" / "x (2).txt").read_text() == "new x" and (_w / "Dest" / "x.txt").read_text() == "old x"
      and (_w / "x.txt").exists(), "clash: Keep both copies it as 'x (2).txt'")
# Replace a file on a drive without our trash (a USB stick): the new one in place, the old one gone (the question said so).
_real_ptb = _ac_clash.naar_prullenbak


def _no_trash_here(p):
    raise OSError(_errno508.EXDEV, "cross-device", str(p))


_ac_clash.naar_prullenbak = _no_trash_here
venster.ask_clash = _answer(_REPL, False)
venster.send_to([_w / "y.txt"], _w / "Dest", False)
_wait_job()
_ac_clash.naar_prullenbak = _real_ptb
klopt((_w / "Dest" / "y.txt").read_text() == "new y" and (_w / "y.txt").exists()
      and not list((_w / "Dest").glob(".*bugos*")),
      "clash: Replace on a drive without a trash: the new one in place, nothing hidden left behind")
# B091: two files with the same name from two folders (search results), and Replace for both: the second one replaced the
# first one, which this same job had just put there. On a stick the first was gone for good. Now both are kept.
_two: dict = {}
for _where, _ptb in (("stick", _no_trash_here), ("computer", _real_ptb)):
    _to = _w / f"To {_where}"
    for _year in ("2025", "2026"):
        (_w / _year).mkdir(exist_ok=True)
        (_w / _year / "tax.pdf").write_text(_year)
        (_w / _year / "Taxes").mkdir(exist_ok=True)
        (_w / _year / "Taxes" / f"{_year}.txt").write_text(_year)
    (_to / "Taxes").mkdir(parents=True)
    (_to / "tax.pdf").write_text("old")
    _ac_clash.naar_prullenbak = _ptb
    venster.ask_clash = _answer(_REPL, True)
    venster.send_to([_w / y / n for y in ("2025", "2026") for n in ("tax.pdf", "Taxes")], _to, True)
    _wait_job()
    _two[_where] = {str(p.relative_to(_to)): p.read_text() for p in sorted(_to.rglob("*")) if p.is_file()}
_ac_clash.naar_prullenbak = _real_ptb
klopt(all(v == {"Taxes/2025.txt": "2025", "Taxes/2026.txt": "2026", "tax (2).pdf": "2026", "tax.pdf": "2025"}
          for v in _two.values()),
      f"B091: Replace never replaces what the same job has just put there: both are kept, and folders are still merged ({_two})")
# Merge a folder: what is not there goes in, a file with the same name is kept both, the source folder is gone.
(_w / "Fotos" / "Diep").mkdir(parents=True)
(_w / "Fotos" / "a.jpg").write_text("new a")
(_w / "Fotos" / "b.jpg").write_text("b")
(_w / "Fotos" / "Diep" / "d.jpg").write_text("d")
(_w / "Dest" / "Fotos" / "Diep").mkdir(parents=True)
(_w / "Dest" / "Fotos" / "a.jpg").write_text("old a")
(_w / "Dest" / "Fotos" / "c.jpg").write_text("c")
venster.ask_clash = _answer(_REPL, False)
venster.send_to([_w / "Fotos"], _w / "Dest", True)
_wait_job()
_merged = sorted(str(p.relative_to(_w / "Dest" / "Fotos")) for p in (_w / "Dest" / "Fotos").rglob("*"))
klopt(_merged == ["Diep", "Diep/d.jpg", "a (2).jpg", "a.jpg", "b.jpg", "c.jpg"] and not (_w / "Fotos").exists()
      and (_w / "Dest" / "Fotos" / "a.jpg").read_text() == "old a",
      f"clash: Merge puts everything in the folder that is there, keeps both of the same name, overwrites nothing ({_merged})")
klopt("(2)" in venster.melding.tekst.text(), f"clash: the message after a merge names the (2) file ({venster.melding.tekst.text()!r})")
# Undo of a merge: everything goes back into the old folder.
venster.ongedaan()
_wait_job()
_back = sorted(str(p.relative_to(_w / "Fotos")) for p in (_w / "Fotos").rglob("*")) if (_w / "Fotos").exists() else []
klopt(_back == ["Diep", "Diep/d.jpg", "a.jpg", "b.jpg"] and (_w / "Fotos" / "a.jpg").read_text() == "new a"
      and sorted(p.name for p in (_w / "Dest" / "Fotos").iterdir()) == ["Diep", "a.jpg", "c.jpg"],
      f"undo: a merged folder comes back as it was, the folder that was there keeps its own files ({_back})")
# B075: 'the same for the next' is only for the same question. Merge says 'Nothing is deleted'; the same answer for a file
# is Replace, and on a USB stick that deletes the old file for good.
for _p in ("Dest", "Src"):
    _ac_clash.ruim_op(_w / _p)
    (_w / _p).mkdir()
for _name in ("Album", "Trips"):
    for _p in ("Src", "Dest"):
        (_w / _p / _name).mkdir()
for _name in ("budget.ods", "notes.txt", "plan.txt"):
    (_w / "Src" / _name).write_text("new")
    (_w / "Dest" / _name).write_text("old")
(_w / "Src" / "Taxes").mkdir()
(_w / "Dest" / "Taxes").write_text("a file")
_src = [_w / "Src" / n for n in ("Album", "budget.ods", "Taxes", "notes.txt", "Trips", "plan.txt")]
_answers.clear()
venster.ask_clash = _answer(_REPL, True)
_choices = venster.ask_clashes(_src, _w / "Dest", False)
klopt(_answers == [("Album", 1), ("budget.ods", 2), ("Taxes", 0)] and _choices == dict.fromkeys(_src, _REPL),
      f"B075: clash: 'the same for the next' asks once for folders, once for files and once for a folder against a file, "
      f"and counts only those ({_answers})")
_answers.clear()


def _merge_but_skip_files(source, there, rest):
    _answers.append((source.name, rest))
    return (_REPL if source.is_dir() else _SKIP), True


venster.ask_clash = _merge_but_skip_files
venster.send_to(_src, _w / "Dest", False)
_wait_job()
klopt([(_w / "Dest" / n).read_text() for n in ("budget.ods", "notes.txt", "plan.txt")] == ["old"] * 3
      and [a[0] for a in _answers] == ["Album", "budget.ods", "Taxes"],
      f"B075: clash: Merge for all folders and Skip for all files: the files that were there stay ({_answers})")
venster.ask_clash = _answer(_SKIP, False)
_answers.clear()
venster.ask_clashes(_src, _w / "Dest", False)
klopt([a[0] for a in _answers] == [p.name for p in _src], "B075: clash: without the check box every one is asked")
venster.ask_clash = _old_ask

# 4. Undo (Ctrl+Z and the button in the message) for a move and a copy.
from PySide6.QtGui import QShortcut as _QSmv  # noqa: E402
klopt(any(k.toString() == "Ctrl+Z" for sc in venster.findChildren(_QSmv) for k in sc.keys()), "undo: Ctrl+Z is a shortcut")
(_w / "move-me.txt").write_text("m")
venster.send_to([_w / "move-me.txt"], _w / "Dest", True)
_wait_job()
klopt((_w / "Dest" / "move-me.txt").exists() and venster.melding.knop.text() == "Ongedaan maken"
      and not venster.melding.knop.isHidden(), "undo: the message after a move has an Undo button")
venster.melding.knop.click()
_wait_job()
klopt((_w / "move-me.txt").exists() and not (_w / "Dest" / "move-me.txt").exists()
      and "Ongedaan gemaakt" in venster.melding.tekst.text(), "undo: the button moves it back to where it was")
venster.send_to([_w / "move-me.txt"], _w / "Dest", False)
_wait_job()
_copy = _w / "Dest" / "move-me.txt"
venster.ongedaan()
_wait_job()
klopt((_w / "move-me.txt").exists() and not _copy.exists()
      and [1 for _f, _i, h in b.prullenbak_inhoud() if h == _copy],
      "undo: after a copy, the copy goes to the trash (the original stays)")
venster.ongedaan()
klopt("niets" in venster.melding.tekst.text(), f"undo: nothing left to undo says so ({venster.melding.tekst.text()!r})")
# Undo of a copy on a drive without a trash asks first; 'no' keeps the copy (and Undo stays possible).
venster.send_to([_w / "move-me.txt"], _w / "Dest", False)
_wait_job()
_asked: list = []
_old_ja_mv = venster.vraag_ja
venster.vraag_ja = lambda *a, **k: (_asked.append(a[0]), False)[1]
_mv.zelfde_schijf = lambda a, b_: False
venster.ongedaan()
_mv.zelfde_schijf = _real_same
venster.vraag_ja = _old_ja_mv
_wait_job()
klopt(_asked and _copy.exists() and venster.last_job is not None,
      "undo: copies on a drive without a trash are only deleted after asking ('no' keeps them)")


# B129: Undo of a copy on a drive without a trash (a USB stick) deletes only what is still the same as the original. What you
# changed or made there since is nowhere else: it was deleted for good, and nothing said so.
def _undo129(source: Path, meanwhile) -> tuple[dict, str]:
    """Copy this to such a drive, do something with the copy there, then Ctrl+Z and Delete: (what is left, the message)."""
    venster.send_to([source], _w / "Dest", False)
    _wait_job()
    there = _w / "Dest" / source.name
    meanwhile(there)
    venster.vraag_ja = lambda *a, **k: True
    _mv.zelfde_schijf = _ac_clash.zelfde_schijf = lambda a, b_: False
    try:
        venster.ongedaan()
        _wait_job()
    finally:
        _mv.zelfde_schijf = _ac_clash.zelfde_schijf = _real_same
        venster.vraag_ja = _old_ja_mv
    left = {str(p.relative_to(there.parent)): p.read_text() for p in [there, *there.rglob("*")] if p.is_file()}
    empty = [p.name for p in there.rglob("*") if p.is_dir() and not any(p.iterdir())]
    _ac_clash.ruim_op(there)
    return {**left, **dict.fromkeys(empty)}, venster.melding.tekst.text()


def _on_stick129(there: Path) -> None:
    """A stick keeps the date in steps of 2 seconds."""
    for p in (there / "plan.txt", there / "Old" / "a.txt"):
        os.utime(p, ns=(0, p.stat().st_mtime_ns // 2_000_000_000 * 2_000_000_000))


def _worked129(there: Path) -> None:
    (there / "plan.txt").write_text("version 2, an hour of work")
    (there / "minutes.txt").write_text("typed on the stick")


(_w / "Reports" / "Old").mkdir(parents=True)
(_w / "Reports" / "plan.txt").write_text("version 1")
(_w / "Reports" / "Old" / "a.txt").write_text("a")
os.utime(_w / "Reports" / "plan.txt", ns=(0, 1_700_000_001_987_654_321))
(_w / "one.txt").write_text("one")
_same129 = _undo129(_w / "Reports", _on_stick129)
klopt(_same129[0] == {} and "1 kopie weggegooid" in _same129[1], f"B129: a copy that nobody touched goes away ({_same129})")
_new129 = _undo129(_w / "Reports", _worked129)
klopt(_new129[0] == {"Reports/plan.txt": "version 2, an hour of work", "Reports/minutes.txt": "typed on the stick"}
      and "2 bestanden" in _new129[1] and "plan.txt" in _new129[1] and "minutes.txt" in _new129[1],
      f"B129: what you changed or made in the copy since stays, and is said ({_new129})")
_one129 = [_undo129(_w / "one.txt", lambda there: there.write_text("other")),
           _undo129(_w / "one.txt", lambda there: (_w / "one.txt").unlink())]
klopt([x[0] for x in _one129] == [{"one.txt": "other"}, {"one.txt": "one"}] and all("1 bestand" in x[1] for x in _one129),
      f"B129: ... and so does the copy of an original that is gone ({_one129})")
# B118: a shortcut to something that is gone (a drive that is not plugged in): Paste was offered for it, and did nothing.
_u118 = {}
for _cut in (False, True):
    _from118, _to118 = _w / "from118", _w / "to118"
    _from118.mkdir()
    _to118.mkdir()
    (_from118 / "Films").symlink_to("/run/media/you/STICK/films")
    venster.ga_naar(_from118)
    _real118, venster.gekozen = venster.gekozen, lambda: [_from118 / "Films"]
    (venster.knip if _cut else venster.kopieer)()
    venster.gekozen = _real118
    venster.ga_naar(_to118)
    venster.melding.toon("-")
    _offered = venster.klembord_heeft_bestanden()
    venster.plak()
    _wait_job()
    _u118["cut" if _cut else "copy"] = (_offered, os.path.islink(_to118 / "Films") and os.readlink(_to118 / "Films"),
                                        os.path.lexists(_from118 / "Films"), venster.melding.tekst.text())
    venster.ga_naar(_w)
    _sh.rmtree(_from118)
    _sh.rmtree(_to118)
klopt(all(x[:2] == (True, "/run/media/you/STICK/films") for x in _u118.values()) and _u118["copy"][2] and not _u118["cut"][2],
      f"B118: Paste is offered for a shortcut to something that is gone, and pastes it ({_u118})")
_sh.rmtree(_w / "Reports")
# A delete after the move: Ctrl+Z is about the delete (the last thing you did).
venster.ga_naar(_w)
_settle(40)
venster.selecteer(_w / "move-me.txt")
_settle(10)
venster.weggooien()
klopt(venster.last_job is None and venster.laatst_weg, "undo: after a delete, Undo is about the delete")
venster.ongedaan()
klopt((_w / "move-me.txt").exists(), "undo: ... and puts the deleted file back")
# B092: Ctrl+Z is about the last thing you did, also after Rename, New folder and New text file (like Windows). It took back
# something from before: a file you had deleted came back, and the new name stayed.


def _last(do, on: Path, answer: str, meanwhile=None) -> tuple[list[str], str]:
    """Delete junk.txt, then do this with 'on' (answer: the name you type), then Ctrl+Z: (what is there now, the message)."""
    (_w / "junk.txt").write_text("junk")
    venster.vraag_tekst = lambda *a, **k: answer
    venster.gekozen = lambda: [_w / "junk.txt"]
    venster.weggooien()
    venster.gekozen = lambda: [on]
    do()
    if meanwhile:
        meanwhile()
    venster.ongedaan()
    _wait_job()
    return sorted(p.name for p in _w.iterdir() if p.name not in _there92), venster.melding.tekst.text()


_there92 = {p.name for p in _w.iterdir()}
_old_ask = venster.vraag_tekst
(_w / "leter.txt").write_text("letter")
_after = {"rename": _last(venster.hernoem, _w / "leter.txt", "letter.txt")}
(_w / "leter.txt").unlink(missing_ok=True)
(_w / "letter.txt").unlink(missing_ok=True)
klopt(_after["rename"][0] == ["leter.txt"] and "'leter.txt'" in _after["rename"][1],
      f"B092: Ctrl+Z after Rename gives the old name back, not the file you deleted before ({_after['rename']})")
_after = {"folder": _last(venster.nieuwe_map, _w, "Fresh"), "file": _last(venster.nieuw_tekstbestand, _w, "Note")}
klopt(all(left == [] and "Ongedaan gemaakt" in said for left, said in _after.values()),
      f"B092: ... after New folder and New text file: that one goes away again ({_after})")
_after = {"folder": _last(venster.nieuwe_map, _w, "Fresh", lambda: (_w / "Fresh" / "photo.jpg").write_text("photo")),
          "file": _last(venster.nieuw_tekstbestand, _w, "Note", lambda: (_w / "Note.txt").write_text("a note"))}
klopt((_w / "Fresh" / "photo.jpg").exists() and (_w / "Note.txt").read_text() == "a note"
      and all("niet leeg" in said for _left, said in _after.values()),
      f"B092: ... unless you put something in it already ({_after})")
_sh.rmtree(_w / "Fresh")
(_w / "Note.txt").unlink()
# A USB stick sees Photo.JPG and Photo.jpg as one file (here: two names of the same file).
(_w / "Photo.jpg").write_text("photo")
os.link(_w / "Photo.jpg", _w / "Photo.JPG")
venster.last_job, venster.laatst_weg = _ac_clash.JobRecord(True, [(_w / "Photo.JPG", _w / "Photo.jpg")]), []
venster.ongedaan()
_wait_job()
klopt(not [p for p in _w.iterdir() if "(2)" in p.name], "B092: other capitals on a USB stick: the old name back, not 'Photo (2).JPG'")
for _n in ("Photo.jpg", "Photo.JPG", "Photo (2).JPG"):
    (_w / _n).unlink(missing_ok=True)
venster.last_job = _ac_clash.JobRecord(False, [(_w / "move-me.txt", _w / "Dest" / "gone.txt")])
venster.ongedaan()
_wait_job()
klopt("is er niet meer" in venster.melding.tekst.text() and "eruit gehaald" not in venster.melding.tekst.text(),
      f"B092: a copy that is gone by now: not 'was it unplugged?' ({venster.melding.tekst.text()!r})")
venster.vraag_tekst = _old_ask
del venster.gekozen
# B076: undo of a move from another drive, and a file there is saved again while it is moved back: it stays, and is named.
_far = _w / "Dest" / "far"
_far.mkdir()
(_far / "report.odt").write_text("version 1")
venster.last_job = _ac_clash.JobRecord(True, [(_w / "far", _far)], [])
_real_hv, _real_flush = _ac_clash.hernoem_veilig, _ac_clash.schrijf_weg


def _other_drive(a, c):
    if a == _far:
        raise OSError(18, "Invalid cross-device link")
    return _real_hv(a, c)


_ac_clash.hernoem_veilig = _other_drive
_ac_clash.schrijf_weg = lambda p: ((_far / "report.odt").write_text("version 2, longer"), _real_flush(p))[1]
venster.ongedaan()
_wait_job()
_ac_clash.hernoem_veilig, _ac_clash.schrijf_weg = _real_hv, _real_flush
klopt((_far / "report.odt").read_text() == "version 2, longer" and (_w / "far" / "report.odt").read_text() == "version 1"
      and "far/report.odt" in venster.melding.tekst.text(),
      f"B076: undo of a move says what stayed because it changed ({venster.melding.tekst.text()!r})")
_sh.rmtree(_far)
_sh.rmtree(_w / "far")
# B119: Delete on the folder where a cloud drive is open: no 'Really delete?' about something that cannot go, only why.
import bugos_files_bewerken as _bew119  # noqa: E402

(_w / "OneDrive").mkdir()
(_w / "OneDrive" / "wedding.jpg").write_text("photo")
venster.ga_naar(_w)
_settle(40)
venster.selecteer(_w / "OneDrive")
_settle(10)
_open_drive(_w / "OneDrive")
os.environ["BUGOS_PROC"] = str(_proc_dir)
_asked.clear()
venster.vraag_ja = lambda *a, **k: (_asked.append(a[0]), True)[1]
_real_same119, _bew119.zelfde_schijf = _bew119.zelfde_schijf, lambda a, b_: False
venster.weggooien()
_wait_job()
venster.vraag_ja, _bew119.zelfde_schijf = _old_ja_mv, _real_same119
del os.environ["BUGOS_PROC"]
klopt(not _asked and (_w / "OneDrive" / "wedding.jpg").exists() and "een schijf open" in venster.melding.tekst.text(),
      f"B119: Delete on an open cloud drive's own folder: nothing deleted, no question, the reason ({_asked}, "
      f"{venster.melding.tekst.text()!r})")
_sh.rmtree(_w / "OneDrive")
# B119: what Empty trash says about the rest, for one thing and for more.
venster.vraag_ja = lambda *a, **k: True
_real_empty119, _said119 = _bew119.prullenbak_legen, []
for _n119 in (1, 2):
    _bew119.prullenbak_legen = lambda: _n119
    venster.leegmaken()
    _said119.append(venster.melding.tekst.text())
venster.vraag_ja, _bew119.prullenbak_legen = _old_ja_mv, _real_empty119
klopt(_said119 == ["1 item kon niet weg. Het staat nog in de prullenbak.", "2 items konden niet weg. Ze staan nog in de prullenbak."],
      f"B119: Empty trash says how much is still in the trash ({_said119})")

# 5. Right-click > Move to / Copy to: recent and common places, and 'Choose a folder…' (the BugOS folder chooser).
_settle(40)
venster.selecteer(_w / "move-me.txt")
_settle(10)
_menu = venster.maak_menu(venster.lijst.visualRect(venster.lijst.currentIndex()).center())
_subs = {a.text(): a.menu() for a in _menu.actions() if a.menu() is not None}
_move_menu = _subs.get("Verplaatsen naar")
_move_items = [a.text() for a in _move_menu.actions() if a.text()] if _move_menu else []
klopt(_move_menu is not None and "Kopiëren naar" in _subs and "Thuis" in _move_items
      and _move_items[-1] == "Kies een map…" and _move_items[0] == "Dest",
      f"move to: a submenu with the recent folder first, Home, and 'Choose a folder…' ({_move_items})")
klopt(_mv.recent_folders()[0] == _w / "Dest", "move to: the folder you sent something to is remembered")
(_w / "Elders").mkdir()
_old_choose = venster.choose_target
venster.choose_target = lambda move: _w / "Elders"
next(a for a in _move_menu.actions() if a.text() == "Kies een map…").trigger()
_wait_job()
venster.choose_target = _old_choose
klopt((_w / "Elders" / "move-me.txt").exists() and not (_w / "move-me.txt").exists(),
      "move to: 'Choose a folder…' moves it to the chosen folder")
_settle(40)
venster.selecteer(_w / "Dest")
_settle(10)
_menu = venster.maak_menu(venster.lijst.visualRect(venster.lijst.currentIndex()).center())
_subs = {a.text(): a.menu() for a in _menu.actions() if a.menu() is not None}
_dest_action = next((a for a in _subs["Verplaatsen naar"].actions() if a.toolTip() == str(_w / "Dest")), None)
klopt(_dest_action is not None and not _dest_action.isEnabled(), "move to: a folder into itself is not offered")
venster.send_to([_w / "Dest"], _w / "Dest" / "Sub", True)
klopt((_w / "Dest").exists() and "zichzelf" in venster.melding.tekst.text(), "move to: a folder into itself is refused")

# 6. Progress: bytes done of all bytes, and the time left; a move on the same drive is an instant rename.
klopt(_mv.progress_text(True, 2, 120, 1_200_000_000, 4_800_000_000, 10)
      == "Bezig met verplaatsen: 3 van 120 · 1,2 GB van 4,8 GB · nog ongeveer 30 seconden",
      f"progress: '{_mv.progress_text(True, 2, 120, 1_200_000_000, 4_800_000_000, 10)}'")
_base_mv.TAAL = "en"
_en = _mv.progress_text(True, 2, 120, 1_200_000_000, 4_800_000_000, 40)
_en_early = _mv.progress_text(False, 0, 3, 1_000_000, 4_800_000_000, 1)
_en_rename = _mv.progress_text(True, 0, 3)
_base_mv.TAAL = "nl"
klopt(_en == "Moving 3 of 120 · 1.2 GB of 4.8 GB · about 2 minutes left" and _en_early == "Copying 1 of 3 · 1.0 MB of 4.8 GB"
      and _en_rename == "Moving 1 of 3…",
      f"progress (English): with the time left after a few seconds, without bytes for a rename ({_en!r}, {_en_early!r})")
klopt(_mv.time_left(12) == "nog ongeveer 10 seconden" and _mv.time_left(130) == "nog ongeveer 2 minuten"
      and _mv.time_left(7200) == "nog ongeveer 2 uur", "progress: the time left in plain words")
(_w / "big.bin").write_bytes(b"z" * (3 * 1024 * 1024 + 5))
(_w / "Copies").mkdir()
_k = b.Klus([_w / "big.bin"], _w / "Copies", False)
_k.run()   # here, without a thread
klopt(_k.bytes_total == 3 * 1024 * 1024 + 5 and _k.bytes_done == _k.bytes_total,
      f"progress: a copy counts its bytes ({_k.bytes_done} of {_k.bytes_total})")
_ino = (_w / "big.bin").stat().st_ino
_k = b.Klus([_w / "big.bin"], _w / "Elders", True)
_k.run()
klopt(_k.bytes_total == 0 and (_w / "Elders" / "big.bin").stat().st_ino == _ino,
      "progress: a move on the same drive is a rename (instant, nothing to count)")
# The message during a job shows the bytes (the job is not started here: its numbers are set by hand).
_real_start = b.Klus.start
b.Klus.start = lambda self: None
venster.send_to([_w / "Copies" / "big.bin"], _w / "Dest", False)
b.Klus.start = _real_start
_k = venster.klus
_k.step, _k.bytes_done, _k.bytes_total, _k.started = (0, 1), 1_000_000, 4_000_000, _time_mv.monotonic() - 10
_k.bytes_progress.emit(1_000_000, 4_000_000)
_settle(5)
klopt("1,0 MB van 4,0 MB" in venster.melding.tekst.text() and "nog ongeveer 30 seconden" in venster.melding.tekst.text()
      and venster.melding.knop.text() == "Stoppen",
      f"progress: the message shows the bytes and the time left, with Stop ({venster.melding.tekst.text()!r})")
venster.klus = None
venster.melding.hide()
venster.hide()
_sh.rmtree(_w, ignore_errors=True)

# ---------------------------------------------------------------------------------------------------------------
# System drive, like C: in Windows (Beta, bugos_files_drive): Users, Programs and System, a view in Files only.
from PySide6.QtTest import QTest as _QTdrv  # noqa: E402
import bugos_files_navigeren as _nav_drv  # noqa: E402
from PySide6.QtWidgets import QLabel as _QLdrv, QPushButton as _QPBdrv  # noqa: E402

venster.resize(1400, 800)   # room for the whole path (a narrower window shortens it with '…', U272)
venster.show()
_drv_item = next(venster.zijbalk.item(i) for i in range(venster.zijbalk.count())
                 if venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) == "systeem")
venster.zijbalk_klik(_drv_item)
_settle(40)


def _drive_rows() -> list[tuple[str, str]]:
    m = venster.lijst.model()
    return [(m.index(i, 0).data(), m.index(i, 0).data(b.PAD_ROL)) for i in range(m.rowCount())]


def _crumbs() -> list[str]:
    uit = []
    for i in range(venster.pad_lay.count()):
        w = venster.pad_lay.itemAt(i).widget()
        if isinstance(w, _QPBdrv):
            uit.append(w.accessibleName())
    return uit


def _free_in_sidebar() -> str:
    """The words at the right of System drive in the sidebar."""
    items = (venster.zijbalk.item(i) for i in range(venster.zijbalk.count()))
    return next((it.data(EXTRA_ROL) or "" for it in items if it.data(Qt.ItemDataRole.UserRole) == "systeem"), "")


def _beta_visible() -> bool:
    ws = [venster.pad_lay.itemAt(i).widget() for i in range(venster.pad_lay.count())]
    return any(isinstance(w, _QLdrv) and w.objectName() == "beta" and w.isVisible() for w in ws)


klopt(venster.in_drive and venster.lijst.model() is venster.drive_model
      and _drive_rows() == [("Gebruikers", str(_DRV_USERS)), ("Programma's", "::programs"), ("Systeem", "/")],
      f"System drive: Users, Programs and System, each the real folder (Programs: its own level) ({_drive_rows()})")
klopt(venster.stapel.currentWidget() is venster.lijst and venster.weergave() is venster.lijst
      and venster.status.text().startswith("3 ") and _free_in_sidebar().endswith("vrij")
      and venster.zoek.isHidden() and not venster.weergave_keuze.isVisible(),
      f"System drive: three tiles, the free space in the sidebar, no search or view buttons ({venster.status.text()!r}, "
      f"{_free_in_sidebar()!r})")
klopt(_crumbs() == ["Systeemschijf"] and venster.plek_naam() == "Systeemschijf"
      and venster.windowTitle() == "Systeemschijf" and _beta_visible(),
      f"System drive: the path and the window title say System drive, with Beta after the path ({_crumbs()})")
klopt(all(venster.drive_model.item(i).data(Qt.ItemDataRole.AccessibleTextRole) == venster.drive_model.item(i).text()
          for i in range(venster.drive_model.rowCount())),
      "System drive: a screen reader hears each folder's name")
# Nothing that changes the drive's own folders: Delete, Rename, Copy, Cut and Paste do nothing here.
_drv_vraag: list = []
_drv_echt_vraag = venster.vraag_tekst
venster.vraag_tekst = lambda *a, **k: _drv_vraag.append(a)
venster.lijst.setCurrentIndex(venster.drive_model.index(0, 0))
_settle(5)
QApplication.clipboard().clear()
venster.weggooien()
venster.hernoem()
venster.kopieer()
venster.nieuwe_map()
_settle(5)
klopt(_DRV_USERS.is_dir() and not _drv_vraag and not (QApplication.clipboard().mimeData() and QApplication.clipboard().mimeData().hasUrls())
      and not _cmd["paste"].isEnabled(),
      "System drive: Delete, Rename, Copy and New folder do nothing to Users (a view of the drive)")
venster.vraag_tekst = _drv_echt_vraag
_m_drv = venster.maak_menu(venster.lijst.visualRect(venster.drive_model.index(0, 0)).center())
_m_drv_leeg = venster.maak_menu(None)
klopt("Openen" in _teksten(_m_drv) and "Pad kopiëren" in _teksten(_m_drv) and "Weggooien" not in _teksten(_m_drv)
      and "Naam wijzigen" not in _teksten(_m_drv) and _teksten(_m_drv_leeg) == ["Vernieuwen"],
      f"System drive: right-click has Open and Copy as path, no Delete or Rename; the empty area only Refresh "
      f"({_teksten(_m_drv)}, {_teksten(_m_drv_leeg)})")
# Dropping on the level itself does nothing; the crumb 'System drive' is no drop target.
_drv_file = thuis / "drv-drop.txt"
_drv_file.write_text("x")
_mv_drv, _dr_drv = _drag(venster.lijst.viewport(), _QPmv(5, venster.lijst.viewport().height() - 5), _mime(_drv_file))
_settle(10)
klopt(not _mv_drv.isAccepted() and not _dr_drv.isAccepted() and _drv_file.exists() and venster.klus is None
      and not any(venster.pad_lay.itemAt(i).widget().acceptDrops() for i in range(venster.pad_lay.count())
                  if isinstance(venster.pad_lay.itemAt(i).widget(), _QPBdrv)),
      f"System drive: dropping on the level itself does nothing, and its crumb is no drop target "
      f"({_mv_drv.isAccepted()}, {_dr_drv.isAccepted()}, {venster.klus})")
# Enter on System opens the real root, with every Linux folder.
venster.lijst.setCurrentIndex(venster.drive_model.index(2, 0))
venster.lijst.setFocus()
_QTdrv.keyClick(venster.lijst, Qt.Key.Key_Return)
_shown, _end_root = set(), time.monotonic() + 10
while not {"usr", "etc"} <= _shown and time.monotonic() < _end_root:
    _settle(20)
    time.sleep(0.01)
    _ri = venster.weergave().rootIndex()
    _shown = {Path(venster.sorteer.index(_i, 0, _ri).data(b.PAD_ROL)).name for _i in range(venster.sorteer.rowCount(_ri))}
klopt(venster.huidig == Path("/") and venster.in_folder and {"usr", "etc"} <= _shown
      and _crumbs() == ["Systeemschijf", "Systeem"] and venster.windowTitle() == "Systeem" and not _beta_visible(),
      f"System drive: Enter on System opens the real root ({sorted(_shown)[:6]}, {_crumbs()}, {venster.windowTitle()!r})")
klopt([(n, str(p)) for n, p in _nav_drv.kruimel_delen(Path("/usr/share"), None, drive=True)]
      == [("Systeemschijf", "::systeemschijf"), ("Systeem", "/"), ("usr", "/usr"), ("share", "/usr/share")]
      and [n for n, _p in _nav_drv.kruimel_delen(_DRV_USERS / "bugie", None, drive=True)]
      == ["Systeemschijf", "Gebruikers", "bugie"]
      and [n for n, _p in _nav_drv.kruimel_delen(_DRV_PROGRAMS / "org.example.App", None, drive=True)]
      == ["Systeemschijf", "Programma's", "Winkel-apps", "org.example.App"]
      and [n for n, _p in _nav_drv.kruimel_delen(Path("/usr/share"), None)] == ["Computer", "usr", "share"],
      "System drive: the path reads System drive / System / usr / share, Users and Programs by their own name; "
      "the file chooser keeps Computer")
# Typing a real path still works, and shows that path.
venster.start_path_edit()
venster.pad_invoer.setText("/usr/share")
venster.finish_path_edit()
_settle(40)
klopt(venster.huidig == Path("/usr/share") and _crumbs() == ["Systeemschijf", "Systeem", "usr", "share"],
      f"System drive: typing /usr/share opens it, the path reads System drive / System / usr / share ({_crumbs()})")
# Up: /usr/share -> /usr -> System (/) -> System drive, which is the top. Back and Forward cross the level too.
venster.omhoog()
_up1 = venster.huidig
venster.omhoog()
_up2 = venster.huidig, venster.in_drive
venster.omhoog()
_up3 = venster.in_drive
venster.omhoog()
klopt(_up1 == Path("/usr") and _up2 == (Path("/"), False) and _up3 and venster.in_drive
      and venster.plek_naam() == "Systeemschijf",
      f"System drive: Up goes /usr/share > usr > System > System drive, and stops there ({_up1}, {_up2}, {_up3})")
venster.terug()
_bk = venster.huidig, venster.in_drive
venster.vooruit()
klopt(_bk == (Path("/"), False) and venster.in_drive, f"System drive: Back and Forward cross the level ({_bk})")
# Typing a path on the level itself: the field starts empty; a relative path counts from the root.
venster.start_path_edit()
_typed = venster.pad_invoer.text()
venster.pad_invoer.setText("usr")
venster.finish_path_edit()
_settle(20)
klopt(_typed == "" and venster.huidig == Path("/usr"),
      f"System drive: the address field starts empty there, 'usr' opens /usr ({_typed!r}, {venster.huidig})")
# Users and Programs: Up from their top goes back to System drive.
venster.ga_naar(_DRV_USERS / "bugie")
_settle(20)
_users_crumbs = _crumbs()
venster.omhoog()
_users_up = venster.huidig
venster.omhoog()
klopt(_users_crumbs == ["Systeemschijf", "Gebruikers", "bugie"] and _users_up == _DRV_USERS and venster.in_drive,
      f"System drive: Users / bugie, Up to Users, Up to System drive ({_users_crumbs}, {_users_up})")
# A folder of this level that is not there is left out (and noted in the journal, not on screen).
_drv.PROGRAMS_DIR = TMP / "geen-flatpak"
venster.ververs()
_settle(10)
klopt([n for n, _p in _drive_rows()] == ["Gebruikers", "Systeem"] and venster.melding.isHidden(),
      f"System drive: without Flatpak apps for everyone, no Programs folder and no message ({_drive_rows()})")
_drv.PROGRAMS_DIR = _DRV_PROGRAMS
# Elsewhere nothing changed: Home still reads Home, and the trash still has no path.
venster.ga_naar(docs)
_settle(20)
klopt(_crumbs()[0] == "Thuis" and not _beta_visible() and not venster.in_drive,
      f"System drive: Home and its folders keep their own path ({_crumbs()})")
# A narrow window shortens the path with '…'; when that stands for the root, a screen reader hears '/'.
venster.resize(940, 560)
venster.ga_naar(Path("/usr/share/doc"))
_settle(40)
_narrow = _crumbs()
klopt(_narrow[0] == "Systeemschijf" and _narrow[-1] == "doc" and "" not in _narrow,
      f"System drive: a shortened path still has a name for each piece ({_narrow})")

# B626: 'backup.tar.gz' has one ending, as in the Save window (B303): the number goes before all of it. A copy was 'backup.tar (2).gz'.
import bugos_files_acties as _ac626  # noqa: E402
import bugos_kiezer_onderdelen as _ko626  # noqa: E402
import bugos_overstap_bestanden as _ob626  # noqa: E402
import bugos_uitpakken as _up626  # noqa: E402
from bugos_base import readable_names as _readable626  # noqa: E402


def _folder626(name: str, *files: str) -> Path:
    folder = TMP / "Two dots" / name
    folder.mkdir(parents=True)
    for file in files:
        (folder / file).write_text(f"{name} {file}")
    return folder


_new626, _old626, _put626, _select626 = _folder626("new", "backup.tar.gz"), _folder626("old", "backup.tar.gz"), [], []
_free626 = {"copy": _ac626.kopieer_een(_new626 / "backup.tar.gz", _new626, False).name,
            "keep both": _ac626.kopieer_een(_new626 / "backup.tar.gz", _old626, True).name}
_ob626.keep_both(_folder626("stick", "backup.tar.gz"), _folder626("home", "backup.tar.gz"), lambda _kind, path: _put626.append(path.name))
_free626["transfer"] = _put626
_trash626 = [_ac626.naar_prullenbak(_folder626(name, "backup626.tar.gz") / "backup626.tar.gz") for name in ("one", "two")]
_free626["trash"] = [file.name for file, _info in _trash626]
(TMP / "Two dots" / "one" / "backup626.tar.gz").write_text("newer")
_free626["undo"] = _ac626.terugzetten(*_trash626[0]).name
_ac626.terugzetten(*_trash626[1])
_free626["save several"] = _ko626.vrije_naam_bij(TMP / "backup.tar.gz", {TMP / "backup.tar.gz"}).name
_free626["compress"] = _up626.pack_name([_folder626("pack", "project.tar.gz") / "project"], "tar.gz").name
_free626["repair names"] = _readable626([os.fsdecode(b"caf\xe9.tar.gz"), "café.tar.gz"])[os.fsdecode(b"caf\xe9.tar.gz")]
_ac626.give_new_name(_new626 / "backup (2).tar.gz", lambda _title, _ask, name, ok, kies_tot: _select626.append(name[:kies_tot]))
_free626["rename selects"] = _select626
klopt(_free626 == {"copy": "backup (2).tar.gz", "keep both": "backup (2).tar.gz", "transfer": ["backup (2).tar.gz"],
                   "trash": ["backup626.tar.gz", "backup626 (2).tar.gz"], "undo": "backup626 (2).tar.gz",
                   "save several": "backup (2).tar.gz", "compress": "project (2).tar.gz", "repair names": "café (2).tar.gz",
                   "rename selects": ["backup (2)"]},
      f"B626: the number goes before the whole ending, .tar.gz too ({_free626})")
_others626 = _folder626("others", "photo.JPG", ".bashrc", "A.TAR.XZ", "a.b.tar", "Report")
(_others626 / "old.tar.gz").mkdir()
_got626 = [_ac626.vrije_naam(_others626 / name).name for name in ("photo.JPG", ".bashrc", "A.TAR.XZ", "a.b.tar", "Report", "old.tar.gz")]
klopt(_got626 == ["photo (2).JPG", ".bashrc (2)", "A (2).TAR.XZ", "a.b (2).tar", "Report (2)", "old.tar.gz (2)"],
      f"B626: other names, hidden ones and folders as always ({_got626})")

# B606: files and folders are "items", in Dutch too, as in Windows.
import ast as _ast606  # noqa: E402
import re as _re606  # noqa: E402

_things606 = [f"{p.name}:{n.lineno}" for p in sorted((ROOT / "system_files/usr/lib/bugos/python").glob("bugos_files*.py"))
              for n in _ast606.walk(_ast606.parse(p.read_text(encoding="utf-8")))
              if isinstance(n, _ast606.Call) and getattr(n.func, "id", "") == "t" and _re606.search(r"\bding(en)?\b", _ast606.unparse(n.args[0]))]
klopt(not _things606, f"B606: Files calls files and folders 'items' ({_things606})")


def _told606(n: int) -> list[str]:
    """What the window says after a job with this many items: the clipboard, copy, move, stopped, delete, undo."""
    job = _types.SimpleNamespace(gestopt=False, achter=[], delete_for_good=False, verplaats=True, back=[], hernoemd=0,
                                 record=_types.SimpleNamespace(placed=[]))
    halt = _types.SimpleNamespace(gestopt=True, hernoemd=0, verplaats=True)
    gone = [(_w / f"gone-{i}", _w / f"gone-{i}.trashinfo") for i in range(n)]
    said = []
    for do in (lambda: venster._naar_klembord(False), lambda: venster._naar_klembord(True), lambda: venster._klus_klaar(n, "", False, klus=job),
               lambda: venster._klus_klaar(n, "", True, klus=job), lambda: venster._klus_klaar(n, "", True, klus=halt),
               lambda: venster._weg_klaar(n, ""), lambda: venster._undo_done(n, "", halt), lambda: venster._undo_done(n, "", job),
               lambda: (setattr(venster, "laatst_weg", gone), venster.ongedaan())):
        do()
        said.append(venster.melding.tekst.text())
    return said


_old_chosen606 = venster.gekozen
_said606 = []
for _n606 in (1, 2):
    venster.gekozen = lambda n=_n606: [_w / f"file-{i}.txt" for i in range(n)]
    _said606.append(_told606(_n606))
venster.gekozen = _old_chosen606
QApplication.clipboard().clear()
klopt(_said606 == [
    ["1 item gekopieerd. Ga naar een map en kies Plakken.", "1 item geknipt. Ga naar een map en kies Plakken.",
     "Klaar: 1 item gekopieerd.", "Klaar: 1 item verplaatst.", "Gestopt. 1 item verplaatst; wat half was, is weggehaald.",
     "1 item weggegooid.", "Gestopt. 1 item teruggezet.", "Ongedaan gemaakt: 1 item staat weer op de oude plek.",
     "1 item kon niet terug. Kijk in de prullenbak."],
    ["2 items gekopieerd. Ga naar een map en kies Plakken.", "2 items geknipt. Ga naar een map en kies Plakken.",
     "Klaar: 2 items gekopieerd.", "Klaar: 2 items verplaatst.", "Gestopt. 2 items verplaatst; wat half was, is weggehaald.",
     "2 items weggegooid.", "Gestopt. 2 items teruggezet.", "Ongedaan gemaakt: 2 items staan weer op de oude plek.",
     "2 items konden niet terug. Kijk in de prullenbak."]], f"B606: the words for one and for more ({_said606})")

# B479: a name that is not UTF-8, from an old Linux computer or an old zip. Qt leaves such a file out of every list without a word, so a
# folder full of photos said "This folder is empty". Now Files says that they are there, and can give them a name that can be read.
import bugos_files_names as _names479  # noqa: E402
from bugos_base import is_damaged, readable_names, visible_name as _visible479  # noqa: E402


def _bytes479(*names: bytes) -> list[str]:
    return [os.fsdecode(n) for n in names]


_read479 = {}
for _why479, _old479, _want479 in (
        ("an old Linux computer or Windows", (b"caf\xe9.txt", b"\xc9t\xe9 \x96 l\x92\xeele.jpg", b"ok.txt"), ("café.txt", "Été – l’île.jpg")),
        ("an old zip", (b"Zo\x89.txt", b"Stra\xe1e.txt", b"K\x94ln \x9aber.jpg", b"\x90T\x90"), ("Zoë.txt", "Straße.txt", "Köln Über.jpg", "ÉTÉ")),
        ("both in one folder", (b"caf\xe9.txt", b"p\xe8re.txt", b"m\x8are.txt"), ("café.txt", "père.txt", "mère.txt")),
        ("only one letter is wrong", ("Zoë ".encode() + b"caf\xe9.txt",), ("Zoë café.txt",)),
        ("the name is taken", ("café.txt".encode(), b"caf\xe9.txt", b"p\xe8re", b"p\x8are"), ("café (2).txt", "père", "père (2)")),
        ("nothing wrong", ("café.txt".encode(), b"ok"), ())):
    _got479 = readable_names(_bytes479(*_old479))
    if sorted(_got479.values()) != sorted(_want479) or set(_got479) != {n for n in _bytes479(*_old479) if is_damaged(n)}:
        _read479[_why479] = {ascii(k): v for k, v in _got479.items()}
_long479 = readable_names(_bytes479(b"\xe9" * 251 + b".jpg", b"\xe9" * 250 + b"x.jpg"))
klopt(not _read479 and len(set(_long479.values())) == 2 and all(len(os.fsencode(n)) <= 255 and n.endswith(".jpg") for n in _long479.values()),
      f"B479: a damaged name gets the letters that it had, a name of its own, and never one that is too long ({_read479}, {[n[-12:] for n in _long479.values()]})")
klopt(_visible479(_bytes479(b"caf\xe9.txt")[0]) == "caf\ufffd.txt", "B479: on screen, such a letter is a mark and not nothing")

_old_photos = thuis / "Old photos"
_deep479 = _bytes479(b"Vakantie \xe9t\xe9 1998")[0]


def _fill479() -> dict[str, str]:
    """A folder with two damaged names (a photo and a folder that has more of them) and nothing else."""
    import shutil
    shutil.rmtree(_old_photos, ignore_errors=True)
    (_old_photos / _deep479 / "sub").mkdir(parents=True)
    for name in _bytes479(b"caf\xe9.jpg", os.fsencode(_deep479) + b"/plage \xe9t\xe9.jpg", os.fsencode(_deep479) + b"/sub/\xeele.jpg",
                          os.fsencode(_deep479) + b"/fine.jpg"):
        (_old_photos / name).write_text(ascii(name))
    return _all479()


def _all479() -> dict[str, str]:
    """Everything in it: the name on the drive and what is in the file."""
    return {ascii(str(p.relative_to(_old_photos))): p.read_text() if p.is_file() else "" for p in sorted(_old_photos.rglob("*"))}


def _count479() -> int:
    return venster.damaged.count(venster.names_place()[0])


def _until479(ready, ms: int = 5000) -> bool:
    for _ in range(ms // 10):
        if ready():
            return True
        _settle(2)
        time.sleep(0.01)
    return ready()


def _says479() -> dict:
    """What the window says about the folder: on the page of an empty folder, in the line above the list, and at the bottom."""
    empty = venster.stapel.currentWidget() is venster.leeg
    line = venster.damaged_line
    return {"page": venster.leeg_kop.text() if empty else "", "repair": empty and not venster.leeg_herstel.isHidden(),
            "new folder": empty and not venster.leeg_nieuw.isHidden(), "line": "" if line.isHidden() else line.tekst.text(),
            "line repair": not line.isHidden() and not line.knop.isHidden(), "status": venster.status.text().split("  ·  ")[0]}


_two479 = "2 items hier hebben een beschadigde naam en worden niet getoond"
_all_before = _fill479()
venster.resize(1100, 700)
venster.show()
venster.ga_naar(_old_photos)
_at_once479 = _says479()
_until479(lambda: "2" in _says479()["page"])
_empty479 = _says479()
klopt(_empty479 == {"page": _two479, "repair": True, "new folder": False, "line": "", "line repair": False, "status": "2 items"}
      and "leeg" not in _at_once479["page"],
      f"B479: a folder with only damaged names never says that it is empty ({_at_once479}, {_empty479})")
(_old_photos / "ok.txt").write_text("x")
_until479(lambda: venster.stapel.currentWidget() is not venster.leeg)
_mixed479 = _says479()
(_old_photos / _bytes479(b"nog \xe9\xe9n.jpg")[0]).write_text("x")
_until479(lambda: "3" in _says479()["line"])
_three479 = _says479()
(_old_photos / _bytes479(b"nog \xe9\xe9n.jpg")[0]).unlink()
_until479(lambda: "2" in _says479()["line"])
klopt(_mixed479 == {"page": "", "repair": False, "new folder": False, "line": _two479 + ".", "line repair": True, "status": "3 items"}
      and _three479["line"].startswith("3 items") and _three479["status"] == "4 items" and _says479() == _mixed479,
      f"B479: with other files in it there is a line above them, and it follows what happens in the folder ({_mixed479}, {_three479})")
venster.zoek.setText("vakantie")
_settle(20)
_search479 = _says479()
venster.zoek.clear()
_hidden479 = _old_photos / _bytes479(b".verborgen \xe9")[0]
_hidden479.write_text("x")
_until479(lambda: "3" in _says479()["line"], 700)
_not_counted = _says479()["line"]
venster.wissel_verborgen()
_until479(lambda: "3" in _says479()["line"])
_counted479 = _says479()["line"]
venster.wissel_verborgen()
_hidden479.unlink()
_until479(lambda: "2" in _says479()["line"])
klopt(_search479["page"] == "Niks gevonden" and _search479["line"] == _two479 + "." and _search479["status"] == "0 items"
      and _not_counted == _two479 + "." and _counted479.startswith("3 items"),
      f"B479: the line stays while you search, and a hidden name counts only when hidden files are shown ({_search479}, {_counted479!r})")
# Repair names: what is damaged here gets a name that can be read, with everything in a folder that had such a name. Undo puts the old
# names back, byte for byte.
(_old_photos / "ok.txt").unlink()
(_old_photos / "café.jpg").write_text("the other one")
_before479 = _all479()
_until479(lambda: _count479() == 2)
venster.repair_names()
_wait_job()
_after479, _told479 = _all479(), (venster.melding.tekst.text(), venster.melding.knop.text())
_until479(lambda: not _says479()["line"] and venster.sorteer.rowCount(venster.lijst.rootIndex()) == 3)
_repaired479 = _says479()
_new479 = "Vakantie été 1998"
klopt(_after479 == {repr("café.jpg").replace("é", "\\xe9"): "the other one", ascii("café (2).jpg"): _all_before[ascii(_bytes479(b"caf\xe9.jpg")[0])],
                    ascii(_new479): "", ascii(f"{_new479}/fine.jpg"): _all_before[ascii(f"{_deep479}/fine.jpg")],
                    ascii(f"{_new479}/plage été.jpg"): _all_before[ascii(_bytes479(os.fsencode(_deep479) + b"/plage \xe9t\xe9.jpg")[0])],
                    ascii(f"{_new479}/sub"): "", ascii(f"{_new479}/sub/île.jpg"): _all_before[ascii(_bytes479(os.fsencode(_deep479) + b"/sub/\xeele.jpg")[0])]}
      and _told479 == ("4 namen hersteld.", "Ongedaan maken") and _repaired479["line"] == "" and _repaired479["status"] == "3 items",
      f"B479: Repair names gives every damaged name one that can be read, and never one that is taken ({_after479}, {_told479}, {_repaired479})")
venster.ongedaan()
_wait_job()
_undone479 = venster.melding.tekst.text()
_until479(lambda: "2" in _says479()["line"])
klopt(_all479() == _before479 and _undone479 == "Ongedaan gemaakt: 4 namen zijn weer zoals ze waren." and _says479()["line"] == _two479 + ".",
      f"B479: Undo gives every file its old name back, and the line returns ({_undone479!r}, {_says479()['line']!r})")
(_old_photos / "café.jpg").unlink()
_until479(lambda: _says479()["page"] == _two479)
klopt(_all479() == _all_before and _says479()["repair"], f"B479: ... and what is in the files did not change ({_says479()})")
# What cannot be repaired keeps its name, and Files says why.
_rename479 = _ac0._hernoem_veilig
_ac0._hernoem_veilig = lambda old, new: (_ for _ in ()).throw(OSError(_errno.EROFS, "Read-only file system")) if old.name == _bytes479(b"caf\xe9.jpg")[0] else _rename479(old, new)
venster.repair_names()
_wait_job()
_ac0._hernoem_veilig = _rename479
_failed479 = venster.melding.tekst.text()
_dirs479 = os.listdir   # a folder in there that you may not look in, and the open folder itself
_shut479 = []
for _closed479 in ("sub", _old_photos.name):
    _fill479()
    os.listdir = lambda d=".": (_ for _ in ()).throw(PermissionError(_errno.EACCES, "Permission denied")) if Path(d).name == _closed479 else _dirs479(d)
    _job479 = _names479.RepairNames(_old_photos)
    _job479.klaar.connect(lambda n, _e: _shut479.append((n, _names479.repaired_text(_job479))))
    _job479.run()
    os.listdir = _dirs479
klopt(_shut479 == [(3, "3 namen hersteld."), (2, "2 namen hersteld. 1 naam kon niet hersteld worden: geen toestemming.")],
      f"B479: a folder that cannot be read does not stop the repair of the others ({_shut479})")
_fill479()
(_old_photos / _bytes479(b"caf\xe9.jpg")[0]).replace(_old_photos / "keep")
import shutil as _sh479  # noqa: E402
_sh479.rmtree(_old_photos / _deep479)
(_old_photos / "keep").replace(_old_photos / _bytes479(b"caf\xe9.jpg")[0])
venster.ververs()
_until479(lambda: _says479()["page"].startswith("1 item"))
klopt(_failed479 == "3 namen hersteld. 1 naam kon niet hersteld worden: de schijf is alleen-lezen." and _says479()["page"].startswith("1 item hier heeft")
      and _bytes479(b"caf\xe9.jpg")[0] in os.listdir(_old_photos),
      f"B479: a name that cannot be repaired stays, with the reason ({_failed479!r}, {_says479()['page']!r})")
_fill479()
venster.ververs()
_until479(lambda: _says479()["page"] == _two479)
_names479.readable_names = lambda _names: 1 / 0   # and something that nobody thought of
venster.repair_names()
_wait_job()
_names479.readable_names = readable_names
_until479(lambda: _says479()["repair"])
klopt(venster.melding.tekst.text() == "1 naam kon niet hersteld worden: er ging iets mis." and _says479()["page"] == _two479 and _says479()["repair"],
      f"B479: an error in the repair itself is not kept quiet ({venster.melding.tekst.text()!r}, {_says479()})")
if os.geteuid() != 0:   # (root may write everywhere)
    os.chmod(_old_photos, 0o555)
    venster.ververs()
    _settle(20)
    klopt(_says479()["page"] == _two479 and not _says479()["repair"], f"B479: no button in a folder that you cannot change ({_says479()})")
    os.chmod(_old_photos, 0o755)
# Properties counts them, and a folder with such names goes along whole when you copy, move or delete it.
_box479, _asked479 = b.sys.modules["bugos_files_bewerken"].VraagDialoog, []


class _Box479:
    def __init__(self, _parent, title, text, *_a):
        _asked479.append((title, text))
        self.nee = venster.leeg_nieuw

    def exec(self):
        return 0


venster.ga_naar(thuis)
_until479(lambda: (venster.selecteer(_old_photos), venster.gekozen() == [_old_photos])[1])
b.sys.modules["bugos_files_bewerken"].VraagDialoog = _Box479
venster.eigenschappen()
b.sys.modules["bugos_files_bewerken"].VraagDialoog = _box479
venster.ververs_staat()
_whole479 = _ac0.kopieer_een(_old_photos, doel, False)
_same479 = {ascii(str(p.relative_to(_whole479))): p.read_text() if p.is_file() else "" for p in sorted(_whole479.rglob("*"))}
_moved479 = _ac0.kopieer_een(_whole479, docs, True)
_gone479 = _ac0.naar_prullenbak(_moved479)
_back479 = _ac0.terugzetten(*_gone479)
_same_back = {ascii(str(p.relative_to(_back479))): p.read_text() if p.is_file() else "" for p in sorted(_back479.rglob("*"))}
_ac0.delete_tree(_back479)
klopt(_asked479 and _asked479[0][1].startswith("Map met 2 items") and _same479 == _same_back == _all_before,
      f"B479: Properties counts them, and copy, move, the trash and back lose nothing ({_asked479[:1]})")
# A drive that cannot keep such a name (exFAT): the rest goes along, and the message says which one stayed and why.
_copy479, _behind479 = _ac0._kopieer_bestand, []


def _as_exfat479(source, target, *a):
    if is_damaged(target.name):
        raise OSError(_errno.EINVAL, "Invalid argument", str(target))
    return _copy479(source, target, *a)


_ac0._kopieer_bestand = _as_exfat479
_part479 = _ac0.kopieer_een(_old_photos / _bytes479(b"caf\xe9.jpg")[0], doel, False, _behind479)
_ac0._kopieer_bestand = _copy479
klopt(_part479 is None and _visible479(_ac0.achter_uitleg(_behind479, False)).startswith("1 bestand kon niet mee: 'caf\ufffd.jpg': de naam is beschadigd."),
      f"B479: a drive that cannot keep a damaged name says that ({ascii(_ac0.achter_uitleg(_behind479, False))})")
# The columns: the last column can be such a folder. A path with a damaged name in it cannot be shown: the folder above it opens, which
# has the line. (It showed the folder that was open before, while New folder and Paste went to the other one.)
(_old_photos / "ok").mkdir()
(_old_photos / "ok" / _bytes479(b"\xe9\xe9n.txt")[0]).write_text("x")
venster.zet_weergave("kolommen")
venster.ga_naar(_old_photos)
_until479(lambda: _count479() == 2 and venster.sorteer.rowCount(venster.lijst.rootIndex()) == 1)
venster.kolom_map(str(_old_photos / "ok"))
_until479(lambda: _count479() == 1)
_column479 = _says479()
venster.zet_weergave("tegels")
_until479(lambda: _count479() == 2)
venster.ga_naar(_old_photos / _deep479 / "sub")
_until479(lambda: _says479()["line"] != "")
klopt(_column479["line"].startswith("1 item hier heeft") and _column479["status"] == "1 item" and venster.huidig == _old_photos
      and _says479()["line"] == _two479 + ".",
      f"B479: in the columns the line is about the last one, and a path that cannot be shown opens the folder above it ({_column479}, {venster.huidig})")
# The trash of another program (or of an older system) can have one too: it shows, with a mark in its name, and Restore finds it.
_alone479 = _old_photos / _bytes479(b"alleen \xe9.txt")[0]
_alone479.write_text("alone")
_ac0.naar_prullenbak(_alone479)
venster.open_prullenbak()
_rows479 = [venster.bak_model.item(i).text() for i in range(venster.bak_model.rowCount())]
if "alleen \ufffd.txt" in _rows479:
    venster.lijst.setCurrentIndex(venster.bak_model.index(_rows479.index("alleen \ufffd.txt"), 0))
venster.zet_terug()
klopt(_alone479.exists() and _alone479.read_text() == "alone",
      f"B479: the trash shows a file with a damaged name and puts it back ({ascii(_rows479)}, {venster.melding.tekst.text()!r})")
# A network drive that does not answer: the window goes on, and it does not say that the folder is empty as long as it does not know.
import threading as _thr479  # noqa: E402

_fill479()
_listdir479, _answers479 = os.listdir, _thr479.Event()
os.listdir = lambda *a: (a and os.fsdecode(a[0]).startswith(str(_old_photos)) and _answers479.wait(20), _listdir479(*a))[1]
venster.ga_naar(thuis)
_began479 = time.monotonic()
venster.ga_naar(_old_photos)
_took479 = time.monotonic() - _began479
_until479(lambda: _says479()["page"] != "", 500)
_silent479 = _says479()["page"]
_answers479.set()
_until479(lambda: _says479()["page"] == _two479)
os.listdir = _listdir479
klopt(_took479 < 2 and _silent479 == "" and _says479()["page"] == _two479,
      f"B479: a drive that does not answer does not hold up the window ({_took479:.2f} s, {_silent479!r}, {_says479()['page']!r})")
# B630: Qt leaves a shortcut to something that is gone, and one that points to itself, out of every list without a word. A folder with
# only such shortcuts said "This folder is empty", and nobody could see or delete them. They are there, with a mark of their own.
import bugos_files_bewerken as _edit630  # noqa: E402
import bugos_files_venster as _win630  # noqa: E402
from bugos_files_drag import drag_pixmap as _drag630  # noqa: E402
from PySide6.QtCore import QRect  # noqa: E402

_l630 = TMP / "Shortcuts"
for _sub630 in ("only", "all/Folder", "there", "other"):
    (_l630 / _sub630).mkdir(parents=True)
(_l630 / "there" / "a.txt").write_text("a")
_all630, _links630 = _l630 / "all", {"Holiday.jpg": "../gone/Holiday.jpg", "loop": "loop", "there": "../there"}
for _name630, _to630 in {"only/Old photos": "../gone/Old photos", "all/to the pipe": "pipe", **{f"all/{k}": v for k, v in _links630.items()}}.items():
    os.symlink(_to630, _l630 / _name630)
for _name630 in ("note", "Other.jpg"):
    (_all630 / _name630).write_text("note")
os.mkfifo(_all630 / "pipe")


def _row630(name: str):
    return venster.sorteer.mapFromSource(venster.model.index(str(venster.huidig / name)))


def _rows630(column: int = 0) -> dict[str, str]:
    """What the list says in this column, for everything that the window shows."""
    root = venster.lijst.rootIndex()
    rows = [venster.sorteer.index(r, 0, root) for r in range(venster.sorteer.rowCount(root))]
    return {i.data(): i.siblingAtColumn(column).data() for i in rows}


def _choose630(*names: str) -> list[str]:
    view = venster.weergave()
    view.selectionModel().clear()
    for name in names:
        if _row630(name).isValid():
            view.selectionModel().setCurrentIndex(_row630(name), view.selectionModel().SelectionFlag.Select | view.selectionModel().SelectionFlag.Rows)
    _settle(5)
    return [p.name for p in venster.gekozen()]


def _open630(folder: Path, rows: int = 1) -> None:
    venster.ga_naar(folder)
    _until479(lambda: len(_rows630()) >= rows, 1500)
    _settle(20)


venster.zet_weergave("tegels")
_open630(_l630 / "only")
_start630 = b.start_pad([str(_l630 / "only" / "Old photos")])   # (Show in folder, or typed in the Terminal)
klopt(list(_rows630()) == ["Old photos"] and _says479()["page"] == "" and _says479()["status"] == "1 item"
      and _start630 == (_l630 / "only", _l630 / "only" / "Old photos"),
      f"B630: a folder with only a shortcut to something that is gone is not empty ({_rows630()}, {_says479()}, {_start630})")
_open630(_all630, 6)
_type630, _size630, _date630 = _rows630(2), _rows630(1), _rows630(3)
klopt(set(_type630) == {"Folder", "note", "Other.jpg", *_links630}
      and [(_type630[n], _size630[n], _date630[n]) for n in ("Holiday.jpg", "loop")] == [("Kapotte snelkoppeling", "", "")] * 2
      and _type630["there"] == "Bestandsmap",
      f"B630: the list says what they are, and the pipe of a program stays out of it ({_type630}, {_size630}, {_date630})")


def _icon630(name: str):
    """The picture of this row, without its name."""
    view, index = venster.weergave(), _row630(name)
    if not index.isValid():
        return None
    view = next((k for k in venster.kolommen.kolom_lijsten() if k.rootIndex() == index.parent()), view) if view is venster.kolommen else view
    r = view.visualRect(index)
    return view.viewport().grab(QRect(r.left(), r.top(), r.width(), 108) if view is venster.lijst else QRect(r.left(), r.top(), 34, r.height())).toImage()


def _marked630(picture) -> tuple[bool, ...]:
    """Do these two look different from a file with the same ending?"""
    pictures = [(picture(a), picture(b_)) for a, b_ in (("Holiday.jpg", "Other.jpg"), ("loop", "note"))]
    return tuple(None not in pair and pair[0] != pair[1] for pair in pictures)


_marks630 = {}
for _view630 in ("tegels", "details", "kolommen"):
    venster.zet_weergave(_view630)
    _open630(_all630, 6)
    _marks630[_view630] = (*_marked630(_icon630), _icon630("there") == _icon630("Folder"))
venster.zet_weergave("tegels")
_marks630["drag"] = _marked630(lambda name: _drag630([_row630(name)])[0].toImage() if _row630(name).isValid() else None)
_tip630 = {n: (_row630(n).data(Qt.ItemDataRole.ToolTipRole), _row630(n).data(Qt.ItemDataRole.AccessibleDescriptionRole)) for n in ("Holiday.jpg", "note", "there")}
klopt(all(all(v) for v in _marks630.values()) and _tip630 == {"Holiday.jpg": (f"Kapotte snelkoppeling naar {_l630}/gone/Holiday.jpg",) * 2,
                                                               "note": (_tip630["note"][0], "Bestand"), "there": (None, None)},
      f"B630: a mark of their own in every view, and words with it; a shortcut that works looks like what it points to ({_marks630}, {_tip630})")

# Open: one short message, and no program starts.
_real630, _started630 = (_win630.start, _win630.QDesktopServices.openUrl), []
_win630.start = lambda *cmd: (_started630.append(cmd), True)[1]
_win630.QDesktopServices.openUrl = staticmethod(lambda url: _started630.append(url.toLocalFile()))
venster.open_with_prompt = lambda pad: (_started630.append(f"Open {pad.name} with"), True)[1]
_said630 = {}
for _names630 in (("Holiday.jpg",), ("loop",), ("Holiday.jpg", "loop")):
    venster.wis_melding()
    _chosen630 = " + ".join(_choose630(*_names630))
    venster.openen()
    _said630[_chosen630] = venster.melding.tekst.text() if not venster.melding.isHidden() else ""
os.rename(_l630 / "there", _l630 / "gone for now")   # (while the folder is open)
venster.wis_melding()
_said630["there"] = (venster.openen(_row630("there")), venster.melding.tekst.text())[1]
os.rename(_l630 / "gone for now", _l630 / "there")
_win630.start, _win630.QDesktopServices.openUrl = _real630
del venster.open_with_prompt
klopt(_said630 == {"Holiday.jpg": "'Holiday.jpg' verwijst naar iets dat er niet meer is.", "loop": "'loop' verwijst naar zichzelf.",
                   "Holiday.jpg + loop": "2 snelkoppelingen verwijzen naar iets dat er niet is.",
                   "there": "'there' verwijst naar iets dat er niet meer is."} and not _started630 and venster.huidig == _all630,
      f"B630: opening one says what is wrong with it ({_said630}, {_started630}, {venster.huidig})")

# The menu has what works on the shortcut itself. Properties says where it points to, also for a shortcut that works.
venster.selecteer(_all630 / "loop")
_menu630 = _teksten(venster.maak_menu(venster.lijst.visualRect(_row630("loop")).center()))
_asked630, _box630 = {}, _edit630.VraagDialoog


class _Box630:
    def __init__(self, _parent, title, text, *_a):
        _asked630[title] = text
        self.nee = _types.SimpleNamespace(hide=lambda: None)

    def exec(self):
        return 0


_edit630.VraagDialoog = _Box630
for _name630 in _links630:
    _choose630(_name630)
    venster.eigenschappen()
_edit630.VraagDialoog = _box630
_day630 = time.strftime("%d-%m-%Y")
klopt(_menu630 == ["Openen", "Knippen", "Kopiëren", "Pad kopiëren", "Verplaatsen naar", "Kopiëren naar", "Naam wijzigen", "Weggooien", "Eigenschappen"]
      and {k: v.split(_day630)[0] for k, v in _asked630.items()} == {
          "Holiday.jpg": f"Soort: Kapotte snelkoppeling\nVerwijst naar: {_l630}/gone/Holiday.jpg\nPlek: {_all630}\nGewijzigd: ",
          "loop": f"Soort: Kapotte snelkoppeling\nVerwijst naar: {_all630}/loop\nPlek: {_all630}\nGewijzigd: ",
          "there": f"Map met 1 item\nVerwijst naar: {_l630}/there\nPlek: {_all630}\nGewijzigd: "},
      f"B630: the menu and Properties of such a shortcut ({_menu630}, {_asked630})")


def _links_in630(folder: Path) -> dict[str, str]:
    """The shortcuts in a folder with where they point to; none when that folder did not come."""
    items = sorted(os.scandir(folder), key=lambda i: i.name) if folder.exists() else ()
    return {i.name: os.readlink(i.path) for i in items if i.is_symlink()}


# Delete, Undo, Rename, Copy, Cut and Paste are about the shortcut itself: it keeps pointing to where it did.
_two630, _ask630 = ("Holiday.jpg", "loop"), venster.vraag_tekst
_did630 = {}
venster.selecteer(_all630 / "Holiday.jpg")
_choose630(*_two630)
venster.weggooien()
_until479(lambda: "loop" not in _rows630(), 1500)
_did630["delete"] = (_links_in630(_all630), sorted(_rows630()))
venster.open_prullenbak()
_did630["trash"] = sorted(n for n in (venster.bak_model.item(i).text() for i in range(venster.bak_model.rowCount())) if n in _two630)
_open630(_all630, 4)
venster.ongedaan()
_until479(lambda: "loop" in _rows630(), 1500)
_did630["undo"] = (_links_in630(_all630), sorted(_rows630()))
_choose630("Holiday.jpg")
venster.vraag_tekst = lambda *a, **k: "Summer"
venster.hernoem()
venster.vraag_tekst = _ask630
_until479(lambda: "Summer.jpg" in _rows630(), 1500)
_did630["rename"] = (_links_in630(_all630), sorted(_rows630()))
_choose630("Summer.jpg", "loop")
venster.kopieer()
_open630(_l630 / "other", 0)
venster.plak()
_wait_job()
_until479(lambda: len(_rows630()) == 2, 1500)
_did630["copy"] = (_links_in630(_l630 / "other"), sorted(_rows630()))
_choose630("Summer.jpg", "loop")
venster.knip()
_open630(_l630 / "only")
venster.plak()
_wait_job()
_until479(lambda: len(_rows630()) == 3, 1500)
_did630["cut"] = (_links_in630(_l630 / "other"), _links_in630(_l630 / "only"), sorted(_rows630()))
_now630 = {"Summer.jpg": "../gone/Holiday.jpg", "loop": "loop"}
_stay630 = {"there": "../there", "to the pipe": "pipe"}
_shown630 = ["Folder", "Other.jpg", "note", "there"]
klopt(_did630 == {"delete": (_stay630, _shown630), "trash": list(_two630), "undo": ({**_links630, **_stay630}, sorted([*_shown630, *_two630])),
                  "rename": ({**_now630, **_stay630}, sorted([*_shown630, *_now630])), "copy": (_now630, sorted(_now630)),
                  "cut": ({}, {"Old photos": "../gone/Old photos", **_now630}, ["Old photos", *sorted(_now630)])},
      f"B630: delete, undo, rename, copy and move are about the shortcut itself ({_did630})")

# It is back: Refresh shows that. So it does for a file that another program made longer. And Search and Show hidden files know them too.
os.symlink("nothing", _all630 / ".secret")
_open630(_all630, 6)
with open(_all630 / "note", "a") as _file630:
    _file630.write(" and more")
os.rename(_l630 / "there", _l630 / "away")   # (nothing changes in the folder itself)
_settle(20)
venster.ververs()
_until479(lambda: _rows630(2).get("there") != "Bestandsmap" and _rows630(1).get("note") == "13 bytes", 1500)
_fresh630 = [(_rows630(2).get("there"), _rows630(1).get("note"))]
os.rename(_l630 / "away", _l630 / "there")
venster.ververs()
_until479(lambda: _rows630(2).get("there") == "Bestandsmap", 1500)
_fresh630.append((_rows630(2).get("there"), ".secret" in _rows630()))
venster.wissel_verborgen()
_until479(lambda: ".secret" in _rows630(), 1500)
_fresh630.append((".secret" in _rows630(), "pipe" in _rows630()))
venster.wissel_verborgen()
_until479(lambda: ".secret" not in _rows630(), 1500)
venster.zoek.setText("summer")
_settle(20)
_fresh630.append(list(_rows630()))
venster.zoek.clear()
_settle(20)
_fresh630.append(sorted(_rows630()))
klopt(_fresh630 == [("Kapotte snelkoppeling", "13 bytes"), ("Bestandsmap", False), (True, False), ["Summer.jpg"], sorted([*_shown630, *_now630])],
      f"B630: Refresh reads the folder again; search and hidden files work with them ({_fresh630})")

# One shortcut never takes the place of another, and a shortcut to a folder can go into that folder.
import bugos_files_acties as _do630  # noqa: E402

_t630 = _do630.prullenbak() / "files"
_t630.mkdir(parents=True, exist_ok=True)
os.symlink("mine", _t630 / "Rest.jpg")   # (a program can leave something there without its .trashinfo)
os.symlink("../gone/x", _l630 / "other" / "Rest.jpg")
_put630 = _do630.naar_prullenbak(_l630 / "other" / "Rest.jpg")
_kept630 = [(_put630[0].name, os.readlink(_put630[0]), os.readlink(_t630 / "Rest.jpg"))]
for _name630 in ("A", "a"):
    os.symlink("../all/note", _l630 / "other" / _name630)
_kept630.append(_do630.give_new_name(_l630 / "other" / "A", lambda *a, **k: "a"))
_kept630.append(_links_in630(_l630 / "other"))
try:
    _kept630.append(os.readlink(_do630.kopieer_een(_all630 / "there", _l630 / "there", False)))
except ValueError as _error630:
    _kept630.append(str(_error630))
klopt(_kept630 == [("Rest (2).jpg", "../gone/x", "mine"), (None, "Er staat al iets met de naam 'a'."), {"A": "../all/note", "a": "../all/note"}, "../there"],
      f"B630: no shortcut takes the place of another one ({_kept630})")

# B630: a network drive that is off does not say "no". Whoever asks it something waits, sometimes for good. Qt asks every item in a folder
# what it is, one after the other, in one thread for all folders: one shortcut to such a drive, or the folder where it is open, and that
# folder and every one after it said "This folder is empty". Here the drive is a folder that the list of drives calls a network drive, and
# whatever asks it something waits until it is on. The window itself may not ask it anything at all in that time.
import threading as _threading  # noqa: E402

import bugos_files_appdata as _ad630  # noqa: E402
import bugos_files_dbus as _dbus630  # noqa: E402
import bugos_files_move as _move630  # noqa: E402
import bugos_files_programs as _games630  # noqa: E402
import bugos_files_rows as _own630  # noqa: E402
import bugos_files_silent as _mute630  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402

_net630 = _l630 / "with a drive"
_nas630 = _net630 / "nas"
(_nas630 / "music" / "Live").mkdir(parents=True)
(_nas630 / "music" / "song.txt").write_text("la la")
(_net630 / "Folder").mkdir()
(_net630 / "note.txt").write_text("note")
(_net630 / ".hidden").write_text("")
for _name630, _to630 in {"Music": f"{_nas630}/music", "Song.txt": "nas/music/song.txt", "Old": "../gone/x", "Here": "Folder"}.items():
    os.symlink(_to630, _net630 / _name630)
os.symlink("with a drive", _l630 / "by another name")
_drive630 = SilentDrive(_nas630, _l630 / "proc")
_on630, _questions630 = _drive630.on, _drive630.questions


def _looks630() -> list:
    """Everything that the list shows, headings too: a list view asks the model also for a picture in them, and where they stand."""
    roles = (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.DecorationRole, Qt.ItemDataRole.TextAlignmentRole)
    return [[venster.sorteer.headerData(c, Qt.Orientation.Horizontal, r) for r in roles] for c in range(4)] + [_rows630(c) for c in range(4)]


for _path630 in (*_all630.iterdir(), _l630 / "there"):   # (one date for all: the clock can pass a minute between the two looks)
    os.utime(_path630, (1700000000, 1700000000), follow_symlinks=False)
_drive630.start()
_open630(_all630, 4)
venster.ververs()
_until479(lambda: len(set(_rows630(3).values()) - {""}) == 1, 3000)
_by_qt630, _qt630 = _looks630(), venster.model.files is venster.model.qt
_drive630.mount()

# The folder shows what is there. What is on that drive is there too, and says that it does not answer.
_silent630, _folder630, _text630 = "Schijf reageert niet", "Bestandsmap", "Tekstbestand"
_began630 = time.monotonic()
venster.ga_naar(_net630)
_took630 = time.monotonic() - _began630
_until479(lambda: _rows630(2).get("nas") == _silent630, 3000)
_kinds630, _order630 = _rows630(2), list(_rows630())
_now630 = (_says479()["page"], _says479()["status"], list(_questions630))
_open630(_all630, 4)
_by_us630 = _looks630()
klopt(_took630 < 1 and _kinds630 == {"nas": _silent630, "Music": _silent630, "Song.txt": _silent630, "Folder": _folder630, "Here": _folder630,
                                     "Old": "Kapotte snelkoppeling", "note.txt": _text630}
      and _order630 == ["Folder", "Here", "Music", "nas", "note.txt", "Old", "Song.txt"] and _now630 == ("", "7 items", []) and "Folder" in _by_us630[4],
      f"B630: a drive that does not answer does not empty the folder, nor the next one ({_took630:.2f} s, {_kinds630}, {_order630}, {_now630}, {_by_us630[4]})")
klopt(_qt630 and venster.model.files is venster.model.folders.own and _by_us630 == _by_qt630 and len(_by_qt630[4]) >= 4,
      f"B630: a folder looks the same whether Qt reads it or Files ({_by_qt630}, {_by_us630})")

# Something that gets no row (a pipe): who hears that the folder was read can look for it, and it is not read again and again for that (B684).
_alone684, _times684 = _own630.OwnRows(), []
_alone684.directoryLoaded.connect(lambda _folder: (_times684.append(1), _alone684.find(str(_all630 / "pipe"))) if len(_times684) < 50 else None)
_alone684.setRootPath(str(_all630))
_until479(lambda: _times684, 3000)
klopt(len(_times684) == 2, f"B684: a folder is not read again and again for something that has no row ({len(_times684)} times)")
_alone684.setRootPath("")

# Opening it says so, and does not wait. A drive can also be asleep: when it wakes up in time, it opens after all.
_notes630, _show630 = [], venster.melding.toon
venster.melding.toon = lambda text, *a, **k: (_notes630.append(text), _show630(text, *a, **k))[1]
_waiting630, _slept630, _own630.SLEEPS, _mute630.AT_WORK = "Wachten op de schijf…", (_own630.SLEEPS, _mute630.AT_WORK), 0.6, 0.3


def _doing630(do, ready=lambda: False, ms: int = 0) -> tuple[bool, list[str]]:
    """Does the window go on at once, and what does it say?"""
    venster.wis_melding()
    _notes630.clear()
    began = time.monotonic()
    do()
    quick = time.monotonic() - began < 0.9
    _until479(ready, ms)
    return quick, list(_notes630)


def _there630(names: str = "nas", kind: str = _folder630) -> bool:
    return _until479(lambda: _rows630(2).get(names) == kind, 3000)


_open630(_net630, 7)
_there630(kind=_silent630)
_on_it630 = {"known": _doing630(lambda: venster.openen(_row630("Music")))}
_choose630("Music", "nas", "note.txt")
_on_it630["two"] = _doing630(lambda: venster.openen(), lambda: False)
_on630.set()
_there630()
_awake630 = _rows630(2)
_on630.clear()
_on_it630["sleeps"] = _doing630(lambda: venster.openen(_row630("Music")), lambda: len(_notes630) > 1, 2500)
_on630.set()
_until479(lambda: not _mute630.silent_for(_nas630), 2000)
_on630.clear()
_threading.Timer(0.5, _on630.set).start()
_on_it630["wakes up"] = _doing630(lambda: venster.openen(_row630("Music")), lambda: venster.huidig == _net630 / "Music" and len(_rows630()) == 2, 3000)
_inside630 = (venster.huidig == _net630 / "Music", _rows630(2), venster.melding.isHidden())
_text2_630 = "'Music' staat op een schijf die niet reageert."
klopt(_on_it630 == {"known": (True, [_text2_630]), "two": (True, ["2 items staan op een schijf die niet reageert."]),
                    "sleeps": (True, [_waiting630, _text2_630]), "wakes up": (True, [_waiting630])}
      and _awake630 == {**_kinds630, "nas": _folder630, "Music": _folder630, "Song.txt": _text630}
      and _inside630 == (True, {"Live": _folder630, "song.txt": _text630}, True) and not _questions630,
      f"B630: opening something on such a drive says so, and goes on when the drive wakes up ({_on_it630}, {_awake630}, {_inside630}, {_questions630})")

# Everything about the shortcut itself works, as with any other one. The drive itself has only what makes sense now.
_on630.clear()
_open630(_net630, 7)
_there630(kind=_silent630)
_edit630.VraagDialoog, _menus630, _tunes630 = _Box630, {}, {"Tunes": f"{_nas630}/music"}
_asked630.clear()
for _name630 in ("Music", "nas"):
    _choose630(_name630)
    _menus630[_name630] = _teksten(venster.maak_menu(venster.lijst.visualRect(_row630(_name630)).center()))
    venster.eigenschappen()
_edit630.VraagDialoog = _box630
_props630 = {k: v.split(_day630)[0] for k, v in _asked630.items()}
_choose630("Music")
venster.vraag_tekst = lambda *a, **k: "Tunes"
_quick630 = [_doing630(venster.hernoem, lambda: _rows630(2).get("Tunes") == _silent630, 3000)[0]]
venster.vraag_tekst = _ask630
_choose630("Tunes", "Song.txt")
_quick630.append(_doing630(venster.weggooien, lambda: "Song.txt" not in _rows630(), 1500)[0])
_gone630 = sorted(_rows630())
_quick630.append(_doing630(venster.ongedaan, lambda: _rows630(2).get("Song.txt") == _silent630, 3000)[0])
for _into630, _what630 in ((_net630 / "Folder", ("Tunes",)), (_l630 / "far", ("Tunes", "Folder"))):   # (then with a folder that it is in)
    _into630.mkdir(exist_ok=True)
    venster.ga_naar(_net630)
    _there630(kind=_silent630)
    _choose630(*_what630)
    venster.kopieer()
    venster.ga_naar(_into630)
    _quick630.append(_doing630(venster.plak, lambda: _rows630(2).get("Tunes") == _silent630, 3000)[0])
    _wait_job()
_left630 = tuple(_links_in630(f) for f in (_net630, _net630 / "Folder", _l630 / "far", _l630 / "far" / "Folder"))


def _to_another_drive630(source: Path, target: Path) -> Path:
    if source.parent == _l630 / "far":
        raise OSError(_errno.EXDEV, "Invalid cross-device link")
    return _rename630(source, target)


_rename630, _do630.hernoem_veilig = _do630.hernoem_veilig, _to_another_drive630
_job630 = _do630.Klus([_l630 / "far" / "Tunes", _l630 / "far" / "Folder"], _l630 / "only", True)
_ended630 = []
_job630.klaar.connect(lambda *a: _ended630.append(a))
_job630.start()
_until479(lambda: _ended630, 4000)
_do630.hernoem_veilig = _rename630
_moved630 = (_ended630, _links_in630(_l630 / "only").get("Tunes"), _links_in630(_l630 / "only" / "Folder") if _ended630 else {}, os.listdir(_l630 / "far"))
klopt(_menus630 == {"Music": _menu630, "nas": ["Openen", "Pad kopiëren", "Eigenschappen"]}
      and _props630 == {"Music": f"Soort: {_silent630}\nVerwijst naar: {_nas630}/music\nPlek: {_net630}\nGewijzigd: ",
                        "nas": f"Soort: {_silent630}\nPlek: {_net630}"}
      and _gone630 == ["Folder", "Here", "Old", "nas", "note.txt"] and all(_quick630) and not _questions630
      and _left630 == ({"Here": "Folder", "Old": "../gone/x", "Song.txt": "nas/music/song.txt", **_tunes630}, *(_tunes630,) * 3)
      and _moved630 == ([(2, "")], *_tunes630.values(), _tunes630, []),
      f"B630: the shortcut itself can be renamed, deleted, copied and moved, also in a folder ({_menus630}, {_props630}, {_gone630}, {_quick630}, "
      f"{_left630}, {_moved630}, {_questions630})")

# The drive itself: nothing happens to it, and nothing waits.
_open630(_net630, 7)
_there630(kind=_silent630)
_no630, _begin630 = {}, sorted(_rows630())
for _what630, _go630 in {"delete": venster.weggooien, "rename": venster.hernoem}.items():
    _choose630("nas")
    _no630[_what630] = _doing630(_go630)
_no630["copy to"] = _doing630(lambda: venster.send_to([_net630 / "note.txt"], _nas630, False))
_no630["typed"] = _doing630(lambda: (venster.start_path_edit(), venster.pad_invoer.setText(str(_nas630 / "music")), venster.finish_path_edit()))
venster.cancel_path_edit()
_libraries630, _games630.steam_libraries = _games630.steam_libraries, lambda: [_nas630 / "SteamLibrary"]
_no630["games"] = _doing630(lambda: _questions630.extend(_games630.games()))
_games630.steam_libraries = _libraries630
_said_it630 = (True, ["'nas' staat op een schijf die niet reageert."])
_drop630 = _doing630(lambda: _no630.update(drop=_move630.can_drop_in([_net630 / "note.txt"], _nas630)))
_service630 = _doing630(lambda: _no630.update(shown=_dbus630.laat_map_zien(venster, str(_nas630)), readable=_dbus630.leesbare_map(str(_nas630))))
_settle(20)
klopt({k: v for k, v in _no630.items() if k in ("delete", "rename", "copy to")} == dict.fromkeys(("delete", "rename", "copy to"), _said_it630)
      and _no630["typed"] == (True, ["'music' staat op een schijf die niet reageert."])
      and (_no630["drop"], _no630["shown"], _no630["readable"]) == (False, False, True) and _drop630[0] and _service630[0] and _no630["games"][0]
      and sorted(_rows630()) == _begin630 and venster.huidig == _net630 and not _questions630,
      f"B630: nothing waits for the drive itself either ({_no630}, {_drop630}, {_service630}, {_questions630})")

# The list follows what happens in the folder, as Qt does.
_steps630 = []


def _step630(do, ready) -> None:
    do()
    _until479(ready, 2000)
    _steps630.append((sorted(set(_rows630()) - set(_begin630)), _rows630(1).get("new.txt"), [p.name for p in venster.gekozen()]))


_choose630("note.txt")
_step630(lambda: (_net630 / "new.txt").write_text("1"), lambda: _rows630(1).get("new.txt") == "1 byte")
_step630(lambda: (_net630 / "new.txt").write_text("1234"), lambda: _rows630(1).get("new.txt") == "4 bytes")
_step630(venster.wissel_verborgen, lambda: ".hidden" in _rows630())
_step630(venster.wissel_verborgen, lambda: ".hidden" not in _rows630())
_step630(lambda: (_net630 / "new.txt").replace(_net630 / "Folder" / "new.txt"), lambda: "new.txt" not in _rows630())
venster.zet_weergave("kolommen")
_settle(20)
venster.kolommen.setCurrentIndex(_row630("Folder"))
_until479(lambda: len(venster.kolommen.kolom_lijsten()) > 1 and _row630("Folder/new.txt").isValid(), 2000)
_step630(lambda: (_net630 / "Folder" / "new.txt").unlink(), lambda: not _row630("Folder/new.txt").isValid())
_columns630 = (_row630("Folder/Tunes").isValid(), _row630("Folder/new.txt").isValid(), venster.huidig == _net630)
venster.zet_weergave("tegels")
venster.ga_naar(thuis)
_until479(lambda: len(_rows630()) > 1, 2000)
_home630 = str(_ad630.APPDATA) in [i.data(b.PAD_ROL) for i in (venster.sorteer.index(r, 0, venster.lijst.rootIndex()) for r in range(len(_rows630())))]
klopt(_steps630 == [(["new.txt"], "1 byte", ["note.txt"]), (["new.txt"], "4 bytes", ["note.txt"]), ([".hidden", "new.txt"], "4 bytes", ["note.txt"]),
                    (["new.txt"], "4 bytes", ["note.txt"]), ([], None, ["note.txt"]), ([], None, ["Folder"])]
      and _columns630 == (True, False, True) and _home630 and not _questions630,
      f"B630: the list follows the folder, what you chose stays chosen, and App data is there ({_steps630}, {_columns630}, {_home630}, {_questions630})")

# /home/you is /var/home/you on this system, and the list of drives has only one of the two.
venster.ga_naar(_l630 / "by another name")
_until479(lambda: _rows630(2).get("nas") == _silent630, 3000)
_other630 = {n: _rows630(2).get(n) for n in ("nas", "Tunes", "Folder")}
_choose630("nas")
_other_no630 = _doing630(venster.weggooien)
# A slow drive is no silent one: no message that is not true, and everything that it knows is there in the end.
_on630.set()
_own630.SLEEPS, _mute630.AT_WORK = _slept630
_drive630.lag = 0.35
_until479(lambda: not _mute630.silent_for(_nas630), 2000)
time.sleep(0.4)
_mute630._heard.clear()   # (it said nothing for a while)
_slow_open630 = _doing630(lambda: venster.ga_naar(_nas630 / "music"), lambda: len(_rows630()) == 2, 8000)[1]
_slowly630 = (venster.huidig == _nas630 / "music", sorted(_rows630()), _says479()["page"], venster.status.text() != "")
_drive630.lag = 0.0
# A copy of a file with empty parts asks Qt what kind of drive this is, and Qt would let the window wait too.
with open(_nas630 / "disk.img", "wb") as _file:
    _file.truncate(1 << 20)
_asked_qt630, _storage630 = [], _ac0.QStorageInfo
_ac0.QStorageInfo = lambda path: _asked_qt630.append(path) or _storage630(path)
_holes630 = (_ac0._keep_holes(_nas630 / "disk.img", _l630), _asked_qt630)
_ac0.QStorageInfo = _storage630
klopt(_other630 == {"nas": _silent630, "Tunes": _silent630, "Folder": _folder630} and _other_no630 == _said_it630
      and set(_slow_open630) <= {_waiting630} and _slowly630 == (True, ["Live", "song.txt"], "", True) and _holes630 == (False, []) and not _questions630,
      f"B630: also by another path; a slow drive only takes longer ({_other630}, {_other_no630}, {_slow_open630}, {_slowly630}, {_holes630}, {_questions630})")

# B637: the pictures on such a drive have their own threads, an SVG too, and the picture beside the columns goes on when the drive stops
# answering just after it said that the file is there.
import bugos_files_kolommen  # noqa: E402

_on630.clear()
_mute630._heard.clear()   # (it said nothing for a while)
_here637, _there637 = [_l630 / n for n in ("photo.png", "drawing.svg")], [_nas630 / "music" / n for n in ("a.png", "b.svg", "c.png")]
_photo113(_here637[0], 0xCC0000)
_here637[1].write_text((_h637 / "good.svg").read_text())
_asked637, _beside637, _ask_real637 = _tgz.Voorbeelden(), bugos_files_kolommen.Voorbeeld(), bugos_files_kolommen.ask
_beside637.show()
_seen637 = []


def _look637(path: Path) -> None:
    began = time.monotonic()
    _beside637.toon(path)
    _seen637.append((time.monotonic() - began < 0.9, _until479(lambda: _beside637.beeld.pixmap().toImage().pixelColor(5, 5).name() == "#cc0000", 1500)))


for _path637 in (*_there637, *_here637):
    _asked637._vraag(str(_path637))
_look637(_there637[0])
bugos_files_kolommen.ask = lambda path, work=None: (work or _drive630._real["stat"])(_here637[0])
_look637(_there637[0])
bugos_files_kolommen.ask = _ask_real637
_look637(_here637[0])
_came637 = _until479(lambda: all(_asked637.cache.get(str(p)) for p in _here637), 5000)
_began630 = time.monotonic()
_asked637.stop()
_beside637.pictures.close()
_ended637 = time.monotonic() - _began630 < 1.5
klopt(_came637 and _seen637 == [(True, False)] * 2 + [(True, True)] and _ended637 and _asked637.away._threads and not _questions630,
      f"B637: pictures on a drive that does not answer keep no others waiting ({_came637}, {_seen637}, {_ended637}, {_questions630})")
_on630.set()
klopt(_until479(lambda: not _asked637.away._threads, 3000), "B637: ... and their threads end when it answers")

# Qt reads the folders again when no such drive is open. When one is opened in the folder that you look at, Files takes over by itself.
_drive630.mount(False)
_open630(_net630, 7)
_who630 = [venster.model.files is venster.model.qt]
_drive630.mount()
_on630.clear()
venster.vul_zijbalk([])
_there630(kind=_silent630)
_who630 += [venster.model.files is venster.model.folders.own, _rows630(2).get("nas")]
# Files can be started for a folder on such a drive: Home is open then, with the message. And it closes, also while it reads something there.
_began630 = time.monotonic()
_second630 = b.Bestanden(_nas630 / "music", None)
_start_message630 = _second630.melding.tekst.text()
_second630.show()
_second630.voorbeelden._vraag(str(_nas630 / "music" / "a.jpg"))
_settle(20)
_second630.close()
_closed630 = (time.monotonic() - _began630 < 4, _second630.huidig == thuis, _start_message630 in (_waiting630, "'music' staat op een schijf die niet reageert."),
              _second630.voorbeelden.away._threads == 1)
_third630 = b.Bestanden(*b.start_pad([str(_nas630 / "music" / "song.txt")]))   # (a file: its folder, when the drive wakes up)
_third630.show()
_at_home630 = _third630.huidig == thuis
_on630.set()
_until479(lambda: _third630.gekozen(), 5000)
_file630 = (_at_home630, _third630.huidig == _nas630 / "music", [p.name for p in _third630.gekozen()], _third630.melding.isHidden())
_third630.close()
klopt(_who630 == [True, True, _silent630] and _closed630 == (True,) * 4 and _file630 == (True, True, ["song.txt"], True) and not _questions630,
      f"B630: who reads the folders, and starting with a folder or a file on such a drive ({_who630}, {_closed630}, {_start_message630!r}, "
      f"{_file630}, {_questions630})")

_until479(lambda: not _mute630.silent_for(_nas630) and not _second630.voorbeelden.away._threads, 3000)
_drive630.stop()
_own630.SLEEPS, _mute630.AT_WORK = _slept630
venster.melding.toon = _show630
_open630(_all630, 4)
klopt(venster.model.files is venster.model.qt and _looks630() == _by_qt630, "B630: without such a drive Qt reads the folders again")

# B683: in the list Qt drew a red frame around the first row when nothing was chosen, and around a row that you clicked. The ring is there
# with the keyboard only, around the item that you are on, and it is the same in every view.
from painted import is_red, on_screen, pixels, ringed_rows  # noqa: E402

_d683 = TMP / "B683"
(_d683 / "a folder").mkdir(parents=True)
for _n683 in ("b.txt", "c.txt"):
    (_d683 / _n683).write_text("x")


def _walk683(mode: str) -> tuple[list, list]:
    """The rows with a ring and the rows that are chosen, step by step; and what of the ring you see at the ends of a row."""
    w = b.Bestanden(_d683, None)
    w.resize(1000, 460)
    w.show()
    w.activateWindow()
    w.zet_weergave(mode)
    view, on, seen = w.weergave(), Qt.Key.Key_Right if mode == "tegels" else Qt.Key.Key_Down, []

    def look() -> None:
        _until479(lambda: w.sorteer.rowCount(view.rootIndex()) == 3)
        _settle(20)
        seen.append((ringed_rows(view), sorted({x.row() for x in view.selectionModel().selectedIndexes()})))

    look()
    view.clearFocus()
    view.setFocus()
    look()
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     view.visualRect(view.model().index(1, 0, view.rootIndex())).center())
    look()
    w.ga_naar(_d683 / "a folder")
    w.ga_naar(_d683)
    look()
    w.zoek.setFocus()
    for _ in range(40):
        if QApplication.focusWidget() is view:
            break
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    look()
    picture, at = on_screen(view.viewport()), view.visualRect(view.model().index(0, 0, view.rootIndex()))
    end = picture.width() if mode == "details" else at.right() + 1
    ends = [is_red(picture.pixelColor(x, y)) for x in (at.left(), end - 1) for y in (at.center().y(), at.top())]
    near = [any(is_red(picture.pixelColor(x + d, at.center().y())) for d in range(-7, 8) if 0 <= x + d < picture.width()) for x in (at.left(), end - 1)]
    QTest.keyClick(view, on)
    look()
    QTest.keyClick(view, on, Qt.KeyboardModifier.ControlModifier)
    look()
    w.close()
    return seen, near + ends


_walks683 = {mode: _walk683(mode) for mode in ("tegels", "details")}
klopt(_walks683 == {mode: ([([], []), ([], []), ([], [1]), ([], []), ([0], []), ([1], [1]), ([2], [1])], [True, True, False, False, False, False])
                    for mode in ("tegels", "details")}, f"B683: the ring is only there with the keyboard, the same in tiles and list ({_walks683})")

# B702: the columns with only the keyboard. Qt gave a column the keys only after a click, so after Tab the arrows did nothing, Right took the first
# row of the whole computer, "/", and Enter opened that. On its way to another column Qt slides for 0.2 s, and until then the old column had the
# keys: Right and quickly Down came back in the old one. Enter opened a file twice, and after Enter on a folder nothing had the keys.
_d702 = TMP / "B702"
for _n702 in ("Travel/Rome/Hotel", "Trips"):
    (_d702 / _n702).mkdir(parents=True)
for _n702 in ("b.txt", "c.txt", "Travel/x.txt", "Travel/Rome/map.txt", "Trips/a.txt"):
    (_d702 / _n702).write_text("x")
_opened702: list = []
_shown702: list = []     # the columns after each step


def _keys702(mode: str, *steps: str, start: str | Path = "") -> list:
    """Real keys in a window of Files. After each step: the row that you are on, what is chosen, the row with the ring (you see it), the path at the
    top, and what has the keys with its name for a screen reader. The keys of one step come right after each other."""
    w = b.Bestanden(_d702 / start, None)
    w.resize(620, 460)     # (not wide enough for three columns: Qt slides)
    w.show()
    w.activateWindow()
    w.zet_weergave(mode)
    w.open_with_prompt = lambda pad: _opened702.append(pad.name) or True
    _until479(lambda: w.sorteer.rowCount(w.weergave().rootIndex()) == len(os.listdir(_d702 / start)))
    w.zoek.setFocus()
    seen = []

    def lists() -> list:
        return [k for k in w.kolommen.open_columns() if k.rootIndex().isValid()] if mode == "kolommen" else [w.weergave()]

    def rows(view) -> list:
        return [view.model().index(row, 0, view.rootIndex()) for row in range(view.model().rowCount(view.rootIndex()))]

    def click(name: str) -> bool:
        for view, at in ((view, i) for view in lists() if view.isVisible() for i in rows(view)):
            if at.data(PAD_ROL).endswith("/" + name):
                QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view.visualRect(at).center())
                return True
        return False

    for step in steps:
        for key in step.split():
            if key.startswith("click:"):
                _until479(lambda name=key[6:]: click(name))
                continue
            if key.startswith("gone:"):          # another program takes it away
                path = w.huidig / key[5:]
                _sh.rmtree(path) if path.is_dir() else path.unlink()
                _until479(lambda p=str(path): not w.model.index(p).isValid())
                continue
            if key.startswith("find:"):
                w.zoek.setFocus()
                w.zoek.setText(key[5:])
                continue
            if key == "other":                   # another window in front
                other = QWidget()
                other.show()
                other.activateWindow()
                _until479(other.isActiveWindow)
                continue
            if key == "back":
                other.close()
                w.activateWindow()
                _until479(w.isActiveWindow)
                continue
            if key == "in":        # Tab, until you are in the files
                while not (QApplication.focusWidget() is w.weergave() or w.weergave().isAncestorOf(QApplication.focusWidget())):
                    QTest.keyClick(w.windowHandle(), Qt.Key.Key_Tab)
                continue
            held = Qt.KeyboardModifier.AltModifier if key.startswith("Alt+") else Qt.KeyboardModifier.NoModifier
            QTest.keyClick(w.windowHandle(), getattr(Qt.Key, "Key_" + key.removeprefix("Alt+")), held)
        places, since = [], time.monotonic()     # wait until no column has moved for a moment
        while time.monotonic() - since < (0.3 if mode == "kolommen" else 0.05):
            _settle(5)
            if places != (places := [k.x() for k in lists()]):
                since = time.monotonic()
            time.sleep(0.01)
        now = QApplication.focusWidget()
        path = getattr(w, "_kolom_pad", None) or w.huidig
        seen.append((Path(w.weergave().currentIndex().data(PAD_ROL) or "-").name or "/", [p.name for p in w.gekozen()],
                     [Path(rows(view)[row].data(PAD_ROL)).name for view in lists() for row in ringed_rows(view)],
                     os.path.relpath(path, _d702.parent), "files" if now is w.weergave() or w.weergave().isAncestorOf(now) else
                     "bar" if w.commands.isAncestorOf(now) else type(now).__name__, now.accessibleName() if now else ""))
        _shown702.append([Path(k.rootIndex().data(PAD_ROL) or "/").name or "/" if isinstance(k, bugos_files_kolommen.Column) else
                          "beside: " + w.kolommen.voorbeeld.naam.text() for k in w.kolommen.open_columns()])
    w.close()
    return seen


_list702, _same702 = (_keys702(mode, "in", "Down", "Down", "Up", "End", "Home", "Tab", "Backtab") for mode in ("details", "kolommen"))
klopt([(*s[:3], s[4]) for s in _same702] == [(*s[:3], s[4]) for s in _list702] and [s[0] for s in _same702] ==
      ["Travel", "Trips", "b.txt", "Trips", "c.txt", "Travel", "Travel", "Travel"]
      and _same702[1] == ("Trips", ["Trips"], ["Trips"], "B702/Trips", "files", "B702") and _same702[6][4] == "TitleCrumb",
      f"B702: in the columns the keys do the same as in the list, from Tab on ({_same702}, the list: {_list702})")
klopt(_same702[0] == ("Travel", [], ["Travel"], "B702", "files", "B702"),
      f"B702: with Tab you come in on the first row, and nothing is chosen yet: the path at the top stays ({_same702[0]})")

_deep702 = _keys702("kolommen", "in", "Right", "Right", "Right", "Down", "Right", "Left", "Left", "Left", "End Up", "Right")
klopt(_deep702 == [("Travel", [], ["Travel"], "B702", "files", "B702")] + [(n, [n], [n], "B702/Travel" + p, "files", column) for n, p, column in (
    ("Rome", "/Rome", "Travel"), ("Hotel", "/Rome/Hotel", "Rome"), ("Hotel", "/Rome/Hotel", "Rome"), ("map.txt", "/Rome", "Rome"),
    ("map.txt", "/Rome", "Rome"), ("Rome", "/Rome", "Travel"), ("Travel", "", "B702"), ("Travel", "", "B702"))]
      + [("b.txt", ["b.txt"], ["b.txt"], "B702", "files", "B702")] * 2, f"B702: Right goes into a folder and Left back, and you see the row that you are on ({_deep702})")

_fast702 = _keys702("kolommen", "in Right Down", "Left Right Right Down", "Left Left Down Right") + _keys702("kolommen", "click:Travel Right Right Down")
klopt([(s[0], s[1], s[2], s[4]) for s in _fast702] == [(n, [n], ring, "files") for n, ring in (
    ("x.txt", ["x.txt"]), ("map.txt", ["map.txt"]), ("a.txt", ["a.txt"]), ("map.txt", []))],
      f"B702: the same when you type fast, into a folder that was not read yet, and after a click ({_fast702})")

_enter702 = _keys702("kolommen", "in Return", "Down", "Down", "Return", "Alt+Up", "Down")
klopt([(*s[:4], s[5]) for s in _enter702] == [("-", [], [], "B702/Travel", "Travel"), ("Rome", ["Rome"], ["Rome"], "B702/Travel/Rome", "Travel"),
      ("x.txt", ["x.txt"], ["x.txt"], "B702/Travel", "Travel"), ("x.txt", ["x.txt"], ["x.txt"], "B702/Travel", "Travel"),
      ("-", [], [], "B702", "B702"), ("Travel", ["Travel"], ["Travel"], "B702/Travel", "B702")] and _opened702 == ["x.txt"],
      f"B702: Enter opens the row that you are on, a file once, and the arrows go on in the folder that opens ({_enter702}, opened: {_opened702})")
_empty702 = _keys702("kolommen", "in", "Return", "Alt+Up", "Down", start="Travel/Rome")
klopt([(s[0], s[1], s[3], s[4]) for s in _empty702] == [("Hotel", [], "B702/Travel/Rome", "files"), ("-", [], "B702/Travel/Rome/Hotel", "Knop"),
      ("-", [], "B702/Travel/Rome", "files"), ("Hotel", ["Hotel"], "B702/Travel/Rome/Hotel", "files")],
      f"B702: and after an empty folder the columns get the keys back ({_empty702})")
_out702, _outlist702 = (_keys702(mode, steps, "Tab", "Backtab", "Backtab") for mode, steps in (("kolommen", "in Right"), ("details", "in Down")))
klopt([s[4] for s in _out702] == [s[4] for s in _outlist702] and [s[4] for s in _out702] == ["files", "TitleCrumb", "files", "bar"] and _out702[2][0] == "Rome",
      f"B702: for Tab the columns are one place, also deeper down ({_out702}, the list: {_outlist702})")


# B707: the folder that you are in goes away, or the last file in it. Its column showed the top of the computer, "/", and Enter opened that; and in
# a folder that was empty then, the arrows did nothing and the folder itself counted as chosen: Delete took it.


def _walk707(*steps: str, own: bool = False) -> list:
    """The same with a folder of its own: the row that you are on, what is chosen, the path at the top, where the keys are, and the columns. own:
    with a drive open that can be silent, so that Files reads the folders itself."""
    top = Path(tempfile.mkdtemp(prefix="B707-", dir=TMP)) / "B707"
    _sh.copytree(_d702, top)
    _shown702.clear()
    _opened702.clear()
    places = _own630.places
    if own:
        _own630.places = lambda: {"/mnt/nas": "cifs"}
    try:
        seen = _keys702("kolommen", *steps, start=top)
    finally:
        _own630.places = places
    return [(s[0], s[1], os.path.relpath(_d702.parent / s[3], top), s[4], columns) for s, columns in zip(seen, _shown702)]


for _own707 in (False, True):
    _gone707 = _walk707("click:Travel click:Rome click:map.txt", "gone:Travel", "Down", "Return", own=_own707)
    klopt(_gone707[1:] == [("Trips", [], ".", "files", ["B707", "Trips"]), ("b.txt", ["b.txt"], ".", "files", ["B707", "beside: b.txt"]),
                           ("b.txt", ["b.txt"], ".", "files", ["B707", "beside: b.txt"])] and _opened702 == ["b.txt"],
          f"B707: the folder that you are in goes away, and you are on the row next to it ({_gone707}, opened: {_opened702})")
    _last707 = _walk707("in Down Right" if _own707 else "click:Trips click:a.txt", "gone:Trips/a.txt", "Down", own=_own707)
    klopt(_last707 == [("a.txt", ["a.txt"], "Trips", "files", ["B707", "Trips", "beside: a.txt"]), ("Trips", [], "Trips", "files", ["B707", "Trips"]),
                       ("b.txt", ["b.txt"], ".", "files", ["B707", "beside: b.txt"])],
          f"B707: the last file of a folder goes away, and you are on that folder, and it is not chosen ({_last707})")
_find707 = _walk707("click:Travel click:x.txt", "find:b.t", "find:", "in Down", "find:nothing", "find:")
klopt(_find707[1:4] == [("b.txt", [], ".", "TitleSearch", ["B707", "beside: b.txt"])] * 2 + [("c.txt", ["c.txt"], ".", "files", ["B707", "beside: c.txt"])],
      f"B707: a search that does not find the folder that you are in ({_find707})")
klopt(_find707[5] == ("-", [], ".", "TitleSearch", ["B707"]), f"B707: ... or finds nothing: then nothing stays beside the files ({_find707[4:]})")
_away707 = _walk707("in Right Down", "other gone:Travel back", "Down", "Return")
klopt(_away707[1:3] == [("Trips", [], ".", "files", ["B707", "Trips"]), ("b.txt", ["b.txt"], ".", "files", ["B707", "beside: b.txt"])],
      f"B707: while you were in another window: the arrows go on where you are now ({_away707})")

# B716: beside the columns a photo that takes longer than a moment to read never came: right after Qt had asked for it, it was stopped. What you
# leave before it is there does stop, also for a folder or for a file that has no picture.
_d716 = TMP / "B716"
(_d716 / "Trips").mkdir(parents=True)
(_d716 / "c.txt").write_text("x")
_photo113(_d716 / "a.png", 0xCC0000)
_photo113(_d716 / "b.png", 0x0000CC)
_w716, _read716 = b.Bestanden(_d716, None), []
_w716.resize(900, 460)
_w716.show()
_w716.zet_weergave("kolommen")
_side716 = _w716.kolommen.voorbeeld
_until479(lambda: _w716.sorteer.rowCount(_w716.kolommen.rootIndex()) == 4)


def _slowly716(path: str, stopped):
    """This photo takes 0.8 s."""
    _read716.append(f"{Path(path).name} stopped" if stopped.wait(0.8) else Path(path).name)
    return _side716._read(path, stopped)


def _click716(name: str) -> None:
    view = _w716.kolommen.open_columns()[0]
    at = next(i for i in (view.model().index(row, 0, view.rootIndex()) for row in range(4)) if i.data(PAD_ROL).endswith("/" + name))
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view.visualRect(at).center())


def _seen716() -> str:
    picture = _side716.beeld.pixmap().toImage()
    return picture.pixelColor(picture.width() // 2, picture.height() // 2).name()


_side716.pictures._make = _slowly716
_click716("a.png")
klopt(_until479(lambda: _seen716() == "#cc0000") and _read716 == ["a.png"],
      f"B716: a photo that takes 0.8 s to read comes beside the columns ({_seen716()}, {_read716})")
for _next716 in ("Trips", "c.txt", "b.png"):
    _click716("c.txt")
    _read716.clear()
    _click716("a.png")
    _click716(_next716)
    _until479(lambda: _read716)
    klopt(_read716 == ["a.png stopped"] and (_next716 != "b.png" or _until479(lambda: _seen716() == "#0000cc")),
          f"B716: go on to {_next716}, and the reading of the photo before it stops ({_read716}, {_seen716()})")
_w716.close()

# B708: the preview beside the columns stood on a strip of its own colour (hard white in the light theme), with two scroll bars that had nothing
# to scroll, and a long name without spaces was cut off at both ends.
import bugos_ui  # noqa: E402
from PySide6.QtWidgets import QLabel, QScrollBar  # noqa: E402

_d708, _long708 = TMP / "B708", "an_extra_long_file_name_that_never_fits_in_one_column_2026-12-23.txt"
_d708.mkdir()
for _n708 in ("b.txt", _long708):
    (_d708 / _n708).write_text("x" * 3000)


def _look708(name: str, height: int = 700) -> tuple:
    """The preview of this file in a new window: is it all one surface, which scroll bars are there, is its name whole, and can you get to the end?"""
    w = b.Bestanden(_d708, None)
    w.setMinimumHeight(0)
    w.resize(940, height)
    w.show()
    w.zet_weergave("kolommen")
    _until479(lambda: w.sorteer.rowCount(w.kolommen.rootIndex()) == 2)
    w.selecteer(_d708 / name)
    side = w.kolommen.voorbeeld
    _until479(lambda: side.naam.text() == name and side.naam.isVisible())
    column = w.kolommen.open_columns()[-1]
    _settle()
    picture, at = on_screen(w), QRect(column.mapTo(w, QPoint(0, 0)), column.size())
    under = side.info.mapTo(w, QPoint(0, side.info.height())).y() + 2
    around = pixels(picture, QRect(at.left(), under, at.width() + 40, at.bottom() - under))
    room = min(side.naam.width(), column.width() - side.naam.mapTo(column, QPoint(0, 0)).x())
    whole = all(side.naam.fontMetrics().horizontalAdvance(line) <= room for line in QLabel.text(side.naam).split("\u200b"))
    bars = [bar for bar in column.findChildren(QScrollBar) if bar.isVisible()]
    for bar in bars:
        bar.setValue(bar.maximum())
    end = side.info.mapTo(column, QPoint(0, side.info.height())).y() <= column.height()
    w.close()
    return len(around), " ".join(bar.orientation().name for bar in bars), whole, end


_themes708 = {}
for _dark708, _contrast708 in ((False, ""), (True, ""), (True, "aquatic"), (False, "desert")):
    bugos_ui.zet_thema(_dark708, app, contrast=_contrast708)
    _themes708[_contrast708 or ("dark" if _dark708 else "light")] = _look708("b.txt")
bugos_ui.zet_thema(False, app, contrast="")
klopt(set(_themes708.values()) == {(1, "", True, True)},
      f"B708: the preview beside the columns stands on the page itself, without scroll bars ({_themes708})")
_name708, _low708 = _look708(_long708), _look708(_long708, 330)
klopt(_name708 == (1, "", True, True), f"B708: a long name goes on in the next line there ({_name708})")
bugos_ui.SCHAAL = 1.5
app.setStyleSheet(bugos_ui._stijlblad(bugos_ui.K))
_large708 = _look708("b.txt", 680), _look708(_long708, 560)
bugos_ui.SCHAAL = 1.0
app.setStyleSheet(bugos_ui._stijlblad(bugos_ui.K))
klopt([look[1:] for look in (_low708, *_large708)] == [("Vertical", True, True), ("", True, True), ("Vertical", True, True)],
      f"B708: ... and in a low window, or with large letters, you can scroll to its end ({_low708}, {_large708})")

# B715: with Files open, the headings of the list and the lines between the columns kept the colours of the theme before.
_same715 = {}
for _dark715, _contrast715 in ((True, ""), (False, ""), (False, "desert"), (True, "aquatic")):
    for _mode715 in ("details", "kolommen"):
        _seen715 = []
        for _before715 in (True, False):        # open while the theme changes, and opened after it
            if _before715:
                bugos_ui.zet_thema(not _dark715, app, contrast="")
            w = b.Bestanden(_d708, None)
            w.resize(940, 500)
            w.show()
            w.zet_weergave(_mode715)
            _until479(lambda: w.sorteer.rowCount(w.weergave().rootIndex()) == 2)
            _settle()
            bugos_ui.zet_thema(_dark715, app, contrast=_contrast715)
            _settle()
            _seen715.append(w.weergave().grab().toImage())
            w.close()
        _same715[f"{_mode715}, {_contrast715 or ('dark' if _dark715 else 'light')}"] = _seen715[0] == _seen715[1]
bugos_ui.zet_thema(False, app, contrast="")
klopt(len(_same715) == 8 and all(_same715.values()),
      f"B715: the list and the columns follow a change of theme while Files is open ({_same715})")

# B732: the bar with Copy, Cut, Rename and Delete lay over the last files, also over the one that you had just clicked. It is above the files now, and
# always there: what you click stays where it is, and the files keep all their room.
_d732 = TMP / "B732"
_d732.mkdir()
for _n732 in range(60):
    (_d732 / f"{_n732 + 10}.txt").write_text("x")


def _over732(mode: str) -> tuple:
    """Click the last file that you see: is it chosen, is it still there, and is the bar above the files?"""
    w = b.Bestanden(_d732, None)
    w.setMinimumHeight(0)
    w.resize(940, 420)
    w.show()
    w.zet_weergave(mode)
    _until479(lambda: w.sorteer.rowCount(w.weergave().rootIndex()) == 60)
    _settle()
    view = w.kolommen.open_columns()[0] if mode == "kolommen" else w.weergave()
    rows = [view.model().index(row, 0, view.rootIndex()) for row in range(60)]
    clicked = [at for at in rows if view.viewport().rect().contains(view.visualRect(at))][-1]
    before = view.visualRect(clicked), view.viewport().height(), w.stapel.geometry()
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view.visualRect(clicked).topLeft() + QPoint(40, 12))
    _settle()
    chosen = [p.name for p in w.gekozen()] == [Path(clicked.data(PAD_ROL)).name]
    stays = before == (view.visualRect(clicked), view.viewport().height(), w.stapel.geometry())
    above = w.commands.mapTo(w, QPoint(0, w.commands.height())).y() <= w.stapel.mapTo(w, QPoint(0, 0)).y() and w.commands.isVisible()
    w.close()
    return chosen, stays, above


_over = {mode: _over732(mode) for mode in ("tegels", "details", "kolommen")}
klopt(set(_over.values()) == {(True, True, True)}, f"B732: the bar is above the files, and what you click stays where it is ({_over})")

# B728: a hidden folder where you had been stayed in the list of the folder above it, and Ctrl+H did not hide it any more. In the columns Ctrl+H
# in such a folder took you to the top of the computer, "/", and with a network drive there was a KeyError. And lost+found, that Files leaves out at the
# top of a drive, was in the list when you came back there.
_d728 = TMP / "B728"
for _n728 in (".secret/deep", ".other", "Trip", "lost+found"):
    (_d728 / _n728).mkdir(parents=True)
(_d728 / ".note").write_text("")
_drive728 = SilentDrive(TMP / "B728 nas", TMP / "B728 proc")


def _visit728(mode: str) -> tuple:
    w = b.Bestanden(_d728, None)
    w.show()
    w.zet_weergave(mode)

    def names() -> list[str]:
        at = w.sorteer.mapFromSource(w.model.index(str(_d728)))
        return [w.sorteer.index(row, 0, at).data() for row in range(w.sorteer.rowCount(at))]

    def after(do, *want: str) -> list[str] | str:
        do()
        return "ok" if _until479(lambda: names() == list(want), 1500) else names()

    def go(folder: Path) -> None:
        w.ga_naar(folder)
        _settle(20)

    def columns() -> list[str]:
        return [Path(k.rootIndex().data(PAD_ROL) or "/").name for k in w.kolommen.open_columns()]

    def click(name: str) -> None:
        w.kolommen.setCurrentIndex(w.sorteer.mapFromSource(w.model.index(str(_d728 / name))))
        _until479(lambda: columns() == ["B728", name] and not w.kolommen.sliding.isActive(), 1500)

    def type_path(path: Path) -> None:
        w.start_path_edit()
        w.pad_invoer.setText(str(path))
        w.finish_path_edit()
        _until479(lambda: w.gekozen() == [path], 1500)

    begin = after(lambda: None, "Trip")
    go(_d728 / ".secret" / "deep")
    back = [after(lambda: go(_d728), "Trip"), after(w.wissel_verborgen, ".other", ".secret", "lost+found", "Trip", ".note"), after(w.wissel_verborgen, "Trip")]
    # A hidden file that you ask for by name is there, and chosen, until you go somewhere else or press Ctrl+H twice.
    named = [after(lambda: type_path(_d728 / ".note"), "Trip", ".note"), [p.name for p in w.gekozen()],
             after(lambda: (w.wissel_verborgen(), w.wissel_verborgen()), "Trip")]
    in_there = []
    if mode == "kolommen":
        w.wissel_verborgen()
        click(".secret")
        # Ctrl+H while you are in there: you stay where you are, and it goes when you go somewhere else.
        in_there = [after(w.wissel_verborgen, ".secret", "Trip"), Path(w.kolommen.currentIndex().data(PAD_ROL) or "/").name, columns(),
                    after(lambda: click("Trip"), "Trip")]
    w.close()
    return begin, back, named, in_there


_op.ismount = lambda p, _e=_echt_ismount: str(p) == str(_d728) or _e(p)
_visits728 = {}
for _who728 in ("Qt reads", "Files reads"):   # (Files reads itself when there is a network drive)
    if _who728 == "Files reads":
        _drive728.start()
        _drive728.mount()
        _drive728.on.set()
    for _mode728 in ("tegels", "details", "kolommen"):
        _visits728[_who728, _mode728] = _visit728(_mode728)
_drive728.stop()
_op.ismount = _echt_ismount
_wrong728 = {who: seen for who, seen in _visits728.items()
             if seen != ("ok", ["ok"] * 3, ["ok", [".note"], "ok"], ["ok", ".secret", ["B728", ".secret"], "ok"] if who[1] == "kolommen" else [])}
klopt(len(_visits728) == 6 and not _wrong728, f"B728: a hidden folder is only in the list while you are in it, or with Ctrl+H ({_wrong728 or 'all six'})")

# B727: another program gave the folder that is open another name, or threw it away, and Files went on showing the files that had been in it (with a
# network drive "This folder is empty"). And it did not see that another folder has its name now.
_d727 = TMP / "B727"


def _away727(do, want: tuple) -> tuple:
    _sh.rmtree(_d727, ignore_errors=True)
    (_d727 / "Trip" / "Rome").mkdir(parents=True)
    (_d727 / "Trip" / "Rome" / "old.txt").write_text("x")
    w = b.Bestanden(_d727 / "Trip" / "Rome", None)
    w.show()

    def names() -> list[str]:
        root = w.lijst.rootIndex()
        return [w.sorteer.index(row, 0, root).data() for row in range(w.sorteer.rowCount(root))]

    def seen() -> tuple:
        return w.huidig.name, names(), w.melding.tekst.text() if w.melding.isVisible() else ""

    _until479(lambda: names() == ["old.txt"])
    do()
    _until479(lambda: seen() == want, 6000)
    look = seen()
    w.close()
    return look


def _swap727() -> None:
    """Another folder gets its name."""
    (_d727 / "next").mkdir()
    (_d727 / "next" / "new.txt").write_text("x")
    (_d727 / "Trip" / "Rome").rename(_d727 / "old")
    (_d727 / "next").rename(_d727 / "Trip" / "Rome")


_says727 = "De map 'Rome' bestaat niet (meer)."
_ways727 = {   # what another program does, and where you are then
    "renamed": (lambda: (_d727 / "Trip" / "Rome").rename(_d727 / "Trip" / "Milan"), ("Trip", ["Milan"], _says727)),
    "deleted": (lambda: _sh.rmtree(_d727 / "Trip" / "Rome"), ("Trip", [], _says727)),
    "the one above it renamed": (lambda: (_d727 / "Trip").rename(_d727 / "Travel"), ("B727", ["Travel"], _says727)),
    "another one with its name": (_swap727, ("Rome", ["new.txt"], "")),
}
_drive727, _seen727 = SilentDrive(TMP / "B727 nas", TMP / "B727 proc"), {}
for _who727 in ("Qt reads", "Files reads"):
    if _who727 == "Files reads":
        _drive727.start()
        _drive727.mount()
        _drive727.on.set()
    for _what727, (_do727, _want727) in _ways727.items():
        _look727 = _away727(_do727, _want727)
        if _look727 != _want727:
            _seen727[_who727, _what727] = _look727
klopt(not _seen727, f"B727: the folder that is open goes away: you are in the nearest one above it, and Files says why ({_seen727 or 'all eight'})")
# On a drive that only does not answer you stay where you are; and a program that writes the folder anew takes it away for a moment.
(TMP / "B727 nas" / "Rome").mkdir(parents=True)
(TMP / "B727 nas" / "Rome" / "old.txt").write_text("x")
_w727 = b.Bestanden(TMP / "B727 nas" / "Rome", None)
_w727.show()
_until479(lambda: _w727.sorteer.rowCount(_w727.lijst.rootIndex()) == 1)
_drive727.on.clear()
_until479(lambda: False, 4000)
_stays727 = [_w727.huidig.name, _w727.sorteer.rowCount(_w727.lijst.rootIndex())]
_drive727.error = _errno.EHOSTDOWN
_drive727.on.set()
_until479(lambda: False, 4000)
_stays727 += [_w727.huidig.name]
_w727.close()
_drive727.error = 0
_drive727.stop()
_moment727 = _away727(lambda: (_sh.rmtree(_d727 / "Trip" / "Rome"), _settle(), (_d727 / "Trip" / "Rome").mkdir(),
                               (_d727 / "Trip" / "Rome" / "new.txt").write_text("x")), ("Rome", ["new.txt"], ""))
klopt(_stays727 == ["Rome", 1, "Rome"] and _moment727 == ("Rome", ["new.txt"], ""),
      f"B727: ... but not when its drive is only silent, or when it is written anew ({_stays727}, {_moment727})")

# B720: Files opened with the keyboard in the sidebar, so the arrows and the first letter of a name did nothing. And the first arrow key chooses the
# first file, not the second.
_d720, _seen720 = TMP / "B720", {}
for _name720 in ("Art", "Books", "Cats"):
    (_d720 / _name720).mkdir(parents=True)
for _mode720 in ("tegels", "details", "kolommen", "the trash"):
    _fv.bewaar_weergave(_mode720 if _mode720 != "the trash" else "tegels")
    _w720 = b.Bestanden(_d720, None)
    if _mode720 == "the trash":
        _w720.open_prullenbak(geschiedenis=False)
    _w720.show()
    _w720.activateWindow()
    _until479(lambda: _w720.isActiveWindow() and _w720.sorteer.rowCount(_w720.lijst.rootIndex()) == 3, 2000)
    _seen720[_mode720] = [_w720.weergave().isAncestorOf(QApplication.focusWidget()) or _w720.weergave() is QApplication.focusWidget()]
    for _key720 in (Qt.Key.Key_Down, Qt.Key.Key_End) if _mode720 != "the trash" else ():
        _w720.weergave().selectionModel().clear()
        QTest.keyClick(_w720.windowHandle(), _key720)
        _seen720[_mode720] += [p.name for p in _w720.gekozen()]
    _w720.close()
_fv.bewaar_weergave("tegels")
klopt(_seen720 == {"tegels": [True, "Art", "Cats"], "details": [True, "Art", "Cats"], "kolommen": [True, "Art", "Cats"], "the trash": [True]},
      f"B720: when Files opens the keyboard is in the files, in every view and in the trash ({_seen720})")

# B729: in the columns, what you made or pasted went to the first folder and not to the one in the path at the top. Also Ctrl+L, a new window and the line
# at the bottom were about the first one. The menu of an empty spot is about the column that you click in.
_d729 = TMP / "B729"
_opened729 = []


def _columns729(do) -> object:
    """What this does in a window with 'Books' open, and 'Old' in the column next to it."""
    _sh.rmtree(_d729, ignore_errors=True)
    (_d729 / "Books" / "Old").mkdir(parents=True)
    (_d729 / "Books" / "bread.txt").write_text("x")
    w = b.Bestanden(_d729, None)
    w.vraag_tekst = lambda *_a, **_k: "New"
    w.resize(1200, 700)
    w.show()
    for folder in (_d729 / "Books", _d729 / "Books" / "Old"):
        _until479(lambda: (w.selecteer(folder), w.gekozen() == [folder])[1])
    _until479(lambda: not w.kolommen.sliding.isActive() and len(w.kolommen.open_columns()) == 3)
    before = set(_d729.rglob("*"))
    seen = do(w)
    if seen is None:
        _until479(lambda: set(_d729.rglob("*")) != before)
        _wait_job()
        seen = [str(p.relative_to(_d729)) for p in set(_d729.rglob("*")) - before]
        _until479(lambda: w.gekozen() == [_d729 / seen[0]], 1500)
        seen += [p.name for p in w.gekozen()]
    w.close()
    return seen


def _menu729(w, number: int) -> None:
    spot = w.kolommen.open_columns()[number].viewport()
    menu = w.maak_menu(spot.mapTo(w.kolommen.viewport(), QPoint(40, spot.height() - 60)))
    next(a for a in menu.actions() if a.text() == "Nieuwe map").trigger()


def _paste729(w) -> None:
    data = _QMDmv()
    data.setUrls([_QUmv.fromLocalFile(str(_d729 / "Books" / "bread.txt"))])
    QApplication.clipboard().setMimeData(data)
    w.plak()


def _typed729(w) -> str:
    w.start_path_edit()
    return str(Path(w.pad_invoer.text()).relative_to(_d729))


def _window729(w) -> str:
    import bugos_files_tabs
    before, bugos_files_tabs.start = bugos_files_tabs.start, lambda *command: _opened729.append(command) or True
    w.nieuw_venster()
    bugos_files_tabs.start = before
    return str(Path(_opened729[-1][1]).relative_to(_d729))


_fv.bewaar_weergave("kolommen")
_seen729 = {name: _columns729(do) for name, do in {
    "new folder": lambda w: w.nieuwe_map(), "new text file": lambda w: w.nieuw_tekstbestand(), "paste": _paste729,
    "menu of the first column": lambda w: _menu729(w, 0), "menu of the second column": lambda w: _menu729(w, 1), "Ctrl+L": _typed729,
    "new window": _window729, "the line at the bottom": lambda w: w.status.text()}.items()}
QApplication.clipboard().clear()   # (Qt deletes what is on it after Python has ended)
_fv.bewaar_weergave("tegels")
klopt(_seen729 == {"new folder": ["Books/Old/New", "New"], "new text file": ["Books/Old/New.txt", "New.txt"], "paste": ["Books/Old/bread.txt", "Old"],
                   "menu of the first column": ["New", "New"], "menu of the second column": ["Books/New", "New"], "Ctrl+L": "Books/Old",
                   "new window": "Books/Old", "the line at the bottom": "2 items  ·  1 gekozen"},
      f"B729: in the columns everything is about the folder in the path at the top, and a menu about its own column ({_seen729})")

# B730: a file with another name was no longer chosen, so F2 or Delete right after it did nothing. In every view, read by Qt and by Files itself.
_d730, _seen730 = TMP / "B730", {}
_drive730 = SilentDrive(TMP / "B730 nas", TMP / "B730 proc")
for _who730 in ("Qt reads", "Files reads"):
    if _who730 == "Files reads":
        _drive730.start()
        _drive730.mount()
        _drive730.on.set()
    for _mode730 in ("tegels", "details", "kolommen"):
        _sh.rmtree(_d730, ignore_errors=True)
        (_d730 / "Trip").mkdir(parents=True)
        for _name730 in ("a.txt", "b.txt", "c.txt"):
            (_d730 / "Trip" / _name730).write_text("x")
        _fv.bewaar_weergave(_mode730)
        _w730 = b.Bestanden(_d730 if _mode730 == "kolommen" else _d730 / "Trip", None)
        _w730.show()
        if _mode730 == "kolommen":
            _until479(lambda: (_w730.selecteer(_d730 / "Trip"), _w730.gekozen() == [_d730 / "Trip"])[1])
        _until479(lambda: _w730.sorteer.rowCount(_w730.sorteer.mapFromSource(_w730.model.index(str(_d730 / "Trip")))) == 3)
        _until479(lambda: (_w730.selecteer(_d730 / "Trip" / "b.txt"), [p.name for p in _w730.gekozen()] == ["b.txt"])[1])
        _seen730[_who730, _mode730] = []
        for _new730 in ("z.txt", "a new name.txt"):
            _w730.vraag_tekst = lambda *_a, _new=_new730, **_k: _new
            _w730.hernoem()
            _until479(lambda: _w730.model.index(str(_d730 / "Trip" / "b.txt")).data() is None and
                      [p.name for p in _w730.gekozen()] == [_new730], 2500)
            _seen730[_who730, _mode730].append([p.name for p in _w730.gekozen()])
        if _mode730 != "kolommen":   # you go up while Files still looks for it: nothing may be chosen that you do not see
            _w730.ga_naar(_d730)
            _until479(lambda: _w730.sorteer.rowCount(_w730.lijst.rootIndex()) == 1)
            _w730.choose_soon(_d730 / "Trip" / "a new name.txt", 0)
            _seen730[_who730, _mode730] += _w730.gekozen()
        _w730.close()
_drive730.stop()
_fv.bewaar_weergave("tegels")
klopt(all(x == [["z.txt"], ["a new name.txt"]] for x in _seen730.values()),
      f"B730: what you gave another name stays chosen, in every view, and nothing in a folder that you left ({_seen730})")

# B742: "Show in folder" of a browser chose the file while the folder was still being read, and the files that came after it pushed it off the screen.
_d742, _seen742 = TMP / "B742", {}
_d742.mkdir()
for _i742 in range(300):
    (_d742 / f"file {_i742:03}.txt").write_text("x")
for _mode742 in ("tegels", "details", "kolommen"):
    _fv.bewaar_weergave(_mode742)
    _w742 = b.Bestanden(_d742, None)
    _w742.resize(1000, 700)
    _w742.show()
    b.kies_in_venster(_w742, [str(_d742 / "file 270.txt")])
    _until479(lambda: _w742.sorteer.rowCount(_w742.lijst.rootIndex()) == 300)
    _settle(60)
    _until479(lambda: False, 700)
    _at742 = _w742.weergave().currentIndex()
    _list742 = _w742.weergave() if _mode742 != "kolommen" else next(c for c in _w742.kolommen.open_columns() if c.rootIndex() == _at742.parent())
    _seen742[_mode742] = ([p.name for p in _w742.gekozen()], _list742.viewport().rect().contains(_list742.visualRect(_at742).center()))
    _w742.close()
_fv.bewaar_weergave("tegels")
klopt(all(x == (["file 270.txt"], True) for x in _seen742.values()), f"B742: Show in folder: the file is chosen and on the screen ({_seen742})")

# Another job waits, and the window that you close in the middle of it goes away when all names are done.
for _i479 in range(300):
    (_old_photos / _bytes479(b"foto \xe9 %d.txt" % _i479)[0]).write_text("x")
venster.ga_naar(_old_photos)
_until479(lambda: _count479() == 302)
venster.repair_names()
venster.repair_names()
_waits479, _line_away = venster.melding.tekst.text(), venster.damaged_line.isHidden()
venster.close()
_open479 = venster.isVisible()
_until479(lambda: not venster.isVisible())
klopt(_waits479.startswith("Even wachten") and _line_away and _open479 and not venster.isVisible()
      and not [n for n in os.listdir(_old_photos) if is_damaged(n)],
      f"B479: one job at a time, and the window waits for it ({_waits479!r}, {_line_away}, {_open479}, {venster.isVisible()})")
venster.hide()

venster.close()
import shutil  # noqa: E402

shutil.rmtree(TMP, ignore_errors=True)  # alleen onze eigen tijdelijke testmap
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
