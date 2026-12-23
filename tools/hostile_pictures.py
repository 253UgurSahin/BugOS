"""Small pictures that ask for a lot of work or memory (B637), for test_pictures.py, test_files.py, test_fotos.py and the like."""
from __future__ import annotations

import struct
import tempfile
import zlib
from pathlib import Path

from PySide6.QtGui import QImage, QImageWriter

END = b"\xff\xd9"


def svg(shapes: int = 10**9) -> bytes:
    """A drawing of 2 kB with this many shapes (a power of ten): ten times the one before, and so on."""
    levels = len(str(shapes)) - 1
    parts = "".join(f'<g id="a{i}">' + f'<use xlink:href="#a{i - 1}"/>' * 10 + "</g>" for i in range(1, levels + 1))
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="100" height="100"><defs><g id="a0">'
            f'<rect width="50" height="50" fill="red"/></g>{parts}</defs><use xlink:href="#a{levels}"/></svg>').encode()


def svg_with(file: Path, style: bool = False) -> bytes:
    """A drawing with the picture (or the style) from another file. Qt opens that file, and waits for ever when it is a pipe."""
    return ((f'<?xml-stylesheet type="text/css" href="{file}"?>' if style else "")
            + '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="100" height="100">'
            + ("" if style else f'<image xlink:href="{file}" width="90" height="90"/>') + "</svg>").encode()


def pdf() -> bytes:
    """A page of 300 x 300 with nothing on it."""
    return (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
            b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")


def eps() -> bytes:
    """A program that never ends: for an EPS, Qt starts ghostscript (when the plug-in for it is there) and waits."""
    return b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 100 100\n{} loop\n"


def jpeg(scans: int, side: int = 7900, before: bytes = b"", after: bytes = END) -> bytes:
    """A photo of side x side that comes in bit by bit, in this many scans: each goes over all its pixels. At 7900 x 7900 that
    takes some 60 ms each time, and 94 bytes. before: in front of the last scans; after: behind them."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "small.jpg"
        small = QImage(64, 64, QImage.Format.Format_Grayscale8)
        small.fill(90)
        writer = QImageWriter(str(path), b"jpeg")
        writer.setProgressiveScanWrite(True)
        writer.write(small)
        data = path.read_bytes()
    at = data.index(b"\xff\xc2") + 5   # the height and the width
    data = data[:at] + side.to_bytes(2) * 2 + data[at + 4:data.rindex(END)]
    # One code, of one bit: "nothing new in the next 16384 blocks, and in this many more" (14 bits).
    table = b"\xff\xc4\x00\x14\x10\x01" + bytes(15) + b"\xe0"
    bits = ("0" + "1" * 14) * (((side + 7) // 8) ** 2 // 32767 + 1)
    bits += "1" * (-len(bits) % 8)
    scan = b"\xff\xda\x00\x08\x01\x01\x00\x01\x3f\x10" + int(bits, 2).to_bytes(len(bits) // 8).replace(b"\xff", b"\xff\x00")
    return data + table + before + scan * (scans - data.count(b"\xff\xda")) + after


def tiff(rows: int = 8000) -> bytes:
    """A picture of 8 pixels wide, 1 MB. Each of its rows is the same piece of the file: 200,000 empty blocks, and then the 8 pixels.
    That is some 2 ms for each row."""
    packer = zlib.compressobj(9, zlib.DEFLATED, -15)
    row = b"\x80" * 8
    piece = b"\x78\x9c" + b"\0\0\0\xff\xff" * 199_000 + packer.compress(row) + packer.flush() + zlib.adler32(row).to_bytes(4)
    lists = 8 + 2 + 12 * 10 + 4   # (behind the ten fields: where each row is, and how long)
    fields = ((256, 8), (257, rows), (258, 8), (259, 8), (262, 1), (273, lists), (277, 1), (278, 1), (279, lists + 4 * rows), (284, 1))
    return (b"II*\0" + struct.pack("<IH", 8, 10)
            + b"".join(struct.pack("<HHII", field, 4, rows if field in (273, 279) else 1, value) for field, value in fields) + bytes(4)
            + struct.pack("<I", lists + 8 * rows) * rows + struct.pack("<I", len(piece)) * rows + piece)


def png(texts: int = 100) -> bytes:
    """A picture of 64 x 64 with this many texts of almost 8 MB (Qt reads no larger ones), each 8 kB in the file. They take some
    24 MB of memory each, as soon as you ask how large the picture is."""
    def part(kind: bytes, data: bytes) -> bytes:
        return len(data).to_bytes(4) + kind + data + zlib.crc32(kind + data).to_bytes(4)
    packed = zlib.compress(b" " * 7_900_000)
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 0, 0, 0, 0))
            + b"".join(part(b"zTXt", b"%d\0\0" % n + packed) for n in range(texts))
            + part(b"IDAT", zlib.compress(bytes(65 * 64))) + part(b"IEND", b""))


def gif(frames: int = 3, delay: int = 50, again: int | None = 0) -> bytes:
    """Not hostile: a film of 16 x 16 that is red, green, blue, red... delay: how long each frame stays (ms). again: how many times it
    starts again (0: always, None: it does not)."""
    data = b"GIF89a" + struct.pack("<HHBBB", 16, 16, 0xF1, 0, 0) + bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0])
    if again is not None:
        data += b"\x21\xff\x0bNETSCAPE2.0\x03\x01" + struct.pack("<HB", again, 0)
    for frame in range(frames):
        codes = [4, frame % 3, frame % 3] * 128 + [5]   # (not packed: codes of 3 bits, and a new table for every two pixels)
        pixels = sum(code << 3 * n for n, code in enumerate(codes)).to_bytes((len(codes) * 3 + 7) // 8, "little")
        data += b"\x21\xf9\x04\x04" + struct.pack("<HBB", delay // 10, 0, 0) + b"\x2c" + struct.pack("<HHHHB", 0, 0, 16, 16, 0) + b"\x02"
        data += b"".join(bytes([len(some)]) + some for at in range(0, len(pixels), 255) if (some := pixels[at:at + 255])) + b"\0"
    return data + b";"
