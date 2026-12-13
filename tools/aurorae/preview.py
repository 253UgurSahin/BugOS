#!/usr/bin/env python3
"""Draw the BugOS title bars the way KWin's Aurorae puts them together, without KWin.

It reads the files in system_files/usr/share/aurorae/themes/<theme>/ and lays the nine frame parts out like KSvg's
FrameSvg (corners at their own size, edges and centre stretched), then puts the app icon (the menu button 'M' on the
left, kwinrc ButtonsOnLeft=M), the title text and the buttons where Aurorae puts them (rc keys TitleEdge*,
TitleBorder*, Button*, Padding*). The app icon is painted like Aurorae v2 does without a menu.svg: QIcon.paint in the
button's rectangle (ButtonWidthMenu x ButtonHeight), centred. Used by tools/test_aurorae.py and to make screenshots.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/aurorae/preview.py out.png
"""

from __future__ import annotations

import configparser
import re
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

REPO = Path(__file__).resolve().parents[2]
THEMES = REPO / "system_files" / "usr" / "share" / "aurorae" / "themes"
PARTS = ("topleft", "top", "topright", "left", "center", "right", "bottomleft", "bottom", "bottomright")
APP_ICONS = REPO / "system_files" / "usr" / "share" / "icons" / "BugOS" / "apps"


def app_icon(name: str, ink: QColor | None = None) -> QIcon:
    """A BugOS app icon from the repository (the small 24 design, as the icon theme has it for small sizes).
    ink: the text colour of the theme. The icons follow the colour scheme (ColorScheme-Text), which KDE fills in for
    KWin; here we do it ourselves, so the lines are light on a dark title bar."""
    path = APP_ICONS / "24" / f"{name}.svg"
    if not path.is_file():
        return QIcon()
    data = path.read_text(encoding="utf-8")
    if ink is not None:
        data = re.sub(r"(\.ColorScheme-Text\{color:)#[0-9A-Fa-f]{6}", rf"\g<1>{ink.name()}", data)
    renderer = QSvgRenderer(QByteArray(data.encode("utf-8")))
    icon = QIcon()
    for size in (18, 36, 72):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        icon.addPixmap(pixmap)
    return icon


class Theme:
    def __init__(self, name: str) -> None:
        self.dir = THEMES / name
        rc = configparser.ConfigParser(interpolation=None)
        rc.optionxform = str
        rc.read(self.dir / f"{name}rc", encoding="utf-8")
        self.rc = rc
        self.decoration = QSvgRenderer(str(self.dir / "decoration.svg"))
        self.buttons = {n: QSvgRenderer(str(self.dir / f"{n}.svg")) for n in ("minimize", "maximize", "restore", "close")}

    def num(self, key: str) -> int:
        return int(self.rc["Layout"][key])

    def colour(self, key: str) -> QColor:
        r, g, b = (int(v) for v in self.rc["General"][key].split(","))
        return QColor(r, g, b)

    def size(self, element: str, renderer: QSvgRenderer | None = None) -> tuple[float, float]:
        r = (renderer or self.decoration).boundsOnElement(element)
        return r.width(), r.height()


def frame(p: QPainter, theme: Theme, prefix: str, outer: QRectF) -> None:
    """Paint the nine parts of 'prefix' over 'outer' (the window plus its padding), like FrameSvg."""
    r = theme.decoration
    lw, th = theme.size(prefix + "-topleft")
    rw, _ = theme.size(prefix + "-topright")
    _, bh = theme.size(prefix + "-bottomleft")
    x0, y0, x1, y1 = outer.left(), outer.top(), outer.right(), outer.bottom()
    cells = {
        "topleft": QRectF(x0, y0, lw, th),
        "top": QRectF(x0 + lw, y0, x1 - x0 - lw - rw, th),
        "topright": QRectF(x1 - rw, y0, rw, th),
        "left": QRectF(x0, y0 + th, lw, y1 - y0 - th - bh),
        "center": QRectF(x0 + lw, y0 + th, x1 - x0 - lw - rw, y1 - y0 - th - bh),
        "right": QRectF(x1 - rw, y0 + th, rw, y1 - y0 - th - bh),
        "bottomleft": QRectF(x0, y1 - bh, lw, bh),
        "bottom": QRectF(x0 + lw, y1 - bh, x1 - x0 - lw - rw, bh),
        "bottomright": QRectF(x1 - rw, y1 - bh, rw, bh),
    }
    for name, cell in cells.items():
        r.render(p, f"{prefix}-{name}", cell)


def window(p: QPainter, theme: Theme, x: float, y: float, w: float, h: float, *, title: str,
           active: bool = True, maximized: bool = False, states: dict | None = None,
           content: QColor | None = None, icon: QIcon | None = None) -> QRectF:
    """One window whose client area is w x h at (x, y) (below the title bar). Returns the title bar rect.
    states maps a button name to 'hover' or 'pressed'; icon is the app icon on the left (None: no menu button)."""
    states = states or {}
    title_h = max(theme.num("TitleHeight"), theme.num("ButtonHeight") + theme.num("ButtonMarginTop"))
    pl, pr, pt, pb = (theme.num(k) for k in ("PaddingLeft", "PaddingRight", "PaddingTop", "PaddingBottom"))
    deco_top = y - title_h
    if maximized:
        theme.decoration.render(p, "decoration-maximized-center", QRectF(x, deco_top, w, title_h))
        pad_top = 0
    else:
        prefix = "decoration" if active else "decoration-inactive"
        frame(p, theme, prefix, QRectF(x - pl, deco_top - pt, w + pl + pr, title_h + h + pt + pb))
        pad_top = 0
    if content is not None:
        p.fillRect(QRectF(x, y, w, h), content)
    # Buttons on the right: minimize, maximize (restore when maximized), close.
    bw, bh = theme.num("ButtonWidth"), theme.num("ButtonHeight")
    spacing = theme.num("ButtonSpacing")
    edge_right = theme.num("TitleEdgeRightMaximized" if maximized else "TitleEdgeRight")
    names = ["minimize", "restore" if maximized else "maximize", "close"]
    bx = x + w - edge_right - len(names) * bw - (len(names) - 1) * spacing
    by = deco_top + pad_top + theme.num("ButtonMarginTopMaximized" if maximized else "ButtonMarginTop")
    for name in names:
        state = states.get(name, "active" if active else "inactive")
        theme.buttons[name].render(p, f"{state}-center", QRectF(bx, by, bw, bh))
        bx += bw + spacing
    # The app icon on the left (the menu button), then the title text, left aligned, vertically centred.
    left = x + theme.num("TitleEdgeLeftMaximized" if maximized else "TitleEdgeLeft")
    if icon is not None:
        menu = QRectF(left, by, theme.num("ButtonWidthMenu"), bh)
        icon.paint(p, menu.toRect(), Qt.AlignmentFlag.AlignCenter)
        left = menu.right()
    left += theme.num("TitleBorderLeft")
    right = x + w - edge_right - len(names) * (bw + spacing) - theme.num("TitleBorderRight")
    p.setPen(theme.colour("ActiveTextColor" if active else "InactiveTextColor"))
    font = QFont("Inter")
    font.setPixelSize(13)
    font.setWeight(QFont.Weight.DemiBold if active else QFont.Weight.Medium)
    p.setFont(font)
    bar = QRectF(x, deco_top, w, title_h)
    p.drawText(QRectF(left, deco_top, right - left, title_h), Qt.AlignLeft | Qt.AlignVCenter, title)
    return bar


def sheet(path: str, scale: float = 2.0) -> None:
    """A sample sheet: light and dark, active and inactive, hover and pressed buttons, maximized."""
    w, h = 1180, 700
    img = QImage(int(w * scale), int(h * scale), QImage.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(scale)
    img.fill(QColor("#C9C3C3"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    for col, (name, desk, body) in enumerate((("BugOS", "#D9D3D3", "#FFFFFF"), ("BugOSDark", "#30333B", "#1C1E24"))):
        t = Theme(name)
        ox = col * w / 2
        p.fillRect(QRectF(ox, 0, w / 2, h), QColor(desk))
        window(p, t, ox + 50, 300, 300, 120, title="Documents", active=False, content=QColor(body),
               icon=app_icon("bugos-files", t.colour("ActiveTextColor")))
        window(p, t, ox + 190, 110, 360, 150, title="Settings", content=QColor(body), states={"close": "hover"},
               icon=app_icon("bugos-settings", t.colour("ActiveTextColor")))
        window(p, t, ox + 60, 530, 470, 60, title="Terminal", content=QColor(body), states={"maximize": "hover"},
               icon=app_icon("bugos-terminal", t.colour("ActiveTextColor")))
        window(p, t, ox + 300, 345, 230, 70, title="notes.txt", content=QColor(body),
               states={"minimize": "pressed"}, icon=app_icon("bugos-teksteditor", t.colour("ActiveTextColor")))
        window(p, t, ox + 20, 660, 540, 40, title="holiday.jpg", maximized=True, content=QColor(body),
               icon=app_icon("bugos-fotos", t.colour("ActiveTextColor")))
    p.end()
    img.save(path)


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    sheet(sys.argv[1] if len(sys.argv) > 1 else "aurorae.png")
