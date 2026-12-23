#!/usr/bin/env python3
"""Test van de Teksteditor (bugos-teksteditor): coderingen, regeleinden, veilig bewaren, tabbladen, zoeken en
vervangen, wijzigingen van buiten en de vraag bij sluiten.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_teksteditor.py
"""
from __future__ import annotations

import contextlib
import errno
import importlib.machinery
import importlib.util
import json
import os
import random
import re
import resource
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-teksteditor-test-"))
THUIS = TMP / "thuis"
(THUIS / ".config").mkdir(parents=True)
(THUIS / "Documenten").mkdir()
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), LC_ALL="nl_NL.UTF-8", LANGUAGE="nl",
                  XDG_RUNTIME_DIR=str(TMP), BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"),
                  BUGOS_MEERDERE="1")
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_teksteditor as te  # noqa: E402
from bugos_teksteditor_session import clean_tab as ts_clean  # noqa: E402

# ------------------------------------------------------------------------------------------------ herkennen
klopt(te.herken("café\n".encode()) == ("utf-8", "café\n"), "UTF-8 gewoon")
klopt(te.herken(b"\xef\xbb\xbfhoi") == ("utf-8-bom", "hoi"), "UTF-8 met BOM (de BOM zit niet in de tekst)")
klopt(te.herken("hé".encode("utf-16-le")) == ("utf-16-le", "hé") and te.herken(b"\xff\xfe" + "hé".encode("utf-16-le"))
      == ("utf-16-le", "hé"), "UTF-16 LE ('Unicode' van Kladblok), met en zonder BOM")
klopt(te.herken(b"\xfe\xff" + "hoi".encode("utf-16-be")) == ("utf-16-be", "hoi")
      and te.herken("hallo".encode("utf-16-be")) == ("utf-16-be", "hallo"), "UTF-16 BE, met en zonder BOM")
klopt(te.herken(b"caf\xe9 \x80 10") == ("windows-1252", "café € 10"), "het oude Windows (ANSI): é en het euroteken")
for naam, data in (("nullen", b"PK\x03\x04\x00\x00abc"), ("stuurtekens", bytes(range(1, 32)) * 4 + b"\xff")):
    try:
        te.herken(data)
        klopt(False, f"geen tekst ({naam}) wordt geweigerd")
    except te.GeenTekst:
        klopt(True, f"geen tekst ({naam}) wordt geweigerd")
klopt(te.herken(b"") == ("utf-8", ""), "een leeg bestand: UTF-8")
# B444: a file with one damaged byte is still read as what it is, and that byte comes out again as it was.
_names = "Zoë, René en “François” — 10 €\n".encode()
for _data, _kind, _reads in (
        (_names * 3 + b"\xff\n", "utf-8", _names.decode() * 3 + "\udcff\n"),
        (_names[:-2], "utf-8", _names.decode()[:-2] + "\udce2\udc82"),                    # (cut off in the middle of the €)
        (b"\xef\xbb\xbfab\xffc", "utf-8-bom", "ab\udcffc"),
        (b"\x93caf\xe9\x94 \x80 10 \x81\x8d", "windows-1252", "“café” € 10 \x81\x8d"),   # (two bytes that ANSI does not know)
        (b"\xabCAF\xc9\xbb", "windows-1252", "«CAFÉ»"), (b"NESCAF\xc9\xae caf\xe9", "windows-1252", "NESCAFÉ® café")):
    klopt(te.herken(_data) == (_kind, _reads) and te.kan_coderen(_reads, _kind) and te.als_bytes(_reads, _kind, "\n") == _data,
          f"damaged: {_data[-12:]} is {_kind} ({te.herken(_data)[0]}, {te.herken(_data)[1][-12:]!r})")
klopt(not te.kan_coderen("a\udcff", "windows-1252") and not te.kan_coderen("a\udcff", "utf-16-le")
      and not te.kan_coderen("\x82", "windows-1252"), "a damaged byte does not fit in another encoding")

klopt(te.regeleinde_van("a\r\nb\r\nc\n") == "\r\n" and te.regeleinde_van("a\nb") == "\n"
      and te.regeleinde_van("a\rb\rc") == "\r" and te.regeleinde_van("geen regels") == "\n",
      "regeleinde_van: wat het meest voorkomt; geen regels: Unix")
klopt(te.naar_lf("a\r\nb\rc\n") == "a\nb\nc\n", "naar_lf: alles wordt \\n")
klopt(te.als_bytes("a\nb", "utf-8-bom", "\r\n") == b"\xef\xbb\xbfa\r\nb"
      and te.als_bytes("é", "windows-1252", "\n") == b"\xe9"
      and te.als_bytes("a", "utf-16-le", "\n") == b"\xff\xfea\x00", "als_bytes: BOM, regeleinden en codering")
klopt(not te.kan_coderen("hoi 😀", "windows-1252") and te.kan_coderen("hoi 😀", "utf-8")
      and te.kan_coderen("€", "windows-1252"), "kan_coderen: een emoji past niet in Windows-1252")

# ------------------------------------------------------------------------------------------------ bewaren
map_ = TMP / "werk"
map_.mkdir()
for codering in te.CODERINGEN:
    for einde in te.REGELEINDEN:
        p = map_ / f"rond-{codering}-{ord(einde[-1])}.txt"
        te.bewaar(p, "Één regel\nnog één\n\tmet tab €\n", codering, einde)
        g = te.lees(p)
        if (g.tekst, g.codering, g.regeleinde) != ("Één regel\nnog één\n\tmet tab €\n", codering, einde):
            klopt(False, f"heen en terug: {codering} {einde!r} gaf {g}")
            break
    else:
        continue
    break
else:
    klopt(True, "heen en terug: elke codering met elk regeleinde komt precies zo terug")

p = map_ / "geheim.txt"
p.write_text("oud")
os.chmod(p, 0o600)
te.bewaar(p, "nieuw")
klopt(p.read_text() == "nieuw" and stat.S_IMODE(p.stat().st_mode) == 0o600, "bewaren houdt de rechten (0600)")
oude_umask = os.umask(0o022)
nieuw = te.bewaar(map_ / "nieuw.txt", "x")
os.umask(oude_umask)
klopt(stat.S_IMODE(nieuw.stat().st_mode) == 0o644, "een nieuw bestand: gewone rechten (0644), niet 0600")
doel = map_ / "echt.txt"
doel.write_text("a")
link = map_ / "snelkoppeling.txt"
link.symlink_to(doel)
uit = te.bewaar(link, "b")
klopt(link.is_symlink() and doel.read_text() == "b" and uit == doel.resolve(),
      "een snelkoppeling blijft een snelkoppeling; het bestand waar hij naar wijst krijgt de tekst")
# B391: a name can be 255 bytes long, and the hidden temporary name beside it was longer than the name itself.
for _naam in ("n" * 230 + ".txt", "n" * 251 + ".txt", "日" * 83 + "ab.txt"):
    (map_ / _naam).write_text("old")
    with contextlib.suppress(OSError):
        te.bewaar(map_ / _naam, "new")
    klopt((map_ / _naam).read_text() == "new", f"B391: a file with a name of {len(os.fsencode(_naam))} bytes can be saved")
# B459: a file system that has no rights to change (a USB stick, a shared folder on another computer) can still be saved on.
(map_ / "usb.txt").write_text("old")


def _refused(*_a, **_k):
    raise PermissionError(errno.EPERM, os.strerror(errno.EPERM))


_real_chmod, os.chmod = os.chmod, _refused
_errors = []
for _naam in ("usb.txt", "usb new.txt"):
    try:
        te.bewaar(map_ / _naam, "new")
    except OSError as e:
        _errors.append(e)
os.chmod = _real_chmod
klopt(not _errors and (map_ / "usb.txt").read_text() == (map_ / "usb new.txt").read_text() == "new",
      f"saving where nobody can change rights ({_errors})")
# And in a folder where you cannot make files the text goes straight into the file. When the disk is full half-way (here: no
# file can be larger than 5,000 bytes), the old text is back.
_before = "old line\n" * 300
(map_ / "shared.txt").write_text(_before)
_real_temp, te.temp_beside = te.temp_beside, _refused
_limit = resource.getrlimit(resource.RLIMIT_FSIZE)
_results = []
for _room, _new in ((5000, "a new line\n" * 900), (_limit[0], "a new line\n" * 900), (_limit[0], "short\n")):
    sys.stdout.flush()
    resource.setrlimit(resource.RLIMIT_FSIZE, (_room, _limit[1]))
    try:
        te.bewaar(map_ / "shared.txt", _new)
        _error = 0
    except OSError as e:
        _error = e.errno
    resource.setrlimit(resource.RLIMIT_FSIZE, _limit)
    _now = (map_ / "shared.txt").read_text()
    _results.append((_error, "new" if _now == _new else "old" if _now == _before else f"damaged: {_now[:12]!r}, {len(_now)} bytes"))
te.temp_beside = _real_temp
klopt(_results == [(errno.EFBIG, "old"), (0, "new"), (0, "new")],
      f"straight into the file: the old text is back when it fails half-way; a longer and a shorter text ({_results})")


# B448: a shared folder: the file keeps its group, its rights and the people on its access list.
def _acl(*people: tuple[int, int]) -> bytes:
    """An access list: rw for the owner and the group, r for others, and these (user number, rights)."""
    nobody = 0xffffffff
    rows = [(1, 6, nobody), *((2, rights, uid) for uid, rights in people), (4, 6, nobody), (16, 6, nobody), (32, 4, nobody)]
    return struct.pack("<I", 2) + b"".join(struct.pack("<HHI", *row) for row in rows)


def _access(path: Path) -> tuple:
    """Group, rights and access list."""
    try:
        people = os.getxattr(path, "system.posix_acl_access")
    except OSError:
        people = b""
    s = path.stat()
    return s.st_gid, oct(stat.S_IMODE(s.st_mode)), people


shared = map_ / "shared folder"
shared.mkdir()
(shared / "list.txt").write_text("bread")
os.setxattr(shared / "list.txt", "system.posix_acl_access", _acl((12345, 6)))
os.setxattr(shared / "list.txt", "user.xdg.tags", b"Shopping")
_was = _access(shared / "list.txt")
te.bewaar(shared / "list.txt", "milk")
klopt(_was[2] and _access(shared / "list.txt") == _was and (shared / "list.txt").read_text() == "milk",
      f"the people on the access list still have access ({_was} -> {_access(shared / 'list.txt')})")
klopt(os.getxattr(shared / "list.txt", "user.xdg.tags") == b"Shopping", "and the tag that you gave the file is still there")
# Everything new in this folder is for somebody else too. A file that was private stays private; a new one follows the folder.
(shared / "private.txt").write_text("secret")
os.setxattr(shared, "system.posix_acl_default", _acl((12345, 6)))
_was = _access(shared / "private.txt")
te.bewaar(shared / "private.txt", "still secret")
klopt(not _was[2] and _access(shared / "private.txt") == _was, f"a private file stays private ({_access(shared / 'private.txt')})")
with open(shared / "by the system.txt", "x"):
    pass
te.bewaar(shared / "by the editor.txt", "x")
klopt(_access(shared / "by the editor.txt") == _access(shared / "by the system.txt") and _access(shared / "by the editor.txt")[2],
      f"a new file has the same access as one from another program ({_access(shared / 'by the editor.txt')})")
# A file of somebody else (as far as this test can make one): the system does not let you give a new file the same owner or
# group, so the text goes into the file itself.
_gid = next((g for g in os.getgroups() if g != os.getegid()), 12345)
(shared / "of anna.txt").write_text("bread")
try:
    os.chown(shared / "of anna.txt", 12345 if os.geteuid() == 0 else -1, _gid)
except PermissionError:
    print("skip  a file of somebody else: this user is in no second group")
else:
    _was = (shared / "of anna.txt").stat()
    _real_chown, os.chown = os.chown, _refused
    te.bewaar(shared / "of anna.txt", "milk")
    os.chown = _real_chown
    _is = (shared / "of anna.txt").stat()
    klopt((_is.st_ino, _is.st_uid, _is.st_gid, _is.st_mode) == (_was.st_ino, _was.st_uid, _was.st_gid, _was.st_mode)
          and (shared / "of anna.txt").read_text() == "milk", f"a file of somebody else stays theirs ({_was} -> {_is})")
klopt(not [q for q in shared.iterdir() if q.name.endswith(".bugos-bezig")], "no temporary files left there")
klopt(not [q for q in map_.iterdir() if q.name.endswith(".bugos-bezig")], "geen tijdelijke bestanden achtergelaten")
try:
    te.bewaar(map_ / "emoji.txt", "😀", "windows-1252")
    klopt(False, "een emoji in Windows-1252: fout, en er komt geen half bestand")
except UnicodeEncodeError:
    klopt(not (map_ / "emoji.txt").exists(), "een emoji in Windows-1252: fout, en er komt geen half bestand")
if os.geteuid() != 0:
    ro = map_ / "alleen-lezen"
    ro.mkdir()
    (ro / "a.txt").write_text("a")
    os.chmod(ro / "a.txt", 0o444)
    os.chmod(ro, 0o555)
    try:
        te.bewaar(ro / "a.txt", "b")
        klopt(False, "geen rechten: PermissionError, en het oude bestand is nog heel")
    except PermissionError as e:
        klopt((ro / "a.txt").read_text() == "a" and "Opslaan als" in te.fout_uitleg(e, saving=True),
              "geen rechten: PermissionError, en het oude bestand is nog heel")
    os.chmod(ro, 0o755)

groot = map_ / "groot.log"
groot.write_bytes(b"x" * 2048)
_oud = te.MAX_GROOTTE
te.MAX_GROOTTE = 1024
try:
    te.lees(groot)
    klopt(False, "te groot: TeGroot")
except te.TeGroot as e:
    klopt("64 MB" in te.fout_uitleg(e), "te groot: TeGroot, met uitleg")
te.MAX_GROOTTE = _oud

klopt(te.zoek_alles("Kat kat KAT", "kat") == [0, 4, 8] and te.zoek_alles("Kat kat", "kat", True) == [4]
      and te.zoek_alles("Straße STRASSE", "straße") == [0], "zoek_alles: met en zonder hoofdletters, ook met ß")
klopt(te.vervang_alles("a-a-a", "a", "bb") == ("bb-bb-bb", 3) and te.vervang_alles("x", "y", "z") == ("x", 0),
      "vervang_alles")
klopt(te.standaard_naam("\n  Boodschappen: melk/eieren?\nrest") == "Boodschappen melkeieren.txt"
      and te.standaard_naam("") == "Naamloos.txt", "standaard_naam: de eerste woorden, zonder rare tekens")

# Step 3b: the search engine (Aa, ab, .*), replacing with groups, and compare.
pat = te.zoek_patroon("kat")
klopt(te.treffers(pat, "Kat kat kater") == [(0, 3), (4, 7), (8, 11)], "find: case-insensitive by default")
klopt(te.treffers(te.zoek_patroon("kat", hoofdletters=True), "Kat kat") == [(4, 7)], "find: Aa matches case")
klopt(te.treffers(te.zoek_patroon("kat", heel_woord=True), "kat kater de kat. akat") == [(0, 3), (13, 16)],
      "find: ab matches whole words only")
klopt(te.treffers(te.zoek_patroon("a.c"), "abc a.c") == [(4, 7)], "find: without .* a dot is just a dot")
klopt(te.treffers(te.zoek_patroon(r"\d+", patroon=True), "a 12 b 345") == [(2, 4), (7, 10)], "find: .* is a pattern")
klopt(te.treffers(te.zoek_patroon("x*", patroon=True), "abc") == [], "find: empty matches do not count")
klopt(te.zoek_patroon("") is None and te.treffers(None, "abc") == [], "find: nothing to find")
_price = "10\u00a0000 10\u202f000 10 000 10000 a\\ b a\\\u00a0b"
klopt([te.treffers(te.zoek_patroon(*x), _price) for x in (("10 000",), ("10\u00a0000",), ("a\\ b",), ("10 000", False, False, True))]
      == [[(0, 6), (7, 13), (14, 20)], [(0, 6)], [(27, 31), (32, 36)], [(14, 20)]],
      "find: a space finds a no-break space too, because you see the same (B458); a no-break space and a pattern only find themselves")
try:
    te.zoek_patroon("(", patroon=True)
    klopt(False, "find: an invalid pattern raises re.error")
except te.re.error:
    klopt(True, "find: an invalid pattern raises re.error")
klopt(te.zoek_patroon("(", patroon=False) is not None, "find: '(' without .* is fine")
# B445: a pattern that Python cannot even make (a number that is too large, too deep) is not valid either.
for _bad in ("a{99999999999}", "(" * 2000 + ")" * 2000):
    try:
        te.zoek_patroon(_bad, patroon=True)
        klopt(False, f"find: {_bad[:16]} is not valid")
    except Exception as e:  # noqa: BLE001
        klopt(isinstance(e, te.re.error), f"find: {_bad[:16]} is not valid ({type(e).__name__})")
# And one that needs more time than there is, on three lines of text, stops.
_words = "the quick brown fox jumps over the lazy dog and then it goes home to sleep\n" * 3
_endless = te.zoek_patroon(r"(\w+\s?)+;", patroon=True)
signal.signal(signal.SIGALRM, signal.SIG_DFL)
_begin = time.monotonic()
try:
    with te.time_limit(_words):
        te.treffers(_endless, _words)
    klopt(False, "a pattern that never ends is stopped")
except te.TooSlow:
    klopt(time.monotonic() - _begin < 5, f"a pattern that never ends is stopped ({time.monotonic() - _begin:.1f} s)")
with te.time_limit(_words):
    _n = te.treffers(te.zoek_patroon(r"\w+$", patroon=True), _words)
klopt(len(_n) == 3 and signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0), f"one that is ready in time leaves no timer behind ({_n})")
pat = te.zoek_patroon(r"(\w+)@(\w+)", patroon=True)
klopt(te.vervang_in_tekst(pat, "jan@huis piet@werk", r"\2:\1", True) == ("huis:jan werk:piet", 2),
      "replace: groups of a pattern")
klopt(te.vervang_in_tekst(te.zoek_patroon("a.b"), "a.b axb", r"\1", False) == (r"\1 axb", 1),
      "replace: without .* the replacement is literal")
klopt(te.vervanging(pat, "x jan@huis", (2, 10), r"\2", True) == "huis", "replace one: the groups of that match")
naar_qt = te.utf16_plek("😀 kat")
klopt(naar_qt(0) == 0 and naar_qt(1) == 2 and naar_qt(2) == 3, "utf16_plek: an emoji counts twice for Qt")
oud = ["Vergadering dinsdag", "Nieuwe titelbalk laten zien.", "Tabbladen kleiner maken.", "Iconen: later."]
nieuw_ = ["Vergadering dinsdag", "Nieuwe titelbalk laten zien en testen.", "Tabbladen kleiner maken.",
          "Iconen opnieuw tekenen.", "Bestanden: zoekbalk."]
vv = te.verschillen(oud, nieuw_)
klopt([(v.soort, v.links, v.rechts) for v in vv] == [("replace", (1, 2), (1, 2)), ("replace", (3, 4), (3, 5))],
      f"compare: two changes by line ({vv})")
links_w, rechts_w = te.woord_verschillen("Nieuwe titelbalk laten zien.", "Nieuwe titelbalk laten zien en testen.")
klopt(["Nieuwe titelbalk laten zien en testen."[a:b] for a, b in rechts_w] == ["en testen"],
      f"compare: the changed words, without the spaces around them ({links_w}, {rechts_w})")
klopt(te.neem_over(oud, nieuw_, vv[0])[1] == "Nieuwe titelbalk laten zien."
      and len(te.neem_over(oud, nieuw_, vv[1])) == 4, "compare: taking a change over from the left")
klopt(te.verschillen(["a"], ["a"]) == [] and te.verschillen([], ["a"])[0].soort == "insert",
      "compare: the same text has no changes; only on the right is an insert")
# B446: large tables in which many lines come back.


def _table(lines: int, every: int) -> tuple[list[str], list[str]]:
    old = [f"{i};{i % 10};0;0" if i % 3 else "0;0;0;0" for i in range(lines)]
    return old, [row + "x" if i % every == 0 else row for i, row in enumerate(old)]


def _put_back(left: list[str], right: list[str]) -> list[str]:
    """Every change taken over from the left, the last one first."""
    for v in reversed(te.verschillen(left, right)):
        right = te.neem_over(left, right, v)
    return right


_rnd = random.Random(7)
_pairs = [([_rnd.choice(["a", "b", "é", "", "\u2028", "\udcff", "- x"]) for _ in range(_rnd.randrange(12))],
           [_rnd.choice(["a", "b", "é", "", "\u2028", "\udcff", "- x"]) for _ in range(_rnd.randrange(12))]) for _ in range(150)]
_same = [f"line {i}" for i in range(500)]
_real_path = os.environ["PATH"]
for _name, _front, _path in (("short", [], _real_path), ("long", _same, _real_path),
                             ("long, without the program diff", _same, str(TMP / "nothing here"))):
    os.environ["PATH"] = _path
    _wrong = [(a, b) for a, b in _pairs if _put_back(_front + a, _front + b) != _front + a
              or (te.verschillen(_front + a, _front + b) == []) != (a == b)]
    klopt(not _wrong, f"compare, {_name}: every change taken over from the left gives the left text ({_wrong[:1]})")
os.environ["PATH"] = _real_path
klopt(te._diff_program(["a", "b"], ["a", "c", "d"]) == [(1, 2, 1, 3)], "compare: the program diff is there, and understood")
_begin = time.monotonic()
_vv = te.verschillen(*_table(20000, 100))
klopt(len(_vv) == 200 and time.monotonic() - _begin < 5, f"compare: two tables of 20,000 lines ({len(_vv)}, {time.monotonic() - _begin:.1f} s)")
_line = '{"id": 1, "name": "a"}, ' * 20000
_begin = time.monotonic()
_parts = te.woord_verschillen(_line, _line.replace('"a"', '"other"', 7).replace('"other"', '"a"', 6))
klopt(_parts == ([(163, 164)], [(163, 168)]) and time.monotonic() - _begin < 5,
      f"compare: one word in a line of half a million characters ({_parts}, {time.monotonic() - _begin:.1f} s)")

# ------------------------------------------------------------------------------------------------ het programma
lader = importlib.machinery.SourceFileLoader("teksteditor", str(ROOT / "system_files/usr/bin/bugos-teksteditor"))
spec = importlib.util.spec_from_loader("teksteditor", lader)
ed = importlib.util.module_from_spec(spec)
lader.exec_module(ed)

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtGui import (QAccessible, QAction, QColor, QFontMetricsF, QGuiApplication, QImage, QInputMethodEvent,  # noqa: E402
                           QTextCursor)
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QDialog, QMenu, QMenuBar, QTabBar  # noqa: E402

import bugos_titlebar  # noqa: E402
import bugos_ui  # noqa: E402

app = ed.maak_app("bugos-teksteditor", "bugos-teksteditor.desktop", ["test"])
meldingen: list[str] = []
gestart: list[tuple] = []
ed.Teksteditor._fout = lambda self, kop, tekst: meldingen.append(kop)
ed.start = lambda *a: gestart.append(a)

docs = THUIS / "Documenten"
(docs / "windows.txt").write_bytes(b"regel een\r\nregel twee\r\n")
(docs / "lijst.txt").write_text("appel\npeer\nAppel\nkers appel\n")
(docs / "foto.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

w = ed.Teksteditor([str(docs / "windows.txt"), str(docs / "lijst.txt")])
w.show()
QTest.qWait(50)
klopt(w.tabs.count() == 2 and [b.naam() for b in w.bladen()] == ["windows.txt", "lijst.txt"],
      "twee bestanden bij het starten: twee tabbladen (geen leeg 'Naamloos' erbij)")
klopt(w.windowTitle() == "lijst.txt", f"the window title is the document name, without the app name ({w.windowTitle()})")
w.tabs.setCurrentIndex(0)
b1 = w.blad()
klopt(b1.regeleinde == "\r\n" and w.einde_knop.text() == "Windows (CRLF)" and w.codering_knop.text() == "UTF-8",
      "onderin: Windows-regeleinden en UTF-8")
klopt(w.plek.text() == "Regel 1, kolom 1" and w.tekens.text() == "21 tekens", f"onderin: {w.plek.text()}, {w.tekens.text()}")

w.open_paden([str(docs / "windows.txt")])
klopt(w.tabs.count() == 2, "hetzelfde bestand nog eens openen: geen tweede tabblad")
w.open_paden([str(docs / "foto.png")], melden=True)
klopt(w.tabs.count() == 2 and meldingen and "foto.png" in meldingen[-1], "een foto openen: een melding, geen tabblad")

# Typen en bewaren: de Windows-regeleinden blijven.
c = b1.textCursor()
c.movePosition(c.MoveOperation.End)
b1.setTextCursor(c)
QTest.keyClicks(b1, "drie harde spatie")
klopt(b1.document().isModified() and w.windowTitle().startswith("• windows.txt")
      and w.tab_heeft_stip(0),
      "na typen: een stip in de titel en op het tabblad")
QTest.keyClick(w, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
klopt((docs / "windows.txt").read_bytes() == "regel een\r\nregel twee\r\ndrie harde spatie".encode(),
      "Ctrl+S: bewaard met Windows-regeleinden, en de harde spatie bleef een harde spatie")
klopt(not b1.document().isModified() and not w.windowTitle().startswith("•")
      and not w.tab_heeft_stip(0) and w.bewaard.isVisible()
      and "Opgeslagen" in w.bewaard.text(), "na bewaren: geen stip meer, en even 'Opgeslagen'")
klopt(w.a_ongedaan.isEnabled() and not w.a_opnieuw.isEnabled(), "na typen: 'Ongedaan maken' kan, 'Opnieuw' nog niet")
_k0, _k1 = (w.tabs.tabButton(i, QTabBar.ButtonPosition.RightSide) for i in (0, 1))
_quiet = _k0 is not None and _k1 is not None and not _k0.isVisible() and not _k1.isVisible()
w.tabs._zet_onder(1)
klopt(_quiet and _k1.isVisible() and not _k0.isVisible() and w.tabs.tabsClosable()
      and _k1.accessibleName() == "Tabblad sluiten",
      "every tab has its × button; it shows on the tab under the mouse, the others stay quiet (design step 2)")
w.tabs._zet_onder(-1)
_sluit_gevraagd: list[int] = []
w.tabs.tabCloseRequested.disconnect(w.sluit_tab)
w.tabs.tabCloseRequested.connect(_sluit_gevraagd.append)
_k1.click()
klopt(_sluit_gevraagd == [1], "the × of a tab asks to close that tab")
w.tabs.tabCloseRequested.disconnect(_sluit_gevraagd.append)
w.tabs.tabCloseRequested.connect(w.sluit_tab)
# One title bar (design step 3b): ≡ with File, Edit and View behind it, the tabs, '+', Find. No menu bar, no tab row.
_menu_items = [a.text().replace("&", "") for a in w.app_menu.actions() if not a.isSeparator() and a.isVisible()]
klopt(not w.findChildren(QMenuBar) and w.titlebar.isVisible() and w.titlebar.tabs is w.tabs
      and w.titlebar.menu_button is w.k_menu and w.k_menu.menu_ is w.app_menu
      and [m.title() for m in (w.m_bestand, w.m_bewerken, w.m_beeld)] == ["Bestand", "Bewerken", "Beeld"]
      and _menu_items[:5] == ["Nieuw tabblad", "Openen…", "Opslaan", "Vervangen…", "Afdrukken…"]
      and _menu_items[-3:] == ["Bestand", "Bewerken", "Beeld"],
      f"≡ holds the quick items and File, Edit and View, no menu bar ({_menu_items})")
_b = w.titlebar
klopt(_b.height() == 39 and w.layout().itemAt(0).widget() is _b and _b.surface == "achter" and _b.line
      and w.tabs.mapTo(_b, w.tabs.rect().topLeft()).x() == 40 and w.plus.isVisible()
      and w.plus.mapTo(_b, w.plus.rect().topLeft()).x() == w.tabs.mapTo(_b, w.tabs.rect().topLeft()).x()
      + w.tabs.tabRect(w.tabs.count() - 1).right() + 1 + 4
      and w.k_zoek.width() == 32 and w.k_zoek.height() == 26 and w.k_zoek.isCheckable(),
      f"the bar: 38 px and a line, the tabs 4 px after ≡ (x 40), '+' 4 px after the last tab, Find 32x26 "
      f"({_b.height()}, {w.tabs.mapTo(_b, w.tabs.rect().topLeft()).x()}, {w.tabs.tabRect(w.tabs.count() - 1)}, "
      f"{w.plus.mapTo(_b, w.plus.rect().topLeft()).x()}, {w.plus.isVisible()})")
_shown: list = []
_echt_popup = QMenu.popup
QMenu.popup = lambda self, *a: _shown.append(self)
QTest.keyClick(w, Qt.Key.Key_W, Qt.KeyboardModifier.AltModifier)
QTest.keyClick(w, Qt.Key.Key_F10)
QMenu.popup = _echt_popup
klopt(_shown[:2] == [w.m_bewerken, w.app_menu], f"Alt+W opens Edit (Be&werken), F10 opens ≡ ({_shown})")
w.m_bewerken.hide()
w.app_menu.hide()
# Alt+L (Bee&ld) opens View with its first item chosen, as a menu bar does: chosen, not opened. That item is the
# Zoom submenu, and its flyout stays closed until you ask for it.
w.toon_submenu(w.m_beeld)
QTest.qWait(30)
_eerste = w.m_beeld.activeAction()
_open = [m for m in w.findChildren(QMenu) if m.isVisible()]
klopt(w.m_beeld.isVisible() and _eerste is not None and _eerste.menu() is not None and _open == [w.m_beeld]
      and w.k_menu.lit,
      f"Alt+L: View opens with Zoom chosen but its submenu closed ({[m.title() for m in _open]})")
w.m_beeld.hide()
QTest.qWait(20)
klopt(not w.k_menu.lit, "closing View lets go of ≡")
# The canvas (steps 3 and 3b) lays this bar out with its 4 px gap, also between the window buttons: 36 px apart.
_xs = [k.mapTo(w, k.rect().topLeft()).x() for k in w.titlebar.window_buttons.buttons()]
klopt(_xs[1] - _xs[0] == 36 and _xs[2] - _xs[1] == 36 and _xs[2] + 32 == w.width() - 6
      and _xs[0] - (w.k_zoek.mapTo(w, w.k_zoek.rect().topLeft()).x() + 32) == 20,
      f"window buttons 36 px apart, 20 px after Find, as in the canvas ({_xs})")
# The status line: 11.5 px text (not rounded to 12) that starts 14 px from the edge (canvas: padding 0 14).
_sf = w.plek.font()
_breed = w.plek.fontMetrics().horizontalAdvance("Regel 3, kolom 24")
_doel = QFontMetricsF(ed.fitted_font(11.5)).horizontalAdvance("Regel 3, kolom 24")
klopt(w.plek.indent() == 0 and _sf.stretch() == round(100 * 11.5 / 12) and abs(_breed - _doel) <= 1
      and w.plek.mapTo(w.status, w.plek.contentsRect().topLeft()).x() == 14,
      f"the status line: 11.5 px text from x 14 ({_breed} px wide, stretch {_sf.stretch()}, "
      f"x {w.plek.mapTo(w.status, w.plek.contentsRect().topLeft()).x()})")
klopt(w.inst["modus"] == "auto" and not w.uitgebreid(b1) and b1.eenvoudig and not b1.kantlijn.isVisible()
      and b1.viewportMargins().left() == 0 and not w.verkenner.isVisible() and not w.k_zijbalk.isVisible()
      and not w.taal_knop.isVisible() and w.einde_knop.isVisible() and w.zoom_knop.isVisible(),
      "simple mode for a .txt: no line numbers, no explorer (nor its button); line endings in the status bar")
w.zet_modus("uitgebreid")
klopt(w.uitgebreid(b1) and not b1.eenvoudig and w.k_zijbalk.isVisible() and w.taal_knop.isVisible()
      and w.stap_knop.text() == "Spaties: 4" and ed.lees_instellingen()["modus"] == "uitgebreid"
      and w.a_modus["uitgebreid"].isChecked(), "≡ > View > Extended: the code helpers too, and it is remembered")
klopt(b1.kantlijn.isVisible() and b1.kantlijn_breedte() > 0 and b1.viewportMargins().left() == b1.kantlijn_breedte(),
      "regelnummers links")
w.a_nummers.setChecked(False)
klopt(not b1.kantlijn.isVisible() and b1.viewportMargins().left() == 0 and not w.inst["regelnummers"],
      "Beeld > Regelnummers uit")
w.a_nummers.setChecked(True)
klopt(b1.kantlijn.isVisible() and not b1.document().isModified(), "en weer aan (het blad blijft 'opgeslagen')")
w.zet_modus("eenvoudig")
klopt(not b1.kantlijn.isVisible() and b1.eenvoudig and not w.k_zijbalk.isVisible(), "≡ > View > Simple")
w.zet_modus("auto")

# Zoeken en vervangen.
w.tabs.setCurrentIndex(1)
b2 = w.blad()
QTest.keyClick(w, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
klopt(w.zoekbalk.isVisible() and not w.zoekbalk.vervang_rij.isVisible(), "Ctrl+F: de zoekbalk, zonder vervangen")
klopt(w.zoekbalk.parent() is w.midden and w.zoekbalk.geometry().right() < w.midden.width()
      and w.zoekbalk.y() < 40, f"het zoekvak zweeft rechtsboven ({w.zoekbalk.geometry()})")
w.zoekbalk.veld.setText("appel")
klopt(w.zoekbalk.teller.text() == "1 van 3" and b2.textCursor().selectedText() == "appel",
      f"typen in het zoekveld: meteen de eerste ({w.zoekbalk.teller.text()})")
QTest.keyClick(w, Qt.Key.Key_F3)
QTest.keyClick(w, Qt.Key.Key_F3)
klopt(w.zoekbalk.teller.text() == "3 van 3", f"F3: de volgende ({w.zoekbalk.teller.text()})")
QTest.keyClick(w, Qt.Key.Key_F3)
klopt(w.zoekbalk.teller.text() == "1 van 3", "aan het eind: weer vanaf het begin")
w.zoekbalk.hoofdletters.setChecked(True)
klopt(w.zoekbalk.teller.text().endswith("van 2") or w.zoekbalk.teller.text() == "2 gevonden",
      f"met hoofdletters: 2 ({w.zoekbalk.teller.text()})")
w.zoekbalk.hoofdletters.setChecked(False)
w.zoekbalk.veld.setText("banaan")
klopt(w.zoekbalk.teller.text() == "Niet gevonden", "niets gevonden: dat staat er")
QTest.keyClick(w, Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)
klopt(w.zoekbalk.vervang_rij.isVisible(), "Ctrl+H: ook vervangen")
w.zoekbalk.veld.setText("appel")
w.zoekbalk.door.setText("pruim")
klopt(w.vervang_alles() == 3 and b2.tekst() == "pruim\npeer\npruim\nkers pruim\n", "alles vervangen: 3 keer")
QTest.qWait(400)
klopt(w.zoekbalk.teller.text() == "3 keer vervangen" and bugos_ui.K["fout"] not in w.zoekbalk.teller.styleSheet(),
      f"B457: how many times it was replaced stays there, not a red 'Not found' a moment later ({w.zoekbalk.teller.text()})")
QTest.keyClick(b2, Qt.Key.Key_X)
QTest.qWait(400)
klopt(w.zoekbalk.teller.text() == "Niet gevonden", f"until you type ({w.zoekbalk.teller.text()})")
b2.undo()
b2.undo()
klopt(b2.tekst() == "appel\npeer\nAppel\nkers appel\n", "één keer Ctrl+Z zet alles terug")
b2.moveCursor(b2.textCursor().MoveOperation.Start)
w.zoek()
w.vervang_een()
klopt(b2.tekst().startswith("pruim\npeer\nAppel") and b2.textCursor().selectedText() == "Appel",
      "vervangen: deze ene, en dan door naar de volgende")
w.zoekbalk.veld.setText("appel")
klopt(w.zoekbalk.teller.text().endswith("van 2"), f"before whole words: 2 ({w.zoekbalk.teller.text()})")
b2.setPlainText("kat kater\nde kat")
w.zoekbalk.veld.setText("kat")
klopt(w.zoekbalk.teller.text().endswith("van 3"), f"find kat: 3 ({w.zoekbalk.teller.text()})")
w.zoekbalk.heel_woord.setChecked(True)
klopt(w.zoekbalk.teller.text().endswith("van 2"), f"ab: whole words only, 2 ({w.zoekbalk.teller.text()})")
w.zoekbalk.heel_woord.setChecked(False)
w.zoekbalk.patroon.setChecked(True)
w.zoekbalk.veld.setText("k(at")
klopt(w.zoekbalk.teller.text() == "Ongeldig patroon" and bool(w.zoekbalk.teller.toolTip()),
      "an invalid pattern: said so, with the reason as tooltip")
w.zoekbalk.veld.setText(r"k(\w)t")
w.zoekbalk.door.setText(r"h\1nd")
klopt(w.vervang_alles() == 3 and b2.tekst() == "hand hander\nde hand", f"replace all with groups ({b2.tekst()!r})")
w.zoekbalk.patroon.setChecked(False)
b2.setPlainText("😀 kat 😀 kat")
w.zoekbalk.veld.setText("kat")
w.zoek(vanaf=0)
klopt(b2.textCursor().selectedText() == "kat" and w.zoekbalk.teller.text() == "1 van 2",
      f"find after an emoji: the right place, UTF-16 ({w.zoekbalk.teller.text()})")
w.zoek()
klopt(b2.textCursor().selectedText() == "kat" and w.zoekbalk.teller.text() == "2 van 2", "and the next one")

# B436: more matches than the find bar counts (20,000): it says "20.000+", and everything goes on past them.
_many = "".join(f"😀 regel {i} fout\n" for i in range(1, 25001))
b2.setPlainText(_many)
w.zoekbalk.veld.setText("fout")
QTest.qWait(20)
klopt(w.zoekbalk.teller.text() == "1 van 20.000+", f"25,000 matches: the counter ({w.zoekbalk.teller.text()})")


def read_out(painted) -> str:
    """What a screen reader finds in a part that the app draws itself: the item that the keyboard is at, else the part."""
    node = QAccessible.queryAccessibleInterface(painted)
    return (node.focusChild() or node).text(QAccessible.Text.Name)


def _line() -> int:
    c = b2.textCursor()
    return c.blockNumber() + 1 if c.selectedText() == "fout" else 0


c = b2.textCursor()
c.movePosition(QTextCursor.MoveOperation.End)
b2.setTextCursor(c)
_went = [(w.zoek(achteruit=True), _line()), (w.zoek(achteruit=True), _line()), (w.zoek(), _line()), (w.zoek(), _line()),
         (w.zoek(achteruit=True), _line())]
klopt(_went == [(True, 25000), (True, 24999), (True, 25000), (True, 1), (True, 25000)],
      f"from the end: back, back, on, on (from the top again), back (from the end again) ({_went})")
w.zoekbalk.door.setText("goed")
w.vervang_een()
klopt(b2.tekst().endswith("😀 regel 24999 fout\n😀 regel 25000 goed\n") and _line() == 1, "Replace works on the last one too")
_n = w.vervang_alles()
klopt(_n == 24999 and b2.tekst() == _many.replace("fout", "goed"), f"Replace all takes all of them ({_n})")
b2.undo()
klopt(b2.tekst().count("fout") == 24999, "and one Ctrl+Z brings them back")
b2.setPlainText("fout\n" * 20000)
w.zoek_bijwerken(verplaats=True)
klopt(w.zoekbalk.teller.text() == "1 van 20.000", f"exactly 20,000: no plus ({w.zoekbalk.teller.text()})")
b2.setPlainText("😀 kat en kat")
klopt(not w.zoekbalk.in_map.isVisible(), "'In folder…' only with a folder open")
b2.setPlainText("appel\npeer\nAppel\nkers appel\n")
QTest.keyClick(w, Qt.Key.Key_Escape)
klopt(not w.zoekbalk.isVisible() and not b2.extraSelections() and not w.k_zoek.isChecked(),
      "Esc: de zoekbalk weg, het oplichten ook")
w.k_zoek.click()
klopt(w.zoekbalk.isVisible() and w.k_zoek.isChecked(), "the magnifier opens the find panel")
w.k_zoek.click()
klopt(not w.zoekbalk.isVisible(), "and closes it again")

# Zoom en de instellingen.
w.zet_zoom(900)
klopt(w.inst["zoom"] == 500 and w.zoom_knop.text() == "500 %", "zoom: hooguit 500 %")
w.zet_zoom(-5)
klopt(w.inst["zoom"] == 10, "zoom: minstens 10 %")
w.zet_zoom(100)
w.a_terugloop.setChecked(False)
klopt(b2.lineWrapMode() == b2.LineWrapMode.NoWrap and ed.lees_instellingen()["terugloop"] is False,
      "lange regels afbreken uit: geldt meteen en wordt onthouden")
w.a_terugloop.setChecked(True)
ed.INSTELLINGEN.write_text('{"zoom": true, "terugloop": "ja", "statusbalk": false}')
klopt(ed.lees_instellingen() == {"terugloop": True, "vaste_breedte": False, "zoom": 100, "statusbalk": False,
                                 "regelnummers": True, "minikaart": True, "zijbalk": True, "map": "",
                                 "modus": "auto", "open_in": "tab", "on_start": "continue", "font_family": "",
                                 "font_style": "", "font_size": 0, "recent": []},
      "rare instellingen: de gewone waarden")
ed.INSTELLINGEN.write_text('{"zoom": 9000}')
klopt(ed.lees_instellingen()["zoom"] == 500, "een te grote zoom in het bestand: 500 %")

# Codering: een emoji in Windows-1252.
w.nieuw()
b3 = w.blad()
klopt(w.tabs.count() == 3 and b3.naam() == "Naamloos", "Ctrl+N: een nieuw, naamloos tabblad")
b3.setPlainText("Hoi 😀")
w.zet_codering("windows-1252")
klopt(w.codering_knop.text() == "Windows-1252 (ANSI)", "de codering kiezen: onderin te zien")
vragen: list[str] = []
ed.vraag_ja = lambda _o, kop, *_r: vragen.append(kop) or True
klopt(w._schrijf(b3, docs / "emoji.txt") and vragen == ["Als UTF-8 opslaan?"]
      and (docs / "emoji.txt").read_text(encoding="utf-8") == "Hoi 😀" and b3.codering == "utf-8"
      and b3.naam() == "emoji.txt", "een emoji in Windows-1252: eerst de vraag, dan als UTF-8")

# Een nieuw bestand bij het starten (bestaat nog niet): een leeg blad met die naam; bewaren maakt het.
w.open_paden([str(docs / "nieuw.md")])
klopt(w.blad().naam() == "nieuw.md" and not (docs / "nieuw.md").exists(), "een bestand dat er nog niet is: leeg blad")
w.blad().insertPlainText("# Kop\n")
klopt(w.opslaan() and (docs / "nieuw.md").read_text() == "# Kop\n", "opslaan maakt het bestand")
w.open_paden([str(TMP / "bestaat" / "niet" / "x.txt")], melden=True)
klopt(w.blad().naam() == "nieuw.md", "een map die er niet is: geen tabblad")

# Van buiten veranderd.
w.tabs.setCurrentIndex(0)
(docs / "windows.txt").write_bytes(b"door een ander\r\n")
os.utime(docs / "windows.txt", ns=(1, 1))
w._bekijk_buiten(str(docs / "windows.txt"))
klopt(b1.tekst() == "door een ander\n" and not w.banner_rand.isVisible(),
      "van buiten veranderd, zelf niets veranderd: stil opnieuw geladen")
b1.insertPlainText("mijn werk ")
(docs / "windows.txt").write_bytes(b"weer anders\r\n")
w._bekijk_buiten(str(docs / "windows.txt"))
klopt(b1.buiten_veranderd and w.banner_rand.isVisible() and "mijn werk" in b1.tekst(),
      "van buiten veranderd terwijl jij ook bezig bent: een balk met de keus, jouw werk blijft")
w.negeer_buiten()
klopt(not w.banner_rand.isVisible() and "mijn werk" in b1.tekst(), "'Mijn versie houden'")
(docs / "windows.txt").write_bytes(b"nog eens\r\n")
w._bekijk_buiten(str(docs / "windows.txt"))
w.herlaad_buiten()
klopt(b1.tekst() == "nog eens\n" and not b1.document().isModified() and not w.banner_rand.isVisible(),
      "'Opnieuw laden'")
w.opslaan(b1)
w._bekijk_buiten(str(docs / "windows.txt"))
klopt(not w.banner_rand.isVisible(), "je eigen opslag telt niet als 'van buiten'")

# B432: Save and Save all never write over what another program changed without asking, also when nothing told the editor
# about it (a folder on another computer). The tabs here do not follow their files, like in such a folder.
_team = docs / "samen"
_team.mkdir()
for _n in "abc":
    (_team / f"{_n}.txt").write_text(f"{_n}\n")
s1 = ed.Teksteditor([str(_team / f"{_n}.txt") for _n in "abc"])
s1.show()
s1.wachter.blockSignals(True)
_ta, _tb, _tc = s1.bladen()
_asked: list[tuple] = []
_reply: list = [QDialog.DialogCode.Rejected]


def _question(self):
    _asked.append((self.windowTitle(), [k.text() for k in self.findChildren(ed.Knop) if not k.isHidden()],
                   next((k.text() for k in self.findChildren(ed.Knop) if k.isDefault()), "")))
    return _reply[0]


_real_exec = ed.VraagDialoog.exec
ed.VraagDialoog.exec = _question


def _elsewhere(name: str, text: str) -> None:
    (_team / name).write_text(text)
    os.utime(_team / name, ns=(7, len(_asked) + 7))


def _mine(blad, text: str = "mijn ") -> None:
    blad.moveCursor(QTextCursor.MoveOperation.Start)
    blad.insertPlainText(text)


_mine(_tb)
_elsewhere("b.txt", "van een ander\n")
klopt(not s1.opslaan(_tb) and (_team / "b.txt").read_text() == "van een ander\n" and _tb.document().isModified()
      and [x[0] for x in _asked] == ["'b.txt' overschrijven?"],
      f"Save: another program changed the file: a question first, Cancel writes nothing ({_asked})")
klopt(bool(_asked) and sorted(_asked[0][1]) == ["Annuleren", "Opslaan als…", "Overschrijven"] and _asked[0][2] == "Annuleren",
      f"Overwrite, Save as and Cancel, and Enter is Cancel ({_asked})")
_mine(_ta)
_mine(_tc)
_asked.clear()
s1.alles_opslaan()
klopt((_team / "a.txt").read_text() == "mijn a\n" and (_team / "c.txt").read_text() == "mijn c\n"
      and (_team / "b.txt").read_text() == "van een ander\n" and [x[0] for x in _asked] == ["'b.txt' overschrijven?"],
      f"Save all: the same question for that file only, the others are saved ({_asked})")
klopt(s1.blad() is _tb and s1.banner_rand.isVisible(), "and that file is in front, with the bar: reload or keep yours")
_asked.clear()
_reply[0] = QDialog.DialogCode.Accepted
klopt(s1.opslaan(_tb) and (_team / "b.txt").read_text() == "mijn b\n" and len(_asked) == 1
      and not s1.banner_rand.isVisible(), f"Overwrite writes it, and the bar is gone ({_asked})")
_asked.clear()
_mine(_tb)
os.utime(_team / "b.txt", ns=(9, 9))
klopt(s1.opslaan(_tb) and not _asked and (_team / "b.txt").read_text() == "mijn mijn b\n",
      f"only the time of the file changed: no question ({_asked})")
_mine(_tb)
os.utime(_team / "b.txt", ns=(11, 11))
s1._bekijk_buiten(str(_team / "b.txt"))
klopt(not s1.banner_rand.isVisible(), "and no bar either")
_elsewhere("b.txt", "weer van een ander\n")
s1._bekijk_buiten(str(_team / "b.txt"))
klopt(s1.banner_rand.isVisible(), "(a real change does show the bar)")
s1.negeer_buiten()
os.utime(_team / "b.txt", ns=(13, 13))
klopt(s1.opslaan(_tb) and not _asked, f"after 'Keep my version' the same change does not ask again ({_asked})")
import bugos_kiezer  # noqa: E402

_mine(_tc)
_elsewhere("c.txt", "van een ander\n")
_reply[0] = 2                                                            # the third button: Save as…
_real_chooser, bugos_kiezer.bewaar_als = bugos_kiezer.bewaar_als, lambda *_a, **_k: str(_team / "c van mij.txt")
klopt(s1.opslaan(_tc) and (_team / "c.txt").read_text() == "van een ander\n"
      and (_team / "c van mij.txt").read_text() == "mijn mijn c\n" and _tc.pad.name == "c van mij.txt",
      f"Save as… keeps both versions ({_asked})")
bugos_kiezer.bewaar_als = _real_chooser
_reply[0] = QDialog.DialogCode.Rejected

# B442: Save as, with the real file chooser: the name you see (or type) is the name of the file.
_copies = _team / "copies"
_copies.mkdir()


def _save_as(source: str, typed: str = "") -> str:
    """Save as for that file (or a new text), with that name typed: what the file is called."""
    tab = s1.open_bestand(_team / source) if source else s1.nieuw()
    if not source:
        tab.insertPlainText("tekst")

    def press_save() -> None:
        chooser = ed.QApplication.activeModalWidget()
        if chooser is None or not hasattr(chooser, "naam"):
            QTimer.singleShot(30, press_save)
            return
        chooser.ga_naar(_copies)
        if typed:
            chooser.naam.setText(typed)
        chooser.ja.click()

    QTimer.singleShot(0, press_save)
    s1.opslaan_als(tab)
    name = tab.pad.name if tab.pad else ""
    tab.document().setModified(False)
    s1.sluit_blad(tab)
    return name


for _name in ("notes.md", "script.py", "Makefile", "plain.txt"):
    (_team / _name).write_text("tekst\n")
_saved = [_save_as(x) for x in ("notes.md", "script.py", "Makefile", "plain.txt")]
klopt(_saved == ["notes.md", "script.py", "Makefile", "plain.txt"], f"Save as keeps the name it proposes ({_saved})")
_saved = [_save_as("", x) for x in ("todo.py", ".gitignore", "todo", "Version 1.2")]
klopt(_saved == ["todo.py", ".gitignore", "todo.txt", "Version 1.2.txt"],
      f"a new text: .txt only behind a name without an ending ({_saved})")
_saved = [_save_as("Makefile", "Makefile.old"), _save_as("Makefile", "rules"), _save_as("plain.txt", "second")]
klopt(_saved == ["Makefile.old", "rules", "second.txt"], f"another name: only a text file (.txt) gets .txt ({_saved})")

# B443: the characters that a sheet of Qt keeps for itself (U+2028, U+2029, U+FDD0 and U+FDD1) come back out of it as they
# were in the file. U+FDD2 is what stands for one of them, unless the file has that itself.
_odd = '{"titel": "een\u2028twee\u2029drie\ufdd0vier\ufdd1vijf\ufdd2zes\U0001f600"}\nregel twee\n'
(_team / "odd.json").write_bytes(_odd.encode())


def _with_space(tab) -> bytes:
    """What is in the file after a space at the end and Save."""
    tab.moveCursor(QTextCursor.MoveOperation.End)
    tab.insertPlainText(" ")
    s1.opslaan(tab)
    return tab.pad.read_bytes()


_to = s1.open_bestand(_team / "odd.json")
klopt(_to.blockCount() == 3 and _to.tekst() == _odd, f"U+2028 and U+2029 are not the end of a line ({_to.tekst()!r})")
_new = _with_space(_to)
klopt(_new == (_odd + " ").encode(), f"saved: only the space is new ({_new!r})")
_to.insertPlainText("x")
_entry = _to.session_entry(ed.keeper().folder)
_back = s1.herstel_tab({**_entry, "digest": _to.digest})
klopt(_back.tekst() == _odd + " x" and _with_space(_back) == (_odd + " x ").encode(), f"back in a session: too ({_back.tekst()!r})")
_back.document().setModified(False)
s1.sluit_blad(_back)
_to.document().setModified(False)
_elsewhere("odd.json", "een\u2029\ue000\n")
s1._bekijk_buiten(str(_team / "odd.json"))
klopt(_to.tekst() == "een\u2029\ue000\n", f"loaded again: too ({_to.tekst()!r})")
_to.undo()
klopt(_to.tekst() == _odd + " x", f"and undo of that ({_to.tekst()!r})")
_to.document().setModified(False)
s1.sluit_blad(_to)

# B444: one damaged byte: the file is UTF-8 all the same, a line in the bar says so, and the byte is still there after a save.
_damaged = _names * 3 + b"einde \xff\n"
_line = "Sommige tekens in dit bestand zijn beschadigd."


def _bar() -> tuple:
    return s1.banner_rand.isVisible() and s1.banner.tekst.text(), s1.herlaad.isVisible() or s1.negeer.isVisible()


(_team / "damaged.txt").write_bytes(_damaged)
_td = s1.open_bestand(_team / "damaged.txt")
klopt(_td.codering == "utf-8" and _td.tekst().startswith("Zoë, René") and _bar() == (_line, False),
      f"it reads as it should, and the bar says what is wrong, without buttons ({_td.codering}, {_bar()})")
_real_ask, ed.vraag_ja = ed.vraag_ja, lambda *a, **_k: _asked.append(a[1]) or True
_asked.clear()
_td.moveCursor(QTextCursor.MoveOperation.End)
_td.insertPlainText("één 😀")
s1.opslaan(_td)
klopt(_td.pad.read_bytes() == _damaged + "één 😀".encode() and not _asked and _bar() == (_line, False),
      f"saved without a question, and the rest is as it was ({_td.pad.read_bytes()[-14:]}, {_asked}, {_bar()})")
_td.insertPlainText("!")
_elsewhere("damaged.txt", "van een ander\n")
s1._bekijk_buiten(str(_td.pad))
klopt("ander programma" in _bar()[0] and _bar()[1], f"changed by another program: that comes first, with its buttons ({_bar()})")
s1.negeer_buiten()
klopt(_bar() == (_line, False), f"after 'Keep my version' the line is back ({_bar()})")
s1.opslaan(_td)
_back = s1.herstel_tab({**_td.session_entry(ed.keeper().folder), "buffer": False})
klopt(_back.tekst() == _td.tekst() and _bar() == (_line, False), f"in the next session too ({_bar()})")
s1.sluit_blad(_back)
s1.tabs.setCurrentIndex(s1.bladen().index(_td))
c = _td.textCursor()
c.setPosition(_td.tekst().index("\udcff"))
c.deleteChar()
s1.opslaan(_td)
klopt(_td.pad.read_bytes() == _names * 3 + "einde \néén 😀!".encode() and _bar() == (False, False),
      f"the damaged character taken out: the line is gone ({_bar()})")
s1.sluit_blad(_td)

# B460: Reload when the file cannot be read any more: it says why, and your text and the bar stay.
_real_fout, _said = ed.Teksteditor._fout, []
ed.Teksteditor._fout = lambda self, head, text: _said.append((head, text))
for _name in ("table.txt", "list.txt"):
    (_team / _name).write_text("een\n")
_tt = s1.open_bestand(_team / "table.txt")
_mine(_tt)
(_team / "table.txt").write_bytes(b"PK\x03\x04" + bytes(range(8)) * 99)      # (another program saved it as something else)
s1._bekijk_buiten(str(_tt.pad))
s1.herlaad.click()
klopt([x[0] for x in _said] == ["'table.txt' openen lukte niet"] and "geen tekstbestand" in _said[0][1]
      and _tt.tekst() == "mijn een\n" and _bar()[1], f"Reload says why it cannot ({_said}, {_bar()})")
_tt.document().setModified(False)
s1.sluit_blad(_tt)
_said.clear()
_tt = s1.open_bestand(_team / "list.txt")
(_team / "list.txt").write_bytes(b"PK\x03\x04" + bytes(range(8)) * 99)
s1._bekijk_buiten(str(_tt.pad))
klopt(not _said and _tt.tekst() == "een\n" and "ander programma" in str(_bar()[0]) and _bar()[1],
      f"a tab without changes, which loads by itself: the bar says that what you see is not in the file ({_said}, {_bar()})")
s1.negeer_buiten()
klopt(_tt.document().isModified() and _bar() == (False, False), "'Keep my version': that is text that is not saved yet")
_tt.document().setModified(False)
s1.sluit_blad(_tt)

# B461: a file that you may not read, and one in a folder that you may not enter: a message about opening, and no sheet that
# looks like an empty file. (These tests can run as root, who may do everything: so the system calls say no here.)
(_team / "dicht").mkdir()
for _name in ("prive.txt", "dicht/verslag.txt"):
    (_team / _name).write_text("geheim\n")
_real_stat, _real_read = os.stat, te.open if hasattr(te, "open") else open


def _refused(path):
    raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(path))


os.stat = lambda path, *a, **k: _refused(path) if str(path).endswith("dicht/verslag.txt") else _real_stat(path, *a, **k)
te.open = lambda path, *a, **k: _refused(path) if str(path).endswith("prive.txt") else _real_read(path, *a, **k)
_count = s1.tabs.count()
for _name in ("prive.txt", "dicht/verslag.txt"):
    _said.clear()
    try:
        _got = s1.open_paden([str(_team / _name)], melden=True), s1.tabs.count() - _count
    except OSError as e:
        _got = repr(e)
    klopt(_got == (0, 0) and _said == [(f"'{Path(_name).name}' openen lukte niet", "Je hebt geen toestemming om dit bestand te openen.")],
          f"{_name}: no permission, and no sheet ({_got}, {_said})")
_said.clear()
s1.tweede_start([str(_team / "prive.txt")])
klopt(len(_said) == 1 and s1.tabs.count() == _count, f"a second start with such a file: only the message ({s1.tabs.count() - _count}, {_said})")
_said.clear()
klopt(not s1.vergelijk(_team / "prive.txt") and _said[0][1] == "Je hebt geen toestemming om dit bestand te openen.",
      f"comparing with it: the same ({_said})")
os.stat = _real_stat
del te.open
_said.clear()
s1.open_paden([str(_team / "a.txt" / "x.txt"), str(_team / "weg" / "x.txt")], melden=True)
klopt(s1.tabs.count() == _count and [x[1] for x in _said] == ["Het bestand is er niet (meer)."] * 2, f"no such folder: the file is not there ({_said})")
_nb = s1.open_bestand(_team / "nieuw.txt")
klopt(_nb is not None and _nb.pad == _team / "nieuw.txt" and s1.tabs.count() == _count + 1, "a name that is not there yet is still a new file")
s1.sluit_blad(_nb)
ed.Teksteditor._fout = _real_fout

# B458: no-break spaces, a damaged byte and U+2028 stay what they are, also when you copy, replace or compare. (Qt gives you the
# text with ordinary spaces and new lines in their place.)
_price = "prijs: 10\u00a0000\u202f€ voor foo\nregel\u2028twee\u2029drie \udcff foo\nfoo eind\n"
_prices = _team / "prices"
_prices.mkdir()
for _name in ("open.txt", "disk.txt", "copy.txt"):
    (_prices / _name).write_bytes(_price.encode("utf-8", "surrogateescape"))
_wp = ed.Teksteditor([str(_prices / "open.txt")])
_wp.show()
_wp.zet_map(_prices)
_tp = _wp.blad()
_clip = QGuiApplication.clipboard()
_tp.selectAll()
_tp.copy()
klopt(_clip.text() == _price.replace("\udcff", "\ufffd"), f"copy: the text as it is, � for a damaged character ({_clip.text()!r})")
_clip.clear()
_tp.cut()
klopt(_clip.text() == _price.replace("\udcff", "\ufffd") and _tp.tekst() == "", "and cut")
_tp.paste()
klopt(_tp.tekst() == _price, f"paste in the editor itself: everything is back as it was ({_tp.tekst()!r})")
_tn = _wp.nieuw()
_tn.paste()
_tn.setReadOnly(True)
_tn.paste()
klopt(_tn.tekst() == _price, f"in another tab too, and not where you may not write ({_tn.tekst()!r})")
_tn.document().setModified(False)
_wp.sluit_blad(_tn)
_tp.undo()
_tp.undo()
klopt(_tp.tekst() == _price and not _tp.document().isModified(), f"and undo of that ({_tp.tekst()!r})")
_clip.setText("een\u00a0ander\u2029programma")
_tp.paste()
klopt("een\u00a0ander\nprogramma" in _tp.tekst(), f"from another program: a paragraph is a line, as before ({_tp.tekst()!r})")
_tp.undo()
_end = subprocess.run([sys.executable, "-c", "from PySide6.QtWidgets import QApplication; import bugos_teksteditor_vergelijk as tv;"
                       "app = QApplication(['t']); app.clipboard().setMimeData(tv.for_clipboard('x'))"],
                      env={**os.environ, "PYTHONPATH": os.environ["BUGOS_PYTHON"]}, capture_output=True, text=True)
klopt(_end.returncode == 0, f"a program that stops with this on the clipboard stops as usual ({_end.returncode} {_end.stderr[-300:]})")
_tp.moveCursor(QTextCursor.MoveOperation.Start)
_wp.zoek_open(True)
_bar_ = _wp.zoekbalk
for _what, _at in (("\u00a0", "\u00a0"), ("10 000", "10\u00a0"), ("000 €", "000\u202f"), ("\u2028", "\u2028"), ("\ufffd", "\udcff")):
    _bar_.veld.setText(_what)
    _found = _bar_.teller.text(), _tp.textCursor().selectionStart()
    klopt(_found == ("1 van 1", _price.index(_at)), f"find {_what!r}: there it is ({_found})")
_wp.zoek_dicht()
_bar_.veld.clear()
_wp.zoek_open(True)
klopt(_bar_.veld.text() == "\ufffd" and _bar_.teller.text() == "1 van 1",
      f"Ctrl+F with a damaged character selected finds it ({_bar_.veld.text()!r}, {_bar_.teller.text()})")
_bar_.veld.setText("foo")
_bar_.door.setText("bar")
klopt(_wp.vervang_alles() == 3 and _tp.tekst() == _price.replace("foo", "bar"), f"replace all: only what you asked ({_tp.tekst()!r})")
_tp.undo()
_bar_.patroon.setChecked(True)
_bar_.veld.setText(r"(\S\s)foo")
_bar_.door.setText(r"\1bar")
_tp.setTextCursor(QTextCursor(_tp.document()))
_wp.zoek()
_wp.zoek()
_wp.vervang_een()
klopt(_tp.tekst() == _price.replace("\udcff foo", "\udcff bar"), f"replace one, with a damaged character in the part that stays ({_tp.tekst()!r})")
_tp.undo()
klopt(_wp.vervang_alles() == 2 and _tp.tekst() == _price.replace(" foo", " bar"), f"and replace all ({_tp.tekst()!r})")
_tp.undo()
_bar_.patroon.setChecked(False)
_with_bar = _price.replace("foo", "bar")
for _what, _by, _times, _want in (("foo", "bar", 9, _with_bar), ("10 000", "9 000", 3, _with_bar.replace("10\u00a0000", "9 000"))):
    _bar_.veld.setText(_what)
    _bar_.door.setText(_by)
    _n, _disk = _wp.vervang_in_map(), te.lees(_prices / "disk.txt").tekst
    klopt(_n == _times and _tp.tekst() == _disk == _want,
          f"replace {_what!r} in the folder: the open tab gets the same as a file on the disk ({_n}, {_tp.tekst()!r}, {_disk!r})")
_wp.vergelijk(_prices / "disk.txt")
klopt(_wp.verschil_label.text() == "Geen verschillen" and _wp.vergelijker.links.blockCount() == _wp.vergelijker.rechts.blockCount() == 3,
      f"compare: with an exact copy no differences, and the lines have their numbers ({_wp.verschil_label.text()}, "
      f"{_wp.vergelijker.links.blockCount()})")
_wp.stop_vergelijken()
(_prices / "copy.txt").write_bytes(_price.encode("utf-8", "surrogateescape"))
_wp.vergelijk(_prices / "copy.txt")
_wp.vergelijker.links.selectAll()
_wp.vergelijker.links.copy()
klopt("10\u00a0000\u202f€" in _clip.text(), f"compare: copy from a side gives the text as it is too ({_clip.text()!r})")
for _ in range(9):
    if _wp.vergelijker.lijst:
        _wp.vergelijker.neem_over(0)
klopt(_wp.verschil_label.text() == "Geen verschillen", f"compare: everything taken over, nothing is left ({_wp.verschil_label.text()})")
_wp.stop_vergelijken()
_wp.opslaan(_tp)
klopt((_prices / "open.txt").read_bytes() == (_prices / "copy.txt").read_bytes(),
      f"and it is the same file, byte for byte ({(_prices / 'open.txt').read_bytes()!r})")
_wp.close()
ed.vraag_ja = _real_ask
_asked.clear()
_td = s1.open_bestand(_team / "d.txt")
_mine(_td)
_elsewhere("d.txt", "van een ander\n")
klopt(not s1.opslaan(_td) and len(_asked) == 1 and (_team / "d.txt").read_text() == "van een ander\n",
      f"a new name, and another program made that file first: the question too ({_asked})")

# Two files changed while you were in another program: both tabs know it when you come back.
for _b in (_ta, _tb):
    _mine(_b)
_elsewhere("a.txt", "elders\n")
_elsewhere("b.txt", "elders\n")
s1.tabs.setCurrentIndex(2)
_other = ed.QWidget()
_other.show()
_other.activateWindow()
QTest.qWait(50)
s1.activateWindow()
QTest.qWait(50)
klopt(_ta.buiten_veranderd and _tb.buiten_veranderd,
      f"back in the window: every changed file is noticed, not only the first ({_ta.buiten_veranderd}, {_tb.buiten_veranderd})")
_seen = []
for _there in (False, True):
    _other.activateWindow()
    QTest.qWait(50)
    _elsewhere("c van mij.txt", "elders\n") if _there else _tc.pad.unlink()
    s1.activateWindow()
    QTest.qWait(50)
    _seen.append((_tc.buiten_weg, _tc.buiten_veranderd))
klopt(_seen == [(True, False), (False, True)], f"a file that is gone, and one that is back with another text, too ({_seen})")
_other.close()

# A program that goes on writing (a log): the line it adds right after the editor read the file is not missed.
_real_read = te.lees


def _read_and_more(path):
    r = _real_read(path)
    with open(path, "a") as f:
        f.write("laatste regel\n")
    return r


(_team / "log.txt").write_text("eerste regel\n")
te.lees = _read_and_more
_te = s1.open_bestand(_team / "log.txt")
te.lees = _real_read
klopt(_te.look()(_te.pad)[0], "a line that comes in while the file is opened counts as a change")
s1._bekijk_buiten(str(_team / "log.txt"))
klopt(_te.tekst() == "eerste regel\nlaatste regel\n", f"and is read ({_te.tekst()!r})")

# The next start still knows what was read last: only a new time is no change.
_blad = _ta.session_entry(ed.keeper().folder)
os.utime(_team / "a.txt", ns=(15, 15))
klopt(ts_clean(_blad).get("digest") == _blad.get("digest") and _blad.get("digest"), "the session keeps what was read last")
for _b in s1.bladen():
    _b.document().setModified(False)
ed.VraagDialoog.exec = _real_exec
s1.close()
w.activateWindow()
QTest.qWait(50)

# Een tweede keer starten: in hetzelfde venster.
(docs / "tweede.txt").write_text("2")
voor = w.tabs.count()
w.tweede_start([str(docs / "tweede.txt")])
klopt(w.tabs.count() == voor + 1 and w.blad().naam() == "tweede.txt", "tweede start: een nieuw tabblad")
w.tweede_start([])
klopt(w.tabs.count() == voor + 2 and w.blad().naam() == "Naamloos", "tweede start zonder bestand: een leeg blad")

# Sluiten: eerst de vraag.
antwoord = [QDialog.DialogCode.Rejected]
ed.BewaarVraag.exec = lambda self: antwoord[0]
w.blad().insertPlainText("niet bewaard")
aantal = w.tabs.count()
QTest.keyClick(w, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
klopt(w.tabs.count() == aantal, "Ctrl+W met wijzigingen, en dan Annuleren: het tabblad blijft")
antwoord[0] = ed.BewaarVraag.NIET
QTest.keyClick(w, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
klopt(w.tabs.count() == aantal - 1, "'Niet opslaan': het tabblad gaat dicht")
b2.moveCursor(b2.textCursor().MoveOperation.Start)
b2.insertPlainText("x")
gevraagd: list[str] = []
ed.BewaarVraag.exec = lambda self: gevraagd.append("vraag") or QDialog.DialogCode.Rejected
w.close()
klopt(not w.isVisible() and not gevraagd and (docs / "lijst.txt").read_text() == "appel\npeer\nAppel\nkers appel\n",
      f"closing the window with changes: no question, and the file itself is not touched ({gevraagd})")
_sessie = ed.ts.read_session(ed.keeper().folder)
_lijst = [tab for tab in _sessie[0]["tabs"] if tab["path"] == str(docs / "lijst.txt")] if _sessie else []
klopt(len(_sessie) == 1 and _lijst and _lijst[0]["modified"] and _lijst[0]["buffer"]
      and ed.ts.read_buffer(ed.keeper().folder, _lijst[0]["id"]) == "xappel\npeer\nAppel\nkers appel\n",
      "the unsaved change is kept in the session instead")

# Print: the BugOS Print window (here a stand-in that picks Save as PDF), then the text as a PDF.
import bugos_print as bp  # noqa: E402
import bugos_print_dialog as bpd  # noqa: E402
from PySide6.QtPdf import QPdfDocument  # noqa: E402

asked: list[dict] = []


class StandInPrintWindow:
    def __init__(self, request, parent=None):
        asked.append(request)

    def exec(self) -> bool:
        return True

    def choice(self) -> bp.Choice:
        return bp.Choice(result="pdf", pdf_path=str(docs / "printed.pdf"), pages="ranges", ranges="2")


bpd.PrintDialog = StandInPrintWindow
w3 = ed.Teksteditor([])
w3.show()
w3.blad().setPlainText("\n".join(f"line {i}" for i in range(1, 151)))
w3.zet_zoom(300)
w3.afdrukken()
printed = QPdfDocument()
printed.load(str(docs / "printed.pdf"))
klopt(asked and asked[-1]["page_count"] >= 2 and printed.pageCount() == 1
      and "line 1\r" not in printed.getAllText(0).text() and "printed.pdf" in w3.bewaard.text(),
      f"print: the BugOS window ({asked[-1] if asked else None}), page 2 saved as a PDF, zoom does not count")
w3.zet_zoom(100)
w3.blad().document().setModified(False)
w3.close()

# Replace in a folder: first the preview, then the writes (open tabs are changed in the tab).
proj = TMP / "project"
(proj / "sub").mkdir(parents=True)
(proj / "a.txt").write_text("kat en kat\n")
(proj / "sub" / "b.py").write_bytes(b"kat = 1\r\n")
(proj / "c.txt").write_text("hond\n")
(proj / "open.txt").write_text("een kat\n")
w4 = ed.Teksteditor([str(proj / "open.txt")])
w4.show()
w4.zet_map(proj)
klopt(w4.verkenner.isVisible() and w4.uitgebreid() and w4.verkenner.kop.text() == "PROJECT",
      f"a folder open: extended, the explorer with the folder's name on top ({w4.verkenner.kop.text()})")
w4.zoek_open(True)
klopt(w4.zoekbalk.in_map.isVisible(), "with a folder open: 'In folder…'")
w4.zoekbalk.veld.setText("kat")
w4.zoekbalk.door.setText("poes")
vragen.clear()
weiger = [True]
ed.vraag_ja = lambda _o, kop, tekst, *_r: vragen.append((kop, tekst)) or not weiger[0]
klopt(w4.vervang_in_map() == 0 and (proj / "a.txt").read_text() == "kat en kat\n" and vragen
      and "4" in vragen[-1][0] and "a.txt  (2)" in vragen[-1][1] and "sub/b.py  (1)" in vragen[-1][1]
      and "c.txt" not in vragen[-1][1], f"in folder: first a preview of files and counts, 'no' changes nothing {vragen}")
weiger[0] = False
klopt(w4.vervang_in_map() == 4 and (proj / "a.txt").read_text() == "poes en poes\n"
      and (proj / "sub" / "b.py").read_bytes() == b"poes = 1\r\n" and (proj / "c.txt").read_text() == "hond\n"
      and w4.blad().tekst() == "een poes\n" and (proj / "open.txt").read_text() == "een kat\n",
      "in folder: replaced on disk (line endings kept) and in the open tab (not saved yet)")
klopt("4" in w4.zoekbalk.teller.text() and "3" in w4.zoekbalk.teller.text(), f"in folder: {w4.zoekbalk.teller.text()}")
_n = w4.zoekbalk.teller.text()
QTest.qWait(400)
klopt(w4.zoekbalk.teller.text() == _n, f"in folder: and that stays there ({w4.zoekbalk.teller.text()})")
w4.blad().undo()
klopt(w4.blad().tekst() == "een kat\n", "in folder: Ctrl+Z works in the open tab")

# B437: a folder with thousands of files: every file is done, and the window goes on while it takes long.
many = TMP / "many files"
many.mkdir()
for i in range(5050):
    (many / f"{i:04}.txt").write_text("kat\n" if i in (3, 5040) else "hond\n")
os.mkfifo(many / "pipe")                                          # (reading this would wait for ever)
w4.zet_map(many)
vragen.clear()


def _too_long(*_a):
    raise TimeoutError("in folder: it hangs")


signal.signal(signal.SIGALRM, _too_long)
signal.alarm(40)
try:
    _n = w4.vervang_in_map()
except TimeoutError as e:
    _n = e
signal.alarm(0)
klopt(_n == 2 and (many / "5040.txt").read_text() == "poes\n" and "2 bestanden" in vragen[-1][0],
      f"in folder: no maximum, the last file of 5,050 is replaced too; a pipe is left alone ({_n}, {vragen[-1:]})")

_seen: list[tuple] = []
_quick_read = te.lees


def _slow_read(path):
    time.sleep(0.015)
    return _quick_read(path)


def _look() -> None:
    d = ed.QApplication.activeModalWidget()
    if d is not None:
        _seen.append((d.windowTitle(), d.uitleg.text(), [k.text() for k in d.findChildren(ed.Knop) if k.isVisible()]))
        if sum(_stop_at in x[1] for x in _seen) == 5:
            d.nee.click()


_stop_at = " bestanden"
te.lees = _slow_read
(many / "0003.txt").write_text("kat\n")
_ticks = QTimer()
_ticks.setInterval(20)
_ticks.timeout.connect(_look)
_ticks.start()
vragen.clear()
_begin = time.monotonic()
_n = w4.vervang_in_map()
_took = time.monotonic() - _begin
_ticks.stop()
te.lees = _quick_read
klopt(_n == 0 and not vragen and len(_seen) == 5 and _took < 10 and _seen[-1][2] == ["Annuleren"]
      and re.fullmatch(r"[\d.]+ bestanden", _seen[-1][1]) is not None and (many / "0003.txt").read_text() == "kat\n",
      f"in folder: a window with how far it is; Cancel stops at once, nothing is replaced ({_took:.1f} s, {_seen[-1:]})")
klopt(ed.QApplication.activeModalWidget() is None and not w4.zoekbalk.teller.text().startswith("Niet"),
      f"and that window is gone ({w4.zoekbalk.teller.text()!r})")

# The same while it writes: what was done is said, the rest stays as it was.
for i in range(60):
    (many / f"{i:04}.txt").write_text("kat\n")
_real_save = te.bewaar


def _slow_save(*a, **k):
    time.sleep(0.03)
    return _real_save(*a, **k)


te.bewaar = _slow_save
_stop_at = " van "                                                # (not while it still searches)
_seen.clear()
_ticks.start()
_n = w4.vervang_in_map()
_ticks.stop()
te.bewaar = _real_save
_done = sum((many / f"{i:04}.txt").read_text() == "poes\n" for i in range(60))
klopt(0 < _n == _done < 60 and w4.zoekbalk.teller.text() == f"{_n} keer vervangen in {_n} bestanden"
      and re.fullmatch(r"Bestand \d+ van 60", _seen[-1][1]) is not None,
      f"Cancel while it replaces: it says how many files are done ({_n}, {_done}, {w4.zoekbalk.teller.text()!r}, {_seen[-1:]})")
shutil.rmtree(many)

# B438: a file and the links to it are one file: 10 becomes 100, and not 1000.
site = TMP / "site"
(site / ".hidden").mkdir(parents=True)
(TMP / "outside.txt").write_text("10\n")
(site / "page-1.txt").write_text("10 en 10\n")
(site / ".hidden" / "h.txt").write_text("10\n")
for _name, _to in (("current.txt", "page-1.txt"), ("also.txt", "current.txt"), ("out-1.txt", "../outside.txt"),
                   ("out-2.txt", str(TMP / "outside.txt")), ("in-hidden.txt", ".hidden/h.txt"), ("broken.txt", "gone.txt")):
    (site / _name).symlink_to(_to)
w4.zet_map(site)
w4.zoekbalk.veld.setText("10")
w4.zoekbalk.door.setText("100")
vragen.clear()
_n = w4.vervang_in_map()
klopt(_n == 4 and vragen[-1] == ("4 keer vervangen in 3 bestanden?", "in-hidden.txt  (1)\nout-1.txt  (1)\npage-1.txt  (2)")
      and [(x).read_text() for x in (site / "page-1.txt", TMP / "outside.txt", site / ".hidden/h.txt")] ==
      ["100 en 100\n", "100\n", "100\n"] and (site / "current.txt").is_symlink(),
      f"in folder: a file that also has links to it is done once ({_n}, {vragen}, {(site / 'page-1.txt').read_text()!r})")
# Two names of one file on the disk, in a folder where you may only change the file itself.
(site / "one.txt").write_text("7\n")
os.link(site / "one.txt", site / "two.txt")
w4.zoekbalk.veld.setText("7")
w4.zoekbalk.door.setText("77")
_real_temp = te.temp_beside


def _no_new_files(_path):
    raise PermissionError(errno.EACCES, "no new files here")


te.temp_beside = _no_new_files
_n = w4.vervang_in_map()
te.temp_beside = _real_temp
klopt((site / "one.txt").read_text() == (site / "two.txt").read_text() == "77\n" and _n == 1,
      f"in folder: two names of the same file: also once ({_n}, {(site / 'one.txt').read_text()!r})")

# B445: a pattern that never ends does not stop the window: the bar says so, and it is not tried again by itself.
_slow = "Dit patroon duurt te lang."
_b4, _bar4, te.PATTERN_SECONDS = w4.blad(), w4.zoekbalk, 0.3
_real_text = _b4.tekst()
_b4.setPlainText(_words)
_bar4.patroon.setChecked(True)
_tried: list = []
_real_matches = te.matches
te.matches = lambda pat, text: _tried.append(pat.pattern) or _real_matches(pat, text)


def _says(do) -> tuple:
    """What the bar says after that, and how many times it searched."""
    _tried.clear()
    _begin = time.monotonic()
    do()
    QTest.qWait(400)
    return _bar4.teller.text(), len(_tried), time.monotonic() - _begin < 3


klopt(_says(lambda: _bar4.veld.setText(r"(\w+\s?)+;")) == (_slow, 1, True), f"typed: the bar says it ({_bar4.teller.text()}, {_tried})")
klopt(_says(lambda: _b4.insertPlainText("x")) == (_slow, 0, True), f"a letter in the text: not tried again ({_tried})")
klopt(_says(lambda: [_bar4.veld.insert(x) for x in "zonk"]) == (_slow, 1, True),
      f"more letters in the pattern: tried once, after the last one ({_tried})")
klopt(_says(w4.zoek) == (_slow, 1, True), f"F3 does try ({_tried})")
_before = _b4.tekst()
klopt(_says(w4.vervang_alles)[0] == _slow and _says(w4.vervang_een)[0] == _slow and _b4.tekst() == _before,
      f"Replace and Replace all: the same, and nothing changes ({_bar4.teller.text()})")
_b4.setPlainText("kort")
(site / "words.txt").write_text(_words)
vragen.clear()
klopt(_says(w4.vervang_in_map)[0] == _slow and not vragen and (site / "words.txt").read_text() == _words,
      f"Replace in folder: the same ({_bar4.teller.text()}, {vragen})")
klopt(_says(lambda: _bar4.veld.setText(r"\w+$"))[0] == "1 van 1" and _says(lambda: _bar4.veld.setText("k"))[1] == 2,
      f"another pattern: everything as before, at once ({_bar4.teller.text()}, {_tried})")
te.matches, te.PATTERN_SECONDS = _real_matches, 1.0
_bar4.patroon.setChecked(False)
_b4.setPlainText(_real_text)
w4.zet_map(proj)
w4.zoekbalk.veld.setText("kat")
w4.zoek_dicht()

# Compare two files side by side.
(proj / "nieuw.txt").write_text("Vergadering dinsdag\nNieuwe titelbalk laten zien en testen.\n"
                                "Tabbladen kleiner maken.\nIconen opnieuw tekenen.\nBestanden: zoekbalk.\n")
(proj / "oud.txt").write_text("Vergadering dinsdag\nNieuwe titelbalk laten zien.\nTabbladen kleiner maken.\n"
                              "Iconen: later.\n")
w4.open_paden([str(proj / "nieuw.txt")])
klopt(w4.vergelijk(proj / "oud.txt") and w4.inhoud.currentWidget() is w4.vergelijker and not w4.tabs.isVisible()
      and w4.verschil_label.text() == "2 verschillen" and w4.vergelijk_naam.tabText(0) == "oud.txt ↔ nieuw.txt"
      and w4.vergelijk_naam.isVisible() and w4.vergelijk_naam.glyph(0) == ed.GLYPH_KOLOMMEN
      and w4.a_klaar.isVisible() and not w4.k_zoek.isVisible() and not w4.plus.isVisible()
      and w4.k_verschil_op.isVisible() and w4.k_verschil_op.kind == "step" and w4.k_verschil_op.width() == 28,
      f"compare: the two files side by side; in the bar one tab 'a ↔ b', '{w4.verschil_label.text()}', up, down")
w4.vergelijker.volgende()
klopt(w4.vergelijker.huidig == 0, "compare: down goes to the first change")
w4.vergelijker.neem_over(0)
klopt(w4.blad().tekst().split("\n")[1] == "Nieuwe titelbalk laten zien." and w4.verschil_label.text() == "1 verschil"
      and w4.blad().document().isModified(), "compare: the arrow takes the change over into the tab")
w4.blad().undo()
klopt(w4.verschil_label.text() == "2 verschillen", "compare: Ctrl+Z in the tab shows the change again")
w4.activateWindow()
QTest.qWaitForWindowActive(w4)
QTest.keyClick(w4, Qt.Key.Key_Escape)
klopt(w4.inhoud.currentWidget() is w4.splitser and w4.tabs.isVisible() and not w4.a_klaar.isVisible()
      and not w4.vergelijk_naam.isVisible() and not w4.verschil_label.isVisible(),
      "compare: Esc goes back to the file")
w4.vergelijk(proj / "oud.txt")
w4.vergelijk_naam._zet_onder(0)
_x = w4.vergelijk_naam.tabButton(0, QTabBar.ButtonPosition.RightSide)
if _x is not None and _x.isVisible():
    _x.click()
klopt(_x is not None and w4.inhoud.currentWidget() is w4.splitser and w4.tabs.isVisible(),
      "compare: the × on the compare tab (under the mouse) goes back to the file too")
# B468: take a change over with the keyboard, and what a screen reader says there.
w4.vergelijk(proj / "oud.txt")
_arrows = w4.vergelijker.pijlen
_heard = [read_out(_arrows)]
klopt(ed.QApplication.focusWidget() is _arrows, "compare: the keyboard is at the arrows at once")
for _key in (Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Up):
    QTest.keyClick(_arrows, _key)
    _heard.append(read_out(_arrows))
_one = ("Verschil 1 van 2. Links: Nieuwe titelbalk laten zien. Rechts: Nieuwe titelbalk laten zien en testen")
_two = "Verschil {} van {}. Links: Iconen: later. Rechts: Iconen opnieuw tekenen. Bestanden: zoekbalk"
klopt(_heard == ["2 verschillen", _one, _two.format(2, 2), _one], f"compare: Down and Up go along the changes, each with its texts ({_heard})")
QTest.keyClick(_arrows, Qt.Key.Key_Return)
klopt(w4.blad().tekst().split("\n")[1] == "Nieuwe titelbalk laten zien." and _arrows.hasFocus()
      and read_out(_arrows) == _two.format(1, 1), f"compare: Enter takes it over and goes to the next one ({read_out(_arrows)})")
QTest.keyClick(_arrows, Qt.Key.Key_Space)
klopt(w4.blad().tekst() == (proj / "oud.txt").read_text() and read_out(_arrows) == "Geen verschillen", "compare: and Space the last one")
QTest.keyClick(_arrows, Qt.Key.Key_Return)
w4.blad().undo()
w4.blad().undo()
klopt(w4.verschil_label.text() == "2 verschillen" and w4.blad().tekst().startswith("Vergadering dinsdag\nNieuwe titelbalk laten zien en"),
      "compare: each one is a step to undo")
_long = ed.tv.Vergelijker()
_long.zet(proj / "oud.txt", "a\n\nb\n", w4.blad())
_long.volgende()
klopt(len(read_out(_long.pijlen)) < 600 and ed.tv.spoken(["x" * 500]) == "x" * 199 + "…" and ed.tv.spoken(["", " "]) == "lege regel",
      f"compare: a long change is told in short ({read_out(_long.pijlen)})")
_long.stop()
w4.stop_vergelijken()
klopt(not w4.vergelijk(proj / "bestaat-niet.txt") and w4.inhoud.currentWidget() is w4.splitser,
      "compare with a file that is not there: a message, nothing changes")

# B446: two tables of 5,000 lines, half of them changed: the window goes on, and it only draws what is on screen.
_old, _new = _table(5000, 2)
(proj / "oud.csv").write_text("\n".join(_old))
(proj / "nieuw.csv").write_text("\n".join(_new))
_tab = w4.open_bestand(proj / "nieuw.csv")
_compared: list = []
_real_compare = te.verschillen
te.verschillen = lambda *a: _compared.append(1) or _real_compare(*a)
_begin = time.monotonic()
w4.vergelijk(proj / "oud.csv")
QTest.qWait(20)
_first = time.monotonic() - _begin
_vg = w4.vergelijker
klopt(w4.verschil_label.text() == "2500 verschillen" and _first < 5, f"it is there at once ({w4.verschil_label.text()}, {_first:.1f} s)")
klopt(0 < len(_vg.pijlen.plekken()) < 60, f"arrows for the lines on screen ({len(_vg.pijlen.plekken())})")
_left_document = _vg.links.document().revision()
_compared.clear()
_begin = time.monotonic()
_vg.neem_over(0)
klopt(_compared == [1] and time.monotonic() - _begin < 3 and w4.verschil_label.text() == "2499 verschillen"
      and _vg.links.document().revision() == _left_document,
      f"an arrow: compared once, and the left side is not built again ({_compared}, {time.monotonic() - _begin:.1f} s)")


def _tinted(side, line: int) -> list[str]:
    """The words with a colour in this line."""
    return [x.cursor.selectedText() for x in side.extraSelections() if x.cursor.blockNumber() == line]


klopt(_tinted(_vg.rechts, 0) == [] and _tinted(_vg.rechts, 4) == ["0x"] and _tinted(_vg.links, 4) == ["0"],
      f"the words that changed have a colour, the line that was taken over no longer ({_tinted(_vg.rechts, 0)}, {_tinted(_vg.rechts, 4)})")
_vg.pijlen.repaint()
_place, _nr = _vg.pijlen.vakken[1]
QTest.mouseClick(_vg.pijlen, Qt.MouseButton.LeftButton, pos=_place.center().toPoint())
klopt(_nr == 1 and _tab.tekst().split("\n")[4] == _old[4] and _tab.tekst().split("\n")[2] == _new[2],
      f"a click on the second arrow takes the second change over ({_tab.tekst().split(chr(10))[:6]})")
_vg.vorige()
QTest.qWait(20)
_vg.pijlen.repaint()
klopt(_vg.huidig == len(_vg.lijst) - 1 and _vg.huidig in [i for _p, i in _vg.pijlen.vakken],
      f"up goes to the last change, and its arrow is on screen ({_vg.huidig})")
_old, _new = _table(20000, 2)
(proj / "oud.csv").write_text("\n".join(_old))
_tab.setPlainText("\n".join(_new))
w4.stop_vergelijken()
w4.vergelijk(proj / "oud.csv")
QTest.qWait(20)
klopt(_vg.links.on_screen()[0] == _vg.rechts.on_screen()[0] == 0, "comparing again starts at the top")
_vg.vorige()
QTest.qWait(20)
_vg.neem_over(9999)
QTest.qWait(20)
klopt(_vg.links.on_screen() == _vg.rechts.on_screen() and 19998 in _vg.links.on_screen(),
      f"a change at the end of 20,000 lines: both sides still show it ({_vg.links.on_screen()}, {_vg.rechts.on_screen()})")
te.verschillen = _real_compare
w4.stop_vergelijken()
_tab.document().setModified(False)
w4.sluit_blad(_tab)
w4.tabs.setCurrentIndex([b.naam() for b in w4.bladen()].index("nieuw.txt"))

# B439: the keys that change the text only do that while the text has the focus: not from the list of files, the find
# field or the compare view, where you do not look at the text.
_K, _M = Qt.Key, Qt.KeyboardModifier
_ctrl, _shift, _alt, _none = _M.ControlModifier, _M.ShiftModifier, _M.AltModifier, _M.NoModifier
_editing = {"Del": (_K.Key_Delete, _none), "Ctrl+D": (_K.Key_D, _ctrl), "F5": (_K.Key_F5, _none),
            "Ctrl+/": (_K.Key_Slash, _ctrl), "Alt+Down": (_K.Key_Down, _alt), "Alt+Up": (_K.Key_Up, _alt),
            "Ctrl+Shift+K": (_K.Key_K, _ctrl | _shift), "Ctrl+]": (_K.Key_BracketRight, _ctrl),
            "Ctrl+[": (_K.Key_BracketLeft, _ctrl), "Ctrl+X": (_K.Key_X, _ctrl), "Ctrl+V": (_K.Key_V, _ctrl)}
_b4 = w4.blad()
_start = "  een\n  twee\n  drie\n"


def _changing(where) -> list[str]:
    """The keys that change the text with the focus there."""
    out = []
    for name, (key, mod) in _editing.items():
        _b4.setPlainText(_start)
        c = _b4.textCursor()
        c.setPosition(8)
        c.setPosition(10, QTextCursor.MoveMode.KeepAnchor)
        _b4.setTextCursor(c)
        QGuiApplication.clipboard().setText("PLAK")
        where.setFocus()
        QTest.keyClick(ed.QApplication.focusWidget(), key, mod)
        out += [name] if _b4.tekst() != _start else []
    return out


w4.zet_map(proj)
klopt(_changing(_b4) == list(_editing), f"in the text all of them work ({_changing(_b4)})")
klopt(_changing(w4.verkenner.boom) == [], f"in the list of files none ({_changing(w4.verkenner.boom)})")
w4.zoek_open(True)
klopt(_changing(w4.zoekbalk.veld) == [], f"in the find field none ({_changing(w4.zoekbalk.veld)})")
w4.zoek_dicht()
w4.vergelijk(proj / "oud.txt")
klopt(_changing(w4.vergelijker) == [] and _changing(w4.vergelijker.links) == [],
      f"while comparing none ({_changing(w4.vergelijker)}, {_changing(w4.vergelijker.links)})")
_names = [x[0] for x in w4.opdrachten()]
w4._bewerk_menu_bij()
klopt(not any("dupliceren" in x or "Tijd en datum" in x for x in _names) and not w4.a_verwijderen.isEnabled(),
      "and the Edit menu and the commands do not offer them there")
w4.m_bewerken.aboutToHide.emit()
_b4.setPlainText(_start)
w4.vergelijker.neem_over(0)
_taken = _b4.tekst()
for _side in (w4.vergelijker, w4.vergelijker.links, w4.vergelijker.rechts):
    _side.setFocus()
    QTest.keyClick(ed.QApplication.focusWidget(), _K.Key_Z, _ctrl)
    _undone = _b4.tekst()
    QTest.keyClick(ed.QApplication.focusWidget(), _K.Key_Y, _ctrl)
    klopt(_taken != _start and _undone == _start and _b4.tekst() == _taken,
          f"undo and redo do work there, wherever the focus is ({type(_side).__name__}: {_undone!r}, {_b4.tekst()!r})")
w4.stop_vergelijken()
klopt(_changing(_b4) == list(_editing) and any("dupliceren" in x[0] for x in w4.opdrachten()), "after comparing they are back")

# B440: a file you open, a new tab, or the compared tab that goes away: the compare view does not stay over the text.
_b4.setPlainText(_start)
_b4.document().setModified(False)
(proj / "derde.txt").write_text("het derde bestand\n")


def _text_in_front(tab) -> bool:
    return (w4.stapel.currentWidget() is tab and tab.isVisible() and w4.tabs.isVisible() and tab.hasFocus()
            and not w4.vergelijker.isVisible() and not w4.vergelijk_naam.isVisible() and w4.vergelijker.blad is None)


w4.vergelijk(proj / "oud.txt")
w4.tweede_start([str(proj / "derde.txt")])                          # a double click on another file in Files
_third = w4.stapel.currentWidget()
klopt(_third.naam() == "derde.txt" and _text_in_front(_third), "while comparing, a file from Files: its text is on screen")
w4.tabs.setCurrentIndex(w4.bladen().index(_b4))
w4.vergelijk(proj / "oud.txt")
w4.tweede_start([str(_b4.pad)])
klopt(_text_in_front(_b4), "the file that is being compared, opened from Files: its text too")
w4.vergelijk(proj / "oud.txt")
w4._palet_gekozen(_b4)
klopt(_text_in_front(_b4), "chosen with Go to file: also")
w4.vergelijk(proj / "oud.txt")
_new = w4.nieuw()
klopt(_text_in_front(_new), "a new tab: also")
w4.sluit_blad(_new)
w4.tabs.setCurrentIndex(w4.bladen().index(_b4))
w4.vergelijk(proj / "oud.txt")
_open = w4.bladen()
QTest.keyClick(ed.QApplication.focusWidget(), _K.Key_W, _ctrl)
klopt(w4.bladen() == _open and _text_in_front(_b4), "Ctrl+W closes the tab you see: the one of the comparison")
w4.tabs.setCurrentIndex(w4.bladen().index(_third))
w4.vergelijk(proj / "oud.txt")
w4.sluit_blad(_third)
w4.vergelijker.neem_over(0)
klopt(_third not in w4.bladen() and _text_in_front(w4.blad()), "the compared tab goes away: the comparison stops")
w4.tabs.setCurrentIndex(w4.bladen().index(_b4))
for b in w4.bladen():
    b.document().setModified(False)
w4.close()

# Het laatste tabblad sluiten sluit het venster (zoals Kladblok).
w2 = ed.Teksteditor([])
w2.show()
klopt(w2.tabs.count() == 1, "zonder bestand: één leeg blad")
w2.sluit_tab(0)
klopt(not w2.isVisible(), "het laatste tabblad sluiten: het venster gaat dicht")

# ------------------------------------------------------------------------------------------------ like Notepad
# The layout and the menus of Notepad on Windows 11 (December 2026): tabs, the menu bar File / Edit / View, the
# status bar, and the session: type without saving, everything comes back.
from PySide6.QtWidgets import QApplication  # noqa: E402

ts = ed.ts
# A session folder of its own for these checks (the windows above wrote theirs in the test home).
os.environ["XDG_DATA_HOME"] = str(TMP / "data")
ed.keeper().folder = ts.session_dir()
klopt(ed.keeper().folder == TMP / "data" / "bugos" / "teksteditor" / "session",
      "the session lives in ~/.local/share/bugos/teksteditor/session (XDG_DATA_HOME)")
gevraagd.clear()
ed.BewaarVraag.exec = lambda self: gevraagd.append(self.windowTitle()) or ed.BewaarVraag.NIET

n1 = ed.Teksteditor([])
n1.resize(900, 600)
n1.show()
QTest.qWait(30)
klopt(QApplication.desktopFileName().startswith("bugos-teksteditor"),
      f"the app's desktop file name is set, so the title bar and taskbar show its icon ({QApplication.desktopFileName()})")
klopt(n1.windowTitle() == "Naamloos" and " - " not in n1.windowTitle(),
      f"an empty Untitled tab: the title is just the name ({n1.windowTitle()})")

# Menus and shortcuts.
_alles = {}
for _menu, _a in n1._acties:
    for _k in _a.shortcuts():
        _alles[_k.toString()] = _a.text()
_nodig = ["Ctrl+N", "Ctrl+Shift+N", "Ctrl+O", "Ctrl+S", "Ctrl+Shift+S", "Ctrl+Alt+S", "Ctrl+P", "Ctrl+W",
          "Ctrl+Shift+W", "Ctrl+Z", "Ctrl+Y", "Ctrl+X", "Ctrl+C", "Ctrl+V", "Del", "Ctrl+F", "F3", "Shift+F3", "Ctrl+H",
          "Ctrl+G", "Ctrl+A", "F5", "Ctrl++", "Ctrl+-", "Ctrl+0", "Ctrl+,"]
klopt(all(k in _alles for k in _nodig), f"every Notepad shortcut is there ({[k for k in _nodig if k not in _alles]})")


def _teksten(menu) -> list[str]:
    return [a.text().replace("&", "") for a in menu.actions() if not a.isSeparator()]


klopt(all(x in _teksten(n1.m_bestand) for x in ("Nieuw tabblad", "Nieuw venster", "Openen…", "Recente bestanden",
                                                  "Opslaan", "Opslaan als…", "Alles opslaan", "Afdrukken…",
                                                  "Tabblad sluiten", "Venster sluiten", "Afsluiten")),
      f"File: new tab and window, open, recent, save, save as, save all, print, close tab/window, exit "
      f"({_teksten(n1.m_bestand)})")
klopt(all(x in _teksten(n1.m_bewerken) for x in ("Ongedaan maken", "Opnieuw", "Knippen", "Kopiëren", "Plakken",
                                                    "Verwijderen", "Zoeken…", "Volgende zoeken", "Vorige zoeken",
                                                    "Vervangen…", "Ga naar regel…", "Alles selecteren",
                                                    "Tijd en datum", "Lettertype…")),
      f"Edit: undo/redo, cut/copy/paste/delete, find (next, previous), replace, go to, select all, time/date, font "
      f"({_teksten(n1.m_bewerken)})")
_beeld = _teksten(n1.m_beeld)
klopt(all(x in _beeld for x in ("Zoomen", "Statusbalk", "Lange regels afbreken", "Vergelijken met…",
                                 "Instellingen…")) and n1.a_instellingen.isVisible()
      and n1.a_instellingen.shortcut().toString() == "Ctrl+,",
      f"View: zoom, status bar, word wrap, and the code extras; Settings (Ctrl+,) ({_beeld})")

# The status bar: line and column, the selection, the line endings and the encoding.
b = n1.blad()
QTest.keyClicks(b, "abc")
QTest.keyClick(b, Qt.Key.Key_Return)
QTest.keyClicks(b, "defg")
klopt(n1.plek.text() == "Regel 2, kolom 5" and n1.tekens.text() == "8 tekens",
      f"the status bar: line 2, column 5, 8 characters ({n1.plek.text()}, {n1.tekens.text()})")
QTest.keyClick(b, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
QTest.keyClick(b, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
klopt(n1.tekens.text() == "2 van 8 tekens" and n1.plek.text() == "Regel 2, kolom 3",
      f"with a selection: '2 of 8 characters' ({n1.tekens.text()})")
klopt(n1.einde_knop.text() == "Unix (LF)" and n1.einde_knop.isVisible() and n1.codering_knop.text() == "UTF-8",
      f"a new tab: Unix (LF) and UTF-8 ({n1.einde_knop.text()}, {n1.codering_knop.text()})")
next(a for a in n1.einde_menu.actions() if a.data() == "\r\n").trigger()
klopt(n1.einde_knop.text() == "Windows (CRLF)" and b.regeleinde == "\r\n", "line endings: switch to Windows (CRLF)")
next(a for a in n1.codering_menu.actions() if a.data() == "utf-16-le").trigger()
klopt(n1.codering_knop.text() == "UTF-16 LE", f"encoding: switch to UTF-16 LE ({n1.codering_knop.text()})")
klopt(n1._schrijf(b, docs / "eol.txt") and (docs / "eol.txt").read_bytes() == b"\xff\xfe" + "abc\r\ndefg".encode("utf-16-le"),
      "saved with the chosen line endings and encoding")
next(a for a in n1.einde_menu.actions() if a.data() == "\n").trigger()
next(a for a in n1.codering_menu.actions() if a.data() == "utf-8").trigger()
klopt(n1.einde_knop.text() == "Unix (LF)" and b.document().isModified(), "and back to Unix (LF): a change to save")
n1.opslaan(b)
klopt((docs / "eol.txt").read_bytes() == b"abc\ndefg", "saved again as UTF-8 with Unix line endings")
klopt(n1.inst["recent"][:1] == [str(docs / "eol.txt")] and ed.lees_instellingen()["recent"][:1] == [str(docs / "eol.txt")],
      "File > Recent files: the file you saved is at the top, and remembered")
n1._recent_bij()
klopt(n1.recent_menu.actions()[0].text().startswith("eol.txt"), "the recent files menu shows it")
# B393: an & in a name is an & in the menu too (Qt takes a single one as 'the next letter is the Alt key': 'RD.txt').
_recent_393 = list(n1.inst["recent"])
n1._onthoud_recent(docs / "R&D.txt")
n1._recent_bij()
_entry_393 = QAction(n1.recent_menu.actions()[0].text()).iconText()
klopt(_entry_393.startswith("R&D.txt "), f"B393: the recent files menu shows 'R&D.txt' by its name ({_entry_393!r})")
n1._deel("recent", _recent_393)
n1._recent_bij()

# B299: Settings > Privacy and security > Remember the files you opened, and Clear recent files.
KDEGLOBALS = THUIS / ".config/kdeglobals"


def recent_names(window) -> list[str]:
    window._recent_bij()
    return [a.text().split("    ")[0] for a in window.recent_menu.actions() if a.isEnabled() and "    " in a.text()]


stored = json.loads(ed.INSTELLINGEN.read_text())
ed.INSTELLINGEN.write_text(json.dumps(stored | {"recent": []}))      # what Clear does, with this window open
menu = recent_names(n1)
n1._deel("regelnummers", n1.inst["regelnummers"])
klopt(menu == [] and ed.lees_instellingen()["recent"] == [],
      f"B299 cleared in Settings: gone from the open window, and it does not bring them back ({menu})")
n1._onthoud_recent(docs / "eol.txt")
klopt(recent_names(n1) == ["eol.txt"], "B299 a file you open after that is in the list")
KDEGLOBALS.write_text("[RecentDocuments]\nUseRecent=false\n")
menu = recent_names(n1)
n1._onthoud_recent(docs / "Letter to the doctor.txt")
written = "Letter" in ed.INSTELLINGEN.read_text()
n1._deel("regelnummers", n1.inst["regelnummers"])
klopt(menu == [] and recent_names(n1) == [] and not written and json.loads(ed.INSTELLINGEN.read_text())["recent"] == [],
      f"B299 remembering is off: no list, no new name in the file, and the next save drops the older ones ({menu}, {written})")
KDEGLOBALS.unlink()
n1._onthoud_recent(docs / "eol.txt")

# Delete (Del): once, not twice (the action and the text both).
c = b.textCursor()
c.setPosition(0)
b.setTextCursor(c)
QTest.keyClick(b, Qt.Key.Key_Delete)
klopt(b.tekst() == "bc\ndefg", f"Del removes one letter ({b.tekst()!r})")
n1.verwijder()
klopt(b.tekst() == "c\ndefg", "Edit > Delete removes the letter after the cursor")
b.undo()
b.undo()

# Go to line.
b.setPlainText("een\ntwee\ndrie\nvier\n")
ed.vraag_tekst = lambda *_a, **_k: "3"
n1.ga_naar()
klopt(b.textCursor().blockNumber() == 2 and n1.plek.text() == "Regel 3, kolom 1", "Go to line (Ctrl+G): line 3")
ed.vraag_tekst = lambda *_a, **_k: "999"
n1.ga_naar()
klopt(b.textCursor().blockNumber() == 4, "Go to line past the end: the last line")

# Find with wrap around off, and replace with match case and whole word.
b.setPlainText("kat Kat kater kat")
n1.zoek_open(True)
n1.zoekbalk.teruglopen.setChecked(False)
n1.zoekbalk.veld.setText("kat")
n1.zoek(vanaf=0)
n1.zoek()
n1.zoek()
n1.zoek()
_verder = n1.zoek()
klopt(not _verder and n1.zoekbalk.teller.text() == "Einde bereikt" and b.textCursor().selectionStart() == 14,
      f"wrap around off: at the end it stops and says so ({n1.zoekbalk.teller.text()})")
n1.vervang_een()
QTest.qWait(400)
klopt(b.toPlainText() != "kat Kat kater kat" and n1.zoekbalk.teller.text() == "Einde bereikt",
      f"also after you replaced the last one ({n1.zoekbalk.teller.text()})")
b.undo()
n1.zoekbalk.teruglopen.setChecked(True)
klopt(n1.zoek(vanaf=17) and b.textCursor().selectionStart() == 0, "wrap around on: from the beginning again")
n1.zoekbalk.hoofdletters.setChecked(True)
n1.zoekbalk.heel_woord.setChecked(True)
n1.zoekbalk.door.setText("hond")
klopt(n1.vervang_alles() == 2 and b.tekst() == "hond Kat kater hond", f"replace all, match case and whole word ({b.tekst()!r})")
n1.zoekbalk.hoofdletters.setChecked(False)
n1.zoekbalk.heel_woord.setChecked(False)
n1.zoek_dicht()

# Zoom: Ctrl+plus, Ctrl+wheel, Ctrl+0.
n1.activateWindow()
QTest.qWaitForWindowActive(n1)
QTest.keyClick(b, Qt.Key.Key_Equal, Qt.KeyboardModifier.ControlModifier)
klopt(n1.inst["zoom"] == 110 and n1.zoom_knop.text() == "110 %", f"Ctrl+= zooms in ({n1.zoom_knop.text()})")
from PySide6.QtCore import QPoint, QPointF  # noqa: E402
from PySide6.QtGui import QWheelEvent  # noqa: E402


def _wheel(*parts: int) -> int:
    """The zoom after Ctrl and these movements of a wheel or of two fingers."""
    at = QPointF(60, 40)
    for part in parts:
        QApplication.sendEvent(b.viewport(), QWheelEvent(at, b.viewport().mapToGlobal(at), QPoint(), QPoint(0, part), Qt.MouseButton.NoButton,
                                                         Qt.KeyboardModifier.ControlModifier, Qt.ScrollPhase.ScrollUpdate, False))
    return n1.inst["zoom"]


_steps = [_wheel(120), _wheel(*[12] * 9), _wheel(12), _wheel(*[-12] * 10), _wheel(-240), _wheel(60, -60, -50), _wheel(-10), _wheel(360)]
klopt(_steps == [120, 120, 130, 120, 100, 100, 90, 120],
      f"Ctrl+wheel: 10 % for each notch, and the small movements of a touchpad add up to one (B610) ({_steps})")
_px = b.font().pixelSize()
QTest.keyClick(b, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
klopt(n1.inst["zoom"] == 100 and b.font().pixelSize() < _px, "Ctrl+0: back to 100 %")

# Word wrap, remembered.
n1.a_terugloop.setChecked(False)
klopt(b.lineWrapMode() == b.LineWrapMode.NoWrap and ed.lees_instellingen()["terugloop"] is False,
      "View > Word wrap off: right away, and remembered")
n1.a_terugloop.setChecked(True)

# Font: family, style and size, for every tab, remembered.
n1.zet_lettertype("", "", 20)
klopt(b.font().pixelSize() == round(ed.bugos_ui.px(20 * 4 / 3)) and ed.lees_instellingen()["font_size"] == 20,
      f"Edit > Font: 20 pt, remembered ({b.font().pixelSize()} px)")
_mono = "JetBrains Mono" if "JetBrains Mono" in ed.QFontDatabase.families() else ed.mono_letter().family()
n1.zet_lettertype(_mono, "", 12)
klopt(b.font().family() == _mono and ed.lees_instellingen()["font_family"] == _mono,
      f"another family: {b.font().family()}")
n1.zet_lettertype("", "", 11)
klopt(ed.lees_instellingen()["font_size"] == 0 and ed.lees_instellingen()["font_family"] == "",
      "Default: back to the BugOS letter (nothing special kept)")
import bugos_teksteditor_dialogs as td  # noqa: E402
_fd = td.FontDialog(n1, "", "", 0, "Inter")
_fd.show()
_fd.size.setCurrentText("14")
klopt(_fd.chosen() == ("", "", 14) and _fd.sample.font().pixelSize() == round(ed.bugos_ui.px(14 * 4 / 3)),
      "the Font window: the example follows the size you pick")
_fd.close()

# Settings: opening files in a new window, what happens at start.
_sd = n1.instellingen_dialoog()
_sd.open_in.gekozen.emit(1)
klopt(ed.lees_instellingen()["open_in"] == "window" and n1.inst["open_in"] == "window",
      "Settings > Opening files: a new window (remembered)")
_voor = len(ed.keeper().windows)
(docs / "van-bestanden.txt").write_text("hoi\n")
n1.tweede_start([str(docs / "van-bestanden.txt")])
_n2 = ed.keeper().windows[-1]
klopt(len(ed.keeper().windows) == _voor + 1 and _n2 is not n1 and _n2.blad().naam() == "van-bestanden.txt"
      and n1.tabs.count() == 1, "a file opened from Files then gets its own window")
_n2.close()
klopt(not _n2.isVisible() and _n2 not in ed.keeper().windows, "closing that window (no changes): it leaves the session")
_sd.open_in.gekozen.emit(0)
klopt(ed.lees_instellingen()["open_in"] == "tab", "and back to a new tab")
_sd.wrap.setChecked(False)
klopt(not n1.inst["terugloop"] and not n1.a_terugloop.isChecked(), "Settings > Word wrap is the same switch as View")
_sd.wrap.setChecked(True)

# ------------------------------------------------------------------------------------------------ the session
u = n1.nieuw()
b.document().setModified(False)
n1.sluit_blad(b)
u.insertPlainText("Boodschappen\n- melk")       # an Untitled tab you never saved
(docs / "notities.txt").write_text("regel een\nregel twee\n")
bn = n1.open_bestand(docs / "notities.txt")
c = bn.textCursor()
c.movePosition(c.MoveOperation.End)
bn.setTextCursor(c)
bn.insertPlainText("regel drie (niet bewaard)\n")
c = bn.textCursor()
c.setPosition(4)
c.setPosition(9, c.MoveMode.KeepAnchor)
bn.setTextCursor(c)
QTest.qWait(ed.SESSION_DELAY + 400)              # (typing stopped: within a second or two it is on disk)
_s = ts.read_session(ed.keeper().folder)
klopt(len(_s) == 1 and len(_s[0]["tabs"]) == 2 and all(tab["buffer"] for tab in _s[0]["tabs"])
      and ts.read_buffer(ed.keeper().folder, _s[0]["tabs"][0]["id"]) == "Boodschappen\n- melk",
      f"a second after typing stops, the session is on disk (a crash loses nothing) ({_s})")
klopt(stat.S_IMODE(os.stat(ed.keeper().folder).st_mode) == 0o700
      and not [p for p in ed.keeper().folder.iterdir() if p.name.endswith(".tmp")],
      "the session folder is only yours, and no half-written files are left")
klopt((docs / "notities.txt").read_text() == "regel een\nregel twee\n", "the real file is not touched")

# B463: who types on without a pause of a second has the text on disk too. (Five seconds in real life, less in this test.)
_real_latest, ed.SESSION_LATEST = getattr(ed, "SESSION_LATEST", None), 300
_k, _before, _writes, _real_write_session = ed.keeper(), u.tekst(), [], ts.write_session
_k.save_now()
ts.write_session = lambda *a: (_writes.append(time.monotonic()), _real_write_session(*a))[1]
_start = time.monotonic()
while len(_writes) < 3 and time.monotonic() - _start < 40:     # (a disk that is busy: it writes less often, that is meant)
    u.insertPlainText(".")
    QTest.qWait(50)
_on_disk, _apart = ts.read_buffer(_k.folder, u.session_id), [round(b - a, 2) for a, b in zip(_writes, _writes[1:])]
klopt(len(_before) < len(_on_disk) <= len(u.tekst()) and len(_apart) == 2 and min(_apart) >= 0.25,
      f"typing without a pause: kept every so often, not at every letter ({len(_before)}, {len(_on_disk)} of {len(u.tekst())}, {_apart} s apart)")
QTest.qWait(ed.SESSION_DELAY + 400)
klopt(ts.read_buffer(_k.folder, u.session_id) == u.tekst(), "and the end of it a second after you stop")
_k.cost = 1.5
u.insertPlainText(".")
klopt(hasattr(_k, "latest") and _k.latest.interval() == 30000, "a text that takes long to write: less often, so that you can type on")
_k.save_now()
klopt(_k.cost < 1.5 and not _k.latest.isActive() and not _k.timer.isActive(), f"(saved: nothing waits any more, {_k.cost:.3f} s)")
ts.write_session, ed.SESSION_LATEST = _real_write_session, _real_latest
u.selectAll()
u.insertPlainText("Boodschappen\n- melk")
_k.save_now()

gevraagd.clear()
n1.close()
klopt(not n1.isVisible() and not gevraagd, f"closing the window: no question at all ({gevraagd})")
r = ed.open_windows([])
r1 = r[0]
r1.show()
QTest.qWait(30)
rb = r1.bladen()
klopt(len(r) == 1 and [x.naam() for x in rb] == ["Naamloos", "notities.txt"] and r1.blad() is rb[1],
      f"reopening: both tabs are back, in order, with the same tab active ({[x.naam() for x in rb]})")
klopt(rb[0].tekst() == "Boodschappen\n- melk" and rb[0].document().isModified() and r1.tab_heeft_stip(0),
      "the unsaved Untitled tab is back, still unsaved (the dot)")
klopt(rb[1].tekst() == "regel een\nregel twee\nregel drie (niet bewaard)\n" and rb[1].document().isModified()
      and rb[1].pad == docs / "notities.txt" and (docs / "notities.txt").read_text() == "regel een\nregel twee\n",
      "the unsaved change to a saved file is back, and the file on disk is still the old one")
_c = rb[1].textCursor()
klopt((_c.anchor(), _c.position()) == (4, 9) and r1.windowTitle() == "• notities.txt",
      f"the cursor and selection are back too; the title shows the dot ({_c.anchor()}, {_c.position()}, "
      f"{r1.windowTitle()})")
klopt(rb[0].regeleinde == "\n" and rb[0].codering == "utf-8" and not r1.banner_rand.isVisible(),
      "line endings and encoding come back; nothing changed on disk, so no bar")

# Closing a tab with changes still asks (like Notepad); closing the window does not.
r1.tabs.setCurrentIndex(0)
gevraagd.clear()
ed.BewaarVraag.exec = lambda self: gevraagd.append(self.windowTitle()) or QDialog.DialogCode.Rejected
r1.sluit_tab(0)
klopt(gevraagd and r1.tabs.count() == 2, f"closing a tab with changes asks (Cancel keeps it) ({gevraagd})")
ed.BewaarVraag.exec = lambda self: gevraagd.append(self.windowTitle()) or ed.BewaarVraag.NIET

# Changed on disk since: reload or keep mine.
r1.close()
(docs / "notities.txt").write_text("door een ander programma\n")
r1 = ed.open_windows([])[0]
r1.show()
QTest.qWait(30)
rb = r1.bladen()
klopt(r1.blad() is rb[0] and not r1.banner_rand.isVisible(), "the tab that was active comes back active")
r1.tabs.setCurrentIndex(1)
klopt(rb[1].buiten_veranderd and r1.banner_rand.isVisible()
      and "regel drie" in rb[1].tekst() and "ander programma" in r1.banner.tekst.text(),
      "the file changed on disk since: your text stays, with a bar: reload or keep yours")
r1.negeer_buiten()
klopt(not r1.banner_rand.isVisible() and rb[1].document().isModified(), "Keep my version")

# Removed from disk since (and while open).
r1.close()
(docs / "notities.txt").unlink()
r1 = ed.open_windows([])[0]
r1.show()
QTest.qWait(30)
rb = r1.bladen()
r1.tabs.setCurrentIndex(1)
klopt(rb[1].buiten_weg and r1.banner_rand.isVisible() and r1.herlaad.text() == "Opslaan"
      and "regel drie" in rb[1].tekst(), "the file is gone: your text stays, and the bar offers Save")
(docs / "weg.txt").write_text("even hier\n")
bw = r1.open_bestand(docs / "weg.txt")
(docs / "weg.txt").unlink()
r1._bekijk_buiten(str(docs / "weg.txt"))
klopt(bw.buiten_weg and bw.document().isModified() and r1.banner_rand.isVisible() and bw.tekst() == "even hier\n",
      "removed while open: kept as an unsaved change, with the bar")
r1.herlaad_buiten()
klopt((docs / "weg.txt").read_text() == "even hier\n" and not bw.buiten_weg and not r1.banner_rand.isVisible(),
      "Save in the bar writes it back")

# Opening a file that is already open switches to its tab.
r1.tabs.setCurrentIndex(0)
_aantal = r1.tabs.count()
r1.open_paden([str(docs / "weg.txt")])
klopt(r1.tabs.count() == _aantal and r1.blad() is bw, "opening a file that is already in a tab: to that tab")

# Two windows: closing one that is not the last asks (its tabs would be lost); File > Exit keeps both.
r2 = r1.nieuw_venster()
r2.blad().insertPlainText("tweede venster")
gevraagd.clear()
ed.BewaarVraag.exec = lambda self: gevraagd.append(self.windowTitle()) or QDialog.DialogCode.Rejected
r2.close()
klopt(r2.isVisible() and gevraagd, "another window stays open: closing this one asks, Cancel keeps it")
ed.BewaarVraag.exec = lambda self: gevraagd.append(self.windowTitle()) or ed.BewaarVraag.NIET
gevraagd.clear()
ed.keeper().quit_all()
klopt(not r1.isVisible() and not r2.isVisible() and not gevraagd, "File > Exit: every window closes, no questions")
_rr = ed.open_windows([])
for _w in _rr:
    _w.show()
klopt(len(_rr) == 2 and _rr[1].blad().tekst() == "tweede venster" and _rr[0].tabs.count() == r1.tabs.count(),
      f"and both windows come back ({len(_rr)})")
for _w in _rr[1:]:
    for _b in _w.bladen():
        _b.document().setModified(False)
    _w.close()

# A file on the command line opens as an extra tab in the restored window.
r1 = _rr[0]
r1.close()
(docs / "erbij.txt").write_text("erbij\n")
r1 = ed.open_windows([str(docs / "erbij.txt")])[0]
r1.show()
klopt(r1.blad().naam() == "erbij.txt" and r1.tabs.count() == 4, "a file you open at start joins the restored tabs")

# Closing the last tab closes the window, and that tab does not come back.
for _b in r1.bladen()[:-1]:
    r1.sluit_blad(_b)
klopt(r1.tabs.count() == 1 and len(gevraagd) >= 2, "closing tabs with changes asks for each ('Don't save')")
r1.sluit_tab(0)
klopt(not r1.isVisible() and ts.read_session(ed.keeper().folder)[0]["tabs"] == [],
      "the last tab closed: the window closes with nothing left in the session")
r1 = ed.open_windows([])[0]
klopt(r1.tabs.count() == 1 and r1.blad().pad is None and r1.blad().document().isEmpty(),
      "and the next start is one empty tab")

# 'Start new' in Settings: closing asks like before, and nothing comes back.
r1._instelling_veranderd("on_start", "new")
r1.show()
r1.blad().insertPlainText("weg ermee")
gevraagd.clear()
r1.close()
klopt(not r1.isVisible() and gevraagd and not ts.read_session(ed.keeper().folder),
      "Start new: closing asks (Don't save), and the session is cleared")
r1 = ed.open_windows([])[0]
klopt(r1.tabs.count() == 1 and r1.blad().document().isEmpty(), "Start new: the next start is empty")
r1._instelling_veranderd("on_start", "continue")
r1.close()

# B429: the session cannot be written (a full disk). The window says so at the first automatic save that fails, and
# closing it asks per tab, because nothing would bring the text back.
def _disk_full(path, data):
    raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(path))


def _bars(window) -> list[str]:
    return [b.tekst.text() for b in window.findChildren(ed.Banner) if b.isVisible()]


def _answer(answer) -> None:
    gevraagd.clear()
    ed.BewaarVraag.exec = lambda self: gevraagd.append(self.windowTitle()) or answer


_real_write = ts.write_atomic
f1 = ed.open_windows([str(docs / "erbij.txt")])[0]
f1.show()
QTest.qWait(30)
ts.write_atomic = _disk_full
ed.keeper().save_now()
klopt(_bars(f1) == [], f"a full disk and no unsaved text: no bar ({_bars(f1)})")
f1.nieuw().insertPlainText("Drie uur werk")
QTest.qWait(ed.SESSION_DELAY + 400)
klopt(_bars(f1) == ["Je niet-opgeslagen tekst kan niet worden bewaard: de schijf is vol."],
      f"a full disk: a bar says that your unsaved text cannot be kept, and why ({_bars(f1)})")
_answer(QDialog.DialogCode.Rejected)
f1.close()
klopt(f1.isVisible() and len(gevraagd) == 1, f"closing the window asks then; Cancel keeps it open ({gevraagd})")
f1.show()
f2 = f1.nieuw_venster()
f2.blad().insertPlainText("tweede venster")
_answer(QDialog.DialogCode.Rejected)
ed.keeper().quit_all()
klopt(f1.isVisible() and f2.isVisible() and len(gevraagd) == 1,
      f"File > Exit asks too, and Cancel keeps every window ({f1.isVisible()}, {f2.isVisible()}, {gevraagd})")
_answer(ed.BewaarVraag.NIET)
f2.close()
ts.write_atomic = _real_write
ed.keeper().save_now()
klopt(_bars(f1) == [], f"once it can be written again, the bar is gone ({_bars(f1)})")
gevraagd.clear()
f1.close()
klopt(not f1.isVisible() and not gevraagd, "and closing asks nothing again")
f1 = ed.open_windows([])[0]
f1.show()
klopt([x.tekst() for x in f1.bladen()] == ["erbij\n", "Drie uur werk"], "and the text comes back")
ts.write_atomic = _disk_full
f1.close()
klopt(not f1.isVisible() and len(gevraagd) == 1, f"a full disk and 'Don't save': the window closes ({gevraagd})")
ts.write_atomic = _real_write
f1 = ed.open_windows([str(docs / "erbij.txt")])[0]
klopt([x.tekst() for x in f1.bladen()] == ["erbij\n"], "what you did not save does not come back")
f1.show()
f1.nieuw().insertPlainText("Drie uur werk " * 200)
f1.bladen()[0].insertPlainText("niet bewaard " * 200)
ts.write_atomic = lambda path, data: (_disk_full if len(data) > 2000 else _real_write)(path, data)
gevraagd.clear()
f1.close()
ts.write_atomic = _real_write
f1 = ed.open_windows([])[0]
klopt(len(gevraagd) == 2 and [(x.naam(), x.tekst()) for x in f1.bladen()] == [("erbij.txt", "erbij\n")],
      f"with room for the names only, the files you had open do come back ({[x.naam() for x in f1.bladen()]})")
f1.close()

# B474: sign-out and shutdown ask every window to close at the same moment. That is File > Exit then: everything is kept,
# and nothing waits for an answer. Closing one of two windows (Alt+F4) still asks.
from PySide6.QtGui import QCloseEvent  # noqa: E402


class _SystemAsks(QCloseEvent):
    """A request to close that comes from the system, not from the × in our own title bar."""

    def spontaneous(self) -> bool:
        return True


def _asked_to_close(*windows, wait: float = 400) -> None:
    for x in windows:
        e = _SystemAsks()
        x.closeEvent(e)
        if e.isAccepted():
            x.hide()                  # (as Qt does)
    QTest.qWait(wait)


def _two_windows(second: str = "twee") -> list:
    ed._KEEPER = None
    ts.clear_session()
    x = ed.open_windows([str(docs / "erbij.txt")])[0]
    x.show()
    y = x.nieuw_venster()
    if second:
        y.blad().insertPlainText(second)
    return [x, y]


_answer(QDialog.DialogCode.Rejected)
_g = _two_windows()
_g[0].nieuw().insertPlainText("een")
_asked_to_close(*_g)
_s = ts.read_session(ed.keeper().folder)
klopt(not gevraagd and not any(x.isVisible() for x in _g) and [len(x["tabs"]) for x in _s] == [2, 1],
      f"signing out with two windows: no question, both windows are kept ({gevraagd}, {[x.isVisible() for x in _g]}, {[len(x['tabs']) for x in _s]})")
_g = _two_windows()
_asked_to_close(*_g)
_s = ts.read_session(ed.keeper().folder)
klopt(not gevraagd and [[tab["path"] and Path(tab["path"]).name for tab in x["tabs"]] for x in _s] == [["erbij.txt"], [None]],
      f"a window without changes is kept too, whichever was asked first ({gevraagd}, {_s})")
_g = _two_windows()
_asked_to_close(_g[1])
klopt(len(gevraagd) == 1 and all(x.isVisible() for x in _g), f"one of two windows: the question, and Cancel keeps it ({gevraagd})")
_answer(ed.BewaarVraag.NIET)
_asked_to_close(_g[1])
klopt(len(gevraagd) == 1 and _g[0].isVisible() and not _g[1].isVisible(), f"and Don't save closes only that one ({gevraagd})")
_answer(ed.BewaarVraag.NIET)
_asked_to_close(_g[0])
klopt(not gevraagd and not _g[0].isVisible(), "the last window: no question, as always")
_g = _two_windows()
ts.write_atomic = _disk_full
_asked_to_close(*_g)
klopt(len(gevraagd) == 1 and not any(x.isVisible() for x in _g), f"signing out with a full disk: the question does come ({gevraagd})")
ts.write_atomic = _real_write
_g = _two_windows()
_g.append(_g[0].nieuw_venster())
_g[2].blad().insertPlainText("drie")
_answer(ed.BewaarVraag.NIET)
_asked_to_close(*_g[1:])
klopt(len(gevraagd) == 2 and [x.isVisible() for x in _g] == [True, False, False], f"two of three windows: both ask ({gevraagd}, {[x.isVisible() for x in _g]})")
_g[0].close()
ed._KEEPER = None
ts.clear_session()

# B430: a file whose name is not valid UTF-8 (from an old zip or USB stick) in one tab does not stop the session.
_odd = Path(os.fsdecode(os.fsencode(str(docs)) + b"/caf\xe9.txt"))
_odd.write_text("menu\n")
o1 = ed.open_windows([str(_odd)])[0]
o1.show()
o1.nieuw().insertPlainText("Drie uur notities")
klopt(ed.keeper().save_now(), "a file name that is not valid UTF-8 is open: the session can still be written")
gevraagd.clear()
o1.close()
o1 = ed.open_windows([])[0]
klopt(not gevraagd and [(x.pad, x.tekst()) for x in o1.bladen()][-2:] == [(_odd, "menu\n"), (None, "Drie uur notities")],
      "closing asks nothing, and that file and the text in the other tab are back at the next start")
for _b in o1.bladen():
    _b.document().setModified(False)
o1.close()

# B431: a second start while the open editor is busy (a large file, a message) never becomes a second editor: both would
# write the same session, and text would be lost. The open editor opens the file as soon as it is ready.
os.environ.pop("BUGOS_MEERDERE")
s1 = ed.Teksteditor([])
s1.show()
bugos_ui.luister("bugos-teksteditor", s1)
QTest.qWait(50)
(docs / "tweede start.txt").write_text("tweede start\n")
_second = subprocess.Popen([sys.executable, str(ROOT / "system_files/usr/bin/bugos-teksteditor"),
                            str(docs / "tweede start.txt")], stderr=subprocess.DEVNULL)
_until = time.monotonic() + 15
while _second.poll() is None and time.monotonic() < _until:
    time.sleep(0.05)                                                  # (busy: this program handles no events now)
_code = _second.poll()
if _code is None:
    _second.kill()
    _second.wait()
QTest.qWait(200)
klopt(_code == 0 and s1.blad().pad == docs / "tweede start.txt",
      f"a busy editor: the second start ends, and its file opens in the open editor ({_code}, {s1.blad().naam()})")
s1._een_server.close()
s1.close()
os.environ["BUGOS_MEERDERE"] = "1"

# A broken session file never stops the Text editor.
(ed.keeper().folder / "session.json").write_text('{"windows": [{"tabs": [{"id": "../../etc/passwd", "buffer": true}, '
                                                 '{"id": "abcdef0123456789", "path": 5, "buffer": true}]}]}')
klopt(ts.read_session(ed.keeper().folder) == [{"tabs": [{"id": "abcdef0123456789", "path": None, "encoding": "utf-8",
                                                          "eol": "\n", "modified": False, "buffer": True, "cursor": 0,
                                                          "anchor": 0, "scroll": 0, "hscroll": 0, "stamp": None,
                                                          "digest": None, "language": None, "indent": None}],
                                                "active": 0, "size": None, "maximized": False}],
      "a tampered session: an id with a path in it is skipped, wrong types get safe values")
(ed.keeper().folder / "session.json").write_text("{kapot")
klopt(ts.read_session(ed.keeper().folder) == [] and ed.open_windows([])[0].tabs.count() == 1,
      "an unreadable session: just one empty tab")

# B469: the texts have files of their own. When the list of tabs is damaged or gone, they come back as untitled tabs.
_folder, _list = ed.keeper().folder, ed.keeper().folder / "session.json"


def _on_disk() -> list[str]:
    return sorted(p.read_text() for p in _folder.glob("*.txt"))


for _what in ("damaged", "gone"):
    ed._KEEPER = None
    l1 = ed.Teksteditor([])
    l1.show()
    l1.blad().insertPlainText("Drie uur notities")
    l1.nieuw().insertPlainText("Nog een notitie")
    l1.close()
    klopt(_on_disk() == ["Drie uur notities", "Nog een notitie"], f"(two texts are kept: {_on_disk()})")
    if _what == "gone":
        _list.unlink()
    else:
        _list.write_bytes(b"\0" * 300)
    ed._KEEPER = None
    l1 = ed.open_windows([])[0]
    l1.show()
    klopt(sorted(x.tekst() for x in l1.bladen()) == ["Drie uur notities", "Nog een notitie"]
          and all(x.pad is None and x.document().isModified() for x in l1.bladen()),
          f"the list of tabs is {_what}: the texts are back ({[x.tekst() for x in l1.bladen()]})")
    l1.nieuw().insertPlainText("x")
    ed.keeper().save_now()
    klopt(_on_disk() == ["Drie uur notities", "Nog een notitie", "x"], f"and typing on does not remove them ({_on_disk()})")
    l1.close()
# One text more than the list names (a power cut between the two), also for a tab that the list has without changes.
(docs / "lijst.txt").write_text("op de schijf\n")
_tabs = [{"id": "aaaaaaaa11111111", "path": str(docs / "lijst.txt")}, {"id": "bbbbbbbb22222222", "buffer": True, "modified": True}]
_list.write_text(json.dumps({"version": 1, "windows": [{"tabs": _tabs, "active": 1}]}))
for _p in _folder.glob("*.txt"):
    _p.unlink()
for _id, _text in (("aaaaaaaa11111111", "nog niet bewaard"), ("bbbbbbbb22222222", "een"), ("cccccccc33333333", "twee"), ("dddddddd44444444", ""),
                   ("geen id", "van iets anders")):
    ts.write_atomic(_folder / f"{_id}.txt", _text.encode())
ed._KEEPER = None
l1 = ed.open_windows([])[0]
l1.show()
klopt([x.tekst() for x in l1.bladen()][:2] == ["op de schijf\n", "een"] and l1.blad() is l1.bladen()[1]
      and sorted(x.tekst() for x in l1.bladen()[2:]) == ["nog niet bewaard", "twee"]
      and len({x.session_id for x in l1.bladen()}) == 4,
      f"texts that the list does not name come after its own tabs ({[(x.naam(), x.tekst()) for x in l1.bladen()]})")
ed.keeper().save_now()
klopt(_on_disk() == ["een", "nog niet bewaard", "twee", "van iets anders"], f"and stay on the disk ({_on_disk()})")
ts.write_atomic(_folder / "ffffffff66666666.txt", b"half \xff\xc3 beschadigd")
klopt(ts.read_buffer(_folder, "ffffffff66666666") == "half \ufffd\ufffd beschadigd" and ts.read_buffer(_folder, "ffffffff77777777") is None,
      f"a text that is damaged itself: what is left of it comes back ({ts.read_buffer(_folder, 'ffffffff66666666')!r})")
_list.write_text("[" * 200_000)
klopt([len(x["tabs"]) for x in ts.read_session(_folder)] == [4], "a list that cannot be read, whatever is in it, never stops the Text editor")
for _b in l1.bladen():
    _b.document().setModified(False)
    _b.clear() if _b.pad is None else None
l1.close()
(_folder / "geen id.txt").unlink()
_gone, _real_unlink = [], os.unlink
ts.write_buffer(_folder, "eeeeeeee55555555", "weg ermee")
os.unlink = lambda p, *a, **k: (_gone.append(Path(p).suffix), _real_unlink(p, *a, **k))[1]
ts.clear_session(_folder)
os.unlink = _real_unlink
klopt(_gone == [".txt", ".json"], f"forgetting the session: the texts first, so that a power cut does not bring them back ({_gone})")

# Many tabs in a narrow window: the bar scrolls before it cuts a short name, with flat chevrons (no Fusion boxes with
# grey borders, no torn-tab zig-zag).
veel = ed.Teksteditor([])
veel.resize(614, 302)
veel.show()
for _ in range(15):
    veel.nieuw()
QTest.qWait(80)
veel.tabs.setCurrentIndex(7)
QTest.qWait(40)
_pijlen = [k for k in veel.tabs.scroll_buttons() if k.isVisible()]
_rand = veel.tabs.width() - 2 * veel.tabs.tab_h
_zichtbaar = [i for i in range(veel.tabs.count())
              if veel.tabs.tabRect(i).left() >= 0 and veel.tabs.tabRect(i).right() < _rand]
klopt(veel.tabs.count() == 16 and len(_pijlen) == 2 and all((k.width(), k.height()) == (26, 26) for k in _pijlen)
      and _zichtbaar and 7 in _zichtbaar
      and all(veel.tabs.label_rect(i).width() + 0.5 >= bugos_titlebar.text_width(veel.tabs.tabText(i),
                                                                                  veel.tabs.tab_weight(i))
              for i in _zichtbaar),
      f"16 tabs at 614 px: whole names, two 26x26 scroll buttons ({len(_zichtbaar)} tabs in view)")
_pb = _pijlen[0].grab().toImage()
klopt(_pb.pixelColor(0, 0) == QColor(ed.K["achter"]) and _pb.pixelColor(_pb.width() - 1, 0)
      == QColor(ed.K["achter"]) and veel.plus.isVisible(),
      "the scroll buttons are flat on the bar, and '+' stays after them")


# The current-line band (the owner saw it twice as tall as a line on an empty sheet, with "Start typing…" at its top):
# exactly one line tall, and the letters in its middle, to the pixel. Measured in the pixels: the band's rows in a
# column right of the text, the ink of the letters (capitals and descenders) inside it, without the caret.
def _verschil(a: QColor, b: QColor) -> int:
    return max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue()))


def _band_en_inkt(blad) -> tuple[tuple[int, int], tuple[int, int]] | None:
    img = blad.viewport().grab().toImage()
    breed, hoog = img.width(), img.height()
    kolom = breed - 3
    achter = img.pixelColor(kolom, hoog - 3)
    rijen = [y for y in range(hoog) if _verschil(img.pixelColor(kolom, y), achter) >= 2]
    if not rijen or rijen[-1] - rijen[0] + 1 != len(rijen):
        return None
    band = img.pixelColor(kolom, (rijen[0] + rijen[-1]) // 2)
    caret = blad.cursorRect()
    inkt = [y for y in range(rijen[0], rijen[-1] + 1)
            if any(_verschil(img.pixelColor(x, y), band) >= 40 for x in range(breed - 40)
                   if not caret.left() - 2 <= x <= caret.right() + 2)]
    return (rijen[0], rijen[-1]), ((inkt[0], inkt[-1]) if inkt else (0, 0))


regelband = ed.Teksteditor([])
regelband.resize(520, 300)
regelband.show()
regelband.zet_modus("eenvoudig")
regelband.zet_zoom(100)
for _wat, _tekst, _donker in (("the placeholder, light", "", False), ("the placeholder, dark", "", True),
                              ("typed text, dark", "Hgpy Start typing", True)):
    bugos_ui.zet_thema(_donker, app)
    _b = regelband.blad()
    _b.setPlainText(_tekst)
    _b.setFocus()
    QTest.qWait(40)
    _m = _band_en_inkt(_b)
    _hoogte = _b.document().firstBlock().layout().lineAt(0).height()
    klopt(_m is not None and _m[0][1] - _m[0][0] + 1 == round(_hoogte)
          and abs((_m[0][0] + _m[0][1]) / 2 - (_m[1][0] + _m[1][1]) / 2) <= 1,
          f"current-line band, {_wat}: one line tall ({_hoogte:.0f} px), the letters in its middle "
          f"(band {_m and _m[0]}, ink {_m and _m[1]})")
bugos_ui.zet_thema(False, app)
_b = regelband.blad()
_b.setPlainText(" ".join(["woord"] * 60))
_b.moveCursor(QTextCursor.MoveOperation.End)
QTest.qWait(40)
_m = _band_en_inkt(_b)
_lay = _b.document().firstBlock().layout()
_laatste = _lay.lineAt(_lay.lineCount() - 1)
klopt(_lay.lineCount() > 1 and _m is not None and _m[0][1] - _m[0][0] + 1 == round(_laatste.y() + _laatste.height()),
      f"a wrapped line: the band covers its {_lay.lineCount()} lines, and nothing under them ({_m and _m[0]})")
# Extended mode (code, letters of equal width): the band the same, and the line number on the text's baseline.
_py = THUIS / "regelband.py"
_py.write_text("Hgpy fgjy\n    return 1\n")
regelband.open_paden([str(_py)])
regelband.zet_modus("uitgebreid")
_b = regelband.blad()
_b.setFocus()
_b.moveCursor(QTextCursor.MoveOperation.Start)
QTest.qWait(40)
_m = _band_en_inkt(_b)
klopt(_m is not None and abs((_m[0][0] + _m[0][1]) / 2 - (_m[1][0] + _m[1][1]) / 2) <= 1,
      f"code: the band centred on the letters too (band {_m and _m[0]}, ink {_m and _m[1]})")
_kl = _b.kantlijn.grab().toImage()
_kl_achter = _kl.pixelColor(2, _kl.height() - 3)
_nummer = [y for y in range(_m[0][0] - 4, _m[0][1] + 4) if any(_verschil(_kl.pixelColor(x, y), _kl_achter) >= 60
                                                               for x in range(_kl.width()))] if _m else []
_tekst_img = _b.viewport().grab().toImage()
_h_x = round(_b.document().documentMargin()) + 1      # the 'H' at the start of the line: its foot is the baseline
_h = [y for y in range(_m[0][0], _m[0][1] + 1) if any(_verschil(_tekst_img.pixelColor(x, y), _tekst_img.pixelColor(
    _tekst_img.width() - 3, y)) >= 60 for x in range(_h_x, _h_x + 6))] if _m else []
klopt(bool(_nummer) and bool(_h) and abs(_nummer[-1] - _h[-1]) <= 1 and _m[0][0] <= _nummer[0],
      f"the current line number stands on the text's baseline, inside the band (number {_nummer[:1] + _nummer[-1:]}, "
      f"'H' {_h[:1] + _h[-1:]})")

# Our own caret: Qt drew its caret on the font's line box, not centred on the letters like the band (at 400 % it
# stood 5 px above the band). It is now exactly the band's rows: measured in the pixels of the caret's column.
def _caret_rijen(blad, rijen: tuple[int, int]) -> list[int]:
    img = blad.viewport().grab().toImage()
    x = blad.cursorRect().left()
    band = img.pixelColor(img.width() - 3, (rijen[0] + rijen[1]) // 2)
    return [y for y in range(max(0, rijen[0] - 12), min(img.height(), rijen[1] + 12))
            if _verschil(img.pixelColor(x, y), band) >= 60]


regelband.zet_modus("eenvoudig")
_b = regelband.blad()
for _zoom, _mono in ((100, False), (400, False), (300, True), (400, True)):
    regelband.inst["vaste_breedte"] = _mono
    regelband.zet_zoom(_zoom)
    regelband._stijl_blad(_b)
    _b.setPlainText("Hbdgpqy Start ")
    _b.setFocus()
    _b.moveCursor(QTextCursor.MoveOperation.End)
    if hasattr(_b, "_caret_bij"):    # (show it now, not half way a blink)
        _b._caret_aan = True
        _b._caret_bij()
    QTest.qWait(30)
    _m = _band_en_inkt(_b)
    _c = _caret_rijen(_b, _m[0]) if _m else []
    # The band moves by whole pixels and centres on the ink of the whole alphabet, so these few letters can sit up
    # to half a pixel per 100 % of zoom off its middle (which monospace font the system has decides it): 1 px at
    # 100 %, 1.5 px at 300 %, 2 px at 400 %.
    _mag = max(1.0, _zoom / 200)
    klopt(_m is not None and abs((_m[0][0] + _m[0][1]) / 2 - (_m[1][0] + _m[1][1]) / 2) <= _mag
          and bool(_c) and (_c[0], _c[-1]) == _m[0],
          f"{_zoom}%{', monospace' if _mono else ''}: the band centred on the letters, and the caret exactly as "
          f"tall as the band (band {_m and _m[0]}, ink {_m and _m[1]}, caret {_c[:1] + _c[-1:]})")
regelband.inst["vaste_breedte"] = False


# Selecting on the current line takes the band away: also the part of it under the line box (the band is moved
# down to centre the letters, and Qt repaints only the line box). Compared: what is on the screen, and a full
# repaint of the sheet.
def _verouderd(blad) -> int:
    vp = blad.viewport()
    plek = vp.mapTo(vp.window(), vp.rect().topLeft())
    scherm = app.primaryScreen().grabWindow(vp.window().winId(), plek.x(), plek.y(), vp.width(), vp.height())
    a = scherm.toImage().convertToFormat(QImage.Format.Format_RGB32)
    b = vp.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    return sum(1 for y in range(min(a.height(), b.height())) for x in range(min(a.width(), b.width()))
               if a.pixel(x, y) != b.pixel(x, y))


for _zoom in (200, 400):
    for _wat, _toets, _mod in (("Shift+End", Qt.Key.Key_End, Qt.KeyboardModifier.ShiftModifier),
                               ("Shift+Right", Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier),
                               ("Right", Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)):
        regelband.zet_zoom(_zoom)
        _b.setPlainText("first Hgpy\nsecond Hgpy here\nthird")
        _b.setFocus()
        _c = _b.textCursor()
        _c.setPosition(_b.document().findBlockByNumber(1).position() + 3)
        _b.setTextCursor(_c)
        QTest.qWait(40)
        QTest.keyClick(_b, _toets, _mod)
        if hasattr(_b, "_knipper"):
            _b._knipper.stop()       # (no blink between the two pictures)
        QTest.qWait(40)
        _n = _verouderd(_b)
        klopt(_n == 0, f"{_zoom}%, {_wat} on the current line: nothing of the band or the caret stays behind "
                       f"({_n} stale pixels)")

# Scrolling moves what is on the screen (QPlainTextEdit blits the viewport), so the band and the caret that were
# drawn move with it: selecting after a scroll, or the caret blinking off after one, must not leave the old ones.
for _zoom in (100, 200, 400):
    regelband.zet_zoom(_zoom)
    _b.setPlainText("\n".join(f"line {i} Hgpy" for i in range(200)))
    _b.setFocus()
    _c = _b.textCursor()
    _c.setPosition(_b.document().findBlockByNumber(4).position() + 2)
    _b.setTextCursor(_c)
    _b.verticalScrollBar().setValue(0)
    if hasattr(_b, "_knipper"):
        _b._caret_aan = True
        _b._caret_bij()
    QTest.qWait(40)
    _b.verticalScrollBar().setValue(2)
    QTest.qWait(40)
    QTest.keyClick(_b, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    if hasattr(_b, "_knipper"):
        _b._knipper.stop()
    QTest.qWait(40)
    _n = _verouderd(_b)
    klopt(_n == 0, f"{_zoom}%, scroll two lines then Shift+Right: no stale band or caret ({_n} stale pixels)")
    # Blink off after a scroll.
    _b.moveCursor(QTextCursor.MoveOperation.Left)
    _b.verticalScrollBar().setValue(0)
    if hasattr(_b, "_knipper"):
        _b._knipper.stop()
        _b._caret_aan = True
        _b._caret_bij()
    QTest.qWait(40)
    _b.verticalScrollBar().setValue(1)
    QTest.qWait(40)
    if hasattr(_b, "_knipper_stap"):
        _b._caret_aan = True
        _b._knipper_stap()           # blink off
    QTest.qWait(40)
    _n = _verouderd(_b)
    klopt(_n == 0, f"{_zoom}%, scroll then the caret blinks off: nothing stays behind ({_n} stale pixels)")
regelband.zet_zoom(100)
# Word wrap off: scrolling sideways blits as well, and the caret that was drawn moves with it.
_b.setLineWrapMode(_b.LineWrapMode.NoWrap)
_b.setPlainText("wide " * 200)
_b.setFocus()
_c = _b.textCursor()
_c.setPosition(300)
_b.setTextCursor(_c)
_b._knipper.stop()
_b._caret_aan = True
_b._caret_bij()
QTest.qWait(40)
_b.horizontalScrollBar().setValue(_b.horizontalScrollBar().value() + 37)
QTest.qWait(40)
_b._knipper_stap()                   # blink off
QTest.qWait(40)
_n = _verouderd(_b)
klopt(_n == 0, f"word wrap off, scroll sideways then the caret blinks off: nothing stays behind ({_n} stale pixels)")
_b.setLineWrapMode(_b.LineWrapMode.WidgetWidth)

# The cursor blink time changed while the editor runs (Settings): the caret follows at once; 0 is a steady caret.
_b.setPlainText("blink")
_b.setFocus()
QTest.qWait(20)
_style_hints = QGuiApplication.styleHints()
_flash_time = _style_hints.cursorFlashTime()
_style_hints.setCursorFlashTime(0)
QTest.qWait(20)
klopt(not _b._knipper.isActive() and _b._caret_aan and not _b._caret_nu().isEmpty(),
      "cursor flash time set to 0 while running: the caret stops blinking and stays on")
_style_hints.setCursorFlashTime(800)
QTest.qWait(20)
klopt(_b._knipper.isActive() and _b._knipper.interval() == 400 and _b._caret_aan,
      f"cursor flash time set to 800: the caret blinks again, every 400 ms ({_b._knipper.interval()} ms)")
_style_hints.setCursorFlashTime(_flash_time)

# An input method can hide the cursor while it composes (a Cursor attribute of length 0): Qt's own caret then went
# away, so ours must too; it comes back when the input method shows it again, or when the text is committed.
_b.setPlainText("ime ")
_b.setFocus()
_b.moveCursor(QTextCursor.MoveOperation.End)
_b._caret_aan = True
_b._caret_bij()
_hidden_cursor = QInputMethodEvent("ka", [QInputMethodEvent.Attribute(QInputMethodEvent.AttributeType.Cursor, 0, 0)])
QApplication.sendEvent(_b, _hidden_cursor)
QTest.qWait(20)
klopt(_b._caret_nu().isEmpty(), "input method composing with a hidden cursor: our caret is hidden too")
_shown_cursor = QInputMethodEvent("kan", [QInputMethodEvent.Attribute(QInputMethodEvent.AttributeType.Cursor, 3, 1)])
QApplication.sendEvent(_b, _shown_cursor)
QTest.qWait(20)
klopt(not _b._caret_nu().isEmpty(), "the input method shows the cursor again: our caret is back")
QApplication.sendEvent(_b, _hidden_cursor)
_commit = QInputMethodEvent()
_commit.setCommitString("かん")
QApplication.sendEvent(_b, _commit)
QTest.qWait(20)
klopt(not _b._caret_nu().isEmpty() and _b.toPlainText() == "ime かん",
      f"the input method commits: the text is in and our caret is back ({_b.toPlainText()!r})")
regelband.close()

# The status bar at the narrowest window (420 px), with normal and Large letters: no text cut off in the middle of a
# word; what does not fit is left out, least important first, and the line and column always stay.
_schaal = bugos_ui.SCHAAL
for _s in (1.0, 1.5):
    bugos_ui.SCHAAL = _s
    smal = ed.Teksteditor([])
    smal.show()
    smal.zet_modus("uitgebreid")
    smal.blad().setPlainText("nineteen characters")
    for _breed in (420, 520, 640, 900):
        smal.resize(_breed, 320)
        QTest.qWait(30)
        _zicht = [x for x in (smal.taal_knop, smal.plek, smal.tekens, smal.stap_knop, smal.zoom_knop,
                              smal.codering_knop, smal.einde_knop) if x.isVisible()]
        _kort = [x.text() for x in _zicht if x.width() < x.sizeHint().width()]
        klopt(not _kort and smal.plek.isVisible() and (_breed < 900 or len(_zicht) == 7),
              f"status bar at {_breed} px{', Large letters' if _s > 1 else ''}: nothing cut off "
              f"(cut: {_kort}; shown: {[x.text() for x in _zicht]})")
    smal.close()
bugos_ui.SCHAAL = _schaal


# B061: an emoji is one character for Python and two positions for Qt (UTF-16). Typing after one, Enter, the
# brackets, the colours and the selection count as Qt does.
_em = ed.Teksteditor([])
_em.show()
_e = _em.blad()


def _emoji(tekst: str, plek: int, taal: str = "tekst", tot: int | None = None) -> None:
    """The text, with the cursor at a position as Qt counts it (or a selection up to 'tot')."""
    _em.zet_taal(ed.bc.TALEN[taal])
    _e.setPlainText(tekst)
    k = _e.textCursor()
    k.setPosition(plek)
    if tot is not None:
        k.setPosition(tot, QTextCursor.MoveMode.KeepAnchor)
    _e.setTextCursor(k)


_emoji("", 0)
_e.insertPlainText("Party \U0001F389")
QTest.keyClicks(_e, " at 8")
klopt(_e.tekst() == "Party \U0001F389 at 8", f"typing goes on after an emoji ({_e.tekst()!r})")
_emoji("\U0001F389a b", 2)
QTest.keyClick(_e, Qt.Key.Key_Return)
klopt(_e.tekst() == "\U0001F389\na b", f"Enter after an emoji keeps every letter ({_e.tekst()!r})")
_emoji("\U0001F389\U0001F389 one two", 8)
QTest.keyClick(_e, Qt.Key.Key_Return)
klopt(_e.tekst() == "\U0001F389\U0001F389 one\ntwo", f"Enter takes the space away, no letter ({_e.tekst()!r})")
_emoji("x = '\U0001F389'", 8, "python")
QTest.keyClicks(_e, "(")
klopt(_e.tekst() == "x = '\U0001F389'()", f"a bracket after an emoji gets its other half ({_e.tekst()!r})")
QTest.keyClick(_e, Qt.Key.Key_Backspace)
klopt(_e.tekst() == "x = '\U0001F389'", f"and Backspace takes both away ({_e.tekst()!r})")
_emoji("say \U0001F389 hi", 4, "python", tot=9)
QTest.keyClicks(_e, '"')
klopt(_e.tekst() == 'say "\U0001F389 hi"' and _e.textCursor().selectedText() == "\U0001F389 hi",
      f"quotes around a selection with an emoji: all of it stays selected ({_e.textCursor().selectedText()!r})")
_emoji("say \U0001F389 hi", 4, "python", tot=9)
_e.dupliceer()
klopt(_e.tekst() == "say \U0001F389 hi\U0001F389 hi" and _e.textCursor().selectedText() == "\U0001F389 hi",
      f"duplicate a selection with an emoji: the whole copy is selected ({_e.textCursor().selectedText()!r})")
for _wat, _doe, _verwacht in (("duplicate", _e.dupliceer, 11), ("move down", lambda: _e.verplaats(1), 11),
                              ("comment", _e.commentaar, 7)):
    _emoji("\U0001F389 ab\nx = 1", 5, "python")
    _doe()
    klopt(_e.textCursor().position() == _verwacht,
          f"{_wat} on a line with an emoji: the cursor stays at the end of that line "
          f"({_e.textCursor().position()}, {_e.tekst()!r})")
_emoji("s = '\U0001F389\U0001F389'  # note", 0, "python")
app.processEvents()                              # (the colours of a new language come a moment later)
_kleuren = _e.document().firstBlock().layout().formats()
_noot = [f for f in _kleuren if f.start + f.length == len("s = '\U0001F389\U0001F389'  # note") + 2]
klopt(any(f.length == 6 for f in _noot), "the colours of the code start where the word starts, after an emoji too "
      f"({[(f.start, f.length) for f in _kleuren]})")
_emoji("a = '\U0001F389' + f(1)", 14, "python")
_paar = sorted(x.cursor.selectionStart() for x in _e.kaders.get("paar", [])) if hasattr(_e, "kaders") else None
klopt(_paar == [12, 14], f"the bracket that belongs to this one lights up, after an emoji too ({_paar})")
_vak = ed.tv.Vak("rechts")
_vak.zet(["\U0001F389 new words"], {0}, lambda _nr: [(2, 5)])
_gekleurd = [x.cursor.selectedText() for x in _vak.extraSelections()]
klopt(_gekleurd == ["new"], f"compare: the changed word is marked, after an emoji too ({_gekleurd})")
_vak = ed.tv.Vak("links")
_vak.resize(300, 200)
_asked_for: list[int] = []
_vak.zet([f"line {i}" for i in range(200)], set(range(200)), lambda nr: _asked_for.append(nr) or [])
_vak.show()
QTest.qWait(20)
klopt(_vak.on_screen()[0] == 0 < _vak.on_screen()[-1] < 20, f"compare: it starts at the top ({_vak.on_screen()})")
_vak.verticalScrollBar().setValue(3000)
klopt(max(_asked_for) > 100 and len(set(_asked_for)) < 60, f"compare: only words on screen are looked up ({set(_asked_for)})")
_asked_for.clear()
_vak.zet([f"row {i}" for i in range(30)], set(range(30)), lambda _nr: [(0, 3)])
klopt(not _asked_for, f"compare: the words of the old text are not looked up in the new one ({_asked_for})")
_wrong = []
for _ in range(300):                             # (only the part that changed is built again)
    _lines = [_rnd.choice(["a", "b", "", "\U0001F389"]) for _ in range(_rnd.randrange(1, 9))]
    _vak.zet(_lines, set(), lambda _nr: [])
    _blocks = [_vak.document().findBlockByNumber(i) for i in range(_vak.blockCount())]
    if [x.text() for x in _blocks] != _lines or {x.blockFormat().lineHeight() for x in _blocks} != {160.0}:
        _wrong.append(_lines)
klopt(not _wrong, f"compare: after each change exactly the new lines, all with the same height ({_wrong[:1]})")
_vak.close()
_em.close()

# ---------------------------------------------------------------- a file on a network drive that does not answer (B684)
import bugos_files_silent as _mute684  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402
from PySide6.QtCore import QEvent, QEventLoop  # noqa: E402
from PySide6.QtWidgets import QLabel  # noqa: E402

_nas684 = TMP / "nas"
_nas684.mkdir()
_drive684 = SilentDrive(_nas684, TMP / "proc684")
_on684, _asked684, _said684 = _drive684.on, _drive684.questions, []
_fout684, ed.Teksteditor._fout = ed.Teksteditor._fout, lambda self, kop, tekst: _said684.append((kop, tekst))
_sleeps684, _mute684.SLEEPS, _mute684.AT_WORK = (_mute684.SLEEPS, _mute684.AT_WORK), 1.6, 0.3
_text684 = "".join(f"line {i}\n" for i in range(300))


def _until684(true, seconds: float = 6) -> bool:
    """Wait until this is true, with a window that goes on. (QTest.qWait would hold up every other thread.)"""
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        loop = QEventLoop()
        QTimer.singleShot(10, loop.quit)
        loop.exec()
    return bool(true())


def _files684(**texts: str) -> list[Path]:
    """New files on the drive, that is on."""
    _on684.set()
    for name, text in texts.items():
        (_nas684 / f"{name}.txt").write_text(text)
    return [_nas684 / f"{name}.txt" for name in texts]


def _off684() -> None:
    _on684.clear()
    _asked684.clear()
    _said684.clear()
    _mute684._heard.clear()


def _bar684(w) -> tuple[str, str]:
    """The bar above the text, and its buttons."""
    if w.banner_rand.isHidden():
        return "", ""
    return w.banner.tekst.text(), ", ".join(k.text() for k in (w.herlaad, w.negeer) if k.isVisibleTo(w))


_waits684, _away684 = "Wachten op de schijf…", "'{}' staat op een schijf die niet reageert."
_drive684.start()
_drive684.mount()
try:
    _one684, _two684 = _files684(one=_text684, two="two\n")
    _here684 = TMP / "here.txt"
    _here684.write_text("here\n")
    # The last session comes back: a tab whose drive is off does not hold up the window, and is not lost.
    _was684 = {"id": "a" * 16, "path": str(_one684), "encoding": "utf-8", "eol": "\n", "modified": False, "buffer": False, "cursor": 1200,
               "anchor": 1190, "scroll": 100, "hscroll": 0, "stamp": None, "digest": None, "language": "python", "indent": "  "}
    _off684()
    _began684 = time.monotonic()
    _w684 = ed.Teksteditor([str(_here684)], {"tabs": [_was684, {**_was684, "id": "b" * 16, "path": str(_two684)}], "active": 0, "size": [900, 600]})
    _w684.show()
    _took684 = time.monotonic() - _began684
    _tabs684 = _w684.bladen()
    klopt([b.pad for b in _tabs684] == [_one684, _two684, _here684] and _tabs684[-1].tekst() == "here\n" and _took684 < 1.5 and not _asked684,
          f"B684: with its drive off the session comes back at once ({_took684:.1f} s, {[b.pad.name for b in _tabs684]}, {_asked684})")
    _w684.show_tab(_tabs684[0])
    _w684.resize(900, 600)
    _first684 = _bar684(_w684)
    _until684(lambda: _bar684(_w684)[0] == _waits684)
    _then684 = _bar684(_w684)
    _until684(lambda: _bar684(_w684)[0] not in ("", _waits684))
    klopt([_first684, _then684, _bar684(_w684)] == [("", ""), (_waits684, ""), (_away684.format("one.txt"), "Opnieuw laden")],
          f"B684: the bar says that it waits, and later that the drive does not respond ({_first684}, {_then684}, {_bar684(_w684)})")
    QTest.keyClicks(_tabs684[0], "x")
    _w684.tijd_datum()
    _w684.zet_codering("utf-16-le")
    _w684.zet_regeleinde("\r\n")
    _dead684 = [_w684.opslaan(), _w684.opslaan_als(), _w684.vergelijk(_here684)]
    _grey684 = [a.isEnabled() for a in (_w684.a_opslaan, _w684.a_opslaan_als, _w684.a_vervangen, _w684.a_vergelijk, *_w684._edit_actions)]
    klopt(_tabs684[0].tekst() == "" and not _tabs684[0].document().isModified() and _dead684 == [False] * 3 and not any(_grey684)
          and not _asked684, f"B684: until its text is there, nothing can be typed or saved ({_dead684}, {_grey684}, {_asked684})")
    klopt(all(w.isHidden() for w in (_w684.plek, _w684.tekens, _w684.taal_knop, _w684.stap_knop, _w684.codering_knop, _w684.einde_knop)),
          "B684: and the status bar tells nothing that is not known")
    klopt(_w684.session_state()["tabs"][0] == _was684, f"B684: the session keeps the tab as it was ({_w684.session_state()['tabs'][0]})")
    _on684.set()
    _until684(lambda: not any(b.waits for b in _w684.bladen()))
    _until684(lambda: _tabs684[0].verticalScrollBar().value() == 100)
    _b684 = _tabs684[0]
    klopt(_b684.tekst() == _text684 and _tabs684[1].tekst() == "two\n" and not _b684.isReadOnly() and not _b684.document().isModified()
          and (_b684.textCursor().anchor(), _b684.textCursor().position(), _b684.verticalScrollBar().value()) == (1190, 1200, 100)
          and (_b684.taal.sleutel, _b684.stap) == ("python", "  ") and _bar684(_w684) == ("", "") and not _said684,
          f"B684: the drive is back: the text comes by itself, with the cursor, the place and the language of last time "
          f"({len(_b684.tekst())}, {_b684.textCursor().position()}, {_b684.verticalScrollBar().value()}, {_b684.taal.sleutel}, {_bar684(_w684)})")
    klopt(_w684.a_opslaan.isEnabled() and all(a.isEnabled() for a in _w684._edit_actions) and not _w684.codering_knop.isHidden()
          and _w684.session_state()["tabs"][0]["cursor"] == 1200, "B684: and then everything can be done with it")

    # Changed by another program while the drive was off: you hear it later, and the window does not wait for it.
    _files684(one="new\n")
    _off684()
    _w684._look_outside(_b684)
    _silent684 = (_b684.tekst() == _text684, _bar684(_w684), list(_asked684))
    _on684.set()
    _until684(lambda: _b684.tekst() == "new\n")
    klopt(_silent684 == (True, ("", ""), []) and _b684.tekst() == "new\n" and not _b684.document().isModified(),
          f"B684: a change of another program is seen when the drive is back ({_silent684}, {_b684.tekst()!r})")

    # Saving: the window says that it waits. Cancel means that nothing comes on the drive any more, also not later.
    def _asleep684(work, answer) -> tuple:
        """What work() gives on a drive that is asleep, and what the small window says; then answer(that window)."""
        seen: list[str] = []

        def look() -> None:
            window = next((x for x in QApplication.topLevelWidgets() if isinstance(x, ed.FileProgress) and x.isVisible()), None)
            if window is None:
                QTimer.singleShot(20, look)
                return
            seen.append(window.uitleg.text())
            answer(window)

        QTimer.singleShot(0, look)
        return work(), seen

    _w684.show_tab(_b684)
    _b684.setPlainText("mine\n")
    _b684.document().setModified(True)
    _off684()
    _saved684 = _asleep684(_w684.opslaan, lambda window: window.reject())
    _still684 = _b684.document().isModified()
    _on684.set()
    _until684(lambda: not _mute684._open, 2)
    _until684(lambda: False, 0.3)
    klopt(_saved684 == (False, [_waits684]) and _still684 and _one684.read_text() == "new\n" and not _asked684 and not _said684,
          f"B684: save on a drive that is off, and Cancel ({_saved684}, {_one684.read_text()!r}, {_asked684}, {_said684})")
    _off684()
    _saved684 = _asleep684(_w684.opslaan, lambda window: _on684.set())
    klopt(_saved684 == (True, [_waits684]) and not _b684.document().isModified() and _one684.read_text() == "mine\n" and not _asked684,
          f"B684: save on a drive that wakes up ({_saved684}, {_one684.read_text()!r}, {_asked684})")
    _w684._look_outside(_b684)
    klopt(_bar684(_w684) == ("", ""), f"B684: and that is no change of another program ({_bar684(_w684)})")

    # Compare, Go to file and Replace in folder: they wait for the drive, and Cancel stops them.
    _others684 = _files684(old="old\n", more="old\n")
    _w684.verkenner.map = _nas684
    _w684.zoekbalk.veld.setText("old")
    _w684.zoekbalk.door.setText("new")
    _yes684, ed.vraag_ja = ed.vraag_ja, lambda *_a, **_k: True
    _came684 = {}
    for _what684, _work684 in (("compare", lambda: _w684.vergelijk(_others684[0])), ("go to file", lambda: _w684.toon_bestanden() or _w684.palet.isVisible()),
                               ("replace", _w684.vervang_in_map)):
        for _how684, _answer684 in (("cancel", lambda window: window.reject()), ("wakes up", lambda window: _on684.set())):
            _off684()
            _did684 = _asleep684(_work684, _answer684)
            _on684.set()
            _until684(lambda: not _mute684._open, 2)
            _came684[_what684, _how684] = (*_did684, [_drive684._me.__setattr__("busy", True) or f.read_text() for f in _others684], list(_asked684))
            _drive684._me.busy = False
            _w684.stop_vergelijken()
            _w684.palet.hide()
    ed.vraag_ja = _yes684
    _old684, _new684 = ["old\n"] * 2, ["new\n"] * 2
    klopt(_came684 == {("compare", "cancel"): (False, [_waits684], _old684, []), ("compare", "wakes up"): (True, [_waits684], _old684, []),
                       ("go to file", "cancel"): (False, [_waits684], _old684, []), ("go to file", "wakes up"): (True, [_waits684], _old684, []),
                       ("replace", "cancel"): (0, [_waits684], _old684, []), ("replace", "wakes up"): (2, [_waits684], _new684, [])},
          f"B684: compare, go to a file and replace in a folder wait for the drive, or stop ({_came684})")

    # A file that you open yourself: the same, and only then a message when it cannot be opened.
    _files684(three="three\n")
    _off684()
    _new684 = _w684.open_bestand(_nas684 / "three.txt")
    _gone684 = _w684.open_bestand(_nas684 / "photo.txt")
    _wait684 = [(b.waits, b.naam()) for b in (_new684, _gone684)]
    (_nas684 / "photo.txt").write_bytes(b"\0" * 90)
    _on684.set()
    _until684(lambda: not any(b.waits for b in _w684.bladen()))
    klopt(_wait684 == [(True, "three.txt"), (True, "photo.txt")] and _new684.tekst() == "three\n" and _gone684 not in _w684.bladen()
          and [kop for kop, _tekst in _said684] == ["'photo.txt' openen lukte niet"] and not _asked684,
          f"B684: files that you open while the drive is off ({_wait684}, {_new684.tekst()!r}, {_said684}, {_asked684})")

    # A drive that says itself that it is gone: that is no file that is gone.
    _gone684 = OSError(errno.ENOTCONN, "gone")
    _lees684, _n684 = te.lees, []

    def _no_connection684(path):
        _n684.append(path)
        raise _gone684

    _said684.clear()
    te.lees = _no_connection684
    _new684 = _w684.open_bestand(_two684.with_name("four.txt"))
    _until684(lambda: False, 0.2)
    klopt((_new684.waits, _bar684(_w684), len(_n684), _said684) == (True, (_away684.format("four.txt"), "Opnieuw laden"), 1, []),
          f"B684: no connection: the bar says so at once ({_new684.waits}, {_bar684(_w684)}, asked {len(_n684)} times, {_said684})")
    _w684.herlaad.click()
    klopt((_new684.waits, _bar684(_w684)[1], len(_n684)) == (True, "Opnieuw laden", 2), f"B684: Reload asks it again ({len(_n684)})")
    te.lees = _lees684
    _files684(four="four\n")
    _w684.herlaad.click()
    _until684(lambda: not _new684.waits)
    klopt(_new684.tekst() == "four\n" and _bar684(_w684) == ("", ""), f"B684: and then the text is there ({_new684.tekst()!r}, {_bar684(_w684)})")
    klopt(te.fout_uitleg(_gone684) == te.fout_uitleg(_gone684, saving=True) == "De schijf reageert niet.",
          f"B684: the words for it ({te.fout_uitleg(_gone684)})")
    _w684.close()

    # The explorer: the window comes at once, and the tree when its drive answers.
    def _tree684(boom, index=None, deep: int = 0) -> list[str]:
        """What a tree shows: two spaces for each folder around it, '*' for the row that is chosen."""
        index, rows = boom.rootIndex() if index is None else index, []
        for i in range(boom.model().rowCount(index)):
            row = boom.model().index(i, 0, index)
            rows.append("  " * deep + row.data() + (" *" if row == boom.currentIndex() else ""))
            rows += _tree684(boom, row, deep + 1) if boom.isExpanded(row) else []
        return rows

    def _seen684(window) -> list[str]:
        """What the explorer shows: the tree, or what it says in place of it."""
        page = window.verkenner.stapel.currentWidget()
        return _tree684(page) if page is window.verkenner.boom else [page.text()] if isinstance(page, QLabel) else ["no folder"]

    _project684, _all684 = _nas684 / "project", ["src", "  deep", "    found.txt *", "Zebra", "part 2.txt", "part 10.txt"]
    _on684.set()
    for _f684 in ("src/deep/found.txt", "Zebra/z.txt", "part 10.txt", "part 2.txt", ".hidden"):
        (_project684 / _f684).parent.mkdir(parents=True, exist_ok=True)
        (_project684 / _f684).write_text("found\n")
    (_project684 / "nowhere.txt").symlink_to(TMP / "not there")
    _inst684 = ed.lees_instellingen()
    ed.bewaar_instellingen({**_inst684, "map": str(_project684), "zijbalk": True})
    _off684()
    _began684 = time.monotonic()
    _e684 = ed.Teksteditor([str(_project684 / "src" / "deep" / "found.txt")])
    _e684.show()
    _took684 = time.monotonic() - _began684
    _first684 = _seen684(_e684)
    _until684(lambda: _seen684(_e684) == [_waits684])
    _then684 = _seen684(_e684)
    klopt((_first684, _then684, _e684.verkenner.map, _asked684) == ([], [_waits684], _project684, []) and _took684 < 1.5,
          f"B684: the explorer waits for the drive of its folder ({_took684:.1f} s, {_first684}, {_then684}, {_asked684})")
    _on684.set()
    _until684(lambda: _seen684(_e684) == _all684)
    klopt(_seen684(_e684) == _all684, f"B684: and then the tree is there, with the file that you work on ({_seen684(_e684)})")

    # A drive that says itself that it is gone. When you come back to the window it is there again.
    _drive684.error = errno.EHOSTDOWN
    _e684.zet_map(_project684 / "src")
    _gone684 = _seen684(_e684)
    _drive684.error = 0
    app.sendEvent(_e684, QEvent(QEvent.Type.ActivationChange))
    klopt((_gone684, _seen684(_e684)) == ([_away684.format("src")], ["deep"]),
          f"B684: a drive that is gone, and there again when you come back ({_gone684}, {_seen684(_e684)})")

    # A folder on this computer with a shortcut to the drive in it: only that one waits.
    _near684 = TMP / "near684"
    _near684.mkdir()
    (_near684 / "a.txt").write_text("a\n")
    (_near684 / "far").symlink_to(_project684)
    _off684()
    _e684.zet_map(_near684)
    _boom684 = _e684.verkenner.boom
    _far684 = _boom684.model().index(0, 0, _boom684.rootIndex())
    _tabs684 = len(_e684.bladen())
    QTest.mouseClick(_boom684.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _boom684.visualRect(_far684).center())
    _grey684 = (_seen684(_e684), bool(_far684.flags() & Qt.ItemFlag.ItemIsEnabled), _far684.data(Qt.ItemDataRole.ToolTipRole),
                len(_e684.bladen()) - _tabs684)
    _on684.set()
    _until684(lambda: _far684.flags() & Qt.ItemFlag.ItemIsEnabled)
    _boom684.expand(_far684)
    _until684(lambda: len(_seen684(_e684)) > 2)
    klopt(_grey684 == (["far", "a.txt"], False, _away684.format("far"), 0) and not _asked684,
          f"B684: a shortcut to the drive is grey and says why ({_grey684}, {_asked684})")
    klopt(_seen684(_e684) == ["far", "  src", "  Zebra", "  part 2.txt", "  part 10.txt", "a.txt"] and not _far684.data(Qt.ItemDataRole.ToolTipRole),
          f"B684: until the drive answers ({_seen684(_e684)}, {_far684.data(Qt.ItemDataRole.ToolTipRole)!r})")
    _e684.close()
    ed.bewaar_instellingen(_inst684)
finally:
    _drive684.stop()
    ed.Teksteditor._fout = _fout684
    _mute684.SLEEPS, _mute684.AT_WORK = _sleeps684

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
# Skip Qt's teardown: tearing down the widgets at interpreter exit can segfault (exit code 139 in CI)
# after every check has passed.
sys.stdout.flush()
os._exit(1 if fouten else 0)
