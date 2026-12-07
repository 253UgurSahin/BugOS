"""De logica achter Foto's (bugos-fotos): welke foto's er in een map staan, in welke volgorde, en een foto draaien
zonder hem slechter te maken. Zonder Qt, zodat het te testen is.

Draaien van een JPEG: een JPEG opnieuw opslaan maakt hem (een beetje) slechter en kost de gegevens van de camera
(datum, plaats). Daarom zet Foto's alleen het 'zo staat hij'-getal (EXIF Orientation) anders: de foto zelf blijft
precies hetzelfde. Elk programma van nu (ook Windows en telefoons) leest dat getal.
"""
from __future__ import annotations

import os
import re
import stat
import struct
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from bugos_base import t

# Wat Foto's opent (als Qt het kan lezen; zie bugos-fotos). Geen .svg of .ico: dat zijn geen foto's.
EXTENSIES = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif",
             ".avif", ".jxl", ".tga", ".ppm", ".pgm", ".pbm", ".pnm"}
JPEG = {".jpg", ".jpeg", ".jpe", ".jfif"}


# ===================================================================================================== de map

def _natuurlijk(naam: str) -> list:
    """Zoals Verkenner sorteert: 'foto 2' voor 'foto 10', hoofdletters tellen niet."""
    return [(0, int(d), "") if d.isdigit() else (1, 0, d) for d in re.split(r"(\d+)", naam.casefold()) if d]


def natuurlijke_sleutel(pad: Path) -> tuple:
    return (_natuurlijk(pad.name), pad.name)


def is_foto(pad: Path, extensies: set[str] | None = None) -> bool:
    return pad.suffix.lower() in (extensies or EXTENSIES)


def fotos_in_map(map_: Path, extensies: set[str] | None = None) -> list[Path]:
    """De foto's in een map, op naam (zoals in Bestanden). Geen verborgen bestanden, geen mappen."""
    try:
        items = list(os.scandir(map_))
    except OSError:
        return []
    uit = []
    for e in items:
        if e.name.startswith("."):
            continue
        try:
            if not e.is_file():
                continue
        except OSError:
            continue
        p = Path(e.path)
        if is_foto(p, extensies):
            uit.append(p)
    return sorted(uit, key=natuurlijke_sleutel)


def plek_in(lijst: list[Path], pad: Path) -> int:
    """Waar deze foto in de lijst staat (-1: niet)."""
    try:
        return lijst.index(pad)
    except ValueError:
        pass
    echt = os.path.realpath(pad)
    for i, p in enumerate(lijst):
        if os.path.realpath(p) == echt:
            return i
    return -1


def na_weghalen(lijst: list[Path], weg: int) -> int:
    """Welke foto je ziet nadat foto nummer 'weg' weg is: de volgende, of (de laatste weg) de vorige. -1: geen meer."""
    over = len(lijst) - 1
    if over <= 0:
        return -1
    return min(weg, over - 1)


# ===================================================================================================== EXIF

@dataclass
class Exif:
    orientatie: int | None = None          # 1..8; None: staat er niet in
    orientatie_plek: int | None = None     # waar in het bestand de waarde staat (om hem te veranderen)
    datum: str = ""                        # 'JJJJ:MM:DD UU:MM:SS' (wanneer de foto gemaakt is)
    camera: str = ""
    heeft_exif: bool = False
    extra: dict = field(default_factory=dict)


def _segmenten(data: bytes):
    """De stukken van een JPEG tot het beeld begint: (soort, begin van de inhoud, lengte van de inhoud)."""
    if not data.startswith(b"\xff\xd8"):
        return
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            return
        soort = data[i + 1]
        if soort == 0xFF:          # opvulling
            i += 1
            continue
        if soort in (0xD8, 0x01) or 0xD0 <= soort <= 0xD7:
            i += 2
            continue
        if soort in (0xDA, 0xD9):  # het beeld zelf (of het einde): daarna geen kopstukken meer
            return
        lengte = struct.unpack(">H", data[i + 2:i + 4])[0]
        if lengte < 2 or i + 2 + lengte > len(data):
            return
        yield soort, i + 4, lengte - 2
        i += 2 + lengte


def _lees_ifd(data: bytes, tiff: int, plek: int, orde: str, uit: dict, plekken: dict) -> int | None:
    """Lees één lijst (IFD) van de TIFF-kop in EXIF. Geeft de plek van de volgende lijst."""
    if plek <= 0 or tiff + plek + 2 > len(data):
        return None
    aantal = struct.unpack(orde + "H", data[tiff + plek:tiff + plek + 2])[0]
    for n in range(min(aantal, 512)):
        e = tiff + plek + 2 + 12 * n
        if e + 12 > len(data):
            break
        tag, soort, tal = struct.unpack(orde + "HHI", data[e:e + 8])
        waarde_plek = e + 8
        if soort == 3 and tal >= 1:                     # SHORT
            uit[tag] = struct.unpack(orde + "H", data[waarde_plek:waarde_plek + 2])[0]
            plekken[tag] = waarde_plek
        elif soort == 4 and tal >= 1:                   # LONG
            uit[tag] = struct.unpack(orde + "I", data[waarde_plek:waarde_plek + 4])[0]
        elif soort == 2:                                # ASCII
            if tal <= 4:
                ruw = data[waarde_plek:waarde_plek + tal]
            else:
                begin = tiff + struct.unpack(orde + "I", data[waarde_plek:waarde_plek + 4])[0]
                ruw = data[begin:begin + min(tal, 256)]
            uit[tag] = ruw.split(b"\x00")[0].decode("latin-1", "replace").strip()
    volgende = tiff + plek + 2 + 12 * aantal
    if volgende + 4 > len(data):
        return None
    return struct.unpack(orde + "I", data[volgende:volgende + 4])[0]


def lees_exif(data: bytes) -> Exif:
    """De EXIF van een JPEG (alleen wat Foto's nodig heeft). Kapotte EXIF: zo veel als er te lezen is."""
    uit = Exif()
    for soort, begin, _lengte in _segmenten(data):
        if soort != 0xE1 or data[begin:begin + 6] != b"Exif\x00\x00":
            continue
        tiff = begin + 6
        kop = data[tiff:tiff + 8]
        if len(kop) < 8 or kop[:2] not in (b"II", b"MM"):
            continue
        orde = "<" if kop[:2] == b"II" else ">"
        uit.heeft_exif = True
        tags: dict = {}
        plekken: dict = {}
        try:
            ifd0 = struct.unpack(orde + "I", kop[4:8])[0]
            _lees_ifd(data, tiff, ifd0, orde, tags, plekken)
            if 0x8769 in tags:                           # de lijst met de gegevens van de camera
                _lees_ifd(data, tiff, tags[0x8769], orde, tags, {})
        except struct.error:
            pass
        o = tags.get(0x0112)
        if isinstance(o, int) and 1 <= o <= 8:
            uit.orientatie = o
            uit.orientatie_plek = plekken.get(0x0112)
        uit.datum = str(tags.get(0x9003) or tags.get(0x0132) or "")
        merk, model = str(tags.get(0x010F, "")), str(tags.get(0x0110, ""))
        uit.camera = model if merk and model.lower().startswith(merk.split()[0].lower()) else f"{merk} {model}".strip()
        uit.extra = {"orde": orde}
        break
    return uit


# Orientatie als (kwartslagen rechtsom, gespiegeld): eerst spiegelen (links-rechts), dan draaien.
_NAAR_DRAAI = {1: (0, False), 2: (0, True), 3: (2, False), 4: (2, True),
               5: (3, True), 6: (1, False), 7: (1, True), 8: (3, False)}
_VAN_DRAAI = {v: k for k, v in _NAAR_DRAAI.items()}


def draai_orientatie(orientatie: int | None, kwartslagen: int) -> int:
    """Het nieuwe EXIF-getal als je de foto zoals je hem ziet nog 'kwartslagen' keer rechtsom draait (-1: linksom)."""
    r, m = _NAAR_DRAAI.get(orientatie or 1, (0, False))
    return _VAN_DRAAI[((r + kwartslagen) % 4, m)]


def _exif_met_orientatie(orientatie: int) -> bytes:
    """Een klein EXIF-stuk met alleen het 'zo staat hij'-getal (voor een JPEG die nog geen EXIF had)."""
    tiff = b"MM\x00\x2a" + struct.pack(">I", 8) + struct.pack(">H", 1) \
        + struct.pack(">HHIHH", 0x0112, 3, 1, orientatie, 0) + struct.pack(">I", 0)
    inhoud = b"Exif\x00\x00" + tiff
    return b"\xff\xe1" + struct.pack(">H", len(inhoud) + 2) + inhoud


def met_orientatie(data: bytes, orientatie: int) -> bytes | None:
    """De JPEG met een ander 'zo staat hij'-getal; het beeld zelf blijft precies hetzelfde. None: dat kan zo niet
    (geen JPEG, of wel EXIF maar zonder dat getal): dan moet de foto echt gedraaid opgeslagen worden."""
    if not data.startswith(b"\xff\xd8") or not 1 <= orientatie <= 8:
        return None
    exif = lees_exif(data)
    if exif.orientatie_plek is not None:
        orde = exif.extra.get("orde", ">")
        p = exif.orientatie_plek
        return data[:p] + struct.pack(orde + "H", orientatie) + data[p + 2:]
    if exif.heeft_exif:
        return None
    # Geen EXIF: een nieuw stukje erin, na het JFIF-stuk als dat er is (zo willen de regels het).
    plek = 2
    for soort, begin, lengte in _segmenten(data):
        if soort == 0xE0:
            plek = begin + lengte
        break
    return data[:plek] + _exif_met_orientatie(orientatie) + data[plek:]


def schrijf_veilig(pad: Path, data: bytes) -> None:
    """Eerst ernaast, dan in één keer op zijn plek; de rechten blijven. OSError: de oude foto is nog heel."""
    echt = Path(os.path.realpath(pad))
    oud = echt.stat()
    fd, tijdelijk = tempfile.mkstemp(prefix=f".{echt.name}.", suffix=".bugos-bezig", dir=echt.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tijdelijk, stat.S_IMODE(oud.st_mode))
        os.replace(tijdelijk, echt)
    except BaseException:
        try:
            os.unlink(tijdelijk)
        except OSError:
            pass
        raise


# ===================================================================================================== zoom

ZOOM_MIN, ZOOM_MAX = 0.02, 32.0
ZOOM_STAPPEN = (0.05, 0.1, 0.15, 0.2, 0.25, 0.33, 0.5, 0.67, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0,
                16.0, 24.0, 32.0)


def passend(beeld_b: int, beeld_h: int, vak_b: int, vak_h: int, groter_mag: bool = False) -> float:
    """De zoom waarbij de hele foto in het vak past. Kleine foto's worden niet opgeblazen (zoals Windows)."""
    if beeld_b <= 0 or beeld_h <= 0 or vak_b <= 0 or vak_h <= 0:
        return 1.0
    z = min(vak_b / beeld_b, vak_h / beeld_h)
    return z if groter_mag else min(1.0, z)


def volgende_zoom(nu: float, erin: bool) -> float:
    """De volgende vaste stap (in of uit) vanaf de zoom van nu."""
    if erin:
        for z in ZOOM_STAPPEN:
            if z > nu * 1.001:
                return z
        return ZOOM_MAX
    for z in reversed(ZOOM_STAPPEN):
        if z < nu * 0.999:
            return z
    return max(ZOOM_MIN, min(nu, ZOOM_STAPPEN[0]))


# ===================================================================================================== tekst

def grootte_tekst(n: int) -> str:
    if n < 1024:
        return t(f"{n} bytes", f"{n} bytes")
    for eenheid in ("KB", "MB", "GB"):
        n /= 1024
        if n < 1024 or eenheid == "GB":
            tekst = f"{n:.1f}" if n < 100 else f"{n:.0f}"
            return (tekst.replace(".", ",") if t("nl", "en") == "nl" else tekst) + f" {eenheid}"
    return ""


def exif_datum(datum: str) -> tuple[int, int, int, int, int] | None:
    """'2024:07:21 14:03:09' -> (2024, 7, 21, 14, 3). None als het geen geldige datum is."""
    m = re.match(r"^(\d{4})[:-](\d{2})[:-](\d{2})[ T](\d{2}):(\d{2})", datum or "")
    if not m:
        return None
    j, mnd, d, u, mi = (int(x) for x in m.groups())
    if j < 1900 or not 1 <= mnd <= 12 or not 1 <= d <= 31 or u > 23 or mi > 59:
        return None
    return j, mnd, d, u, mi
