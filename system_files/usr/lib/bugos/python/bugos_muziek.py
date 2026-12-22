"""De logica van BugOS Muziek (bugos-muziek), zonder venster: zo is het te testen.

- de gegevens van een nummer lezen (titel, artiest, album, nummer, jaar, duur, hoesje) uit mp3, flac, ogg, opus,
  m4a en wav, zonder extra pakketten;
- de bibliotheek: alle muziek in je mappen (standaard ~/Muziek), met een geheugen zodat het de volgende keer snel gaat;
- de wachtrij: wat hierna komt, shuffle, herhalen (alles of één), vorige (eerst terug naar het begin van het nummer).
"""
from __future__ import annotations

import base64
import json
import os
import random
import re
import struct
import time
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from bugos_base import t

MUZIEK_EXT = (".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".m4b", ".aac", ".wav", ".wma", ".aiff", ".aif",
              ".ape", ".wv", ".mka")
HOES_NAMEN = ("cover", "folder", "front", "album", "albumart", "albumartsmall")
MAX_KOP = 16 * 1024 * 1024      # zoveel lezen we hooguit om de gegevens (met hoesje) te vinden
INDEX_VERSIE = 3


def is_muziek(pad: str | os.PathLike) -> bool:
    return os.fspath(pad).lower().endswith(MUZIEK_EXT)


@dataclass
class Nummer:
    pad: str
    titel: str = ""
    artiest: str = ""
    album: str = ""
    albumartiest: str = ""
    nummer: int = 0          # het hoeveelste nummer op het album
    schijf: int = 0
    jaar: str = ""
    duur: float = 0.0        # seconden (0: onbekend)
    hoes: bool = False       # een plaatje in het bestand zelf
    mtime: float = 0.0
    grootte: int = 0

    @property
    def toon_titel(self) -> str:
        return self.titel or _naam_zonder_ext(self.pad)

    @property
    def toon_artiest(self) -> str:
        return self.artiest or self.albumartiest or t("Onbekende artiest", "Unknown artist")

    @property
    def toon_album(self) -> str:
        return self.album or t("Onbekend album", "Unknown album")

    @property
    def album_van(self) -> str:
        """Wiens album dit is: de albumartiest, anders de artiest (een verzamelalbum valt zo niet uit elkaar)."""
        return self.albumartiest or self.artiest


def _naam_zonder_ext(pad: str) -> str:
    naam = Path(pad).stem
    # '03 - Mijn liedje' of '03. Mijn liedje' -> 'Mijn liedje'
    return re.sub(r"^\s*\d{1,3}\s*[-._)]\s*", "", naam).strip() or naam


def _getal(tekst) -> int:
    """'3/12' -> 3, '03' -> 3, '' -> 0."""
    m = re.match(r"\s*(\d+)", str(tekst or ""))
    return int(m.group(1)) if m else 0


def _jaar(tekst) -> str:
    m = re.search(r"\d{4}", str(tekst or ""))
    return m.group(0) if m else ""


def tijd_tekst(seconden: float) -> str:
    """185 -> '3:05', 3723 -> '1:02:03'."""
    s = max(0, int(seconden + 0.5)) if seconden else 0
    u, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    return f"{u}:{m:02d}:{s:02d}" if u else f"{m}:{s:02d}"


def totaal_tekst(seconden: float) -> str:
    """Hoe lang een album duurt: '42 min', '1 u 5 min'."""
    minuten = max(1, int(seconden / 60 + 0.5)) if seconden > 0 else 0
    if minuten < 60:
        return t(f"{minuten} min", f"{minuten} min")
    u, m = divmod(minuten, 60)
    return t(f"{u} u {m} min", f"{u} h {m} min")


# ===================================================================================================== tags lezen

def _tekst_id3(data: bytes) -> str:
    if not data:
        return ""
    enc, rest = data[0], data[1:]
    try:
        if enc == 0:
            s = rest.decode("latin-1")
        elif enc == 1:
            s = rest.decode("utf-16")
        elif enc == 2:
            s = rest.decode("utf-16-be")
        else:
            s = rest.decode("utf-8", "replace")
    except UnicodeDecodeError:
        s = rest.decode("latin-1", "replace")
    # Meerdere waarden staan achter elkaar met een nul ertussen: de eerste is genoeg ('Artiest A' voor 'A\0B').
    return s.replace("﻿", "").split("\x00")[0].strip()


def _syncsafe(b: bytes) -> int:
    return (b[0] & 0x7F) << 21 | (b[1] & 0x7F) << 14 | (b[2] & 0x7F) << 7 | (b[3] & 0x7F)


def _plaatje_id3(data: bytes, v22: bool) -> bytes | None:
    """Een APIC/PIC-frame -> de bytes van het plaatje."""
    if len(data) < 4:
        return None
    enc = data[0]
    if v22:
        i = 4                         # 3 tekens soort (JPG/PNG)
    else:
        i = data.find(b"\x00", 1) + 1  # mime-type, met een nul erachter
        if i <= 0:
            return None
    i += 1                            # soort plaatje (3 = voorkant)
    # De beschrijving, met een nul (of twee bij UTF-16) erachter.
    if enc in (1, 2):
        j = i
        while j + 1 < len(data) and data[j:j + 2] != b"\x00\x00":
            j += 2
        i = j + 2
    else:
        j = data.find(b"\x00", i)
        i = (j + 1) if j >= 0 else i
    plaatje = data[i:]
    return plaatje if len(plaatje) > 16 else None


def _lees_id3(kop: bytes, n: Nummer, met_hoes: bool) -> tuple[int, bytes | None]:
    """ID3v2 bovenaan: de gegevens in n zetten. Geeft (lengte van de tag, plaatje of None)."""
    if len(kop) < 10 or kop[:3] != b"ID3":
        return 0, None
    versie, vlaggen = kop[3], kop[5]
    grootte = _syncsafe(kop[6:10]) + 10 + (10 if vlaggen & 0x10 else 0)
    data = kop[10:min(len(kop), grootte)]
    if vlaggen & 0x80 and versie < 4:
        data = data.replace(b"\xff\x00", b"\xff")    # 'unsynchronisation' over de hele tag
    i = 0
    if vlaggen & 0x40 and versie >= 3:              # een uitgebreide kop: overslaan
        i = (_syncsafe(data[:4]) if versie == 4 else struct.unpack(">I", data[:4])[0] + 4) if len(data) >= 4 else 0
    v22 = versie == 2
    plaatje = None
    namen = {"TIT2": "titel", "TT2": "titel", "TPE1": "artiest", "TP1": "artiest", "TALB": "album", "TAL": "album",
             "TPE2": "albumartiest", "TP2": "albumartiest", "TRCK": "nummer", "TRK": "nummer", "TPOS": "schijf",
             "TPA": "schijf", "TDRC": "jaar", "TYER": "jaar", "TYE": "jaar", "TDOR": "jaar", "TORY": "jaar"}
    while i < len(data):
        if v22:
            if i + 6 > len(data):
                break
            fid = data[i:i + 3].decode("latin-1", "replace")
            fgrootte = int.from_bytes(data[i + 3:i + 6], "big")
            i += 6
        else:
            if i + 10 > len(data):
                break
            fid = data[i:i + 4].decode("latin-1", "replace")
            fgrootte = _syncsafe(data[i + 4:i + 8]) if versie == 4 else struct.unpack(">I", data[i + 4:i + 8])[0]
            fvlag = data[i + 9]
            i += 10
        if not fid.strip("\x00") or not re.fullmatch(r"[A-Z0-9]{3,4}", fid):
            break                                     # opvulling: klaar
        inhoud = data[i:i + fgrootte]
        i += fgrootte
        if not v22 and versie == 4 and fvlag & 0x02:
            inhoud = inhoud.replace(b"\xff\x00", b"\xff")
        if not v22 and fvlag & 0x01 and versie == 4:   # 'data length indicator': 4 bytes ervoor
            inhoud = inhoud[4:]
        veld = namen.get(fid)
        if veld:
            waarde = _tekst_id3(inhoud)
            if veld in ("nummer", "schijf"):
                if not getattr(n, veld):
                    setattr(n, veld, _getal(waarde))
            elif veld == "jaar":
                if not n.jaar:
                    n.jaar = _jaar(waarde)
            elif not getattr(n, veld):
                setattr(n, veld, waarde)
        elif fid in ("APIC", "PIC") and plaatje is None:
            n.hoes = True
            if met_hoes:
                plaatje = _plaatje_id3(inhoud, v22)
    return grootte, plaatje


def _lees_id3v1(staart: bytes, n: Nummer) -> None:
    if len(staart) < 128 or staart[-128:-125] != b"TAG":
        return
    tag = staart[-128:]

    def veld(a: int, b: int) -> str:
        return tag[a:b].split(b"\x00")[0].decode("latin-1", "replace").strip()
    n.titel = n.titel or veld(3, 33)
    n.artiest = n.artiest or veld(33, 63)
    n.album = n.album or veld(63, 93)
    n.jaar = n.jaar or _jaar(veld(93, 97))
    if not n.nummer and tag[125] == 0 and tag[126]:
        n.nummer = tag[126]


# MPEG: bitrates (kbit/s) en samplerates per versie en laag.
_BITRATE = {
    (1, 1): [0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448],
    (1, 2): [0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384],
    (1, 3): [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    (2, 1): [0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256],
    (2, 2): [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
}
_BITRATE[(2, 3)] = _BITRATE[(2, 2)]
_SAMPLERATE = {1: [44100, 48000, 32000], 2: [22050, 24000, 16000], 25: [11025, 12000, 8000]}


def _mp3_duur(f, begin: int, grootte: int) -> float:
    """De duur van een mp3: uit de Xing/Info- of VBRI-kop (VBR), anders uit de bitrate (CBR)."""
    f.seek(begin)
    blok = f.read(64 * 1024)
    i = 0
    while True:
        i = blok.find(b"\xff", i)
        if i < 0 or i + 4 > len(blok):
            return 0.0
        h = int.from_bytes(blok[i:i + 4], "big")
        if (h >> 21) & 0x7FF == 0x7FF:
            vb, laag_b, br_i, sr_i = (h >> 19) & 3, (h >> 17) & 3, (h >> 12) & 15, (h >> 10) & 3
            if vb != 1 and laag_b != 0 and br_i not in (0, 15) and sr_i != 3:
                break
        i += 1
    versie = {3: 1, 2: 2, 0: 25}[vb]
    laag = 4 - laag_b
    kbps = _BITRATE[(1 if versie == 1 else 2, laag)][br_i]
    sr = _SAMPLERATE[versie][sr_i]
    mono = ((h >> 6) & 3) == 3
    per_frame = 384 if laag == 1 else (1152 if laag == 2 or versie == 1 else 576)
    # Xing/Info staat na de 'side info'.
    side = (17 if mono else 32) if versie == 1 else (9 if mono else 17)
    x = i + 4 + side
    if blok[x:x + 4] in (b"Xing", b"Info") and len(blok) >= x + 12:
        vlag = int.from_bytes(blok[x + 4:x + 8], "big")
        if vlag & 1:
            frames = int.from_bytes(blok[x + 8:x + 12], "big")
            return frames * per_frame / sr
    v = i + 4 + 32
    if blok[v:v + 4] == b"VBRI" and len(blok) >= v + 18:
        frames = int.from_bytes(blok[v + 14:v + 18], "big")
        return frames * per_frame / sr
    if kbps:
        return max(0, grootte - begin - i) * 8 / (kbps * 1000)
    return 0.0


_ADTS_RATE = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350)


def _aac_duur(f, begin: int, grootte: int) -> float:
    """The length of a bare .aac file (ADTS). Nothing in it says how long it is, so count its frames: 1024 samples each. Of a
    long recording only the first part is counted. 0: it is something else."""
    f.seek(begin)
    data = f.read(MAX_KOP)
    i = good = end = 0      # end: of the last frame
    duur = 0.0
    while i + 7 <= len(data):
        rate = data[i + 2] >> 2 & 15
        size = (data[i + 3] & 3) << 11 | data[i + 4] << 3 | data[i + 5] >> 5
        if data[i] == 0xFF and data[i + 1] & 0xF6 == 0xF0 and rate < len(_ADTS_RATE) and size > 7:
            duur += 1024 * ((data[i + 6] & 3) + 1) / _ADTS_RATE[rate]
            good += size
            i = end = i + size
        else:       # a recording can begin in the middle of a frame; one is at most 8 KB, so after 64 KB there are no more
            i = data.find(b"\xff", i + 1)
            if i < 0 or i - end > 64 * 1024:
                break
    return duur * (grootte - begin) / len(data) if 2 * good > len(data) else 0.0


def _vorbis_commentaar(data: bytes, n: Nummer, met_hoes: bool) -> bytes | None:
    """Vorbis-commentaar (FLAC, Ogg Vorbis, Opus): 'TITLE=...' enz."""
    plaatje = None
    try:
        lengte = struct.unpack_from("<I", data, 0)[0]
        i = 4 + lengte
        aantal = struct.unpack_from("<I", data, i)[0]
        i += 4
        for _ in range(min(aantal, 10000)):
            lengte = struct.unpack_from("<I", data, i)[0]
            i += 4
            regel = data[i:i + lengte]
            i += lengte
            sleutel, _, waarde_b = regel.partition(b"=")
            sleutel = sleutel.decode("ascii", "replace").upper()
            if sleutel == "METADATA_BLOCK_PICTURE":
                n.hoes = True
                if met_hoes and plaatje is None:
                    try:
                        plaatje = _flac_plaatje(base64.b64decode(waarde_b))
                    except ValueError:
                        pass
                continue
            waarde = waarde_b.decode("utf-8", "replace").strip()
            if sleutel == "TITLE" and not n.titel:
                n.titel = waarde
            elif sleutel == "ARTIST" and not n.artiest:
                n.artiest = waarde
            elif sleutel == "ALBUM" and not n.album:
                n.album = waarde
            elif sleutel in ("ALBUMARTIST", "ALBUM ARTIST") and not n.albumartiest:
                n.albumartiest = waarde
            elif sleutel == "TRACKNUMBER" and not n.nummer:
                n.nummer = _getal(waarde)
            elif sleutel == "DISCNUMBER" and not n.schijf:
                n.schijf = _getal(waarde)
            elif sleutel in ("DATE", "YEAR", "ORIGINALDATE") and not n.jaar:
                n.jaar = _jaar(waarde)
    except struct.error:
        pass
    return plaatje


def _flac_plaatje(blok: bytes) -> bytes | None:
    try:
        i = 4
        lengte = struct.unpack_from(">I", blok, i)[0]
        i += 4 + lengte
        lengte = struct.unpack_from(">I", blok, i)[0]
        i += 4 + lengte + 16
        lengte = struct.unpack_from(">I", blok, i)[0]
        return blok[i + 4:i + 4 + lengte] or None
    except struct.error:
        return None


def _lees_flac(f, n: Nummer, met_hoes: bool, begin: int = 0) -> bytes | None:
    f.seek(begin + 4)
    plaatje = None
    for _ in range(256):
        kop = f.read(4)
        if len(kop) < 4:
            break
        laatste, soort, lengte = kop[0] & 0x80, kop[0] & 0x7F, int.from_bytes(kop[1:4], "big")
        if soort == 0:
            info = f.read(lengte)
            if len(info) >= 18:
                sr = int.from_bytes(info[10:13], "big") >> 4
                samples = int.from_bytes(info[13:18], "big") & 0xFFFFFFFFF
                if sr:
                    n.duur = samples / sr
        elif soort == 4:
            plaatje = _vorbis_commentaar(f.read(lengte), n, met_hoes) or plaatje
        elif soort == 6:
            n.hoes = True
            if met_hoes and plaatje is None and lengte < MAX_KOP:
                plaatje = _flac_plaatje(f.read(lengte))
            else:
                f.seek(lengte, 1)
        else:
            f.seek(lengte, 1)
        if laatste:
            break
    return plaatje


def _ogg_pakketten(f, max_pakketten: int = 3):
    """De eerste pakketten van een Ogg-bestand (kop, commentaar), aan elkaar geplakt over de pagina's heen."""
    pakketten: list[bytes] = []
    huidig = b""
    gelezen = 0
    while len(pakketten) < max_pakketten and gelezen < MAX_KOP:
        kop = f.read(27)
        if len(kop) < 27 or kop[:4] != b"OggS":
            break
        segmenten = f.read(kop[26])
        for lengte in segmenten:
            huidig += f.read(lengte)
            gelezen += lengte
            if lengte < 255:
                pakketten.append(huidig)
                huidig = b""
                if len(pakketten) >= max_pakketten:
                    break
    return pakketten


def _ogg_laatste_granule(f, grootte: int) -> int:
    f.seek(max(0, grootte - 65536))
    staart = f.read(65536)
    i = staart.rfind(b"OggS")
    while i >= 0:
        if i + 14 <= len(staart):
            return struct.unpack_from("<q", staart, i + 6)[0]
        i = staart.rfind(b"OggS", 0, i)
    return 0


def _lees_ogg(f, n: Nummer, met_hoes: bool, grootte: int) -> bytes | None:
    pakketten = _ogg_pakketten(f)
    if len(pakketten) < 2:
        return None
    eerste, tweede = pakketten[0], pakketten[1]
    plaatje = None
    if eerste.startswith(b"OpusHead") and len(eerste) >= 12:
        voor = struct.unpack_from("<H", eerste, 10)[0]
        if tweede.startswith(b"OpusTags"):
            plaatje = _vorbis_commentaar(tweede[8:], n, met_hoes)
        g = _ogg_laatste_granule(f, grootte)
        n.duur = max(0, g - voor) / 48000 if g > 0 else 0
    elif eerste.startswith(b"\x01vorbis") and len(eerste) >= 16:
        sr = struct.unpack_from("<I", eerste, 12)[0]
        if tweede.startswith(b"\x03vorbis"):
            plaatje = _vorbis_commentaar(tweede[7:], n, met_hoes)
        g = _ogg_laatste_granule(f, grootte)
        n.duur = g / sr if sr and g > 0 else 0
    elif eerste.startswith(b"\x7fFLAC") and len(eerste) >= 13 + 38:
        info = eerste[13 + 4 + 4:]
        sr = int.from_bytes(info[10:13], "big") >> 4
        if len(pakketten) > 1:
            blok = pakketten[1]
            if blok and blok[0] & 0x7F == 4:
                plaatje = _vorbis_commentaar(blok[4:], n, met_hoes)
        g = _ogg_laatste_granule(f, grootte)
        n.duur = g / sr if sr and g > 0 else 0
    return plaatje


def _mp4_atomen(f, eind: int):
    while f.tell() + 8 <= eind:
        begin = f.tell()
        kop = f.read(8)
        if len(kop) < 8:
            return
        lengte, soort = struct.unpack(">I4s", kop)
        kop_len = 8
        if lengte == 1:
            lengte = struct.unpack(">Q", f.read(8))[0]
            kop_len = 16
        elif lengte == 0:
            lengte = eind - begin
        if lengte < kop_len or begin + lengte > eind + 8:
            return
        yield soort, begin + kop_len, begin + lengte
        f.seek(begin + lengte)


def _lees_mp4(f, n: Nummer, met_hoes: bool, grootte: int) -> bytes | None:
    plaatje = None
    namen = {b"\xa9nam": "titel", b"\xa9ART": "artiest", b"\xa9alb": "album", b"aART": "albumartiest",
             b"\xa9day": "jaar"}

    def zoek(eind: int, pad: list[bytes]):
        for soort, van, tot in _mp4_atomen(f, eind):
            if soort == pad[0]:
                if len(pad) == 1:
                    return van, tot
                f.seek(van + (4 if soort == b"meta" else 0))
                return zoek(tot, pad[1:])
        return None

    f.seek(0)
    moov = zoek(grootte, [b"moov"])
    if moov is None:
        return None
    f.seek(moov[0])
    mvhd = zoek(moov[1], [b"mvhd"])
    if mvhd is not None:
        f.seek(mvhd[0])
        d = f.read(32)
        if d and d[0] == 1 and len(d) >= 32:
            schaal, duur = struct.unpack_from(">IQ", d, 20)
        elif len(d) >= 20:
            schaal, duur = struct.unpack_from(">II", d, 12)
        else:
            schaal, duur = 0, 0
        if schaal:
            n.duur = duur / schaal
    f.seek(moov[0])
    ilst = zoek(moov[1], [b"udta", b"meta", b"ilst"])
    if ilst is None:
        return None
    f.seek(ilst[0])
    for soort, van, tot in list(_mp4_atomen(f, ilst[1])):
        f.seek(van)
        waarde = None
        for s2, v2, t2 in _mp4_atomen(f, tot):
            if s2 == b"data":
                f.seek(v2)
                if soort == b"covr":
                    n.hoes = True
                    if not met_hoes:
                        break
                waarde = f.read(min(t2 - v2, MAX_KOP))[8:]
                break
        if waarde is None:
            continue
        if soort in namen:
            veld = namen[soort]
            tekst = waarde.decode("utf-8", "replace").strip()
            if veld == "jaar":
                n.jaar = n.jaar or _jaar(tekst)
            elif not getattr(n, veld):
                setattr(n, veld, tekst)
        elif soort == b"trkn" and len(waarde) >= 4:
            n.nummer = n.nummer or struct.unpack_from(">H", waarde, 2)[0]
        elif soort == b"disk" and len(waarde) >= 4:
            n.schijf = n.schijf or struct.unpack_from(">H", waarde, 2)[0]
        elif soort == b"covr" and plaatje is None:
            plaatje = waarde or None
    return plaatje


def _lees_wav(f, n: Nummer, met_hoes: bool, grootte: int) -> bytes | None:
    f.seek(12)
    byterate = 0
    plaatje = None
    while f.tell() + 8 <= grootte:
        kop = f.read(8)
        if len(kop) < 8:
            break
        soort, lengte = kop[:4], struct.unpack("<I", kop[4:])[0]
        begin = f.tell()
        if soort == b"fmt " and lengte >= 16:
            byterate = struct.unpack_from("<I", f.read(16), 8)[0]
        elif soort == b"data":
            if byterate:
                n.duur = min(lengte, grootte - begin) / byterate
        elif soort in (b"id3 ", b"ID3 ") and lengte < MAX_KOP:
            _l, plaatje = _lees_id3(f.read(lengte), n, met_hoes)
        elif soort == b"LIST" and lengte < 1024 * 1024:
            data = f.read(lengte)
            if data[:4] == b"INFO":
                i = 4
                while i + 8 <= len(data):
                    sid, sl = data[i:i + 4], struct.unpack_from("<I", data, i + 4)[0]
                    waarde = data[i + 8:i + 8 + sl].split(b"\x00")[0].decode("utf-8", "replace").strip()
                    veld = {b"INAM": "titel", b"IART": "artiest", b"IPRD": "album"}.get(sid)
                    if veld and not getattr(n, veld):
                        setattr(n, veld, waarde)
                    elif sid == b"ITRK" and not n.nummer:
                        n.nummer = _getal(waarde)
                    elif sid == b"ICRD" and not n.jaar:
                        n.jaar = _jaar(waarde)
                    i += 8 + sl + (sl & 1)
        f.seek(begin + lengte + (lengte & 1))
    return plaatje


def lees(pad: str | os.PathLike, met_hoes: bool = False) -> tuple[Nummer, bytes | None]:
    """De gegevens van een muziekbestand (en het plaatje erin, als met_hoes). Gaat nooit mis: wat niet te lezen is,
    blijft leeg (de titel wordt dan de naam van het bestand)."""
    pad = os.fspath(pad)
    n = Nummer(pad=pad)
    plaatje = None
    try:
        st = os.stat(pad)
        n.mtime, n.grootte = st.st_mtime, st.st_size
        with open(pad, "rb") as f:
            kop = f.read(10)
            if kop[:3] == b"ID3":
                tag_len = _syncsafe(kop[6:10]) + 10 + (10 if kop[5] & 0x10 else 0)
                f.seek(0)
                tag_len, plaatje = _lees_id3(f.read(min(tag_len, MAX_KOP)), n, met_hoes)
                f.seek(tag_len)
                kop = f.read(10)
            else:
                tag_len = 0
            if kop[:4] == b"fLaC":
                plaatje = _lees_flac(f, n, met_hoes, tag_len) or plaatje
            elif kop[:4] == b"OggS":
                f.seek(tag_len)
                plaatje = _lees_ogg(f, n, met_hoes, st.st_size) or plaatje
            elif kop[4:8] == b"ftyp":
                plaatje = _lees_mp4(f, n, met_hoes, st.st_size) or plaatje
            elif kop[:4] == b"RIFF":
                f.seek(0)
                if f.read(12)[8:12] == b"WAVE":
                    plaatje = _lees_wav(f, n, met_hoes, st.st_size) or plaatje
            elif pad.lower().endswith((".mp3", ".mp2", ".aac")) or (len(kop) >= 2 and kop[0] == 0xFF
                                                                     and kop[1] & 0xE0 == 0xE0):
                aac = pad.lower().endswith(".aac") or (kop[:1] == b"\xff" and kop[1] & 0xF6 == 0xF0)
                n.duur = (_aac_duur if aac else _mp3_duur)(f, tag_len, st.st_size)
                if st.st_size >= 128:
                    f.seek(st.st_size - 128)
                    _lees_id3v1(f.read(128), n)
    except (OSError, ValueError, KeyError, IndexError, struct.error, RecursionError):
        pass
    for veld in ("titel", "artiest", "album", "albumartiest"):
        setattr(n, veld, getattr(n, veld).replace("\x00", "").strip())
    return n, plaatje


def within_reach(pad: str, folder: str = "") -> bool:
    """False: the drive with this song is not there (pulled out, or a network drive that is off). It leaves no folder, or an
    empty one: a mount point. A folder that was renamed or deleted, on a drive that is there, counts too: all its songs
    are gone. True also when only the song itself is gone. folder: the folder with music that has this song, otherwise the
    folder it is in. Not for the thread of a window: a drive may not answer (bugos_speler.Reader)."""
    try:
        with open(pad, "rb") as f:
            f.read(1)
        return True
    except OSError:
        pass
    try:
        with os.scandir(folder or os.path.dirname(pad)) as items:
            return next(items, None) is not None
    except OSError:
        return False


def hoes_naast(pad: str | os.PathLike) -> Path | None:
    """Een plaatje van het album in dezelfde map: cover.jpg, folder.png, Front.jpg..."""
    map_ = Path(pad).parent
    try:
        kandidaten = [p for p in map_.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
    except OSError:
        return None
    for naam in HOES_NAMEN:
        for p in kandidaten:
            if p.stem.lower() == naam:
                return p
    for p in kandidaten:
        if p.stem.lower().startswith(("albumart", "cover")):
            return p
    return None


def hoes(pad: str | os.PathLike) -> bytes | None:
    """Het plaatje van het album: uit het bestand zelf, anders een cover.jpg ernaast."""
    _n, plaatje = lees(pad, met_hoes=True)
    if plaatje:
        return plaatje
    naast = hoes_naast(pad)
    if naast is not None:
        try:
            return naast.read_bytes()
        except OSError:
            return None
    return None


# ===================================================================================================== bibliotheek

def zoeksleutel(tekst: str) -> str:
    """Zoeken zonder op hoofdletters en accenten te letten: 'Beyoncé' vind je met 'beyonce'."""
    tekst = unicodedata.normalize("NFKD", tekst.casefold())
    return "".join(c for c in tekst if not unicodedata.combining(c))


def sorteer_sleutel(tekst: str) -> str:
    """Op naam sorteren zoals mensen dat doen: 'The Beatles' bij de B."""
    s = zoeksleutel(tekst).strip()
    for lidwoord in ("the ", "de ", "het "):
        if s.startswith(lidwoord) and len(s) > len(lidwoord):
            return s[len(lidwoord):]
    return s


@dataclass
class Album:
    naam: str
    artiest: str
    nummers: list[Nummer] = field(default_factory=list)

    @property
    def sleutel(self) -> tuple[str, str]:
        return (self.naam.casefold(), self.artiest.casefold())

    @property
    def jaar(self) -> str:
        return min((n.jaar for n in self.nummers if n.jaar), default="")

    @property
    def duur(self) -> float:
        return sum(n.duur for n in self.nummers)

    @property
    def toon_naam(self) -> str:
        return self.naam or t("Onbekend album", "Unknown album")

    @property
    def toon_artiest(self) -> str:
        if self.artiest:
            return self.artiest
        artiesten = {n.artiest for n in self.nummers if n.artiest}
        if len(artiesten) > 1:
            return t("Verschillende artiesten", "Various artists")
        return next(iter(artiesten), t("Onbekende artiest", "Unknown artist"))


def album_volgorde(n: Nummer) -> tuple:
    return (n.schijf or 0, n.nummer or 9999, sorteer_sleutel(n.toon_titel), n.pad)


class Bibliotheek:
    """Alle muziek in de gekozen mappen. Het geheugen (index) staat in een JSON-bestand: alleen nieuwe of veranderde
    bestanden worden opnieuw gelezen."""

    def __init__(self, index: Path):
        self.index = Path(index)
        self.nummers: dict[str, Nummer] = {}
        self.lees_index()

    def lees_index(self) -> None:
        try:
            data = json.loads(self.index.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict) or data.get("versie") not in (2, INDEX_VERSIE):
            return
        velden = set(Nummer.__dataclass_fields__)
        for d in data.get("nummers", []):
            if isinstance(d, dict) and isinstance(d.get("pad"), str):
                if data["versie"] == 2 and d["pad"].lower().endswith(".aac"):
                    continue        # with a made-up length: read it again (B578)
                try:
                    self.nummers[d["pad"]] = Nummer(**{k: v for k, v in d.items() if k in velden})
                except TypeError:
                    continue

    def bewaar_index(self) -> None:
        try:
            self.index.parent.mkdir(parents=True, exist_ok=True)
            nieuw = self.index.with_suffix(".nieuw")
            # Plain ASCII (\u00e9): a file name that is not UTF-8 cannot be written any other way (B548).
            nieuw.write_text(json.dumps({"versie": INDEX_VERSIE, "nummers": [asdict(n) for n in self.nummers.values()]}),
                             encoding="utf-8")
            os.replace(nieuw, self.index)
        except OSError:
            pass

    @staticmethod
    def zoek_bestanden(mappen: Iterable[str | os.PathLike], stop: Callable[[], bool] | None = None) -> list[str]:
        uit = []
        gezien = set()
        for m in mappen:
            for wortel, submappen, bestanden in os.walk(m, followlinks=False):
                if stop is not None and stop():
                    return uit
                submappen[:] = sorted(d for d in submappen if not d.startswith("."))
                echt = os.path.realpath(wortel)
                if echt in gezien:
                    submappen[:] = []
                    continue
                gezien.add(echt)
                for b in sorted(bestanden):
                    if is_muziek(b) and not b.startswith("."):
                        uit.append(os.path.join(wortel, b))
        return uit

    def bijwerken(self, mappen: Iterable[str | os.PathLike], voortgang: Callable[[int, int], None] | None = None,
                  stop: Callable[[], bool] | None = None, found: Callable[[], None] | None = None) -> bool:
        """Kijk wat er in de mappen staat. Geeft True als er iets veranderd is. A long search keeps the songs of so far
        after 1, 3, 7, 15... seconds, and calls found(); it keeps them too when it is stopped (B565)."""
        paden = self.zoek_bestanden(mappen, stop)
        if stop is not None and stop():
            return False
        veranderd = False
        nieuw: dict[str, Nummer] = {}
        pause = 1       # each one longer than the last: showing a large collection takes time too
        keep_at = time.monotonic() + pause
        for i, pad in enumerate(paden):
            if stop is not None and stop():
                self.nummers = self.nummers | nieuw
                return veranderd
            if veranderd and time.monotonic() > keep_at:
                self.nummers = self.nummers | nieuw
                self.bewaar_index()
                if found is not None:
                    found()
                pause *= 2
                keep_at = time.monotonic() + pause
            oud = self.nummers.get(pad)
            try:
                st = os.stat(pad)
            except OSError:
                continue
            if oud is not None and oud.mtime == st.st_mtime and oud.grootte == st.st_size:
                nieuw[pad] = oud
            else:
                nieuw[pad], _p = lees(pad)
                veranderd = True
            if voortgang is not None:
                voortgang(i + 1, len(paden))
        if set(nieuw) != set(self.nummers):
            veranderd = True
        self.nummers = nieuw
        return veranderd

    def werk_bij(self, pad: str, duur: float) -> None:
        """De speler weet de duur beter (een mp3 zonder Xing-kop): onthouden. Not of an .aac file: Qt guesses there (B578)."""
        n = self.nummers.get(pad)
        if n is not None and n.duur and pad.lower().endswith(".aac"):
            return
        if n is not None and duur > 0 and abs(n.duur - duur) > 1:
            n.duur = duur

    # ------------------------------------------------------------------------------------------ indelen
    def alle(self) -> list[Nummer]:
        return sorted(self.nummers.values(), key=lambda n: (sorteer_sleutel(n.toon_titel), sorteer_sleutel(
            n.toon_artiest), n.pad))

    def albums(self) -> list[Album]:
        """De albums. Met een albumartiest: album + albumartiest. Zonder: album + map (zo valt een verzamelalbum niet
        uit elkaar in losse artiesten). Zonder albumnaam: elke map is een album, met de naam van de map."""
        per: dict[tuple[str, str], Album] = {}
        for n in self.nummers.values():
            map_ = os.path.dirname(n.pad)
            if n.album and n.albumartiest:
                sleutel = (n.album.casefold(), n.albumartiest.casefold())
            else:
                sleutel = (n.album.casefold(), "map:" + map_)
            a = per.get(sleutel)
            if a is None:
                a = per[sleutel] = Album(n.album or Path(map_).name, n.albumartiest)
            a.nummers.append(n)
        for a in per.values():
            a.nummers.sort(key=album_volgorde)
            if not a.artiest:
                artiesten = {n.artiest for n in a.nummers if n.artiest}
                a.artiest = next(iter(artiesten)) if len(artiesten) == 1 else ""
        return sorted(per.values(), key=lambda a: (sorteer_sleutel(a.toon_naam), sorteer_sleutel(a.toon_artiest)))

    def artiesten(self) -> list[tuple[str, list[Nummer]]]:
        per: dict[str, list[Nummer]] = {}
        namen: dict[str, str] = {}
        for n in self.nummers.values():
            naam = n.artiest or n.albumartiest
            sleutel = naam.casefold()
            namen.setdefault(sleutel, naam or t("Onbekende artiest", "Unknown artist"))
            per.setdefault(sleutel, []).append(n)
        uit = []
        for sleutel, nummers in per.items():
            nummers.sort(key=lambda n: (sorteer_sleutel(n.toon_album), album_volgorde(n)))
            uit.append((namen[sleutel], nummers))
        return sorted(uit, key=lambda a: (a[0] == t("Onbekende artiest", "Unknown artist"), sorteer_sleutel(a[0])))

    @staticmethod
    def zoek(nummers: Iterable[Nummer], tekst: str) -> list[Nummer]:
        woorden = zoeksleutel(tekst).split()
        if not woorden:
            return list(nummers)
        uit = []
        for n in nummers:
            alles = zoeksleutel(" ".join((n.toon_titel, n.artiest, n.album, n.albumartiest)))
            if all(w in alles for w in woorden):
                uit.append(n)
        return uit


# ===================================================================================================== wachtrij

HERHAAL = ("uit", "alles", "een")


class Wachtrij:
    """Wat er speelt en wat erna komt.

    items: de nummers (paden) in de volgorde waarin je ze koos. volgorde: in welke volgorde ze spelen (bij shuffle
    door elkaar, met het huidige nummer vooraan). pos: waar we zijn in volgorde (-1: niets)."""

    def __init__(self, rnd: random.Random | None = None):
        self.items: list[str] = []
        self.volgorde: list[int] = []
        self.pos = -1
        self.shuffle = False
        self.herhaal = "uit"
        self.rnd = rnd or random.Random()

    # ------------------------------------------------------------------------------------------ kijken
    @property
    def huidig(self) -> str | None:
        if 0 <= self.pos < len(self.volgorde):
            return self.items[self.volgorde[self.pos]]
        return None

    @property
    def huidig_index(self) -> int:
        """Het huidige nummer als plek in items (-1: niets)."""
        return self.volgorde[self.pos] if 0 <= self.pos < len(self.volgorde) else -1

    def komend(self) -> list[int]:
        """De plekken in items die hierna komen, in afspeelvolgorde."""
        return self.volgorde[self.pos + 1:] if self.pos >= 0 else list(self.volgorde)

    def __len__(self) -> int:
        return len(self.items)

    # ------------------------------------------------------------------------------------------ vullen
    def speel(self, paden: list[str], begin: int = 0) -> str | None:
        """Een nieuwe lijst, vanaf nummer begin (bij shuffle: begin eerst, de rest door elkaar)."""
        self.items = list(paden)
        if not self.items:
            self.volgorde, self.pos = [], -1
            return None
        begin = max(0, min(begin, len(self.items) - 1))
        self._maak_volgorde(begin)
        return self.huidig

    def _maak_volgorde(self, eerst: int) -> None:
        rest = [i for i in range(len(self.items)) if i != eerst]
        if self.shuffle:
            self.rnd.shuffle(rest)
            self.volgorde = [eerst] + rest
            self.pos = 0
        else:
            self.volgorde = list(range(len(self.items)))
            self.pos = eerst

    def voeg_toe(self, paden: list[str], hierna: bool = False) -> None:
        """Achteraan de wachtrij, of meteen na het huidige nummer ('Hierna afspelen')."""
        if not paden:
            return
        begin = len(self.items)
        self.items.extend(paden)
        nieuw = list(range(begin, begin + len(paden)))
        if self.pos < 0:
            self.volgorde.extend(nieuw)
            return
        if hierna:
            self.volgorde[self.pos + 1:self.pos + 1] = nieuw
        else:
            self.volgorde.extend(nieuw)

    def verwijder(self, item: int) -> bool:
        """Haal items[item] eruit. Geeft True als dat het nummer was dat speelde."""
        if not 0 <= item < len(self.items):
            return False
        was_huidig = item == self.huidig_index
        plek = self.volgorde.index(item)
        del self.items[item]
        del self.volgorde[plek]
        self.volgorde = [i - 1 if i > item else i for i in self.volgorde]
        if plek < self.pos or (plek == self.pos and self.pos >= len(self.volgorde)):
            self.pos -= 1
        if not self.volgorde:
            self.pos = -1
        return was_huidig

    def wis(self) -> None:
        self.items, self.volgorde, self.pos = [], [], -1

    def ga_naar(self, item: int) -> str | None:
        """Speel items[item] (een dubbelklik in de wachtrij)."""
        if 0 <= item < len(self.items):
            self.pos = self.volgorde.index(item)
        return self.huidig

    # ------------------------------------------------------------------------------------------ bladeren
    def volgende(self, vanzelf: bool = False) -> str | None:
        """Het volgende nummer. vanzelf: het vorige is afgelopen (dan telt 'herhaal één'). None: klaar."""
        if not self.volgorde:
            return None
        if vanzelf and self.herhaal == "een":
            return self.huidig
        if self.pos + 1 < len(self.volgorde):
            self.pos += 1
            return self.huidig
        if self.herhaal in ("alles", "een"):
            if self.shuffle and len(self.volgorde) > 1:
                # Een nieuwe ronde door elkaar, maar niet twee keer hetzelfde nummer achter elkaar.
                laatste = self.volgorde[-1]
                nieuw = list(range(len(self.items)))
                self.rnd.shuffle(nieuw)
                if nieuw[0] == laatste:
                    nieuw[0], nieuw[-1] = nieuw[-1], nieuw[0]
                self.volgorde = nieuw
            self.pos = 0
            return self.huidig
        return None

    def vorige(self, positie_ms: int = 0) -> str | None:
        """Terug. Ben je al meer dan 3 seconden in het nummer, dan eerst naar het begin ervan (zoals overal)."""
        if not self.volgorde:
            return None
        if positie_ms > 3000 or self.pos <= 0 and self.herhaal == "uit":
            self.pos = max(self.pos, 0)
            return self.huidig
        if self.pos > 0:
            self.pos -= 1
        else:
            self.pos = len(self.volgorde) - 1
        return self.huidig

    def zet_shuffle(self, aan: bool) -> None:
        if aan == self.shuffle:
            return
        self.shuffle = aan
        if not self.items:
            return
        huidig = self.huidig_index
        if huidig < 0:
            self.volgorde = list(range(len(self.items)))
            if aan:
                self.rnd.shuffle(self.volgorde)
            return
        if aan:
            # Wat al gespeeld is blijft vooraan; wat nog komt gaat door elkaar.
            rest = self.volgorde[self.pos + 1:]
            self.rnd.shuffle(rest)
            self.volgorde = self.volgorde[:self.pos + 1] + rest
        else:
            self.volgorde = list(range(len(self.items)))
            self.pos = huidig

    def volgende_herhaal(self) -> str:
        self.herhaal = HERHAAL[(HERHAAL.index(self.herhaal) + 1) % len(HERHAAL)]
        return self.herhaal

    # ------------------------------------------------------------------------------------------ onthouden
    def naar_dict(self) -> dict:
        return {"items": self.items, "volgorde": self.volgorde, "pos": self.pos, "shuffle": self.shuffle,
                "herhaal": self.herhaal}

    @classmethod
    def uit_dict(cls, d: dict, bestaat: Callable[[str], bool] = os.path.isfile) -> Wachtrij:
        w = cls()
        if not isinstance(d, dict):
            return w
        w.shuffle = d.get("shuffle") is True
        w.herhaal = d.get("herhaal") if d.get("herhaal") in HERHAAL else "uit"
        items = d.get("items")
        volgorde = d.get("volgorde")
        pos = d.get("pos")
        if not (isinstance(items, list) and all(isinstance(p, str) for p in items) and isinstance(volgorde, list)
                and sorted(volgorde) == list(range(len(items))) and type(pos) is int):
            return w
        huidig = items[volgorde[pos]] if 0 <= pos < len(volgorde) else None
        # Wat er niet meer is, valt weg.
        weg = {i for i, p in enumerate(items) if not bestaat(p)}
        nieuw_nr = {}
        for i in range(len(items)):
            if i not in weg:
                nieuw_nr[i] = len(nieuw_nr)
        w.items = [p for i, p in enumerate(items) if i not in weg]
        w.volgorde = [nieuw_nr[i] for i in volgorde if i not in weg]
        if huidig is not None and huidig in w.items:
            w.pos = w.volgorde.index(w.items.index(huidig)) if w.items.count(huidig) == 1 else min(pos, len(w.volgorde) - 1)
        else:
            w.pos = min(max(pos, 0), len(w.volgorde) - 1) if w.volgorde else -1
        return w


# ===================================================================================================== instellingen

STANDAARD = {"volume": 70, "shuffle": False, "herhaal": "uit", "mappen": [], "positie": 0,
             "radio": []}   # radio: 'My stations' (see bugos_music_lists.Station.to_dict)


def lees_json(pad: Path) -> dict:
    try:
        data = json.loads(Path(pad).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def bewaar_json(pad: Path, data: dict) -> bool:
    """False: not saved (a full disk)."""
    try:
        pad.parent.mkdir(parents=True, exist_ok=True)
        nieuw = pad.with_suffix(".nieuw")
        nieuw.write_text(json.dumps(data), encoding="utf-8")   # plain ASCII: see bewaar_index
        os.replace(nieuw, pad)
        return True
    except OSError:
        return False


def lees_instellingen(pad: Path) -> dict:
    data = lees_json(pad)
    uit = {}
    for k, v in STANDAARD.items():
        w = data.get(k)
        uit[k] = w if type(w) is type(v) else v
    uit["volume"] = max(0, min(100, uit["volume"]))
    if uit["herhaal"] not in HERHAAL:
        uit["herhaal"] = "uit"
    uit["mappen"] = [m for m in uit["mappen"] if isinstance(m, str) and m]
    if "wachtrij" in data:
        uit["wachtrij"] = data["wachtrij"]
    return uit

