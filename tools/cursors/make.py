#!/usr/bin/env python3
"""The BugOS mouse pointer theme "BugOS-cursors": drawn in code, written as SVG and as classic Xcursor files.

Writes system_files/usr/share/icons/BugOS-cursors/:
  index.theme                     the theme (falls back to breeze_cursors for any name we do not draw)
  cursors_scalable/<name>/        SVG cursors with a metadata.json, the format KWin (Plasma 6.2+) reads: it draws
                                  them sharp at every size and scale, also when "shake to find" makes it big
  cursors/<name>                  Xcursor files (sizes 24, 32, 48, 64, 96) for XWayland, GTK 3, SDDM and others
  aliases                         symbolic links: every other name (left_ptr, hand2, xterm, watch, the hashes that
                                  old X11 and Qt programs ask for) points at one of the drawn cursors

The look (docs/BRAND.md, "The mouse pointer"): BugOS ink (#16171C) with a crisp white outline, so it reads on a
white page, on grey and on OLED black alike; rounded corners; a soft drop shadow; the BugOS red only in the busy
ring (wait and progress), which turns smoothly. Badges (help, copy, link, menu) are small ink circles with a white
sign, never colour alone.

How it is drawn: every cursor is a list of parts. A part is drawn three times, in layers: a soft shadow (wide,
faint, a little lower), a white outline (the part stroked wide in white) and the fill. Because all outlines go under
all fills, parts that touch merge into one clean silhouette (a hand is a palm plus fingers plus a thumb).

The canvas is 32 x 32 units with a nominal size of 32: at the usual cursor size 24 the arrow is about 20 pixels tall.

No xcursorgen needed: the Xcursor format is written here (Qt's SVG renderer makes the pixels).

Usage:
    python3 tools/cursors/make.py            # write the theme
    python3 tools/cursors/make.py --check    # exit 1 when the SVG files or links in the repo are out of date
Test: python3 tools/test_cursors.py. Preview sheet: python3 tools/cursors/preview.py <out.png>.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "design"))

from tokens import KLEUREN, REPO  # noqa: E402

THEME = "BugOS-cursors"
OUT = REPO / "system_files" / "usr" / "share" / "icons" / THEME
CANVAS = 32
NOMINAL = 32
XCURSOR_SIZES = (24, 32, 48, 64, 96)

INK = KLEUREN["licht"]["tekst"]        # #16171C, the BugOS ink
WHITE = "#FFFFFF"
RED = KLEUREN["donker"]["accent"]      # the BugOS red as it reads on a dark ring (#EA3B4B)
STOP = "#DE2F3E"                       # not-allowed: the brand red (ROOD)
OUTLINE = 1.5                          # white outline width on each side, in canvas units
SHADOW = ((5.2, 0.05), (3.8, 0.07), (2.4, 0.10))   # (extra width, opacity): a soft, cheap blur
SHADOW_OFFSET = (0.4, 1.2)

# The busy ring: one red arc that goes round once in FRAMES * DELAY ms.
FRAMES = 20
DELAY = 40   # ms per frame: 0.8 s per turn


# ------------------------------------------------------------------------------------------------- parts

class Part:
    """One shape. kind 'area' (a closed shape, filled) or 'line' (a stroke of width w).
    outline=False: a detail drawn on top (no outline, no shadow), like the white lines between fingers."""

    def __init__(self, tag: str, attrs: dict, kind: str = "area", color: str = INK, w: float = 0.0,
                 outline: bool = True, cap: str = "round"):
        self.tag, self.attrs, self.kind, self.color, self.w, self.outline, self.cap = tag, attrs, kind, color, w, outline, cap

    def _el(self, extra: dict) -> str:
        a = {**self.attrs, **extra}
        return f"<{self.tag} " + " ".join(f'{k}="{_fmt(v)}"' for k, v in a.items()) + "/>"

    def shadow(self, extra_w: float, opacity: float) -> str:
        if self.kind == "area":
            return self._el({"fill": "#000000", "stroke": "#000000", "stroke-width": 2 * OUTLINE + extra_w,
                             "stroke-linejoin": "round", "fill-opacity": opacity, "stroke-opacity": opacity})
        return self._el({"fill": "none", "stroke": "#000000", "stroke-width": self.w + 2 * OUTLINE + extra_w,
                         "stroke-linecap": self.cap, "stroke-linejoin": "round", "stroke-opacity": opacity})

    def edge(self) -> str:
        if self.kind == "area":
            return self._el({"fill": WHITE, "stroke": WHITE, "stroke-width": 2 * OUTLINE, "stroke-linejoin": "round"})
        return self._el({"fill": "none", "stroke": WHITE, "stroke-width": self.w + 2 * OUTLINE,
                         "stroke-linecap": self.cap, "stroke-linejoin": "round"})

    def fill(self) -> str:
        if self.kind == "area":
            # A hairline in the same colour rounds the sharp corners a little.
            return self._el({"fill": self.color, "stroke": self.color, "stroke-width": 0.7, "stroke-linejoin": "round"})
        return self._el({"fill": "none", "stroke": self.color, "stroke-width": self.w,
                         "stroke-linecap": self.cap, "stroke-linejoin": "round"})


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".")
    return str(v)


def path(d: str, **kw) -> Part:
    return Part("path", {"d": d}, **kw)


def rect(x: float, y: float, w: float, h: float, r: float, **kw) -> Part:
    return Part("rect", {"x": x, "y": y, "width": w, "height": h, "rx": r, "ry": r}, **kw)


def circle(cx: float, cy: float, r: float, **kw) -> Part:
    return Part("circle", {"cx": cx, "cy": cy, "r": r}, **kw)


def line(d: str, w: float, color: str = INK, **kw) -> Part:
    return Part("path", {"d": d}, kind="line", color=color, w=w, **kw)


def group(parts: list[Part], transform: str) -> list[tuple[str, list[Part]]]:
    return [(transform, parts)]


def svg(layers: list[tuple[str, list[Part]]]) -> str:
    """layers: [(transform, parts)]. Shadow, outline and fill each over all layers, in that order."""
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS}" height="{CANVAS}" '
           f'viewBox="0 0 {CANVAS} {CANVAS}">']

    def wrap(transform: str, body: list[str]) -> str:
        inner = "".join(body)
        return f'<g transform="{transform}">{inner}</g>' if transform else inner

    dx, dy = SHADOW_OFFSET
    sh = []
    for extra, opacity in SHADOW:
        for t, parts in layers:
            sh.append(wrap(t, [p.shadow(extra, opacity) for p in parts if p.outline]))
    out.append(f'<g transform="translate({_fmt(dx)} {_fmt(dy)})">' + "".join(sh) + "</g>")
    for t, parts in layers:
        out.append(wrap(t, [p.edge() for p in parts if p.outline]))
    for t, parts in layers:
        out.append(wrap(t, [p.fill() for p in parts]))
    out.append("</svg>")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------------------------------------- shapes

# The arrow: tip at (6, 3), a gently notched tail. Hot spot: the tip.
ARROW_D = "M6 3 L6 24.2 L10.9 19.6 L14.1 27 L17.5 25.5 L14.4 18.3 L21 18.3 Z"
ARROW_HOT = (6.2, 3.4)


def arrow() -> list[Part]:
    return [path(ARROW_D)]


def small_arrow() -> list[tuple[str, list[Part]]]:
    """The arrow a bit smaller, for cursors with a badge (help, copy, link, menu, progress)."""
    return group(arrow(), "translate(6 3) scale(0.84) translate(-6 -3)")


def badge(cx: float, cy: float, sign: list[Part], r: float = 5.2) -> list[Part]:
    """A small ink circle with a white sign on it (the sign has no outline of its own)."""
    return [circle(cx, cy, r)] + sign


def white_line(d: str, w: float = 1.4) -> Part:
    return line(d, w, color=WHITE, outline=False)


def hand_pointer() -> list[Part]:
    """A pointing hand: the index finger up, three folded fingers, the thumb on the left. Hot spot: the fingertip."""
    return [
        rect(11.2, 2.8, 4.2, 15.5, 2.1),                      # index finger
        rect(15.2, 10.2, 4.0, 8.6, 2.0),                      # middle finger
        rect(19.0, 11.4, 3.9, 7.8, 1.95),                     # ring finger
        rect(22.6, 13.0, 3.6, 7.2, 1.8),                      # little finger
        path("M11.2 14 L26.2 15.5 L26.2 21.5 C26.2 26 23 29 18.8 29 L16.2 29 C13.6 29 11.6 27.8 10.2 25.8 "
             "L6.4 20.4 C5.6 19.2 6 17.8 7.2 17.3 C8.2 16.9 9.3 17.3 10 18.2 L11.2 19.8 Z"),   # palm and thumb
        white_line("M15.3 12.4 L15.3 16.6", 0.9),
        white_line("M19.1 13.4 L19.1 17.2", 0.9),
        white_line("M22.75 15 L22.75 18.2", 0.9),
    ]


def hand_open() -> list[Part]:
    """An open hand (grab): four fingers spread a little and the thumb."""
    return [
        rect(8.6, 7.0, 3.6, 12.0, 1.8),
        rect(12.4, 4.4, 3.7, 14.0, 1.85),
        rect(16.3, 4.8, 3.7, 13.6, 1.85),
        rect(20.1, 7.4, 3.5, 11.6, 1.75),
        path("M8.6 15 L23.6 15 L23.6 21.6 C23.6 26 20.6 28.8 16.6 28.8 L14.8 28.8 C12.4 28.8 10.4 27.6 9 25.6 "
             "L4.6 19.2 C3.9 18.1 4.3 16.8 5.4 16.3 C6.4 15.9 7.5 16.3 8.1 17.2 L8.6 18 Z"),
        white_line("M12.3 9.2 L12.3 15.8", 0.9),
        white_line("M16.2 7.2 L16.2 15.8", 0.9),
        white_line("M20.05 9.6 L20.05 15.8", 0.9),
    ]


def hand_closed() -> list[Part]:
    """A closed hand (grabbing): the fingers folded over the palm."""
    return [
        rect(8.8, 10.6, 3.7, 7.6, 1.85),
        rect(12.6, 9.6, 3.7, 8.6, 1.85),
        rect(16.4, 9.8, 3.7, 8.4, 1.85),
        rect(20.2, 11.0, 3.5, 7.2, 1.75),
        path("M8.8 15 L23.7 15 L23.7 21.4 C23.7 25.8 20.7 28.6 16.7 28.6 L15 28.6 C11.4 28.6 8.8 26 8.8 22.4 Z"),
        path("M8.8 17.4 C7.4 17.6 6.6 18.8 7.1 20.1 L8.4 23 L8.8 23 Z"),
        white_line("M12.55 12.4 L12.55 16.6", 0.9),
        white_line("M16.35 12.2 L16.35 16.6", 0.9),
        white_line("M20.15 13.2 L20.15 16.6", 0.9),
    ]


def ibeam() -> list[Part]:
    """The text cursor: a slim I-beam with soft, curved ends."""
    d = ("M12.2 6 C14.2 6 16 6.6 16 8.6 L16 23.4 C16 25.4 14.2 26 12.2 26 "
         "M19.8 6 C17.8 6 16 6.6 16 8.6 M19.8 26 C17.8 26 16 25.4 16 23.4 M13.4 16 L18.6 16")
    return [line(d, 1.9)]


def crosshair() -> list[Part]:
    d = "M16 4 L16 12 M16 20 L16 28 M4 16 L12 16 M20 16 L28 16"
    return [line(d, 2.0, cap="round"), circle(16, 16, 1.4)]


def cell() -> list[Part]:
    """The fat plus of a spreadsheet."""
    return [rect(13.6, 5, 4.8, 22, 1.6), rect(5, 13.6, 22, 4.8, 1.6)]


def head(tip_x: float, tip_y: float, angle: float, size: float = 5.0) -> Part:
    """A rounded arrow head whose tip is at (tip_x, tip_y), pointing in direction angle (degrees, 0 = up)."""
    a = math.radians(angle)
    ux, uy = math.sin(a), -math.cos(a)        # forward
    px_, py_ = -uy, ux                        # sideways
    bx, by = tip_x - ux * size, tip_y - uy * size
    w = size * 0.95
    pts = [(tip_x, tip_y), (bx + px_ * w, by + py_ * w), (bx - px_ * w, by - py_ * w)]
    return path("M" + " L".join(f"{_fmt(x)} {_fmt(y)}" for x, y in pts) + " Z")


def double_arrow() -> list[Part]:
    """Two-headed arrow, vertical (ns-resize); rotated for the other directions."""
    return [line("M16 9 L16 23", 2.2), head(16, 4.6, 0), head(16, 27.4, 180)]


def edge_arrow() -> list[Part]:
    """Single arrow up to an edge (n-resize); rotated for the other edges and corners."""
    return [line("M16 27 L16 13", 2.2), head(16, 9.4, 0, 4.6), line("M10.4 4.2 L21.6 4.2", 2.2)]


def split_arrows() -> list[Part]:
    """col-resize: two bars with arrows out to the sides; rotated 90 degrees for row-resize."""
    return [line("M13.6 8 L13.6 24 M18.4 8 L18.4 24", 2.0),
            line("M12 16 L7.8 16", 2.0), head(3.8, 16, 270, 4.4),
            line("M20 16 L24.2 16", 2.0), head(28.2, 16, 90, 4.4)]


def move() -> list[Part]:
    d = "M16 8 L16 24 M8 16 L24 16"
    return [line(d, 2.2), head(16, 3.4, 0, 4.6), head(16, 28.6, 180, 4.6), head(3.4, 16, 270, 4.6),
            head(28.6, 16, 90, 4.6)]


def not_allowed() -> list[Part]:
    return [line("M16 6.6 A9.4 9.4 0 1 1 15.99 6.6 Z", 3.0, color=STOP),
            line("M9.4 9.4 L22.6 22.6", 3.0, color=STOP, cap="butt")]


def magnifier(sign: str) -> list[Part]:
    """zoom-in / zoom-out: a lens with + or -, the handle down-right. Hot spot: the middle of the lens."""
    parts = [line("M19.2 19.2 L26.4 26.4", 3.6), circle(13, 13, 8.2), circle(13, 13, 6.4, color=WHITE, outline=False)]
    parts.append(line("M9.6 13 L16.4 13", 1.9, outline=False))
    if sign == "+":
        parts.append(line("M13 9.6 L13 16.4", 1.9, outline=False))
    return parts


def ring_parts(cx: float, cy: float, r: float, w: float, angle: float) -> list[tuple[str, list[Part]]]:
    """The busy ring: an ink track with one red arc (110 degrees) that starts at `angle`."""
    track = line(f"M{_fmt(cx)} {_fmt(cy - r)} A{_fmt(r)} {_fmt(r)} 0 1 1 {_fmt(cx - 0.01)} {_fmt(cy - r)} Z", w)
    span = math.radians(110)
    x2, y2 = cx + r * math.sin(span), cy - r * math.cos(span)
    arc = line(f"M{_fmt(cx)} {_fmt(cy - r)} A{_fmt(r)} {_fmt(r)} 0 0 1 {_fmt(x2)} {_fmt(y2)}", w * 0.92,
               color=RED, outline=False)
    return [("", [track]), (f"rotate({_fmt(angle)} {_fmt(cx)} {_fmt(cy)})", [arc])]


# ------------------------------------------------------------------------------------------------- the set

def badge_question() -> list[Part]:
    q = white_line("M22.7 22.4 C22.7 21.2 23.6 20.5 24.7 20.5 C25.8 20.5 26.6 21.2 26.6 22.2 "
                   "C26.6 23.6 24.7 23.6 24.7 25", 1.35)
    return badge(24.6, 24.2, [q, circle(24.7, 27.2, 0.8, color=WHITE, outline=False)])


def badge_plus() -> list[Part]:
    return badge(24.6, 24.2, [white_line("M24.6 21.4 L24.6 27 M21.8 24.2 L27.4 24.2", 1.6)])


def badge_link() -> list[Part]:
    d = "M22 26.6 L22 24.6 C22 23.2 23 22.4 24.4 22.4 L27.2 22.4 M25.4 20.6 L27.2 22.4 L25.4 24.2"
    return badge(24.6, 24.2, [white_line(d, 1.35)])


def badge_menu() -> list[Part]:
    return [rect(19.4, 18.6, 10.4, 11.4, 2.2),
            white_line("M21.9 21.8 L27.3 21.8 M21.9 24.3 L27.3 24.3 M21.9 26.8 L25.6 26.8", 1.3)]


def arrow_with(badge_parts: list[Part]) -> list[tuple[str, list[Part]]]:
    return small_arrow() + [("", badge_parts)]


def rotated(parts: list[Part], angle: float) -> list[tuple[str, list[Part]]]:
    return [(f"rotate({_fmt(angle)} 16 16)" if angle else "", parts)]


CENTRE = (16, 16)

#: name -> (layers or a function(frame) -> layers for animated cursors, hot spot)
CURSORS: dict[str, tuple] = {
    "default": ([("", arrow())], ARROW_HOT),
    "right_ptr": ([("translate(32 0) scale(-1 1)", arrow())], (CANVAS - ARROW_HOT[0], ARROW_HOT[1])),
    "pointer": ([("", hand_pointer())], (13.3, 3.2)),
    "grab": ([("", hand_open())], CENTRE),
    "grabbing": ([("", hand_closed())], CENTRE),
    "text": ([("", ibeam())], CENTRE),
    "vertical-text": (rotated(ibeam(), 90), CENTRE),
    "crosshair": ([("", crosshair())], CENTRE),
    "cell": ([("", cell())], CENTRE),
    "move": ([("", move())], CENTRE),
    "not-allowed": ([("", not_allowed())], CENTRE),
    "help": (arrow_with(badge_question()), ARROW_HOT),
    "context-menu": (arrow_with(badge_menu()), ARROW_HOT),
    "copy": (arrow_with(badge_plus()), ARROW_HOT),
    "alias": (arrow_with(badge_link()), ARROW_HOT),
    "zoom-in": ([("", magnifier("+"))], (13, 13)),
    "zoom-out": ([("", magnifier("-"))], (13, 13)),
    "ns-resize": (rotated(double_arrow(), 0), CENTRE),
    "ew-resize": (rotated(double_arrow(), 90), CENTRE),
    "nesw-resize": (rotated(double_arrow(), 45), CENTRE),
    "nwse-resize": (rotated(double_arrow(), -45), CENTRE),
    "n-resize": (rotated(edge_arrow(), 0), CENTRE),
    "ne-resize": (rotated(edge_arrow(), 45), CENTRE),
    "e-resize": (rotated(edge_arrow(), 90), CENTRE),
    "se-resize": (rotated(edge_arrow(), 135), CENTRE),
    "s-resize": (rotated(edge_arrow(), 180), CENTRE),
    "sw-resize": (rotated(edge_arrow(), 225), CENTRE),
    "w-resize": (rotated(edge_arrow(), 270), CENTRE),
    "nw-resize": (rotated(edge_arrow(), 315), CENTRE),
    "col-resize": ([("", split_arrows())], CENTRE),
    "row-resize": (rotated(split_arrows(), 90), CENTRE),
    # Animated: the red arc goes round smoothly.
    "wait": (lambda f: ring_parts(16, 16, 9.0, 3.4, 360 * f / FRAMES), CENTRE),
    "progress": (lambda f: small_arrow() + ring_parts(24.4, 24.2, 4.9, 2.4, 360 * f / FRAMES), ARROW_HOT),
}

#: other name -> drawn cursor. CSS names, the X11 core names, KDE/Qt names and the hashes old programs ask for.
ALIASES: dict[str, str] = {
    # the arrow
    "left_ptr": "default", "arrow": "default", "top_left_arrow": "default", "left_arrow": "default",
    "X_cursor": "default", "dnd-move": "default", "dnd-none": "grabbing", "draft_large": "default",
    "draft_small": "default",
    # the hand
    "hand1": "pointer", "hand2": "pointer", "hand": "pointer", "pointing_hand": "pointer",
    "e29285e634086352946a0e7090d73106": "pointer", "9d800788f1b08800ae810202380a0822": "pointer",
    "openhand": "grab", "fleur_hand": "grab", "5aca4d189052212118709018842178c0": "grab",
    "9141b49c8149039304290b508d208c40": "grab",
    "closedhand": "grabbing", "208530c400c041818281048008011002": "grabbing",
    "fcf21c00b30f7e3f83fe0dfd12e71cff": "grabbing",
    # text
    "xterm": "text", "ibeam": "text",
    "vertical_text": "vertical-text", "048008013003cff3c00c801001200000": "vertical-text",
    # busy
    "watch": "wait", "half-busy": "progress", "left_ptr_watch": "progress",
    "08e8e1c95fe2fc01f976f1e063a24ccd": "progress", "3ecb610c1bf2410f44200f48c40d3599": "progress",
    # aiming
    "cross": "crosshair", "tcross": "crosshair", "cross_reverse": "crosshair", "diamond_cross": "crosshair",
    "target": "crosshair", "plus": "cell",
    # moving
    "fleur": "move", "size_all": "move", "all-scroll": "move", "4498f0e0c1937ffe01fd06f973665830": "move",
    "9081237383d90e509aa00f00170e968f": "move",
    # not allowed
    "forbidden": "not-allowed", "no-drop": "not-allowed", "crossed_circle": "not-allowed", "circle": "not-allowed",
    "pirate": "not-allowed", "03b6e0fcb3499374a867c041f52298f0": "not-allowed",
    # help and menus
    "question_arrow": "help", "whats_this": "help", "left_ptr_help": "help", "dnd-ask": "context-menu",
    "d9ce0ab605698f320427677b458ad60b": "help", "5c6cd98b3f3ebcb1f9c7f1c204630408": "help",
    # drag and drop
    "dnd-copy": "copy", "1081e37283d90000800003c07f3ef6bf": "copy", "6407b0e94181790501fd1e167b474872": "copy",
    "b66166c04f8c3109214a4fbd64a50fc8": "copy",
    "link": "alias", "dnd-link": "alias", "3085a0e285430894940527032f8b26df": "alias",
    "640fb0e74195791501fd1ed57b41487f": "alias", "a2a266d0498c3104214a47bd64ab0fc8": "alias",
    # zoom
    "zoom_in": "zoom-in", "zoom_out": "zoom-out",
    # resizing: two-way
    "ns-resize": "ns-resize",
    "size_ver": "ns-resize", "v_double_arrow": "ns-resize", "sb_v_double_arrow": "ns-resize",
    "double_arrow": "ns-resize", "00008160000006810000408080010102": "ns-resize",
    "size_hor": "ew-resize", "h_double_arrow": "ew-resize", "sb_h_double_arrow": "ew-resize",
    "028006030e0e7ebffc7f7070c0600140": "ew-resize",
    "size_bdiag": "nesw-resize", "fd_double_arrow": "nesw-resize", "fcf1c3c7cd4491d801f1e1c78f100000": "nesw-resize",
    "size_fdiag": "nwse-resize", "bd_double_arrow": "nwse-resize", "c7088f0f3e6c8088236ef8e1e3e70000": "nwse-resize",
    # resizing: one edge or corner
    "top_side": "n-resize", "bottom_side": "s-resize", "left_side": "w-resize", "right_side": "e-resize",
    "top_left_corner": "nw-resize", "top_right_corner": "ne-resize", "bottom_left_corner": "sw-resize",
    "bottom_right_corner": "se-resize", "ul_angle": "nw-resize", "ur_angle": "ne-resize", "ll_angle": "sw-resize",
    "lr_angle": "se-resize",
    # splitters
    "split_h": "col-resize", "14fef782d02440884392942c11205230": "col-resize",
    "split_v": "row-resize", "2870a09082c103050810ffdffffe0204": "row-resize",
}
ALIASES = {k: v for k, v in ALIASES.items() if k != v}


def frames(name: str) -> list[str]:
    """The SVG text of each frame of a cursor (one for a still cursor)."""
    layers, _hot = CURSORS[name]
    if callable(layers):
        return [svg(layers(f)) for f in range(FRAMES)]
    return [svg(layers)]


def svg_files(name: str) -> dict[str, str]:
    """file name -> SVG text, plus metadata.json, for cursors_scalable/<name>/."""
    _layers, (hx, hy) = CURSORS[name]
    lijst = frames(name)
    files, meta = {}, []
    for i, tekst in enumerate(lijst):
        bestand = f"{name}.svg" if len(lijst) == 1 else f"{name}-{i + 1:02d}.svg"
        files[bestand] = tekst
        entry = {"filename": bestand, "hotspot_x": hx, "hotspot_y": hy, "nominal_size": NOMINAL}
        if len(lijst) > 1:
            entry["delay"] = DELAY
        meta.append(entry)
    files["metadata.json"] = json.dumps(meta, indent=4) + "\n"
    return files


INDEX = f"""[Icon Theme]
Name=BugOS
Name[nl]=BugOS
Comment=The BugOS mouse pointer: ink with a crisp white outline, a soft shadow and a red busy ring
Comment[nl]=De BugOS-muisaanwijzer: inkt met een scherpe witte rand, een zachte schaduw en een rode bezig-ring
Inherits=breeze_cursors
"""


# ------------------------------------------------------------------------------------------------- Xcursor

XCURSOR_MAGIC = b"Xcur"
XCURSOR_IMAGE = 0xFFFD0002


def xcursor(images: list[tuple[int, int, int, int, int, int, bytes]]) -> bytes:
    """Build an Xcursor file. images: (nominal size, width, height, xhot, yhot, delay ms, premultiplied ARGB32
    little-endian pixels). Format: libXcursor's file.c (header, table of contents, image chunks)."""
    header_len, toc_len, chunk_header = 16, 12, 36
    pos = header_len + toc_len * len(images)
    toc, chunks = [], []
    for size, w, h, xh, yh, delay, pixels in images:
        assert len(pixels) == w * h * 4
        toc.append(struct.pack("<III", XCURSOR_IMAGE, size, pos))
        chunk = struct.pack("<IIIIIIIII", chunk_header, XCURSOR_IMAGE, size, 1, w, h, xh, yh, delay) + pixels
        chunks.append(chunk)
        pos += len(chunk)
    return struct.pack("<4sIII", XCURSOR_MAGIC, header_len, 0x10000, len(images)) + b"".join(toc) + b"".join(chunks)


def render(tekst: str, size: int):
    """Render SVG text to a QImage of size x size (premultiplied ARGB32)."""
    from PySide6.QtCore import QByteArray, QRectF
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    r = QSvgRenderer(QByteArray(tekst.encode()))
    if not r.isValid():
        raise SystemExit("invalid SVG")
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    r.render(p, QRectF(0, 0, size, size))
    p.end()
    return img


def _pixels(img) -> bytes:
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    w, h = img.width(), img.height()
    bits = bytes(img.constBits())
    stride = img.bytesPerLine()
    if sys.byteorder == "little":
        return b"".join(bits[y * stride:y * stride + w * 4] for y in range(h))
    out = bytearray()   # a big-endian machine: Xcursor wants little-endian words
    for y in range(h):
        for x in range(w):
            out += struct.pack("<I", img.pixel(x, y))
    return bytes(out)


def xcursor_for(name: str) -> bytes:
    _layers, (hx, hy) = CURSORS[name]
    lijst = frames(name)
    delay = DELAY if len(lijst) > 1 else 0
    images = []
    for size in XCURSOR_SIZES:
        s = size / CANVAS
        xh, yh = min(size - 1, round(hx * s)), min(size - 1, round(hy * s))
        for tekst in lijst:
            images.append((size, size, size, xh, yh, delay, _pixels(render(tekst, size))))
    return xcursor(images)


# ------------------------------------------------------------------------------------------------- writing

def expected_tree() -> dict[str, str]:
    """relative path -> text (SVG, metadata, index.theme) for the parts --check compares."""
    tree = {"index.theme": INDEX}
    for name in CURSORS:
        for bestand, tekst in svg_files(name).items():
            tree[f"cursors_scalable/{name}/{bestand}"] = tekst
    return tree


def check() -> int:
    fouten = []
    for rel, tekst in expected_tree().items():
        pad = OUT / rel
        if not pad.is_file() or pad.read_text(encoding="utf-8") != tekst:
            fouten.append(rel)
    for name in CURSORS:
        if not (OUT / "cursors" / name).is_file():
            fouten.append(f"cursors/{name}")
    for alias, doel in ALIASES.items():
        for sub in ("cursors", "cursors_scalable"):
            link = OUT / sub / alias
            if not link.is_symlink() or os.readlink(link) != doel:
                fouten.append(f"{sub}/{alias}")
    if fouten:
        print(f"Out of date ({len(fouten)}): {', '.join(fouten[:12])}. Run: python3 tools/cursors/make.py")
        return 1
    print(f"{THEME}: up to date ({len(CURSORS)} cursors, {len(ALIASES)} aliases)")
    return 0


def main(args: list[str]) -> int:
    if "--check" in args:
        return check()
    from PySide6.QtGui import QGuiApplication
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 (Qt needs it for painting)
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "cursors").mkdir(parents=True)
    (OUT / "cursors_scalable").mkdir()
    for rel, tekst in expected_tree().items():
        pad = OUT / rel
        pad.parent.mkdir(parents=True, exist_ok=True)
        pad.write_text(tekst, encoding="utf-8", newline="\n")
    for name in CURSORS:
        (OUT / "cursors" / name).write_bytes(xcursor_for(name))
    for alias, doel in ALIASES.items():
        for sub in ("cursors", "cursors_scalable"):
            (OUT / sub / alias).symlink_to(doel)
    print(f"{OUT.relative_to(REPO)}: {len(CURSORS)} cursors ({sum(callable(c[0]) for c in CURSORS.values())} "
          f"animated, {FRAMES} frames), {len(ALIASES)} aliases, Xcursor sizes {', '.join(map(str, XCURSOR_SIZES))}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
