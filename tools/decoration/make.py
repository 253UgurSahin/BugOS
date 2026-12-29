#!/usr/bin/env python3
"""The design tokens of BugOS's own KWin window decoration (decoration/, org.bugos.decoration).

Writes decoration/src/bugos_tokens.h: the title bar sizes (TITLE_BAR), the window button glyphs (WINDOW_GLYPHS, as
path steps on their 24 grid) and the colours of the BugOS colour schemes (KLEUREN and ZWART, and the contrast themes), all
read from system_files/usr/lib/bugos/python/bugos_ui.py through tools/design/tokens.py. So the bar KWin draws around other apps
and the bar BugOS's own apps will draw themselves come from the same numbers.

Which colour token does what (the design canvas, step 2, mapped to the BugOS palette):
  bar            achter        the window colour (the colour scheme's title bar colour, WM activeBackground)
  title          tekst         inactive window: tekst3
  glyph          tekst2        hover/pressed: tekst; inactive window: tekst3
  hover          knop_hover    pressed: knop_druk
  close hover    knop_hoofd    pressed: knop_hoofd_druk; the glyph is accent_tekst (white)
  hairline       rand          1 px under the bar of other apps (the canvas, step 2, 'other app'); not under the bar
                               of a BugOS app, whose own header row continues the window surface (docs/BRAND.md)
  outline        rand          1 px around the window; in a contrast theme it is rand_sterk
  shadow         TITLE_BAR["shadow"]   light and dark; true black and the contrast themes have none (the outline is the edge)

Usage:  python3 tools/decoration/make.py            write the header
        python3 tools/decoration/make.py --check    exit 1 if the header in the repo is not up to date (CI)
"""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "design"))

from tokens import CONTRAST_SCHEMES, KLEUREN, LIJN, REPO, TITLE_BAR, WINDOW_GLYPHS, kleuren_voor, rgb  # noqa: E402

OUT = REPO / "decoration" / "src" / "bugos_tokens.h"
STYLE = REPO / "build_files" / "style.sh"

# The colour scheme each token set belongs to (system_files/usr/share/color-schemes) and the outline token per theme.
THEMES = (
    # (C++ name, theme in tokens.py, colour scheme, outline token, shadow key in TITLE_BAR["shadow"] or None)
    ("Light", "licht", "BugOSLight", "rand", "licht"),
    ("Dark", "donker", "BugOSDark", "rand", "donker"),
    ("Black", "zwart", "BugOSBlack", "rand", None),
    *((scheme.removeprefix("BugOS"), f"contrast-{name}", scheme, "rand_sterk", None) for name, scheme in CONTRAST_SCHEMES.items()),
)
COLOURS = ("achter", "tekst", "tekst2", "tekst3", "rand", "knop_hover", "knop_druk", "knop_hoofd", "knop_hoofd_druk",
           "accent_tekst")
# Draw the 1 px rand line under the bar of other apps, as the canvas does ('other app', step 2). BugOS apps never get
# it from KWin (decoration.cpp, OwnBarList::isBugOSApp); their own bar draws it where their canvas artboard has one.
HAIRLINE = True
# The rarer title bar buttons someone can add in KDE's settings (KWin's button types), drawn with BugOS line icons.
EXTRA_GLYPHS = {
    "on_all_desktops": "punaise",
    "keep_above": "boven",
    "keep_below": "onder",
    "shade": "boven",
    "context_help": "info",
    "exclude_from_capture": "oog",
}
# A window that is not active: the shadow at this fraction of its strength.
INACTIVE_SHADOW = 0.6


def wm_font_points() -> float:
    """The point size of the default title font (kdeglobals [WM] activeFont, set in build_files/style.sh).

    The decoration draws the title at TITLE_BAR["title_px"] when the WM font has this size, and scales it with the
    font (Settings > Large text writes a bigger activeFont)."""
    m = re.search(r'--group WM --key activeFont "[^,"]+,([\d.]+),', STYLE.read_text(encoding="utf-8"))
    if not m:
        raise SystemExit("tools/decoration/make.py: no [WM] activeFont in build_files/style.sh")
    return float(m[1])


def _rgba(css: str) -> tuple[int, int, int, float]:
    m = re.fullmatch(r"rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)", css.replace(" ", ""))
    if not m:
        raise SystemExit(f"tools/decoration/make.py: cannot read the shadow colour {css!r}")
    return int(m[1]), int(m[2]), int(m[3]), float(m[4])


def _hex(colour: str) -> str:
    r, g, b = rgb(colour)
    return f"0x{r:02X}{g:02X}{b:02X}"


def _num(v: float) -> str:
    s = f"{v:.4f}".rstrip("0")
    if s.endswith("."):
        s += "0"
    return ("0.0" if s == "-0.0" else s) + "f"


# ------------------------------------------------------------------------------------------- SVG to path steps ---

def _arc_to_cubics(x1, y1, rx, ry, phi, large, sweep, x2, y2):
    """SVG elliptical arc (endpoint form) as cubic Bezier segments: [(c1x, c1y, c2x, c2y, x, y), ...]."""
    if rx == 0 or ry == 0:
        return [(x1, y1, x2, y2, x2, y2)]
    cos_p, sin_p = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cos_p * dx + sin_p * dy, -sin_p * dx + cos_p * dy
    rx, ry = abs(rx), abs(ry)
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    co = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        co = -co
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx = cos_p * cxp - sin_p * cyp + (x1 + x2) / 2
    cy = sin_p * cxp + cos_p * cyp + (y1 + y2) / 2

    def angle(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = angle(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    n = max(1, math.ceil(abs(dt) / (math.pi / 2) - 1e-9))
    step = dt / n
    k = 4 / 3 * math.tan(step / 4)
    out = []

    def point(t):
        x, y = rx * math.cos(t), ry * math.sin(t)
        return cos_p * x - sin_p * y + cx, sin_p * x + cos_p * y + cy

    def deriv(t):
        x, y = -rx * math.sin(t), ry * math.cos(t)
        return cos_p * x - sin_p * y, sin_p * x + cos_p * y

    t = t1
    for _ in range(n):
        p0, p3 = point(t), point(t + step)
        d0, d3 = deriv(t), deriv(t + step)
        out.append((p0[0] + k * d0[0], p0[1] + k * d0[1], p3[0] - k * d3[0], p3[1] - k * d3[1], p3[0], p3[1]))
        t += step
    # Exactly the end point the SVG asked for (no rounding drift).
    c = out[-1]
    out[-1] = (c[0], c[1], c[2], c[3], x2, y2)
    return out


def _path_steps(d: str) -> list[tuple]:
    tokens = re.findall(r"[MmLlHhVvAaCcSsZz]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?", d)
    steps: list[tuple] = []
    i, cmd = 0, None
    x = y = sx = sy = 0.0
    last_c2 = None  # the second control point of the last cubic (for S)

    def nums(n):
        nonlocal i
        vals = [float(t) for t in tokens[i:i + n]]
        if len(vals) != n or any(re.fullmatch(r"[A-Za-z]", t) for t in tokens[i:i + n]):
            raise SystemExit(f"tools/decoration/make.py: cannot read the glyph path {d!r}")
        i += n
        return vals

    while i < len(tokens):
        if re.fullmatch(r"[A-Za-z]", tokens[i]):
            cmd = tokens[i]
            i += 1
        rel = cmd.islower()
        c = cmd.upper()
        prev_c2, last_c2 = last_c2, None
        if c == "M":
            nx, ny = nums(2)
            x, y = (x + nx, y + ny) if rel else (nx, ny)
            sx, sy = x, y
            steps.append(("Move", x, y))
            cmd = "l" if rel else "L"  # following pairs are line-tos
        elif c == "L":
            nx, ny = nums(2)
            x, y = (x + nx, y + ny) if rel else (nx, ny)
            steps.append(("Line", x, y))
        elif c == "H":
            (nx,) = nums(1)
            x = x + nx if rel else nx
            steps.append(("Line", x, y))
        elif c == "V":
            (ny,) = nums(1)
            y = y + ny if rel else ny
            steps.append(("Line", x, y))
        elif c == "C":
            v = nums(6)
            if rel:
                v = [v[0] + x, v[1] + y, v[2] + x, v[3] + y, v[4] + x, v[5] + y]
            x, y = v[4], v[5]
            last_c2 = (v[2], v[3])
            steps.append(("Cubic", *v))
        elif c == "S":
            v = nums(4)
            if rel:
                v = [v[0] + x, v[1] + y, v[2] + x, v[3] + y]
            c1 = (2 * x - prev_c2[0], 2 * y - prev_c2[1]) if prev_c2 else (x, y)
            x, y = v[2], v[3]
            last_c2 = (v[0], v[1])
            steps.append(("Cubic", c1[0], c1[1], v[0], v[1], x, y))
        elif c == "A":
            rx, ry, phi, large, sweep, nx, ny = nums(7)
            ex, ey = (x + nx, y + ny) if rel else (nx, ny)
            for seg in _arc_to_cubics(x, y, rx, ry, phi, int(large), int(sweep), ex, ey):
                steps.append(("Cubic", *seg))
            x, y = ex, ey
        elif c == "Z":
            steps.append(("Close",))
            x, y = sx, sy
        else:
            raise SystemExit(f"tools/decoration/make.py: path command {cmd!r} is not supported ({d!r})")
    return steps


def glyph_steps(svg: str) -> list[tuple]:
    """The SVG inside of a 24-grid line icon as absolute steps: Move, Line, Cubic, Close and RoundRect."""
    steps: list[tuple] = []
    for tag, attrs in re.findall(r"<(\w+)\s([^>]*?)/?>", svg):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', attrs))
        if tag == "path":
            steps += _path_steps(a["d"])
        elif tag == "rect":
            rx = float(a.get("rx", a.get("ry", 0)))
            steps.append(("RoundRect", float(a.get("x", 0)), float(a.get("y", 0)), float(a["width"]),
                          float(a["height"]), rx))
        elif tag == "circle":
            cx, cy, rr = float(a["cx"]), float(a["cy"]), float(a["r"])
            steps.append(("RoundRect", cx - rr, cy - rr, 2 * rr, 2 * rr, rr))
        elif tag == "line":
            steps += [("Move", float(a["x1"]), float(a["y1"])), ("Line", float(a["x2"]), float(a["y2"]))]
        else:
            raise SystemExit(f"tools/decoration/make.py: <{tag}> is not supported in a window glyph")
    return steps


# ----------------------------------------------------------------------------------------------------- header ---

def make() -> str:
    tb = TITLE_BAR
    r: list[str] = []
    w = r.append
    w("// Generated by tools/decoration/make.py from system_files/usr/lib/bugos/python/bugos_ui.py")
    w("// (TITLE_BAR, WINDOW_GLYPHS, KLEUREN, ZWART, CONTRAST_THEMES). Do not edit: change bugos_ui.py and run the generator.")
    w("#pragma once")
    w("")
    w("namespace BugOS::Tokens")
    w("{")
    w("// Sizes in logical pixels (scale 1), from TITLE_BAR.")
    sizes = {
        "BarHeight": tb["height"],
        "PadLeftTitleOnly": tb["pad_left_title_only"],
        "PadRight": tb["pad_right"],
        "GapTitleOnly": tb["gap_title_only"],
        "AppIcon": tb["icon"],
        "ButtonWidth": tb["window_button"][0],
        "ButtonHeight": tb["window_button"][1],
        "MenuButtonWidth": tb["menu_button"][0],
        "ButtonRadius": tb["button_radius"],
        "GlyphSize": tb["glyph"],
        "GlyphLine": tb["glyph_line"],
        "TitlePx": tb["title_px"],
        "WindowRadius": tb["window_radius"],
        "Outline": tb["outline"],
    }
    for name, value in sizes.items():
        w(f"constexpr double {name} = {float(value)!r};")
    w(f"constexpr int TitleWeight = {int(tb['title_weight'])};")
    w("// The point size of the default [WM] activeFont (build_files/style.sh): at this size the title is TitlePx.")
    w(f"constexpr double TitleFontPoints = {wm_font_points()!r};")
    w(f"constexpr bool Hairline = {'true' if HAIRLINE else 'false'};")
    w(f"constexpr double InactiveShadow = {INACTIVE_SHADOW!r};")
    w("")
    w("// One BugOS colour scheme. Colours are 0xRRGGBB.")
    w("struct ColourSet {")
    w("    const char *scheme;   // the colour scheme file (system_files/usr/share/color-schemes)")
    for c in COLOURS:
        w(f"    unsigned {c};")
    w("    unsigned outline;")
    w("    unsigned shadow;      // shadow colour")
    w("    double shadowAlpha;   // 0: no shadow")
    w("    double shadowY;       // offset down")
    w("    double shadowBlur;    // CSS blur radius (a Gaussian with sigma = blur / 2)")
    w("};")
    w("")
    for cname, theme, scheme, outline, shadow_key in THEMES:
        k = kleuren_voor(theme)
        vals = [f'"{scheme}"'] + [_hex(k[c]) for c in COLOURS] + [_hex(k[outline])]
        if shadow_key:
            sx, sy, blur, css = tb["shadow"][shadow_key]
            if sx != 0:
                raise SystemExit("tools/decoration/make.py: a shadow with a sideways offset is not supported")
            sr, sg, sb, sa = _rgba(css)
            vals += [f"0x{sr:02X}{sg:02X}{sb:02X}", repr(float(sa)), repr(float(sy)), repr(float(blur))]
        else:
            vals += ["0x000000", "0.0", "0.0", "0.0"]
        w(f"// {theme}: {', '.join(f'{c} {k[c]}' for c in COLOURS)}; outline {outline} {k[outline]}")
        w(f"inline constexpr ColourSet {cname} = {{{', '.join(vals)}}};")
    w("// Light, dark and true black first; then the contrast themes.")
    w(f"inline constexpr const ColourSet *Themes[] = {{{', '.join('&' + cname for cname, *_ in THEMES)}}};")
    w("")
    w("// The window glyphs on their 24 grid (WINDOW_GLYPHS, and LIJN icons for the rarer buttons), as absolute path")
    w("// steps. RoundRect is x, y, w, h, radius.")
    w("enum class Op { Move, Line, Cubic, Close, RoundRect };")
    w("struct Step {")
    w("    Op op;")
    w("    float v[6];")
    w("};")
    w("struct Glyph {")
    w("    const Step *steps;")
    w("    int count;")
    w("};")
    glyphs = dict(WINDOW_GLYPHS)
    glyphs.update({name: LIJN[icon] for name, icon in EXTRA_GLYPHS.items()})
    for name, svg in glyphs.items():
        steps = glyph_steps(svg)
        cname = "Glyph" + "".join(p.capitalize() for p in name.split("_"))
        w(f"// {name}: {svg}")
        w(f"inline constexpr Step {cname}Steps[] = {{")
        for s in steps:
            vals = list(s[1:]) + [0.0] * (6 - len(s[1:]))
            w(f"    {{Op::{s[0]}, {{{', '.join(_num(v) for v in vals)}}}}},")
        w("};")
        w(f"inline constexpr Glyph {cname} = {{{cname}Steps, {len(steps)}}};")
    w("} // namespace BugOS::Tokens")
    return "\n".join(r) + "\n"


def main(args: list[str]) -> int:
    for name in ("minimize", "maximize", "restore", "close"):
        if name not in WINDOW_GLYPHS:
            raise SystemExit(f"tools/decoration/make.py: WINDOW_GLYPHS has no {name!r}")
    assert set(KLEUREN) == {"licht", "donker"}
    text = make()
    if "--check" in args:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print(f"Not up to date: {OUT.relative_to(REPO)} (run python3 tools/decoration/make.py)")
            return 1
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(OUT.relative_to(REPO))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
