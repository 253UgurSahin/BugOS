#!/usr/bin/env python3
"""A preview sheet of the BugOS cursors: every drawn cursor on white, on the BugOS dark grey and on OLED black,
at 24 and 48 pixels, plus the frames of the busy ring. Reads what tools/cursors/make.py draws (no install needed).

    QT_QPA_PLATFORM=offscreen python3 tools/cursors/preview.py out.png
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "design"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter  # noqa: E402

import make  # noqa: E402
from tokens import KLEUREN  # noqa: E402

BACKGROUNDS = (("light", KLEUREN["licht"]["vlak"], KLEUREN["licht"]["tekst2"]),
               ("dark", KLEUREN["donker"]["vlak"], KLEUREN["donker"]["tekst2"]),
               ("OLED black", "#000000", KLEUREN["donker"]["tekst2"]))


def main(out: str) -> int:
    _app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841
    names = list(make.CURSORS)
    cel, kol = 92, 11
    rijen = (len(names) + kol - 1) // kol
    blok = rijen * cel + 40
    strip = 120
    img = QImage(kol * cel + 40, len(BACKGROUNDS) * blok + strip * len(BACKGROUNDS), QImage.Format.Format_ARGB32)
    img.fill(QColor("#808080"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    f = QFont("Inter")
    f.setPixelSize(11)
    p.setFont(f)
    y0 = 0
    for titel, achter, tekst in BACKGROUNDS:
        p.fillRect(0, y0, img.width(), blok + strip, QColor(achter))
        p.setPen(QColor(tekst))
        p.drawText(12, y0 + 22, f"{titel}: 48 px (and 24 px, bottom right of each cell); red dot = hot spot")
        for i, name in enumerate(names):
            x, y = 20 + (i % kol) * cel, y0 + 36 + (i // kol) * cel
            tekst_svg = make.frames(name)[0]
            groot = make.render(tekst_svg, 48)
            p.drawImage(x, y, groot)
            hx, hy = make.CURSORS[name][1]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FF2D55"))
            p.drawEllipse(QRectF(x + hx * 48 / 32 - 1.5, y + hy * 48 / 32 - 1.5, 3, 3))
            p.drawImage(x + 54, y + 30, make.render(tekst_svg, 24))
            p.setPen(QColor(tekst))
            p.drawText(QRectF(x - 6, y + 58, cel - 4, 14), Qt.AlignmentFlag.AlignLeft, name)
        # the busy ring, every frame, at 48 px
        ys = y0 + blok
        p.drawText(12, ys + 12, f"wait: {make.FRAMES} frames, {make.DELAY} ms each")
        for fr, tekst_svg in enumerate(make.frames("wait")):
            p.drawImage(12 + fr * 52, ys + 20, make.render(tekst_svg, 48))
        for fr, tekst_svg in enumerate(make.frames("progress")[:10]):
            p.drawImage(12 + fr * 52, ys + 70, make.render(tekst_svg, 48))
        y0 += blok + strip
    p.end()
    img.save(out)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "cursors-preview.png"))
