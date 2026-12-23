"""De logica van BugOS Uitpakken (bugos-uitpakken), zonder venster: zo is het te testen.

- bekijken wat er in een zip, 7z, rar, tar(.gz/.bz2/.xz/.zst), iso of los .gz-bestand zit;
- veilig uitpakken: nooit iets buiten de map die je koos (geen '../', geen '/etc/...', geen link naar buiten);
- inpakken als zip (zoals 'Comprimeren tot ZIP-bestand' in Windows);
- packing as 7z, tar.gz or tar.xz too, and a zip with a password (AES-256), so Ark is never needed.

Lezen gaat met libarchive (in de basis van Fedora: Ark, rpm-ostree en flatpak gebruiken het ook), via ctypes. Is die
er niet, dan kan Python zelf nog zip en tar (BUGOS_GEEN_LIBARCHIVE=1 zet dat aan voor de tests).
Writing a 7z or a zip with a password also goes through libarchive; zip, tar.gz and tar.xz Python can do on its own.
A 7z with a password libarchive cannot read: 7-Zip itself (7z) does that.
"""
from __future__ import annotations

import bz2
import contextlib
import ctypes
import ctypes.util
import errno
import gzip
import io
import lzma
import os
import re
import select
import shutil
import stat
import subprocess
import tarfile
import tempfile
import time
import zipfile
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath

from bugos_base import fit_name, readable_names, split_ending, t, visible_name

# Wat als archief telt (op de naam). Dubbele eerst: 'x.tar.gz' is een tar, geen los gz-bestand.
DUBBEL = (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst", ".tar.lz4", ".tar.lzma", ".tar.z")
ENKEL = (".zip", ".7z", ".rar", ".tar", ".tgz", ".tbz", ".tbz2", ".txz", ".tzst", ".iso", ".cab", ".cpio", ".jar",
         ".xar", ".lha", ".lzh", ".ar", ".deb", ".rpm", ".gz", ".bz2", ".xz", ".zst", ".lz4", ".lzma", ".z")
LOS = (".gz", ".bz2", ".xz", ".zst", ".lz4", ".lzma", ".z")      # één ingepakt bestand, zonder mappen erin
BLOK = 256 * 1024


class Fout(Exception):
    """soort: 'wachtwoord' (nodig of fout), 'kapot', 'weg' (it is not there), 'ruimte', 'onbekend' (geen archief), 'stop' (je stopte),
    'schrijven' (de map kan niet beschreven worden), 'slot' (BugOS cannot open it, not even with the right password),
    'lezen' (packing: the file in detail cannot be read to its end), 'groot' (packing: more than FAT can have in one file)."""

    def __init__(self, soort: str, detail: str = ""):
        super().__init__(f"{soort}: {detail}")
        self.soort = soort
        self.detail = detail

    def uitleg(self, naam: str = "") -> str:
        naam = f"'{naam}'" if naam else t("Het archief", "The archive")
        return {
            "wachtwoord": t(f"{naam} is beveiligd met een wachtwoord.", f"{naam} is protected with a password."),
            "slot": t("{name} heeft een wachtwoord. Dit soort archief kan BugOS met een wachtwoord niet openen.",
                      "{name} has a password. BugOS can't open this type of archive with a password.").format(name=naam),
            "kapot": t(f"{naam} is kapot of niet helemaal gedownload. Download het nog eens.",
                       f"{naam} is damaged or not fully downloaded. Download it again."),
            "weg": t("{name} is er niet (meer).", "{name} is not there (any more).").format(name=naam),
            "ruimte": t("Er is niet genoeg ruimte op de schijf. Maak ruimte vrij, of kies een andere plek.",
                        "There is not enough space on the disk. Free up some space, or choose another place."),
            "onbekend": t(f"{naam} is geen archief dat BugOS kan openen.", f"{naam} is not an archive BugOS can open."),
            "stop": t("Gestopt.", "Stopped."),
            "schrijven": t("In die map kan niets gezet worden. Kies een andere map.",
                           "Nothing can be put in that folder. Choose another folder."),
            "lezen": t("'{name}' is niet te lezen.", "'{name}' could not be read.").format(name=visible_name(self.detail)),
            "groot": t("{name} is groter dan 4 GB, en dat past niet op deze schijf.",
                       "{name} is larger than 4 GB, which this drive cannot store.").format(name=naam),
        }.get(self.soort, t("Dat lukte niet.", "That did not work."))


@dataclass
class Item:
    naam: str                 # pad in het archief, met '/', zonder '/' aan het eind
    map: bool = False
    grootte: int = 0
    tijd: float | None = None
    versleuteld: bool = False
    no_key: bool = False      # versleuteld, and BugOS cannot open it, also not with the right password (a RAR)
    link: str = ""            # een symbolische link: waar hij naar wijst
    harde_link: str = ""      # tar: hetzelfde bestand als dit eerdere item
    uitvoerbaar: bool = False


@dataclass
class Resultaat:
    bestanden: int = 0
    mappen: int = 0
    overgeslagen: list[str] | None = None   # onveilig of niet te maken (apparaten, links naar buiten)
    bestond: list[str] | None = None        # stond er al, niet vervangen
    reasons: dict[str, str] = field(default_factory=dict)   # name in overgeslagen -> why, when it is not about safety

    def skip(self, name: str, reason: str = "") -> None:
        """Leave this one out, with the reason in words for the user ('' = not safe, or not a normal file)."""
        self.overgeslagen.append(name)
        if reason:
            self.reasons[name] = reason


def skipped_text(res: Resultaat) -> str:
    """What was left out and why, in one sentence for the user ('' = nothing)."""
    names = res.overgeslagen or []
    if not names:
        return ""
    unsafe = t("niet veilig of geen gewoon bestand", "not safe or not a normal file")
    why = [res.reasons.get(n, unsafe) for n in names]
    names = [visible_name(n) for n in names]
    if len(names) == 1:
        return t("'{name}' is overgeslagen: {why}.", "'{name}' was skipped: {why}.").format(name=names[0], why=why[0])
    if len(set(why)) == 1:
        return t("{n} overgeslagen: {why}.", "{n} skipped: {why}.").format(n=len(names), why=why[0])
    parts = [f"'{n}' ({w})" for n, w in list(zip(names, why))[:3]]
    if len(names) > 3:
        parts.append(t("en nog {n}", "and {n} more").format(n=len(names) - 3))
    return t("{n} overgeslagen: {list}.", "{n} skipped: {list}.").format(n=len(names), list=", ".join(parts))


# ===================================================================================================== namen

def is_archief(pad: str | os.PathLike) -> bool:
    naam = os.fspath(pad).lower()
    return naam.endswith(DUBBEL) or naam.endswith(ENKEL)


def stam(pad: str | os.PathLike) -> str:
    """'Foto's.tar.gz' -> 'Foto's', 'boek.zip' -> 'boek'. Een naam zonder extensie blijft zoals hij is."""
    naam = Path(pad).name
    laag = naam.lower()
    for e in DUBBEL + ENKEL:
        if laag.endswith(e) and len(naam) > len(e):
            return naam[:-len(e)]
    return naam


NAME_MAX = 255      # bytes


def _fit(name: str) -> str:
    """A name that is too long for a Linux drive (Windows counts 255 letters, and a Russian letter is 2 bytes): cut, with
    its extension, and with a number that keeps it apart from another long name that starts the same."""
    if len(name) * 4 <= NAME_MAX or len(raw := os.fsencode(name)) <= NAME_MAX:      # (a letter is at most 4 bytes)
        return name
    ext = PurePosixPath(name).suffix
    end = os.fsencode(f"~{zlib.crc32(raw):08x}{ext if len(ext) <= 10 else ''}")
    return raw[:NAME_MAX - len(end)].decode("utf-8", "ignore").rstrip() + os.fsdecode(end)


def _parts(naam: str) -> list[str]:
    """The folders and the name in it, as they are extracted: './photos//a.jpg' and 'photos\\a.jpg' are the same."""
    return [_fit(d) for d in naam.replace("\\", "/").split("/") if d not in ("", ".")]


def veilige_naam(naam: str) -> PurePosixPath | None:
    """Een naam uit een archief als veilig, relatief pad, of None als hij buiten de map zou komen.

    Windows-programma's zetten soms '\\' in een zip: dat wordt '/'. '/etc/passwd' en 'C:/x' worden None, net als
    alles met '..' erin (zoals Windows 'Alles uitpakken' ook doet). Names with control characters are None too. A name
    that is too long becomes shorter (_fit)."""
    if naam.startswith(("/", "\\")) or re.match("[A-Za-z]:", naam):
        return None
    delen = _parts(naam)
    if not delen or ".." in delen:
        return None
    # No control characters (a new line, NUL, escape): they could add lines to a starter made from this name.
    if any(ord(c) < 0x20 or c == "\x7f" for c in naam):
        return None
    return PurePosixPath(*delen)


def _is_top(it: Item) -> bool:
    """The entry './' of 'tar czf backup.tar.gz .': the folder itself, so there is nothing to extract."""
    return it.map and not _parts(it.naam)


def unsafe(items: Iterable[Item]) -> list[str]:
    """The names that would get outside the folder (or hold control characters), and that are never extracted."""
    return [it.naam for it in items if veilige_naam(it.naam) is None and not _is_top(it)]


def gemeenschappelijke_map(items: Iterable[Item]) -> str:
    """De ene map waar alles in zit ('boek' als alles 'boek/...' is), of '' als het er meer zijn of er losse
    bestanden bovenin staan."""
    boven = set()
    los = False
    for it in items:
        p = veilige_naam(it.naam)
        if p is None:
            continue
        boven.add(p.parts[0])
        if len(p.parts) == 1 and not it.map:
            los = True
    return next(iter(boven)) if len(boven) == 1 and not los else ""


def vrije_naam(pad: Path) -> Path:
    """'boek' -> 'boek (2)' als 'boek' er al is; 'a.zip' -> 'a (2).zip'."""
    if not pad.exists() and not pad.is_symlink():
        return pad
    stamnaam, ext = (pad.name, "") if pad.is_dir() else split_ending(pad.name)
    i = 2
    while True:
        nieuw = pad.with_name(fit_name(stamnaam, ext, f" ({i})"))
        if not nieuw.exists() and not nieuw.is_symlink():
            return nieuw
        i += 1


def target_name(archief: Path, items: list[Item]) -> tuple[str, int]:
    """The name of the new folder for 'Extract all', and how many folders come off the top (see uitpak_doel)."""
    boven = gemeenschappelijke_map(items)
    return (boven, 1) if boven else (stam(archief), 0)


def uitpak_doel(archief: Path, items: list[Item], map_: Path | None = None) -> tuple[Path, int]:
    """Waar 'Alles uitpakken' de bestanden zet, en hoeveel mappen van boven eraf gaan.

    Zoals Windows: een nieuwe map met de naam van het archief, naast het archief. Maar zit alles al in één map met
    die naam (of een andere), dan niet 'boek/boek/...': dan wordt die ene map de nieuwe map."""
    naam, strip = target_name(archief, items)
    return vrije_naam((map_ if map_ is not None else archief.parent) / naam), strip


def make_target(archief: Path, items: list[Item], map_: Path | None = None) -> tuple[Path, int]:
    """uitpak_doel(), with that folder made: always a new one, also when another window just took the same name. A drive
    that does not allow a ? or : in its name gets a _ there."""
    schoon = False
    for _ in range(100):
        doel, strip = uitpak_doel(archief, items, map_)
        if schoon:
            doel = vrije_naam(doel.with_name(re.sub(r'[:*?"<>|\\]', "_", doel.name)))
        try:
            doel.mkdir()
            return doel, strip
        except FileExistsError:
            continue
        except OSError as e:
            if schoon or e.errno not in NAME_ERRORS:
                raise _write_error(e) from None
            schoon = True
    raise Fout("schrijven", str(doel))


def totale_grootte(items: Iterable[Item]) -> int:
    return sum(it.grootte for it in items if not it.map)


def aantal_bestanden(items: Iterable[Item]) -> int:
    return sum(1 for it in items if not it.map)


def grootte_tekst(n: int) -> str:
    if n < 1024:
        return t("1 byte", "1 byte") if n == 1 else t("{n} bytes", "{n} bytes").format(n=n)
    for eenheid in ("KB", "MB", "GB", "TB"):
        n /= 1024
        if n < 1024 or eenheid == "TB":
            tekst = f"{n:.1f}" if n < 100 else f"{n:.0f}"
            return (tekst.replace(".", ",") if t("nl", "en") == "nl" else tekst) + f" {eenheid}"
    return ""


def met_mappen(items: list[Item]) -> list[Item]:
    """Een zip hoeft zijn mappen niet apart te noemen ('a/b/c.txt' zonder 'a/' en 'a/b/'): die komen erbij, zodat
    je ze in de lijst kunt openklappen."""
    namen = {it.naam for it in items}
    erbij = []
    for it in items:
        p = veilige_naam(it.naam)
        if p is None:
            continue
        for i in range(1, len(p.parts)):
            m = "/".join(p.parts[:i])
            if m not in namen:
                namen.add(m)
                erbij.append(Item(m, map=True))
    return erbij + items


# ===================================================================================================== libarchive

ARCHIVE_EOF, ARCHIVE_OK, ARCHIVE_RETRY, ARCHIVE_WARN, ARCHIVE_FAILED, ARCHIVE_FATAL = 1, 0, -10, -20, -25, -30
AE_IFMT, AE_IFREG, AE_IFLNK, AE_IFDIR = 0o170000, 0o100000, 0o120000, 0o040000
ARCHIVE_FORMAT_BASE_MASK, ARCHIVE_FORMAT_ZIP = 0xFF0000, 0x50000

_LIB: ctypes.CDLL | None | bool = False


def libarchive() -> ctypes.CDLL | None:
    """libarchive (zip, 7z, rar, tar, iso...), of None als die er niet is."""
    global _LIB
    if _LIB is not False:
        return _LIB
    if os.environ.get("BUGOS_GEEN_LIBARCHIVE"):
        _LIB = None
        return None
    naam = "libarchive.so.13"
    try:
        lib = ctypes.CDLL(naam)
    except OSError:
        gevonden = ctypes.util.find_library("archive")
        try:
            lib = ctypes.CDLL(gevonden) if gevonden else None
        except OSError:
            lib = None
    if lib is not None:
        p, i, i64, s, u = ctypes.c_void_p, ctypes.c_int, ctypes.c_int64, ctypes.c_char_p, ctypes.c_uint
        for naam_, res, args in (
                ("archive_read_new", p, []), ("archive_read_free", i, [p]),
                ("archive_read_support_filter_all", i, [p]), ("archive_read_support_format_all", i, [p]),
                ("archive_read_support_format_raw", i, [p]), ("archive_read_support_format_tar", i, [p]),
                ("archive_read_add_passphrase", i, [p, s]),
                ("archive_read_open_filename", i, [p, s, ctypes.c_size_t]),
                ("archive_read_next_header", i, [p, ctypes.POINTER(p)]),
                ("archive_read_data", ctypes.c_ssize_t, [p, p, ctypes.c_size_t]),
                ("archive_read_data_skip", i, [p]), ("archive_error_string", s, [p]),
                ("archive_format_name", s, [p]), ("archive_format", i, [p]),
                ("archive_entry_pathname_utf8", s, [p]), ("archive_entry_pathname", s, [p]),
                ("archive_entry_size", i64, [p]), ("archive_entry_size_is_set", i, [p]),
                ("archive_entry_filetype", u, [p]), ("archive_entry_perm", u, [p]),
                ("archive_entry_mtime", ctypes.c_long, [p]), ("archive_entry_mtime_is_set", i, [p]),
                ("archive_entry_symlink_utf8", s, [p]), ("archive_entry_symlink", s, [p]),
                ("archive_entry_hardlink_utf8", s, [p]), ("archive_entry_hardlink", s, [p]),
                ("archive_entry_is_encrypted", i, [p])):
            try:
                f = getattr(lib, naam_)
            except AttributeError:
                if naam_ in ("archive_entry_is_encrypted", "archive_entry_pathname_utf8", "archive_entry_symlink_utf8",
                             "archive_entry_hardlink_utf8"):
                    continue
                lib = None
                break
            f.restype = res
            f.argtypes = args
    _LIB = lib
    return lib


def _letters(raw: bytes, dos: bool) -> str:
    """A name in an archive that does not say how it is written. Not UTF-8 means from before that: a zip or rar of an
    older Windows has the DOS code page (dos), a tar of an old Linux has Latin. Never a replacement mark for a letter:
    'Zo\\x89' and 'Zo\\x8b' are two files (B079)."""
    for encoding in ("utf-8", "cp850" if dos else "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


def _tekst(lib, utf8: str, gewoon: str, entry, dos: bool) -> str:
    f = getattr(lib, utf8, None)
    waarde = f(entry) if f is not None else None
    if waarde is None:
        waarde = getattr(lib, gewoon)(entry)
    return _letters(waarde, dos) if waarde else ""


class _Lezer:
    """Eén keer door een archief lopen met libarchive."""

    def __init__(self, pad: Path, wachtwoord: str | None):
        self.lib = libarchive()
        self.pad = pad
        self.wachtwoord = wachtwoord
        self.entry = ctypes.c_void_p()
        self.raw = False
        self.maybe_tar = True      # until the first item
        self._open()

    def _open(self) -> None:
        pad, wachtwoord = self.pad, self.wachtwoord
        self.a = self.lib.archive_read_new()
        self.lib.archive_read_support_filter_all(self.a)
        if _is_los(pad):
            # Een los 'rapport.pdf.gz': alleen tar (een 'x.gz' kan een tar zijn) of het ene bestand zelf. Met alle
            # soorten aan zou libarchive gewone tekst ('hallo') voor een mtree-lijst kunnen aanzien.
            if self.maybe_tar:
                self.lib.archive_read_support_format_tar(self.a)
            self.lib.archive_read_support_format_raw(self.a)
        else:
            self.lib.archive_read_support_format_all(self.a)
        if wachtwoord:
            self.lib.archive_read_add_passphrase(self.a, wachtwoord.encode())
        if self.lib.archive_read_open_filename(self.a, os.fsencode(pad), 65536) != ARCHIVE_OK:
            fout = self.fout()
            self.sluit()
            if not os.path.exists(pad):
                raise Fout("weg")
            raise Fout("onbekend", fout)

    def fout(self) -> str:
        f = self.lib.archive_error_string(self.a)
        return f.decode("utf-8", "replace") if f else ""

    def volgende(self) -> Item | None:
        r = self.lib.archive_read_next_header(self.a, ctypes.byref(self.entry))
        first, self.maybe_tar = self.maybe_tar, False
        if r == ARCHIVE_EOF and first and _is_los(self.pad):
            # A file that begins with zeros, such as an image of a drive (B237): a tar would end there.
            self.sluit()
            self._open()
            r = self.lib.archive_read_next_header(self.a, ctypes.byref(self.entry))
        if r == ARCHIVE_EOF:
            return None
        if r < ARCHIVE_WARN:
            fout = self.fout()
            if "passphrase" in fout.lower() or "encrypt" in fout.lower():
                raise Fout("wachtwoord" if self._opens_with_password() else "slot", fout)
            raise Fout("kapot" if r != ARCHIVE_FATAL or self.lib.archive_format(self.a) else "onbekend", fout)
        e = self.entry
        lib = self.lib
        fmt = (lib.archive_format_name(self.a) or b"").decode("ascii", "replace").lower()
        dos = fmt.startswith(("zip", "rar"))
        naam = _tekst(lib, "archive_entry_pathname_utf8", "archive_entry_pathname", e, dos)
        soort = lib.archive_entry_filetype(e) & AE_IFMT
        if fmt == "raw":
            self.raw = True
            naam = stam(self.pad)          # 'rapport.pdf.gz' -> 'rapport.pdf'
            soort = AE_IFREG
        versleuteld = bool(lib.archive_entry_is_encrypted(e)) if hasattr(lib, "archive_entry_is_encrypted") else False
        harde = _tekst(lib, "archive_entry_hardlink_utf8", "archive_entry_hardlink", e, dos) if soort != AE_IFDIR else ""
        return Item(naam=naam.rstrip("/"), map=soort == AE_IFDIR,
                    grootte=max(0, lib.archive_entry_size(e)) if lib.archive_entry_size_is_set(e) else 0,
                    tijd=float(lib.archive_entry_mtime(e)) if lib.archive_entry_mtime_is_set(e) else None,
                    versleuteld=versleuteld, no_key=versleuteld and not self._opens_with_password(),
                    link=_tekst(lib, "archive_entry_symlink_utf8", "archive_entry_symlink", e, dos) if soort == AE_IFLNK
                    else "",
                    harde_link=harde, uitvoerbaar=bool(lib.archive_entry_perm(e) & 0o111) and soort == AE_IFREG)

    def _opens_with_password(self) -> bool:
        """Of all the kinds that can have a password, libarchive opens only a zip."""
        return self.lib.archive_format(self.a) & ARCHIVE_FORMAT_BASE_MASK == ARCHIVE_FORMAT_ZIP

    def soort_ok(self) -> bool:
        return (self.lib.archive_entry_filetype(self.entry) & AE_IFMT) in (AE_IFREG, AE_IFDIR, AE_IFLNK) or self.raw

    def lees_blokken(self, item: Item):
        if item.no_key:      # of some RAR files libarchive gives the encrypted bytes, without an error
            raise Fout("slot", item.naam)
        buf = ctypes.create_string_buffer(BLOK)
        while True:
            n = self.lib.archive_read_data(self.a, buf, BLOK)
            if n == 0:
                return
            if n < 0:
                fout = self.fout()
                if item.versleuteld or "passphrase" in fout.lower() or "decrypt" in fout.lower():
                    raise Fout("wachtwoord", fout)
                raise Fout("kapot", fout)
            yield buf.raw[:n]

    def sla_over(self) -> None:
        self.lib.archive_read_data_skip(self.a)

    def sluit(self) -> None:
        if self.a:
            self.lib.archive_read_free(self.a)
            self.a = None


# ===================================================================================================== 7-Zip

SEVEN_MAGIC = b"7z\xbc\xaf\x27\x1c"


def seven_zip() -> str | None:
    """7-Zip's own program. It is only needed for a 7z with a password: libarchive cannot open that."""
    return shutil.which("7z")


def _is_seven(pad: Path) -> bool:
    try:
        with open(pad, "rb") as f:
            return f.read(len(SEVEN_MAGIC)) == SEVEN_MAGIC
    except OSError:
        return False


def _locked_seven(pad: Path) -> bool:
    """A 7z with a password on its files, or on their names too."""
    if not _is_seven(pad):
        return False
    lezer = _Lezer(pad, None)
    try:
        while (it := lezer.volgende()) is not None:
            if it.versleuteld:
                return True
    except Fout as e:
        return e.soort in ("wachtwoord", "slot")
    finally:
        lezer.sluit()
    return False


class _SevenLezer:
    """A 7z with a password, read by 7-Zip. It gives a list with the size and checksum of every file, and then writes
    all files after each other to a pipe. Here they are cut apart again, so uitpakken() still decides on the names and
    the places. The password goes in through a pipe too: on the command line every program could read it."""

    ENV = {"LC_ALL": "C.UTF-8"}

    def __init__(self, pad: Path, wachtwoord: str | None):
        self.pad = os.path.abspath(pad)
        self.wachtwoord = f"{wachtwoord or ''}\n".encode()
        self.raw = False
        self.proc: subprocess.Popen | None = None
        self.voorbij = 0          # bytes still to be read from the pipe, of files that were passed over
        self.i = self.begonnen = -1      # this one; and the last one that lees_blokken began with: the rest of it is in voorbij
        try:
            r = subprocess.run(self._cmd("l", "-slt", "-ba"), input=self.wachtwoord, capture_output=True, check=False,
                               env={**os.environ, **self.ENV}, start_new_session=True)
        except OSError as e:
            raise Fout("onbekend", str(e)) from None
        lijst_ = r.stdout.decode("utf-8", "replace")
        if r.returncode not in (0, 1) or "Path = " not in lijst_:      # 1 is a warning
            raise Fout("wachtwoord" if not wachtwoord or b"Wrong password" in r.stderr else "kapot",
                       r.stderr.decode("utf-8", "replace").strip())
        # It asked for the password before the first name, and gave the names: then the password is right.
        self.goed = "Enter password" in lijst_.partition("Path = ")[0]
        self.lijst: list[tuple[Item, int, bool]] = []      # with the checksum, and whether it is a normal file or a folder
        velden: list[dict[str, str]] = []
        for regel in lijst_.split("\n"):
            sleutel, is_, waarde = regel.partition(" = ")
            if is_ and sleutel == "Path":
                velden.append({})
            if is_ and velden:
                velden[-1].setdefault(sleutel, waarde.rstrip("\r"))
        for v in velden:
            rechten = v.get("Attributes", "").split()
            unix = next((r_ for r_ in rechten if re.fullmatch(r"[a-z-][rwxsStT-]{9}", r_)), "")
            is_map = unix.startswith("d") if unix else "D" in "".join(rechten[:1])
            try:
                tijd = time.mktime(time.strptime(v.get("Modified", "")[:19], "%Y-%m-%d %H:%M:%S"))
            except (ValueError, OverflowError):
                tijd = None
            grootte, crc = v.get("Size", ""), v.get("CRC", "")
            self.lijst.append((
                Item(naam=v["Path"].rstrip("/"), map=is_map, grootte=int(grootte) if grootte.isdecimal() else 0, tijd=tijd,
                     versleuteld=v.get("Encrypted") == "+", uitvoerbaar="x" in unix[1:] and not is_map),
                int(crc, 16) if re.fullmatch(r"[0-9A-F]{8}", crc) else -1, unix[:1] in ("", "-", "d")))

    def _cmd(self, *wat: str) -> list[str]:
        # -spd: a '*' in the file name is a letter. -scc: the list and the password are UTF-8.
        return [seven_zip() or "7z", *wat, "-bd", "-spd", "-sccUTF-8", "--", self.pad]

    def volgende(self) -> Item | None:
        self.i += 1
        return self.lijst[self.i][0] if self.i < len(self.lijst) else None

    def soort_ok(self) -> bool:
        return self.lijst[self.i][2]

    def _fout(self, item: Item) -> Fout:
        return Fout("wachtwoord" if item.versleuteld and not self.goed else "kapot", f"7z: {item.naam}")

    def _uit_pijp(self, item: Item, n: int) -> bytes:
        """The next bytes, at most n. b'' = nothing yet: then Stop can do its work first."""
        wacht = select.poll()
        wacht.register(self.proc.stdout, select.POLLIN)
        if not wacht.poll(200):
            return b""
        blok = os.read(self.proc.stdout.fileno(), min(BLOK, n))
        if not blok:
            raise self._fout(item)      # the pipe is closed before everything came out
        return blok

    def lees_blokken(self, item: Item):
        if self.proc is None:
            self.proc = subprocess.Popen(self._cmd("x", "-so"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
                                         stderr=subprocess.DEVNULL, env={**os.environ, **self.ENV}, start_new_session=True)
            try:
                self.proc.stdin.write(self.wachtwoord)
                self.proc.stdin.close()
            except OSError:
                pass       # it stopped already: then nothing comes out of the pipe either
        while self.voorbij:
            self.voorbij -= len(self._uit_pijp(item, self.voorbij))
            yield b""
        self.begonnen, self.voorbij, crc = self.i, item.grootte, 0
        while self.voorbij:
            blok = self._uit_pijp(item, self.voorbij)
            self.voorbij -= len(blok)
            crc = zlib.crc32(blok, crc)
            yield blok
        if item.grootte and crc != self.lijst[self.i][1]:
            raise self._fout(item)
        self.goed = self.goed or (item.versleuteld and item.grootte > 0)

    def sla_over(self) -> None:
        if self.begonnen != self.i:
            self.voorbij += self.lijst[self.i][0].grootte

    def sluit(self) -> None:
        if self.proc is not None:
            self.proc.kill()
            self.proc.stdout.close()
            self.proc.wait()
            self.proc = None


# ===================================================================================================== Python (reserve)

class _PyLezer:
    """Zonder libarchive: zip en tar met Python zelf (geen 7z en rar)."""

    def __init__(self, pad: Path, wachtwoord: str | None):
        self.pad = pad
        self.wachtwoord = wachtwoord
        self.zip = self.tar = None
        try:
            if zipfile.is_zipfile(pad):
                self.zip = zipfile.ZipFile(pad)
                self.lijst = self.zip.infolist()
            elif tarfile.is_tarfile(pad):
                self.tar = tarfile.open(pad, encoding="utf-8")
                self.lijst = self.tar.getmembers()
            else:
                with open(pad, "rb") as f:
                    begin = f.read(4)
                # Begint als een zip, maar het eind (de inhoudsopgave) ontbreekt: half gedownload.
                raise Fout("kapot" if begin == b"PK\x03\x04" else "onbekend", "")
        except FileNotFoundError:
            raise Fout("weg") from None
        except (OSError, zipfile.BadZipFile, tarfile.TarError, EOFError) as e:
            raise Fout("kapot", str(e)) from None
        self.i = -1
        self.huidig = None
        self.raw = False

    def volgende(self) -> Item | None:
        self.i += 1
        if self.i >= len(self.lijst):
            return None
        x = self.huidig = self.lijst[self.i]
        if self.zip is not None:
            modus = (x.external_attr >> 16) & 0o177777
            link = stat.S_ISLNK(modus)
            naam = x.filename if x.flag_bits & 0x800 else _letters(x.filename.encode("cp437"), True)
            return Item(naam=naam.rstrip("/"), map=x.is_dir(), grootte=x.file_size,
                        tijd=time.mktime(x.date_time + (0, 0, -1)) if x.date_time[0] >= 1980 else None,
                        versleuteld=bool(x.flag_bits & 1), link=_letters(self.zip.read(x), True) if link else "",
                        uitvoerbaar=bool(modus & 0o111) and not link)
        naam, naar = (_letters(n.encode("utf-8", "surrogateescape"), False) for n in (x.name, x.linkname))
        return Item(naam=naam.rstrip("/"), map=x.isdir(), grootte=x.size if x.isreg() else 0, tijd=float(x.mtime),
                    link=naar if x.issym() else "", harde_link=naar if x.islnk() else "",
                    uitvoerbaar=bool(x.mode & 0o111) and x.isreg())

    def soort_ok(self) -> bool:
        x = self.huidig
        if self.zip is not None:
            return True
        return x.isreg() or x.isdir() or x.issym() or x.islnk()

    def lees_blokken(self, item: Item):
        x = self.huidig
        try:
            if self.zip is not None:
                pw = self.wachtwoord.encode() if self.wachtwoord else None
                f = self.zip.open(x, pwd=pw)
            else:
                f = self.tar.extractfile(x)
                if f is None:
                    return
            with f:
                while True:
                    blok = f.read(BLOK)
                    if not blok:
                        return
                    yield blok
        except RuntimeError as e:   # zipfile: 'password required' / 'Bad password'
            raise Fout("wachtwoord", str(e)) from None
        except (OSError, zipfile.BadZipFile, tarfile.TarError, EOFError, zlib.error) as e:
            raise Fout("kapot", str(e)) from None

    def sla_over(self) -> None:
        pass

    def sluit(self) -> None:
        for f in (self.zip, self.tar):
            if f is not None:
                f.close()


def _is_los(pad) -> bool:
    naam = str(pad).lower()
    return naam.endswith(LOS) and not naam.endswith(DUBBEL)


class _PyLos:
    """Zonder libarchive: één los .gz/.bz2/.xz-bestand."""

    OPENERS = {".gz": gzip.open, ".z": gzip.open, ".bz2": bz2.open, ".xz": lzma.open, ".lzma": lzma.open}

    def __init__(self, pad: Path):
        self.pad = pad
        self.open = self.OPENERS[next(e for e in self.OPENERS if str(pad).lower().endswith(e))]
        try:
            with self.open(pad) as f:
                f.read(1)
        except FileNotFoundError:
            raise Fout("weg") from None
        except (OSError, EOFError, lzma.LZMAError, zlib.error) as e:
            raise Fout("onbekend", str(e)) from None
        self.klaar = False
        self.raw = True

    def volgende(self) -> Item | None:
        if self.klaar:
            return None
        self.klaar = True
        return Item(naam=stam(self.pad), map=False, grootte=0, tijd=os.path.getmtime(self.pad))

    def soort_ok(self) -> bool:
        return True

    def lees_blokken(self, item: Item):
        try:
            with self.open(self.pad) as f:
                while True:
                    blok = f.read(BLOK)
                    if not blok:
                        return
                    yield blok
        except (OSError, EOFError, lzma.LZMAError, zlib.error) as e:
            raise Fout("kapot", str(e)) from None

    def sla_over(self) -> None:
        pass

    def sluit(self) -> None:
        pass


def _holds_tar(pad: Path) -> bool:
    """Is there a tar with something in it? (Zeros at the start are an empty one: B237.)"""
    try:
        with tarfile.open(pad) as tar:
            return tar.next() is not None
    except (OSError, EOFError, tarfile.TarError, lzma.LZMAError, zlib.error):
        return False


def _open(pad: Path, wachtwoord: str | None):
    if libarchive() is not None:
        return _SevenLezer(pad, wachtwoord) if seven_zip() and _locked_seven(pad) else _Lezer(pad, wachtwoord)
    if _is_los(pad) and any(str(pad).lower().endswith(e) for e in _PyLos.OPENERS) and os.path.isfile(pad) \
            and not _holds_tar(pad):
        return _PyLos(pad)
    return _PyLezer(pad, wachtwoord)


# ===================================================================================================== bekijken

def lijst(pad: str | os.PathLike, wachtwoord: str | None = None, stop: Callable[[], bool] | None = None) -> list[Item]:
    """Wat er in het archief zit (zonder uit te pakken). stop(): True = give up (Fout 'stop')."""
    lezer = _open(Path(pad), wachtwoord)
    uit = []
    try:
        while True:
            if stop is not None and stop():
                raise Fout("stop")
            it = lezer.volgende()
            if it is None:
                break
            uit.append(it)
            lezer.sla_over()
    finally:
        lezer.sluit()
    if not uit:
        raise Fout("onbekend", "leeg")
    return uit


def heeft_wachtwoord(items: Iterable[Item]) -> bool:
    return any(it.versleuteld for it in items)


# ===================================================================================================== uitpakken

def _binnen(doel: Path, pad: Path) -> bool:
    try:
        return os.path.commonpath([os.path.realpath(doel), os.path.realpath(pad)]) == os.path.realpath(doel)
    except ValueError:
        return False


def _link_binnen(doel: Path, map_: Path, naar: str) -> bool:
    """Whether a symlink in map_ to naar stays inside doel, whatever links the archive makes later: relative, '..'
    only at the start (never after a name, which a later link could turn into something else), and no more of them
    than map_ (its real folder) lies deep inside doel. A name further on that becomes a link later is itself checked
    the same way, so the link can never lead outside."""
    if not naar or naar.startswith("/") or "\0" in naar or not _binnen(doel, map_):
        return False
    delen = [d for d in naar.split("/") if d not in ("", ".")]
    omhoog = 0
    while omhoog < len(delen) and delen[omhoog] == "..":
        omhoog += 1
    if ".." in delen[omhoog:]:
        return False
    echt_doel, echte_map = os.path.realpath(doel), os.path.realpath(map_)
    diepte = 0 if echte_map == echt_doel else len(PurePosixPath(os.path.relpath(echte_map, echt_doel)).parts)
    return omhoog <= diepte


def _is_folder(path: Path) -> bool:
    """A folder itself, not a link to one."""
    return path.is_dir() and not path.is_symlink()


def botsingen(items: list[Item], doel: Path, strip: int = 0, kies: set[str] | None = None) -> list[str]:
    """Welke bestanden er in de map al staan (en dus vervangen zouden worden). Not a folder with that name: it always
    stays (see uitpakken)."""
    uit = []
    for it in items:
        if it.map or not _gekozen(it.naam, kies):
            continue
        p = veilige_naam(it.naam)
        if p is None or len(p.parts) <= strip:
            continue
        there = doel / PurePosixPath(*p.parts[strip:])
        if os.path.lexists(there) and not _is_folder(there):
            uit.append(str(p))
    return uit


# A Windows installer often needs the files next to it: MobaXterm's .msi needs MobaXterm_installer.dat (its files, an
# "external cabinet"), a setup.exe its data folder. Opened alone from the archive, it stopped with "Setup Wizard ended
# prematurely because of an error" (2026-12).
INSTALLATIEPROGRAMMAS = (".msi", ".exe")


def mee_openen(naam: str, items) -> list[str]:
    """What to extract to open 'naam' from the archive: usually that file alone. A Windows installer (.msi, .exe):
    every file in the folder it is in, subfolders too, so it finds what it needs."""
    if PurePosixPath(naam).suffix.lower() not in INSTALLATIEPROGRAMMAS:
        return [naam]
    ouder = PurePosixPath(naam).parent
    voor = "" if str(ouder) == "." else f"{ouder}/"
    namen = [str(p) for it in items if not it.map and (p := veilige_naam(it.naam)) is not None and str(p).startswith(voor)]
    return namen if naam in namen else [naam]


def _gekozen(naam: str, kies: set[str] | None) -> bool:
    """Is this one of kies, or in a folder of kies? Those are names as veilige_naam makes them (and as the list shows
    them): an archive may write './photos/a.jpg' or 'photos\\a.jpg' (B102)."""
    if kies is None:
        return True
    delen = _parts(naam)
    return any("/".join(delen[:i]) in kies for i in range(len(delen), 0, -1))


NAME_ERRORS = (errno.EINVAL, errno.EILSEQ)      # how a drive refuses a name (exFAT and FAT: with a ? or : in it)
LINK_ERRORS = (errno.EPERM, errno.EACCES, errno.ENOTSUP, errno.ENOSYS)      # and a link (exFAT, FAT and some shares have none)


def _refused(e: OSError, link: bool = False) -> str:
    """Why this one file cannot be put there, in words for the user. '' = nothing can be written any more (a full disk)."""
    if link and e.errno in LINK_ERRORS:
        return t("een snelkoppeling, en die kan deze schijf niet bewaren", "a shortcut, which this drive cannot store")
    if e.errno in NAME_ERRORS:
        return t("de naam heeft een teken dat deze schijf niet kent (zoals : ? * of \")",
                 "the name has a character this drive does not allow (like : ? * or \")")
    if e.errno == errno.ENAMETOOLONG:
        return t("de naam is te lang voor deze schijf", "the name is too long for this drive")
    if e.errno == errno.EFBIG:
        return t("groter dan 4 GB, en dat past niet op deze schijf", "larger than 4 GB, which this drive cannot store")
    if e.errno in (errno.EEXIST, errno.ENOTDIR):
        return t("er staat al een bestand met die naam", "a file with that name is already there")
    return ""


def _write_error(e: OSError) -> Fout:
    return Fout({errno.ENOSPC: "ruimte", errno.EFBIG: "groot"}.get(e.errno, "schrijven"), str(e))


def _chosen(archief: Path, wachtwoord: str | None, kies: set[str] | None, stop: Callable[[], bool] | None):
    """(reader, item) for everything in kies. A hard link is another name of a file, and only the first name has the content.
    When that one is not chosen, the archive is read again and the file comes out under the name that is (B239)."""
    alone: dict[str, list[Item]] = {}
    for again in (False, True):
        if again and not alone:
            return
        lezer = _open(archief, wachtwoord)
        try:
            while True:
                if stop is not None and stop():
                    raise Fout("stop")
                it = lezer.volgende()
                if it is None:
                    break
                if again:
                    links = alone.pop("/".join(_parts(it.naam)), [])
                    if links:
                        yield lezer, replace(it, naam=links[0].naam)
                        for link in links[1:]:
                            yield lezer, replace(link, harde_link=links[0].naam)
                    else:
                        lezer.sla_over()
                elif not _gekozen(it.naam, kies):
                    lezer.sla_over()
                elif it.harde_link and not _gekozen(it.harde_link, kies):
                    alone.setdefault("/".join(_parts(it.harde_link)), []).append(it)
                    lezer.sla_over()
                else:
                    yield lezer, it
            if again:
                for links in alone.values():      # another name of something that is not in this archive
                    for link in links:
                        yield lezer, link
        finally:
            lezer.sluit()


def uitpakken(pad: str | os.PathLike, doel: str | os.PathLike, wachtwoord: str | None = None,
              kies: set[str] | None = None, strip: int = 0, vervang: bool = True,
              voortgang: Callable[[int, str], None] | None = None,
              stop: Callable[[], bool] | None = None, plat: bool = False,
              written: dict[str, list[int]] | None = None) -> Resultaat:
    """Pak (een deel van) het archief uit in doel.

    kies: alleen deze namen (en wat in deze mappen zit). strip: zoveel mappen van boven eraf. vervang: een bestand
    dat er al staat vervangen (anders overslaan). voortgang(gedaan_bytes, naam). stop(): True = ophouden (Fout 'stop').
    plat: alles los in doel, zonder de mappen eromheen (een bestand dat je naar buiten sleept).
    Nooit buiten doel: zulke namen en links worden overgeslagen (in resultaat.overgeslagen).
    A folder that is already there is never replaced by a file or a link, also not with vervang (B077).
    A file that the drive refuses is skipped with the reason, and the rest goes on (B120).
    A starter (.desktop) is never executable (B088): KDE runs the command in it at once then, whatever name it shows.
    written: filled with everything this extraction writes, also when it stops halfway (see remove_written)."""
    archief = Path(pad)
    doel = Path(doel)
    if kies is not None:
        kies = {"/".join(_parts(k)) for k in kies}
    try:
        doel.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise _write_error(e) from None
    if not os.access(doel, os.W_OK):
        raise Fout("schrijven", str(doel))
    res = Resultaat(overgeslagen=[], bestond=[])
    gedaan = 0
    gemaakt: dict[str, Path] = {}     # naam in het archief -> waar hij nu staat (voor harde links)
    eigen: set[tuple[int, int]] = set()   # (device, inode) of the regular files this extraction wrote
    tijden: list[tuple[Path, float]] = []
    starters: list[tuple[Path, str]] = []   # links with the name of a starter

    def made(path: Path) -> None:
        if written is not None:
            written[str(path.relative_to(doel))] = [] if _is_folder(path) else stamp(path)

    def make_folder(path: Path) -> str:
        """'' or why it cannot be there (_refused)."""
        if path.is_dir():
            return ""
        new = [p for p in (path, *path.parents) if doel in p.parents and not os.path.lexists(p)]
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            if why := _refused(e):
                return why
            raise _write_error(e) from None
        finally:
            for p in reversed(new):
                if p.is_dir():
                    made(p)
        return ""

    items = _chosen(archief, wachtwoord, kies, stop)
    try:
        for lezer, it in items:
            p = veilige_naam(it.naam)
            if p is None:
                if not _is_top(it):
                    res.overgeslagen.append(it.naam)
                lezer.sla_over()
                continue
            delen = p.parts[strip:]
            if plat:
                delen = delen[-1:] if not it.map else ()
            if not delen:
                lezer.sla_over()
                continue
            doelpad = doel.joinpath(*delen)
            if not _binnen(doel, doelpad.parent):
                res.overgeslagen.append(it.naam)      # een map in het archief was een link naar buiten
                lezer.sla_over()
                continue
            if it.map:
                if doelpad.is_symlink():
                    res.overgeslagen.append(it.naam)
                elif why := make_folder(doelpad):
                    res.skip(it.naam, why)
                else:
                    res.mappen += 1
                    if it.tijd is not None:
                        tijden.append((doelpad, it.tijd))
                lezer.sla_over()
                continue
            if not it.harde_link and not lezer.soort_ok():
                res.overgeslagen.append(it.naam)      # een apparaat of pijp: niet nodig, niet veilig
                lezer.sla_over()
                continue
            if _is_folder(doelpad):
                res.skip(it.naam, t("er staat al een map met die naam", "a folder with that name is already there"))
                lezer.sla_over()
                continue
            bestaat = doelpad.exists() or doelpad.is_symlink()
            if bestaat and not vervang:
                res.bestond.append(it.naam)
                lezer.sla_over()
                continue
            if why := make_folder(doelpad.parent):
                res.skip(it.naam, why)
                lezer.sla_over()
                continue
            if it.link:
                # Een symbolische link: alleen als hij binnen de map blijft (en relatief is).
                if not _link_binnen(doel, doelpad.parent, it.link):
                    res.overgeslagen.append(it.naam)
                elif why := _in_one_step(lambda temp, to=it.link: os.symlink(to, temp), doelpad, link=True):
                    res.skip(it.naam, why)
                else:
                    made(doelpad)
                    res.bestanden += 1
                    if _is_starter(doelpad):
                        starters.append((doelpad, it.naam))
                lezer.sla_over()
                continue
            if it.harde_link:
                # Only to a regular file this extraction wrote itself, never through a symlink.
                bron = gemaakt.get(it.harde_link.rstrip("/"))
                try:
                    st = os.stat(bron, follow_symlinks=False) if bron is not None else None
                except OSError:
                    st = None
                if st is None or not stat.S_ISREG(st.st_mode) or (st.st_dev, st.st_ino) not in eigen:
                    res.overgeslagen.append(it.naam)
                    lezer.sla_over()
                    continue

                def copy(temp: Path, source: Path = bron, to: Path = doelpad) -> None:
                    shutil.copy2(source, temp, follow_symlinks=False)
                    if _is_starter(to):
                        os.chmod(temp, 0o644)

                if why := _in_one_step(copy, doelpad):
                    res.skip(it.naam, why)
                    lezer.sla_over()
                    continue
                made(doelpad)
                res.bestanden += 1
                gemaakt[it.naam] = doelpad
                _onthoud(eigen, doelpad)
                lezer.sla_over()
                continue
            # Een gewoon bestand: eerst ernaast schrijven, dan in één keer op zijn plek (nooit een half bestand).
            try:
                fd, tijdelijk = tempfile.mkstemp(prefix=".bugos-uitpak-", dir=doelpad.parent)
            except OSError as e:
                raise _write_error(e) from None
            try:
                with os.fdopen(fd, "wb") as f:
                    for blok in lezer.lees_blokken(it):
                        f.write(blok)
                        gedaan += len(blok)
                        if voortgang is not None:
                            voortgang(gedaan, it.naam)
                        if stop is not None and stop():
                            raise Fout("stop")
                os.chmod(tijdelijk, 0o755 if it.uitvoerbaar and not _is_starter(doelpad) else 0o644)
                os.replace(tijdelijk, doelpad)
            except BaseException as e:
                try:
                    os.unlink(tijdelijk)
                except OSError:
                    pass
                if not isinstance(e, OSError):
                    raise
                if why := _refused(e):
                    res.skip(it.naam, why)
                    lezer.sla_over()
                    continue
                raise _write_error(e) from None
            made(doelpad)
            if it.tijd is not None:
                tijden.append((doelpad, it.tijd))
            gemaakt[it.naam] = doelpad
            _onthoud(eigen, doelpad)
            res.bestanden += 1
    finally:
        items.close()
        for link, name in starters:      # now that what they point to is there
            try:
                st = os.stat(link)
                if not stat.S_ISREG(st.st_mode) or not st.st_mode & 0o111:
                    continue
                if (st.st_dev, st.st_ino) in eigen:
                    os.chmod(link, 0o644)
                else:      # a file that was already there: that one stays as it is
                    link.unlink()
                    res.bestanden -= 1
                    res.overgeslagen.append(name)
            except OSError:
                pass
    for pad_, tijd in reversed(tijden):    # mappen het laatst: het uitpakken zelf verandert hun tijd
        try:
            os.utime(pad_, (tijd, tijd), follow_symlinks=False)
            made(pad_)
        except (OSError, OverflowError, ValueError):
            pass
    return res


def _is_starter(path: Path) -> bool:
    return path.name.lower().endswith((".desktop", ".kdelnk"))


def stamp(path: Path) -> list[int]:
    """To see later whether this is still the file as it was extracted."""
    st = path.lstat()
    return [st.st_ino, st.st_size, st.st_mtime_ns]


def remove_written(folder: Path, written: dict[str, list[int]]) -> bool:
    """Remove from this folder what an extraction wrote there, and nothing else: a file that changed since, or that came
    from somewhere else, stays, with the folder it is in. False when there is something like that."""
    for name, was in reversed(list(written.items())):
        path = folder / name
        try:
            if not was:
                path.rmdir()      # a folder: only when nothing is left in it
            elif stamp(path) == was:
                path.unlink()
        except OSError:
            pass
    try:
        folder.rmdir()
    except OSError as e:
        return e.errno not in (errno.ENOTEMPTY, errno.EEXIST)
    return True


def _onthoud(eigen: set[tuple[int, int]], pad: Path) -> None:
    try:
        st = os.stat(pad, follow_symlinks=False)
    except OSError:
        return
    eigen.add((st.st_dev, st.st_ino))


def _in_one_step(make: Callable[[Path], object], path: Path, link: bool = False) -> str:
    """Make a link or a copy under a hidden name and then give it its real name in one step. When it cannot be made (a
    drive without links, a full disk) the file that was there is still there. A folder is never replaced: the rename
    refuses that. '' or why the drive does not take it (_refused)."""
    temp = path.with_name(f".bugos-uitpak-{os.getpid()}-{os.urandom(4).hex()}")
    try:
        make(temp)
        os.replace(temp, path)
    except OSError as e:
        temp.unlink(missing_ok=True)
        if why := _refused(e, link):
            return why
        raise _write_error(e) from None
    return ""


# ===================================================================================================== inpakken

# The formats you can pack into: key -> (extension, name, nl, en). zip first: it opens everywhere.
PACK_FORMATS = {
    "zip": (".zip", "zip", "Opent overal: Windows, Mac, je telefoon.", "Opens everywhere: Windows, Mac, your phone."),
    "7z": (".7z", "7z", "Het kleinst. Op Windows heb je 7-Zip nodig om het te openen.",
           "The smallest. On Windows you need 7-Zip to open it."),
    "tar.gz": (".tar.gz", "tar.gz", "Gewoon op Linux en Mac. Snel.", "Common on Linux and Mac. Fast."),
    "tar.xz": (".tar.xz", "tar.xz", "Zoals tar.gz, maar kleiner en trager.", "Like tar.gz, but smaller and slower."),
}


def pack_formats() -> list[str]:
    """The formats that can be made on this computer: 7z needs libarchive, the rest Python does itself."""
    return [k for k in PACK_FORMATS if k != "7z" or _write_lib() is not None]


def can_password(fmt: str) -> bool:
    """Only a zip gets a password (AES-256, which 7-Zip, WinRAR and Ark open). It needs libarchive."""
    return fmt == "zip" and _write_lib() is not None


def pack_name(bronnen: list[Path], fmt: str = "zip") -> Path:
    """Where packing puts the new file: next to the first one, with its name (like Windows)."""
    eerste = bronnen[0]
    naam = eerste.name if eerste.is_dir() else (eerste.stem or eerste.name)
    return vrije_naam(eerste.parent / fit_name(naam, PACK_FORMATS[fmt][0]))


def zip_naam(bronnen: list[Path]) -> Path:
    """Waar 'Inpakken als zip' het nieuwe bestand zet: naast het eerste, met diens naam (zoals Windows)."""
    return pack_name(bronnen, "zip")


def _unreadable(e: OSError) -> str:
    return (t("geen toestemming om te lezen", "no permission to read") if e.errno in (errno.EACCES, errno.EPERM) else
            t("niet te lezen", "could not be read"))


def _alle_bestanden(bronnen: list[Path], res: Resultaat | None = None,
                    stop: Callable[[], bool] | None = None) -> list[tuple[Path, str]]:
    """(pad op de schijf, naam in de zip) voor alles wat erin moet. Links naar mappen niet volgen (one of bronnen itself
    is: that stands for the folder). What does not go in is named in res. A name that is not UTF-8 gets the letters that it had: no
    archive can keep such a name (B479)."""
    uit = []
    res = res or Resultaat(overgeslagen=[])
    dicht: set[str] = set()
    inside: dict[str, str] = {}      # each folder and its name in the archive

    def closed_folder(e: OSError) -> None:
        naam = inside[e.filename]
        dicht.add(naam + "/")
        res.skip(naam, _unreadable(e))

    def one_file(pad: Path, naam: str) -> None:
        try:
            if stat.S_ISREG(pad.stat().st_mode):      # (a pipe or a socket has nothing in it)
                uit.append((pad, naam))
        except OSError as e:
            res.skip(naam, t("een snelkoppeling die niet meer werkt", "a shortcut that no longer works")
                     if e.errno in (errno.ENOENT, errno.ELOOP) and pad.is_symlink() else _unreadable(e))

    top = readable_names(b.name for b in bronnen)
    for b in bronnen:
        if os.path.isdir(b):
            inside[str(b)] = top.get(b.name, b.name)
            uit.append((b, inside[str(b)] + "/"))
            for wortel, mappen, bestanden in os.walk(str(b), onerror=closed_folder):
                if stop is not None and stop():
                    raise Fout("stop")
                new = readable_names([*mappen, *bestanden])
                mappen.sort()
                for m in list(mappen):
                    pad, naam = os.path.join(wortel, m), f"{inside[wortel]}/{new.get(m, m)}"
                    if os.path.islink(pad):
                        mappen.remove(m)
                        res.skip(naam, t("een snelkoppeling naar een map", "a shortcut to a folder"))
                        continue
                    inside[pad] = naam
                    uit.append((Path(pad), naam + "/"))
                for f in sorted(bestanden):
                    one_file(Path(wortel, f), f"{inside[wortel]}/{new.get(f, f)}")
        else:
            one_file(b, top.get(b.name, b.name))
    return [x for x in uit if x[1] not in dicht]      # (not an empty folder in the place of one that could not be read)


class _Source(io.FileIO):
    """A file to pack. When it cannot be read to its end, that is not a problem of the place for the archive."""

    def __init__(self, pad: Path, naam: str):
        super().__init__(pad)
        self.naam = naam

    def readinto(self, buf) -> int:
        try:
            return super().readinto(buf)
        except OSError as e:
            raise Fout("lezen", self.naam) from e


def _open_each(lijst_: list[tuple[Path, str]], stop, res: Resultaat):
    """Everything from _alle_bestanden with its stat() and, for a file, open to read from. What cannot be opened is left
    out, and named in res."""
    for pad, naam in lijst_:
        if stop is not None and stop():
            raise Fout("stop")
        try:
            st = pad.stat()
            bron = None if naam.endswith("/") else io.BufferedReader(_Source(pad, naam))
        except OSError as e:
            res.skip(naam.rstrip("/"), _unreadable(e))
            continue
        with bron or contextlib.nullcontext():
            yield pad, naam, st, bron


def _old_rests(folder: Path, now: float) -> None:
    """What is left of an archive that was cut off here (no power, a crash). One that is still being made is written to all
    the time. now: by the clock of this drive (that of a network drive can be wrong)."""
    for p in folder.glob(".bugos-inpak-*"):
        with contextlib.suppress(OSError):
            if now - p.lstat().st_mtime > 24 * 3600:
                p.unlink()


def inpakken(bronnen: list[str | os.PathLike], doel: str | os.PathLike,
             voortgang: Callable[[int, str], None] | None = None, stop: Callable[[], bool] | None = None,
             fmt: str = "zip", password: str | None = None, res: Resultaat | None = None,
             counted: Callable[[int], None] | None = None) -> int:
    """Bestanden en mappen samen in één archief (eerst ernaast, dan in één keer). Geeft het aantal bestanden.

    fmt: a key of PACK_FORMATS. password: only for a zip (see can_password); it goes straight to libarchive and is
    never written anywhere else. res: gets what was left out, and why (see skipped_text). counted: hears how many bytes
    there are to pack, before it starts."""
    if fmt not in PACK_FORMATS:
        raise ValueError(fmt)
    if password and not can_password(fmt):
        raise Fout("onbekend", "no password for this format")
    bronnen = [Path(b) for b in bronnen]
    doel = Path(doel)
    res = res or Resultaat(overgeslagen=[])
    lijst_ = _alle_bestanden(bronnen, res, stop)
    if not lijst_:
        raise Fout("onbekend", "niets")
    size = _size(lijst_)
    if counted is not None:
        counted(size)
    inhoud = _open_each(lijst_, stop, res)
    try:
        fd, tijdelijk = tempfile.mkstemp(prefix=".bugos-inpak-", suffix=PACK_FORMATS[fmt][0], dir=doel.parent)
        os.close(fd)
    except OSError as e:
        raise _write_error(e) from None
    try:
        _old_rests(doel.parent, os.stat(tijdelijk).st_mtime)
        if fmt == "7z" or password:
            with _room_for_7z(doel.parent, size) if fmt == "7z" else contextlib.nullcontext():
                aantal = _pack_libarchive(inhoud, tijdelijk, fmt, password, voortgang, stop)
        elif fmt.startswith("tar."):
            aantal = _pack_tar(inhoud, tijdelijk, fmt, voortgang, stop)
        else:
            aantal = _pack_zip(inhoud, tijdelijk, voortgang, stop)
        if not aantal and res.overgeslagen:
            raise Fout("onbekend", "nothing in it could be read")
        os.chmod(tijdelijk, 0o644)
        os.replace(tijdelijk, doel)
    except BaseException as e:
        try:
            os.unlink(tijdelijk)
        except OSError:
            pass
        if isinstance(e, OSError) and e.errno:      # (without errno: from tarfile, a file that got shorter)
            raise _write_error(e) from None
        raise
    return aantal


def _pack_zip(inhoud, tijdelijk: str, voortgang, stop) -> int:
    gedaan = 0
    aantal = 0
    with zipfile.ZipFile(tijdelijk, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6,
                         allowZip64=True) as z:
        for pad, naam, _st, bron in inhoud:
            info = zipfile.ZipInfo.from_file(pad, naam, strict_timestamps=False)      # (before 1980 it becomes 1980)
            if naam.endswith("/"):
                z.writestr(info, b"")
                continue
            info.compress_type = zipfile.ZIP_DEFLATED
            with z.open(info, "w", force_zip64=True) as uit:
                while True:
                    blok = bron.read(BLOK)
                    if not blok:
                        break
                    uit.write(blok)
                    gedaan += len(blok)
                    if voortgang is not None:
                        voortgang(gedaan, naam)
                    if stop is not None and stop():
                        raise Fout("stop")
            aantal += 1
    return aantal


class _Counting:
    """A file you read from that reports how far it is, and stops when you ask (for tarfile)."""

    def __init__(self, f, naam: str, start: int, voortgang, stop):
        self.f, self.naam, self.gedaan, self.voortgang, self.stop = f, naam, start, voortgang, stop

    def read(self, n: int = -1) -> bytes:
        if self.stop is not None and self.stop():
            raise Fout("stop")
        blok = self.f.read(n if n is not None and 0 <= n <= BLOK else BLOK)
        self.gedaan += len(blok)
        if blok and self.voortgang is not None:
            self.voortgang(self.gedaan, self.naam)
        return blok


def _pack_tar(inhoud, tijdelijk: str, fmt: str, voortgang, stop) -> int:
    gedaan = 0
    aantal = 0
    mode = "w:gz" if fmt == "tar.gz" else "w:xz"
    with tarfile.open(tijdelijk, mode, format=tarfile.PAX_FORMAT) as tar:
        for _pad, naam, st, bron in inhoud:
            info = tarfile.TarInfo(naam.rstrip("/"))
            info.mtime = int(st.st_mtime)
            if naam.endswith("/"):
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                tar.addfile(info)
                continue
            info.type = tarfile.REGTYPE
            info.mode = stat.S_IMODE(st.st_mode) or 0o644
            info.size = st.st_size
            teller = _Counting(bron, naam, gedaan, voortgang, stop)
            tar.addfile(info, teller)
            gedaan = teller.gedaan
            aantal += 1
    return aantal


def _write_lib() -> ctypes.CDLL | None:
    """libarchive with its write functions bound (for 7z and a zip with a password), or None."""
    lib = libarchive()
    if lib is None:
        return None
    ok = getattr(lib, "_bugos_write_ok", None)
    if ok is None:
        p, i, s, i64, u = ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_int64, ctypes.c_uint
        ok = True
        try:
            for naam_, res, args in (
                    ("archive_write_new", p, []), ("archive_write_free", i, [p]),
                    ("archive_write_set_format_7zip", i, [p]), ("archive_write_set_format_zip", i, [p]),
                    ("archive_write_set_options", i, [p, s]), ("archive_write_set_passphrase", i, [p, s]),
                    ("archive_write_open_filename", i, [p, s]), ("archive_write_header", i, [p, p]),
                    ("archive_write_data", ctypes.c_ssize_t, [p, p, ctypes.c_size_t]),
                    ("archive_write_finish_entry", i, [p]), ("archive_write_close", i, [p]),
                    ("archive_errno", i, [p]),
                    ("archive_entry_new", p, []), ("archive_entry_free", None, [p]),
                    ("archive_entry_set_pathname_utf8", None, [p, s]), ("archive_entry_set_size", None, [p, i64]),
                    ("archive_entry_set_filetype", None, [p, u]), ("archive_entry_set_perm", None, [p, u]),
                    ("archive_entry_set_mtime", None, [p, ctypes.c_long, ctypes.c_long])):
                f = getattr(lib, naam_)
                f.restype = res
                f.argtypes = args
        except AttributeError:
            ok = False
        lib._bugos_write_ok = ok
    return lib if ok else None


@contextlib.contextmanager
def _room_for_7z(folder: Path, size: int):
    """libarchive writes the data of a 7z to a file of its own first, in $TMPDIR or /tmp. On BugOS /tmp is memory, too small
    for a big folder (B238). So: on the system drive, or when that has no room, next to the 7z."""
    room = {}
    for place in ("/var/tmp", str(folder)):
        with contextlib.suppress(OSError):
            if os.access(place, os.W_OK):
                room[place] = shutil.disk_usage(place).free
    old = os.environ.get("TMPDIR")
    if room and old in (None, "", "/tmp"):
        os.environ["TMPDIR"] = "/var/tmp" if room.get("/var/tmp", 0) > size else max(room, key=room.get)
    try:
        yield
    finally:
        os.environ.pop("TMPDIR", None)
        if old is not None:
            os.environ["TMPDIR"] = old


def _pack_libarchive(inhoud, tijdelijk: str, fmt: str, password: str | None, voortgang, stop) -> int:
    lib = _write_lib()
    if lib is None:
        raise Fout("onbekend", "libarchive missing")
    a = lib.archive_write_new()
    if not a:
        raise MemoryError

    def check(code: int, waar: str) -> None:
        if code < ARCHIVE_WARN:
            raise _write_error(OSError(lib.archive_errno(a), waar))

    gedaan = 0
    aantal = 0
    entry = None
    try:
        if fmt == "7z":
            check(lib.archive_write_set_format_7zip(a), "format")
            check(lib.archive_write_set_options(a, b"compression=lzma2"), "options")
        else:
            check(lib.archive_write_set_format_zip(a), "format")
        if password:
            check(lib.archive_write_set_options(a, b"zip:encryption=aes256"), "encryption")
            check(lib.archive_write_set_passphrase(a, password.encode("utf-8")), "passphrase")
        check(lib.archive_write_open_filename(a, os.fsencode(tijdelijk)), "open")
        buf = ctypes.create_string_buffer(BLOK)
        for _pad, naam, st, bron in inhoud:
            entry = lib.archive_entry_new()
            lib.archive_entry_set_pathname_utf8(entry, naam.rstrip("/").encode("utf-8", "surrogateescape"))
            lib.archive_entry_set_mtime(entry, int(st.st_mtime), 0)
            if naam.endswith("/"):
                lib.archive_entry_set_filetype(entry, AE_IFDIR)
                lib.archive_entry_set_perm(entry, 0o755)
                lib.archive_entry_set_size(entry, 0)
                check(lib.archive_write_header(a, entry), "header")
            else:
                lib.archive_entry_set_filetype(entry, AE_IFREG)
                lib.archive_entry_set_perm(entry, stat.S_IMODE(st.st_mode) or 0o644)
                lib.archive_entry_set_size(entry, st.st_size)
                check(lib.archive_write_header(a, entry), "header")
                while True:
                    n = bron.readinto(buf)
                    if not n:
                        break
                    if lib.archive_write_data(a, buf, n) < 0:
                        check(ARCHIVE_FATAL, "data")
                    gedaan += n
                    if voortgang is not None:
                        voortgang(gedaan, naam)
                    if stop is not None and stop():
                        raise Fout("stop")
                aantal += 1
            check(lib.archive_write_finish_entry(a), "entry")
            lib.archive_entry_free(entry)
            entry = None
        check(lib.archive_write_close(a), "close")
    finally:
        if entry is not None:
            lib.archive_entry_free(entry)
        lib.archive_write_free(a)
    return aantal


def _size(files: list[tuple[Path, str]]) -> int:
    totaal = 0
    for pad, naam in files:
        if not naam.endswith("/"):
            with contextlib.suppress(OSError):
                totaal += pad.stat().st_size
    return totaal


def inpak_grootte(bronnen: list[str | os.PathLike]) -> int:
    return _size(_alle_bestanden([Path(b) for b in bronnen]))
