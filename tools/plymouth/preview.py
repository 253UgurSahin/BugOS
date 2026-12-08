#!/usr/bin/env python3
"""Laat het BugOS-opstartscherm zien zonder te herstarten: plaatjes van elk scherm, op elke schermmaat.

    QT_QPA_PLATFORM=offscreen python3 tools/plymouth/preview.py uit/          alle schermen, alle maten
    QT_QPA_PLATFORM=offscreen python3 tools/plymouth/preview.py uit/ 1366x768 2560x1600@2

Elke maat is BREEDTExHOOGTE, met @2 erachter voor een HiDPI-scherm (Plymouth tekent dan op de helft en vergroot
alles twee keer, zoals op een laptop met een scherm van meer dan 192 dpi).

Dit is een NABOOTSING: de plaatjes van het thema op de plekken die tools/plymouth/twostep.py uitrekent met de
formules van Plymouth zelf. De Engelse zin van systemd en de naam van de toetsenbordindeling tekent Plymouth zelf
met een systeemletter; hier staat een gewone schreefloze letter in de plaats. Het echte beeld (Plymouth in een
virtuele computer, met een versleutelde schijf) maakt tools/plymouth/echt.sh.
"""

from __future__ import annotations

import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent
REPO = HIER.parent.parent
sys.path.insert(0, str(HIER))

import twostep  # noqa: E402

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QPainter  # noqa: E402

THEMA = REPO / "system_files" / "usr" / "share" / "plymouth" / "themes" / "bugos"
MATEN = ["1366x768", "2560x1440", "2560x1600@2", "1920x1080", "800x600"]
# Wat systemd-cryptsetup echt vraagt (Engels, vaste tekst van systemd; de schijfnaam verschilt per computer).
SYSTEMD_ZIN = "Please enter passphrase for disk Samsung SSD 980 1TB (luks-5c2b9f1e-7d43-4a8e-9b1a-2f6c0d8e4b11):"
# De zin van systemd: Font=Sans 11 -> 11 punt bij 96 dpi = 14,7 pixels; de regel is ongeveer 20 hoog.
LABEL_PX = 11 * 96 / 72
LABEL_HOOGTE = 20


def _label_font(px: float, vet: bool = False) -> QFont:
    f = QFont("Noto Sans")
    f.setStyleHint(QFont.StyleHint.SansSerif)
    f.setPixelSize(round(px))
    f.setBold(vet)
    return f


def _plaatje(thema: twostep.Thema, naam: str) -> QImage:
    return QImage(str(thema.map / naam))


def _teken(p: QPainter, thema: twostep.Thema, naam: str, vak: twostep.Vak) -> None:
    p.drawImage(QPointF(vak.x, vak.y), _plaatje(thema, naam))


def _keymap_maat(thema: twostep.Thema) -> tuple[int, int]:
    """Het toetsenbord-blok zoals ply-keymap-icon.c het meet: keyboard.png + 10 + de naam ('us', ~36 breed in
    Fedora's keymap-render.png, die 50 hoog is)."""
    kb, kh = thema.maat("keyboard.png")
    if not kb:
        return 0, 0
    return kb + twostep.KEYMAP_TUSSENRUIMTE + 36, max(kh, 50)


def scherm(thema: twostep.Thema, breedte: int, hoogte: int, stand: str, beeld: int = 24) -> QImage:
    """Eén scherm in logische pixels. stand: opstarten | wachtwoord | wachtwoord-3 | capslock | bijwerken."""
    img = QImage(breedte, hoogte, QImage.Format.Format_ARGB32_Premultiplied)
    kleur = twostep.als_long(thema.two_step("BackgroundStartColor"), 0)
    img.fill(QColor(f"#{kleur:06x}"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    if stand in ("opstarten", "bijwerken"):
        plek = twostep.gewone_stand(thema, breedte, hoogte)
        if "header" in plek:
            _teken(p, thema, "header-image.png", plek["header"])
        if stand == "opstarten" and "throbber" in plek:
            reeks = thema.reeks("throbber-")
            _teken(p, thema, reeks[beeld % len(reeks)], plek["throbber"])
        if stand == "bijwerken":
            # [updates]: voortgangsbalk op de plek van de bolletjes, 'xx% complete' eronder, titel en ondertitel.
            bb = int(thema.two_step("ProgressBarWidth") or 400)
            bh = int(thema.two_step("ProgressBarHeight") or 5)
            v = thema.getal("ProgressBarVerticalAlignment", thema.getal("VerticalAlignment", 0.5))
            x, y = int(0.5 * (breedte - bb)), int(v * (hoogte - bh))
            p.fillRect(x, y, bb, bh, QColor(f"#{twostep.als_long(thema.two_step('ProgressBarBackgroundColor'), 0):06x}"))
            p.fillRect(x, y, int(bb * 0.42), bh,
                       QColor(f"#{twostep.als_long(thema.two_step('ProgressBarForegroundColor'), 0):06x}"))
            f = _label_font(LABEL_PX)
            p.setFont(f)
            p.setPen(QColor("white"))
            p.drawText(QRectF(0, y + bh + 10, breedte, LABEL_HOOGTE), Qt.AlignmentFlag.AlignHCenter, "42% complete")
            titel, onder = thema.instellingen["updates"]["Title"], thema.instellingen["updates"]["SubTitle"]
            tf = _label_font(16 * 96 / 72)
            th, sh = 28, LABEL_HOOGTE
            ty = int((hoogte - th - 2 * sh) * thema.getal("TitleVerticalAlignment", 0.5))
            p.setFont(tf)
            p.drawText(QRectF(0, ty, breedte, th), Qt.AlignmentFlag.AlignHCenter, titel)
            p.setFont(f)
            p.drawText(QRectF(0, ty + th + sh, breedte, sh), Qt.AlignmentFlag.AlignHCenter, onder)
    else:
        km_b, km_h = _keymap_maat(thema)
        plek = twostep.wachtwoord_stand(thema, breedte, hoogte, LABEL_HOOGTE, km_b, km_h)
        if thema.maat("box.png")[0]:
            _teken(p, thema, "box.png", plek["box"])
        _teken(p, thema, "entry.png", plek["entry"])
        aantal = 0 if stand == "wachtwoord" else 3
        for vak in twostep.bolletjes(thema, plek["entry"], aantal):
            _teken(p, thema, "bullet.png", vak)
        # De zin van systemd: wit, gecentreerd, direct onder box.png.
        p.setFont(_label_font(LABEL_PX))
        p.setPen(QColor("white"))
        lab = plek["label"]
        p.drawText(QRectF(lab.x, lab.y, lab.b, lab.h), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                   SYSTEMD_ZIN)
        if "toetsenbord" in plek:
            tb = plek["toetsenbord"]
            kb, kh = thema.maat("keyboard.png")
            p.drawImage(QPointF(tb.x, tb.y + (tb.h - kh) // 2), _plaatje(thema, "keyboard.png"))
            f = _label_font(24, vet=True)
            p.setFont(f)
            p.setPen(QColor(192, 192, 192, 200))
            p.drawText(QPointF(tb.x + kb + twostep.KEYMAP_TUSSENRUIMTE,
                               tb.y + tb.h / 2 + QFontMetricsF(f).capHeight() / 2), "us")
        if stand == "capslock" and "capslock" in plek:
            _teken(p, thema, "capslock.png", plek["capslock"])
        # lock.png als laatste, net als on_draw.
        _teken(p, thema, "lock.png", plek["lock"])
    p.end()
    return img


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    uit = Path(sys.argv[1])
    uit.mkdir(parents=True, exist_ok=True)
    maten = sys.argv[2:] or MATEN
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841
    thema = twostep.Thema.laad(THEMA)
    for maat in maten:
        schaal = 2 if maat.endswith("@2") else 1
        b, h = (int(d) for d in maat.split("@")[0].split("x"))
        for stand in ("opstarten", "wachtwoord", "wachtwoord-3", "capslock", "bijwerken"):
            img = scherm(thema, b // schaal, h // schaal, stand)
            if schaal != 1:
                # Plymouth vergroot de logische pixels zelf (ply_pixel_buffer met device scale 2).
                img = img.scaled(b, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            naam = f"{stand}-{maat.replace('@', 'at')}.png"
            img.save(str(uit / naam))
            print(uit / naam)
    return 0


if __name__ == "__main__":
    sys.exit(main())
