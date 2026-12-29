"""The title bar of the BugOS apps: one 38 px bar per window (design canvas step 2, docs/BRAND.md).

Apps get this from bugos_ui (from bugos_ui import TitleBar), like the rest of the shell; this file belongs to it.

One bar does everything the old KWin bar, the tab row and the menu bar did together. Three zones:

    | left: menu or back, the title, or tabs | centre: search, segment or name | right: actions, 12 px, min max close |

The centre zone is truly centred on the window: both side zones get the same width (side_width, or the wider of the
two). When space runs out, the right zone keeps its room and stays on the bar; the title or the centre gives way (cut
off with '…') and keeps 12 px from it. A title too narrow to mean something is not shown at all (never a lone '…').
A search field (TitleSearch) shrinks from its designed width to its minimum, then folds into a magnifier button that
opens it over the bar (set_search). The window buttons are painted here (QPainter in logical pixels, snapped to
device pixels, so they stay crisp at 125, 150 or 200 %) and only show when no other title bar is drawn above the window
(own_title_bar_active()), so a window never gets two sets of window buttons. The bar itself always shows: it carries
the tabs and the search field.

Behaviour, like a server-side bar:
- drag the bar to move the window (startSystemMove once the pointer moved past the drag distance; never on the press
  itself, which would swallow the second click of a double-click);
- double-click toggles maximize (only for a window that can change its size, and not in full screen: there the app
  decides, through on_fullscreen_double_click; a full-screen window is not dragged either);
- right-click opens KWin's window menu (show_window_menu, which tests can replace), except on a child with a
  menu of its own, such as the search field. Known limit: KWin opens that menu at the window's top-left corner, not
  under the pointer as a server-side bar does (see show_window_menu);
- an inactive window dims its title and glyphs; a full-screen window hides the bar (except the overlay bar of Videos).

Sizes and glyphs come from bugos_ui.TITLE_BAR and bugos_ui.WINDOW_GLYPHS, colours from bugos_ui.K at paint time, so a
switch between light, dark and true black needs no rebuild.
"""

from __future__ import annotations

import math
import os
import re
from pathlib import Path

import shiboken6
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QHBoxLayout, QLabel, QLineEdit, QMenu, QProxyStyle, QSizePolicy, QStyle,
    QStyleFactory, QTabBar, QToolButton, QWidget,
)

import bugos_ui  # SCHAAL and the theme via the module: maak_app sets them when the app starts
from bugos_ui import K, TITLE_BAR, WINDOW_GLYPHS, button_text, name_clear_button, platte_tip, px, ring_zichtbaar, selection_css, t

# The list of apps that draw their own bar (one desktop id per line). The BugOS KWin decoration reads the same file
# and leaves out its own bar for these apps; see own_title_bar_active().
OWN_TITLE_BAR_LIST = Path("/usr/share/bugos/own-title-bar")
# The KWin decoration plugin that knows about the list. Under any other decoration (Aurorae, Breeze) KWin draws a bar
# with window buttons itself.
DECORATION = "org.bugos.decoration"
OVER_VIDEO = "#FFFFFF"   # text and glyphs of the see-through bar: it lies on a dark strip in every theme (B399)


# ============================================================================== who draws the window buttons ===

def _kwinrc_library() -> str:
    """The decoration library in kwinrc [org.kde.kdecoration2]: the user's own file first, then XDG_CONFIG_DIRS
    (Plasma puts ~/.config/kdedefaults there), then /etc/xdg."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    mappen = [config] + [Path(m) for m in (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if m]
    for m in mappen:
        waarde = bugos_ui._lees_kdeglobals(m / "kwinrc").get("org.kde.kdecoration2", {}).get("library")
        if waarde is not None:
            # Also an empty one: 'library[$d]' hides the system's choice, and KWin then falls back to Breeze.
            return waarde
    return ""


def own_title_bar_ids() -> set[str]:
    """The desktop ids in the own-title-bar list (BUGOS_OWN_TITLE_BAR_LIST overrides the path, for tests)."""
    pad = Path(os.environ.get("BUGOS_OWN_TITLE_BAR_LIST") or OWN_TITLE_BAR_LIST)
    try:
        regels = pad.read_text(encoding="utf-8").splitlines()
    except OSError:
        return set()
    return {r.split("#", 1)[0].strip() for r in regels} - {""}


def own_title_bar_active(app_id: str | None = None) -> bool:
    """Does this app draw its own window buttons? Only when nothing else draws a bar above the window:

    - BUGOS_TITLEBAR=own says yes, BUGOS_TITLEBAR=kwin says no (previews and tests);
    - on the offscreen platform (tests, screenshots) there is no window manager at all: yes;
    - otherwise only when KWin runs the BugOS decoration and this app is on its list. Under Aurorae or Breeze KWin
      draws its own bar with buttons, and two sets of buttons would be wrong.

    app_id: the desktop id (bugos-settings); by default the one maak_app gave the app."""
    keuze = os.environ.get("BUGOS_TITLEBAR", "")
    if keuze == "own":
        return True
    if keuze == "kwin":
        return False
    if QGuiApplication.platformName() == "offscreen":
        return True
    if app_id is None:
        app_id = QGuiApplication.desktopFileName()
    # Some apps give maak_app 'bugos-pdf.desktop'; Qt keeps that suffix here, but the Wayland app id (what KWin and
    # the decoration see) has none.
    app_id = (app_id or "").removesuffix(".desktop")
    return _kwinrc_library() == DECORATION and bool(app_id) and app_id in own_title_bar_ids()


def show_window_menu(bar: QWidget | None = None) -> None:
    """Open KWin's window menu (move, size, keep above, on all desktops ...), as a right-click on any title bar does.
    A module-level function so tests can replace it. Asynchronous: the bar never waits for KWin.

    Known limit: the 'Window Operations Menu' shortcut runs KWin's Workspace::slotWindowOperations, which opens the
    menu at the top-left corner of the window's client area, not at the pointer. A right-click near the close button
    of a wide window therefore opens the menu far to the left of the click. A server-side bar opens it under the
    pointer (Workspace::showWindowMenu with the cursor position). Phase 2: the org.bugos.decoration plugin, or a
    small KWin script reached over D-Bus, calls showWindowMenu with a rect at the cursor. docs/TESTING.md has the
    check on real hardware."""
    del bar
    invoke_kwin("Window Operations Menu")


def show_snap_layouts() -> None:
    """The halves and quarters of the screen under the maximize button (the KWin script bugos_snaplayouts), as the title
    bar of any other window does when the pointer rests on that button (decoration/src/button.cpp)."""
    invoke_kwin("BugOS Snap Layouts Pointer")


def invoke_kwin(action: str) -> None:
    """Run an action of KWin, without waiting for it."""
    try:
        from PySide6.QtDBus import QDBusConnection, QDBusMessage
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return
        call = QDBusMessage.createMethodCall("org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component",
                                             "invokeShortcut")
        call.setArguments([action])
        bus.send(call)
    except Exception:  # noqa: BLE001  (no QtDBus or no KWin: the keys and the buttons still work)
        pass


# ====================================================================================================== colours ===

def stage_tokens() -> dict[str, str]:
    """The colours of a bar on a dark stage (the Photos viewer, canvas step 8): the dark theme's tokens in every
    theme. In dark and true black that is K itself; in light it is the dark palette (KLEUREN['donker'])."""
    return K if bugos_ui.DONKER else bugos_ui.KLEUREN["donker"]


def _tokens(w: QWidget | None = None) -> dict[str, str]:
    """The colour tokens for widget w, from the TitleBar it sits in: the bar's own palette (set_palette, the
    terminal's dark bar over a dark terminal while BugOS is light), else the dark tokens of a bar on a dark stage
    (set_stage, the Photos viewer: stage_tokens()), otherwise the app's K."""
    while w is not None:
        if isinstance(w, TitleBar):
            if w.colours is not None:
                return w.colours
            return stage_tokens() if w.stage else K
        w = w.parentWidget()
    return K


# The colours a part of a title bar paints with (the name the stage mode of Photos and Videos uses).
bar_tokens = _tokens


def _on_tokens(w: QWidget) -> dict[str, str]:
    """The same for a part of the bar that is on: the open tab, a view that you chose, the open menu. Its soft tile is (nearly) the bar's
    own colour in a contrast theme (B701)."""
    return bugos_ui.row_colors(True, _tokens(w))


def _kleur(naam: str | QColor, w: QWidget | dict[str, str] | None = None) -> QColor:
    """A colour: a token name (looked up for widget w, see _tokens, or in a token dict w), a #hex or a QColor."""
    if isinstance(naam, QColor):
        return QColor(naam)
    tokens = w if isinstance(w, dict) else _tokens(w)
    return QColor(tokens.get(naam, naam))


def _is_dark(w: QWidget | None = None) -> bool:
    """Is widget w on a dark bar? (The palette it gets from _tokens, not only the app's theme.)"""
    return QColor(_tokens(w)["achter"]).lightness() < 128


def _meng(a: QColor, b: QColor, f: float) -> QColor:
    """a over b with weight f (0..1)."""
    return QColor(round(a.red() * f + b.red() * (1 - f)), round(a.green() * f + b.green() * (1 - f)),
                  round(a.blue() * f + b.blue() * (1 - f)))


# ======================================================================================================= glyphs ===
# The glyphs are tiny SVG drawings on the 24 grid (WINDOW_GLYPHS). Not QSvgRenderer: we draw them with a real
# TITLE_BAR['glyph_line'] stroke at any size, and put every straight horizontal or vertical stroke on whole device
# pixels, so a 1.6 px line is one sharp pixel row plus a soft edge instead of two grey rows (at 100 % as at 150 %).

_TAG = re.compile(r"<(\w+)\s+([^>]*?)/?>")
_ATTR = re.compile(r'([\w-]+)="([^"]*)"')
_TOKEN = re.compile(r"[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_GLYPH_CACHE: dict[str, list] = {}


def _parse_path(d: str) -> list[list[tuple]]:
    """An SVG path (M m L l H h V v A a Z z) as subpaths of segments ('L', p0, p1) and ('A', p0, p1, sweep)."""
    tokens = _TOKEN.findall(d)
    i, cmd = 0, ""
    x = y = sx = sy = 0.0
    subpaths: list[list[tuple]] = []
    huidig: list[tuple] = []

    def num() -> float:
        nonlocal i
        v = float(tokens[i])
        i += 1
        return v

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
        rel = cmd.islower()
        c = cmd.upper()
        if c == "M":
            nx, ny = num(), num()
            x, y = (x + nx, y + ny) if rel else (nx, ny)
            sx, sy = x, y
            if huidig:
                subpaths.append(huidig)
            huidig = []
            cmd = "l" if rel else "L"   # more pairs after a moveto are linetos
        elif c in "LHV":
            if c == "L":
                nx, ny = num(), num()
                nx, ny = (x + nx, y + ny) if rel else (nx, ny)
            elif c == "H":
                nx, ny = (x + num() if rel else num()), y
            else:
                nx, ny = x, (y + num() if rel else num())
            huidig.append(("L", (x, y), (nx, ny)))
            x, y = nx, ny
        elif c == "A":
            straal, _ry, _draai, groot = num(), num(), num(), num()   # circular arcs only (rx is used)
            sweep = num()
            nx, ny = num(), num()
            nx, ny = (x + nx, y + ny) if rel else (nx, ny)
            huidig.append(("A", (x, y), (nx, ny), sweep, straal, groot))
            x, y = nx, ny
        elif c == "Z":
            if (x, y) != (sx, sy):
                huidig.append(("L", (x, y), (sx, sy)))
            x, y = sx, sy
        else:
            raise ValueError(f"unsupported path command {cmd!r} in {d!r}")
    if huidig:
        subpaths.append(huidig)
    return subpaths


def _shapes(svg: str) -> list:
    vormen = _GLYPH_CACHE.get(svg)
    if vormen is None:
        vormen = []
        for tag, attrs in _TAG.findall(svg):
            a = {k: v for k, v in _ATTR.findall(attrs)}
            if tag == "path":
                vormen.append(("path", _parse_path(a["d"])))
            elif tag == "rect":
                vormen.append(("rect", float(a["x"]), float(a["y"]), float(a["width"]), float(a["height"]),
                               float(a.get("rx", 0))))
            elif tag == "circle":
                vormen.append(("circle", float(a["cx"]), float(a["cy"]), float(a["r"])))
        _GLYPH_CACHE[svg] = vormen
    return vormen


def glyph_path(glyph: str, rect: QRectF, line: float, p: QPainter | None = None) -> QPainterPath:
    """The glyph (a name in WINDOW_GLYPHS or an SVG snippet on the 24 grid) scaled into rect, with its straight
    strokes snapped to the device pixels of painter p (no painter: not snapped)."""
    svg = WINDOW_GLYPHS.get(glyph, glyph)
    s = rect.width() / 24.0
    if p is not None:
        tr = p.deviceTransform()
        mx, my, dx, dy = tr.m11() or 1.0, tr.m22() or 1.0, tr.dx(), tr.dy()
    else:
        mx = my = 1.0
        dx = dy = 0.0

    def snap(c: float, m: float, d: float) -> float:
        """Move the centre c of a stroke so its first edge lands on a device pixel."""
        if p is None:
            return c
        rand = (c - line / 2) * m + d
        return (round(rand) - d) / m + line / 2

    def X(v: float) -> float:  # noqa: N802
        return rect.x() + v * s

    def Y(v: float) -> float:  # noqa: N802
        return rect.y() + v * s

    pad = QPainterPath()
    for vorm in _shapes(svg):
        if vorm[0] == "rect":
            _, x, y, w, h, rx = vorm
            x0, x1 = snap(X(x), mx, dx), snap(X(x + w), mx, dx)
            y0, y1 = snap(Y(y), my, dy), snap(Y(y + h), my, dy)
            pad.addRoundedRect(QRectF(x0, y0, x1 - x0, y1 - y0), rx * s, rx * s)
        elif vorm[0] == "circle":
            _, cx, cy, r = vorm
            pad.addEllipse(QPointF(X(cx), Y(cy)), r * s, r * s)
        else:
            for sub in vorm[1]:
                # Which points lie on a horizontal (snap y) or vertical (snap x) straight stroke?
                punten = [sub[0][1]] + [seg[2] for seg in sub]
                snap_x, snap_y = set(), set()
                for n, seg in enumerate(sub):
                    if seg[0] != "L":
                        continue
                    (ax, ay), (bx, by) = seg[1], seg[2]
                    if abs(ay - by) < 1e-6:
                        snap_y |= {n, n + 1}
                    elif abs(ax - bx) < 1e-6:
                        snap_x |= {n, n + 1}
                echt = [QPointF(snap(X(px_), mx, dx) if n in snap_x else X(px_),
                                snap(Y(py_), my, dy) if n in snap_y else Y(py_))
                        for n, (px_, py_) in enumerate(punten)]
                pad.moveTo(echt[0])
                for n, seg in enumerate(sub):
                    a, b = echt[n], echt[n + 1]
                    if seg[0] == "L":
                        pad.lineTo(b)
                        continue
                    sweep = seg[3]
                    if abs(abs(seg[2][0] - seg[1][0]) - seg[4]) > 1e-6 or abs(abs(seg[2][1] - seg[1][1]) - seg[4]) > 1e-6:
                        _arc(pad, a, b, seg[4] * s, bool(seg[5]), bool(sweep))   # any other circular arc
                        continue
                    # A quarter circle from a to b: its centre is one of the two other corners of their box.
                    keuzes = (QPointF(a.x(), b.y()), QPointF(b.x(), a.y()))
                    mid = next((c for c in keuzes if ((a.x() - c.x()) * (b.y() - c.y())
                                                      - (a.y() - c.y()) * (b.x() - c.x()) > 0) == bool(sweep)),
                               keuzes[0])
                    k = 0.5523
                    c1 = QPointF(a.x() + k * (b.x() - mid.x()), a.y() + k * (b.y() - mid.y()))
                    c2 = QPointF(b.x() + k * (a.x() - mid.x()), b.y() + k * (a.y() - mid.y()))
                    pad.cubicTo(c1, c2, b)
    return pad


# The line of a detailed 14 px action glyph (the PDF reader's printer): with the real 1.6 px of TITLE_BAR glyph_line
# its gaps of about 1.75 px close up into a blot at 100 % and 150 %. 1.6 x 14/24 (the canvas' own line, 0.93) is too
# faint next to the other glyphs; 1.2 keeps the gaps open at every scale.
DETAIL_LINE = 1.2


def _arc(path: QPainterPath, a: QPointF, b: QPointF, r: float, large: bool, sweep: bool) -> None:
    """A circular SVG arc from a (the current point) to b with radius r (the refresh glyph's open circle): of the two
    circles through a and b, the one that gives the large or small arc in the sweep direction (sweep: clockwise on
    screen)."""
    mx, my = (a.x() + b.x()) / 2, (a.y() + b.y()) / 2
    dx, dy = b.x() - a.x(), b.y() - a.y()
    half = math.hypot(dx, dy) / 2
    if half < 1e-9:
        return
    r = max(r, half)
    h = math.sqrt(max(0.0, r * r - half * half))
    nx, ny = -dy / (2 * half), dx / (2 * half)
    for sign in (1, -1):
        cx, cy = mx + sign * h * nx, my + sign * h * ny
        start = math.degrees(math.atan2(a.y() - cy, a.x() - cx))
        sweep_angle = math.degrees(math.atan2(b.y() - cy, b.x() - cx)) - start   # clockwise on screen is positive
        if sweep and sweep_angle < 0:
            sweep_angle += 360
        elif not sweep and sweep_angle > 0:
            sweep_angle -= 360
        if (abs(sweep_angle) > 180) == large or h < 1e-9:
            break
    # QPainterPath angles turn counter-clockwise on screen.
    path.arcTo(QRectF(cx - r, cy - r, 2 * r, 2 * r), -start, -sweep_angle)


def paint_glyph(p: QPainter, glyph: str, rect: QRectF, colour: QColor | str, line: float | None = None) -> None:
    """Draw a title bar glyph into rect (square, logical px) with a real line of `line` px (default glyph_line)."""
    line = TITLE_BAR["glyph_line"] if line is None else line
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(_kleur(colour), line)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(glyph_path(glyph, rect, line, p))
    p.restore()


# Text in the bar is TITLE_BAR title_px (12.5 px), and Qt cannot set that size: QFont rounds a pixel size (also one
# that comes from points or a style sheet) to whole pixels, so 12.5 becomes 13 and "Instellingen" gets 3 px wider than
# in the design. So the bar paints its text with a font TEXT_SCALE times larger, scaled down by the painter: the glyphs
# then come out at exactly 12.5 px (18.75 device px at 150 %), with the same advances as in the browser.
TEXT_SCALE = 4


def text_px() -> float:
    """The size of the bar's text in logical px (12.5, grows with 'Large letters')."""
    return TITLE_BAR["title_px"] * bugos_ui.SCHAAL


def bar_font(weight: int = TITLE_BAR["title_weight"], size: float | None = None) -> QFont:
    """The font to paint bar text with: TEXT_SCALE times `size` (default text_px()); paint it scaled by 1/TEXT_SCALE."""
    app = QApplication.instance()
    f = QFont(app.font() if app is not None else QFont())
    f.setPixelSize(round((size or text_px()) * TEXT_SCALE))
    f.setWeight(QFont.Weight(weight))
    # Set explicitly: a font without its own stretch takes the stretch of the widget it is painted on (TitleSearch
    # narrows its typed text to 12.5/13), which would squeeze the hint by 4 %.
    f.setStretch(QFont.Stretch.Unstretched)
    return f


def text_width(text: str, weight: int = TITLE_BAR["title_weight"], size: float | None = None) -> float:
    """How wide `text` is in logical px at the bar's real text size."""
    return QFontMetricsF(bar_font(weight, size)).horizontalAdvance(text) / TEXT_SCALE


def baseline(rect: QRectF, fm: QFontMetricsF, scale: float = 1.0, device_scale: float = 1.0,
             device_dy: float = 0.0) -> float:
    """Where the baseline of one line of bar text goes in rect (logical px), the way Chromium places the text of the
    design canvas: a line box of ascent + descent, each rounded to whole logical px, centred in rect.

    fm: the metrics of the painted font, which is `scale` times the real size (TEXT_SCALE for bar_font()).

    Above 100 % Chromium on Linux positions text with subpixel precision, and then, when the descent was rounded down,
    it moves one px from the ascent to the descent (so a descender is never cut off): the line sits 1 px higher than
    at 100 %. At 100 % the 12.5 px title gets its baseline at 23.5 and Chromium paints it at 23; above 100 % at 22.5.
    The result is snapped to the nearest device pixel, a tie going up: 23 at 100 %, 22.67 at 150 %, 22.5 at 200 %, the
    canvas at those scales within one device pixel."""
    oprijzen, dalen = fm.ascent() / scale, fm.descent() / scale
    boven, onder = math.floor(oprijzen + 0.5), math.floor(dalen + 0.5)
    if device_scale > 1.0 and onder and onder < dalen and boven >= 1:
        boven, onder = boven - 1, onder + 1
    logisch = rect.y() + (rect.height() - boven - onder) / 2 + boven
    return (math.ceil(logisch * device_scale + device_dy - 0.5) - device_dy) / device_scale


def fitted_font(size: float, weight: int = 400) -> QFont:
    """A font for a widget that draws its own text (QLineEdit, QLabel) at a size between two whole pixels: QFont only
    knows whole pixels, so 12.5 px becomes 13 and 11.5 becomes 12. This takes the nearest whole pixel size and narrows
    it to size/pixels (QFont.setStretch), so the text is as wide as the canvas' text. A style sheet that sets the
    font-size to the same whole pixels keeps the stretch (a style sheet cannot set one)."""
    pixels = max(1, math.floor(size + 0.5))
    f = QFont(bar_font(weight, size))
    f.setPixelSize(pixels)
    f.setStretch(max(1, round(100 * size / pixels)))
    return f


def draw_text(p: QPainter, rect: QRectF, text: str, colour: QColor | str, weight: int = TITLE_BAR["title_weight"],
              size: float | None = None, centre: bool = False) -> None:
    """Paint one line of bar text in rect, vertically centred like a browser centres a line box (baseline()), the
    baseline on a whole device pixel; cut off with '…' when it does not fit."""
    f = bar_font(weight, size)
    fm = QFontMetricsF(f)
    k = 1 / TEXT_SCALE
    tekst = fm.elidedText(text, Qt.TextElideMode.ElideRight, max(0.0, rect.width() / k))
    breed = fm.horizontalAdvance(tekst) * k
    x = rect.x() + ((rect.width() - breed) / 2 if centre else 0)
    tr = p.deviceTransform()
    basis = baseline(rect, fm, TEXT_SCALE, tr.m22() or 1.0, tr.dy())
    p.save()
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.translate(x, basis)
    p.scale(k, k)
    p.setFont(f)
    p.setPen(_kleur(colour))
    p.drawText(QPointF(0, 0), tekst)
    p.restore()


# ====================================================================================================== buttons ===

class BarButton(QAbstractButton):
    """A painted button of the bar: a glyph on a rounded tile that only shows on hover, pressed or checked.

    kind: 'window' (minimize, maximize), 'close' (red on hover), 'action' (36x30, 14 px glyph), 'menu' or 'back'
    (32x30, 14 px glyph), 'tab' (the 28x28 '+' next to tabs, 13 px glyph), 'step' (32x30 with a 1 px rand border:
    the text editor's previous and next difference)."""

    def __init__(self, glyph: str, tip: str, kind: str = "action", parent: QWidget | None = None):
        super().__init__(parent)
        self.glyph = glyph
        self.kind = kind
        if kind == "step":
            bugos_ui.ring_around(self, px(TITLE_BAR["button_radius"]), only_contrast=True)
        self.overlay = False
        self._hover = False
        self.lit = False       # see set_lit()
        # The glyph's line in logical px at scale 1 (None: TITLE_BAR glyph_line). A detailed 14 px glyph such as the
        # PDF reader's printer gets a thinner line, or its small gaps fill up (add_action(line=...)).
        self.line: float | None = None
        # The glyph colour at rest, a token name (None: tekst2, or tekst3 for the '+'). The PDF reader's canvas draws
        # its ≡ in tekst, and so do steps 8 to 10 next to an app's name (add_menu(ink=...); `ink` is the same).
        self.rest_ink: str | None = None
        # The tab bar's own x: at rest tekst3 softened toward the tab's tile (the canvas' '×' is #868C98 on knop).
        self.soft_on: str | None = None
        if kind in ("window", "close"):
            w, h = TITLE_BAR["window_button"]
            self.glyph_px = TITLE_BAR["glyph"]
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # never takes the focus: Tab starts in the content
        elif kind in ("menu", "back", "step"):
            w, h = TITLE_BAR["menu_button"]
            self.glyph_px = TITLE_BAR["menu_glyph"]
            self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        elif kind == "tab":
            w = h = TITLE_BAR["tab_height"]
            self.glyph_px = 13
            self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        else:
            w, h = TITLE_BAR["action_button"]
            self.glyph_px = TITLE_BAR["menu_glyph"]
            self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        # With large letters it grows from the size it once had: the room of the bar is for the text then.
        self.setFixedSize(min(px(w), max(w, px(w * 0.75))), px(h))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.set_tip(tip)

    @property
    def ink(self) -> str:
        """The glyph colour at rest (see rest_ink)."""
        return self.rest_ink or ("tekst3" if self.kind == "tab" else "tekst2")

    @ink.setter
    def ink(self, naam: str | None) -> None:
        self.rest_ink = naam

    def set_tip(self, tip: str) -> None:
        self.setToolTip(platte_tip(tip))
        self.setAccessibleName(tip)

    def set_lit(self, on: bool) -> None:
        """It looks chosen: the ≡ while its menu is open, the magnifier while there is a search. Not with setCheckable(): a screen
        reader calls a button that can be on or off a check box (B705)."""
        if on != self.lit:
            self.lit = on
            self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return self.size()

    def event(self, e) -> bool:
        # Our own hover state (not underMouse()): a test can send an Enter event, and it is the same thing.
        if e.type() in (QEvent.Type.Enter, QEvent.Type.HoverEnter):
            if not self._hover:
                self._hover = True
                self.update()
        elif e.type() in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
            if self._hover:
                self._hover = False
                self.update()
        return super().event(e)

    def _window_active(self) -> bool:
        w = self.window()
        return w is None or w.isActiveWindow()

    def _strong(self) -> bool:
        """It is on, and has a tile that stands out from the bar (a contrast theme)."""
        return bool(bugos_ui.CONTRAST) and self.isEnabled() and not self.overlay and (self.lit or self.isChecked())

    def colours(self) -> tuple[QColor | None, QColor]:
        """(tile colour or None, glyph colour) for the state the button is in now."""
        actief = self._window_active()

        def k(naam: str) -> QColor:
            return _kleur(naam, self)
        if self.overlay:
            wit = QColor(OVER_VIDEO)
            if self.isDown() or self._hover:
                if self.kind == "close":
                    return k("knop_hoofd_druk" if self.isDown() else "knop_hoofd"), k("accent_tekst")
                tegel = QColor(wit)
                tegel.setAlphaF(0.22 if self.isDown() else 0.14)
                return tegel, wit
            return None, wit
        if not self.isEnabled():
            # Dimmed: halfway between tekst3 and the bar (the canvas draws Back without history like this).
            return None, _meng(k("tekst3"), k("achter"), 0.5)
        if self.kind == "close" and (self._hover or self.isDown()):
            return k("knop_hoofd_druk" if self.isDown() else "knop_hoofd"), k("accent_tekst")
        if self.kind == "step" and not (self.isDown() or self._hover):
            return None, k("tekst2" if actief else "tekst3")
        if self._strong():
            on = _on_tokens(self)
            return QColor(on["knop"]), QColor(on["tekst"])
        if self.isDown():
            return k("knop_druk"), k("tekst")
        if self._hover:
            return k("knop_hover"), k("tekst")
        if self.lit or self.isChecked():
            # The open ≡ menu (step 2: knop_hover); a chosen toggle such as Files' grid view (step 3: knop).
            return k("knop_hover" if self.kind == "menu" else "knop"), k("tekst")
        if self.soft_on is not None:
            under = _on_tokens(self) if self.soft_on == "knop" else _tokens(self)     # (knop: on the open tab)
            return None, _meng(QColor(under["tekst3"]), QColor(under[self.soft_on]), 0.8)
        if not actief:
            return None, k("tekst3")
        if self.rest_ink is not None:
            return None, k(self.rest_ink)
        if self.kind == "tab":
            return None, k("tekst3")   # the canvas draws the '+' after the tabs in tekst3
        return None, k("tekst2")

    def paintEvent(self, _e) -> None:  # noqa: N802 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tegel, inkt = self.colours()
        r = QRectF(self.rect())
        straal = px(TITLE_BAR["button_radius"])
        if tegel is not None:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tegel)
            p.drawRoundedRect(r, straal, straal)
        if self.kind == "step" and not self.overlay:
            # A 1 px border inside the button (box-sizing: border-box), on a device pixel.
            lijn = 1 / max(1.0, p.deviceTransform().m11())
            p.setPen(QPen(_kleur("rand", self), lijn))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(lijn / 2, lijn / 2, -lijn / 2, -lijn / 2), straal - lijn / 2,
                              straal - lijn / 2)
        if ring_zichtbaar(self):
            on = self._strong()
            bugos_ui.paint_ring(p, r, straal, inkt if on else QColor(OVER_VIDEO) if self.overlay
                                else _kleur("accent" if tegel is None else "accent_gekozen", self), on)
        g = px(self.glyph_px)
        vak = QRectF((r.width() - g) / 2, (r.height() - g) / 2, g, g)
        lijn = TITLE_BAR["glyph_line"] if self.line is None else self.line
        paint_glyph(p, self.glyph, vak, inkt, lijn * bugos_ui.SCHAAL)
        p.end()


class SearchButton(BarButton):
    """The magnifier a TitleSearch folds into when the bar is too narrow for it (36x30, like the bar's actions). A
    click, Enter or typing a letter opens the field over the bar; the letter goes into the field. It shows the 'on'
    tile (knop) while the folded field holds a search; Escape on it clears that search. Its tooltip is the field's,
    also when the app sets that later."""

    def __init__(self, bar: "TitleBar", field: "TitleSearch"):
        super().__init__("search", "", "action")
        self.setToolTip(field.toolTip() or t("Zoeken", "Search"))
        self.setObjectName("titlebar_search_button")
        self.field = field
        self.setAccessibleName(field.accessibleName() or t("Zoeken", "Search"))
        self.bar = bar
        self.quiet = False   # the focus comes back here after Escape: do not open again
        self.clicked.connect(lambda _c=False: bar.open_search())
        field.installEventFilter(self)

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        if obj is self.field and e.type() == QEvent.Type.ToolTipChange:
            self.setToolTip(self.field.toolTip() or t("Zoeken", "Search"))
        return False

    def sync_lit(self) -> None:
        """Lit (the 'on' tile) while the field holds a search."""
        self.set_lit(bool(self.field.text()))

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.sync_lit()

    def paintEvent(self, e) -> None:  # noqa: N802 (Qt name)
        # The field's text now, not only what textChanged said: an app can clear it with its signals blocked (Files
        # going to another folder, the Store choosing a topic).
        self.sync_lit()
        super().paintEvent(e)

    def focusInEvent(self, e) -> None:  # noqa: N802
        """The folded field's focus proxy: an app's setFocus() on the field (Ctrl+F through a QShortcut, which calls
        Qt's own setFocus) lands here and opens the field. Tab, a click or the window coming back do not."""
        super().focusInEvent(e)
        if not self.quiet and e.reason() in (Qt.FocusReason.OtherFocusReason, Qt.FocusReason.ShortcutFocusReason):
            QTimer.singleShot(0, self.bar, self.bar.open_search)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        if e.key() == Qt.Key.Key_Escape and e.modifiers() == Qt.KeyboardModifier.NoModifier and self.field.text():
            # The second Escape (the first folded the field and kept its search): clear the search.
            self.field.clear()
            e.accept()
            return
        tekst = e.text()
        if tekst and tekst.isprintable() and not tekst.isspace() and not (
                e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
                                 | Qt.KeyboardModifier.MetaModifier)):
            self.click()
            if self.field.hasFocus() or not self.field.is_folded():
                self.field.insert(tekst)
            return
        super().keyPressEvent(e)


class WindowButtons(QWidget):
    """Minimize, maximize (or restore) and close, in Windows order, flush right. Hidden when another title bar already
    has them (own_title_bar_active() is False).

    spacing: the room between two buttons (logical px at scale 1). The canvas has two rhythms: bars laid out with the
    4 px gap (step 2, Files, the text editor, the terminal) put the buttons 36 px apart; bars without one (Settings,
    PDF, Calculator, Music, Store) 32 px apart, touching."""

    NAMES = ("min", "max", "close")

    def __init__(self, buttons: tuple[str, ...] = NAMES, parent: QWidget | None = None, spacing: int = 0):
        super().__init__(parent)
        self.setObjectName("titlebar_window_buttons")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(spacing) if spacing else 0)
        self.min = BarButton("minimize", t("Minimaliseren", "Minimize"), "window")
        self.max = BarButton("maximize", t("Maximaliseren", "Maximize"), "window")
        self.close_ = BarButton("close", t("Sluiten", "Close"), "close")
        for naam, k in zip(self.NAMES, (self.min, self.max, self.close_)):
            k.setObjectName(f"titlebar_{naam}")
            k.setProperty("window_button", naam)
            lay.addWidget(k)
        self.min.clicked.connect(lambda _c=False: self.window().showMinimized())
        self.max.clicked.connect(lambda _c=False: toggle_maximized(self.window()))
        self.rest = QTimer(self, singleShot=True, interval=500)   # the pointer rests on maximize: the snap layouts
        self.rest.timeout.connect(self._rested)
        self.max.installEventFilter(self)
        self.close_.clicked.connect(lambda _c=False: self.window().close())
        self.set_buttons(buttons)
        # Shown only when no other bar has window buttons (own) and the app wants them now (wanted: Videos hides them
        # in full screen). own follows a live switch of the decoration: see follow_decoration().
        self.own = own_title_bar_active()
        self.wanted = True
        self.setVisible(self.own)
        _LIVE_WINDOW_BUTTONS.add(self)
        follow_decoration()

    def eventFilter(self, obj, e) -> bool:  # noqa: N802 (Qt name)
        if obj is self.max:
            if e.type() == QEvent.Type.Enter:
                self.rest.start()
            elif e.type() in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Hide):
                self.rest.stop()
        return super().eventFilter(obj, e)

    def _rested(self) -> None:
        w = self.window()
        if self.max.underMouse() and w.isActiveWindow() and can_resize(w) and not w.isFullScreen():
            show_snap_layouts()

    def buttons(self) -> list[BarButton]:
        return [k for k in (self.min, self.max, self.close_) if not k.isHidden()]

    def set_spacing(self, spacing: int) -> None:
        """The room between two buttons, logical px at scale 1 (see the class)."""
        self.layout().setSpacing(px(spacing) if spacing else 0)
        self.updateGeometry()

    def set_buttons(self, buttons: tuple[str, ...]) -> None:
        for naam, k in zip(self.NAMES, (self.min, self.max, self.close_)):
            k.setVisible(naam in buttons)

    def sync(self) -> None:
        """The maximize glyph and its name follow the window state."""
        w = self.window()
        groot = w is not None and w.isMaximized()
        self.max.glyph = "restore" if groot else "maximize"
        self.max.set_tip(t("Vorige grootte", "Restore") if groot else t("Maximaliseren", "Maximize"))
        for k in (self.min, self.max, self.close_):
            k.update()

    def set_overlay(self, aan: bool) -> None:
        for k in (self.min, self.max, self.close_):
            k.overlay = aan
            k.update()

    def set_wanted(self, wanted: bool) -> None:
        """The app's own wish (Videos: not in full screen). The buttons only show when another bar does not have them
        too (own)."""
        self.wanted = wanted
        self._apply()

    def set_own(self, own: bool) -> None:
        """Another title bar appeared above the window (False) or went away (True): see follow_decoration()."""
        self.own = own
        self._apply()

    def _apply(self) -> None:
        zichtbaar = self.own and self.wanted
        if zichtbaar == (not self.isHidden()):
            return
        self.setVisible(zichtbaar)
        bar = self.parentWidget()
        while bar is not None and not isinstance(bar, TitleBar):
            bar = bar.parentWidget()
        if bar is not None:
            bar._layout()   # the right zone got narrower or wider, and the 12 px gap goes with the buttons


# ======================================================================= follow a live switch of the decoration ===

# Every WindowButtons that was made, so a switch of the decoration reaches all of them. Plain references: a button row
# whose widget Qt deleted raises RuntimeError and is dropped (refresh_window_buttons).
_LIVE_WINDOW_BUTTONS: set[WindowButtons] = set()
_DECORATION_WATCH: list = []


def refresh_window_buttons() -> bool:
    """Ask own_title_bar_active() again and show or hide every row of window buttons to match. Called when kwinrc
    changes; returns the new answer."""
    eigen = own_title_bar_active()
    for wb in list(_LIVE_WINDOW_BUTTONS):
        try:
            wb.set_own(eigen)
        except RuntimeError:   # the widget is gone
            _LIVE_WINDOW_BUTTONS.discard(wb)
    return eigen


def follow_decoration() -> None:
    """Watch the user's kwinrc (once per app), so a switch of the window decoration while the app runs (System
    Settings, bugos-theme, Breeze or Aurorae and back) shows or hides our own window buttons. Without this, an app
    started under the BugOS decoration keeps its buttons under Breeze (two sets), and one started under Breeze has
    none at all after the switch back.

    KConfig writes kwinrc by putting a new file in its place, which drops the file from the watcher; so the watch is set
    again after every change, on the folder while the file does not exist. A 300 ms timer joins the changes of one
    switch. BUGOS_TITLEBAR=own or kwin (previews, tests) fixes the answer: nothing to follow."""
    if _DECORATION_WATCH or os.environ.get("BUGOS_TITLEBAR") in ("own", "kwin"):
        return
    app = QApplication.instance()
    if app is None:
        return
    from PySide6.QtCore import QFileSystemWatcher
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    bestanden = (config / "kwinrc", config / "kdedefaults" / "kwinrc")
    wachter = QFileSystemWatcher(app)
    timer = QTimer(app)
    timer.setSingleShot(True)
    timer.setInterval(300)

    def bewaak() -> None:
        for bestand in bestanden:
            map_ = bestand
            while not map_.exists() and map_.parent != map_:
                map_ = map_.parent
            if map_.is_file() and str(map_) not in wachter.files():
                wachter.addPath(str(map_))
            elif map_.is_dir() and str(map_) not in wachter.directories():
                wachter.addPath(str(map_))

    def kijk() -> None:
        bewaak()
        refresh_window_buttons()

    wachter.fileChanged.connect(lambda _p: timer.start())
    wachter.directoryChanged.connect(lambda _p: timer.start())
    timer.timeout.connect(kijk)
    bewaak()
    _DECORATION_WATCH.extend((wachter, timer))


def can_resize(w: QWidget) -> bool:
    return w.minimumSize() != w.maximumSize()


def toggle_maximized(w: QWidget) -> None:
    """Maximize or restore; nothing for a window of a fixed size or in full screen (it would leave full screen
    behind the app's back)."""
    if not can_resize(w) or w.isFullScreen():
        return
    if w.isMaximized():
        w.showNormal()
    else:
        w.showMaximized()


# ========================================================================================================= text ===

class TitleLabel(QLabel):
    """The title in the bar: 12.5 px Inter medium (draw_text), cut off with '…' when it does not fit. Clicks and drags
    go through it to the bar (move the window, double-click to maximize). text() is the whole title.

    keep_whole: how many characters stay readable at the label's minimum width. 0 (a note, a file name): only '…'.
    The bar's own title (set_title) keeps a short app name whole (up to KEEP_WHOLE characters) and the start of a
    longer one, so a window at its minimum width never shows just '…' for its name."""

    KEEP_WHOLE = 16

    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)   # the name of a file or a song
        self.setObjectName("titlebar_title")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.active = True
        self.overlay = False
        self.weight = TITLE_BAR["title_weight"]
        # The colour in an active window: a note (the editor's '3 differences') is tekst2 in weight 400, Photos'
        # '· 3 van 24' is tekst3.
        self.ink = "tekst"
        self.margin_right = 0       # room after the text that belongs to it (CSS margin-right)
        self.margin_left = 0        # room before the text (Files: the text starts where the folder names' text does)
        self.keep_whole = 0
        self.stepped_aside = False   # a search field opened over the bar took the title's room (_search_layout)
        self.set_text(text)

    def set_text(self, text: str) -> None:
        self.setText(text)
        self.setAccessibleName(text)
        self.updateGeometry()
        self.update()

    def set_active(self, actief: bool) -> None:
        if actief != self.active:
            self.active = actief
            self.update()

    def colour(self) -> QColor:
        if self.overlay:
            return QColor(OVER_VIDEO)
        return _kleur(self.ink if self.active else "tekst3", self)

    def sizeHint(self) -> QSize:  # noqa: N802
        marge = self.margin_left + self.margin_right
        return QSize(int(text_width(self.text(), self.weight) + 0.999) + marge, px(TITLE_BAR["height"]))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        # The bar's own title (keep_whole) keeps a short app name whole at the minimum, and the start of a longer one
        # with '…'. Any other title can go to nothing: a title too narrow to mean something is not painted
        # (shown_text), so no room is kept for a lone '…' (a search field next to it gets that room).
        # While a search field opened over the bar has its room (stepped_aside), it keeps none.
        return QSize(0 if self.stepped_aside else self.keep_width(), px(TITLE_BAR["height"]))

    def keep_width(self) -> int:
        """The width that keeps the title as keep_whole says (0 without keep_whole), stepped aside or not."""
        tekst = self.text()
        if not (self.keep_whole and tekst):
            return 0
        if len(tekst) > self.keep_whole:
            tekst = tekst[:self.keep_whole - 1].rstrip() + "…"
        marge = self.margin_left + self.margin_right
        return int(text_width(tekst, self.weight) + 1) + marge

    # A title cut down to fewer characters than this says nothing ('…' alone, 'Se…'): then it is not painted at all.
    # A short title (up to SHORT characters, 'Store', 'Music') is shown whole or not at all.
    MEANINGFUL_CHARS = 4
    SHORT = 6

    def meaningful_chars(self) -> int:
        """How many characters of the title must show for it to mean something (see MEANINGFUL_CHARS)."""
        n = len(self.text())
        return n if n <= self.SHORT else self.MEANINGFUL_CHARS

    def meaningful_width(self) -> int:
        """The narrowest the title can be while it still says something: its first meaningful_chars() characters
        and '…' (the whole title when it is short), plus its margins."""
        tekst = self.text()
        n = self.meaningful_chars()
        kort = tekst if n >= len(tekst) else tekst[:n] + "…"
        return int(text_width(kort, self.weight) + 0.999) + self.margin_left + self.margin_right

    def shown_text(self, width: float | None = None) -> str:
        """The text as painted at this width (default: the label's): cut off with '…', or '' when what would be left
        is not meaningful (never a lone '…')."""
        tekst = self.text()
        if not tekst:
            return ""
        ruimte = (self.width() if width is None else width) - self.margin_left - self.margin_right
        fm = QFontMetricsF(bar_font(self.weight))
        kort = fm.elidedText(tekst, Qt.TextElideMode.ElideRight, max(0.0, ruimte * TEXT_SCALE))
        if kort == tekst:
            return tekst
        over = len(kort.removesuffix("…"))
        return kort if over >= self.meaningful_chars() and over < len(tekst) else ""

    def paintEvent(self, _e) -> None:  # noqa: N802
        tekst = self.shown_text()
        if not tekst:
            return
        p = QPainter(self)
        draw_text(p, QRectF(self.rect()).adjusted(self.margin_left, 0, -self.margin_right, 0), tekst,
                  self.colour(), self.weight)
        p.end()


class TitleSearch(QLineEdit):
    """The search field in the bar: 340x26 (Files 320), corners 6 (pill=True: 400x28, round), a 13 px magnifier,
    12.5 px text. A QLineEdit, so apps use it like any search field (textChanged, setFocus, setText).

    Its surface is one step below the bar, as in the canvas (where the light field is a shade darker than the white
    bar: slightly recessed): knop on the achter bar in light, vlak in dark and true black.

    `width` is the designed width: the field never gets wider. In a narrower window the bar shrinks it, down to
    min_width (MIN_WIDTH, logical px at scale 1); below that the bar folds it into a magnifier button and opens it
    over the bar on demand (TitleBar.set_search). setFocus() on a folded field opens it first, so an app's Ctrl+F
    works at every width. The hint is cut off with '…', never mid-letter."""

    MIN_WIDTH = 176
    OPEN_MIN = 120   # opened over the bar, the field keeps ≡ or Back beside it while it gets at least this much

    def __init__(self, hint: str, width: int = 340, pill: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("titlebar_search")
        self.pill = pill
        self.pad = 12 if pill else 10   # the canvas pads the pill (Store, step 10) 12 px, the field 10 px
        self.hint = hint
        self.design_width = width
        self.min_width = min(width, self.MIN_WIDTH)
        # What the app wants (setVisible/hide/show): the bar hides the field on its own when it is folded, and
        # must not show a field the app hid (Files in the Trash).
        self.wanted = True
        self._folded = False
        self.bar: TitleBar | None = None   # set by TitleBar.set_search
        self.setAccessibleName(hint)
        self.setClearButtonEnabled(True)
        name_clear_button(self)
        self.setFixedHeight(px(28 if pill else TITLE_BAR["tab_height"]))
        self.setMinimumWidth(0)
        self.setMaximumWidth(px(width))
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.thema_veranderd()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return QSize(px(self.design_width), self.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        # As narrow as the magnifier and a few letters: the bar decides when it is too narrow (min_width).
        return QSize(min(px(self.design_width), self.text_x() + px(24)), self.height())

    # ----------------------------------------------------------------------------- folding into the bar ---
    def setVisible(self, visible: bool) -> None:  # noqa: N802 (Qt name; hide() and show() come here too)
        self.wanted = visible
        super().setVisible(visible and not self._folded)
        if self.bar is not None:
            self.bar._layout()

    def set_folded(self, folded: bool) -> None:
        """Hidden behind the bar's magnifier button (folded) or back in the bar. Only the bar calls this."""
        if folded != self._folded:
            self._folded = folded
            super().setVisible(self.wanted and not folded)

    def is_folded(self) -> bool:
        return self._folded

    def setFocus(self, *args) -> None:  # noqa: N802 (Qt name)
        """Focus the field; a folded field opens over the bar first (Ctrl+F in a narrow window)."""
        if self._folded and self.bar is not None:
            self.bar.open_search()
            return
        super().setFocus(*args)

    def event(self, e) -> bool:
        # Opened over the bar, Escape is the field's own (it folds it), also when the window has an Escape shortcut
        # (Files clears its search with one).
        if (e.type() == QEvent.Type.ShortcutOverride and e.key() == Qt.Key.Key_Escape and self.bar is not None
                and self.bar.search_state() == "open"):
            e.accept()
            return True
        return super().event(e)

    def setText(self, text: str) -> None:  # noqa: N802 (Qt name)
        super().setText(text)
        if self.bar is not None:
            self.bar._sync_search_button()   # (also when the app blocked textChanged)

    def clear(self) -> None:
        super().clear()
        if self.bar is not None:
            self.bar._sync_search_button()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() == Qt.Key.Key_Escape and self.bar is not None and self.bar.search_state() == "open":
            # Escape in a field opened over the bar: fold it again. A search in it stays (the magnifier is lit);
            # Escape on the magnifier clears it.
            self.bar.close_search(focus_button=True)
            e.accept()
            return
        super().keyPressEvent(e)

    def focusOutEvent(self, e) -> None:  # noqa: N802
        super().focusOutEvent(e)
        if self.bar is not None and e.reason() not in (Qt.FocusReason.PopupFocusReason,
                                                       Qt.FocusReason.ActiveWindowFocusReason):
            QTimer.singleShot(0, self.bar, self.bar._search_focus_left)

    @staticmethod
    def field_colour(w: QWidget | None = None) -> str:
        """The field's surface for a field in widget w (None: the app's theme)."""
        kl = _tokens(w)
        return kl["vlak"] if _is_dark(w) else kl["knop"]

    @staticmethod
    def typed_font() -> QFont:
        """The font of typed text: 12.5 px like the hint (fitted_font), so the cursor and the selection, which
        QLineEdit draws itself, still match the letters."""
        return fitted_font(text_px())

    def thema_veranderd(self) -> None:
        straal = self.height() // 2 if self.pill else px(TITLE_BAR["button_radius"])
        # Text starts at 32 px: 1 border + 10 padding (pill: 12) + 13 magnifier + 8 gap (QLineEdit adds 2 itself). With focus the
        # border is 2 px, like every BugOS QLineEdit, and the padding 1 px less, so the text does not move.
        links = self.text_x() - 1 - 2
        rechts = px(4)
        f = self.typed_font()
        self.setFont(f)
        kl = _tokens(self)
        # font-size here too: the app's QLineEdit rule (13 px) would win over setFont otherwise. The stretch of
        # setFont stays, a style sheet cannot set one.
        self.setStyleSheet(
            f"QLineEdit#titlebar_search {{ background: {self.field_colour(self)}; border: 1px solid {kl['rand']}; "
            f"border-radius: {straal}px; padding: 0 {rechts}px 0 {links}px; font-size: {f.pixelSize()}px; "
            f"font-weight: 400; color: {kl['tekst']}; {selection_css(k=kl)} }}"
            f"QLineEdit#titlebar_search:focus {{ border: 2px solid {kl['accent']}; "
            f"padding: 0 {rechts - 1}px 0 {links - 1}px; }}")

    # The hint is painted here at 12.5 px (paintEvent); Qt's own placeholder would be 13 px, so Qt never gets it.
    def placeholderText(self) -> str:  # noqa: N802 (Qt name)
        return self.hint

    def setPlaceholderText(self, hint: str) -> None:  # noqa: N802 (Qt name)
        self.hint = hint
        self.update()

    def text_x(self) -> int:
        return 1 + px(self.pad) + px(13) + px(8)

    def paintEvent(self, e) -> None:  # noqa: N802
        super().paintEvent(e)
        p = QPainter(self)
        g = px(13)
        vak = QRectF(1 + px(self.pad), (self.height() - g) / 2, g, g)
        # The magnifier keeps the canvas' own line (1.6 on the 24 grid, 0.87 px at 13 px): with a real 1.6 px line
        # its small ring fills up into a blot.
        paint_glyph(p, "search", vak, _kleur("tekst3", self), TITLE_BAR["glyph_line"] * g / 24)
        if not self.text():
            x = self.text_x()
            draw_text(p, QRectF(x, 0, self.width() - x - self.hint_right(), self.height()), self.placeholderText(),
                      _kleur("tekst3", self), 400)
        p.end()

    def hint_right(self) -> int:
        """The room after the hint (it is cut off with '…' before it): 8 px, the pill's padding when that is more."""
        return max(px(8), px(self.pad) - 1)

    def hint_shown(self) -> str:
        """The hint as painted at the field's width now: whole, or cut off with '…'."""
        ruimte = max(0.0, self.width() - self.text_x() - self.hint_right())
        fm = QFontMetricsF(bar_font(400))
        return fm.elidedText(self.placeholderText(), Qt.TextElideMode.ElideRight, ruimte * TEXT_SCALE)


# ========================================================================================================= tabs ===

class _TabStyle(QProxyStyle):
    """Draws TitleTabBar's tabs (also the picture of a tab you drag, which Qt draws through the style)."""

    def drawControl(self, el, opt, p, w=None):  # noqa: N802
        if isinstance(w, TitleTabBar):
            if el == QStyle.ControlElement.CE_TabBarTab:
                w.paint_tab(p, opt)
                return
            if el in (QStyle.ControlElement.CE_TabBarTabShape, QStyle.ControlElement.CE_TabBarTabLabel):
                return
        super().drawControl(el, opt, p, w)

    def drawPrimitive(self, el, opt, p, w=None):  # noqa: N802
        # No base line and no 'torn tab' zig-zag (Fusion draws one where a tab is scrolled out of sight).
        if isinstance(w, TitleTabBar) and el in (QStyle.PrimitiveElement.PE_FrameTabBarBase,
                                                 QStyle.PrimitiveElement.PE_IndicatorTabTear):
            return
        super().drawPrimitive(el, opt, p, w)

    def pixelMetric(self, m, opt=None, w=None):  # noqa: N802
        if isinstance(w, TitleTabBar):
            if m == QStyle.PixelMetric.PM_TabBarScrollButtonWidth:
                return w.tab_h
            if m == QStyle.PixelMetric.PM_TabBar_ScrollButtonOverlap:
                return 0
        return super().pixelMetric(m, opt, w)

    def subElementRect(self, el, opt, w=None):  # noqa: N802
        if isinstance(w, TitleTabBar):
            # The x of a tab sits where TitleTabBar says (close_rect), not where Fusion would put it.
            if el == QStyle.SubElement.SE_TabBarTabRightButton:
                return w.close_rect(QRectF(opt.rect)).toAlignedRect()
            # The two scroll buttons: square, side by side at the right end, as high as a tab.
            k = w.tab_h
            if el == QStyle.SubElement.SE_TabBarScrollRightButton:
                return QRect(w.width() - k, (w.height() - k) // 2, k, k)
            if el == QStyle.SubElement.SE_TabBarScrollLeftButton:
                return QRect(w.width() - 2 * k, (w.height() - k) // 2, k, k)
            # No room for a tear: the tabs run up to the left edge.
            if el in (QStyle.SubElement.SE_TabBarTearIndicatorLeft, QStyle.SubElement.SE_TabBarTearIndicatorRight):
                return QRect()
        return super().subElementRect(el, opt, w)


class TitleTabBar(QTabBar):
    """Tabs in the bar (text editor, terminal, PDF): 26 high, corners 6, 10 px padding, 4 px apart (the bar's gap, so
    the first tab starts 4 px after the ≡ and the '+' of TitleBar.add_new_tab 4 px after the last tab). The open tab
    is on knop in 12.5 px medium, the others 12.5 px regular in tekst3; each tab is as wide as its own text, as in the
    canvas. A red dot = not saved (set_unsaved); a 13 px glyph before the name (set_glyph, the terminal's prompt).
    Tabs still move with drag and drop.

    height, radius, spacing: the PDF reader draws its tabs 28 high, corners 7, 2 px apart (canvas step 9).
    close: where the x to close a tab shows. 'hover': only under the mouse, over the end of the name (text editor,
    terminal: the canvas draws no x); 'active': always on the open tab, with room for it (PDF), and under the mouse;
    'none': never. setTabsClosable(True) means 'active'. close_alone=False: no x while there is only one tab (the
    terminal: the window's own close button does that).

    The state of each tab (unsaved, glyph) is kept here, next to the tabs, so tabData stays free for the app."""

    def __init__(self, parent: QWidget | None = None, *, height: int | None = None, radius: int | None = None,
                 spacing: int | None = None, close: str = "none", close_alone: bool = True):
        super().__init__(parent)
        self.setObjectName("titlebar_tabs")
        self.setAccessibleName(t("Tabbladen", "Tabs"))
        self.tab_h = px(height or TITLE_BAR["tab_height"])
        self.radius = px(TITLE_BAR["tab_radius"] if radius is None else radius)
        self.gap = px(TITLE_BAR["gap"] if spacing is None else spacing)
        self.close_mode = close
        self.close_alone = close_alone
        self.under = "achter"          # the colour behind the tabs when they are not in a TitleBar (a token of K)
        self.ink_inactive = "tekst3"   # the name on the other tabs (the PDF reader's canvas draws them in tekst2)
        self._extra: list[dict] = []
        self.tabMoved.connect(self._verschoven)
        self._stijl = _TabStyle(QStyleFactory.create("Fusion"))
        self._stijl.setParent(self)
        self.setStyle(self._stijl)
        self.setDrawBase(False)
        self.setExpanding(False)
        self.setDocumentMode(True)
        self.setUsesScrollButtons(True)
        self.setElideMode(Qt.TextElideMode.ElideRight)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedHeight(self.tab_h)
        self._onder = -1
        self.currentChanged.connect(self._gekozen)
        if close != "none":
            super().setTabsClosable(True)
        # QTabBar's own scroll buttons (Fusion boxes with grey borders) are painted here instead: flat chevrons on the
        # bar, as big as the '+' (scroll_buttons()).
        for k in self.findChildren(QToolButton):
            k.setAttribute(Qt.WidgetAttribute.WA_Hover)
            k.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            k.installEventFilter(self)

    # ------------------------------------------------------------------------------------------ names ---
    # QTabBar takes a single & in a name as the Alt key of the tab, and leaves it out for a screen reader: it gets button_text.
    # Everyone who asks for the name gets it as it is drawn.
    def addTab(self, name: str) -> int:  # noqa: N802
        return super().addTab(button_text(name))

    def setTabText(self, index: int, name: str) -> None:  # noqa: N802
        super().setTabText(index, button_text(name))

    def tabText(self, index: int) -> str:  # noqa: N802
        return super().tabText(index).replace("&&", "&")

    # ------------------------------------------------------------------------------------- per-tab state ---
    def tabInserted(self, index: int) -> None:  # noqa: N802
        self._extra.insert(index, {})
        super().tabInserted(index)
        if self.tabsClosable():
            self._knoppen()

    def tabRemoved(self, index: int) -> None:  # noqa: N802
        if 0 <= index < len(self._extra):
            del self._extra[index]
        super().tabRemoved(index)
        if 0 <= self._onder >= self.count():
            self._onder = -1
        self._knoppen()

    def _verschoven(self, van: int, naar: int) -> None:
        if 0 <= van < len(self._extra) and 0 <= naar < len(self._extra):
            self._extra.insert(naar, self._extra.pop(van))

    def _state(self, index: int) -> dict:
        return self._extra[index] if 0 <= index < len(self._extra) else {}

    def set_unsaved(self, index: int, unsaved: bool) -> None:
        """The red dot before the name: this document has changes that are not saved."""
        if 0 <= index < len(self._extra) and bool(self._extra[index].get("unsaved")) != bool(unsaved):
            self._extra[index]["unsaved"] = bool(unsaved)
            self._herschik(index)

    def is_unsaved(self, index: int) -> bool:
        return bool(self._state(index).get("unsaved"))

    def set_glyph(self, index: int, glyph: str | None, colour: str | None = None) -> None:
        """A 13 px glyph (a WINDOW_GLYPHS name or an SVG snippet on the 24 grid) before the name: the terminal's
        prompt, the split of the editor's compare tab. As in the canvas it is tekst2 on the open tab and the colour
        of the name (tekst3) on the others; `colour` (a K name) overrides that, such as the terminal's accent for a
        bell. None: no glyph."""
        if 0 <= index < len(self._extra) and (self._extra[index].get("glyph"),
                                               self._extra[index].get("glyph_colour")) != (glyph, colour):
            self._extra[index]["glyph"] = glyph
            self._extra[index]["glyph_colour"] = colour
            self._herschik(index)

    def glyph(self, index: int) -> str | None:
        return self._state(index).get("glyph")

    def _herschik(self, index: int) -> None:
        """Lay all tabs out again (tab `index` changed width). setTabText is the public way to make QTabBar do that
        (setTabData and updateGeometry do not); it asks every tab for its tabSizeHint again."""
        if 0 <= index < self.count():
            self.setTabText(index, self.tabText(index))
        self.updateGeometry()
        self.update()

    def _gekozen(self, _index: int) -> None:
        # The open tab's text is medium, the others regular, so the widths change with the choice.
        self._herschik(self.currentIndex())
        self._knoppen()

    def tab_weight(self, i: int) -> int:
        return TITLE_BAR["title_weight"] if i == self.currentIndex() else 400

    def spacing(self, i: int) -> int:
        """The room before tab i that belongs to it: the 4 px between two tabs (none before the first)."""
        return self.gap if i > 0 else 0

    # The x: a 24x24 button around an 8 px cross, 8 px after the name, softer than the name (soft_on). It was 16x16
    # around 6 px: too small to hit without aiming.
    X_GLYPH = 8
    X_LINE = 1.4
    X_BUTTON = 24
    X_ROOM = 12

    def x_advance(self, i: int) -> float:
        """The room the x takes after the name (its button reaches into the padding of the tab)."""
        del i
        return px(self.X_ROOM)

    def reserves_x(self, i: int) -> bool:
        """Does tab i keep room for its x? Only the open tab, with close='active' (PDF)."""
        return self.close_mode == "active" and i == self.currentIndex()

    def shows_x(self, i: int) -> bool:
        if self.close_mode == "none" or (not self.close_alone and self.count() < 2):
            return False
        return self.reserves_x(i) or i == self._onder

    def tile_width(self, i: int) -> float:
        """The width of tab i's tile: padding, dot, glyph, text and x, as the canvas measures them (not rounded)."""
        breed = text_width(self.tabText(i), self.tab_weight(i)) + 2 * px(TITLE_BAR["tab_pad"])
        if self.is_unsaved(i):
            breed += px(6) + px(TITLE_BAR["tab_gap"])
        if self.glyph(i):
            breed += px(13) + px(TITLE_BAR["tab_gap"])
        if self.reserves_x(i):
            breed += px(TITLE_BAR["tab_gap"]) + self.x_advance(i)
        return breed

    # A name shorter than this never gets '…' when the tabs do not fit: the bar scrolls (the arrows at its right end)
    # before it cuts such a name. Longer names are cut to this width first.
    MIN_TAB = 110

    def tabSizeHint(self, i: int) -> QSize:  # noqa: N802
        # Rounded up, so the text never gets '…' for a fraction of a pixel; a long name stops at 220 px.
        return QSize(self.spacing(i) + min(math.ceil(self.tile_width(i) - 0.01), px(220)), self.tab_h)

    def minimumTabSizeHint(self, i: int) -> QSize:  # noqa: N802
        # QTabBar first squeezes every tab down to this, and only then scrolls.
        heel = self.tabSizeHint(i).width()
        return QSize(min(heel, self.spacing(i) + px(self.MIN_TAB)), self.tab_h)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        # QTabBar counts its scroll buttons here, which can make one short tab's bar wider than the tab itself (a
        # layout takes the larger of the two): never more than the tabs need, so the '+' stays 4 px after them.
        s = super().minimumSizeHint()
        return QSize(min(s.width(), self.sizeHint().width()), s.height())

    def close_rect(self, rect: QRectF) -> QRectF:
        """The x button in the tab whose rect (with its spacing) is `rect`: its cross is centred in the room of '×'
        that ends at the tile's padding."""
        i = next((j for j in range(self.count()) if QRectF(self.tabRect(j)) == rect), -1)
        tegel = self.tile_rect(i, rect) if i >= 0 else rect
        midden_x = tegel.right() - px(TITLE_BAR["tab_pad"]) - (self.x_advance(i) if i >= 0 else px(8)) / 2
        k = px(self.X_BUTTON)
        return QRectF(round(midden_x - k / 2), round(tegel.center().y() - k / 2), k, k)

    def tile_rect(self, i: int, rect: QRectF | None = None) -> QRectF:
        """The tile of tab i: its tab rect without the spacing in front of it."""
        r = QRectF(self.tabRect(i) if rect is None else rect)
        return r.adjusted(self.spacing(i), 0, 0, 0)

    def _x_left(self, i: int, rect: QRectF | None = None) -> float | None:
        """Where the name of tab i has to stop for its x: only where the tab keeps room for it (reserves_x). An x that
        only shows under the mouse never shortens the name; it fades out the end of the name instead (paint_tab), so
        the name does not jump when the pointer passes over the tabs."""
        if not self.shows_x(i) or not self.reserves_x(i):
            return None
        r = self.tile_rect(i, rect)
        return r.right() - px(TITLE_BAR["tab_pad"]) - self.x_advance(i) - px(TITLE_BAR["tab_gap"])

    def label_rect(self, i: int, rect: QRectF | None = None) -> QRectF:
        """Where tab i's name is painted (after the dot and the glyph, before the x)."""
        r = self.tile_rect(i, rect)
        x = r.x() + px(TITLE_BAR["tab_pad"])
        if self.is_unsaved(i):
            x += px(6) + px(TITLE_BAR["tab_gap"])
        if self.glyph(i):
            x += px(13) + px(TITLE_BAR["tab_gap"])
        rechts = r.right() + 1 - px(TITLE_BAR["tab_pad"])
        stop = self._x_left(i, rect)
        if stop is not None:
            rechts = min(rechts, stop)
        return QRectF(x, r.y(), max(0.0, rechts - x), r.height())

    def paint_tab(self, p: QPainter, opt) -> None:
        i = opt.tabIndex if opt.tabIndex >= 0 else self.currentIndex()
        open_ = bool(opt.state & QStyle.StateFlag.State_Selected)
        r = self.tile_rect(i, QRectF(opt.rect))
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = _on_tokens(self)     # (the open tab)
        tegel = QColor(on["knop"]) if open_ else _kleur("vlak_hover", self)
        if open_ or i == self._onder:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tegel)
            p.drawRoundedRect(r, self.radius, self.radius)
        if open_ and ring_zichtbaar(self):
            bugos_ui.paint_ring(p, r, self.radius, QColor(on["accent"]), inside=bool(bugos_ui.CONTRAST))
        x = r.x() + px(TITLE_BAR["tab_pad"])
        if self.is_unsaved(i):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor((on if open_ else _tokens(self))["accent_gekozen" if _is_dark(self) else "accent"]))
            d = px(6)
            p.drawEllipse(QRectF(x, r.center().y() - d / 2, d, d))
            x += d + px(TITLE_BAR["tab_gap"])
        inkt = QColor(on["tekst"]) if open_ else _kleur(self.ink_inactive, self)
        if self.glyph(i):
            g = px(13)
            paint_glyph(p, self.glyph(i), QRectF(x, r.y() + (r.height() - g) / 2, g, g),
                        _kleur(self._state(i).get("glyph_colour") or ("tekst2" if open_ else self.ink_inactive),
                               on if open_ else self),
                        TITLE_BAR["glyph_line"] * bugos_ui.SCHAAL)
        draw_text(p, self.label_rect(i, QRectF(opt.rect)), self.tabText(i), inkt,
                  TITLE_BAR["title_weight"] if open_ else 400)
        if self.shows_x(i) and not self.reserves_x(i) and opt.tabIndex >= 0:
            # The x over the end of the name: the name fades into the tile under it, so it keeps its length.
            kr = self.close_rect(QRectF(opt.rect))
            eind = kr.center().x() - px(self.X_GLYPH) / 2 - px(4)
            begin = eind - px(12)
            verloop = QLinearGradient(begin, 0, eind, 0)
            doorzichtig = QColor(tegel)
            doorzichtig.setAlpha(0)
            verloop.setColorAt(0, doorzichtig)
            verloop.setColorAt(1, tegel)
            vorm = QPainterPath()
            vorm.addRoundedRect(r, self.radius, self.radius)
            p.setClipPath(vorm)
            p.fillRect(QRectF(begin, r.y(), eind - begin, r.height()), verloop)
            p.fillRect(QRectF(eind, r.y(), r.right() - eind, r.height()), tegel)
        p.restore()

    def setTabsClosable(self, aan: bool) -> None:  # noqa: N802
        if aan and self.close_mode == "none":
            self.close_mode = "active"
        elif not aan:
            self.close_mode = "none"
        super().setTabsClosable(aan)
        self._knoppen()
        self._herschik(self.currentIndex())

    def _knoppen(self) -> None:
        """Our own x on each tab (a 24x24 button around an 8 px cross); it shows where shows_x() says."""
        if not self.tabsClosable():
            return
        for i in range(self.count()):
            k = self.tabButton(i, QTabBar.ButtonPosition.RightSide)
            if not isinstance(k, BarButton):
                k = BarButton("close", t("Tabblad sluiten", "Close tab"), "tab")
                k.setObjectName("titlebar_tab_close")
                # The cross spans 12 of the 24 grid; with its round line ends it is X_GLYPH px of ink.
                k.glyph_px = (self.X_GLYPH - self.X_LINE) * 24 / 12
                k.line = self.X_LINE
                k.setFixedSize(px(self.X_BUTTON), px(self.X_BUTTON))
                k.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                k.clicked.connect(lambda _c=False, b=k: self._sluit(b))
                self.setTabButton(i, QTabBar.ButtonPosition.RightSide, k)
            k.soft_on = "knop" if i == self.currentIndex() else "vlak_hover"
            k.setVisible(self.shows_x(i))

    def _sluit(self, knop: QWidget) -> None:
        for i in range(self.count()):
            if self.tabButton(i, QTabBar.ButtonPosition.RightSide) is knop:
                self.tabCloseRequested.emit(i)
                return

    def _zet_onder(self, i: int) -> None:
        if i != self._onder:
            self._onder = i
            self._knoppen()
            self.update()

    # ------------------------------------------------------------------------------------- scroll buttons ---
    def scroll_buttons(self) -> list[QToolButton]:
        """QTabBar's two scroll buttons (left, right), shown when the tabs do not fit."""
        return [k for k in self.findChildren(QToolButton) if k.parent() is self]

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        if isinstance(obj, QToolButton) and obj.parent() is self:
            soort = e.type()
            if soort in (QEvent.Type.Enter, QEvent.Type.HoverEnter, QEvent.Type.Leave, QEvent.Type.HoverLeave):
                obj.setProperty("hover", soort in (QEvent.Type.Enter, QEvent.Type.HoverEnter))
                obj.update()
            elif soort == QEvent.Type.Paint:
                self._paint_scroll_button(obj)
                return True
        return super().eventFilter(obj, e)

    def _paint_scroll_button(self, k: QToolButton) -> None:
        """A flat chevron on the bar's own colour (so a tab scrolled under it does not show through): tekst3 at rest,
        knop_hover and tekst under the mouse, dimmed when there is nothing more to scroll to."""
        p = QPainter(k)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(k.rect())
        bar = self.parentWidget()
        while bar is not None and not isinstance(bar, TitleBar):
            bar = bar.parentWidget()
        achter = bar.bar_colour() if bar is not None else _kleur(self.under, self)
        if achter is not None:
            p.fillRect(r, achter)
        if not k.isEnabled():
            inkt = _meng(_kleur("tekst3", self), _kleur("achter", self), 0.5)
        elif k.isDown() or k.property("hover"):
            straal = px(TITLE_BAR["button_radius"])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_kleur("knop_druk" if k.isDown() else "knop_hover", self))
            p.drawRoundedRect(r, straal, straal)
            inkt = _kleur("tekst", self)
        else:
            inkt = _kleur("tekst3", self)
        g = px(13)
        glyph = "back" if k.arrowType() in (Qt.ArrowType.LeftArrow, Qt.ArrowType.UpArrow) else "forward"
        paint_glyph(p, glyph, QRectF((r.width() - g) / 2, (r.height() - g) / 2, g, g), inkt,
                    TITLE_BAR["glyph_line"] * bugos_ui.SCHAAL)
        p.end()

    def event(self, e) -> bool:
        # Leaving the bar for a tab's own x is not leaving the tab: keep it under the mouse, so the x stays.
        if e.type() == QEvent.Type.HoverMove:
            self._zet_onder(self.tile_at(e.position().toPoint()))
        return super().event(e)

    def tile_at(self, pos: QPoint) -> int:
        """The tab whose tile is under pos, or -1 (also in the 4 px between two tiles)."""
        i = self.tabAt(pos)
        return i if i >= 0 and self.tile_rect(i).contains(QPointF(pos)) else -1

    # Empty space next to and between the tabs belongs to the bar: there you move the window and double-click to
    # maximize.
    def mousePressEvent(self, e) -> None:  # noqa: N802
        if self.tile_at(e.position().toPoint()) < 0:
            e.ignore()
            return
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        if self.tile_at(e.position().toPoint()) < 0:
            e.ignore()
            return
        super().mouseDoubleClickEvent(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        self._zet_onder(self.tile_at(e.position().toPoint()))
        super().mouseMoveEvent(e)

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._zet_onder(-1)
        super().leaveEvent(e)


# ========================================================================================================== bar ===

class TitleBar(QWidget):
    """The bar at the top of a BugOS window. See the top of this file.

    tool=True: 44 px (Snipping Tool, Characters). line: a 1 px rand line under the 38 px (where the canvas has one).
    surface: the colour behind it (a name in K, default achter, or a colour). overlay=True: see-through with light text
    over a video, hiding after 2 s without pointer movement. side_width: the width of the left zone (Settings: the
    sidebar minus the 8 px padding), so the title sits over the sidebar; the right zone is as wide. title_only: the
    other-apps pattern (14 px padding, no menu). set_stage(True): the bar of a dark stage (the Photos viewer) in every
    theme: its surface, line, title and glyphs take the dark tokens (stage_tokens()). centre: 'window' centres the
    centre zone on the window (Settings, Store); 'between' centres it in the free room between what is on the left
    and what is on the right, as the canvas does with a flex-grow middle (Calculator, Snipping Tool).

    on_fullscreen_double_click: what a double-click on the bar does in a full-screen window (Videos: leave full screen
    its own way). Without it a double-click there does nothing: maximize means nothing in full screen.

    The bar's minimumSizeHint covers what is on the left (as narrow as it can go), the centre and the right, so a
    window with the bar in its layout never gets so narrow that the centre is cut off or overlaps the sides."""

    menu_requested = Signal()

    # What a title (or Files' path) keeps, logical px, before a search field next to it starts to shrink: a long
    # document name gives way to a centred field, a short app name stays whole (set_search).
    TITLE_KEEP = 120

    def __init__(self, parent: QWidget | None = None, *, tool: bool = False, line: bool = True,
                 surface: str = "achter", overlay: bool = False, side_width: int | None = None,
                 buttons: tuple[str, ...] = WindowButtons.NAMES, title_only: bool = False,
                 window_button_gap: int = 0, centre: str = "window"):
        super().__init__(parent)
        if centre not in ("window", "between"):
            raise ValueError(f"centre must be 'window' or 'between', not {centre!r}")
        self.centre_mode = centre
        self.setObjectName("titlebar")
        self.colours: dict[str, str] | None = None   # own colour tokens (set_palette); None: the app's K
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.tool = tool
        self.line = line and not overlay
        self.surface = surface
        self.overlay = overlay
        self.auto_hide = False   # set_overlay: hide after 2 s without pointer movement
        self.stage = False       # set_stage: the dark tokens in every theme
        self.on_fullscreen_double_click = None
        self.side_width = side_width
        self.pad_left = px(TITLE_BAR["pad_left_title_only"] if title_only else TITLE_BAR["pad_left"])
        self.pad_right = px(TITLE_BAR["pad_right"])
        self.bar_height = px(TITLE_BAR["tool_height"] if tool else TITLE_BAR["height"])
        self.setFixedHeight(self.bar_height + (1 if self.line else 0))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        def zone(naam: str) -> tuple[QWidget, QHBoxLayout]:
            w = QWidget(self)
            w.setObjectName(naam)
            lay = QHBoxLayout(w)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(px(TITLE_BAR["gap"]))
            lay.setAlignment(Qt.AlignmentFlag.AlignVCenter)
            return w, lay

        self.left_zone, self.left_layout = zone("titlebar_left")
        self.centre_zone, centre = zone("titlebar_centre")
        self.right_zone, rechts = zone("titlebar_right")
        # Left: items from the left edge. Centre: what is added sits in the middle. Right: actions, 12 px, buttons.
        self._links_rek = self.left_layout.addStretch(1)
        centre.addStretch(1)
        self.centre_layout = QHBoxLayout()
        self.centre_layout.setSpacing(px(8))
        centre.addLayout(self.centre_layout)
        centre.addStretch(1)
        # Between the actions, the 12 px and the window buttons: the window buttons' own gap (window_button_gap).
        rechts.setSpacing(px(window_button_gap) if window_button_gap else 0)
        rechts.addStretch(1)
        self.right_layout = QHBoxLayout()
        self.right_layout.setSpacing(px(TITLE_BAR["gap"]))
        rechts.addLayout(self.right_layout)
        # The canvas puts a 12 px spacer between the actions and the window buttons (set_action_gap). A bar with the
        # 4 px gap rhythm has that gap on both sides of it too: 20 px from the last action to minimize (steps 3 and
        # 3b); a bar without it 12 px (step 2, Music, Store).
        self._gap = QWidget()
        self._gap.setFixedWidth(px(TITLE_BAR["gap_before_window_buttons"]))
        self._gap.hide()
        rechts.addWidget(self._gap)
        self.window_buttons = WindowButtons(buttons, self.right_zone, window_button_gap)
        rechts.addWidget(self.window_buttons)
        self.title: TitleLabel | None = None
        self.menu_button: BarButton | None = None
        self.back_button: BarButton | None = None
        self.forward_button: BarButton | None = None
        self.search: TitleSearch | None = None
        self.search_button: SearchButton | None = None   # the folded search field (set_search)
        self._search_open = False   # a folded search field is open over the bar
        self._closing_search = False
        self._search_state = "none"   # see search_state()
        self.tabs: TitleTabBar | None = None
        self.new_tab_button: BarButton | None = None
        self.actions: list[BarButton] = []
        self.left_fill = False   # the left zone reaches up to the centre zone (Files' path)
        self._druk: QPointF | None = None
        self._bewogen = False
        self._near: BarButton | None = None      # the button the pointer is next to (near_button)
        self._pressed: BarButton | None = None   # pressed next to it
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self._venster: QWidget | None = None
        self._fullscreen_hidden = False
        self._hints: tuple[QSize, QSize] | None = None   # the size hints the parent's layout last saw
        self._focus_done = False   # the window's first focus went to the content, not ≡ (showEvent)
        self._activated = False   # the window was activated once (_first_activation)
        self._verberg = QTimer(self)
        self._verberg.setSingleShot(True)
        self._verberg.setInterval(2000)
        self._verberg.timeout.connect(self._overlay_weg)
        if overlay:
            self.set_overlay(True)

    # ------------------------------------------------------------------------------------------- building ---
    def _left_add(self, w: QWidget, extra: int = 0) -> None:
        """Add to the left zone (before its stretch), with extra space before it when something is there already."""
        if isinstance(w, BarButton):
            w.overlay = self.overlay   # added after set_overlay: the same light look
        n = self.left_layout.count() - 1   # the stretch stays last
        if n > 0 and extra:
            self.left_layout.insertSpacing(n, extra)
            n += 1
        self.left_layout.insertWidget(n, w, 0, Qt.AlignmentFlag.AlignVCenter)
        self._layout()

    def add_menu(self, menu: QMenu, tip: str = "", ink: str = "tekst2") -> BarButton:
        """The ≡ button (32x30) at the left. It opens `menu` 4 px under the bar and looks pressed while it is open.
        ink: the glyph colour at rest; tekst2 next to tabs (step 2), tekst next to the app's name (steps 8 to 10)."""
        k = BarButton("menu", tip or t("Menu", "Menu"), "menu")
        k.ink = ink
        k.setObjectName("titlebar_menu")
        k.menu_ = menu

        def open_menu() -> None:
            # Step 2: the menu opens 4 px under the bar, its left edge on the button's.
            k.set_lit(True)
            menu.popup(self.mapToGlobal(QPoint(self.left_zone.x() + k.x(), self.bar_height + px(4))))

        k.clicked.connect(lambda _c=False: open_menu())
        menu.aboutToHide.connect(lambda: k.set_lit(False))
        self.menu_button = k
        self._left_add(k)
        return k

    def remove_menu(self) -> None:
        """Drop the ≡ button again, for a window that turns out to need no menu (Archives' progress window): the
        bar becomes the title-only pattern, the title at 14 px as in canvas step 12 (Switch)."""
        k = self.menu_button
        if k is None:
            return
        self.left_layout.takeAt(self.left_layout.indexOf(k))
        k.hide()   # kept (hidden), so an app that still holds it can call hide() or setEnabled() on it
        self.menu_button = None
        # The spacing set_title put between the button and the title goes too, so the title is the first item.
        while self.left_layout.count() > 1 and self.left_layout.itemAt(0).spacerItem() is not None:
            self.left_layout.takeAt(0)
        self.pad_left = px(TITLE_BAR["pad_left_title_only"])
        self._layout()

    def add_back(self, callback, tip: str = "") -> BarButton:
        """Back (32x30 chevron). setEnabled(False) dims it when there is nowhere to go back to."""
        k = BarButton("back", tip or t("Terug", "Back"), "back")
        k.setObjectName("titlebar_back")
        k.clicked.connect(lambda _c=False: callback())
        self.back_button = k
        self._left_add(k)
        return k

    def add_forward(self, callback, tip: str = "") -> BarButton:
        k = BarButton("forward", tip or t("Vooruit", "Forward"), "back")
        k.setObjectName("titlebar_forward")
        k.clicked.connect(lambda _c=False: callback())
        self.forward_button = k
        self._left_add(k)
        return k

    def set_title(self, text: str, gap: int = 8) -> TitleLabel:
        """The title (12.5 px, weight 500), `gap` px after a button before it (8; 6 over a video, canvas step 8)."""
        if self.title is None:
            self.title = TitleLabel(text)
            self.title.keep_whole = TitleLabel.KEEP_WHOLE
            self.title.overlay = self.overlay
            self._left_add(self.title, px(gap) - px(TITLE_BAR["gap"]))
        else:
            self.title.set_text(text)
            self._layout()
        return self.title

    def add_tabs(self, tabbar: TitleTabBar | None = None, extra: int = 0) -> TitleTabBar:
        """The tabs, in the left zone after the ≡ (4 px, plus `extra`). They take the room up to the right zone."""
        self.tabs = tabbar or TitleTabBar()
        self._left_add(self.tabs, extra)
        return self.tabs

    def add_new_tab(self, callback, tip: str = "", extra: int = 0) -> BarButton:
        """The 28x28 '+' (13 px glyph, tekst3) right after the last tab, 4 px from it (plus `extra`), as in canvas
        step 2. It is as high as the tabs."""
        k = BarButton("plus", tip or t("Nieuw tabblad", "New tab"), "tab")
        k.setObjectName("titlebar_new_tab")
        if self.tabs is not None and self.tabs.tab_h != k.height():
            k.setFixedHeight(self.tabs.tab_h)
        k.clicked.connect(lambda _c=False: callback())
        self.new_tab_button = k
        self._left_add(k, extra)
        return k

    def add_left(self, widget: QWidget, extra: int = 0, fill: bool = False) -> QWidget:
        """Anything else for the left zone (Files' path), 4 px (plus `extra`) after what is there. fill=True: the
        left zone reaches up to the centre zone and the widget gets that room."""
        if fill:
            self.left_fill = True
            n = self.left_layout.count() - 1
            if n > 0 and extra:
                self.left_layout.insertSpacing(n, extra)
                n += 1
            self.left_layout.insertWidget(n, widget, 1)
            self.left_layout.setStretch(self.left_layout.count() - 1, 0)
            self._layout()
        else:
            self._left_add(widget, extra)
        return widget

    def set_action_spacing(self, spacing: int, gap_before_window_buttons: int | None) -> None:
        """Another rhythm at the right (PDF, canvas step 9): `spacing` between the actions, and None for no extra
        room before the window buttons (the actions sit right against them)."""
        self.right_layout.setSpacing(spacing)
        self.right_zone.layout().setSpacing(spacing)
        if gap_before_window_buttons is None:
            self._gap.setFixedWidth(0)
        else:
            self._gap.setFixedWidth(gap_before_window_buttons)
        self._sync_gap()
        self._layout()

    def set_search(self, widget: QLineEdit | str, width: int = 340, pill: bool = False) -> QLineEdit:
        """A search field in the centre: a hint text makes a TitleSearch, or pass your own field.

        A TitleSearch fits every window width. It keeps its designed `width` when there is room; in a narrower window
        it shrinks, centred on the window while it can, else in the room between the sides (a long title gives way
        down to TITLE_KEEP px first). Below the field's min_width it folds into a magnifier (SearchButton) in
        front of the actions, and the title has its room back: only then is it cut off with '…', and hidden when what
        is left would not mean anything, so it never vanishes and comes back as the window narrows. Files' path
        (no title) shrinks to its minimum before the field folds. A click, Ctrl+F (the field's setFocus) or typing on
        the magnifier opens the field over the bar, beside ≡ or Back while there is room for it; a field that has the
        focus when the window gets too narrow opens too, so the focus stays in it. Escape, or the focus leaving the
        field, folds it again; a search in it stays, and the magnifier shows the 'on' tile. A second Escape, on the
        magnifier, clears the search (unless the app handles Escape itself: Files clears its search with its own
        Escape shortcut). In the full state Escape is the app's: the field does not clear itself. See
        search_state()."""
        veld = TitleSearch(widget, width, pill) if isinstance(widget, str) else widget
        self.search = veld
        self.set_centre(veld)
        if isinstance(veld, TitleSearch):
            veld.bar = self
            self.search_button = SearchButton(self, veld)
            self.search_button.overlay = self.overlay
            self.search_button.hide()
            self.centre_layout.addWidget(self.search_button, 0, Qt.AlignmentFlag.AlignVCenter)
            veld.textChanged.connect(lambda _t: self._sync_search_button())
            self._layout()
        return veld

    def search_state(self) -> str:
        """'none' (no TitleSearch, or the app hid it), 'full' (the field in the bar, maybe narrowed), 'folded' (the
        magnifier) or 'open' (the folded field opened over the bar)."""
        veld = self.search
        if not isinstance(veld, TitleSearch) or not veld.wanted:
            return "none"
        return self._search_state

    def open_search(self) -> None:
        """Open a folded search field over the bar and give it the focus (the magnifier, Ctrl+F)."""
        veld = self.search
        if not isinstance(veld, TitleSearch) or not veld.wanted:
            return
        self._search_open = True
        self._layout()
        self._sync_search_button()   # (a click toggled the 'on' tile)
        QLineEdit.setFocus(veld, Qt.FocusReason.ShortcutFocusReason)

    def close_search(self, focus_button: bool = False) -> None:
        """Fold an opened search field again; focus_button: the magnifier gets the focus (Escape)."""
        if not self._search_open:
            return
        self._search_open = False
        self._closing_search = True   # (the field still has the focus: do not open it again in _search_layout)
        try:
            self._layout()
        finally:
            self._closing_search = False
        if focus_button and self.search_button is not None and self.search_button.isVisible():
            self.search_button.quiet = True
            self.search_button.setFocus(Qt.FocusReason.OtherFocusReason)
            self.search_button.quiet = False

    def _search_focus_left(self) -> None:
        """The focus left the search field: a field opened over the bar folds again, so what it covered (≡, Back,
        the title) is back. A search in it stays: the magnifier shows the 'on' tile and opens it with the text."""
        veld = self.search
        if (self._search_open and isinstance(veld, TitleSearch) and not veld.hasFocus()
                and not (self.search_button is not None and self.search_button.hasFocus())):
            self.close_search()

    def _sync_search_button(self) -> None:
        k = self.search_button
        if k is not None and isinstance(self.search, TitleSearch):
            k.sync_lit()
            k.update()

    def set_centre(self, widget: QWidget) -> QWidget:
        """Anything for the middle: a segment (Calculator, Task Manager) or the document name."""
        self.centre_layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        self._layout()
        return widget

    set_segment = set_centre

    def add_note(self, text: str = "") -> TitleLabel:
        """A quiet text at the right, before the actions (the editor's '3 differences'): 12.5 px regular in tekst2,
        6 px of room after it."""
        note = TitleLabel(text)
        note.setObjectName("titlebar_note")
        note.weight = 400
        note.ink = "tekst2"
        note.margin_right = px(6)
        self.right_layout.addWidget(note, 0, Qt.AlignmentFlag.AlignVCenter)
        self._layout()
        return note

    def add_action(self, glyph: str, tip: str, callback=None, checkable: bool = False,
                   kind: str = "action", line: float | None = None) -> BarButton:
        """A 36x30 icon button at the right, before the window buttons (search, print, view). kind='step': the
        bordered button of the editor's previous and next difference. line: the glyph's line in px (default
        TITLE_BAR glyph_line); a detailed glyph needs a thinner one (DETAIL_LINE)."""
        k = BarButton(glyph, tip, kind)
        k.overlay = self.overlay
        k.setObjectName("titlebar_action")
        k.setCheckable(checkable)
        k.line = line
        if callback is not None:
            k.clicked.connect(lambda _c=False: callback())
        self.actions.append(k)
        self.right_layout.addWidget(k, 0, Qt.AlignmentFlag.AlignVCenter)
        self._sync_gap()
        self._layout()
        return k

    def set_buttons(self, buttons: tuple[str, ...]) -> None:
        """('min', 'max', 'close') | ('min', 'close') | ('close',)."""
        self.window_buttons.set_buttons(buttons)
        self._layout()

    def set_window_button_gap(self, gap: int) -> None:
        """The room between the window buttons: 4 in a bar with the canvas' 4 px gap rhythm (Files, the text editor,
        the terminal: 36 px from button to button, as in step 2), 0 where the canvas has none (the default). The same
        gap sits on both sides of the 12 px before the window buttons (20 px from the last action to minimize)."""
        self.window_buttons.set_spacing(gap)
        self.right_zone.layout().setSpacing(px(gap) if gap else 0)
        self.right_zone.layout().invalidate()
        self._layout()

    def set_action_gap(self, gap: int) -> None:
        """The room between the last action and the window buttons: 12 px (step 2), 8 in the Photos viewer, none in
        Task Manager (canvas steps 8 and 9). A bar with the 4 px gap rhythm (window_button_gap) adds that gap on both
        sides."""
        self._gap.setFixedWidth(px(gap) if gap > 0 else 0)
        self._sync_gap()
        self._layout()

    def _sync_gap(self) -> None:
        self._gap.setVisible(any(not a.isHidden() for a in self.actions) and not self.window_buttons.isHidden()
                             and self._gap.maximumWidth() > 0)

    # ---------------------------------------------------------------------------------------------- layout ---
    def _side(self) -> int:
        """How far each side zone reaches from its window edge: the same on both sides, so the centre is centred on
        the window (not just between the zones). Tabs do not count: they take the room that is left."""
        links = self.pad_left + (self.left_zone.sizeHint().width() if self.tabs is None and not self.left_fill
                                 else 0)
        rechts = self.right_zone.sizeHint().width() + self.pad_right
        vast = self.pad_left + px(self.side_width) if self.side_width is not None else 0
        return max(links, rechts, vast)

    def _between(self, b: int, h: int, centre_w: int) -> None:
        """Place the centre zone in the free room between the left zone (at its natural width) and the right zone.
        When even that is too narrow (a window with a fixed minimum below the bar's), a long title gets '…'. Narrower
        still (KWin puts a window in half of a small screen, with large letters), a short title gives way too: the
        parts in the middle cannot do with less."""
        right_w = self.right_zone.sizeHint().width()
        right_x = b - self.pad_right - right_w
        room = max(0, right_x - self.pad_left)
        least = self.left_zone.minimumSizeHint().width()
        if self.title is not None and least + centre_w > room:
            least = max(0, least - self.title.minimumSizeHint().width())
        left_w = min(self.left_zone.sizeHint().width(), max(0, room - centre_w))
        left_w = max(left_w, min(least, room))
        left_x = self.pad_left + left_w
        self.left_zone.setGeometry(self.pad_left, 0, max(0, left_w), h)
        self.right_zone.setGeometry(right_x, 0, max(0, right_w), h)
        self.centre_zone.setGeometry(left_x, 0, max(0, right_x - left_x), h)

    def _action_spacing(self) -> int:
        """The room after a magnifier placed in front of the right zone: the gap between two actions, or, with no
        action, the room an action keeps from the window buttons (12 px, 20 in the 4 px gap rhythm)."""
        if any(not a.isHidden() for a in self.actions):
            return self.right_layout.spacing()
        if self.window_buttons.isHidden():
            return 0
        return self._gap.maximumWidth() + 2 * self.right_zone.layout().spacing()

    def _search_plan(self, b: int) -> tuple[str, int, int, int]:
        """Where a TitleSearch goes in a bar b px wide: (state, x, width, left zone width). state 'classic' means the
        field has its full width in the usual layout (truly centred, side zones as wide as each other)."""
        veld = self.search
        breed, smal = px(veld.design_width), px(veld.min_width)
        gap = px(TITLE_BAR["gap_before_window_buttons"])
        g_links = px(8) if self.left_fill else gap   # Files' path stops 8 px before the field, a title 12
        rx = max(0, b - self.pad_right - self.right_zone.sizeHint().width())
        hi = rx - gap   # the field ends 12 px before the right zone at the latest
        titel = self.title if self.title is not None and not self.title.isHidden() else None
        # The left zone's minimum as if the title had not stepped aside (the plan must not depend on its own outcome),
        # and without the title: what an opened field leaves beside it (≡, Back).
        title_keep = titel.keep_width() if titel is not None else 0
        l_min = self.left_zone.minimumSizeHint().width() + (title_keep if titel is not None and titel.stepped_aside else 0)
        l_buttons = l_min - title_keep
        l_nat = max(l_min, self.left_zone.sizeHint().width())
        # How wide the left zone is with the title (or Files' path) cut down to what it keeps before the field
        # shrinks (l_keep: a long title gives way to a centred full field, a short one stays whole), and cut down to
        # what still means something (l_mean: 'Sett…'). Files' path shortens itself down to its minimum.
        keep = px(self.TITLE_KEEP)
        if titel is not None:
            hint = titel.sizeHint().width()
            l_keep = max(l_min, l_nat - max(0, hint - max(keep, titel.meaningful_width())))
            l_mean = max(l_min, l_nat - max(0, hint - titel.meaningful_width()))
        elif self.left_fill:
            l_keep, l_mean = min(l_nat, l_min + keep), l_min
        else:
            l_keep = l_mean = l_nat
        if self.centre_mode == "window":
            zijde = self._side()
            if b - 2 * zijde >= breed + 2 * gap:
                return "classic", zijde, b - 2 * zijde, zijde - self.pad_left
            # 1. Still centred on the window, narrower.
            c = max(self.pad_left + l_keep + g_links, b - hi)
            w = min(breed, b - 2 * c)
            if w >= smal:
                x = (b - w) // 2
                return "full", x, w, x - g_links - self.pad_left
        # 2. In the room between the sides.
        lo = self.pad_left + l_keep + g_links
        if hi - lo >= smal:
            w = min(breed, hi - lo)
            x = lo + (hi - lo - w) // 2
            return "full", x, w, x - g_links - self.pad_left
        # 3. Files' path cut down to its minimum; the field at its narrowest. A title is not cut down for the field
        # (below): folded, the magnifier leaves it the room again, so cutting or hiding it here would make it come
        # back as the window gets narrower. The field folds first; only then does the title get '…'.
        if titel is None and l_mean < l_keep and hi - (self.pad_left + l_mean + g_links) >= smal:
            x = hi - smal
            return "full", x, smal, x - g_links - self.pad_left
        # 4. Without a title: the left zone at its narrowest (Files' path) and the field gets the room.
        lo = self.pad_left + l_min + g_links
        if titel is None and hi - lo >= smal:
            w = min(breed, hi - lo)
            x = lo + (hi - lo - w) // 2
            return "full", x, w, x - g_links - self.pad_left
        # 5. Too narrow: open over the bar, or folded into the magnifier. Opened, the field keeps the left zone's
        # buttons (≡, Back; the title steps aside) while it still gets OPEN_MIN px there; else it covers the bar up
        # to the right zone.
        if self._search_open:
            lo = self.pad_left + l_buttons + g_links
            if l_buttons > 0 and hi - lo >= px(veld.OPEN_MIN):
                w = min(breed, hi - lo)
                return "open", lo + (hi - lo - w) // 2, w, l_buttons
            lo = self.pad_left
            w = max(0, min(breed, hi - lo))
            return "open", lo + (hi - lo - w) // 2, w, 0
        k = self.search_button.width()
        x = max(0, rx - self._action_spacing() - k)
        return "folded", x, k, x - g_links - self.pad_left

    def _search_layout(self, b: int, h: int) -> bool:
        """Lay out a bar with a TitleSearch in the centre (see set_search). False: the usual layout does it."""
        veld = self.search
        if not isinstance(veld, TitleSearch) or self.search_button is None:
            return False
        if not veld.wanted or self.tabs is not None:
            veld.set_folded(False)
            if veld.focusProxy() is not None:
                veld.setFocusProxy(None)
            self.search_button.hide()
            self.left_zone.show()
            if self.title is not None and self.title.stepped_aside:
                self.title.stepped_aside = False
                self.title.updateGeometry()
            self._search_open = False
            self._search_state = "none"
            return False
        state, x, w, left_w = self._search_plan(b)
        if (state == "folded" and not veld.is_folded() and not self._closing_search
                and self._field_focused()):
            # The window got too narrow while the field has the keyboard focus (a resize, KWin tiling it): open it
            # over the bar instead, so the focus and what is typed next stay in the field.
            self._search_open = True
            state, x, w, left_w = self._search_plan(b)
        if state in ("classic", "full"):
            self._search_open = False   # (there is room again)
        titel = self.title
        if titel is not None and titel.stepped_aside != (state == "open"):
            titel.stepped_aside = state == "open"
            titel.updateGeometry()
            self.left_layout.invalidate()
        knop_focus = state != "folded" and self.search_button.isVisible() and self._button_focused()
        veld.set_folded(state == "folded")
        # Folded, the field hands its focus to the magnifier, which opens it: Qt's own setFocus() reaches it too.
        proxy = self.search_button if state == "folded" else None
        if veld.focusProxy() is not proxy:
            veld.setFocusProxy(proxy)
        if knop_focus:
            # Wide enough again while the magnifier has the focus: the field it stood for takes it over.
            QLineEdit.setFocus(veld, Qt.FocusReason.OtherFocusReason)
        self.search_button.setVisible(state == "folded")
        self.search_button.sync_lit()   # (the app may have changed the text with its signals blocked)
        links_zichtbaar = state != "open" or left_w > 0
        self.left_zone.setVisible(links_zichtbaar)
        self._search_state = "full" if state == "classic" else state
        if state == "classic":
            return False
        rx = max(0, b - self.pad_right - self.right_zone.sizeHint().width())
        self.right_zone.setGeometry(rx, 0, max(0, b - self.pad_right - rx), h)
        self.centre_zone.setGeometry(x, 0, max(0, w), h)
        if links_zichtbaar:
            self.left_zone.setGeometry(self.pad_left, 0, max(0, left_w), h)
        return True

    def _field_focused(self) -> bool:
        """The search field has the keyboard focus, or gets it back when its window is active again."""
        veld = self.search
        return veld.hasFocus() or (veld.isVisible() and veld.window().focusWidget() is veld)

    def _button_focused(self) -> bool:
        k = self.search_button
        return k is not None and (k.hasFocus() or k.window().focusWidget() is k)

    def _layout(self) -> None:
        self._sync_gap()   # an action that was hidden or shown since
        hints = (self.minimumSizeHint(), self.sizeHint())
        if hints != self._hints:
            # What the bar needs changed (a title, an action, large letters): the window's layout must know.
            self._hints = hints
            self.updateGeometry()
        b, h = self.width(), self.bar_height
        if self._search_layout(b, h):
            return
        gap = px(TITLE_BAR["gap_before_window_buttons"])
        # What the right zone needs from the right edge. It is never pushed off the bar: what is on the left gives way.
        rechts = min(b, self.right_zone.sizeHint().width() + self.pad_right)
        zijde = self._side()
        midden = self.centre_zone.sizeHint().width() if self.centre_layout.count() else 0
        # How far each side zone reaches from its window edge at the narrowest: the right zone whole, the left zone
        # at its minimum (a title keeps its short name, tabs scroll).
        narrowest = max(rechts, self.pad_left + self.left_zone.minimumSizeHint().width())
        if midden and self.tabs is None and not self.left_fill:
            # 'between' (Calculator, Snipping Tool), or a window-centred centre that cannot shrink enough to stay
            # centred 12 px from both side zones at their narrowest (a segment in a narrow window): the free room
            # between the sides. A centre that can shrink (Photos' file name) stays centred below and gets '…'.
            if (self.centre_mode == "between"
                    or b - 2 * (narrowest + gap) < self.centre_zone.minimumSizeHint().width()):
                self._between(b, h, midden)
                return
        if midden:
            if b - 2 * zijde < midden + 2 * gap:
                # Too narrow: the centre stays centred and keeps 12 px from each side zone. It gets what is left
                # once both side zones have their minimum (a long file name in Photos is cut off with '…'), and the
                # left zone (a long title gets '…') gets as much as the right one.
                zijde = max(narrowest, (b - midden) // 2 - gap)
                mx, mb = zijde + gap, max(0, b - 2 * (zijde + gap))
            else:
                mx, mb = zijde, b - 2 * zijde
            self.centre_zone.setGeometry(mx, 0, mb, h)
            if self.left_fill:
                # Up to the centre zone's content, 8 px before it (Files' path).
                links_b = mx + max(0, (mb - midden) // 2) - px(8) - self.pad_left
            else:
                links_b = zijde - self.pad_left
        else:
            self.centre_zone.setGeometry(0, 0, 0, h)
            # Nothing in the middle: the left zone (tabs, or a long title as in the Videos overlay) gets everything up
            # to 12 px before the right zone, and no more than it needs; a TitleLabel cuts its text off with '…'. A
            # filling widget (add_left(fill=True): Characters' search pill) reaches up to 8 px before the right zone.
            if self.left_fill:
                links_b = b - zijde - px(8) - self.pad_left
            else:
                links_b = b - rechts - gap - self.pad_left
                if self.tabs is None:
                    links_b = min(links_b, zijde - self.pad_left)
        self.left_zone.setGeometry(self.pad_left, 0, max(0, links_b), h)
        rx = max(0, b - (zijde if midden else rechts))
        self.right_zone.setGeometry(rx, 0, max(0, b - self.pad_right - rx), h)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._layout()

    def _folding_search(self) -> bool:
        """A TitleSearch the app shows, in a bar without tabs: it shrinks and folds (_search_layout)."""
        return (isinstance(self.search, TitleSearch) and self.search.wanted and self.search_button is not None
                and self.tabs is None)

    def sizeHint(self) -> QSize:  # noqa: N802
        # A search field counts at its designed width, folded or not (the hint must not change with the width).
        centre_w = px(self.search.design_width) if self._folding_search() else self.centre_zone.sizeHint().width()
        if self.centre_mode == "between":
            return QSize(self.pad_left + self.left_zone.sizeHint().width() + centre_w
                         + self.right_zone.sizeHint().width() + self.pad_right, self.height())
        return QSize(2 * self._side() + centre_w, self.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """The left zone as narrow as it goes (a title keeps a short name and can get '…' after that, tabs scroll),
        the whole centre (a segment or the Snipping Tool's tools cannot shrink; a search field folds into its
        magnifier), the whole right zone, and the room _layout() keeps between them: 12 px before the right zone when
        nothing is in the middle (8 px after a filling left zone), 12 px on both sides of a centre centred on the
        window. 'between' puts the centre in the free room between the zones (_between), with no gap of its own."""
        gap = px(TITLE_BAR["gap_before_window_buttons"])
        links = self.pad_left + self.left_zone.minimumSizeHint().width()
        rechts = self.right_zone.sizeHint().width() + self.pad_right
        if self._folding_search():
            g_links = px(8) if self.left_fill else gap
            return QSize(links + g_links + self.search_button.width() + self._action_spacing() + rechts, self.height())
        if not self.centre_layout.count():
            if self.left_fill:
                vast = self.pad_left + px(self.side_width) if self.side_width is not None else 0
                return QSize(links + px(8) + max(rechts, vast), self.height())
            return QSize(links + gap + rechts, self.height())
        centre_w = self.centre_zone.minimumSizeHint().width()
        if self.centre_mode == "between":
            return QSize(links + centre_w + rechts, self.height())
        if self.tabs is None and not self.left_fill:
            # Narrower than both side zones at their narrowest plus the gaps, _layout() falls back to _between: the
            # centre then sits in the free room, which still holds the two gaps.
            return QSize(links + gap + centre_w + gap + rechts, self.height())
        # Tabs or a filling left zone: the centre stays centred on the window, so both sides need the wider one.
        return QSize(2 * (max(links, rechts) + gap) + centre_w, self.height())

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.LayoutRequest:
            self._layout()
        elif e.type() in (QEvent.Type.HoverEnter, QEvent.Type.HoverMove):
            at = e.position()
            # (Over the button itself its own hover counts.)
            on = self.near_button(at)
            inside = on is not None and on.rect().contains(on.mapFrom(self, at.toPoint()))
            if inside and on is self._near:
                self._near = None
            else:
                self._hover_near(None if inside else at)
        elif e.type() == QEvent.Type.HoverLeave:
            self._hover_near(None)
        return super().event(e)

    # ---------------------------------------------------------------------------------------------- paint ---
    def bar_colour(self) -> QColor | None:
        if self.overlay:
            return None
        return _kleur(self.surface, self)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        kleur = self.bar_colour()
        if kleur is not None:
            p.fillRect(0, 0, self.width(), self.bar_height, kleur)
        if self.line:
            p.fillRect(0, self.bar_height, self.width(), 1, _kleur("rand", self))
        p.end()

    def thema_veranderd(self) -> None:
        for veld in self.findChildren(TitleSearch):
            veld.thema_veranderd()
        self.update()
        for w in self.findChildren(QWidget):
            w.update()

    def set_palette(self, colours: dict[str, str] | None) -> None:
        """Paint the bar and everything in it (tabs, glyphs, window buttons, search) with these colour tokens
        instead of the app's K: a dict like bugos_ui.thema_kleuren() gives. The terminal does this when the terminal
        is dark and BugOS is light, so the bar is one surface with the terminal (canvas step 3). None: K again (or
        the stage tokens, see set_stage)."""
        self.colours = dict(colours) if colours is not None else None
        self.thema_veranderd()

    def set_stage(self, aan: bool, surface: str | None = None) -> None:
        """The bar of a dark stage (Photos viewer, canvas step 8: a dark bar with a dark hairline over the photo), in
        light too. surface: the token for the bar (taken from stage_tokens()); None keeps the current one. A palette
        of its own (set_palette) wins over the stage."""
        if surface is not None:
            self.surface = surface
        if aan != self.stage or surface is not None:
            self.stage = aan
            self.thema_veranderd()

    # ----------------------------------------------------------------------------------- window behaviour ---
    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        w = self.window()
        if w is not self._venster:
            if self._venster is not None:
                self._venster.removeEventFilter(self)
            self._venster = w
            if w is not None and w is not self:
                w.installEventFilter(self)
        self._sync_gap()
        self.window_buttons.sync()
        self._content_focus()
        self._layout()

    def _first_content(self) -> QWidget | None:
        """The first widget in the window's focus chain that takes Tab, can have the focus now and is not in the bar."""
        w = self.window()
        x = w.nextInFocusChain() if w is not None else None
        while x is not None and x is not w:
            if (x.focusPolicy() & Qt.FocusPolicy.TabFocus and x.isEnabled() and x.isVisibleTo(w)
                    and not self.isAncestorOf(x) and x.focusProxy() is None):
                return x
            x = x.nextInFocusChain()
        return None

    def _content_focus(self) -> None:
        """Give a new window's first focus to its content, once, before the window is activated. Qt gives it to the
        first widget in the focus chain that takes Tab, and with the bar on top that is ≡: a Space right after
        opening would open the menu and a screen reader would first say 'Menu'. Tab still reaches ≡ (after the last
        control of the content, or with Shift+Tab). A window that chose its own focus keeps it."""
        w = self.window()
        if self._focus_done or self.menu_button is None or w is None or w is self or w.focusWidget() is not None:
            return
        self._focus_done = True
        x = self._first_content()
        if x is not None:
            # Not yet active: this only records the window's focus widget; Qt focuses it on activation, with the
            # same reason (ActiveWindowFocusReason) as its own choice, so no focus ring shows.
            x.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def _first_activation(self) -> None:
        """When the window is first activated and Qt still gave ≡ the focus (nothing in the content could take it
        when the window was shown, such as Cloud backup's choices while it looks for rclone): move it to the content
        after all, or else let nothing have it, so a Space does not open the menu."""
        if "_activated" not in self.__dict__ or self._activated or self.menu_button is None:
            return   # (the first check: a bar deleted from Python before the timer ran)
        w = self.window()
        if w is None or not w.isActiveWindow():
            return
        self._activated = True
        if QApplication.focusWidget() is self.menu_button:
            x = self._first_content()
            if x is not None:
                x.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
            else:
                self.menu_button.clearFocus()

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        if "_venster" not in self.__dict__:
            # The window is being deleted from Python: its last events come to a bare wrapper without our state.
            return False
        if obj is self._venster:
            if e.type() == QEvent.Type.WindowStateChange:
                self.window_buttons.sync()
                self._fullscreen()
            elif e.type() == QEvent.Type.ActivationChange:
                self._activation()
                if not self._activated:
                    QTimer.singleShot(0, self, self._first_activation)   # Qt sets the focus after this event
        elif self.auto_hide and e.type() in (QEvent.Type.MouseMove, QEvent.Type.HoverMove):
            if isinstance(obj, QWidget) and obj.window() is self.window():
                self._overlay_toon()
        if self.auto_hide and obj is self.parentWidget() and e.type() == QEvent.Type.Resize:
            self._overlay_plaats()
        return False

    def _activation(self) -> None:
        w = self.window()
        actief = w is None or w.isActiveWindow()
        if self.title is not None:
            self.title.set_active(actief)
        for k in self.findChildren(BarButton):
            k.update()

    def _fullscreen(self) -> None:
        w = self.window()
        if self.overlay or w is None:
            return
        if w.isFullScreen() and self.isVisible():
            self._fullscreen_hidden = True
            self.hide()
        elif not w.isFullScreen() and self._fullscreen_hidden:
            self._fullscreen_hidden = False
            self.show()

    def near_button(self, at: QPointF) -> "BarButton | None":
        """The button a click on the bar next to it is for: right above or below it, and for the outer ones also up to the
        edge of the window. In a maximized window the corner of the screen is the easiest place to hit."""
        if not 0 <= at.y() < self.bar_height:
            return None
        found = [(k.mapTo(self, QPoint(0, 0)).x(), k) for k in self.findChildren(BarButton)
                 if k.isVisibleTo(self) and not k.visibleRegion().isEmpty()]
        if not found:
            return None
        found.sort(key=lambda f: f[0])
        last_x, last = found[-1]
        if at.x() >= last_x + last.width() and last.kind == "close":
            return last
        first_x, first = found[0]
        if at.x() < first_x and first_x <= self.pad_left:
            return first
        return next((k for x, k in found if x <= at.x() < x + k.width()), None)

    def _for(self, k: "BarButton", at: QPointF) -> bool:
        return self.near_button(at) is k or k.rect().contains(k.mapFrom(self, at.toPoint()))

    def _hover_near(self, at: QPointF | None) -> None:
        k = self.near_button(at) if at is not None and self._druk is None else None
        if k is self._near:
            return
        for b, on in ((self._near, False), (k, True)):
            if b is not None and shiboken6.isValid(b) and b._hover != on:
                b._hover = on
                b.update()
        self._near = k

    def mousePressEvent(self, e) -> None:  # noqa: N802
        near = self.near_button(e.position()) if e.button() == Qt.MouseButton.LeftButton else None
        if near is not None:
            self._pressed = near
            if near.isEnabled():
                near.setDown(True)
            e.accept()
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self._druk = e.position()
            self._bewogen = False
            e.accept()
            return
        super().mousePressEvent(e)

    def contextMenuEvent(self, e) -> None:  # noqa: N802
        """Right-click on empty bar space or on a window button opens the window operations menu. Children with a
        menu of their own (the search field) accept the event first, so it never reaches the bar."""
        e.accept()
        show_window_menu(self)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._pressed is not None:
            if self._pressed.isEnabled():
                self._pressed.setDown(self._for(self._pressed, e.position()))
            e.accept()
            return
        if self._druk is not None and not self._bewogen and e.buttons() & Qt.MouseButton.LeftButton:
            if (e.position() - self._druk).manhattanLength() >= QApplication.startDragDistance():
                self._bewogen = True
                venster = self.window().windowHandle()
                if venster is not None and not self.window().isFullScreen():   # a full-screen window stays put
                    venster.startSystemMove()
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        self._druk = None
        near, self._pressed = self._pressed, None
        if near is not None:
            e.accept()
            near.setDown(False)
            if near.isEnabled() and self._for(near, e.position()):
                near.click()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.near_button(e.position()) is not None:
            self.mousePressEvent(e)   # two quick clicks on a button, not on the bar
            return
        if e.button() == Qt.MouseButton.LeftButton:
            e.accept()
            if not self.window().isFullScreen():
                toggle_maximized(self.window())
            elif self.on_fullscreen_double_click is not None:
                self.on_fullscreen_double_click()
            return
        super().mouseDoubleClickEvent(e)

    # ------------------------------------------------------------------------------------------- overlay ---
    def set_overlay(self, aan: bool, auto_hide: bool = True) -> None:
        """See-through bar over a video: light text and glyphs, no line, hides after 2 s without pointer movement and
        comes back when the pointer moves. It places itself over the top of its parent.

        auto_hide=False: only the look. The app places the bar (in its own layer over the video) and shows and hides
        it together with its other controls (Videos)."""
        self.overlay = aan
        self.auto_hide = aan and auto_hide
        self.line = self.line and not aan
        self.setFixedHeight(self.bar_height + (1 if self.line else 0))
        self.window_buttons.set_overlay(aan)
        for k in self.findChildren(BarButton):
            k.overlay = aan
        if self.title is not None:
            self.title.overlay = aan
            self.title.update()
        app = QApplication.instance()
        if self.auto_hide:
            if self.parentWidget() is not None:
                self.parentWidget().installEventFilter(self)
                self.parentWidget().setMouseTracking(True)
            if app is not None:
                app.installEventFilter(self)
            self._overlay_plaats()
            self._verberg.start()
        else:
            if app is not None:
                app.removeEventFilter(self)
            self._verberg.stop()
        self.update()

    def _overlay_plaats(self) -> None:
        ouder = self.parentWidget()
        if ouder is not None:
            self.setGeometry(0, 0, ouder.width(), self.height())
            self.raise_()

    def _overlay_toon(self) -> None:
        if not self.isVisible():
            self.show()
            self._overlay_plaats()
        self._verberg.start()

    def _overlay_weg(self) -> None:
        if self.auto_hide and not self.rect().contains(self.mapFromGlobal(QCursor.pos())):
            self.hide()


# Apps take all of this from bugos_ui (from bugos_ui import TitleBar). bugos_ui imports it at its end; when this file
# was imported first, bugos_ui could not, so hand the names over here.
for _naam in ("BarButton", "TitleBar", "TitleLabel", "TitleSearch", "TitleTabBar", "WindowButtons",
              "own_title_bar_active", "paint_glyph", "show_window_menu"):
    setattr(bugos_ui, _naam, globals()[_naam])
