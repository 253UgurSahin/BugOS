#!/usr/bin/env python3
"""BugOS window title bars (KWin, Aurorae SVG theme), light and dark.

Writes:
  system_files/usr/share/aurorae/themes/BugOS/       (light)
  system_files/usr/share/aurorae/themes/BugOSDark/   (dark)
  system_files/usr/share/aurorae/themes/BugOSBlack/  (dark with true black, for OLED screens)
each with metadata.desktop, <name>rc, decoration.svg and one SVG per title bar button.

How Aurorae uses these files (the format is KDE's; everything drawn here is our own):
  - decoration.svg is a nine-part frame (KSvg FrameSvg). The parts with prefix "decoration" are the active window,
    "decoration-inactive" the inactive one, "decoration-maximized" a maximized window (only a centre: no shadow, no
    corners). The frame covers the window *and* the padding around it; Aurorae turns the padding into the window
    shadow (PaddingLeft/Right/Top/Bottom in the rc). So the corners and edges hold a soft shadow made of gradients,
    plus the rounded top corners of the title bar.
  - every button SVG has the parts active-center, hover-center, pressed-center, inactive-center and
    deactivated-center, each the size of one button.
  - the colour of the title text is fixed in the rc, so light and dark are two themes. bugos-theme licht|donker
    switches between them (only when the BugOS title bar is in use).
  - the app icon on the left (like Windows 11) is the menu button 'M' (kwinrc ButtonsOnLeft=M). There is no menu.svg
    on purpose: without one, Aurorae draws the window's own icon (v2: FallbackMenuDecorationButton paints
    window()->icon() in the button's rectangle; v1: MenuButton.qml with a Kirigami.Icon). The icon is a square of
    min(ButtonWidthMenu, ButtonHeight), centred in the button, so ButtonWidthMenu sets its size. A click opens the
    window menu; kwinrc keeps CloseOnDoubleClickOnMenu=false, because with it on, KDecoration only opens the menu on
    press-and-hold (a single click would do nothing).

One source: tools/design/tokens.py (so bugos_ui.py) for colours; the button signs are the BugOS line icons
(the same shapes as window-close, window-minimize, window-maximize and window-restore in tools/icons/status_buttons.py).

Usage:  python3 tools/aurorae/make.py
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "design"))

from tokens import LIJN, REPO, kleuren_voor, rgb  # noqa: E402

OUT = REPO / "system_files" / "usr" / "share" / "aurorae" / "themes"

THEMES = {
    # directory name: (visible name, colour set, shadow strength active, inactive, outline). The visible names say
    # 'classic': KDE's list of window decorations also shows BugOS's own decoration (org.bugos.decoration), called
    # just 'BugOS', which is the default. The directory names (the theme ids in kwinrc) stay as they were.
    "BugOS": (("BugOS classic, light", "BugOS klassiek, licht"), "licht", 0.20, 0.10, ("#16171C", 0.14)),
    "BugOSDark": (("BugOS classic, dark", "BugOS klassiek, donker"), "donker", 0.55, 0.32, ("#FFFFFF", 0.10)),
    # dark with true black (OLED): a shadow does not show on black, so the thin light outline carries the edge
    "BugOSBlack": (("BugOS classic, true black", "BugOS klassiek, echt zwart"), "zwart", 0.60, 0.35, ("#FFFFFF", 0.13)),
}

# Sizes in pixels at scale 1.
RADIUS = 10            # rounded top corners of the title bar
SPREAD = 24            # how far the shadow reaches beyond the window
DROP = 4               # the shadow sits this much lower than the window
PAD_SIDE = SPREAD
PAD_TOP = SPREAD - DROP
PAD_BOTTOM = SPREAD + DROP
TITLE_HEIGHT = 38
BUTTON_W = 32           # redesign 2026-12: compact buttons, 32 x 26 like the approved title bar
BUTTON_H = 26
BUTTON_TOP = (TITLE_HEIGHT - BUTTON_H) // 2
BUTTON_RADIUS = 6
ICON = 12              # the 24-grid line icon drawn at this size
ICON_LINE = 3.2        # line width in the 24-grid (1.6 px at 12 px)
APP_ICON = 18          # the app icon on the left (menu button): 16 px in a 32 px bar on Windows 11, so 18 in 38
EDGE_LEFT = 12         # from the left edge of the window to the app icon
ICON_GAP = 8           # between the app icon and the title
EDGE = 8               # length of the stretchable edge parts

# Corner part sizes: they must hold the round shadow around the rounded title bar corner.
CORNER_W = PAD_SIDE + RADIUS
CORNER_TOP_H = PAD_TOP + DROP + RADIUS
BOTTOM_H = PAD_BOTTOM

SIGNS = {
    "close": LIJN["kruis"],
    "minimize": '<path d="M6.5 12H17.5"/>',
    "maximize": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "restore": '<rect x="5" y="9" width="10" height="10" rx="2"/><path d="M9 5.5H16.5A2 2 0 0 1 18.5 7.5V15"/>',
}

# Shadow fall-off from the edge of the (dropped) window outwards: (offset, fraction of the full strength).
FALLOFF = ((0.0, 1.0), (0.18, 0.66), (0.42, 0.30), (0.68, 0.09), (1.0, 0.0))


def _stops(alpha: float, reverse: bool = False, start: float = 0.0) -> str:
    """Gradient stops for the shadow; start > 0 leaves the inside (a fraction of the radius) fully dark."""
    parts = []
    for offset, k in FALLOFF:
        o = start + (1.0 - start) * offset
        if reverse:
            o = 1.0 - o
        parts.append((o, k))
    parts.sort()
    return "".join(f'<stop offset="{o:.4f}" stop-color="#000" stop-opacity="{alpha * k:.4f}"/>' for o, k in parts)


class Svg:
    """Collects parts; each part is a <g id=...> whose first child is a box of exactly the part's size."""

    def __init__(self) -> None:
        self.defs: list[str] = []
        self.parts: list[str] = []
        self.y = 0
        self.n = 0

    def gradient(self, kind: str, attrs: str, stops: str) -> str:
        self.n += 1
        gid = f"g{self.n}"
        self.defs.append(f'<{kind}Gradient id="{gid}" gradientUnits="userSpaceOnUse" {attrs}>{stops}</{kind}Gradient>')
        return f"url(#{gid})"

    def part(self, pid: str, w: float, h: float, body) -> None:
        """body(x, y) returns the SVG of the part placed at (x, y)."""
        x, y = 0, self.y
        self.y += h + 4
        box = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#000" fill-opacity="0"/>'
        self.parts.append(f'<g id="{pid}">{box}{body(x, y)}</g>')

    def text(self) -> str:
        width = 400
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{self.y}" '
            f'viewBox="0 0 {width} {self.y}">\n<defs>{"".join(self.defs)}</defs>\n' + "\n".join(self.parts) + "\n</svg>\n"
        )


def _frame(svg: Svg, prefix: str, colours: dict, alpha: float, outline: tuple) -> None:
    """The nine parts of one window frame. Window coordinates: the window starts PAD_SIDE from the left edge of
    the frame and PAD_TOP from the top; the shadow is the window moved DROP down, fading out over SPREAD."""
    bg = colours["achter"]
    p = prefix + "-"

    def rect(x, y, w, h, fill):
        if isinstance(fill, tuple):  # (colour, opacity): Qt SVG does not read rgba()
            return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill[0]}" fill-opacity="{fill[1]}"/>'
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/>'

    def topleft(x, y):
        cx, cy = x + CORNER_W, y + CORNER_TOP_H  # centre of the shadow's rounded corner
        shade = svg.gradient("radial", f'cx="{cx}" cy="{cy}" r="{RADIUS + SPREAD}"',
                             _stops(alpha, start=RADIUS / (RADIUS + SPREAD)))
        wx, wy = x + PAD_SIDE, y + PAD_TOP  # window corner
        bar = (f"M{wx} {y + CORNER_TOP_H}V{wy + RADIUS}A{RADIUS} {RADIUS} 0 0 1 {wx + RADIUS} {wy}"
               f"H{x + CORNER_W}V{y + CORNER_TOP_H}Z")
        # The outline is a filled ring, not a stroke: a stroke would make the part's box (its size) bigger.
        ring = (f"M{wx - 1} {y + CORNER_TOP_H}V{wy + RADIUS}A{RADIUS + 1} {RADIUS + 1} 0 0 1 {wx + RADIUS} {wy - 1}"
                f"H{x + CORNER_W}V{wy}H{wx + RADIUS}A{RADIUS} {RADIUS} 0 0 0 {wx} {wy + RADIUS}V{y + CORNER_TOP_H}Z")
        return (rect(x, y, CORNER_W, CORNER_TOP_H, shade) + f'<path d="{bar}" fill="{bg}"/>'
                + f'<path d="{ring}" fill="{outline[0]}" fill-opacity="{outline[1]}"/>')

    def top(x, y):
        shadow_top = y + PAD_TOP + DROP
        shade = svg.gradient("linear", f'x1="0" y1="{shadow_top - SPREAD}" x2="0" y2="{shadow_top}"',
                             _stops(alpha, reverse=True))
        wy = y + PAD_TOP
        return (rect(x, y, EDGE, CORNER_TOP_H, shade) + rect(x, wy, EDGE, CORNER_TOP_H - PAD_TOP, bg)
                + rect(x, wy - 1, EDGE, 1, outline))

    def left(x, y):
        shade = svg.gradient("linear", f'x1="{x}" y1="0" x2="{x + PAD_SIDE}" y2="0"', _stops(alpha, reverse=True))
        return (rect(x, y, PAD_SIDE, EDGE, shade) + rect(x + PAD_SIDE, y, RADIUS, EDGE, bg)
                + rect(x + PAD_SIDE - 1, y, 1, EDGE, outline))

    def bottomleft(x, y):
        # Below the window the shadow fades out over SPREAD + DROP (it sits DROP lower), at the sides over SPREAD;
        # the round corner in between is an ellipse with those two radii.
        wb = y                                  # bottom of the window
        cx = x + PAD_SIDE
        reach = SPREAD + DROP
        down = svg.gradient("linear", f'x1="0" y1="{wb}" x2="0" y2="{wb + reach}"', _stops(alpha))
        round_ = svg.gradient("radial", f'cx="{cx}" cy="{wb}" r="{SPREAD}" gradientTransform="translate({cx} {wb}) '
                              f'scale(1 {reach / SPREAD:.4f}) translate({-cx} {-wb})"', _stops(alpha))
        return (rect(x, wb, PAD_SIDE, reach, round_) + rect(cx, wb, RADIUS, reach, down)
                + rect(cx - 1, wb, RADIUS + 1, 1, outline))

    def bottom(x, y):
        down = svg.gradient("linear", f'x1="0" y1="{y}" x2="0" y2="{y + SPREAD + DROP}"', _stops(alpha))
        return rect(x, y, EDGE, BOTTOM_H, down) + rect(x, y, EDGE, 1, outline)

    svg.part(p + "topleft", CORNER_W, CORNER_TOP_H, topleft)
    svg.part(p + "top", EDGE, CORNER_TOP_H, top)
    svg.part(p + "topright", CORNER_W, CORNER_TOP_H, lambda x, y: _mirror(topleft(x, y), x, CORNER_W))
    svg.part(p + "left", CORNER_W, EDGE, left)
    svg.part(p + "center", EDGE, EDGE, lambda x, y: rect(x, y, EDGE, EDGE, bg))
    svg.part(p + "right", CORNER_W, EDGE, lambda x, y: _mirror(left(x, y), x, CORNER_W))
    svg.part(p + "bottomleft", CORNER_W, BOTTOM_H, bottomleft)
    svg.part(p + "bottom", EDGE, BOTTOM_H, bottom)
    svg.part(p + "bottomright", CORNER_W, BOTTOM_H, lambda x, y: _mirror(bottomleft(x, y), x, CORNER_W))


def _mirror(body: str, x: float, w: float) -> str:
    """Flip a part left-right within its own box (gradients in user space flip with it)."""
    return f'<g transform="matrix(-1 0 0 1 {2 * x + w} 0)">{body}</g>'


def decoration(colours: dict, alpha_active: float, alpha_inactive: float, outline: tuple) -> str:
    svg = Svg()
    _frame(svg, "decoration", colours, alpha_active, outline)
    _frame(svg, "decoration-inactive", colours, alpha_inactive, outline)
    svg.part("decoration-maximized-center", EDGE, EDGE,
             lambda x, y: f'<rect x="{x}" y="{y}" width="{EDGE}" height="{EDGE}" fill="{colours["achter"]}"/>')
    return svg.text()


def button(sign: str, colours: dict, close: bool) -> str:
    """One title bar button: a sign, and a rounded patch behind it on hover and press (red for close)."""
    svg = Svg()
    scale = ICON / 24
    states = {
        "active": (None, colours["tekst2"], 1.0),
        "inactive": (None, colours["tekst3"], 1.0),
        "hover": (colours["knop_hoofd"] if close else colours["knop_hover"],
                  colours["accent_tekst"] if close else colours["tekst"], 1.0),
        "pressed": (colours["knop_hoofd_hover"] if close else colours["rand_sterk"],
                    colours["accent_tekst"] if close else colours["tekst"], 1.0),
        "deactivated": (None, colours["tekst3"], 0.4),
    }
    for state, (patch, ink, opacity) in states.items():
        def body(x, y, patch=patch, ink=ink, opacity=opacity):
            out = ""
            if patch:
                out += (f'<rect x="{x}" y="{y}" width="{BUTTON_W}" height="{BUTTON_H}" '
                        f'rx="{BUTTON_RADIUS}" fill="{patch}"/>')
            ix, iy = x + (BUTTON_W - ICON) / 2, y + (BUTTON_H - ICON) / 2
            out += (f'<g transform="translate({ix} {iy}) scale({scale:.4f})" fill="none" stroke="{ink}" '
                    f'stroke-width="{ICON_LINE}" stroke-linecap="round" stroke-linejoin="round" '
                    f'opacity="{opacity}">{sign}</g>')
            return out
        svg.part(f"{state}-center", BUTTON_W, BUTTON_H, body)
    return svg.text()


def rc(colours: dict) -> str:
    def c(name: str) -> str:
        return ",".join(str(v) for v in rgb(colours[name]))

    return f"""# BugOS title bar (made by tools/aurorae/make.py; do not edit by hand)
[General]
ActiveTextColor={c("tekst")}
InactiveTextColor={c("tekst3")}
UseTextShadow=false
HaloActive=false
HaloInactive=false
TitleAlignment=Left
TitleVerticalAlignment=Center
Animation=120
Shadow=true
DecorationPosition=0

[Layout]
BorderLeft=0
BorderRight=0
BorderBottom=0
TitleEdgeTop=0
TitleEdgeBottom=0
TitleEdgeLeft={EDGE_LEFT}
TitleEdgeRight=4
TitleEdgeTopMaximized=0
TitleEdgeBottomMaximized=0
TitleEdgeLeftMaximized={EDGE_LEFT}
TitleEdgeRightMaximized=4
TitleBorderLeft={ICON_GAP}
TitleBorderRight=12
TitleHeight={TITLE_HEIGHT}
ButtonWidth={BUTTON_W}
ButtonWidthMenu={APP_ICON}
ButtonHeight={BUTTON_H}
ButtonSpacing=0
ButtonMarginTop={BUTTON_TOP}
ButtonMarginTopMaximized={BUTTON_TOP}
ExplicitButtonSpacer=8
PaddingLeft={PAD_SIDE}
PaddingRight={PAD_SIDE}
PaddingTop={PAD_TOP}
PaddingBottom={PAD_BOTTOM}
"""


def metadata(directory: str, names: tuple[str, str]) -> str:
    """metadata.desktop: the name in English with a Dutch translation (the other languages: docs/TRANSLATING.md)."""
    return f"""[Desktop Entry]
Name={names[0]}
Name[nl]={names[1]}
Comment=The earlier BugOS title bar (an Aurorae theme). The default is the BugOS window decoration.
Comment[nl]=De eerdere titelbalk van BugOS (een Aurorae-thema). Standaard is de vensterdecoratie BugOS.
X-KDE-PluginInfo-Name={directory}
X-KDE-PluginInfo-Author=BugOS
X-KDE-PluginInfo-License=PolyForm-Noncommercial-1.0.0
"""


def main() -> None:
    for directory, (visible, scheme, a_active, a_inactive, outline) in THEMES.items():
        colours = kleuren_voor(scheme)
        target = OUT / directory
        target.mkdir(parents=True, exist_ok=True)
        files = {
            "metadata.desktop": metadata(directory, visible),
            f"{directory}rc": rc(colours),
            "decoration.svg": decoration(colours, a_active, a_inactive, outline),
        }
        for name, sign in SIGNS.items():
            files[f"{name}.svg"] = button(sign, colours, name == "close")
        for name, text in files.items():
            (target / name).write_text(text, encoding="utf-8")
        print(f"{target.relative_to(REPO)}: {', '.join(sorted(files))}")


if __name__ == "__main__":
    main()
