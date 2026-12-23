"""De logica van de BugOS Teksteditor (bugos-teksteditor), zonder venster: zo is het te testen.

Jip-en-Janneke:
  - Een tekstbestand lezen, ook als het van Windows komt: UTF-8 (met of zonder BOM), UTF-16 (Kladblok bewaarde
    vroeger 'Unicode' zo) en het oude Windows-1252 ('ANSI'). De Teksteditor onthoudt hoe het bestand was en bewaart
    het weer zo: Windows-regeleinden blijven Windows-regeleinden.
  - Bewaren is veilig: eerst een tijdelijk bestand ernaast, dan in één keer op zijn plek. Valt de stroom uit of is
    de schijf vol, dan is je oude bestand er nog heel.
  - Geen tekstbestand (een foto, een programma) of veel te groot: dan zegt de Teksteditor dat, in plaats van een
    scherm vol rare tekens te laten zien.
"""

from __future__ import annotations

import bisect
import codecs
import contextlib
import difflib
import errno
import hashlib
import itertools
import os
import re
import signal
import stat
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from bugos_base import log_error, t, temp_beside
from bugos_files_silent import GONE

MAX_GROOTTE = 64 * 1024 * 1024     # groter: geen gewoon tekstbestand meer (de Teksteditor zou heel traag worden)
MAX_COUNT = 20_000                 # the find bar counts no further ("20,000+"); find and replace themselves have no maximum
PATTERN_SECONDS = 1.0              # how long a pattern may take, see time_limit

# De coderingen die de Teksteditor kent, met de naam die je onderin ziet.
CODERINGEN = {
    "utf-8": "UTF-8",
    "utf-8-bom": "UTF-8 met BOM",
    "utf-16-le": "UTF-16 LE",
    "utf-16-be": "UTF-16 BE",
    "windows-1252": "Windows-1252 (ANSI)",
}
CODERINGEN_EN = {"utf-8-bom": "UTF-8 with BOM"}

REGELEINDEN = {"\n": ("Unix (LF)", "Unix (LF)"), "\r\n": ("Windows (CRLF)", "Windows (CRLF)"),
               "\r": ("Oude Mac (CR)", "Old Mac (CR)")}

_BOMS = (
    (b"\xef\xbb\xbf", "utf-8-bom"),
    (b"\xff\xfe", "utf-16-le"),
    (b"\xfe\xff", "utf-16-be"),
)
_PYTHON = {"utf-8": "utf-8", "utf-8-bom": "utf-8", "utf-16-le": "utf-16-le", "utf-16-be": "utf-16-be",
           "windows-1252": "cp1252"}


def _keep_byte(e: UnicodeError) -> tuple[str | bytes, int]:
    """Windows-1252 has five bytes without a character. They are the characters with that number here, as in Windows itself, so
    that they come out of a save as they were."""
    piece = e.object[e.start:e.end]
    if isinstance(e, UnicodeDecodeError):
        return piece.decode("latin-1"), e.end
    if set(piece).difference("\x81\x8d\x8f\x90\x9d"):
        raise e
    return piece.encode("latin-1"), e.end


codecs.register_error("bugos-keep-byte", _keep_byte)
# What to do with bytes that are no character: in UTF-8 Python keeps each of them as one half of a pair (U+DC80 to U+DCFF).
_ODD_BYTES = {"utf-8": "surrogateescape", "cp1252": "bugos-keep-byte"}


def codering_naam(codering: str) -> str:
    return t(CODERINGEN.get(codering, codering), CODERINGEN_EN.get(codering, CODERINGEN.get(codering, codering)))


def regeleinde_naam(regeleinde: str) -> str:
    nl, en = REGELEINDEN.get(regeleinde, ("?", "?"))
    return t(nl, en)


class GeenTekst(ValueError):
    """Het bestand is geen tekst (een foto, een programma, een zip)."""


class TeGroot(ValueError):
    """Het bestand is te groot voor de Teksteditor."""


@dataclass
class Gelezen:
    tekst: str                 # met alleen \n als regeleinde
    codering: str              # een sleutel uit CODERINGEN
    regeleinde: str            # "\n", "\r\n" of "\r"
    digest: str = ""           # of the bytes in the file (see digest)
    stamp: tuple[int, int] | None = None   # (mtime, size) just before it was read


def _lijkt_utf16_zonder_bom(data: bytes) -> str | None:
    """Kladblok-'Unicode' zonder BOM: in gewone (Westerse) tekst is om de byte een nul. Welke kant: LE of BE."""
    if len(data) < 4 or len(data) % 2:
        return None
    stuk = data[:4096]
    oneven = stuk[1::2].count(0)
    even = stuk[0::2].count(0)
    helft = len(stuk) // 2
    if oneven > helft * 0.4 and even == 0:
        return "utf-16-le"
    if even > helft * 0.4 and oneven == 0:
        return "utf-16-be"
    return None


def _damaged_utf8(data: bytes) -> bool:
    """UTF-8 with a few odd bytes in it (cut off in the middle of a character, or put together from pieces): more whole
    characters than odd places. Text in another encoding has hardly any that look whole."""
    whole = data.decode("utf-8", "ignore")
    ascii_ = len(data) - len(data.translate(None, bytes(range(128))))
    odd = data.decode("utf-8", "replace").count("\ufffd") - whole.count("\ufffd")
    return len(whole) - ascii_ > odd


def _decode(data: bytes, codering: str) -> str:
    """With the odd bytes kept. GeenTekst for a lot of control characters: then it is something else."""
    tekst = data.decode(_PYTHON[codering], _ODD_BYTES[_PYTHON[codering]])
    # Veel stuurtekens (geen tab, regeleinde of formfeed): dan is het geen tekst, maar iets anders.
    raar = sum(1 for c in tekst[:65536] if ord(c) < 32 and c not in "\t\n\r\f\v\x1b")
    if raar > max(8, len(tekst[:65536]) // 100):
        raise GeenTekst("stuurtekens")
    return tekst


def herken(data: bytes) -> tuple[str, str]:
    """(codering, tekst met de oorspronkelijke regeleinden). GeenTekst als het geen tekst is."""
    for bom, codering in _BOMS:
        if data.startswith(bom):
            try:
                return codering, data[len(bom):].decode(_PYTHON[codering])
            except UnicodeDecodeError as e:
                if codering == "utf-8-bom":
                    return codering, _decode(data[len(bom):], codering)
                raise GeenTekst(str(e)) from None
    utf16 = _lijkt_utf16_zonder_bom(data)
    if utf16:
        try:
            return utf16, data.decode(_PYTHON[utf16])
        except UnicodeDecodeError:
            pass
    # Nullen horen niet in tekst: een programma, een foto, een zip.
    if b"\x00" in data[:65536]:
        raise GeenTekst("NUL")
    try:
        return "utf-8", data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    # Het oude Windows ('ANSI'): Windows-1252. Not for one damaged byte in UTF-8: every é would look like Ã© (B444).
    codering = "utf-8" if _damaged_utf8(data) else "windows-1252"
    return codering, _decode(data, codering)


def regeleinde_van(tekst: str) -> str:
    """Welk regeleinde het meest voorkomt. Geen regels: Unix (LF), zoals op BugOS gewoon is."""
    crlf = tekst.count("\r\n")
    cr = tekst.count("\r") - crlf
    lf = tekst.count("\n") - crlf
    if crlf == 0 and cr == 0:
        return "\n"
    if crlf >= lf and crlf >= cr:
        return "\r\n"
    return "\r" if cr > lf else "\n"


def naar_lf(tekst: str) -> str:
    return tekst.replace("\r\n", "\n").replace("\r", "\n")


# What a sheet of Qt cannot hold: U+2029 ends a line there, U+FDD0 and U+FDD1 a frame, and a damaged byte is no character.
NOT_IN_A_SHEET = re.compile("[\u2029\ufdd0\ufdd1\udc80-\udcff]")
DAMAGED = re.compile("[\udc80-\udcff]")


def stand_ins(text: str, known: dict[str, str], sheet: Callable[[], str] = str) -> dict[str, str]:
    """{character of the file: what stands for it in the sheet}, for the ones above that are in this text, and the ones known
    already. What stands for them has no meaning of its own (U+FDD2 and on) and is not in the text or elsewhere in the sheet,
    so what comes out of the sheet is exactly what went in (B443)."""
    new = set() if text.isascii() else set(NOT_IN_A_SHEET.findall(text)).difference(known)
    if not new:
        return known
    taken = {*known.values(), *text, *sheet()}
    free = (c for c in map(chr, (*range(0xFDD2, 0xFDF0), *range(0xE000, 0xF900))) if c not in taken)
    return {**known, **dict(zip(sorted(new), free))}


def to_show(text: str) -> str:
    """Text to look at only: � for each character that a sheet cannot hold."""
    return NOT_IN_A_SHEET.sub("\ufffd", text)


def digest(data: bytes) -> str:
    """The content of a file in a few letters: did another program change it, or only its time?"""
    return hashlib.blake2b(data, digest_size=16).hexdigest()


def file_digest(path: Path) -> str:
    """The digest of a file as it is now; "" when it cannot be read or is too large to be ours."""
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_GROOTTE + 1)
    except OSError:
        return ""
    return digest(data) if len(data) <= MAX_GROOTTE else ""


def look(path: Path, known: tuple[int, int] | None, text: str, read: bool = False) -> tuple:
    """Did another program change this file, since it had this stamp and this digest of its text? (Only another time is no change.) Its
    stamp now; None: it is gone. And with read what is in it now, when it changed. OSError when its drive does not respond: then nobody
    knows."""
    try:
        info = os.stat(path)
    except OSError as e:
        if e.errno in GONE:
            raise
        return False, None, None
    now = info.st_mtime_ns, info.st_size
    changed = now != known and not (text and file_digest(path) == text)
    return changed, now, tried(lees, path) if changed and read else None


class Cancelled(Exception):
    """You did not want to wait any longer."""


def tried(work: Callable, path: Path):
    """work(path), or the error that it gives: for a thread that asks a drive something for the window."""
    try:
        return work(path)
    except (OSError, ValueError, Cancelled) as e:
        return e
    except Exception as e:   # noqa: BLE001  (our own mistake: whoever waits has to hear that it is over)
        log_error("the text editor could not do something with a file")
        return e


def stamp(path: Path) -> tuple[int, int] | None:
    """The time and the size of a file, to see later if another program changed it."""
    try:
        info = os.stat(path)
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size


def lees(pad: Path) -> Gelezen:
    """Lees een tekstbestand. OSError als het niet kan (weg, geen rechten), TeGroot of GeenTekst."""
    info = pad.stat()
    if stat.S_ISDIR(info.st_mode):
        raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), str(pad))
    if info.st_size > MAX_GROOTTE:
        raise TeGroot(str(info.st_size))
    with open(pad, "rb") as f:
        data = f.read(65536)
        if b"\x00" in data and not data.startswith(tuple(bom for bom, _c in _BOMS)) and not _lijkt_utf16_zonder_bom(data):
            raise GeenTekst("NUL")           # (what herken says too, but a photo or a film need not be read to its end)
        data += f.read(MAX_GROOTTE + 1 - len(data))
    if len(data) > MAX_GROOTTE:
        raise TeGroot(str(len(data)))
    codering, tekst = herken(data)
    return Gelezen(naar_lf(tekst), codering, regeleinde_van(tekst), digest(data), (info.st_mtime_ns, info.st_size))


def open_or_new(path: Path) -> Gelezen:
    """lees(), or an empty text without a stamp for a file that is not there yet, in a folder that is."""
    try:
        return lees(path)
    except FileNotFoundError:
        if not path.parent.is_dir():
            raise
        return Gelezen("", "utf-8", "\n")


def _encode(tekst: str, codering: str) -> bytes:
    python = _PYTHON.get(codering, "utf-8")
    return tekst.encode(python, _ODD_BYTES.get(python, "strict"))


def kan_coderen(tekst: str, codering: str) -> bool:
    try:
        _encode(tekst, codering)
        return True
    except UnicodeEncodeError:
        return False


def als_bytes(tekst: str, codering: str, regeleinde: str) -> bytes:
    """De tekst zoals hij in het bestand komt. UnicodeEncodeError als een teken niet in deze codering past
    (een emoji in Windows-1252): de Teksteditor vraagt dan of het als UTF-8 mag."""
    tekst = naar_lf(tekst)
    if regeleinde != "\n":
        tekst = tekst.replace("\n", regeleinde)
    data = _encode(tekst, codering)
    bom = {"utf-8-bom": b"\xef\xbb\xbf", "utf-16-le": b"\xff\xfe", "utf-16-be": b"\xfe\xff"}.get(codering, b"")
    return bom + data


def bewaar(pad: Path, tekst: str, codering: str = "utf-8", regeleinde: str = "\n", go_on: Callable[[], bool] = lambda: True) -> Path:
    """Bewaar veilig: eerst een tijdelijk bestand in dezelfde map, dan in één keer op zijn plek (os.replace). De
    rechten van het oude bestand blijven. Een snelkoppeling (symlink) blijft een snelkoppeling: het bestand waar hij
    naar wijst, krijgt de nieuwe tekst. Mag je in de map niets nieuws maken (maar wel dit bestand veranderen), dan
    schrijft hij het bestand zelf over. (The same for a file that would get another owner or group that way, B448.)
    Geeft het echte pad terug.
    OSError (geen rechten, schijf vol) of UnicodeEncodeError (zie als_bytes): je oude bestand is dan nog heel.
    go_on: says at the last moment if you still want this. A drive can answer long after you stopped waiting for it."""
    def last_moment() -> None:
        if not go_on():
            raise Cancelled

    data = als_bytes(tekst, codering, regeleinde)
    echt = Path(os.path.realpath(pad))
    map_ = echt.parent
    oud: os.stat_result | None
    try:
        oud = echt.stat()
    except FileNotFoundError:
        oud = None
    try:
        fd, tijdelijk = temp_beside(echt)
    except PermissionError:
        if oud is None or not os.access(echt, os.W_OK):
            raise
        # Een map waar je niets nieuws mag maken (een gedeelde map), maar dit bestand mag je veranderen.
        last_moment()
        _write_into(echt, data)
        return echt
    try:
        if oud is None:      # a new file gets the rights that the system gives one, not the 0600 of mkstemp
            os.close(fd)
            os.unlink(tijdelijk)
            fd = os.open(tijdelijk, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o666)
        elif not _same_access(echt, tijdelijk):     # a file of somebody else, or of a group that you are not in
            os.close(fd)
            os.unlink(tijdelijk)
            last_moment()
            _write_into(echt, data)
            return echt
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        last_moment()
        os.replace(tijdelijk, echt)
    except BaseException:
        try:
            os.unlink(tijdelijk)
        except OSError:
            pass
        raise
    try:   # de map zelf ook naar de schijf (anders kan de nieuwe naam bij stroomuitval nog verdwijnen)
        dfd = os.open(map_, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass
    return echt


ACCESS_LIST = "system.posix_acl_access"


def _attributes(path: Path | str) -> dict[str, bytes]:
    """What a file has besides its text: an access list, tags, and so on."""
    found: dict[str, bytes] = {}
    with contextlib.suppress(OSError):             # (not every file system has them)
        for name in os.listxattr(path):
            with contextlib.suppress(OSError):
                found[name] = os.getxattr(path, name)
    return found


def _same_access(old: Path, new: str) -> bool:
    """Give the new file the owner, the group, the rights, the access list and the tags of the old one. False when others would
    get more or less access than they have now. (A USB stick or a network folder refuses to change them, but there every file
    has the same ones: so look at the result, B459.)"""
    was, attributes = os.stat(old), _attributes(old)
    with contextlib.suppress(OSError):
        os.chown(new, was.st_uid, was.st_gid)
    for name, value in attributes.items():
        with contextlib.suppress(OSError):
            os.setxattr(new, name, value)
    if ACCESS_LIST not in attributes:              # (the folder can give every new file one)
        with contextlib.suppress(OSError):
            os.removexattr(new, ACCESS_LIST)
    with contextlib.suppress(OSError):
        os.chmod(new, stat.S_IMODE(was.st_mode))
    now = os.stat(new)
    return ((now.st_uid, now.st_gid, now.st_mode, _attributes(new).get(ACCESS_LIST))
            == (was.st_uid, was.st_gid, was.st_mode, attributes.get(ACCESS_LIST)))


def _write_into(path: Path, data: bytes) -> None:
    """Write into the file itself, so that it stays the same file. When that fails half-way (the disk is full), the old text
    is put back (B459)."""
    with open(path, "rb") as f:
        size, old = os.fstat(f.fileno()).st_size, f.read(len(data))        # (only what is written over)
    with open(path, "r+b", buffering=0) as f:
        try:
            _fill(f, data, len(data))
        except OSError:
            try:
                _fill(f, old, size)
            except OSError as e:
                print(f"bugos-teksteditor: the old text of {path} could not be put back: {e}", file=sys.stderr)
            raise


def _fill(f: BinaryIO, data: bytes, size: int) -> None:
    f.seek(0)
    left = memoryview(data)
    while left:
        left = left[f.write(left):]
    f.truncate(size)
    os.fsync(f.fileno())


def fout_uitleg(e: BaseException, saving: bool = False) -> str:
    """Why opening or saving did not work, in ordinary words."""
    if isinstance(e, TeGroot):
        return t("Dit bestand is te groot voor de Teksteditor (meer dan 64 MB).",
                 "This file is too big for the Text editor (more than 64 MB).")
    if isinstance(e, GeenTekst):
        return t("Dit is geen tekstbestand (het is bijvoorbeeld een foto, een programma of een zip). Open het met "
                 "een programma dat erbij past.",
                 "This is not a text file (it is, for example, a photo, a program or a zip). Open it with a program "
                 "that fits.")
    if isinstance(e, UnicodeEncodeError):
        return t("Een paar tekens passen niet in deze codering.", "Some characters do not fit this encoding.")
    if isinstance(e, IsADirectoryError):
        return t("Dit is een map, geen bestand.", "This is a folder, not a file.")
    if isinstance(e, (FileNotFoundError, NotADirectoryError)):
        return t("Het bestand is er niet (meer).", "The file is not there (any more).")
    if isinstance(e, PermissionError) and not saving:
        return t("Je hebt geen toestemming om dit bestand te openen.", "You don't have permission to open this file.")
    if isinstance(e, PermissionError):
        return t("Je mag dit bestand niet veranderen. Bewaar het met 'Opslaan als' op een andere plek, zoals "
                 "Documenten.",
                 "You may not change this file. Save it with 'Save as' somewhere else, like Documents.")
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return t("De schijf is vol. Maak eerst wat ruimte vrij.", "The drive is full. Free up some space first.")
    if isinstance(e, OSError) and e.errno == errno.EROFS:
        return t("Op deze schijf kan niets bewaard worden (alleen lezen).",
                 "Nothing can be saved on this drive (read-only).")
    if isinstance(e, OSError) and e.errno in GONE:
        return t("De schijf reageert niet.", "The drive is not responding.")
    return str(e) or t("Er ging iets mis.", "Something went wrong.")


def short_reason(e: BaseException) -> str:
    """Why writing did not work in a few words, for after a colon; "" when there is nothing to say."""
    number = e.errno if isinstance(e, OSError) else None
    if number in (errno.ENOSPC, errno.EDQUOT):
        return t("de schijf is vol", "the disk is full")
    if number == errno.EROFS:
        return t("de schijf is alleen-lezen", "the disk is read-only")
    if number in (errno.EACCES, errno.EPERM):
        return t("geen toestemming", "permission denied")
    return os.strerror(number) if number else ""


def zoek_alles(tekst: str, wat: str, hoofdletters: bool = False) -> list[int]:
    """Waar 'wat' overal begint (posities in de tekst)."""
    if not wat:
        return []
    hooi, naald = (tekst, wat) if hoofdletters else (tekst.casefold(), wat.casefold())
    if len(hooi) != len(tekst):   # casefold maakt 'ß' tot 'ss': dan zoeken we met lower(), dat de lengte houdt
        hooi, naald = (tekst.lower(), wat.lower())
    if len(hooi) != len(tekst):   # (bijna nooit: een 'İ' wordt ook met lower() langer) dan precies zoals het staat
        hooi, naald = tekst, wat
    uit, i = [], hooi.find(naald)
    while i >= 0:
        uit.append(i)
        i = hooi.find(naald, i + max(1, len(naald)))
    return uit


def vervang_alles(tekst: str, wat: str, door: str, hoofdletters: bool = False) -> tuple[str, int]:
    """Vervang elke keer 'wat' door 'door'. Geeft de nieuwe tekst en hoe vaak."""
    plekken = zoek_alles(tekst, wat, hoofdletters)
    if not plekken:
        return tekst, 0
    delen, vorige = [], 0
    for p in plekken:
        delen.append(tekst[vorige:p])
        delen.append(door)
        vorige = p + len(wat)
    delen.append(tekst[vorige:])
    return "".join(delen), len(plekken)


def standaard_naam(tekst: str) -> str:
    """Een naam voor een nieuw bestand bij 'Opslaan': de eerste woorden van de tekst (zoals Kladblok), of
    'Naamloos'. Zonder tekens die een schijf niet kent."""
    eerste = next((r.strip() for r in tekst.splitlines() if r.strip()), "")
    eerste = "".join(c for c in eerste if c not in '/\\:*?"<>|' and ord(c) >= 32)[:40].strip(" .")
    return (eerste or t("Naamloos", "Untitled")) + ".txt"


# ===================================================================================================== find, with options
# Step 3b: find with Aa (match case), ab (whole word) and .* (a pattern), replace with the groups of a pattern, and
# replace in every file of a folder. One engine (Python's re) for all of it, so the editor and the folder agree.

def zoek_patroon(wat: str, hoofdletters: bool = False, heel_woord: bool = False,
                 patroon: bool = False) -> re.Pattern | None:
    """The pattern to search with, or None for an empty search. Raises re.error for a pattern that is not valid."""
    if not wat:
        return None
    if patroon:
        kern = wat
    else:                             # What you see: a no-break space is a space too, and � is a damaged character.
        kern = re.escape(wat).replace("\\ ", "[ \u00a0\u202f]").replace("\ufffd", "[\ufffd\udc80-\udcff]")
    if heel_woord:
        kern = rf"(?<!\w)(?:{kern})(?!\w)"
    try:
        return re.compile(kern, re.MULTILINE | (0 if hoofdletters else re.IGNORECASE))
    except (OverflowError, RecursionError) as e:       # (a{99999999999}, or thousands of brackets in each other)
        raise re.error(str(e)) from None


class TooSlow(Exception):
    """This pattern takes too long on this text."""


@contextlib.contextmanager
def time_limit(text: str, on: bool = True) -> Iterator[None]:
    """TooSlow when the search in here takes too long: some patterns, like (\\w+\\s?)+; need more time than there is on a few
    lines of text (B445). Python's re looks at signals while it works, so a timer can stop it. (In the main thread only.)
    A large text gets more time: a second for every 4 MB."""
    if not on:
        yield
        return
    busy = True

    def stop(_number: int, _frame: object) -> None:
        if busy:
            raise TooSlow

    signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, PATTERN_SECONDS * (1 + len(text) / 4_000_000))
    try:
        yield
    finally:
        busy = False
        signal.setitimer(signal.ITIMER_REAL, 0)


def matches(pat: re.Pattern | None, text: str) -> Iterator[tuple[int, int]]:
    """Every match as (start, end) in the text, one by one. Empty matches (a pattern like 'a*') do not count."""
    for m in pat.finditer(text) if pat is not None else ():
        if m.end() > m.start():
            yield m.span()


def treffers(pat: re.Pattern | None, tekst: str, max_aantal: int | None = None) -> list[tuple[int, int]]:
    """Every match in a list, or only the first so many."""
    return list(itertools.islice(matches(pat, tekst), max_aantal))


def nearest(pat: re.Pattern | None, text: str, pos: int, back: bool, wrap: bool) -> tuple[int, int] | None:
    """The match to go to from here: the first one that starts at pos or later, or (back) the last one that starts before
    it. wrap: when there is none, go on from the other end."""
    first = last = before = None
    for spot in matches(pat, text):
        first, last = first or spot, spot
        if spot[0] < pos:
            before = spot
        elif not back:
            return spot
        elif before or not wrap:
            break
    return before or (last if wrap else None) if back else (first if wrap else None)


def vervanging(pat: re.Pattern, tekst: str, plek: tuple[int, int], door: str, patroon: bool) -> str:
    """What one match is replaced by: with a pattern its groups count (\\1, \\g<name>), otherwise literally.
    Raises re.error for a replacement that refers to a group that is not there."""
    if not patroon:
        return door
    m = pat.search(tekst, plek[0])
    return m.expand(door) if m is not None and m.span() == plek else door


def vervang_in_tekst(pat: re.Pattern, tekst: str, door: str, patroon: bool) -> tuple[str, int]:
    """Replace every match. Gives the new text and how many."""
    n = 0

    def een(m: re.Match) -> str:
        nonlocal n
        if m.end() == m.start():
            return m.group(0)
        n += 1
        return m.expand(door) if patroon else door

    nieuw = pat.sub(een, tekst)
    return nieuw, n


_DOUBLE = re.compile("[\U00010000-\U0010FFFF]")       # what Qt counts as two (UTF-16): an emoji, some rare letters


def split_at(text: str, pos: int) -> tuple[str, str]:
    """The text before and after a position of Qt, such as the cursor in a line."""
    if not _DOUBLE.search(text):
        return text[:pos], text[pos:]
    raw = text.encode("utf-16-le", "surrogatepass")
    return (raw[:2 * pos].decode("utf-16-le", "surrogatepass"),
            raw[2 * pos:].decode("utf-16-le", "surrogatepass"))


def python_pos(text: str, pos: int) -> int:
    """The index in the Python text of a position of Qt (the other way round: utf16_plek)."""
    return len(split_at(text, pos)[0])


def as_positions(text: str) -> str:
    """The text with a filler for every emoji, so that text[i] is the character at Qt's position i."""
    return _DOUBLE.sub("\ufffd\ufffd", text)


def utf16_plek(tekst: str):
    """A function from a position in the Python text to the position Qt uses (UTF-16: an emoji counts twice)."""
    lang = [m.start() for m in _DOUBLE.finditer(tekst)]
    if not lang:
        return lambda i: i
    return lambda i: i + bisect.bisect_left(lang, i)


def _text_of_file(path: Path) -> str:
    return lees(path).tekst if path.is_file() else ""


def _directly(path: Path, work: Callable):
    return work(path)


def count_in_file(path: Path, pat: re.Pattern, patroon: bool = False, ask: Callable = _directly) -> int:
    """Replace in a folder, step one: how many matches a file has. 0 for one that is not text (a photo, a pipe), is too
    large or cannot be read. TooSlow for a pattern that takes too long. ask(path, work): how the drive is asked something."""
    try:
        tekst = ask(path, _text_of_file)
    except (OSError, ValueError):
        return 0
    with time_limit(tekst, patroon):
        return sum(1 for _ in matches(pat, tekst))


def file_id(path: Path) -> tuple[int, int]:
    """Which file on which disk this name is."""
    info = path.stat()
    return info.st_dev, info.st_ino


def vervang_in_bestand(pad: Path, pat: re.Pattern, door: str, patroon: bool, ask: Callable = _directly,
                       go_on: Callable[[], bool] = lambda: True) -> int:
    """Replace in one file on disk, kept in its own encoding and line endings (and saved safely). How many."""
    gelezen = ask(pad, lees)
    with time_limit(gelezen.tekst, patroon):
        nieuw, n = vervang_in_tekst(pat, gelezen.tekst, door, patroon)
    if n:
        ask(pad, lambda path: bewaar(path, nieuw, gelezen.codering, gelezen.regeleinde, go_on))
    return n


# ===================================================================================================== compare
@dataclass
class Verschil:
    """One change between two texts, by lines: [start, end) on the left and on the right."""
    soort: str                 # 'replace' (changed), 'delete' (only left) or 'insert' (only right)
    links: tuple[int, int]
    rechts: tuple[int, int]


def verschillen(links: list[str], rechts: list[str]) -> list[Verschil]:
    return [Verschil("replace" if a2 > a1 and b2 > b1 else "delete" if a2 > a1 else "insert", (a1, a2), (b1, b2))
            for a1, a2, b1, b2 in _changes(links, rechts)]


def _changes(a: list[str], b: list[str]) -> list[tuple[int, int, int, int]]:
    """Where two lists differ: [a1, a2) on the left became [b1, b2) on the right. (No line ends in the strings.)
    difflib needs minutes for a table of some thousands of lines in which many come back, so a large one goes to the
    program diff (B446)."""
    large = len(a) + len(b) > 1000
    if large:
        try:
            return _diff_program(a, b)
        except (OSError, subprocess.SubprocessError):          # (not there, or it takes too long)
            pass
    sm = difflib.SequenceMatcher(None, a, b, autojunk=large)
    return [(a1, a2, b1, b2) for soort, a1, a2, b1, b2 in sm.get_opcodes() if soort != "equal"]


def _diff_program(a: list[str], b: list[str]) -> list[tuple[int, int, int, int]]:
    files = [os.memfd_create("compare") for _ in range(2)]     # (in memory: the text does not touch the disk)
    try:
        for fd, lines in zip(files, (a, b)):
            with open(fd, "wb", closefd=False) as f:
                f.write("".join(line + "\n" for line in lines).encode("utf-8", "surrogatepass"))
        # Of each group that changed: its first and last line, on the left and on the right.
        r = subprocess.run(["diff", "--text", "--unchanged-group-format=", "--changed-group-format=%df %dl %dF %dL\n",
                            *(f"/dev/fd/{fd}" for fd in files)],
                           pass_fds=files, capture_output=True, check=False, timeout=20)
    finally:
        for fd in files:
            os.close(fd)
    if r.returncode not in (0, 1):                             # (1: there are differences)
        raise subprocess.CalledProcessError(r.returncode, "diff", stderr=r.stderr)
    groups = (map(int, line.split()) for line in r.stdout.splitlines())
    return [(a1 - 1, a2, b1 - 1, b2) for a1, a2, b1, b2 in groups]


_WOORD = re.compile(r"\w+|\s+|[^\w\s]")


def woord_verschillen(a: str, b: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Inside a changed line: the parts that differ, by word, as (start, end) in a and in b."""
    ta = [(m.start(), m.end()) for m in _WOORD.finditer(a)]
    tb = [(m.start(), m.end()) for m in _WOORD.finditer(b)]
    uit_a: list[tuple[int, int]] = []
    uit_b: list[tuple[int, int]] = []
    for a1, a2, b1, b2 in _changes([a[x:y] for x, y in ta], [b[x:y] for x, y in tb]):
        if a2 > a1:
            uit_a.append(_zonder_wit(a, ta[a1][0], ta[a2 - 1][1]))
        if b2 > b1:
            uit_b.append(_zonder_wit(b, tb[b1][0], tb[b2 - 1][1]))
    return [x for x in uit_a if x[1] > x[0]], [x for x in uit_b if x[1] > x[0]]


def _zonder_wit(tekst: str, a: int, b: int) -> tuple[int, int]:
    """A part without the spaces around it (only the words light up)."""
    while a < b and tekst[a].isspace():
        a += 1
    while b > a and tekst[b - 1].isspace():
        b -= 1
    return a, b


def neem_over(links: list[str], rechts: list[str], v: Verschil) -> list[str]:
    """The right text with this change taken over from the left (the arrow in the middle)."""
    return rechts[:v.rechts[0]] + links[v.links[0]:v.links[1]] + rechts[v.rechts[1]:]
