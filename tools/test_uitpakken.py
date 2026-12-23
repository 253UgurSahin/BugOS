#!/usr/bin/env python3
"""Test van Uitpakken (bugos-uitpakken): kijken wat in een zip zit, alles uitpakken, een deel uitpakken, een
wachtwoord, gevaarlijke archieven (zip slip), losse .gz-bestanden, 7z, inpakken als zip, en de opdrachten die
Bestanden gebruikt (--uitpakken en --inpakken).

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_uitpakken.py

Alles twee keer: met libarchive (zoals op BugOS) en met alleen Python (BUGOS_GEEN_LIBARCHIVE=1).
"""
from __future__ import annotations

import base64
import contextlib
import ctypes
import errno
import gzip
import importlib.machinery
import importlib.util
import io
import lzma
import os
import resource
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
import zlib
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-uitpak-test-"))
(TMP / "thuis" / ".config").mkdir(parents=True)
os.environ.update(HOME=str(TMP / "thuis"), XDG_CONFIG_HOME=str(TMP / "thuis" / ".config"),
                  XDG_CACHE_HOME=str(TMP / "thuis" / ".cache"), LC_ALL="nl_NL.UTF-8", LANGUAGE="nl",
                  XDG_RUNTIME_DIR=str(TMP), BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"),
                  BUGOS_MEERDERE="1")
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_uitpakken as up  # noqa: E402

# ------------------------------------------------------------------------------------------------ de archieven
A = TMP / "archieven"
A.mkdir()
BOEK = TMP / "bron" / "boek"
(BOEK / "hoofdstuk").mkdir(parents=True)
(BOEK / "a.txt").write_text("hallo\n")
(BOEK / "hoofdstuk" / "b.txt").write_text("tweede\n")
(BOEK / "script.sh").write_text("#!/bin/sh\necho hoi\n")
os.chmod(BOEK / "script.sh", 0o755)
GROOT = os.urandom(300_000)
(BOEK / "groot.bin").write_bytes(GROOT)


def maak_zip(pad: Path, bestanden: dict[str, bytes], mappen=True) -> None:
    with zipfile.ZipFile(pad, "w", zipfile.ZIP_DEFLATED) as z:
        for naam, data in bestanden.items():
            z.writestr(naam, data)


with zipfile.ZipFile(A / "boek.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(BOEK.rglob("*")):
        z.write(p, str(p.relative_to(BOEK.parent)))
with tarfile.open(A / "boek.tar.gz", "w:gz") as tf:
    tf.add(BOEK, "boek")
# Losse bestanden bovenin (geen map eromheen): dan komt er een map met de naam van de zip.
maak_zip(A / "los.zip", {"een.txt": b"1", "twee.txt": b"2", "map/drie.txt": b"3"})
# Zonder mappen erin genoemd (zoals veel Windows-zips): toch als mappen te zien.
maak_zip(A / "zondermap.zip", {"x/y/z.txt": b"z"})
# Een zip met Windows-scheidingstekens.
maak_zip(A / "windows.zip", {"docs\\brief.txt": b"brief"})
maak_zip(A / "windows-setup.zip", {"Tool\\Setup.msi": b"msi", "Tool\\data\\files.dat": b"dat", "readme.txt": b"r"})
# B120: names that not every drive can have. 140 Russian letters are fine on Windows and 260 bytes on Linux, which has room for 255.
LONG = "Договор аренды нежилого помещения " * 4
maak_zip(A / "long.zip", {"a.txt": b"a", f"{LONG}1.pdf": b"first", f"{LONG}2.pdf": b"second", f"{LONG}/in it.txt": b"deep", "z.txt": b"z"})
maak_zip(A / "strange.zip", {"a.txt": b"a", "What now?.pdf": b"pdf", "why?/b.txt": b"b", "z.txt": b"z"})
maak_zip(A / "What now?.zip", {"What now?/a.txt": b"a", "What now?/b.txt": b"b"})


@contextlib.contextmanager
def usb_stick():
    """The drive answers as exFAT does: EINVAL to a name with one of ? * : " < > |, and EPERM to a link."""
    echt = {naam: getattr(os, naam) for naam in ("mkdir", "replace", "symlink")}

    def as_exfat(naam: str, welk: int):
        def call(*a, **k):
            if set('?*:"<>|') & set(os.path.basename(os.fspath(a[welk]))):
                raise OSError(errno.EINVAL, "Invalid argument", os.fspath(a[welk]))
            return echt[naam](*a, **k)
        return call

    def no_links(_naar, link, *_a, **_k):
        raise PermissionError(errno.EPERM, "Operation not permitted", os.fspath(link))
    os.mkdir, os.replace, os.symlink = as_exfat("mkdir", 0), as_exfat("replace", 1), no_links
    try:
        yield
    finally:
        for naam, was in echt.items():
            setattr(os, naam, was)


@contextlib.contextmanager
def small_drive():
    """Files of more than 1 MB get the answer that FAT gives to files of more than 4 GB (EFBIG)."""
    was = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (1_000_000, was[1]))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, was)


TE_GROOT = "groter dan 4 GB, en dat past niet op deze schijf"
FILM = {"film/a.txt": b"a", "film/film.mkv": b"x" * 3_000_000, "film/z.txt": b"z"}
maak_zip(A / "film.zip", FILM)
with tarfile.open(A / "film.tar.xz", "w:xz", preset=0) as tf:
    for naam, inhoud in FILM.items():
        ti = tarfile.TarInfo(naam)
        ti.size = len(inhoud)
        tf.addfile(ti, io.BytesIO(inhoud))
GEEN_TEKEN = 'de naam heeft een teken dat deze schijf niet kent (zoals : ? * of ")'
GEEN_LINK = "een snelkoppeling, en die kan deze schijf niet bewaren"
# Zip slip: namen die buiten de map willen, en een link naar buiten.
with zipfile.ZipFile(A / "kwaad.zip", "w") as z:
    z.writestr("../buiten.txt", "x")
    z.writestr("/tmp/absoluut.txt", "x")
    z.writestr("C:\\Windows\\c.txt", "x")
    z.writestr("goed/ok.txt", "ok")
    i = zipfile.ZipInfo("goed/linkbuiten")
    i.external_attr = 0o120777 << 16
    z.writestr(i, "../../../../etc/passwd")
    i = zipfile.ZipInfo("goed/linkbinnen")
    i.external_attr = 0o120777 << 16
    z.writestr(i, "ok.txt")
with tarfile.open(A / "kwaad.tar", "w") as tf:
    ti = tarfile.TarInfo("map/a.txt")
    ti.size = 3
    tf.addfile(ti, io.BytesIO(b"hoi"))
    ti = tarfile.TarInfo("map/hard")
    ti.type = tarfile.LNKTYPE
    ti.linkname = "map/a.txt"
    tf.addfile(ti)
    ti = tarfile.TarInfo("map/hardbuiten")
    ti.type = tarfile.LNKTYPE
    ti.linkname = "/etc/passwd"
    tf.addfile(ti)
    ti = tarfile.TarInfo("map/sym")
    ti.type = tarfile.SYMTYPE
    ti.linkname = "/etc/passwd"
    tf.addfile(ti)
    ti = tarfile.TarInfo("map/apparaat")
    ti.type = tarfile.CHRTYPE
    tf.addfile(ti)
    # Eerst een link 'map/via' naar buiten, dan een bestand 'map/via/x' erdoor: mag nooit buiten komen.
    ti = tarfile.TarInfo("map/via")
    ti.type = tarfile.SYMTYPE
    ti.linkname = str(TMP / "buiten_via")
    tf.addfile(ti)
    ti = tarfile.TarInfo("map/via/x.txt")
    ti.size = 1
    tf.addfile(ti, io.BytesIO(b"x"))
(TMP / "buiten_via").mkdir()
# A symlink whose target only leaves the folder once the links it goes through exist (a -> r1/r2/../geheim.txt,
# then r1 -> . and r2 -> .), and a hard link that then copies through it. And a link that legitimately uses '..'.
(TMP / "geheim.txt").write_text("secret")
with tarfile.open(A / "kwaad_link.tar", "w") as tf:
    ti = tarfile.TarInfo("a")
    ti.size = 3
    tf.addfile(ti, io.BytesIO(b"hoi"))
    for naam, naar in (("a", "r1/r2/../geheim.txt"), ("r1", "."), ("r2", ".")):
        ti = tarfile.TarInfo(naam)
        ti.type = tarfile.SYMTYPE
        ti.linkname = naar
        tf.addfile(ti)
    ti = tarfile.TarInfo("h")
    ti.type = tarfile.LNKTYPE
    ti.linkname = "a"
    tf.addfile(ti)
    ti = tarfile.TarInfo("lib/cli.js")
    ti.size = 2
    tf.addfile(ti, io.BytesIO(b"js"))
    ti = tarfile.TarInfo("bin/cli")
    ti.type = tarfile.SYMTYPE
    ti.linkname = "../lib/cli.js"
    tf.addfile(ti)
    # A file that a symlink then replaces: a hard link to that name must not copy through the symlink.
    ti = tarfile.TarInfo("b")
    ti.size = 2
    tf.addfile(ti, io.BytesIO(b"bb"))
    ti = tarfile.TarInfo("b")
    ti.type = tarfile.SYMTYPE
    ti.linkname = "lib/cli.js"
    tf.addfile(ti)
    ti = tarfile.TarInfo("hb")
    ti.type = tarfile.LNKTYPE
    ti.linkname = "b"
    tf.addfile(ti)
# An ordinary backup, with the names that 'tar czf backup.tar.gz .' gives (B103).
with tarfile.open(A / "backup.tar.gz", "w:gz") as tf:
    for naam, inhoud in (("./", None), ("./notes.txt", b"hello"), ("./photos/", None), ("./photos/a.jpg", b"jpg"),
                         ("./photos/2025/b.jpg", b"jpg2")):
        ti = tarfile.TarInfo(naam)
        ti.type, ti.mode, ti.size = (tarfile.DIRTYPE, 0o755, 0) if inhoud is None else (tarfile.REGTYPE, 0o644, len(inhoud))
        tf.addfile(ti, io.BytesIO(inhoud or b""))
# An ordinary release: its files, a link 'current' to the newest one, and a hard link (B077).
with tarfile.open(A / "release.tar.gz", "w:gz") as tf:
    for naam, inhoud in (("tool-2.1/run", b"#!"), ("notes.txt", b"new notes")):
        ti = tarfile.TarInfo(naam)
        ti.size = len(inhoud)
        tf.addfile(ti, io.BytesIO(inhoud))
    for naam, soort_, naar in (("current", tarfile.SYMTYPE, "tool-2.1"), ("second", tarfile.LNKTYPE, "notes.txt")):
        ti = tarfile.TarInfo(naam)
        ti.type, ti.linkname = soort_, naar
        tf.addfile(ti)
# B239: one file with three names, and a name of a file that is not in the archive.
with tarfile.open(A / "names.tar.gz", "w:gz") as tf:
    for naam, naar in (("a/one.txt", ""), ("a/two.txt", "a/one.txt"), ("a/three.txt", "./a/one.txt"), ("a/lost.txt", "b/gone.txt")):
        ti = tarfile.TarInfo(naam)
        ti.type, ti.linkname, ti.size = (tarfile.LNKTYPE, naar, 0) if naar else (tarfile.REGTYPE, "", 5)
        tf.addfile(ti, io.BytesIO(b"hello"))
# B237: an image of a drive begins with zeros, and to a tar those are its end.
IMAGE = b"\0" * 5000 + b"partition" + b"\0" * 5000
(A / "stick.img.gz").write_bytes(gzip.compress(IMAGE))
(A / "stick.img.xz").write_bytes(lzma.compress(IMAGE))
# B088: a starter that calls itself Invoice.pdf. Executable, it would run its command at a double-click without a question; as
# a file, a hard link or a link (to a file that comes later, or to one that is already there).
STARTER = b"[Desktop Entry]\nType=Application\nName=Invoice.pdf\nIcon=application-pdf\nExec=touch /tmp/ran\n"
with tarfile.open(A / "invoice.tar.gz", "w:gz") as tf:
    for naam, naar in (("Invoice.desktop", ""), ("SHOUT.DESKTOP", ""), ("tool.sh", ""), ("payload", ""), ("hard.desktop", "=payload"),
                       ("link.desktop", "step"), ("step", "later"), ("later", ""), ("mine.desktop", "mine.sh"), ("ok.desktop", "Invoice.desktop")):
        ti = tarfile.TarInfo(naam)
        ti.mode, ti.size = 0o755, 0 if naar else len(STARTER)
        if naar:
            ti.type, ti.linkname = tarfile.LNKTYPE if naar[0] == "=" else tarfile.SYMTYPE, naar.lstrip("=")
        tf.addfile(ti, io.BytesIO(STARTER))
# B079: names from before UTF-8. A zip of an older Windows has them in the DOS code page, a tar of an old Linux in Latin.
LETTERS = {"José.txt": b"letter of Jose", "Josè.txt": b"another file", "Zoë.txt": b"Zoe with e", "Zoï.txt": b"Zoi with i"}


def dos_zip(pad: Path, bestanden: dict[str, bytes]) -> None:
    """A zip as 'Send to > Compressed folder' of an older Windows writes it: no mark that says the names are UTF-8."""
    lokaal = centraal = b""
    for naam_, inhoud in bestanden.items():
        ruw, crc, n = naam_.encode("cp850"), zlib.crc32(inhoud), len(inhoud)
        centraal += struct.pack("<IHHHHHHIIIHHHHHII", 0x02014b50, 20, 20, 0, 0, 0, 0x5821, crc, n, n, len(ruw), 0, 0, 0, 0, 0,
                                len(lokaal)) + ruw
        lokaal += struct.pack("<IHHHHHIIIHH", 0x04034b50, 20, 0, 0, 0, 0x5821, crc, n, n, len(ruw), 0) + ruw + inhoud
    pad.write_bytes(lokaal + centraal + struct.pack("<IHHHHIIH", 0x06054b50, 0, 0, len(bestanden), len(bestanden),
                                                    len(centraal), len(lokaal), 0))


dos_zip(A / "brieven.zip", LETTERS)
with tarfile.open(A / "brieven.tar", "w", format=tarfile.GNU_FORMAT, encoding="latin-1") as tf:
    for naam, inhoud in LETTERS.items():
        ti = tarfile.TarInfo(naam)
        ti.size = len(inhoud)
        tf.addfile(ti, io.BytesIO(inhoud))
    for naam, soort_ in (("Café", tarfile.SYMTYPE), ("Cafè", tarfile.LNKTYPE)):
        ti = tarfile.TarInfo(naam)
        ti.type, ti.linkname = soort_, "Zoë.txt"
        tf.addfile(ti)
# Losse ingepakte bestanden.
import bz2 as _bz2  # noqa: E402
import gzip as _gzip  # noqa: E402
import lzma as _lzma  # noqa: E402

(A / "rapport.txt.gz").write_bytes(_gzip.compress(b"rapport\n"))
(A / "rapport.txt.xz").write_bytes(_lzma.compress(b"rapport xz\n"))
(A / "rapport.txt.bz2").write_bytes(_bz2.compress(b"rapport bz2\n"))
# Een tar die toch .gz heet.
with tarfile.open(A / "vermomd.gz", "w:gz") as tf:
    tf.add(BOEK / "a.txt", "binnen/a.txt")
# Kapot en geen archief.
data = (A / "boek.zip").read_bytes()
(A / "half.zip").write_bytes(data[: len(data) // 2])
(A / "geen.zip").write_text("Dit is gewoon tekst.\n")
# Een zip met een wachtwoord (ZipCrypto, zoals Windows en 7-Zip standaard doen).
HEEFT_ZIP = shutil.which("zip") is not None
if HEEFT_ZIP:
    subprocess.run(["zip", "-q", "-P", "geheim", "-r", str(A / "geheim.zip"), "boek"], cwd=BOEK.parent, check=True)


def maak_7z(pad: Path) -> bool:
    """Een 7z maken met libarchive zelf (er is geen 7z-programma nodig)."""
    try:
        lib = ctypes.CDLL("libarchive.so.13")
    except OSError:
        return False
    p, i = ctypes.c_void_p, ctypes.c_int
    for n, r, a in (("archive_write_new", p, []), ("archive_write_set_format_7zip", i, [p]),
                    ("archive_write_open_filename", i, [p, ctypes.c_char_p]), ("archive_entry_new", p, []),
                    ("archive_entry_set_pathname", None, [p, ctypes.c_char_p]),
                    ("archive_entry_set_size", None, [p, ctypes.c_int64]),
                    ("archive_entry_set_filetype", None, [p, ctypes.c_uint]),
                    ("archive_entry_set_perm", None, [p, ctypes.c_uint]), ("archive_write_header", i, [p, p]),
                    ("archive_write_data", ctypes.c_ssize_t, [p, ctypes.c_char_p, ctypes.c_size_t]),
                    ("archive_entry_free", None, [p]), ("archive_write_close", i, [p]),
                    ("archive_write_free", i, [p])):
        f = getattr(lib, n)
        f.restype, f.argtypes = r, a
    a = lib.archive_write_new()
    if lib.archive_write_set_format_7zip(a) != 0:
        return False
    lib.archive_write_open_filename(a, os.fsencode(pad))
    for naam, inhoud in (("fotos/een.txt", b"een"), ("fotos/twee.txt", b"twee"), ("lees mij.txt", b"lees")):
        e = lib.archive_entry_new()
        lib.archive_entry_set_pathname(e, naam.encode())
        lib.archive_entry_set_size(e, len(inhoud))
        lib.archive_entry_set_filetype(e, 0o100000)
        lib.archive_entry_set_perm(e, 0o644)
        lib.archive_write_header(a, e)
        lib.archive_write_data(a, inhoud, len(inhoud))
        lib.archive_entry_free(e)
    lib.archive_write_close(a)
    lib.archive_write_free(a)
    return True


HEEFT_7Z = maak_7z(A / "vak.7z")


# B082: a RAR (4) with a password, by hand (nothing here makes a RAR). WinRAR's 'store': the file in it is not compressed, only
# encrypted. In the second one the names are protected too.
def rar_block(kind: int, flags: int, body: bytes) -> bytes:
    rest = struct.pack("<BHH", kind, flags, 7 + len(body)) + body
    return struct.pack("<H", zlib.crc32(rest) & 0xFFFF) + rest


def make_rar(path: Path, main_flags: int, files: dict[str, tuple[bytes, int]]) -> None:
    out = b"Rar!\x1a\x07\x00" + rar_block(0x73, main_flags, b"\0" * 6)
    for name, (data, flags) in files.items():
        out += rar_block(0x74, 0x8000 | flags, struct.pack("<IIBIIBBHI", len(data), len(data), 2, zlib.crc32(data), 0x58210000, 29,
                                                            0x30, len(name), 0x20) + name.encode()) + data
    path.write_bytes(out + rar_block(0x7b, 0x4000, b""))


make_rar(A / "movie.rar", 0, {"movie/readme.txt": (b"about the film\n", 0), "movie/film.mkv": (b"0123456789abcdef", 4)})
make_rar(A / "movie-names.rar", 0x80, {"film.mkv": (b"0123456789abcdef", 4)})

# B081: two 7z files with a password ('geheim'), made with 7-Zip: 'boek' with four files in it. In the second one the names are
# protected too.
(A / "secret.7z").write_bytes(base64.b64decode(
    "N3q8ryccAATpFpS96QAAAAAAAAAiAAAAAAAAAMIkl3GjwSsTkP9F2b/T9xmzrS7QGawnqWQJ4/3x+Mho+/n344kTKR4Qyu2nCOCGnBxOwi4AAIEz"
    "B64P0QDUPKCKabDjxAD69FhUvgEjbQXIqtrLqUgRoe+jrkTP3uBoKzfYJXbhoqLOh+dotkXrRyy1S55W1rKHdzYBY5mWY0OBbcl1LmfR8lJErWq/"
    "DzUyf/MqMDeWRT5bPQnoDyQ88Utvd+ALH+qkK/lPbEIBKqBUDDGGF/aPkuKcwtVhsBw36HFT4df2r3X8IVZDR0y1y3nKCkSmhUU8q2GC2ZJx0OJ7"
    "OulO8Y2Zd5sZqe4AABcGMAEJgLkABwsBAAEjAwEBBV0AEAAADIFWCgHtDQwqAAA="))
(A / "secret-names.7z").write_bytes(base64.b64decode(
    "N3q8ryccAAQ/lcqh8AAAAAAAAAA+AAAAAAAAAPO62V91UKB25mcuY0DwhlEscRTM+OSS4lK/DDR4jKm9EOHGrfbTEkmYFY6PCBXUKzBpNNELEVQX"
    "/4BmwKkNHvMC6R9prgPnlEd7a/zR2kEv7aVutS2RkXbpTHjMHYQnqv7q0M+OI+CT6L14tZryKs2KoVQlhySy66RTH2pRg342iZmJLshj2pKHw0Rs"
    "E3LqLLnVYloLRj6BDT36GjKP5AFwsoA08d0M1ZQ8hy/y+ba7sYOCSe0G1yfUuGDgGjwojIJkWZJaPfBLe2o2c+EEtuPTslYqL04zHKK7mWOEe5o2"
    "JB/uWl/A2T63cv+WSVPD6+jlWQEXBjABCYDAAAcLAQACJAbxBwESUw8MYr6wA70D0E7zGnQGTZoDIwMBAQVdABAAAAEADIC4gVYKAfKToMQAAA=="))
BOEK_7Z = {"boek": "/", "boek/a.txt": "hallo\n", "boek/hoofdstuk": "/", "boek/hoofdstuk/b.txt": "tweede\n", "boek/leeg.txt": "",
           "boek/script.sh": "#!/bin/sh\necho hoi\n"}
# A stand-in for the 7z program, for a computer without it: its answers for these two files, as 7-Zip 26.06 gave them. With a wrong
# password it writes as many bytes, but nonsense (as the real one does with files that were stored without compression).
SEVEN = TMP / "seven"
SEVEN.mkdir()
(SEVEN / "7z").write_text(f"""#!{sys.executable}
import sys, time
open({str(SEVEN / "log")!r}, "a").write(repr(sys.argv) + "\\n")
name = sys.argv[-1]
right = sys.stdin.readline() == "geheim\\n"
if sys.argv[1] == "l":
    if "names" in name:
        print("\\nEnter password (will not be echoed):")
        if not right:
            sys.stderr.write("ERROR: Cannot open encrypted archive. Wrong password?")
            sys.exit(2)
    for path, size, attributes, crc in (("film.mkv", 3000000, "A -rw-r--r--", "{zlib.crc32(b'x' * 3000000):08X}"),
                                        ("a.txt", 6, "A -rw-r--r--", "C3BA96E0")) if "film" in name else (
                                        ("boek", 0, "D drwxr-xr-x", ""), ("boek/hoofdstuk", 0, "D drwxr-xr-x", ""),
                                        ("boek/leeg.txt", 0, "A -rw-r--r--", ""), ("boek/a.txt", 6, "A -rw-r--r--", "C3BA96E0"),
                                        ("boek/hoofdstuk/b.txt", 7, "A -rw-r--r--", "79C7FC33"),
                                        ("boek/script.sh", 19, "A -rwxr-xr-x", "D3B2A526")):
        print(f"Path = {{path}}\\nSize = {{size}}\\nPacked Size = 0\\nModified = 2026-01-02 03:04:05.0000000\\nAttributes = "
              f"{{attributes}}\\nCRC = {{crc}}\\nEncrypted = {{'+' if size else '-'}}\\nMethod = \\nBlock = \\n")
    sys.exit(0)
data = b"x" * 3000000 + b"hallo\\n" if "film" in name else b"hallo\\ntweede\\n#!/bin/sh\\necho hoi\\n"
if "damaged" in name:
    data = data[:8] + b"?" + data[9:]
if "slow" in name:
    sys.stdout.buffer.write(data[:6])
    sys.stdout.buffer.flush()
    time.sleep(60)
sys.stdout.buffer.write(data if right else b"?" * len(data))
sys.exit(0 if right else 2)
""")
(SEVEN / "7z").chmod(0o755)


def bestanden_in(d: Path) -> dict[str, str]:
    uit = {}
    for p in sorted(d.rglob("*")):
        naam = str(p.relative_to(d))
        if p.is_symlink():
            uit[naam] = "-> " + os.readlink(p)
        elif p.is_dir():
            uit[naam] = "/"
        else:
            uit[naam] = p.read_bytes().decode("utf-8", "replace") if p.stat().st_size < 1000 else f"<{p.stat().st_size}>"
    return uit


@contextlib.contextmanager
def as_ordinary_user(map_: Path):
    """root may read everything. So when this test runs as root, it does this part as 'nobody', in a folder that is his."""
    root = os.geteuid() == 0
    if root:
        os.chmod(TMP, 0o755)
        for p in (map_, *map_.rglob("*")):
            os.chown(p, 65534, 65534)
        os.seteuid(65534)
    try:
        yield
    finally:
        if root:
            os.seteuid(0)


def maak_project() -> Path:
    """A folder in which you may not read one folder and one file, and see only the names in another folder (B105)."""
    p = nieuwe_map() / "project"
    for naam in ("private/ledger.ods", "names/list.txt", "sub/ok.txt", "readme.txt", "secret.txt"):
        (p / naam).parent.mkdir(parents=True, exist_ok=True)
        (p / naam).write_text(naam)
    for naam, mode in (("private", 0), ("secret.txt", 0), ("names", 0o444)):
        os.chmod(p / naam, mode)
    return p


def shortcuts() -> tuple[Path, Path, Path]:
    """A folder with a shortcut to a folder, one to a file, one that does not work any more and a pipe; and next to it a shortcut to a
    folder and one that does not work any more (B124)."""
    d = nieuwe_map()
    p = d / "project"
    for naam in ("project/a.txt", "Photos/p.jpg"):
        (d / naam).parent.mkdir(exist_ok=True)
        (d / naam).write_text(naam)
    for link, naar in (("project/photos", d / "Photos"), ("project/b.txt", d / "project/a.txt"), ("project/gone.txt", "nowhere"),
                       ("My photos", d / "Photos"), ("old.txt", "nowhere")):
        (d / link).symlink_to(naar)
    os.mkfifo(p / "pipe")
    return p, d / "My photos", d / "old.txt"


NAAR_MAP = "een snelkoppeling naar een map"
WERKT_NIET = "een snelkoppeling die niet meer werkt"


def nieuwe_map() -> Path:
    return Path(tempfile.mkdtemp(dir=TMP))


def soort_fout(doe) -> str:
    """Which up.Fout this gives ('' = none)."""
    try:
        doe()
    except up.Fout as e_:
        return e_.soort
    return ""


# ------------------------------------------------------------------------------------------------ namen
klopt(up.stam("Foto's.tar.gz") == "Foto's" and up.stam("boek.zip") == "boek" and up.stam("rapport.pdf.gz") ==
      "rapport.pdf" and up.stam("LEESMIJ") == "LEESMIJ" and up.stam(".zip") == ".zip", "de naam zonder .zip/.tar.gz")
klopt(up.is_archief("a.ZIP") and up.is_archief("b.tar.zst") and up.is_archief("c.7z") and not up.is_archief("d.txt"),
      "herkent archieven aan de naam")
klopt(up.veilige_naam("a\nMimeType=x") is None and up.veilige_naam("a\tb") is None
      and up.veilige_naam("a\x7fb") is None and up.veilige_naam("a\x1b[31m") is None
      and str(up.veilige_naam("lees mij.txt")) == "lees mij.txt",
      "a name with a new line or another control character is refused")
klopt(up.veilige_naam("../x") is None and up.veilige_naam("/etc/passwd") is None and up.veilige_naam("C:/x") is None
      and up.veilige_naam("a/../../x") is None and str(up.veilige_naam("a\\b.txt")) == "a/b.txt"
      and str(up.veilige_naam("./a//b/")) == "a/b", "gevaarlijke namen worden geweigerd, '\\' wordt '/'")
klopt(str(up.veilige_naam("1:2 cup pancakes.pdf")) == "1:2 cup pancakes.pdf" and up.veilige_naam("c:x") is None,
      "B103: '1:' is no drive letter of Windows ('1:2 cup pancakes.pdf', what a Mac makes of '1/2 cup')")
d = nieuwe_map()
(d / "boek").mkdir()
(d / "a.zip").write_text("")
klopt(up.vrije_naam(d / "boek").name == "boek (2)" and up.vrije_naam(d / "a.zip").name == "a (2).zip"
      and up.vrije_naam(d / "nieuw").name == "nieuw", "een vrije naam: 'boek (2)'")
_long = d / ("n" * 255)
_long.mkdir()
(d / ("n" * 251 + ".zip")).write_text("")
_names = [up.vrije_naam(_long), up.vrije_naam(d / ("n" * 251 + ".zip")), up.pack_name([_long]), up.pack_name([_long], "tar.gz")]
klopt([(len(p.name), p.name.lstrip("n")) for p in _names] == [(255, " (2)"), (255, " (2).zip"), (255, " (2).zip"), (255, ".tar.gz")],
      f"B391: the new names fit (255 bytes) when the old one is long ({[(len(p.name), p.name[-10:]) for p in _names]})")
klopt(up.grootte_tekst(500) == "500 bytes" and up.grootte_tekst(1536) == "1,5 KB"
      and up.grootte_tekst(5 * 1024 ** 3) == "5,0 GB", "groottes in gewone taal")


# ------------------------------------------------------------------------------------------------ de logica
def logica(soort: str) -> None:
    print(f"\n== {soort}")
    namen = [i.naam for i in up.lijst(A / "boek.zip")]
    klopt(set(namen) >= {"boek/a.txt", "boek/hoofdstuk/b.txt", "boek/script.sh", "boek/groot.bin"},
          f"{soort}: zip bekijken")
    items = up.lijst(A / "boek.zip")
    klopt(up.aantal_bestanden(items) == 4 and up.totale_grootte(items) == sum(f.stat().st_size for f in BOEK.rglob('*') if f.is_file()),
          "aantal en grootte")
    doel, strip = up.uitpak_doel(A / "boek.zip", items, nieuwe_map())
    klopt(doel.name == "boek" and strip == 1, "alles in één map 'boek': niet 'boek/boek'")
    r = up.uitpakken(A / "boek.zip", doel, strip=strip)
    b = bestanden_in(doel)
    klopt(r.bestanden == 4 and b.get("a.txt") == "hallo\n" and b.get("hoofdstuk/b.txt") == "tweede\n"
          and b.get("groot.bin") == f"<{len(GROOT)}>" and (doel / "groot.bin").read_bytes() == GROOT,
          f"zip uitpakken ({r.bestanden} bestanden)")
    klopt(os.access(doel / "script.sh", os.X_OK) and not os.access(doel / "a.txt", os.X_OK),
          "een script blijft uitvoerbaar, de rest niet")
    klopt(not any(p.name.startswith(".bugos-uitpak") for p in doel.rglob("*")), "geen halve bestanden achtergelaten")

    items = up.lijst(A / "boek.tar.gz")
    d = nieuwe_map()
    doel, strip = up.uitpak_doel(A / "boek.tar.gz", items, d)
    r = up.uitpakken(A / "boek.tar.gz", doel, strip=strip)
    klopt(doel == d / "boek" and bestanden_in(doel).get("hoofdstuk/b.txt") == "tweede\n", "tar.gz uitpakken")
    klopt(abs((doel / "a.txt").stat().st_mtime - (BOEK / "a.txt").stat().st_mtime) < 2,
          "de tijd van de bestanden blijft")
    doel2, _ = up.uitpak_doel(A / "boek.tar.gz", items, d)
    klopt(doel2.name == "boek (2)", "nog eens: 'boek (2)', niets overschreven")

    items = up.lijst(A / "los.zip")
    d = nieuwe_map()
    doel, strip = up.uitpak_doel(A / "los.zip", items, d)
    up.uitpakken(A / "los.zip", doel, strip=strip)
    klopt(doel == d / "los" and strip == 0 and bestanden_in(doel) == {"een.txt": "1", "map": "/", "map/drie.txt": "3",
                                                                       "twee.txt": "2"},
          "losse bestanden: een nieuwe map met de naam van de zip")

    items = up.met_mappen(up.lijst(A / "zondermap.zip"))
    klopt({i.naam for i in items if i.map} == {"x", "x/y"}, "mappen die de zip niet noemt komen erbij")
    d = nieuwe_map()
    up.uitpakken(A / "windows.zip", d)
    klopt(bestanden_in(d) == {"docs": "/", "docs/brief.txt": "brief"}, "Windows-zip met '\\': gewone mappen")

    # Een deel: alleen de gekozen bestanden, zonder de mappen erboven.
    d = nieuwe_map()
    r = up.uitpakken(A / "boek.zip", d, kies={"boek/hoofdstuk"}, strip=1)
    klopt(bestanden_in(d) == {"hoofdstuk": "/", "hoofdstuk/b.txt": "tweede\n"}, "alleen de gekozen map")
    d = nieuwe_map()
    up.uitpakken(A / "boek.zip", d, kies={"boek/hoofdstuk/b.txt"}, plat=True)
    klopt(bestanden_in(d) == {"b.txt": "tweede\n"}, "één bestand, los (om te openen of te slepen)")
    # Er staat al iets: vervangen of overslaan.
    (d / "b.txt").write_text("van mij")
    r = up.uitpakken(A / "boek.zip", d, kies={"boek/hoofdstuk/b.txt"}, plat=True, vervang=False)
    klopt((d / "b.txt").read_text() == "van mij" and r.bestond == ["boek/hoofdstuk/b.txt"], "overslaan: blijft van jou")
    klopt(up.botsingen(up.lijst(A / "boek.zip"), d, 2, {"boek/hoofdstuk/b.txt"}) == ["boek/hoofdstuk/b.txt"],
          "vooraf zien wat er al staat")
    up.uitpakken(A / "boek.zip", d, kies={"boek/hoofdstuk/b.txt"}, plat=True)
    klopt((d / "b.txt").read_text() == "tweede\n", "vervangen")

    # B077: a folder of the user is never thrown away for a file, a link or a hard link with the same name.
    items = up.lijst(A / "release.tar.gz")
    for namen, weg in ((("current", "second"), ["current", "second"]), (("notes.txt",), ["notes.txt", "second"])):
        d = nieuwe_map()
        for naam in namen:
            (d / naam).mkdir()
            (d / naam / "thesis.odt").write_text("three years of work")
        klopt(up.botsingen(items, d) == [], f"a folder is no file to replace, so nothing is asked about it ({up.botsingen(items, d)})")
        r = up.uitpakken(A / "release.tar.gz", d)
        klopt(all((d / n / "thesis.odt").is_file() and not (d / n).is_symlink() for n in namen) and (d / "tool-2.1/run").is_file(),
              f"the folder {' and '.join(namen)} stays, the rest is extracted ({sorted(bestanden_in(d))})")
        klopt(r.overgeslagen == weg, f"and what was not extracted is reported ({r.overgeslagen})")
    # A file of the user makes way for a link only when the link is really there.
    d = nieuwe_map()
    (d / "current").write_text("my own file")
    klopt(up.botsingen(items, d) == ["current"], "a file with the name of a link: that is asked")
    with usb_stick():
        r = up.uitpakken(A / "release.tar.gz", d)
    klopt((d / "current").is_file() and (d / "current").read_text() == "my own file" and not list(d.glob(".bugos-uitpak*")),
          "a drive without links: the file with that name stays, and nothing half-done")
    # B108: and the rest of the archive comes out.
    klopt(bestanden_in(d) == {"current": "my own file", "notes.txt": "new notes", "second": "new notes", "tool-2.1": "/",
                              "tool-2.1/run": "#!"} and r.overgeslagen == ["current"] and r.reasons == {"current": GEEN_LINK},
          f"a drive without links: everything but the link comes out ({bestanden_in(d)}, {r})")
    up.uitpakken(A / "release.tar.gz", d)
    klopt((d / "current").is_symlink() and (d / "second").read_text() == "new notes", "with links: replaced, as you chose")

    # B079: names that are not UTF-8 are read as letters, so two files never end up with one name.
    wil = {n: b.decode() for n, b in LETTERS.items()}
    for archief, erbij in (("brieven.zip", {}), ("brieven.tar", {"Café": "-> Zoë.txt", "Cafè": "Zoe with e"})):
        d = nieuwe_map()
        namen = [i.naam for i in up.lijst(A / archief)]
        up.uitpakken(A / archief, d)
        klopt(set(namen) == set(wil | erbij), f"{archief}: é, è, ë and ï in the list ({namen})")
        klopt(bestanden_in(d) == wil | erbij, f"{archief}: and all the files on the disk ({bestanden_in(d)})")

    # B120: one name that the drive cannot have does not stop the rest. A name that is too long becomes shorter.
    d = nieuwe_map()
    items = up.lijst(A / "long.zip")
    r = up.uitpakken(A / "long.zip", d)
    uit = {p.name: p.read_text() for p in d.iterdir() if p.is_file()}
    mappen = [p for p in d.iterdir() if p.is_dir()]
    klopt(sorted(uit.values()) == ["a", "first", "second", "z"] and not r.overgeslagen
          and all(n.startswith("Договор аренды") and n.endswith(".pdf") for n, wat in uit.items() if wat in ("first", "second")),
          f"names of 140 Russian letters: all the files, with a shorter name and their own extension ({uit})")
    klopt(len(mappen) == 1 and bestanden_in(mappen[0]) == {"in it.txt": "deep"} and len(up.botsingen(items, d)) == 5,
          f"a folder with such a name too, and a second time they are recognised ({up.botsingen(items, d)})")
    d = nieuwe_map()
    up.uitpakken(A / "long.zip", d, kies={f"{LONG}2.pdf"}, plat=True)
    klopt(list(bestanden_in(d).values()) == ["second"], "and one of them alone (a double-click)")
    with usb_stick():
        d = nieuwe_map()
        r = up.uitpakken(A / "strange.zip", d)
        klopt(bestanden_in(d) == {"a.txt": "a", "z.txt": "z"} and r.overgeslagen == ["What now?.pdf", "why?/b.txt"]
              and set(r.reasons.values()) == {GEEN_TEKEN}, f"a ? in a name on an exFAT stick: the rest comes out ({bestanden_in(d)}, {r})")
        doel, strip = up.make_target(A / "What now?.zip", up.lijst(A / "What now?.zip"), nieuwe_map())
        klopt(doel.name == "What now_" and doel.is_dir() and strip == 1, f"the new folder itself gets a name that the stick can have ({doel})")
    # The archive has a folder where a file of yours is.
    d = nieuwe_map()
    (d / "hoofdstuk").write_text("my own file")
    r = up.uitpakken(A / "boek.zip", d, strip=1)
    klopt((d / "hoofdstuk").read_text() == "my own file" and (d / "a.txt").is_file() and (d / "script.sh").is_file()
          and set(r.overgeslagen) == {"boek/hoofdstuk", "boek/hoofdstuk/b.txt"}
          and set(r.reasons.values()) == {"er staat al een bestand met die naam"}, f"a file where a folder should come: it stays ({r})")

    # B109: a file that is too big for the drive: that one is left out with the reason, and the rest comes out.
    for archief in ("film.zip", "film.tar.xz"):
        d = nieuwe_map()
        with small_drive():
            r = up.uitpakken(A / archief, d, strip=1)
        klopt(bestanden_in(d) == {"a.txt": "a", "z.txt": "z"} and up.skipped_text(r) == f"'film/film.mkv' is overgeslagen: {TE_GROOT}.",
              f"{archief} on a drive that takes no file of 4 GB: the rest comes out ({bestanden_in(d)}, {up.skipped_text(r)!r})")

    # B103: the entry './' is the folder itself: nothing to extract, and nothing to warn about.
    d = nieuwe_map()
    items = up.lijst(A / "backup.tar.gz")
    r = up.uitpakken(A / "backup.tar.gz", d)
    klopt(r.overgeslagen == [] and up.unsafe(items) == [] and set(bestanden_in(d)) == {"notes.txt", "photos", "photos/a.jpg", "photos/2025",
                                                                                      "photos/2025/b.jpg"},
          f"an ordinary backup: nothing is called unsafe ({r}, {up.unsafe(items)})")
    klopt(len(up.unsafe(up.lijst(A / "kwaad.zip"))) == 3, f"and what is, still is ({up.unsafe(up.lijst(A / 'kwaad.zip'))})")

    # B102: what you choose is what you see in the list: 'photos', also when the archive calls it './photos' or 'docs\\brief.txt'.
    for archief, gekozen, wil in (("backup.tar.gz", "photos", {"photos", "photos/a.jpg", "photos/2025", "photos/2025/b.jpg"}),
                                  ("backup.tar.gz", "photos/2025/b.jpg", {"photos", "photos/2025", "photos/2025/b.jpg"}),
                                  ("backup.tar.gz", "./photos/2025/", {"photos", "photos/2025", "photos/2025/b.jpg"}),
                                  ("windows.zip", "docs", {"docs", "docs/brief.txt"}), ("windows.zip", "docs/brief.txt", {"docs", "docs/brief.txt"}),
                                  ("backup.tar.gz", "photo", set())):
        d = nieuwe_map()
        up.uitpakken(A / archief, d, kies={gekozen})
        klopt(set(bestanden_in(d)) == wil, f"{archief}: choose '{gekozen}' ({sorted(bestanden_in(d))})")

    # Zip slip: nooit buiten de map.
    d = nieuwe_map()
    r = up.uitpakken(A / "kwaad.zip", d)
    b = bestanden_in(d)
    klopt(b == {"goed": "/", "goed/ok.txt": "ok", "goed/linkbinnen": "-> ok.txt"}
          and not (d.parent / "buiten.txt").exists() and not Path("/tmp/absoluut.txt").exists()
          and len(r.overgeslagen) == 4, f"zip slip: alleen wat veilig is ({sorted(b)}, {r.overgeslagen})")
    d = nieuwe_map()
    r = up.uitpakken(A / "kwaad.tar", d)
    b = bestanden_in(d)
    klopt(b.get("map/a.txt") == "hoi" and b.get("map/hard") == "hoi" and "map/hardbuiten" not in b
          and "map/sym" not in b and "map/apparaat" not in b and not any((TMP / "buiten_via").iterdir()),
          f"tar: harde link binnen wel, links naar buiten en apparaten niet ({sorted(b)})")
    d = nieuwe_map()
    r = up.uitpakken(A / "kwaad_link.tar", d)
    b = bestanden_in(d)
    buiten = [str(p.relative_to(d)) for p in d.rglob("*")
              if p.is_symlink() and not up._binnen(d, Path(os.path.realpath(p)))]
    klopt(not buiten and "secret" not in b.values(),
          f"tar: a link through links made later never leads outside, a hard link never copies from outside ({b})")
    klopt(b.get("bin/cli") == "-> ../lib/cli.js" and (d / "bin" / "cli").read_text() == "js",
          f"tar: a link with '..' that stays inside still works ({b.get('bin/cli')})")
    klopt("hb" not in b and "hb" in r.overgeslagen,
          f"tar: a hard link only to a file the extraction wrote, never through a symlink ({r.overgeslagen})")
    # B088.
    d = nieuwe_map()
    (d / "mine.sh").write_text("#!/bin/sh")
    (d / "mine.sh").chmod(0o755)
    r = up.uitpakken(A / "invoice.tar.gz", d)
    run = sorted(p.name for p in d.iterdir() if os.access(p, os.X_OK))
    klopt(run == ["mine.sh", "payload", "tool.sh"], f"a starter from an archive is never executable, so KDE asks first ({run})")
    klopt(r.bestanden == 9 and r.overgeslagen == ["mine.desktop"] and (d / "ok.desktop").read_bytes() == STARTER == (d / "link.desktop").read_bytes(),
          f"the starters are there, but none that points to a program of yours ({r})")

    # Losse .gz/.xz/.bz2.
    for naam, inhoud in (("rapport.txt.gz", "rapport\n"), ("rapport.txt.xz", "rapport xz\n"),
                         ("rapport.txt.bz2", "rapport bz2\n")):
        items = up.lijst(A / naam)
        d = nieuwe_map()
        doel, strip = up.uitpak_doel(A / naam, items, d)
        up.uitpakken(A / naam, d)
        klopt([i.naam for i in items] == ["rapport.txt"] and bestanden_in(d) == {"rapport.txt": inhoud}
              and doel.name == "rapport.txt", f"los {naam}: één bestand 'rapport.txt'")
    klopt([i.naam for i in up.lijst(A / "vermomd.gz")] == ["binnen/a.txt"], "een tar die .gz heet: toch een tar")
    for naam in ("stick.img.gz", "stick.img.xz"):
        d = nieuwe_map()
        wat = soort_fout(lambda: (up.lijst(A / naam), up.uitpakken(A / naam, d))) or [p.name for p in d.iterdir() if p.read_bytes() == IMAGE]
        klopt(wat == ["stick.img"], f"B237: {naam}: an image of a drive ({wat})")

    # B239: only another name of a file is chosen (a hard link): the file comes out, under the name you chose.
    for kies_, verwacht in (({"a/two.txt"}, {"two.txt": "hello"}), ({"a/two.txt", "a/three.txt"}, {"two.txt": "hello", "three.txt": "hello"}),
                            ({"a/one.txt", "a/two.txt"}, {"one.txt": "hello", "two.txt": "hello"}), ({"a/lost.txt"}, {})):
        d = nieuwe_map()
        r = up.uitpakken(A / "names.tar.gz", d, kies=kies_, plat=True)
        klopt(bestanden_in(d) == verwacht and r.bestanden == len(verwacht) and r.overgeslagen == sorted(kies_ - {f"a/{n}" for n in verwacht}),
              f"B239: another name of a file on its own: {sorted(kies_)} -> {bestanden_in(d)} ({r})")

    # Kapot of geen archief: een fout die je begrijpt.
    for naam, verwacht in (("half.zip", ("kapot",)), ("geen.zip", ("onbekend", "kapot")),
                           ("bestaat-niet.zip", ("weg",))):
        try:
            items = up.lijst(A / naam)
            up.uitpakken(A / naam, nieuwe_map())
            klopt(False, f"{naam}: geen fout?")
        except up.Fout as e:
            klopt(e.soort in verwacht and e.uitleg(naam), f"{naam}: '{e.uitleg(naam)}'")

    # Wachtwoord.
    if HEEFT_ZIP:
        items = up.lijst(A / "geheim.zip")
        klopt(up.heeft_wachtwoord(items), "zip met wachtwoord: herkend")
        for ww in (None, "fout"):
            try:
                up.uitpakken(A / "geheim.zip", nieuwe_map(), ww)
                klopt(False, f"wachtwoord {ww!r}: geen fout?")
            except up.Fout as e:
                klopt(e.soort == "wachtwoord", f"wachtwoord {ww!r}: vraagt om het wachtwoord")
        d = nieuwe_map()
        up.uitpakken(A / "geheim.zip", d, "geheim")
        klopt(bestanden_in(d).get("boek/a.txt") == "hallo\n", "met het goede wachtwoord: uitgepakt")
    else:
        print("      (geen 'zip'-programma: wachtwoord overgeslagen)")

    # Stoppen: niets half achtergelaten.
    d = nieuwe_map()
    try:
        up.uitpakken(A / "boek.zip", d, stop=lambda: True)
        klopt(False, "stoppen: geen fout?")
    except up.Fout as e:
        klopt(e.soort == "stop" and not list(d.rglob(".bugos-uitpak*")), "stoppen werkt")

    # Inpakken.
    d = nieuwe_map()
    shutil.copytree(BOEK, d / "boek")
    (d / "foto.jpg").write_bytes(b"jpg")
    doel = up.zip_naam([d / "boek", d / "foto.jpg"])
    klopt(doel == d / "boek.zip", "de zip heet zoals het eerste ('boek.zip')")
    stappen = []
    n = up.inpakken([d / "boek", d / "foto.jpg"], doel, voortgang=lambda g, _n: stappen.append(g))
    with zipfile.ZipFile(doel) as z:
        namen = set(z.namelist())
        klopt(z.testzip() is None and {"boek/a.txt", "boek/hoofdstuk/b.txt", "foto.jpg", "boek/hoofdstuk/"} <= namen
              and z.read("boek/groot.bin") == GROOT and n == 5, f"inpakken: alles erin ({n} bestanden)")
    klopt(stappen and stappen[-1] == up.inpak_grootte([d / "boek", d / "foto.jpg"]), "met voortgang")
    klopt(up.zip_naam([d / "foto.jpg"]).name == "foto.zip" and up.zip_naam([d / "boek"]).name == "boek (2).zip",
          "nog een zip: 'boek (2).zip'")
    try:
        up.inpakken([d / "boek"], d / "stop.zip", stop=lambda: True)
    except up.Fout as e:
        klopt(e.soort == "stop" and not (d / "stop.zip").exists() and not list(d.glob(".bugos-inpak*")),
              "inpakken stoppen: geen halve zip")

    # B104: files from before 1980, the first year a zip knows. Everything that comes from /usr on BugOS is of 1 January 1970.
    d = nieuwe_map()
    (d / "wallpapers/old").mkdir(parents=True)
    for naam, wanneer in (("old.jpg", 1), ("new.jpg", 1_700_000_000), ("later.jpg", 5_700_000_000), ("old", 1)):
        if naam != "old":
            (d / "wallpapers" / naam).write_text(naam)
        os.utime(d / "wallpapers" / naam, (wanneer, wanneer))
    for fmt, ww in [(f, None) for f in up.pack_formats()] + ([("zip", "geheim")] if up.can_password("zip") else []):
        doel, uit = up.pack_name([d / "wallpapers"], fmt), nieuwe_map()
        try:
            up.inpakken([d / "wallpapers"], doel, fmt=fmt, password=ww)
            up.uitpakken(doel, uit, ww)
        except (up.Fout, ValueError) as e:
            klopt(False, f"pack files of 1970 and 2150 as {fmt}: {e!r}")
            continue
        klopt(bestanden_in(uit / "wallpapers") == {"later.jpg": "later.jpg", "new.jpg": "new.jpg", "old": "/", "old.jpg": "old.jpg"},
              f"pack files of 1970 and 2150 as {fmt}{' with a password' if ww else ''} ({bestanden_in(uit)})")
    # B105: what you may not read cannot go in. The rest does, and what was left out is named.
    project = maak_project()
    with as_ordinary_user(project.parent):
        for fmt, ww in [(f, None) for f in up.pack_formats()] + ([("zip", "geheim")] if up.can_password("zip") else []):
            res = up.Resultaat(overgeslagen=[])
            doel = up.pack_name([project], fmt)
            wat = f"pack a folder with something you may not read, as {fmt}{' with a password' if ww else ''}"
            try:
                n = up.inpakken([project], doel, fmt=fmt, password=ww, res=res)
            except up.Fout as e:
                klopt(False, f"{wat}: {e!r}")
                continue
            klopt({i.naam for i in up.lijst(doel)} == {"project", "project/names", "project/readme.txt", "project/sub", "project/sub/ok.txt"}
                  and n == 2 and sorted(res.overgeslagen) == ["project/names/list.txt", "project/private", "project/secret.txt"]
                  and set(res.reasons.values()) == {"geen toestemming om te lezen"}, f"{wat} ({[i.naam for i in up.lijst(doel)]}, {res})")
        for alleen in ("private", "secret.txt"):
            res = up.Resultaat(overgeslagen=[])
            try:
                up.inpakken([project / alleen], project / "alone.zip", res=res)
                klopt(False, f"only '{alleen}', which you may not read: an empty zip?")
            except up.Fout as e:
                klopt(e.soort == "onbekend" and res.overgeslagen == [alleen] and not (project / "alone.zip").exists()
                      and not list(project.glob(".bugos*")), f"only '{alleen}', which you may not read: no zip ({e!r}, {res})")
    # B125: what is left of a zip that was cut off (no power) goes away with the next one there, a day later. Not one that is being made.
    d = nieuwe_map()
    (d / "a.txt").write_text("a")
    for naam, uren in ((".bugos-inpak-abcd1234.zip", 48), (".bugos-inpak-running1.zip", 1), ("my .bugos-inpak-notes.zip", 48)):
        (d / naam).write_bytes(b"PK")
        os.utime(d / naam, (time.time() - uren * 3600,) * 2)
    up.inpakken([d / "a.txt"], d / "a.zip")
    klopt(sorted(bestanden_in(d)) == [".bugos-inpak-running1.zip", "a.txt", "a.zip", "my .bugos-inpak-notes.zip"],
          f"the rest of an old zip is gone ({sorted(bestanden_in(d))})")
    # B124: shortcuts. What is left out is named; one that you chose yourself stands for what it points to.
    p, link, stuk = shortcuts()
    for fmt in up.pack_formats():
        res = up.Resultaat(overgeslagen=[])
        up.inpakken([p, stuk, link], p.parent / "x", fmt=fmt, res=res)
        namen = {i.naam for i in up.lijst(p.parent / "x")}
        klopt(namen == {"project", "project/a.txt", "project/b.txt", "My photos", "My photos/p.jpg"}
              and res.reasons == {"project/photos": NAAR_MAP, "project/gone.txt": WERKT_NIET, "old.txt": WERKT_NIET}
              and sorted(res.overgeslagen) == sorted(res.reasons), f"shortcuts in {fmt} ({namen}, {res})")
    # B479: names that are not UTF-8, from an old Linux computer. There was no zip at all then, and in a 7z those files had no name: they did
    # not come out again, without a word. Now they are in it with the letters that they had, each with a name of its own.
    d = nieuwe_map()
    old = d / os.fsdecode(b"\xe9t\xe9")
    for naam in ("caf\udce9.txt", "café.txt", "sub \udce8/\udceele.txt", "sub \udce8/fine.txt", "gone \udce9/x.txt"):
        (old / naam).parent.mkdir(parents=True, exist_ok=True)
        (old / naam).write_text(ascii(naam))
    os.chmod(old / "gone \udce9", 0)
    (d / "été").mkdir()
    (d / "été" / "other.txt").write_text("other")
    want = {"été (2)": "/", "été (2)/caf\xe9 (2).txt": ascii("caf\udce9.txt"), "été (2)/café.txt": ascii("café.txt"), "été (2)/sub è": "/",
            "été (2)/sub è/île.txt": ascii("sub \udce8/\udceele.txt"), "été (2)/sub è/fine.txt": ascii("sub \udce8/fine.txt"),
            "été": "/", "été/other.txt": "other"}
    with as_ordinary_user(d):
        for fmt, ww in [(f, None) for f in up.pack_formats()] + ([("zip", "geheim")] if up.can_password("zip") else []):
            res, uit = up.Resultaat(overgeslagen=[]), d / f"out {fmt} {ww}"
            wat = f"B479: names that are not UTF-8 in {fmt}{' with a password' if ww else ''}"
            uit.mkdir()
            try:
                n = up.inpakken([old, d / "été"], d / "x", fmt=fmt, password=ww, res=res)
                up.uitpakken(d / "x", uit, ww)
            except (up.Fout, ValueError) as e:
                klopt(False, f"{wat}: {e!r}")
                continue
            klopt(bestanden_in(uit) == want and n == 5 and res.reasons == {"été (2)/gone é": "geen toestemming om te lezen"},
                  f"{wat}: everything is in it and comes out ({ascii(bestanden_in(uit))}, {res})")
    os.chmod(old / "gone \udce9", 0o755)
    d = nieuwe_map()
    shutil.copytree(BOEK, d / "boek")
    (d / "foto.jpg").write_bytes(b"jpg")
    up.inpakken([d / "boek", d / "foto.jpg"], d / "boek.zip")

    # Packing as 7z, tar.gz and tar.xz (7z and a password need libarchive).
    met_lib = up.libarchive() is not None
    klopt(up.pack_formats() == (["zip", "7z", "tar.gz", "tar.xz"] if met_lib else ["zip", "tar.gz", "tar.xz"]),
          f"formats to pack: {up.pack_formats()}")
    klopt(up.can_password("zip") == met_lib and not up.can_password("7z") and not up.can_password("tar.gz"),
          "a password: only for a zip, with libarchive")
    bronnen = [d / "boek", d / "foto.jpg"]
    for fmt in up.pack_formats():
        doel = up.pack_name(bronnen, fmt)
        stappen = []
        n = up.inpakken(bronnen, doel, voortgang=lambda g, _n, s=stappen: s.append(g), fmt=fmt)
        uit = nieuwe_map()
        up.uitpakken(doel, uit)
        klopt(doel.name.startswith("boek") and doel.name.endswith(up.PACK_FORMATS[fmt][0]) and n == 5
              and (uit / "boek/groot.bin").read_bytes() == GROOT and (uit / "foto.jpg").read_bytes() == b"jpg"
              and (uit / "boek/hoofdstuk/b.txt").exists() and stappen[-1] == up.inpak_grootte(bronnen),
              f"pack as {fmt}: '{doel.name}', everything back out")
        try:
            up.inpakken([d / "boek"], d / f"stop{up.PACK_FORMATS[fmt][0]}", stop=lambda: True, fmt=fmt)
            klopt(False, f"stop {fmt}: no error?")
        except up.Fout as e:
            klopt(e.soort == "stop" and not list(d.glob("stop*")) and not list(d.glob(".bugos-inpak*")),
                  f"stop packing {fmt}: no half file")
    if fmt == "tar.xz":
        with tarfile.open(d / "boek.tar.xz") as tar:
            leden = {m.name: m for m in tar.getmembers()}
            klopt(leden["boek/script.sh"].mode & 0o100 and leden["boek/hoofdstuk"].isdir(),
                  "tar keeps a script runnable and folders as folders")
    if met_lib:
        # B238: libarchive writes the data of a 7z to a file of its own first. In /tmp that is memory (on BugOS), so a big folder failed.
        places, names, env = set(), sorted(p.name for p in d.iterdir()), os.environ.get("TMPDIR")

        def look(_n: int, _naam: str) -> None:
            for nr in os.listdir("/proc/self/fd"):
                with contextlib.suppress(OSError):
                    pad = os.readlink(f"/proc/self/fd/{nr}")
                    if pad.endswith(" (deleted)"):
                        places.add(os.path.dirname(pad))

        (d / "boek/film.mkv").write_bytes(os.urandom(3 << 20))      # (a small one stays in its buffer until the end)
        up.inpakken([d / "boek"], d / "place.7z", voortgang=look, fmt="7z")
        klopt(places == {"/var/tmp"} and os.environ.get("TMPDIR") == env, f"B238: a 7z in the making is on the drive, not in memory ({places})")
        real, up.shutil.disk_usage = up.shutil.disk_usage, lambda pad: shutil._ntuple_diskusage(9, 9, 0 if str(pad) == "/var/tmp" else 9**9)
        places.clear()
        up.inpakken([d / "boek"], d / "place2.7z", voortgang=look, fmt="7z")
        up.shutil.disk_usage = real
        klopt(places == {str(d)} and sorted(p.name for p in d.iterdir() if "place" not in p.name) == names,
              f"B238: no room there: on the drive where the 7z goes ({places})")
        doel = d / "geheim-nieuw.zip"
        up.inpakken([d / "boek"], doel, password="Gëheim 7")
        klopt(all(i.versleuteld for i in up.lijst(doel) if not i.map), "a zip with a password: every file locked")
        try:
            up.uitpakken(doel, nieuwe_map(), "fout")
            klopt(False, "wrong password: no error?")
        except up.Fout as e:
            klopt(e.soort == "wachtwoord", "wrong password: 'wachtwoord'")
        uit = nieuwe_map()
        up.uitpakken(doel, uit, "Gëheim 7")
        klopt((uit / "boek/groot.bin").read_bytes() == GROOT, "the right password: everything out")
        if shutil.which("unzip"):
            r = subprocess.run(["unzip", "-l", str(doel)], capture_output=True, text=True, check=False)
            klopt(r.returncode == 0 and "boek/a.txt" in r.stdout, "unzip can read it as well")
    else:
        try:
            up.inpakken([d / "boek"], d / "x.zip", password="a")
            klopt(False, "a password without libarchive: no error?")
        except up.Fout as e:
            klopt(e.soort == "onbekend" and not (d / "x.zip").exists(), "a password without libarchive: refused")


up._LIB = False
klopt(up.libarchive() is not None, "libarchive is er (zoals op BugOS)")
logica("libarchive")
if HEEFT_7Z and up.libarchive() is not None:
    items = up.lijst(A / "vak.7z")
    d = nieuwe_map()
    doel, strip = up.uitpak_doel(A / "vak.7z", items, d)
    up.uitpakken(A / "vak.7z", doel, strip=strip)
    klopt(doel.name == "vak" and bestanden_in(doel) == {"fotos": "/", "fotos/een.txt": "een", "fotos/twee.txt": "twee",
                                                         "lees mij.txt": "lees"}, "7z uitpakken")



def locked_7z(who: str) -> None:
    """B081: libarchive cannot open a 7z with a password. 7-Zip itself does it, with the password through a pipe."""
    for name in ("secret.7z", "secret-names.7z"):
        hidden = "names" in name
        if hidden:
            klopt([soort_fout(lambda ww_=ww_: up.lijst(A / name, ww_)) for ww_ in (None, "fout")] == ["wachtwoord"] * 2,
                  f"{who}, {name}: without the right password not even the names")
        items_ = up.lijst(A / name, "geheim" if hidden else None)
        klopt({i.naam for i in items_} == set(BOEK_7Z) and up.heeft_wachtwoord(items_)
              and up.totale_grootte(items_) == 32 and all(i.tijd for i in items_), f"{who}, {name}: the list ({items_})")
        d_ = nieuwe_map()
        klopt([soort_fout(lambda ww_=ww_: up.uitpakken(A / name, d_, ww_)) for ww_ in (None, "fout")] == ["wachtwoord"] * 2
              and not [p_ for p_ in d_.rglob("*") if p_.is_file() and p_.stat().st_size],
              f"{who}, {name}: a wrong password is a wrong password, and leaves no nonsense behind ({bestanden_in(d_)})")
        steps: list[int] = []
        d_ = nieuwe_map()
        r_ = up.uitpakken(A / name, d_, "geheim", voortgang=lambda n_, _naam: steps.append(n_))
        klopt(bestanden_in(d_) == BOEK_7Z and r_.bestanden == 4 and not r_.overgeslagen,
              f"{who}, {name}: extracted with the right one ({bestanden_in(d_)})")
        klopt(os.access(d_ / "boek/script.sh", os.X_OK) and not (d_ / "boek/a.txt").stat().st_mode & 0o111
              and sorted(set(steps) - {0}) == [6, 13, 32],
              f"{who}, {name}: a script stays a program, and the progress counts ({steps})")
        d_ = nieuwe_map()
        up.uitpakken(A / name, d_, "geheim", kies={"boek/hoofdstuk/b.txt"}, plat=True)
        klopt(bestanden_in(d_) == {"b.txt": "tweede\n"}, f"{who}, {name}: one file out of it")


if up.libarchive() is not None:
    klopt(up.seven_zip() is None or shutil.which("7z") is not None, "7-Zip: only when it is there")
    if shutil.which("7z"):
        locked_7z("7-Zip")
    echt_pad = os.environ["PATH"]
    os.environ["PATH"] = f"{SEVEN}:{echt_pad}"
    locked_7z("stand-in")
    log = (SEVEN / "log").read_text()
    klopt("secret.7z" in log and "geheim" not in log and "fout" not in log, "the password is never on the command line")
    shutil.copy(A / "secret.7z", A / "damaged.7z")
    klopt(soort_fout(lambda: up.uitpakken(A / "damaged.7z", nieuwe_map(), "geheim")) == "kapot",
          "a damaged file after a good one: damaged, not 'wrong password'")
    shutil.copy(A / "secret.7z", A / "film.7z")
    d = nieuwe_map()
    with small_drive():
        r = up.uitpakken(A / "film.7z", d, "geheim")
    klopt(bestanden_in(d) == {"a.txt": "hallo\n"} and up.skipped_text(r) == f"'film.mkv' is overgeslagen: {TE_GROOT}.",
          f"a file that is too big for the drive: the one after it is whole ({bestanden_in(d)}, {up.skipped_text(r)!r})")
    shutil.copy(A / "secret.7z", A / "slow.7z")
    begin = time.monotonic()
    klopt(soort_fout(lambda: up.uitpakken(A / "slow.7z", nieuwe_map(), "geheim", stop=lambda: time.monotonic() - begin > 0.5))
          == "stop" and time.monotonic() - begin < 20, "Stop while 7-Zip is busy: it stops at once")
    os.environ["PATH"] = echt_pad
    # Without 7-Zip: say that this cannot be opened, and never that the password is wrong.
    echte_seven, up.seven_zip = up.seven_zip, lambda: None
    klopt(soort_fout(lambda: up.uitpakken(A / "secret.7z", nieuwe_map(), "geheim")) == "slot"
          and soort_fout(lambda: up.lijst(A / "secret-names.7z", "geheim")) == "slot"
          and all(i.no_key == i.versleuteld for i in up.lijst(A / "secret.7z")),
          "no 7-Zip: not a wrong password, but a kind that cannot be opened")
    up.seven_zip = echte_seven

    # B082: libarchive gives the encrypted bytes of a RAR as if they were the file. No password opens it here, and that is the answer.
    items = up.lijst(A / "movie.rar")
    klopt([(i.naam, i.versleuteld, i.no_key) for i in items] == [("movie/readme.txt", False, False), ("movie/film.mkv", True, True)],
          f"a RAR with a password: the list says which file ({items})")
    for ww in (None, "geheim"):
        d = nieuwe_map()
        klopt(soort_fout(lambda: up.uitpakken(A / "movie.rar", d, ww)) == "slot" and not list(d.rglob("film.mkv")),
              f"a RAR with a password ({ww}): no film of encrypted bytes, but why it does not open ({bestanden_in(d)})")
        klopt(soort_fout(lambda: up.lijst(A / "movie-names.rar", ww)) == "slot", f"and the same when the names are protected ({ww})")
    d = nieuwe_map()
    up.uitpakken(A / "movie.rar", d, None, kies={"movie/readme.txt"}, plat=True)
    klopt(bestanden_in(d) == {"readme.txt": "about the film\n"}, "a file in it without a password comes out")

os.environ["BUGOS_GEEN_LIBARCHIVE"] = "1"
up._LIB = False
klopt(up.libarchive() is None, "zonder libarchive")
logica("Python")
if HEEFT_7Z:
    try:
        up.lijst(A / "vak.7z")
        klopt(False, "7z zonder libarchive: geen fout?")
    except up.Fout as e:
        klopt(e.soort == "onbekend", "7z zonder libarchive: 'geen archief dat BugOS kan openen'")
del os.environ["BUGOS_GEEN_LIBARCHIVE"]
up._LIB = False

# ------------------------------------------------------------------------------------------------ het venster
print("\n== venster")
lader = importlib.machinery.SourceFileLoader("uitpakken_app", str(ROOT / "system_files/usr/bin/bugos-uitpakken"))
spec = importlib.util.spec_from_loader("uitpakken_app", lader)
rk = importlib.util.module_from_spec(spec)
lader.exec_module(rk)
rk.up = up

from PySide6.QtCore import QMimeData, QPoint, QPointF, QRect, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QDropEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

gestart: list[tuple] = []
rk.start = lambda *cmd: gestart.append(cmd) or True
geopend: list[str] = []


class NepDesktop:
    @staticmethod
    def openUrl(url):  # noqa: N802
        geopend.append(url.toLocalFile())
        return True


rk.QDesktopServices = NepDesktop
antwoorden: list[str | None] = []
vragen: list[str] = []


def nep_vraag_tekst(_ouder, _titel, vraag, *_a, **_k):
    vragen.append(vraag)
    return antwoorden.pop(0) if antwoorden else None


rk.vraag_tekst = nep_vraag_tekst
ja_nee: list[bool] = []
ja_nee_tekst: list[str] = []
rk.vraag_ja = lambda _o, _kop, tekst, *_a, **_k: ja_nee_tekst.append(tekst) or (ja_nee.pop(0) if ja_nee else False)
gekozen_map: list[str] = []


# The app asks the BugOS file chooser (bugos_kiezer); here it answers itself.
import bugos_kiezer  # noqa: E402

bugos_kiezer.kies_map = lambda *_a, **_k: gekozen_map.pop(0) if gekozen_map else ""
bugos_kiezer.kies_bestand = lambda *_a, **_k: ""
bugos_kiezer.kies_bestanden = lambda *_a, **_k: []
app = rk.maak_app("bugos-uitpakken", "bugos-uitpakken.desktop", ["test"])


def wacht(voorwaarde, ms: int = 5000) -> bool:
    eind = time.monotonic() + ms / 1000
    while time.monotonic() < eind:
        if voorwaarde():
            return True
        QTest.qWait(20)
    return voorwaarde()


def namen_in_lijst(w) -> list[str]:
    uit = []

    def loop(knoop, diepte):
        uit.append("  " * diepte + knoop.text(0))
        for i in range(knoop.childCount()):
            loop(knoop.child(i), diepte + 1)
    for i in range(w.lijst.topLevelItemCount()):
        loop(w.lijst.topLevelItem(i), 0)
    return uit


def zoek_knoop(w, tekst: str):
    from PySide6.QtWidgets import QTreeWidgetItemIterator
    it = QTreeWidgetItemIterator(w.lijst)
    while it.value():
        if it.value().text(0) == tekst:
            return it.value()
        it += 1
    return None


# Leeg venster.
w = rk.Uitpakken([])
w.show()
klopt(w.stapel.currentWidget() is w.leeg and not w.k_alles.isVisible() and w.windowTitle() == "Uitpakken",
      "zonder archief: 'Zip-bestanden openen en maken'")
klopt(not w.balk.isVisible() and not w.voet.isVisible(), "zonder archief: alleen het sleepvlak")


def bar_checks(win, tag: str, title_x: int) -> None:
    """The window's own title bar (design step 12): on top, 38 px, no hairline, only close, flush right; the name
    after ≡ (x=42), or alone at 14 px in the progress window (canvas Switch pattern)."""
    bar = win.titlebar
    tx = bar.title.mapTo(win, QPoint(0, 0)).x()
    last = bar.window_buttons.buttons()[-1].mapTo(win, QPoint(0, 0))
    menu = bar.menu_button
    klopt(bar.mapTo(win, QPoint(0, 0)) == QPoint(0, 0) and bar.width() == win.width() and bar.height() == 38
          and not bar.line, f"{tag}: title bar on top, full width, 38 px, no hairline ({bar.height()})")
    klopt(tx == title_x and (menu is None and not win.k_meer.isVisible() if title_x == 14
                             else menu.isVisible() and menu.mapTo(win, QPoint(0, 0)).toTuple() == (8, 6)),
          f"{tag}: the name at x={title_x}" + (" without ≡" if title_x == 14 else " after ≡ at x=8") + f" ({tx})")
    klopt([k.objectName() for k in bar.window_buttons.buttons()] == ["titlebar_close"]
          and (last.x() + 32, last.y()) == (win.width() - 6, 6), f"{tag}: only close, flush right ({last.toTuple()})")


bar_checks(w, "window", 42)

# Een zip openen.
W = TMP / "venster"
W.mkdir()
shutil.copy(A / "boek.zip", W / "boek.zip")
w.open_pad(str(W / "boek.zip"))
klopt(wacht(lambda: w.stapel.currentWidget() is w.lijst_rand), "zip open: de lijst")
klopt(namen_in_lijst(w) == ["boek", "  hoofdstuk", "    b.txt", "  a.txt", "  groot.bin", "  script.sh"],
      f"mappen eerst, op naam, de ene map al open ({namen_in_lijst(w)})")
klopt(w.windowTitle() == "boek.zip" and "4 bestanden" in w.info.text() and "uitgepakt" in w.info.text(),
      f"titel en '{w.info.text()}'")
klopt(w.k_alles.isEnabled() and not w.k_kies.isEnabled(), "'Alles uitpakken' kan, 'Uitpakken' pas als je iets kiest")
klopt(w.doel_tekst.text() == "Komt in: venster › boek" and w.k_doel.isVisible() and w.balk.isVisible(),
      f"de kop zegt waar het heen gaat ('{w.doel_tekst.text()}')")
klopt(zoek_knoop(w, "hoofdstuk").data(0, rk.SOORT) == "Map · 1 item"
      and zoek_knoop(w, "boek").data(0, rk.SOORT) == "Map · 4 items" and zoek_knoop(w, "boek").text(1) == "",
      "bij een map: hoeveel erin zit (onder de naam)")
klopt(bool(zoek_knoop(w, "a.txt").data(0, rk.SOORT)) and zoek_knoop(w, "groot.bin").data(0, rk.SOORT),
      f"bij een bestand: wat het is ({zoek_knoop(w, 'groot.bin').data(0, rk.SOORT)})")
klopt(w.lijst.isHeaderHidden() and w.lijst.itemDelegateForColumn(0) is not None, "rustige lijst zonder kop")
klopt(not zoek_knoop(w, "a.txt").icon(0).isNull() and not zoek_knoop(w, "boek").icon(0).isNull(), "icoontjes")
klopt(w.voet.isVisible() and w.keus_tekst.text() == "Niets gekozen", f"onderin: '{w.keus_tekst.text()}'")
zoek_knoop(w, "a.txt").setSelected(True)
klopt(w.keus_tekst.text().startswith("1 bestand gekozen"), f"iets gekozen: '{w.keus_tekst.text()}'")
w.lijst.clearSelection()
w._toon_bezig("x", 2000)
w._voortgang(500, "boek/a.txt")
klopt(w.bezig_getal.text() == "500 bytes van 2,0 KB · 25 %" or "25 %" in w.bezig_getal.text(),
      f"bezig: '{w.bezig_getal.text()}'")
w.stapel.setCurrentWidget(w.lijst)
w._balk_bij()

# Alles uitpakken: een nieuwe map 'boek' naast de zip, en Bestanden laat hem zien.
gestart.clear()
w.k_alles.click()
w.wacht_op_klus()
klopt(wacht(lambda: (W / "boek" / "hoofdstuk" / "b.txt").exists()) and (W / "boek" / "groot.bin").read_bytes() == GROOT,
      "'Alles uitpakken': map 'boek' naast de zip")
klopt(gestart and gestart[-1] == ("bugos-files", str(W / "boek")), f"en Bestanden laat hem zien ({gestart[-1:]})")
klopt(w.banner_rand.isVisible() and "4 bestand" in w.banner.tekst.text() and w.stapel.currentWidget() is w.lijst_rand,
      f"melding '{w.banner.tekst.text()}'")
w.k_alles.click()
w.wacht_op_klus()
klopt(wacht(lambda: (W / "boek (2)" / "a.txt").exists()), "nog eens: 'boek (2)'")

# Een deel uitpakken: kies 'hoofdstuk' en 'a.txt'.
w.lijst.clearSelection()
zoek_knoop(w, "hoofdstuk").setSelected(True)
zoek_knoop(w, "a.txt").setSelected(True)
klopt(w.k_kies.isEnabled() and sorted(w.gekozen_namen()) == ["boek/a.txt", "boek/hoofdstuk"], "iets gekozen")
deel = TMP / "deel"
deel.mkdir()
gekozen_map.append(str(deel))
w.k_kies.click()
w.wacht_op_klus()
klopt(wacht(lambda: bestanden_in(deel) == {"a.txt": "hallo\n", "hoofdstuk": "/", "hoofdstuk/b.txt": "tweede\n"}),
      f"alleen wat je koos, zonder 'boek' eromheen ({bestanden_in(deel)})")
# Nog eens: het staat er al. 'Overslaan' laat jouw bestand staan.
(deel / "a.txt").write_text("van mij")
gekozen_map.append(str(deel))
ja_nee.append(False)
w.k_kies.click()
w.wacht_op_klus()
klopt((deel / "a.txt").read_text() == "van mij", "staat er al, 'Overslaan': jouw bestand blijft")
gekozen_map.append(str(deel))
ja_nee.append(True)
w.k_kies.click()
w.wacht_op_klus()
klopt((deel / "a.txt").read_text() == "hallo\n", "'Vervangen'")
klopt(ja_nee_tekst[-1] == "Er staan al 2 bestanden met dezelfde naam in die map. Vervangen?", f"the question ({ja_nee_tekst[-1]!r})")

# B077: 'Extract selected' into a folder that holds a folder with the name of a link: nothing is asked, the folder stays, and the window
# names it.
w.open_pad(str(A / "release.tar.gz"))
wacht(lambda: w.stapel.currentWidget() is w.lijst_rand)
docs = TMP / "docs"
(docs / "current").mkdir(parents=True)
(docs / "current" / "thesis.odt").write_text("three years of work")
w.lijst.clearSelection()
zoek_knoop(w, "current").setSelected(True)
zoek_knoop(w, "notes.txt").setSelected(True)
gekozen_map.append(str(docs))
ja_nee_tekst.clear()
w.k_kies.click()
w.wacht_op_klus()
klopt((docs / "current" / "thesis.odt").is_file() and (docs / "notes.txt").read_text() == "new notes" and not ja_nee_tekst,
      f"extract selected: the folder 'current' stays, without a question about replacing a file ({ja_nee_tekst})")
klopt(w.banner.tekst.text() == "Klaar: 1 bestand uitgepakt naar 'docs'. 'current' is overgeslagen: er staat al een map met die naam.",
      f"and the window says which one was skipped, and why ({w.banner.tekst.text()!r})")
w.open_pad(str(W / "boek.zip"))
wacht(lambda: w.stapel.currentWidget() is w.lijst_rand)

# Dubbelklik op een bestand: openen (uitgepakt in een tijdelijke map).
geopend.clear()
w._geactiveerd(zoek_knoop(w, "b.txt"))
klopt(len(geopend) == 1 and Path(geopend[0]).name == "b.txt" and Path(geopend[0]).read_text() == "tweede\n"
      and str(TMP / "thuis" / ".cache") in geopend[0], f"dubbelklik op een bestand: geopend ({geopend})")
# B080: work saved in that copy would be gone after a day. So it is read-only (the folder too: the Text editor saves by putting a
# new file in place), and the window says what it is.
kopie = Path(geopend[0])
klopt(not kopie.stat().st_mode & 0o222 and not kopie.parent.stat().st_mode & 0o222,
      f"the copy is read-only ({kopie.stat().st_mode & 0o777:o} in {kopie.parent.stat().st_mode & 0o777:o})")
klopt(w.banner.tekst.text() == "'b.txt' is open als tijdelijke kopie. Pak het bestand uit om het te veranderen.",
      f"and the window says that it is a temporary copy ({w.banner.tekst.text()!r})")
knoop = zoek_knoop(w, "hoofdstuk")
open_was = knoop.isExpanded()
w._geactiveerd(knoop)
klopt(knoop.isExpanded() != open_was and len(geopend) == 1, "dubbelklik op een map: open- of dichtklappen")

# B128: U+202E turns the rest of a name around, so 'Invoice_<U+202E>fdp.exe' looked like 'Invoice_exe.pdf', with the icon of a
# document. The window and its messages show a mark in its place; the file itself keeps its name.
TURNED, SHOWN = "Invoice_\u202efdp.exe", "Invoice_\ufffdfdp.exe"
maak_zip(W / "invoice.zip", {n: b"MZ" for n in ("a.txt", "b.txt", "c.txt", TURNED, "note\u202e.txt")})
w.open_pad(str(W / "invoice.zip"))
wacht(lambda: w.stapel.currentWidget() is w.lijst_rand)
klopt(namen_in_lijst(w) == ["a.txt", "b.txt", "c.txt", SHOWN, "note\ufffd.txt"],
      f"B128: a character that turns a name around is shown as a mark ({ascii(namen_in_lijst(w))})")


def row_icon(name: str):
    """What the window paints in front of a name."""
    r = w.lijst.visualItemRect(zoek_knoop(w, name))
    return w.lijst.viewport().grab(QRect(r.left(), r.top(), 24, r.height())).toImage()


klopt(row_icon("b.txt") == row_icon("c.txt") != row_icon(namen_in_lijst(w)[3]),
      "B128: a program does not have the icon of a document")
geopend.clear()
w._geactiveerd(w.lijst.topLevelItem(4))
klopt([Path(p).name for p in geopend] == ["note\u202e.txt"]
      and w.banner.tekst.text() == "'note\ufffd.txt' is open als tijdelijke kopie. Pak het bestand uit om het te veranderen.",
      f"B128: it opens under its own name, and the message is readable ({ascii(w.banner.tekst.text())})")
w._toon_bezig("x", 2000)
w._voortgang(500, TURNED)
klopt(w.bezig_naam.text() == SHOWN, f"B128: also while it is busy ({ascii(w.bezig_naam.text())})")
w.stapel.setCurrentWidget(w.lijst_rand)
w.lijst.clearSelection()
w.lijst.topLevelItem(3).setSelected(True)
(TMP / "turned").mkdir()
(TMP / "turned" / TURNED).write_bytes(b"mine")
gekozen_map.append(str(TMP / "turned"))
ja_nee.append(False)
w.k_kies.click()
w.wacht_op_klus()
klopt(ja_nee_tekst[-1] == f"'{SHOWN}' staat al in die map. Vervangen?" and (TMP / "turned" / TURNED).read_bytes() == b"mine",
      f"B128: and in the question about replacing ({ascii(ja_nee_tekst[-1])})")
klopt(up.skipped_text(up.Resultaat(overgeslagen=[TURNED])) == f"'{SHOWN}' is overgeslagen: niet veilig of geen gewoon bestand."
      and up.Fout("lezen", TURNED).uitleg() == f"'{SHOWN}' is niet te lezen.",
      "B128: and in the messages about what was left out or could not be read")
# The name of the archive itself, everywhere in the window: the title, the heading, where it goes, what it is doing, a message, the
# text while you drag it here, and the window to compress.
from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit, QWidget  # noqa: E402


def raw_texts(top) -> list[str]:
    """The texts in this window that still have a character in them that turns a name around."""
    texts = [x for v in (top, *top.findChildren(QWidget)) for x in (v.windowTitle(), v.toolTip())]
    texts += [v.text() for v in top.findChildren(QWidget) if isinstance(v, (QLabel, QAbstractButton, QLineEdit))]
    return [ascii(x) for x in dict.fromkeys(texts) if "\u202e" in x]


zip128 = W / "Docs_\u202efdp.zip"
shutil.copy(W / "invoice.zip", zip128)
w.open_pad(str(zip128))
busy = (w.bezig_kop.text(), raw_texts(w))
wacht(lambda: w.stapel.currentWidget() is w.lijst_rand)
klopt((w.windowTitle(), w.titel.text(), busy[0]) == ("Docs_\ufffdfdp.zip", "Docs_\ufffdfdp.zip", "'Docs_\ufffdfdp.zip' lezen…")
      and "Docs_\ufffdfdp" in w.doel_tekst.text() and not raw_texts(w) + busy[1],
      f"B128: the title and the heading show the name of the archive with the mark ({ascii(w.windowTitle())}, {raw_texts(w) + busy[1]})")
w.melding(up.Fout("schrijven").uitleg(zip128.name) + f" '{zip128.name}'", "fout")
w.sleepvlak.toon("Drop to open", zip128.name)
pack = rk.PackDialog(w, [W / zip128.name])
klopt("Docs_\ufffdfdp.zip" in w.banner.tekst.text() and w.sleepvlak.uitleg == "Docs_\ufffdfdp.zip"
      and pack.naam.text().startswith("Docs_\ufffdfdp") and not raw_texts(w) + raw_texts(pack),
      f"B128: a message, the text while you drag, and the window to compress too ({raw_texts(w) + raw_texts(pack)}, "
      f"{ascii(w.sleepvlak.uitleg)})")
# B395: that window made the name of the new file from what it shows, mark and all.
_as_is, _shown = pack.target().name, pack.naam.text()
pack.naam.setText(_shown.replace("Docs", "Papers"))
_changed = pack.target().name
_plain = rk.PackDialog(w, [W / "boek.zip"])
_can = [_plain.ja.isEnabled(), _plain.naam.setText("\ufffd"), _plain.ja.isEnabled()]
_plain.deleteLater()
klopt((_as_is, _changed, _can) == ("Docs_\u202efdp (2).zip", "Papers_\u202efdp (2).zip", [True, None, False]),
      f"B395: the new file has the characters behind the marks in its name, not the marks ({ascii((_as_is, _changed))}, {_can})")
w.sleepvlak.hide()
pack.deleteLater()
w.melding("")
w.open_pad(str(W / "boek.zip"))
wacht(lambda: w.stapel.currentWidget() is w.lijst_rand)

# Slepen naar buiten: de gekozen bestanden komen in een tijdelijke map.
w.lijst.clearSelection()
zoek_knoop(w, "hoofdstuk").setSelected(True)
paden = w.pak_uit_voor_slepen()
klopt([p.name for p in paden] == ["hoofdstuk"] and (paden[0] / "b.txt").read_text() == "tweede\n",
      "slepen naar buiten: de map 'hoofdstuk'")

# Oude tijdelijke mappen worden opgeruimd.
oud = rk.tijdelijke_map() / "oud"
oud.mkdir()
os.utime(oud, (time.time() - 3 * 86400, time.time() - 3 * 86400))
rk.ruim_op(rk.tijdelijke_map())
klopt(not oud.exists() and paden[0].exists(), "na een dag opgeruimd, nieuwe niet")


# B080: only a copy that is still as it came out of the archive goes away.
def geopend_gisteren(verander, zonder_lijst: bool = False) -> Path:
    """Open b.txt from the archive, let 'verander' do something with the copy, and clean up two days later."""
    geopend.clear()
    w._geactiveerd(zoek_knoop(w, "b.txt"))
    pad = Path(geopend[0])
    os.chmod(pad.parent, 0o755)
    verander(pad)
    if zonder_lijst:
        for lijst_ in rk.tijdelijke_map().glob("*.json"):
            lijst_.unlink()
    os.utime(pad.parent, (time.time() - 2 * 86400, time.time() - 2 * 86400))
    os.chmod(pad.parent, 0o555)
    rk.ruim_op(rk.tijdelijke_map())
    return pad


def bewaar_ernaast(pad: Path) -> None:
    """As an editor saves: a new file next to it, then in its place."""
    (pad.parent / "nieuw").write_text("two hours of work")
    os.replace(pad.parent / "nieuw", pad)


pad = geopend_gisteren(lambda _p: None)
klopt(not pad.parent.exists() and not (rk.tijdelijke_map() / f"{pad.parent.name}.json").exists(), "an unchanged copy goes away")
pad = geopend_gisteren(bewaar_ernaast)
klopt(pad.is_file() and pad.read_text() == "two hours of work", "a copy that was changed is never thrown away")
pad = geopend_gisteren(lambda p: (p.parent / "notes.txt").write_text("mine"))
klopt((pad.parent / "notes.txt").is_file() and not pad.exists(), "nor is a file that was put next to it")
vorig_jaar = time.time() - 365 * 86400       # the time that extracting takes over from an ordinary archive
pad = geopend_gisteren(lambda p: os.utime(p, (vorig_jaar, vorig_jaar)), zonder_lijst=True)
klopt(not pad.parent.exists(), "a copy from an older BugOS goes away too")
pad = geopend_gisteren(bewaar_ernaast, zonder_lijst=True)
klopt(pad.is_file(), "but not when it was changed")
# A Windows program is started from there and may write next to itself: its copy is an ordinary file.
maak_zip(A / "setup.zip", {"Setup.exe": b"MZ"})
w.open_pad(str(A / "setup.zip"))
wacht(lambda: w.stapel.currentWidget() is w.lijst_rand)
geopend.clear()
w._geactiveerd(zoek_knoop(w, "Setup.exe"))
klopt(len(geopend) == 1 and Path(geopend[0]).stat().st_mode & 0o200 and Path(geopend[0]).parent.stat().st_mode & 0o200
      and not w.banner.tekst.text(), f"a Windows installer opens as before ({geopend}, {w.banner.tekst.text()!r})")

# B110: opening and dragging have the limit also for a file that does not say how big it is (a .gz), and the window works meanwhile.
(W / "server.log.gz").write_bytes(_gzip.compress(b"GET /\n" * 1_000_000))
w.open_pad(str(W / "server.log.gz"))
wacht(lambda: w.klus is None and w.stapel.currentWidget() is w.lijst_rand)
kopieen = set(rk.tijdelijke_map().iterdir())
limiet, rk.MAX_SLEPEN = rk.MAX_SLEPEN, 1_000_000
geopend.clear()
w.open_bestand("server.log")
klopt(not geopend and set(rk.tijdelijke_map().iterdir()) == kopieen and w.banner.tekst.text() == "Dat is te groot om zo te doen. Kies 'Uitpakken'.",
      f"a .gz that turns out bigger than the limit is not opened, and nothing of it stays ({geopend}, {w.banner.tekst.text()!r})")
rk.MAX_SLEPEN = limiet
w.open_bestand("server.log")
klopt(len(geopend) == 1 and Path(geopend[0]).stat().st_size == 6_000_000, f"one that is not bigger opens ({geopend})")
kopieen = set(rk.tijdelijke_map().iterdir())
echt_uitpakken = up.uitpakken
gezien: list = []


def endless(*_a, stop=None, **_k):
    """An extraction that only comes to an end with Stop."""
    gezien.append(threading.current_thread() is threading.main_thread())
    eind = time.monotonic() + 4
    while time.monotonic() < eind and not (stop is not None and stop()):
        time.sleep(0.01)
    raise up.Fout("stop")


geopend.clear()
up.uitpakken = endless
QTimer.singleShot(900, lambda: (gezien.append(w.stapel.currentWidget() is w.bezig and w.bezig_stop.isVisible()), w.bezig_stop.click()))
begin = time.monotonic()
w.open_bestand("server.log")
klopt(gezien == [False, True] and time.monotonic() - begin < 3 and not geopend and set(rk.tijdelijke_map().iterdir()) == kopieen
      and w.stapel.currentWidget() is w.lijst_rand and w.voet.isVisible() and w.banner.tekst.text() == "Gestopt.",
      f"opening takes long: the window shows how far it is, and Stop works ({gezien}, {time.monotonic() - begin:.1f} s, {w.banner.tekst.text()!r})")

w9 = rk.Uitpakken([str(W / "server.log.gz")])
w9.show()
wacht(lambda: w9.klus is None and w9.stapel.currentWidget() is w9.lijst_rand)
QTimer.singleShot(200, w9.close)
begin = time.monotonic()
w9.open_bestand("server.log")
klopt(not w9.isVisible() and time.monotonic() - begin < 3 and not geopend and set(rk.tijdelijke_map().iterdir()) == kopieen,
      f"close the window meanwhile: nothing opens and nothing stays ({time.monotonic() - begin:.1f} s, {geopend})")

# The same for dragging, with a real mouse: let go before it is ready, and it stops.
gesleept: list = []


class NoDrag:
    def __init__(self, _bron):
        self.setMimeData = lambda data: gesleept.append([Path(u.toLocalFile()).name for u in data.urls()])
        self.exec = lambda _acties: None


def drag(uitpakken, meanwhile=None) -> float:
    """Drag 'server.log' out of the window while 'uitpakken' does the work. How long the window was busy with it."""
    gezien.clear()
    gesleept.clear()
    up.uitpakken = uitpakken
    rij = w.lijst.visualItemRect(zoek_knoop(w, "server.log")).center()
    plek = [w.lijst.viewport().mapTo(w, rij + QPoint(i * 30, 0)) for i in range(3)]
    los = lambda: QTest.mouseRelease(w.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, plek[2])  # noqa: E731
    begin = time.monotonic()
    QTest.mousePress(w.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, plek[0])
    if meanwhile is not None:
        QTimer.singleShot(300, lambda: meanwhile(plek[2], los))
    QTest.mouseMove(w.windowHandle(), plek[1])
    QTest.qWait(20)
    duur = time.monotonic() - begin
    if QApplication.mouseButtons():
        los()
    QTest.qWait(20)
    return duur


from PySide6.QtWidgets import QApplication  # noqa: E402

echte_drag, rk.QDrag = rk.QDrag, NoDrag
drag(echt_uitpakken)
klopt(gesleept == [["server.log"]], f"drag a file out ({gesleept})")
duur = drag(endless, lambda _plek, los: los())
klopt(gezien == [False] and duur < 2 and not gesleept, f"let go before it is ready: it stops ({gezien}, {duur:.1f} s, {gesleept})")


def moment(*a, **k):
    gezien.append(threading.current_thread() is threading.main_thread())
    time.sleep(0.6)
    return echt_uitpakken(*a, **k)


drag(moment, lambda plek, _los: QTest.mouseMove(w.windowHandle(), plek))
klopt(gezien == [False] and gesleept == [["server.log"]] and w.gekozen_namen() == ["server.log"],
      f"moving the mouse meanwhile changes nothing ({gezien}, {gesleept}, {w.gekozen_namen()})")
rk.QDrag, up.uitpakken = echte_drag, echt_uitpakken

# Een zip met wachtwoord: BugOS vraagt erom, en nog eens als het fout is.
if HEEFT_ZIP:
    shutil.copy(A / "geheim.zip", W / "geheim.zip")
    w.open_pad(str(W / "geheim.zip"))
    klopt(wacht(lambda: w.stapel.currentWidget() is w.lijst_rand) and "met wachtwoord" in w.info.text(),
          f"wachtwoord-zip: '{w.info.text()}'")
    vragen.clear()
    antwoorden[:] = ["fout", "geheim"]
    w.k_alles.click()
    w.wacht_op_klus()
    wacht(lambda: len(vragen) >= 2 and w.klus is None, 3000)
    w.wacht_op_klus()
    klopt(len(vragen) == 2 and "klopt niet" in vragen[1], f"eerst gevraagd, dan 'klopt niet' ({vragen})")
    klopt(wacht(lambda: (W / "boek (3)" / "a.txt").exists()) and (W / "boek (3)" / "a.txt").read_text() == "hallo\n",
          "met het goede wachtwoord: uitgepakt")
    # Annuleren: niets half achtergelaten.
    w.open_pad(str(W / "geheim.zip"))
    wacht(lambda: w.stapel.currentWidget() is w.lijst_rand)
    antwoorden[:] = [None]
    voor = set(W.iterdir())
    w.k_alles.click()
    w.wacht_op_klus()
    klopt(set(W.iterdir()) == voor and w.stapel.currentWidget() is w.lijst_rand, "wachtwoord geannuleerd: niets gemaakt")

# B081: a 7z with a password. The right one works; and without 7-Zip there is no question that has no right answer.
if up.libarchive() is not None:
    for name in ("secret.7z", "secret-names.7z"):
        shutil.copy(A / name, W / name)
        hidden = "names" in name
        os.environ["PATH"] = f"{SEVEN}:{echt_pad}"
        vragen.clear()
        antwoorden[:] = ["fout", "geheim"]
        w.open_pad(str(W / name))
        klopt(wacht(lambda: w.klus is None and w.stapel.currentWidget() is w.lijst_rand) and len(vragen) == (2 if hidden else 0),
              f"{name}: open ({vragen})")
        voor = set(W.iterdir())
        w.k_alles.click()
        wacht(lambda: w.klus is None and "Klaar" in w.banner.tekst.text(), 5000)
        nieuw = [m_ for m_ in set(W.iterdir()) - voor if m_.is_dir()]
        klopt(len(nieuw) == 1 and (nieuw[0] / "hoofdstuk/b.txt").read_text() == "tweede\n" and len(vragen) == 2
              and "klopt niet" in vragen[1], f"{name}: a wrong password, then the right one ({nieuw}, {vragen})")
        os.environ["PATH"] = echt_pad
        echte_seven, up.seven_zip = up.seven_zip, lambda: None
        vragen.clear()
        antwoorden[:] = ["geheim"] * 5
        voor = set(W.iterdir())
        w.open_pad(str(W / name))
        wacht(lambda: w.klus is None, 3000)
        w.k_alles.click()
        w.wacht_op_klus()
        klopt(not vragen and set(W.iterdir()) == voor and w.banner.tekst.text() ==
              f"'{name}' heeft een wachtwoord. Dit soort archief kan BugOS met een wachtwoord niet openen.",
              f"{name} without 7-Zip: no question, but why it does not open ({vragen}, {w.banner.tekst.text()!r})")
        up.seven_zip = echte_seven
        antwoorden.clear()

# B082: a RAR with a password: no question that has no right answer, and nothing that looks like the film.
if up.libarchive() is not None:
    for name in ("movie.rar", "movie-names.rar"):
        waarom = f"'{name}' heeft een wachtwoord. Dit soort archief kan BugOS met een wachtwoord niet openen."
        vragen.clear()
        geopend.clear()
        shutil.copy(A / name, W / name)
        voor = set(W.iterdir())
        w.open_pad(str(W / name))
        wacht(lambda: w.klus is None, 3000)
        if name == "movie.rar":
            klopt("met wachtwoord" in w.info.text() and not w.banner.tekst.text(), f"{name}: open ({w.info.text()})")
            w.open_bestand("movie/film.mkv")
            klopt(w.banner.tekst.text() == waarom and not geopend, f"{name}: open the film: {w.banner.tekst.text()!r}")
            w.melding("")
        w.k_alles.click()
        w.wacht_op_klus()
        klopt(not vragen and set(W.iterdir()) == voor and w.banner.tekst.text() == waarom,
              f"{name}: no question, but why it does not open ({vragen}, {w.banner.tekst.text()!r})")
        w9 = rk.Uitpakken(["--uitpakken", str(W / name)])
        w9.show()
        klopt(wacht(lambda: w9.bezig_stop.text() == "Sluiten", 3000) and w9.isVisible() and w9.banner.tekst.text() == waarom
              and set(W.iterdir()) == voor and not vragen, f"--uitpakken {name}: the same ({w9.banner.tekst.text()!r})")
        w9.close()

# Gevaarlijk archief: een waarschuwing, en alleen het veilige deel.
shutil.copy(A / "kwaad.zip", W / "kwaad.zip")
w.open_pad(str(W / "kwaad.zip"))
klopt(wacht(lambda: w.stapel.currentWidget() is w.lijst_rand) and w.banner_rand.isVisible()
      and "buiten de map" in w.banner.tekst.text() and "buiten.txt" not in "".join(namen_in_lijst(w)),
      f"zip slip: waarschuwing, en de gevaarlijke namen staan niet in de lijst ({namen_in_lijst(w)})")

# B120: the same in the window.
shutil.copy(A / "strange.zip", W / "strange.zip")
w.open_pad(str(W / "strange.zip"))
wacht(lambda: w.klus is None and w.stapel.currentWidget() is w.lijst_rand)
with usb_stick():
    w.k_alles.click()
    w.wacht_op_klus()
klopt(bestanden_in(W / "strange") == {"a.txt": "a", "z.txt": "z"} and w.banner.tekst.text() ==
      f"Klaar: 2 bestanden uitgepakt naar 'strange'. 2 overgeslagen: {GEEN_TEKEN}.",
      f"a name that the stick cannot have: the rest is there, and the window says why ({w.banner.tekst.text()!r})")
# B108: a link in an ordinary archive for Linux, on a stick. Never "damaged".
shutil.copy(A / "release.tar.gz", W / "release.tar.gz")
w.open_pad(str(W / "release.tar.gz"))
wacht(lambda: w.klus is None and w.stapel.currentWidget() is w.lijst_rand)
with usb_stick():
    w.k_alles.click()
    w.wacht_op_klus()
klopt((W / "release/tool-2.1/run").is_file() and w.banner.tekst.text() ==
      f"Klaar: 3 bestanden uitgepakt naar 'release'. 'current' is overgeslagen: {GEEN_LINK}.",
      f"a link on a stick: the rest is there, and the window says why ({w.banner.tekst.text()!r})")

# B103: no warning for an ordinary backup, and for a file that is not safe the words for one file.
shutil.copy(A / "backup.tar.gz", W / "backup.tar.gz")
w.open_pad(str(W / "backup.tar.gz"))
wacht(lambda: w.klus is None and w.stapel.currentWidget() is w.lijst_rand)
klopt(not w.banner.tekst.text(), f"an ordinary backup opens without a warning ({w.banner.tekst.text()!r})")
w.k_alles.click()
w.wacht_op_klus()
klopt(w.banner.tekst.text() == "Klaar: 3 bestanden uitgepakt naar 'backup'.", f"and nothing was skipped ({w.banner.tekst.text()!r})")
# B102: a folder or a file from an archive that writes its names in another way than the list shows them.
for archief, rij, telt, wil in (("backup.tar.gz", "photos", "2 bestanden gekozen", {"photos", "photos/a.jpg", "photos/2025", "photos/2025/b.jpg"}),
                                ("backup.tar.gz", "b.jpg", "1 bestand gekozen", {"b.jpg"}),
                                ("windows.zip", "docs", "1 bestand gekozen", {"docs", "docs/brief.txt"}),
                                ("long.zip", up.veilige_naam(LONG).name, "1 bestand gekozen", None)):
    shutil.copy(A / archief, W / archief)
    w.open_pad(str(W / archief))
    wacht(lambda: w.klus is None and w.stapel.currentWidget() is w.lijst_rand)
    w.lijst.clearSelection()
    zoek_knoop(w, rij).setSelected(True)
    onderin = w.keus_tekst.text()
    naar = nieuwe_map()
    gekozen_map.append(str(naar))
    w.k_kies.click()
    w.wacht_op_klus()
    uit = set(bestanden_in(naar))
    klopt(onderin.startswith(telt) and (uit == wil if wil else len(uit) == 2),
          f"{archief}: choose '{rij}' in the list and extract it ({onderin!r}, {sorted(uit)}, {w.banner.tekst.text()!r})")
w.open_pad(str(A / "windows-setup.zip"))
wacht(lambda: w.klus is None and w.stapel.currentWidget() is w.lijst_rand)
geopend.clear()
w._geactiveerd(zoek_knoop(w, "Setup.msi"))
klopt(len(geopend) == 1 and Path(geopend[0]).name == "Setup.msi" and (Path(geopend[0]).parent / "data/files.dat").is_file()
      and not list(Path(geopend[0]).parent.rglob("readme.txt")), f"an installer in a zip with Windows names still gets the files next to it ({geopend})")
maak_zip(A / "one.zip", {"../x.txt": b"x", "ok.txt": b"ok"})
w.open_pad(str(A / "one.zip"))
wacht(lambda: w.klus is None and w.stapel.currentWidget() is w.lijst_rand)
klopt(w.banner.tekst.text() == "Let op: 1 bestand in dit archief wijst naar een plek buiten de map. Het wordt niet uitgepakt.",
      f"a warning about one file ({w.banner.tekst.text()!r})")

# Kapot of geen archief: een melding, terug naar het begin.
w.open_pad(str(A / "half.zip"))
klopt(wacht(lambda: w.stapel.currentWidget() is w.leeg) and "kapot" in w.banner.tekst.text(),
      f"kapotte zip: '{w.banner.tekst.text()}'")
w.open_pad(str(A / "geen.zip"))
klopt(wacht(lambda: w.stapel.currentWidget() is w.leeg) and w.banner.tekst.text(), "geen archief: een melding")

# Een los .gz-bestand.
w.open_pad(str(A / "rapport.txt.gz"))
klopt(wacht(lambda: w.stapel.currentWidget() is w.lijst_rand) and namen_in_lijst(w) == ["rapport.txt"], "los .gz-bestand")

# B104: when packing fails, the reason is never that you have to download the new zip again.
echte_pack, up._pack_zip = up._pack_zip, lambda *_a: 1 // 0
(W / "x.txt").write_text("x")
w.inpakken([W / "x.txt"])
w.wacht_op_klus()
up._pack_zip = echte_pack
klopt(w.banner.tekst.text() == "'x.zip' kon niet gemaakt worden." and not (W / "x.zip").exists(),
      f"packing that fails: {w.banner.tekst.text()!r}")

# B105: something you may not read is not in the zip, and the window says so.
project = maak_project()
NIET_LEZEN = "3 overgeslagen: geen toestemming om te lezen."
with as_ordinary_user(project.parent):
    w.inpakken([project])
    wacht(lambda: w.klus is None and "Klaar" in w.banner.tekst.text())
    klopt(w.banner.tekst.text() == f"Klaar: 'project.zip' staat naast je bestanden. {NIET_LEZEN}" and (project.parent / "project.zip").exists(),
          f"compress a folder with something you may not read: {w.banner.tekst.text()!r}")
    w.inpakken([project / "secret.txt"])
    w.wacht_op_klus()
    klopt(w.banner.tekst.text() == "'secret.zip' kon niet gemaakt worden. 'secret.txt' is overgeslagen: geen toestemming om te lezen.",
          f"only a file you may not read: {w.banner.tekst.text()!r}")
    # From Files: the window closes when all is well, and stays when it has something to say.
    gestart.clear()
    w9 = rk.Uitpakken(["--inpakken", str(project)])
    w9.show()
    klopt(wacht(lambda: w9.bezig_stop.text() == "Sluiten", 3000) and w9.isVisible() and w9.bezig_kop.text() == "Klaar"
          and w9.banner.tekst.text() == f"Klaar: 'project (2).zip' staat naast je bestanden. {NIET_LEZEN}"
          and gestart == [("bugos-files", str(project.parent / "project (2).zip"))], f"--inpakken: the same ({w9.banner.tekst.text()!r}, {gestart})")
    w9.close()

# B124: the window names the shortcuts that are not in it.
p, link, stuk = shortcuts()
for wat, wil in (([p], f"Klaar: 'project.zip' staat naast je bestanden. 2 overgeslagen: 'project/photos' ({NAAR_MAP}), "
                       f"'project/gone.txt' ({WERKT_NIET})."),
                 ([link], "Klaar: 'My photos.zip' staat naast je bestanden."),
                 ([p / "a.txt", stuk], f"Klaar: 'a.zip' staat naast je bestanden. 'old.txt' is overgeslagen: {WERKT_NIET}."),
                 ([stuk], f"'old.zip' kon niet gemaakt worden. 'old.txt' is overgeslagen: {WERKT_NIET}."),
                 ([p / "never.txt"], "Die bestanden zijn er niet meer.")):
    w.inpakken(wat)
    klopt(wacht(lambda wil=wil: w.klus is None and w.banner.tekst.text() == wil, 3000),
          f"compress {' and '.join(x.name for x in wat)}: {w.banner.tekst.text()!r}")

# Bestanden erop slepen: inpakken als zip.
sleep = TMP / "sleep"
sleep.mkdir()
(sleep / "x.txt").write_text("x")
(sleep / "y.txt").write_text("y")
data = QMimeData()
data.setUrls([QUrl.fromLocalFile(str(sleep / "x.txt")), QUrl.fromLocalFile(str(sleep / "y.txt"))])
from PySide6.QtGui import QDragEnterEvent  # noqa: E402
w.dragEnterEvent(QDragEnterEvent(QPoint(10, 10), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton,
                                 Qt.KeyboardModifier.NoModifier))
klopt(w.sleepvlak.isVisible() and "in te pakken" in w.sleepvlak.tekst and w.sleepvlak.uitleg == "2 onderdelen",
      f"erover slepen: '{w.sleepvlak.tekst}' ({w.sleepvlak.uitleg})")
los = QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier)
w.dropEvent(los)
klopt(not w.sleepvlak.isVisible(), "losgelaten: het sleepvlak weg")
w.wacht_op_klus()
klopt(wacht(lambda: (sleep / "x.zip").exists() and w.archief == sleep / "x.zip"), "bestanden erop slepen: 'x.zip'")
w.wacht_op_klus()
klopt(wacht(lambda: namen_in_lijst(w) == ["x.txt", "y.txt"]) and "x.zip" in w.banner.tekst.text(),
      f"en meteen te zien ({namen_in_lijst(w)}, '{w.banner.tekst.text()}')")
# Een archief erop slepen: openen.
data = QMimeData()
data.setUrls([QUrl.fromLocalFile(str(W / "boek.zip"))])
w.dropEvent(QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier))
klopt(wacht(lambda: w.archief == W / "boek.zip" and w.stapel.currentWidget() is w.lijst_rand), "een zip erop slepen: open")

# Stoppen tijdens het uitpakken: niets half achtergelaten.
GROOT_ZIP = TMP / "groot.zip"
with zipfile.ZipFile(GROOT_ZIP, "w", zipfile.ZIP_STORED) as z:
    for i in range(40):
        z.writestr(f"groot/{i}.bin", os.urandom(2_000_000))
w.open_pad(str(GROOT_ZIP))
wacht(lambda: w.stapel.currentWidget() is w.lijst_rand)
w.k_alles.click()
QTest.qWait(30)
w.stop_klus()
w.wacht_op_klus()
klopt(wacht(lambda: w.klus is None) and not (TMP / "groot").exists() and w.stapel.currentWidget() is w.lijst_rand
      and w.banner.tekst.text() == "Gestopt.", "stoppen: de halve map is weer weg")


# B127: the new folder is there from the start, so you may already work in it. Stop, or damage near the end of the archive, removes what
# came out of the archive and never your own work.
def with_own_work(zip_: Path, then=lambda: None) -> Path:
    """Extract all. As soon as file 3 comes out: put a file of your own in the new folder, change one that is ready, and do 'then'."""
    w.open_pad(str(zip_))
    wacht(lambda: w.klus is None and w.stapel.currentWidget() is w.lijst_rand)
    folder, meld = zip_.with_suffix(""), rk.Klus.meld

    def meanwhile(klus, gedaan, naam):
        if naam.endswith("/3.bin") and not (folder / "my notes.txt").exists():
            (folder / "my notes.txt").write_text("typed while it was extracting")
            (folder / "1.bin").write_text("changed by me")
            then()
        meld(klus, gedaan, naam)
    rk.Klus.meld = meanwhile
    w.k_alles.click()
    w.wacht_op_klus()
    rk.Klus.meld = meld
    return folder


COURSE = TMP / "course.zip"
with zipfile.ZipFile(COURSE, "w", zipfile.ZIP_STORED) as z:
    for i in range(10):
        z.writestr(f"course/{i}.bin", os.urandom(300_000))
    waar = z.getinfo("course/8.bin").header_offset
with open(COURSE, "r+b") as f:
    f.seek(waar + 5000)
    f.write(b"damaged" * 10)
for wat, zip_, dan, waarom in (
        ("Stop", GROOT_ZIP, lambda: w.klus.stop(), "Gestopt."),
        ("a damaged archive", COURSE, lambda: None, "'course.zip' is kapot of niet helemaal gedownload. Download het nog eens.")):
    map_ = with_own_work(zip_, dan)
    klopt(bestanden_in(map_) == {"1.bin": "changed by me", "my notes.txt": "typed while it was extracting"}
          and w.banner.tekst.text() == f"{waarom} '{map_.name}' is blijven staan, want er staan andere bestanden in.",
          f"{wat}: your own work in the new folder stays, the rest goes away, and the window says so ({bestanden_in(map_)}, "
          f"{w.banner.tekst.text()!r})")
if HEEFT_ZIP:
    # While one window asks for the password, another one extracts the same archive. A wrong password and Cancel in the first one never
    # touch the folder of the other one.
    P = TMP / "two windows"
    P.mkdir()
    shutil.copy(A / "geheim.zip", P / "geheim.zip")
    ander = rk.Uitpakken([str(P / "geheim.zip")])
    w.open_pad(str(P / "geheim.zip"))
    wacht(lambda: w.klus is None and ander.klus is None and bool(w.items) and bool(ander.items))

    def meanwhile_there(*_a, **_k):
        rk.vraag_tekst = nep_vraag_tekst
        ander.alles_uitpakken()
        ander.wacht_op_klus()
        (P / "boek" / "a.txt").write_text("changed after extracting")
        return "fout"
    rk.vraag_tekst = meanwhile_there
    vragen.clear()
    antwoorden[:] = ["geheim", None]
    w.alles_uitpakken()
    wacht(lambda: len(vragen) == 2 and w.klus is None)
    klopt(sorted(p_.name for p_ in P.iterdir()) == ["boek", "geheim.zip"] and w.banner.tekst.text() == "Gestopt."
          and (P / "boek/a.txt").read_text() == "changed after extracting" and (P / "boek/hoofdstuk/b.txt").is_file(),
          f"two windows: Cancel at the password leaves the folder of the other window alone ({bestanden_in(P)})")
    ander.close()
w.close()

# Vanuit Bestanden: --uitpakken (meteen, in een nieuwe map naast het archief) en --inpakken.
B = TMP / "bestanden"
B.mkdir()
shutil.copy(A / "boek.zip", B / "boek.zip")
shutil.copy(A / "los.zip", B / "los.zip")
gestart.clear()
w2 = rk.Uitpakken(["--uitpakken", str(B / "boek.zip"), str(B / "los.zip")])
w2.show()
klopt(wacht(lambda: not w2.isVisible(), 8000), "--uitpakken: klaar en weer dicht")
klopt(bestanden_in(B / "boek").get("hoofdstuk/b.txt") == "tweede\n" and bestanden_in(B / "los").get("een.txt") == "1",
      "beide archieven uitgepakt naast zichzelf")
klopt(gestart == [("bugos-files", str(B / "los"))], f"Bestanden laat het resultaat zien ({gestart})")

gestart.clear()
w3 = rk.Uitpakken(["--uitpakken", str(A / "half.zip")])
w3.show()
klopt(wacht(lambda: w3.bezig_stop.text() == "Sluiten") and w3.isVisible() and "kapot" in w3.banner.tekst.text(),
      "--uitpakken van een kapotte zip: melding en 'Sluiten'")
bar_checks(w3, "--uitpakken", 14)
w3.bezig_stop.click()
klopt(wacht(lambda: not w3.isVisible()) and not gestart, "'Sluiten'")
# B127: Stop with work of your own in the new folder: this window says so too, before it closes.
meld = rk.Klus.meld


def stop_with_own_work(klus, gedaan, naam):
    (TMP / "course" / "my notes.txt").write_text("typed while it was extracting")
    klus.stop()
    meld(klus, gedaan, naam)


shutil.rmtree(TMP / "course")
rk.Klus.meld = stop_with_own_work
w3 = rk.Uitpakken(["--uitpakken", str(COURSE)])
w3.show()
klopt(wacht(lambda: w3.bezig_stop.text() == "Sluiten") and w3.isVisible() and w3.bezig_kop.text() == "Gestopt"
      and w3.banner.tekst.text() == "Gestopt. 'course' is blijven staan, want er staan andere bestanden in."
      and list(bestanden_in(TMP / "course")) == ["my notes.txt"], f"--uitpakken: it says that the folder stays ({w3.banner.tekst.text()!r})")
rk.Klus.meld = meld
w3.close()


# B106: one archive that goes wrong never stops the others, and the window says at the end what went wrong.
def in_a_row(*namen: str):
    """--uitpakken of these archives (copies in a new folder), until the window is closed or has something to say."""
    plek = nieuwe_map()
    for naam in namen:
        bron = next(m for m in (A, TMP) if (m / naam.split("/")[-1]).is_file())
        shutil.copy(bron / naam.split("/")[-1], plek / naam.replace("/", "-"))
    gestart.clear()
    venster = rk.Uitpakken(["--uitpakken", *(str(plek / n.replace("/", "-")) for n in namen)])
    venster.show()
    wacht(lambda: not venster.isVisible() or venster.bezig_stop.text() == "Sluiten", 15000)
    return venster, plek, {p.name for p in plek.iterdir() if p.is_dir()}


w3, plek, mappen = in_a_row("half.zip", "boek.zip", "course.zip", "los.zip")
klopt(mappen == {"boek", "los"} and (plek / "boek/hoofdstuk/b.txt").is_file() and w3.isVisible() and w3.bezig_kop.text() == "Klaar"
      and w3.banner.tekst.text() == "'half.zip' is kapot of niet helemaal gedownload. Download het nog eens.\n"
                                    "'course.zip' is kapot of niet helemaal gedownload. Download het nog eens."
      and gestart == [("bugos-files", str(plek / "los"))],
      f"two of four archives are damaged: the other two come out, and the window names them ({mappen}, {w3.banner.tekst.text()!r}, {gestart})")
w3.close()
w3, plek, mappen = in_a_row(*(f"{i}/half.zip" for i in range(6)))
klopt(not mappen and w3.bezig_kop.text() == "Dat lukte niet" and w3.banner.tekst.text().count("kapot") == 3
      and w3.banner.tekst.text().endswith("\nen nog 3") and not gestart, f"six damaged ones: three names, and how many more ({w3.banner.tekst.text()!r})")
QTest.qWait(50)
klopt(w3.banner.height() >= w3.banner.heightForWidth(w3.banner.width()) and w3.bezig_stop.visibleRegion().boundingRect().size() ==
      w3.bezig_stop.size(), f"and the window has room for all of it ({w3.size()}, {w3.banner.size()})")
w3.close()
# B107: files that were left out are named here too, as in the ordinary window. Nothing left out: it closes.
w3, plek, mappen = in_a_row("kwaad.zip", "los.zip")
klopt(mappen == {"goed", "los"} and w3.isVisible() and w3.bezig_kop.text() == "Klaar" and w3.banner.soort == "let_op"
      and w3.banner.tekst.text() == "Klaar: 2 bestanden uitgepakt naar 'goed'. 4 overgeslagen: niet veilig of geen gewoon bestand."
      and gestart == [("bugos-files", str(plek / "los"))],
      f"--uitpakken: the window stays open to say what was left out ({w3.isVisible()}, {w3.banner.tekst.text()!r}, {gestart})")
w3.close()
w3, plek, mappen = in_a_row("kwaad.zip", "half.zip")
klopt(w3.banner.soort == "fout" and w3.banner.tekst.text().split("\n") == [
    "Klaar: 2 bestanden uitgepakt naar 'goed'. 4 overgeslagen: niet veilig of geen gewoon bestand.",
    "'half.zip' is kapot of niet helemaal gedownload. Download het nog eens."], f"both of them ({w3.banner.tekst.text()!r})")
w3.close()
if HEEFT_ZIP:
    vragen.clear()
    antwoorden[:] = [None]
    w3, plek, mappen = in_a_row("geheim.zip", "los.zip")
    klopt(mappen == {"los"} and len(vragen) == 1 and not w3.isVisible(), f"Cancel at the password of the first: the second comes out ({mappen})")
# Stop is for all of them.
meld = rk.Klus.meld
rk.Klus.meld = lambda klus, gedaan, naam: (klus.stop(), meld(klus, gedaan, naam))[1]
w3, plek, mappen = in_a_row("boek.zip", "los.zip")
klopt(not mappen and not w3.isVisible() and not gestart, f"Stop: the rest does not start any more ({mappen})")
rk.Klus.meld = meld
# Also while it is still reading what is in the first one.
lijst_was = up.lijst
up.lijst = lambda *a, **k: (w3s[-1].klus.stop(), lijst_was(*a, **k))[1]
w3s: list = []
echte_start = rk.Uitpakken._start_klus
rk.Uitpakken._start_klus = lambda zelf, *a: (w3s.append(zelf), echte_start(zelf, *a))[1]
w3, plek, mappen = in_a_row("boek.zip", "los.zip")
rk.Uitpakken._start_klus, up.lijst = echte_start, lijst_was
klopt(not mappen and not w3.isVisible() and not gestart, f"Stop while it reads: nothing is extracted ({mappen})")

# B123: where nothing can be written (a CD, a locked card) it asks for another folder: once for the whole row.
gevraagd: list[str] = []
kies_map_was = bugos_kiezer.kies_map
bugos_kiezer.kies_map = lambda _ouder, titel, *_a, **_k: gevraagd.append(titel) or kies_map_was()
card = nieuwe_map() / "card"
elders = card.parent / "elders"
(card / "photos").mkdir(parents=True)
(card / "photos" / "a.jpg").write_text("a")
elders.mkdir()
for naam in ("boek.zip", "los.zip"):
    shutil.copy(A / naam, card / naam)
NIET_HIER = "In die map kan niets gezet worden. Kies een andere map."


def from_card(*args: str, kies=()):
    """What Files starts for something on the card, with these answers to the question for a folder."""
    gestart.clear()
    gevraagd.clear()
    gekozen_map[:] = [str(k) for k in kies]
    venster = rk.Uitpakken([args[0], *(str(card / a) for a in args[1:])])
    venster.show()
    wacht(lambda: not venster.isVisible() or venster.bezig_stop.text() == "Sluiten", 8000)
    return venster, sorted(p.name for p in elders.iterdir())


with as_ordinary_user(card.parent):
    os.chmod(card, 0o555)
    w3, daar = from_card("--uitpakken", "boek.zip", "los.zip", kies=[elders])
    klopt(daar == ["boek", "los"] and gevraagd == ["Waar moet de nieuwe map komen?"] and not w3.isVisible()
          and gestart == [("bugos-files", str(elders / "los"))], f"extract on a locked card: it asks where, once ({daar}, {gevraagd}, {w3.banner.tekst.text()!r})")
    w3.close()
    w3, daar = from_card("--uitpakken", "boek.zip", kies=[card, elders])
    klopt(daar == ["boek", "boek (2)", "los"] and len(gevraagd) == 2, f"the card again: it asks again ({daar}, {gevraagd})")
    w3.close()
    w3, daar = from_card("--uitpakken", "boek.zip", "los.zip")
    klopt(daar == ["boek", "boek (2)", "los"] and len(gevraagd) == 1 and w3.isVisible() and w3.banner.tekst.text() == f"'boek.zip': {NIET_HIER}",
          f"Cancel: not asked again for the next one, and it still says why ({gevraagd}, {w3.banner.tekst.text()!r})")
    w3.close()
    w.open_pad(str(card / "boek.zip"))
    wacht(lambda: w.klus is None and w.stapel.currentWidget() is w.lijst_rand)
    gekozen_map[:] = [str(elders)]
    w.k_alles.click()
    klopt(wacht(lambda: w.klus is None and w.banner.tekst.text() == "Klaar: 4 bestanden uitgepakt naar 'boek (3)'.") and (elders / "boek (3)").is_dir(),
          f"the ordinary window asks too ({w.banner.tekst.text()!r})")
    # The same for Compress.
    w3, daar = from_card("--inpakken", "photos", kies=[elders])
    klopt("photos.zip" in daar and gevraagd == ["Waar moet 'photos.zip' komen?"] and not w3.isVisible()
          and gestart == [("bugos-files", str(elders / "photos.zip"))], f"compress on a locked card: it asks where ({daar}, {gevraagd}, {w3.banner.tekst.text()!r})")
    w3.close()
    w3, daar = from_card("--inpakken", "photos")
    klopt(len(gevraagd) == 1 and w3.isVisible() and w3.banner.tekst.text() == NIET_HIER, f"Cancel: it still says why ({w3.banner.tekst.text()!r})")
    w3.close()
    gekozen_map[:] = [str(elders)]
    w.inpakken([card / "photos"])
    klopt(wacht(lambda: w.klus is None and w.banner.tekst.text() == "Klaar: 'photos (2).zip' staat in 'elders'."),
          f"the ordinary window ({w.banner.tekst.text()!r})")
# A full drive ('... or choose another place'): it asks as well.
make_target = up.make_target
up.make_target = lambda archief, items, map_: make_target(archief, items, map_) if map_ == elders else (_ for _ in ()).throw(up.Fout("ruimte"))
os.chmod(card, 0o755)
w3, daar = from_card("--uitpakken", "los.zip", kies=[elders])
up.make_target = make_target
klopt("los (2)" in daar and len(gevraagd) == 1 and not w3.isVisible(), f"a full drive: it asks where ({daar}, {gevraagd})")
w3.close()
# B109: an archive that is too big for the drive (FAT): it says so, and asks for another place.
raw = nieuwe_map()
for i in range(2):
    (raw / f"{i}.mkv").write_bytes(os.urandom(900_000))
for fmt, (ext, *_rest) in up.PACK_FORMATS.items():
    gevraagd.clear()
    with small_drive():
        w.inpakken([raw], fmt)
        w.wacht_op_klus()
    klopt(w.banner.tekst.text() == f"'{raw.name}{ext}' is {TE_GROOT}." and gevraagd == [f"Waar moet '{raw.name}{ext}' komen?"]
          and not list(raw.parent.glob(f"*{raw.name}*{ext}")) and not list(raw.parent.glob(".bugos-inpak-*")),
          f"{fmt}: too big for the drive ({w.banner.tekst.text()!r}, {gevraagd})")
# A file that cannot be read to its end is no reason to look for another folder.
bad = nieuwe_map() / "bad"
bad.mkdir()
(bad / "photo.jpg").symlink_to("/proc/self/mem")
gevraagd.clear()
for fmt in ("zip", "7z"):
    w.inpakken([bad], fmt)
    w.wacht_op_klus()
    klopt(not gevraagd and w.banner.tekst.text() == "'bad/photo.jpg' is niet te lezen." and os.listdir(bad.parent) == ["bad"],
          f"{fmt}: a bad file is named, and nothing is asked ({gevraagd}, {w.banner.tekst.text()!r})")
log = nieuwe_map() / "log.txt"
log.write_bytes(b"x" * 2_000_000)
rk.Klus.meld = lambda klus, gedaan, naam: os.truncate(log, 10)
w.inpakken([log], "tar.gz")
w.wacht_op_klus()
rk.Klus.meld = meld
klopt(not gevraagd and w.banner.tekst.text() == "'log.tar.gz' kon niet gemaakt worden." and os.listdir(log.parent) == ["log.txt"],
      f"tar.gz: a file that gets shorter while it is read ({gevraagd}, {w.banner.tekst.text()!r})")
bugos_kiezer.kies_map = kies_map_was

gestart.clear()
(B / "map").mkdir()
(B / "map" / "c.txt").write_text("c")
w4 = rk.Uitpakken(["--inpakken", str(B / "map"), str(B / "los.zip")])
w4.show()
klopt(wacht(lambda: not w4.isVisible(), 8000) and (B / "map.zip").exists(), "--inpakken: 'map.zip', en dicht")
with zipfile.ZipFile(B / "map.zip") as z:
    klopt(set(z.namelist()) == {"map/", "map/c.txt", "los.zip"}, f"met alles erin ({z.namelist()})")
klopt(gestart == [("bugos-files", str(B / "map.zip"))], "Bestanden laat de zip zien")

# --inpakken-als: first the PackDialog (name, format, password).
dialogen: list = []


def nep_exec(d, doe=None):
    dialogen.append(d)
    return (doe or (lambda _d: QDialog.DialogCode.Rejected))(d)


from PySide6.QtWidgets import QDialog  # noqa: E402

rk.PackDialog.exec = lambda d: nep_exec(d)
gestart.clear()
w6 = rk.Uitpakken(["--inpakken-als", str(B / "map")])
w6.show()
klopt(wacht(lambda: not w6.isVisible(), 8000) and dialogen and not list(B.glob("map (2)*")),
      "--inpakken-als, cancelled: nothing made, closed")
d = dialogen[-1]
klopt(d.fmt() == "zip" and d.naam.text() == "map (2)" and d.ext.text() == ".zip" and d.ja.isEnabled(),
      f"the dialog: zip, name 'map (2)' ({d.naam.text()}{d.ext.text()})")
klopt(not d.ww.isVisible() and d.slot.isEnabled(), "no password fields until you switch it on")


def kies(d, fmt="7z", naam="Mijn pakket", ww=None):
    d.naam.setText(naam)
    d.kaarten[fmt].click()
    if ww:
        d.slot.schuif.setChecked(True)
        d.ww.setText(ww[0])
        d.ww2.setText(ww[1])
    return QDialog.DialogCode.Accepted if d.ja.isEnabled() else QDialog.DialogCode.Rejected


rk.PackDialog.exec = lambda d: nep_exec(d, lambda d_: kies(d_, "7z"))
w7 = rk.Uitpakken(["--inpakken-als", str(B / "map")])
w7.show()
klopt(wacht(lambda: not w7.isVisible(), 8000) and (B / "Mijn pakket.7z").exists(),
      "--inpakken-als 7z: 'Mijn pakket.7z', and closed")
d = dialogen[-1]
klopt(d.ext.text() == ".7z" and not d.slot.isEnabled() and "zip" in d.slot_uitleg.text(),
      f"7z: no password ('{d.slot_uitleg.text()}')")
klopt(gestart[-1] == ("bugos-files", str(B / "Mijn pakket.7z")), "Files shows the new 7z")

# A zip with a password: both fields must match.
d = rk.PackDialog(None, [B / "map"])
d.slot.schuif.setChecked(True)
klopt(d.ww.isVisibleTo(d) and not d.ja.isEnabled(), "password on: two fields, 'Compress' waits")
d.ww.setText("abc")
d.ww2.setText("abd")
klopt(not d.ja.isEnabled() and d.ww_fout.text(), f"not the same: '{d.ww_fout.text()}'")
d.ww2.setText("abc")
klopt(d.ja.isEnabled() and d.password() == "abc" and not d.ww_fout.text(), "the same: OK")
d.kaarten["tar.gz"].click()
klopt(d.password() is None and not d.slot.schuif.isChecked() and d.target().name == "map (2).tar.gz",
      "another format: the password is gone")
d.naam.setText("n" * 255)
klopt(len(d.target().name) == 255 and d.target().name.endswith("n.tar.gz"),
      f"B391: a name of 255 bytes fits with its extension too ('…{d.target().name[-9:]}', {len(d.target().name)})")
d.naam.setText("a/b")
klopt(not d.ja.isEnabled(), "a name with '/': not allowed")
d.close()

rk.PackDialog.exec = lambda d: nep_exec(d, lambda d_: kies(d_, "zip", "Slot", ("Zeer geheim", "Zeer geheim")))
w8 = rk.Uitpakken(["--inpakken-als", str(B / "map")])
w8.show()
klopt(wacht(lambda: not w8.isVisible(), 8000) and (B / "Slot.zip").exists()
      and all(i.versleuteld for i in up.lijst(B / "Slot.zip") if not i.map), "--inpakken-als with a password")

if HEEFT_ZIP:
    shutil.copy(A / "geheim.zip", B / "geheim.zip")
    antwoorden[:] = [None]
    w5 = rk.Uitpakken(["--uitpakken", str(B / "geheim.zip")])
    w5.show()
    klopt(wacht(lambda: not w5.isVisible(), 8000) and not (B / "boek (2)").exists(),
          "--uitpakken met wachtwoord, geannuleerd: niets gemaakt, dicht")

# B735: "Compress" on a folder with a lot in it. The window counted all of it before it showed anything, twice, and stood
# still meanwhile: 3.5 s for 31,000 files on a fast disk, a minute on a slow one.
_walk = up._alle_bestanden


def slow_walk(*a, **k):
    time.sleep(1)
    return _walk(*a, **k)


up._alle_bestanden = slow_walk
_began = time.monotonic()
d = rk.PackDialog(None, [B / "map"])
_took, _first = time.monotonic() - _began, d.uitleg.text()
klopt(_took < 0.6 and _first == "map" and wacht(lambda: d.uitleg.text().startswith("map · ")),
      f"B735: the dialog of a big folder is there at once, and says how much it is when that is known ({_took:.1f} s, {_first!r}, {d.uitleg.text()!r})")
d.close()
w9 = rk.Uitpakken([])
w9.show()
_seen: list[tuple[str, int]] = []
_so_much = w9._so_much
w9._so_much = lambda n: (_so_much(n), _seen.append((w9.bezig_getal.text(), w9.balkje.maximum())))
_began = time.monotonic()
w9.inpakken([B / "map"], doel=B / "counted.zip")
_took, _longest, _last = time.monotonic() - _began, 0.0, time.monotonic()
while w9.klus is not None and time.monotonic() - _began < 10:
    QApplication.processEvents()
    _longest, _last = max(_longest, time.monotonic() - _last), time.monotonic()
    time.sleep(0.01)
_all = up.inpak_grootte([B / "map"])
klopt(_took < 0.3 and _longest < 0.3 and (B / "counted.zip").exists()
      and _seen[:2] == [("Even geduld…", 0), (f"0 van {up.grootte_tekst(_all)}", 1000)],
      f"B735: packing it: the window goes on, and the bar runs when it knows how much there is ({_took:.1f} s, {_longest:.1f} s, {_seen})")
w9.close()
up._alle_bestanden = _walk
klopt(soort_fout(lambda: up.inpakken([B / "map"], B / "stopped.zip", stop=lambda: True)) == "stop" and not list(B.glob("*stopped*"))
      and soort_fout(lambda: up._alle_bestanden([B / "map"], stop=lambda: True)) == "stop", "B735: Stop works while it still counts")

# A Windows installer opened from an archive brings the files of its folder (MobaXterm: the .msi needs its .dat).
moba = [up.Item("MobaXterm/", map=True), up.Item("MobaXterm/MobaXterm_installer_26.7.msi"),
        up.Item("MobaXterm/MobaXterm_installer.dat"), up.Item("MobaXterm/data/x.cab"), up.Item("lees mij.txt"),
        up.Item("los.msi"), up.Item("anders/Setup.EXE")]
klopt(sorted(up.mee_openen("MobaXterm/MobaXterm_installer_26.7.msi", moba)) == [
    "MobaXterm/MobaXterm_installer.dat", "MobaXterm/MobaXterm_installer_26.7.msi", "MobaXterm/data/x.cab"],
    "open an .msi from an archive: with the files of its folder (its .dat, subfolders), not the rest")
klopt(up.mee_openen("lees mij.txt", moba) == ["lees mij.txt"] and up.mee_openen("anders/Setup.EXE", moba) == ["anders/Setup.EXE"]
      and len(up.mee_openen("los.msi", moba)) == len([i for i in moba if not i.map]),
      "open a text file: that file alone; an installer at the top: the whole archive; also .EXE in capitals")

# B726: a network drive that is off. The window never came with an archive on it, and when the drive went off meanwhile, it stood still for
# good at the first click, and Stop did nothing.
import bugos_files_silent as silent  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402

NAS = TMP / "nas"
(NAS / "folder").mkdir(parents=True)
(NAS / "folder" / "note.txt").write_text("hello")
shutil.copy(A / "boek.zip", NAS / "boek.zip")
drive = SilentDrive(NAS, TMP / "proc726")
drive.start()
drive.mount()
silent.SLEEPS, _sleeps = 0.8, silent.SLEEPS
WAITS = "Wachten op de schijf…"


def until(ready, for_: float = 6) -> bool:
    end = time.monotonic() + for_
    while not ready() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)   # (the threads go on: QTest.qWait keeps them waiting)
    return bool(ready())


def off() -> None:
    until(lambda: False, 0.1)   # (what it is busy with is ready first)
    drive.on.clear()
    drive.questions.clear()


def back() -> None:
    drive.on.set()
    until(lambda: not any(silent.silent_for(NAS / n) for n in ("boek.zip", "folder")))


def silent_words(name: str) -> str:
    return f"'{name}' staat op een schijf die niet reageert."


def says(win) -> str:
    return "" if win.banner_rand.isHidden() else win.banner.tekst.text()


def page(win) -> str:
    return {win.leeg: "empty", win.lijst_rand: "list", win.bezig: "busy"}[win.stapel.currentWidget()]


def seconds(do, *a) -> float:
    began = time.monotonic()
    do(*a)
    return time.monotonic() - began


off()
_offer: list = []
_took = seconds(lambda: _offer.append(rk.download_offer([str(NAS / "boek.zip")])))
klopt(_offer == [None] and _took < 1.5 and not drive.questions, f"B726: no question to the drive before the window is there ({_offer}, {_took:.1f} s, "
      f"asked {drive.questions})")
_began = time.monotonic()
w = rk.Uitpakken([str(NAS / "boek.zip")])
w.show()
_took, _first = time.monotonic() - _began, (page(w), w.bezig_kop.text(), w.bezig_naam.text(), w.bezig_stop.isVisible(), says(w))
klopt(_took < 1.5 and _first == ("busy", "'boek.zip' lezen…", WAITS, True, "") and until(lambda: says(w) == silent_words("boek.zip"))
      and page(w) == "empty" and not drive.questions,
      f"B726: the window comes with an archive on a drive that does not answer, and says so ({_took:.1f} s, {_first}, {page(w)}, {says(w)!r}, "
      f"asked {drive.questions})")
back()
klopt(until(lambda: page(w) == "list" and w.klus is None) and namen_in_lijst(w) and not says(w) and w.titel.text() == "boek.zip" and w.k_alles.isEnabled(),
      f"B726: and the archive is there by itself when the drive answers ({page(w)}, {w.titel.text()!r}, {says(w)!r})")

# It goes off while you look at it.
off()
_took = [seconds(w.lijst.selectAll), seconds(w.lijst.clearSelection)]
klopt(max(_took) < 0.5 and not drive.questions and not silent.silent_for(NAS) and w.doel_tekst.text().endswith("› boek"),
      f"B726: choosing files asks the drive nothing ({_took}, {w.doel_tekst.text()!r}, asked {drive.questions})")
bugos_kiezer.kies_map = lambda *_a, **_k: str(NAS / "folder")
w.lijst.topLevelItem(0).setSelected(True)
_took = seconds(w.gekozen_uitpakken)
klopt(_took < 2 and page(w) == "list" and says(w) == silent_words("folder") and w.klus is None and not drive.questions,
      f"B726: extracting some of it to that drive: it says why not ({_took:.1f} s, {page(w)}, {says(w)!r}, asked {drive.questions})")
w.melding("")
_took = seconds(w.alles_uitpakken)
_first = until(lambda: page(w) == "busy" and w.bezig_naam.text() == WAITS)
_began = time.monotonic()
w.bezig_stop.click()
klopt(_took < 1.5 and _first and until(lambda: page(w) == "list") and time.monotonic() - _began < 4 and says(w) == silent_words("boek.zip")
      and w.klus is None and w.cannot_stop() and w.k_alles.isEnabled() and not drive.questions,
      f"B726: extract all: it says what it waits for, and Stop works ({_took:.1f} s, {_first}, {page(w)}, {says(w)!r}, asked {drive.questions})")
back()
klopt(until(lambda: not w.cannot_stop()) and sorted(p.name for p in NAS.iterdir()) == ["boek.zip", "folder"],
      f"B726: and when the drive is back nothing of it is there ({sorted(p.name for p in NAS.iterdir())})")
w.melding("")
w.alles_uitpakken()
klopt(until(lambda: w.klus is None) and (NAS / "boek" / "a.txt").exists() and says(w).startswith("Klaar"), f"B726: extract it now ({says(w)!r})")

# Another archive, while this one is open: you go on with the one that you have.
off()
w.open_pad(str(NAS / "other.zip"))
_first = page(w), w.k_alles.isVisible(), w._kan_uitpakken()
klopt(_first == ("busy", False, False) and until(lambda: page(w) == "list") and says(w) == silent_words("other.zip") and w.titel.text() == "boek.zip"
      and w._waits is None and not drive.questions,
      f"B726: another archive on it: the one that you have stays ({_first}, {page(w)}, {says(w)!r}, {w.titel.text()!r})")
w.close()

# Stop, and close, while it waits.
back()
off()
w = rk.Uitpakken([str(NAS / "boek.zip")])
w.show()
w.bezig_stop.click()
_first = page(w), says(w), w._waits
back()
klopt(_first == ("empty", "Gestopt.", None) and not until(lambda: page(w) != "empty", 0.3), f"B726: Stop while it waits ({_first}, {page(w)})")
w.open_pad(str(NAS / "boek.zip"))
until(lambda: page(w) == "list" and w.klus is None)
off()
w.alles_uitpakken()
until(lambda: w.bezig_naam.text() == WAITS)
_took = seconds(w.close)
klopt(_took < 2.5 and not w.isVisible() and w.cannot_stop() and not drive.questions,
      f"B726: closing the window does not wait for the drive ({_took:.1f} s, asked {drive.questions})")
back()
until(lambda: not w.cannot_stop())
for _p in NAS.glob("boek*/"):
    shutil.rmtree(_p)

# From Files: a row of archives, and packing.
R = TMP / "row"
R.mkdir()
shutil.copy(A / "los.zip", R / "los.zip")
off()
gestart.clear()
w = rk.Uitpakken(["--uitpakken", str(NAS / "boek.zip"), str(R / "los.zip")])
w.show()
_first = until(lambda: w.bezig_naam.text() == WAITS)
klopt(_first and until(lambda: w.bezig_stop.text() == "Sluiten") and says(w) == silent_words("boek.zip") and (R / "los" / "een.txt").exists()
      and gestart == [("bugos-files", str(R / "los"))] and not drive.questions,
      f"B726: --uitpakken: it says which archive did not go, and does the others ({says(w)!r}, {gestart}, asked {drive.questions})")
w.close()
back()
off()
w = rk.Uitpakken(["--uitpakken", str(NAS / "boek.zip"), str(R / "los.zip")])
w.show()
until(lambda: w.bezig_naam.text() == WAITS)
w.bezig_stop.click()
klopt(until(lambda: not w.isVisible()) and w.wachtrij, f"B726: Stop there stops all of it ({w.wachtrij})")
back()
off()
w = rk.Uitpakken(["--inpakken", str(NAS / "folder")])
w.show()
_first = until(lambda: w.bezig_naam.text() == WAITS)
klopt(_first and until(lambda: w.bezig_stop.text() == "Sluiten") and says(w) == silent_words("folder") and not drive.questions,
      f"B726: --inpakken: it says why not ({_first}, {says(w)!r}, asked {drive.questions})")
back()
klopt(not until(lambda: (NAS / "folder.zip").exists(), 0.5), "B726: and it does not begin by itself long after that")
w.close()
dialogen.clear()
rk.PackDialog.exec = lambda d: nep_exec(d, lambda d_: kies(d_, "zip", "packed"))
off()
w = rk.Uitpakken(["--inpakken-als", str(NAS / "folder")])
w.show()
_first = until(lambda: w.bezig_naam.text() == WAITS) and not dialogen
back()
klopt(_first and until(lambda: not w.isVisible()) and len(dialogen) == 1 and (NAS / "packed.zip").exists() and not drive.questions,
      f"B726: --inpakken-als: the questions come when the drive answers ({_first}, {len(dialogen)}, asked {drive.questions})")

# Choosing another one in the meantime: what waits does not open behind that window, and does so when you chose nothing.
off()
w = rk.Uitpakken([str(NAS / "boek.zip")])
w.show()
_seen = []
bugos_kiezer.kies_bestand = lambda *_a, **_k: (back(), until(lambda: page(w) == "list", 0.4), _seen.append(page(w)), "")[-1]
w.openen()
klopt(_seen == ["busy"] and until(lambda: page(w) == "list" and w.klus is None), f"B726: 'Open archive', and Cancel ({_seen}, {page(w)})")
w.close()

# Dropping it on the window, and a drive that says itself that it is gone.
w = rk.Uitpakken([])
w.show()
off()
_data = QMimeData()
_data.setUrls([QUrl.fromLocalFile(str(NAS / "boek.zip"))])
_took = seconds(w.dropEvent, QDropEvent(QPointF(9, 9), Qt.DropAction.CopyAction, _data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
_first = page(w), w.bezig_kop.text()
back()
klopt(_took < 1.5 and _first == ("busy", "'boek.zip' lezen…") and until(lambda: page(w) == "list" and w.klus is None) and not drive.questions,
      f"B726: an archive that you drop on the window opens, and is not packed ({_took:.1f} s, {_first}, {page(w)}, asked {drive.questions})")


def gone(*_a, **_k):
    drive.error = errno.EHOSTDOWN
    raise up.Fout("kapot", "Input/output error")


_real, up.uitpakken = up.uitpakken, gone
w.alles_uitpakken()
klopt(until(lambda: w.klus is None and page(w) == "list") and says(w) == silent_words("boek.zip"),
      f"B726: a drive that goes away halfway: the archive is not 'damaged' ({says(w)!r})")
up.uitpakken = _real
w.open_pad(str(NAS / "boek.zip"))
klopt(page(w) == "list" and says(w) == silent_words("boek.zip") and w._waits is None, f"B726: and it says so at once ({says(w)!r})")
drive.error = 0
w.close()
drive.stop()
silent.SLEEPS = _sleeps

shutil.rmtree(TMP, ignore_errors=True)
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
