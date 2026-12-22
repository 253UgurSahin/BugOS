"""Kleine muziekbestanden maken voor de tests van Muziek (tools/test_muziek.py), zonder ffmpeg of andere pakketten.

wav(...)   een echte WAV met een toon (Qt kan hem afspelen), met ID3- of LIST-INFO-gegevens
mp3(...)   een ID3v2-tag met een MPEG-kop en een Xing-kop (genoeg voor de gegevens en de duur; klinkt niet)
aac(...)   the frames of an .aac file (ADTS), not all of the same size, with something in them that looks like an mp3
flac(...)  fLaC met STREAMINFO, Vorbis-commentaar en een plaatje
opus(...)  Ogg Opus met OpusTags (de duur uit de laatste pagina)
m4a(...)   MP4-atomen: mvhd (duur) en ilst (gegevens, hoesje)
"""
from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c63f8cfc0f01f0005000201a5d9d2620000000049454e44ae426082")


def _syncsafe(n: int) -> bytes:
    return bytes(((n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F))


def id3(velden: dict[str, str], plaatje: bytes | None = None, versie: int = 3) -> bytes:
    """Een ID3v2.3 of 2.4-tag. velden: {'TIT2': 'Titel', ...}."""
    frames = b""
    for fid, waarde in velden.items():
        data = b"\x01" + "﻿".encode("utf-16-le") + waarde.encode("utf-16-le") if versie == 3 else \
            b"\x03" + waarde.encode("utf-8")
        frames += fid.encode() + (struct.pack(">I", len(data)) if versie == 3 else _syncsafe(len(data))) + b"\0\0" + data
    if plaatje:
        data = b"\x00image/png\x00\x03Voorkant\x00" + plaatje
        frames += b"APIC" + (struct.pack(">I", len(data)) if versie == 3 else _syncsafe(len(data))) + b"\0\0" + data
    frames += b"\0" * 64     # opvulling
    return b"ID3" + bytes((versie, 0, 0)) + _syncsafe(len(frames)) + frames


def wav(pad: Path, seconden: float = 1.0, velden: dict[str, str] | None = None, info: dict[str, str] | None = None,
        hz: int = 440) -> None:
    with wave.open(str(pad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * hz * i / 8000)))
                               for i in range(int(8000 * seconden))))
    extra = b""
    if velden:
        tag = id3(velden)
        extra += b"id3 " + struct.pack("<I", len(tag)) + tag + (b"\0" if len(tag) & 1 else b"")
    if info:
        stukken = b"INFO"
        for sid, waarde in info.items():
            data = waarde.encode() + b"\0"
            stukken += sid.encode() + struct.pack("<I", len(data)) + data + (b"\0" if len(data) & 1 else b"")
        extra += b"LIST" + struct.pack("<I", len(stukken)) + stukken
    if extra:
        data = bytearray(Path(pad).read_bytes()) + extra
        data[4:8] = struct.pack("<I", len(data) - 8)
        Path(pad).write_bytes(bytes(data))


def mp3(pad: Path, frames: int, velden: dict[str, str], plaatje: bytes | None = None, versie: int = 3) -> None:
    """MPEG-1 Layer III, 128 kbit/s, 44,1 kHz, stereo; een Xing-kop met het aantal frames (duur = frames x 1152 /
    44100)."""
    kop = bytes.fromhex("fffb9064")
    lengte = 417
    eerste = bytearray(kop + b"\0" * (lengte - 4))
    eerste[4 + 32:4 + 32 + 12] = b"Xing" + struct.pack(">I", 1) + struct.pack(">I", frames)
    rest = (kop + b"\0" * (lengte - 4)) * 3
    Path(pad).write_bytes(id3(velden, plaatje, versie) + bytes(eerste) + rest)


def aac(frames: int) -> bytes:
    """A bare .aac file of 44.1 kHz, so of frames x 1024 / 44100 seconds. It does not sound."""
    uit = b""
    for i in range(frames):
        data = bytes.fromhex("fffb9064") + b"\0" * (200 + 40 * (i % 10))
        size = 7 + len(data)
        uit += bytes((0xFF, 0xF1, 0x50, 0x80 | size >> 11, size >> 3 & 0xFF, (size & 7) << 5 | 0x1F, 0xFC)) + data
    return uit


def _vorbis_commentaar(velden: dict[str, str], plaatje: bytes | None = None) -> bytes:
    regels = [f"{k}={v}".encode() for k, v in velden.items()]
    if plaatje:
        import base64
        regels.append(b"METADATA_BLOCK_PICTURE=" + base64.b64encode(_flac_plaatje(plaatje)))
    leverancier = b"BugOS-test"
    return (struct.pack("<I", len(leverancier)) + leverancier + struct.pack("<I", len(regels))
            + b"".join(struct.pack("<I", len(r)) + r for r in regels))


def _flac_plaatje(data: bytes) -> bytes:
    mime = b"image/png"
    return (struct.pack(">I", 3) + struct.pack(">I", len(mime)) + mime + struct.pack(">I", 0)
            + struct.pack(">IIII", 1, 1, 32, 0) + struct.pack(">I", len(data)) + data)


def flac(pad: Path, seconden: float, velden: dict[str, str], plaatje: bytes | None = None) -> None:
    sr, samples = 44100, int(44100 * seconden)
    info = bytearray(34)
    info[10:13] = (sr << 4 | (1 << 1)).to_bytes(3, "big")   # samplerate, kanalen-1 = 1
    info[13:18] = ((15 << 36) | samples).to_bytes(5, "big")    # bits-1 = 15, aantal samples
    blokken = [(0, bytes(info)), (4, _vorbis_commentaar(velden))]
    if plaatje:
        blokken.append((6, _flac_plaatje(plaatje)))
    uit = b"fLaC"
    for i, (soort, data) in enumerate(blokken):
        laatste = 0x80 if i == len(blokken) - 1 else 0
        uit += bytes((laatste | soort,)) + len(data).to_bytes(3, "big") + data
    Path(pad).write_bytes(uit + b"\xff\xf8" + b"\0" * 32)


def _ogg_pagina(pakket: bytes, granule: int, volgnummer: int, soort: int = 0) -> bytes:
    segmenten = []
    rest = len(pakket)
    while rest >= 255:
        segmenten.append(255)
        rest -= 255
    segmenten.append(rest)
    return (b"OggS" + bytes((0, soort)) + struct.pack("<q", granule) + struct.pack("<I", 1234)
            + struct.pack("<I", volgnummer) + b"\0\0\0\0" + bytes((len(segmenten),)) + bytes(segmenten) + pakket)


def opus(pad: Path, seconden: float, velden: dict[str, str], plaatje: bytes | None = None) -> None:
    voor = 312
    kop = b"OpusHead" + bytes((1, 2)) + struct.pack("<H", voor) + struct.pack("<I", 48000) + b"\0\0\0"
    tags = b"OpusTags" + _vorbis_commentaar(velden, plaatje)
    eind = int(seconden * 48000) + voor
    Path(pad).write_bytes(_ogg_pagina(kop, 0, 0, 2) + _ogg_pagina(tags, 0, 1) + _ogg_pagina(b"\0" * 20, eind, 2, 4))


def _atoom(soort: bytes, inhoud: bytes) -> bytes:
    return struct.pack(">I", 8 + len(inhoud)) + soort + inhoud


def m4a(pad: Path, seconden: float, velden: dict[bytes, str], nummer: int = 0, plaatje: bytes | None = None) -> None:
    mvhd = _atoom(b"mvhd", b"\0\0\0\0" + struct.pack(">IIII", 0, 0, 1000, int(seconden * 1000)) + b"\0" * 80)
    items = b""
    for soort, waarde in velden.items():
        items += _atoom(soort, _atoom(b"data", struct.pack(">II", 1, 0) + waarde.encode()))
    if nummer:
        items += _atoom(b"trkn", _atoom(b"data", struct.pack(">II", 0, 0) + struct.pack(">HHHH", 0, nummer, 10, 0)))
    if plaatje:
        items += _atoom(b"covr", _atoom(b"data", struct.pack(">II", 14, 0) + plaatje))
    meta = _atoom(b"meta", b"\0\0\0\0" + _atoom(b"hdlr", b"\0" * 25) + _atoom(b"ilst", items))
    moov = _atoom(b"moov", mvhd + _atoom(b"udta", meta))
    Path(pad).write_bytes(_atoom(b"ftyp", b"M4A \0\0\0\0M4A mp42isom") + moov + _atoom(b"mdat", b"\0" * 16))
