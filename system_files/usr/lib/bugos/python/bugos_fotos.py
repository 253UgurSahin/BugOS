"""De logica achter Foto's (bugos-fotos): welke foto's er in een map staan, in welke volgorde, en een foto draaien
zonder hem slechter te maken. Without windows, so that it can be tested.

Draaien van een JPEG: een JPEG opnieuw opslaan maakt hem (een beetje) slechter en kost de gegevens van de camera
(datum, plaats). Daarom zet Foto's alleen het 'zo staat hij'-getal (EXIF Orientation) anders: de foto zelf blijft
precies hetzelfde. Elk programma van nu (ook Windows en telefoons) leest dat getal.
A scan (TIFF) holds the same number in the same kind of list, so it is turned in the same way.
"""
from __future__ import annotations

import errno
import os
import re
import stat
import struct
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import bugos_files_silent as silent
from bugos_base import fit_name, t, temp_beside

# Wat Foto's opent (als Qt het kan lezen; zie bugos-fotos). Geen .svg of .ico: dat zijn geen foto's.
EXTENSIES = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif",
             ".avif", ".jxl", ".tga", ".ppm", ".pgm", ".pbm", ".pnm"}
JPEG = {".jpg", ".jpeg", ".jpe", ".jfif"}
TIFF = {".tif", ".tiff"}


# ===================================================================================================== de map

def by_name(paths: Iterable[Path]) -> list[Path]:
    """In the order in which Files shows them (bugos_files_tegels.Sorteerder): by the rules of your language, so É comes with
    the E, and 'photo 2' before 'photo 10'."""
    from PySide6.QtCore import QCollator, QLocale, Qt
    order = QCollator()
    if order.locale().language() == QLocale.Language.C:   # no language set: Qt would put 10 before 2
        order.setLocale(QLocale(QLocale.Language.English))
    order.setNumericMode(True)
    order.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    return sorted(sorted(paths), key=lambda p: order.sortKey(p.name))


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
            if not (silent.is_file(e.path) if e.is_symlink() else e.is_file()):   # (a shortcut to a network drive that is off)
                continue
        except OSError:
            continue
        p = Path(e.path)
        if is_foto(p, extensies):
            uit.append(p)
    return by_name(uit)


def plek_in(lijst: list[Path], pad: Path) -> int:
    """Waar deze foto in de lijst staat (-1: niet)."""
    try:
        return lijst.index(pad)
    except ValueError:
        pass
    echt = silent.real(pad)
    for i, p in enumerate(lijst):
        if silent.real(p) == echt:
            return i
    return -1


def what_opens(pad: Path, extensies: set[str] | None = None) -> tuple[Path | None, list[Path]]:
    """The photo that you open here and all photos of its folder. For a folder: the first one in it (None: there is none).
    OSError: there is nothing here."""
    soort = os.stat(pad).st_mode
    if stat.S_ISDIR(soort):
        lijst = fotos_in_map(pad, extensies)
        return lijst[0] if lijst else None, lijst
    if not stat.S_ISREG(soort):
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), str(pad))
    lijst = fotos_in_map(pad.parent, extensies)
    return pad, lijst if plek_in(lijst, pad) >= 0 else [*lijst, pad]   # een foto met een vreemde naam (zonder .jpg): toch laten zien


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


def _tiff_stukken(data: bytes):
    """The TIFF blocks with what is known about a photo, as (begin, end): the EXIF in a JPEG, or the whole file of a TIFF."""
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        yield 0, len(data)
    for soort, begin, lengte in _segmenten(data):
        if soort == 0xE1 and data[begin:begin + 6] == b"Exif\x00\x00":
            yield begin + 6, begin + lengte


def lees_exif(data: bytes) -> Exif:
    """De EXIF van een JPEG of TIFF (alleen wat Foto's nodig heeft). Kapotte EXIF: zo veel als er te lezen is."""
    uit = Exif()
    for tiff, einde in _tiff_stukken(data):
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
        uit.extra = {"orde": orde, "stuk": (tiff, einde)}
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


def _getal_erbij(tiff: bytes, orde: str, orientatie: int) -> bytes | None:
    """A TIFF block whose first list has no orientation, with a copy of that list at the end that does. Everything else stays
    where it is, so all that the lists point at is still right. None: the list cannot be read."""
    try:
        begin = struct.unpack(orde + "I", tiff[4:8])[0]
        einde = begin + 2 + 12 * struct.unpack(orde + "H", tiff[begin:begin + 2])[0]
    except struct.error:
        return None
    if begin < 8 or einde + 4 > len(tiff):
        return None
    regels = [tiff[p:p + 12] for p in range(begin + 2, einde, 12)]
    regels = [r for r in regels if struct.unpack(orde + "H", r[:2])[0] != 0x0112]
    regels.append(struct.pack(orde + "HHIHH", 0x0112, 3, 1, orientatie, 0))
    regels.sort(key=lambda r: struct.unpack(orde + "H", r[:2]))
    vol = tiff + b"\x00" * (len(tiff) % 2)
    return tiff[:4] + struct.pack(orde + "I", len(vol)) + vol[8:] + struct.pack(orde + "H", len(regels)) + b"".join(regels) \
        + tiff[einde:einde + 4]


def met_orientatie(data: bytes, orientatie: int) -> bytes | None:
    """De JPEG of TIFF met een ander 'zo staat hij'-getal; het beeld zelf blijft precies hetzelfde. None: dat kan zo niet
    (iets anders, of een lijst die kapot of vol is): dan moet de foto echt gedraaid opgeslagen worden."""
    exif = lees_exif(data)
    if not (data.startswith(b"\xff\xd8") or exif.heeft_exif) or not 1 <= orientatie <= 8:
        return None
    if exif.orientatie_plek is not None:
        orde = exif.extra.get("orde", ">")
        p = exif.orientatie_plek
        return data[:p] + struct.pack(orde + "H", orientatie) + data[p + 2:]
    if exif.heeft_exif:
        begin, einde = exif.extra["stuk"]
        nieuw = _getal_erbij(data[begin:einde], exif.extra["orde"], orientatie)
        if nieuw is None or begin == 0:
            return nieuw
        lengte = len(nieuw) + 8               # (the block, 'Exif' and two zeros, and the length itself)
        return data[:begin - 8] + struct.pack(">H", lengte) + data[begin - 6:begin] + nieuw + data[einde:] if lengte <= 0xFFFF else None
    # Geen EXIF: een nieuw stukje erin, na het JFIF-stuk als dat er is (zo willen de regels het).
    plek = 2
    for soort, begin, lengte in _segmenten(data):
        if soort == 0xE0:
            plek = begin + lengte
        break
    return data[:plek] + _exif_met_orientatie(orientatie) + data[plek:]


def moving_png(path: Path) -> bool:
    """A PNG that moves (APNG): it says so (acTL) before its first picture (IDAT). Qt reads and writes only that one."""
    with open(path, "rb") as f:
        if f.read(8) != b"\x89PNG\r\n\x1a\n":
            return False
        while len(head := f.read(8)) == 8:
            length, kind = struct.unpack(">I4s", head)
            if kind in (b"acTL", b"IDAT"):
                return kind == b"acTL"
            f.seek(length + 4, os.SEEK_CUR)
    return False


def _webp_parts(data: bytes) -> list[tuple[bytes, bytes]]:
    """The parts of a WebP file: (kind, contents)."""
    parts, at = [], 12
    while data[:4] + data[8:12] == b"RIFFWEBP" and at + 8 <= len(data):
        length = struct.unpack("<I", data[at + 4:at + 8])[0]
        parts.append((data[at:at + 4], data[at + 8:at + 8 + length]))
        at += 8 + length + length % 2
    return parts


def webp_with_exif(new: bytes, old: bytes, width: int, height: int) -> bytes:
    """A newly saved WebP with the EXIF of the old one (when it was taken, the camera), upright: Qt leaves it out."""
    exif = dict(_webp_parts(old)).get(b"EXIF", b"")
    parts = _webp_parts(new)
    if not exif or not parts:
        return new
    known = lees_exif(exif.removeprefix(b"Exif\x00\x00"))
    if known.orientatie_plek is not None:
        at = len(exif) - known.extra["stuk"][1] + known.orientatie_plek
        exif = exif[:at] + struct.pack(known.extra["orde"] + "H", 1) + exif[at + 2:]
    kind, first = parts[0]
    flags = parts.pop(0)[1][0] if kind == b"VP8X" else 0x10 if kind == b"VP8L" and first[4] & 0x10 else 0      # (0x10: see-through)
    size = struct.pack("<I", width - 1)[:3] + struct.pack("<I", height - 1)[:3]
    parts = [(b"VP8X", bytes([flags | 0x08, 0, 0, 0]) + size), *parts, (b"EXIF", exif)]
    body = b"".join(kind + struct.pack("<I", len(c)) + c + b"\x00" * (len(c) % 2) for kind, c in parts)
    return b"RIFF" + struct.pack("<I", 4 + len(body)) + b"WEBP" + body


def schrijf_veilig(pad: Path, data: bytes) -> None:
    """Eerst ernaast, dan in één keer op zijn plek; de rechten blijven. OSError: de oude foto is nog heel."""
    echt = Path(os.path.realpath(pad))
    oud = echt.stat()
    fd, tijdelijk = temp_beside(echt)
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


def write_new(path: Path, data: bytes) -> None:
    """A file that is not there yet, whole or not at all. OSError: there is nothing left of it."""
    f = open(path, "xb")   # noqa: SIM115 - (when it is there already, it is not ours to remove)
    try:
        with f:
            f.write(data)
    except BaseException:
        path.unlink(missing_ok=True)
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
        return t("1 byte", "1 byte") if n == 1 else t("{n} bytes", "{n} bytes").format(n=n)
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


# ===================================================================================================== cropping
# A crop is a rectangle (x, y, width, height) in pixels of the photo as you see it (after its EXIF orientation).

# The shapes you can pick while cropping: key, Dutch, English, width / height (None: free, 0: the photo's own).
CROP_RATIOS = (
    ("vrij", "Vrij", "Free", None),
    ("origineel", "Origineel", "Original", 0),
    ("vierkant", "Vierkant", "Square", 1.0),
    ("4:3", "4:3", "4:3", 4 / 3),
    ("3:2", "3:2", "3:2", 3 / 2),
    ("16:9", "16:9", "16:9", 16 / 9),
)
CROP_MINIMUM = 16   # pixels: a crop never gets smaller than this


def crop_ratio(key: str, width: int, height: int, portrait: bool = False) -> float | None:
    """The width / height a crop shape stands for. 'portrait' turns 4:3 into 3:4 (for a photo standing up)."""
    for k, _nl, _en, r in CROP_RATIOS:
        if k == key:
            if r == 0:
                return width / height if width > 0 and height > 0 else None
            if r is not None and portrait and r != 1.0:
                return 1 / r
            return r
    return None


def crop_for_ratio(width: int, height: int, ratio: float | None, inside: tuple | None = None) -> tuple:
    """The largest crop with this shape, centred (in 'inside', a crop, or else the whole photo)."""
    x, y, w, h = inside if inside is not None else (0, 0, width, height)
    if not ratio:
        return (x, y, w, h)
    if w / h > ratio:
        nw, nh = h * ratio, h
    else:
        nw, nh = w, w / ratio
    return (x + (w - nw) / 2, y + (h - nh) / 2, nw, nh)


def drag_crop(rect: tuple, handle: str, dx: float, dy: float, bounds: tuple, ratio: float | None = None,
              minimum: float = CROP_MINIMUM) -> tuple:
    """Move a crop, or drag one of its edges or corners. handle: 'move', or the edges it holds: 't', 'b', 'l', 'r',
    'tl', 'tr', 'bl', 'br'. It always stays inside the photo (bounds = width, height); with a ratio it keeps its shape
    (the opposite corner or edge stays put)."""
    x, y, w, h = rect
    full_w, full_h = bounds
    if handle == "move":
        return (min(max(0.0, x + dx), full_w - w), min(max(0.0, y + dy), full_h - h), w, h)
    left, top, right, bottom = x, y, x + w, y + h
    if "l" in handle:
        left = min(max(0.0, left + dx), right - minimum)
    if "r" in handle:
        right = max(min(full_w, right + dx), left + minimum)
    if "t" in handle:
        top = min(max(0.0, top + dy), bottom - minimum)
    if "b" in handle:
        bottom = max(min(full_h, bottom + dy), top + minimum)
    if not ratio:
        return (left, top, right - left, bottom - top)
    # Keep the shape: the opposite side (or the middle of it) is the anchor.
    anchor_x = right if "l" in handle else left if "r" in handle else x + w / 2
    anchor_y = bottom if "t" in handle else top if "b" in handle else y + h / 2
    nw, nh = right - left, bottom - top
    if handle in ("t", "b"):
        nw = nh * ratio
    elif handle in ("l", "r") or abs(nw - w) >= abs(nh - h) * ratio:   # a corner: the side you moved most decides
        nh = nw / ratio
    else:
        nw = nh * ratio
    room_w = anchor_x if "l" in handle else full_w - anchor_x if "r" in handle else 2 * min(anchor_x, full_w - anchor_x)
    room_h = anchor_y if "t" in handle else full_h - anchor_y if "b" in handle else 2 * min(anchor_y, full_h - anchor_y)
    scale = min(1.0, room_w / nw, room_h / nh)
    nw, nh = nw * scale, nh * scale
    grow = max(1.0, minimum / nw, minimum / nh)
    if nw * grow <= room_w and nh * grow <= room_h:
        nw, nh = nw * grow, nh * grow
    left = anchor_x - nw if "l" in handle else anchor_x if "r" in handle else anchor_x - nw / 2
    top = anchor_y - nh if "t" in handle else anchor_y if "b" in handle else anchor_y - nh / 2
    return (left, top, nw, nh)


def crop_pixels(rect: tuple, bounds: tuple) -> tuple[int, int, int, int]:
    """The crop in whole pixels, inside the photo."""
    full_w, full_h = bounds
    x = max(0, min(full_w - 1, round(rect[0])))
    y = max(0, min(full_h - 1, round(rect[1])))
    w = max(1, min(full_w - x, round(rect[2])))
    h = max(1, min(full_h - y, round(rect[3])))
    return x, y, w, h


def cropped_name(path: Path) -> Path:
    """'Holiday.jpg' -> 'Holiday (cropped).jpg' next to it, or '(cropped 2)' and so on when that is taken."""
    word = t("bijgesneden", "cropped")
    stem = re.sub(rf" \({re.escape(word)}( \d+)?\)$", "", path.stem)
    for n in range(1, 10000):
        candidate = path.with_name(fit_name(stem, path.suffix, f" ({word})" if n == 1 else f" ({word} {n})"))
        if not candidate.exists():
            return candidate
    raise FileExistsError(path)


def camera_details(data: bytes) -> dict:
    """What is worth keeping from the EXIF of a JPEG when it is saved anew: when it was taken and the camera. Not the
    GPS position and not the small preview picture inside (that would still show the part you cut off)."""
    found: dict = {}
    for kind, begin, _length in _segmenten(data):
        if kind != 0xE1 or data[begin:begin + 6] != b"Exif\x00\x00":
            continue
        tiff = begin + 6
        head = data[tiff:tiff + 8]
        if len(head) < 8 or head[:2] not in (b"II", b"MM"):
            continue
        order = "<" if head[:2] == b"II" else ">"
        tags: dict = {}
        try:
            _lees_ifd(data, tiff, struct.unpack(order + "I", head[4:8])[0], order, tags, {})
            if 0x8769 in tags:
                _lees_ifd(data, tiff, tags[0x8769], order, tags, {})
        except struct.error:
            pass
        for tag, key in ((0x010F, "make"), (0x0110, "model"), (0x9003, "taken")):
            if isinstance(tags.get(tag), str) and tags[tag]:
                found[key] = tags[tag][:120]
        break
    return found


def _ifd_bytes(entries: list, start: int) -> bytes:
    """One TIFF list (big-endian) at 'start': entries are (tag, type, count, value bytes)."""
    data_start = start + 2 + 12 * len(entries) + 4
    head, data = struct.pack(">H", len(entries)), b""
    for tag, kind, count, value in sorted(entries):
        if len(value) <= 4:
            head += struct.pack(">HHI", tag, kind, count) + value.ljust(4, b"\x00")
        else:
            head += struct.pack(">HHII", tag, kind, count, data_start + len(data))
            data += value + (b"\x00" if len(value) % 2 else b"")
    return head + struct.pack(">I", 0) + data


def small_exif(details: dict) -> bytes:
    """A small, fresh EXIF block (APP1) with the date, the camera and 'upright' (orientation 1)."""
    def ascii_(text: str) -> bytes:
        return text.encode("latin-1", "replace") + b"\x00"
    ifd0 = [(0x0112, 3, 1, struct.pack(">H", 1))]
    for tag, key in ((0x010F, "make"), (0x0110, "model")):
        if details.get(key):
            v = ascii_(details[key])
            ifd0.append((tag, 2, len(v), v))
    sub = []
    if details.get("taken"):
        v = ascii_(details["taken"])
        sub.append((0x9003, 2, len(v), v))
    if sub:
        ifd0.append((0x8769, 4, 1, struct.pack(">I", 0)))
        first = _ifd_bytes(ifd0, 8)
        ifd0[-1] = (0x8769, 4, 1, struct.pack(">I", 8 + len(first)))
        first = _ifd_bytes(ifd0, 8)
        tiff = b"MM\x00\x2a" + struct.pack(">I", 8) + first + _ifd_bytes(sub, 8 + len(first))
    else:
        tiff = b"MM\x00\x2a" + struct.pack(">I", 8) + _ifd_bytes(ifd0, 8)
    body = b"Exif\x00\x00" + tiff
    return b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body


def with_camera_details(jpeg: bytes, details: dict) -> bytes:
    """A newly saved JPEG (it has no EXIF) with the date and camera of the original put back in."""
    if not details or not jpeg.startswith(b"\xff\xd8") or lees_exif(jpeg).heeft_exif:
        return jpeg
    at = 2
    for kind, begin, length in _segmenten(jpeg):
        if kind == 0xE0:
            at = begin + length
        break
    return jpeg[:at] + small_exif(details) + jpeg[at:]
