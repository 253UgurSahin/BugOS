#!/usr/bin/env python3
"""Test of the Aurorae BugOS title bars (themes BugOS, BugOSDark and BugOSBlack, made by tools/aurorae/make.py).

Since December 2026 BugOS's title bar is its own KWin decoration (decoration/, org.bugos.decoration). The Aurorae
themes stay installed as a fallback that people can pick in the KDE settings, so they are still checked here.

KWin is not here, so this checks what Aurorae and KSvg need, and draws the title bar the way they put it together
(tools/aurorae/preview.py):
  - each theme has metadata.desktop (Name), <name>rc with the keys we rely on, decoration.svg and the button SVGs;
  - decoration.svg has all nine frame parts for the active and inactive window, plus the maximized centre; the parts
    of one row have the same height and the parts of one column the same width (KSvg's FrameSvg needs that, or the
    frame comes apart at the seams);
  - every button has the states active, hover, pressed, inactive and deactivated, each exactly one button big;
  - the app icon on the left (the menu button, kwinrc ButtonsOnLeft=M): no menu.svg, so Aurorae draws the window's own
    icon; a sensible size, vertically centred in the bar, with room before the title;
  - nothing Qt SVG cannot read (rgba() colours, filters);
  - drawn: the bar has the window colour, the rounded corner is see-through, the shadow fades outwards, "close" turns
    red on hover, and the title text is readable (contrast 4.5 or more).

With BUGOS_AURORAE_FOTO=<file.png> it also saves the sample sheet.
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_aurorae.py
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "design"))

from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402
from tokens import kleuren_voor  # noqa: E402

# tools/design has a preview.py of its own: load ours by its path.
_spec = importlib.util.spec_from_file_location("aurorae_preview", ROOT / "tools" / "aurorae" / "preview.py")
preview = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(preview)

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


def luminance(c: QColor) -> float:
    def ch(v: float) -> float:
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.redF()) + 0.7152 * ch(c.greenF()) + 0.0722 * ch(c.blueF())


def contrast(a: QColor, b: QColor) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


app = QGuiApplication(sys.argv)
RC_KEYS = {
    "General": ["ActiveTextColor", "InactiveTextColor", "TitleAlignment", "Shadow"],
    "Layout": ["TitleHeight", "ButtonWidth", "ButtonHeight", "ButtonMarginTop", "PaddingLeft", "PaddingRight",
               "PaddingTop", "PaddingBottom", "TitleEdgeLeft", "TitleEdgeRight", "ButtonWidthMenu", "TitleBorderLeft",
               "ButtonMarginTopMaximized", "TitleEdgeLeftMaximized"],
}

for name, scheme in (("BugOS", "licht"), ("BugOSDark", "donker"), ("BugOSBlack", "zwart")):
    folder = preview.THEMES / name
    meta = (folder / "metadata.desktop").read_text(encoding="utf-8") if (folder / "metadata.desktop").exists() else ""
    check("[Desktop Entry]" in meta and "\nName=" in meta, f"{name}: metadata.desktop with a name (shown in KDE's list)")
    theme = preview.Theme(name)
    missing = [f"{g}/{k}" for g, keys in RC_KEYS.items() for k in keys if k not in theme.rc[g]] if all(
        g in theme.rc for g in RC_KEYS) else ["groups"]
    check(not missing, f"{name}: {name}rc has the keys we rely on {missing}")
    check(theme.decoration.isValid(), f"{name}: decoration.svg can be read")

    # Frame parts and their sizes.
    for prefix in ("decoration", "decoration-inactive"):
        absent = [p for p in preview.PARTS if not theme.decoration.elementExists(f"{prefix}-{p}")]
        check(not absent, f"{name}: {prefix}: all nine parts {absent}")
        if absent:
            continue
        size = {p: theme.size(f"{prefix}-{p}") for p in preview.PARTS}
        rows = [("topleft", "top", "topright"), ("left", "center", "right"), ("bottomleft", "bottom", "bottomright")]
        cols = [("topleft", "left", "bottomleft"), ("top", "center", "bottom"), ("topright", "right", "bottomright")]
        check(all(len({size[p][1] for p in r}) == 1 for r in rows) and all(len({size[p][0] for p in c}) == 1 for c in cols),
              f"{name}: {prefix}: parts line up (same height per row, same width per column) {size}")
        check(size["topleft"][0] >= theme.num("PaddingLeft") and size["topleft"][1] >= theme.num("PaddingTop")
              and size["bottomleft"][1] >= theme.num("PaddingBottom"),
              f"{name}: {prefix}: the corners hold the whole shadow (padding)")
    check(theme.decoration.elementExists("decoration-maximized-center"), f"{name}: a flat bar for maximized windows")

    # Buttons.
    for button, renderer in theme.buttons.items():
        states = ("active", "hover", "pressed", "inactive", "deactivated")
        sizes = {s: theme.size(f"{s}-center", renderer) for s in states if renderer.elementExists(f"{s}-center")}
        check(len(sizes) == len(states) and set(sizes.values()) == {(theme.num("ButtonWidth"), theme.num("ButtonHeight"))},
              f"{name}: {button}: all states, each one button big {sizes}")

    # The app icon (menu button). Aurorae v2 uses a theme's menu.svg if there is one, and then draws that instead of
    # the window's icon (FallbackMenuDecorationButton only without it); v1 does the same with a Kirigami.Icon.
    check(not (folder / "menu.svg").exists() and not (folder / "menu.svgz").exists(),
          f"{name}: no menu.svg, so the title bar shows the app's own icon on the left")
    if not missing:
        icon, bar_h, bh = theme.num("ButtonWidthMenu"), theme.num("TitleHeight"), theme.num("ButtonHeight")
        # Aurorae paints the icon as a square of min(ButtonWidthMenu, ButtonHeight), centred in the button.
        check(16 <= icon <= 20 and icon <= bh, f"{name}: the app icon is 16 to 20 px ({icon}; Windows 11: 16 in 32)")
        for suffix in ("", "Maximized"):
            top = theme.num("ButtonMarginTop" + suffix) + (bh - min(icon, bh)) / 2
            check(top == (bar_h - icon) / 2,
                  f"{name}: the app icon sits in the middle of the bar{' (maximized)' if suffix else ''} "
                  f"(top {top}, bottom {bar_h - top - icon})")
            edge = theme.num("TitleEdgeLeft" + suffix)
            check(8 <= edge <= 16, f"{name}: the app icon keeps a little room from the left edge ({edge})")
        check(6 <= theme.num("TitleBorderLeft") <= 12, f"{name}: room between the icon and the title "
                                                        f"({theme.num('TitleBorderLeft')} px)")

    texts = [p.read_text(encoding="utf-8") for p in folder.glob("*.svg")]
    check(texts and not any("rgba(" in t or "<filter" in t for t in texts), f"{name}: nothing Qt SVG cannot read")

    # Draw one active window with "close" under the mouse, and one inactive window.
    colours = kleuren_voor(scheme)
    img = QImage(600, 400, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    bar = preview.window(p, theme, 60, 100, 400, 200, title="Settings", states={"close": "hover"},
                         icon=preview.app_icon("bugos-settings", theme.colour("ActiveTextColor")))
    p.end()
    bg = QColor(colours["achter"])
    mid = img.pixelColor(int(bar.center().x()), int(bar.bottom()) - 3)
    check(mid.rgb() == bg.rgb(), f"{name}: the bar has the colour of the window ({mid.name()} = {bg.name()})")
    corner = img.pixelColor(int(bar.left()) + 1, int(bar.top()) + 1)
    check(corner.alpha() < 120, f"{name}: the top corner is round (see-through there, alpha {corner.alpha()})")
    near, mid_, far = (img.pixelColor(int(bar.left()) - d, 220).alpha() for d in (2, 12, 23))
    check(near > mid_ > far and near > 10, f"{name}: the shadow fades outwards ({near} > {mid_} > {far})")
    below = [img.pixelColor(260, 300 + d).alpha() for d in (1, 10, 25)]
    check(below[0] > below[1] > below[2], f"{name}: below the window too ({below})")
    edge_right = theme.num("TitleEdgeRight")
    close_x = 60 + 400 - edge_right - theme.num("ButtonWidth") // 2
    close_y = int(bar.top()) + theme.num("ButtonMarginTop") + 4
    red = img.pixelColor(close_x - 10, close_y)
    check(red.rgb() == QColor(colours["knop_hoofd"]).rgb(), f"{name}: close turns red on hover ({red.name()})")
    # The app icon is drawn left of the title, and the strip between them is plain bar.
    ix = int(bar.left()) + theme.num("TitleEdgeLeft")
    icon_px = [img.pixelColor(ix + dx, int(bar.top()) + dy) for dx in range(theme.num("ButtonWidthMenu"))
               for dy in range(theme.num("TitleHeight"))]
    check(sum(c.rgb() != bg.rgb() for c in icon_px) > 40, f"{name}: the app icon is drawn on the left of the bar")
    gap_x = ix + theme.num("ButtonWidthMenu") + 1
    gap = [img.pixelColor(gap_x + dx, int(bar.top()) + dy) for dx in range(theme.num("TitleBorderLeft") - 2)
           for dy in range(theme.num("TitleHeight") - 2)]
    check(all(c.rgb() == bg.rgb() for c in gap), f"{name}: a clear gap between the app icon and the title")
    check(contrast(theme.colour("ActiveTextColor"), bg) >= 4.5,
          f"{name}: the title is readable ({contrast(theme.colour('ActiveTextColor'), bg):.1f})")
    check(contrast(theme.colour("InactiveTextColor"), bg) >= 3.0,
          f"{name}: the title of an inactive window is still readable "
          f"({contrast(theme.colour('InactiveTextColor'), bg):.1f})")

    # Maximized: no shadow, no round corners.
    img.fill(0)
    p = QPainter(img)
    bar = preview.window(p, theme, 0, 50, 600, 200, title="Big", maximized=True)
    p.end()
    check(img.pixelColor(0, int(bar.top())).alpha() == 255 and img.pixelColor(300, int(bar.top()) - 2).alpha() == 0,
          f"{name}: maximized: a square bar without a shadow")

foto = os.environ.get("BUGOS_AURORAE_FOTO", "")
if foto:
    preview.sheet(foto)
    print(f"Sample sheet: {foto}")
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
