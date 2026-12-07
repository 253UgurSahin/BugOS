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

import errno
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from bugos_base import t

MAX_GROOTTE = 64 * 1024 * 1024     # groter: geen gewoon tekstbestand meer (de Teksteditor zou heel traag worden)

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


def herken(data: bytes) -> tuple[str, str]:
    """(codering, tekst met de oorspronkelijke regeleinden). GeenTekst als het geen tekst is."""
    for bom, codering in _BOMS:
        if data.startswith(bom):
            try:
                return codering, data[len(bom):].decode(_PYTHON[codering])
            except UnicodeDecodeError as e:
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
    # Het oude Windows ('ANSI'): Windows-1252. Vijf bytes kent die niet; dan Latin-1 (dat kan alles lezen).
    try:
        tekst = data.decode("cp1252")
    except UnicodeDecodeError:
        tekst = data.decode("latin-1")
    # Veel stuurtekens (geen tab, regeleinde of formfeed): dan is het geen tekst, maar iets anders.
    raar = sum(1 for c in tekst[:65536] if ord(c) < 32 and c not in "\t\n\r\f\v\x1b")
    if raar > max(8, len(tekst[:65536]) // 100):
        raise GeenTekst("stuurtekens")
    return "windows-1252", tekst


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


def lees(pad: Path) -> Gelezen:
    """Lees een tekstbestand. OSError als het niet kan (weg, geen rechten), TeGroot of GeenTekst."""
    info = pad.stat()
    if stat.S_ISDIR(info.st_mode):
        raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), str(pad))
    if info.st_size > MAX_GROOTTE:
        raise TeGroot(str(info.st_size))
    with open(pad, "rb") as f:
        data = f.read(MAX_GROOTTE + 1)
    if len(data) > MAX_GROOTTE:
        raise TeGroot(str(len(data)))
    codering, tekst = herken(data)
    return Gelezen(naar_lf(tekst), codering, regeleinde_van(tekst))


def kan_coderen(tekst: str, codering: str) -> bool:
    try:
        tekst.encode(_PYTHON.get(codering, "utf-8"))
        return True
    except UnicodeEncodeError:
        return False


def als_bytes(tekst: str, codering: str, regeleinde: str) -> bytes:
    """De tekst zoals hij in het bestand komt. UnicodeEncodeError als een teken niet in deze codering past
    (een emoji in Windows-1252): de Teksteditor vraagt dan of het als UTF-8 mag."""
    tekst = naar_lf(tekst)
    if regeleinde != "\n":
        tekst = tekst.replace("\n", regeleinde)
    data = tekst.encode(_PYTHON.get(codering, "utf-8"))
    bom = {"utf-8-bom": b"\xef\xbb\xbf", "utf-16-le": b"\xff\xfe", "utf-16-be": b"\xfe\xff"}.get(codering, b"")
    return bom + data


def bewaar(pad: Path, tekst: str, codering: str = "utf-8", regeleinde: str = "\n") -> Path:
    """Bewaar veilig: eerst een tijdelijk bestand in dezelfde map, dan in één keer op zijn plek (os.replace). De
    rechten van het oude bestand blijven. Een snelkoppeling (symlink) blijft een snelkoppeling: het bestand waar hij
    naar wijst, krijgt de nieuwe tekst. Mag je in de map niets nieuws maken (maar wel dit bestand veranderen), dan
    schrijft hij het bestand zelf over. Geeft het echte pad terug.
    OSError (geen rechten, schijf vol) of UnicodeEncodeError (zie als_bytes): je oude bestand is dan nog heel."""
    data = als_bytes(tekst, codering, regeleinde)
    echt = Path(os.path.realpath(pad))
    map_ = echt.parent
    oud: os.stat_result | None
    try:
        oud = echt.stat()
    except FileNotFoundError:
        oud = None
    try:
        fd, tijdelijk = tempfile.mkstemp(prefix=f".{echt.name}.", suffix=".bugos-bezig", dir=map_)
    except PermissionError:
        if oud is None or not os.access(echt, os.W_OK):
            raise
        # Een map waar je niets nieuws mag maken (een gedeelde map), maar dit bestand mag je veranderen.
        with open(echt, "r+b") as f:
            f.write(data)
            f.truncate()
            f.flush()
            os.fsync(f.fileno())
        return echt
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if oud is not None:
            os.chmod(tijdelijk, stat.S_IMODE(oud.st_mode))
            try:
                os.chown(tijdelijk, oud.st_uid, oud.st_gid)
            except OSError:
                pass   # van een ander: dan wordt het van jou (zoals elke editor)
        else:
            # Een nieuw bestand: de gewone rechten (rw-r--r-- met de umask), niet de 0600 van mkstemp.
            masker = os.umask(0)
            os.umask(masker)
            os.chmod(tijdelijk, 0o666 & ~masker)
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


def fout_uitleg(e: BaseException) -> str:
    """Waarom openen of bewaren niet lukte, in gewone woorden."""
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
    if isinstance(e, FileNotFoundError):
        return t("Het bestand is er niet (meer).", "The file is not there (any more).")
    if isinstance(e, PermissionError):
        return t("Je mag dit bestand niet veranderen. Bewaar het met 'Opslaan als' op een andere plek, zoals "
                 "Documenten.",
                 "You may not change this file. Save it with 'Save as' somewhere else, like Documents.")
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return t("De schijf is vol. Maak eerst wat ruimte vrij.", "The drive is full. Free up some space first.")
    if isinstance(e, OSError) and e.errno == errno.EROFS:
        return t("Op deze schijf kan niets bewaard worden (alleen lezen).",
                 "Nothing can be saved on this drive (read-only).")
    return str(e) or t("Er ging iets mis.", "Something went wrong.")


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
