"""The title bar of the BugOS apps: one 38 px bar per window (design canvas step 2, docs/BRAND.md).

Apps get this from bugos_ui (from bugos_ui import TitleBar), like the rest of the shell; this file belongs to it.

One bar does everything the old KWin bar, the tab row and the menu bar did together. Three zones:

    | left: menu or back, the title, or tabs | centre: search, segment or name | right: actions, 12 px, min max close |

The centre zone is truly centred on the window: both side zones get the same width (side_width, or the wider of the
two). The window buttons are painted here (QPainter in logical pixels, snapped to device pixels, so they stay crisp at
125, 150 or 200 %) and only show when no other title bar is drawn above the window (own_title_bar_active()), so a
window never gets two sets of window buttons. The bar itself always shows: it carries the tabs and the search field.

Behaviour, like a server-side bar:
- drag the bar to move the window (startSystemMove once the pointer moved past the drag distance; never on the press
  itself, which would swallow the second click of a double-click);
- double-click toggles maximize (only for a window that can change its size);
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

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QHBoxLayout, QLabel, QLineEdit, QMenu, QProxyStyle, QSizePolicy, QStyle,
    QStyleFactory, QTabBar, QWidget,
)

import bugos_ui  # SCHAAL and the theme via the module: maak_app sets them when the app starts
from bugos_ui import K, TITLE_BAR, WINDOW_GLYPHS, px, ring_zichtbaar, t

# The list of apps that draw their own bar (one desktop id per line). The BugOS KWin decoration reads the same file
# and leaves out its own bar for these apps; see own_title_bar_active().
OWN_TITLE_BAR_LIST = Path("/usr/share/bugos/own-title-bar")
# The KWin decoration plugin that knows about the list. Under any other decoration (Aurorae, Breeze) KWin draws a bar
# with window buttons itself.
DECORATION = "org.bugos.decoration"


# ============================================================================== who draws the window buttons ===

def _kwinrc_library() -> str:
    """The decoration library in kwinrc [org.kde.kdecoration2]: the user's own file first, then XDG_CONFIG_DIRS
    (Plasma puts ~/.config/kdedefaults there), then /etc/xdg."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    mappen = [config] + [Path(m) for m in (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if m]
    for m in mappen:
        waarde = bugos_ui._lees_kdeglobals(m / "kwinrc").get("org.kde.kdecoration2", {}).get("library")
        if waarde:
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
    try:
        from PySide6.QtDBus import QDBusConnection, QDBusInterface
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return
        QDBusInterface("org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component",
                       bus).asyncCall("invokeShortcut", "Window Operations Menu")
    except Exception:  # noqa: BLE001  (no QtDBus or no KWin: Alt+F3 and the ≡ menu still work)
        pass


# ====================================================================================================== colours ===

def _kleur(naam: str | QColor) -> QColor:
    return QColor(naam) if isinstance(naam, QColor) else QColor(K.get(naam, naam))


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

    kind: 'window' (minimize, maximize), 'close' (red on hover), 'action' (32x26, 14 px glyph), 'menu' or 'back'
    (28x26, 14 px glyph), 'tab' (the 26x26 '+' next to tabs, 13 px glyph)."""

    def __init__(self, glyph: str, tip: str, kind: str = "action", parent: QWidget | None = None):
        super().__init__(parent)
        self.glyph = glyph
        self.kind = kind
        self.overlay = False
        self.ink = "tekst2"   # the glyph at rest (the ≡ next to an app's name is tekst: canvas steps 8 to 10)
        self._hover = False
        if kind in ("window", "close"):
            w, h = TITLE_BAR["window_button"]
            self.glyph_px = TITLE_BAR["glyph"]
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # never takes the focus: Tab starts in the content
        elif kind in ("menu", "back"):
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
        self.setFixedSize(px(w), px(h))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.set_tip(tip)

    def set_tip(self, tip: str) -> None:
        self.setToolTip(tip)
        self.setAccessibleName(tip)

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

    def colours(self) -> tuple[QColor | None, QColor]:
        """(tile colour or None, glyph colour) for the state the button is in now."""
        actief = self._window_active()
        if self.overlay:
            wit = QColor(K["accent_tekst"])
            if self.isDown() or self._hover:
                if self.kind == "close":
                    return _kleur("knop_hoofd_druk" if self.isDown() else "knop_hoofd"), wit
                tegel = QColor(wit)
                tegel.setAlphaF(0.22 if self.isDown() else 0.14)
                return tegel, wit
            return None, wit
        if not self.isEnabled():
            # Dimmed: halfway between tekst3 and the bar (the canvas draws Back without history like this).
            return None, _meng(_kleur("tekst3"), _kleur(K["achter"]), 0.5)
        if self.kind == "close" and (self._hover or self.isDown()):
            return _kleur("knop_hoofd_druk" if self.isDown() else "knop_hoofd"), QColor("#FFFFFF")
        if self.isDown():
            return _kleur("knop_druk"), _kleur("tekst")
        if self._hover:
            return _kleur("knop_hover"), _kleur("tekst")
        if self.isChecked():
            # The open ≡ menu (step 2: knop_hover); a chosen toggle such as Files' grid view (step 3: knop).
            return _kleur("knop_hover" if self.kind == "menu" else "knop"), _kleur("tekst")
        if not actief or self.kind == "tab":
            return None, _kleur("tekst3")   # the canvas draws the '+' after the tabs in tekst3
        return None, _kleur(self.ink)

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
        if ring_zichtbaar(self):
            p.setPen(QPen(_kleur("accent"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), straal - 1, straal - 1)
        g = px(self.glyph_px)
        vak = QRectF((r.width() - g) / 2, (r.height() - g) / 2, g, g)
        paint_glyph(p, self.glyph, vak, inkt, TITLE_BAR["glyph_line"] * bugos_ui.SCHAAL)
        p.end()


class WindowButtons(QWidget):
    """Minimize, maximize (or restore) and close, in Windows order, flush right. Hidden when another title bar already
    has them (own_title_bar_active() is False)."""

    NAMES = ("min", "max", "close")

    def __init__(self, buttons: tuple[str, ...] = NAMES, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("titlebar_window_buttons")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.min = BarButton("minimize", t("Minimaliseren", "Minimize"), "window")
        self.max = BarButton("maximize", t("Maximaliseren", "Maximize"), "window")
        self.close_ = BarButton("close", t("Sluiten", "Close"), "close")
        for naam, k in zip(self.NAMES, (self.min, self.max, self.close_)):
            k.setObjectName(f"titlebar_{naam}")
            k.setProperty("window_button", naam)
            lay.addWidget(k)
        self.min.clicked.connect(lambda _c=False: self.window().showMinimized())
        self.max.clicked.connect(lambda _c=False: toggle_maximized(self.window()))
        self.close_.clicked.connect(lambda _c=False: self.window().close())
        self.set_buttons(buttons)
        self.setVisible(own_title_bar_active())

    def buttons(self) -> list[BarButton]:
        return [k for k in (self.min, self.max, self.close_) if not k.isHidden()]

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


def can_resize(w: QWidget) -> bool:
    return w.minimumSize() != w.maximumSize()


def toggle_maximized(w: QWidget) -> None:
    if not can_resize(w):
        return
    if w.isMaximized():
        w.showNormal()
    else:
        w.showMaximized()


# ========================================================================================================= text ===

class TitleLabel(QLabel):
    """The title in the bar: 12.5 px Inter medium (draw_text), cut off with '…' when it does not fit. Clicks and drags
    go through it to the bar (move the window, double-click to maximize). text() is the whole title."""

    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("titlebar_title")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.active = True
        self.overlay = False
        self.ink = "tekst"   # the colour in an active window (Photos' '· 3 van 24' is tekst3)
        self.weight = TITLE_BAR["title_weight"]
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
            return _kleur("accent_tekst")
        return _kleur(self.ink if self.active else "tekst3")

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(int(text_width(self.text(), self.weight) + 0.999), px(TITLE_BAR["height"]))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(int(text_width("…", self.weight) + 1), px(TITLE_BAR["height"]))

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        draw_text(p, QRectF(self.rect()), self.text(), self.colour(), self.weight)
        p.end()


class TitleSearch(QLineEdit):
    """The search field in the bar: 340x26 (Files 320), corners 6 (pill=True: 400x28, round), a 13 px magnifier,
    12.5 px text. A QLineEdit, so apps use it like any search field (textChanged, setFocus, setText).

    Its surface is one step below the bar, as in the canvas (where the light field is a shade darker than the white
    bar: slightly recessed): knop on the achter bar in light, vlak in dark and true black."""

    def __init__(self, hint: str, width: int = 340, pill: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("titlebar_search")
        self.pill = pill
        self.pad = 12 if pill else 10   # the canvas pads the pill (Store, step 10) 12 px, the field 10 px
        self.hint = hint
        self.setAccessibleName(hint)
        self.setClearButtonEnabled(True)
        self.setFixedSize(px(width), px(28 if pill else TITLE_BAR["tab_height"]))
        self.thema_veranderd()

    @staticmethod
    def field_colour() -> str:
        return K["vlak"] if bugos_ui.DONKER else K["knop"]

    @staticmethod
    def typed_font() -> QFont:
        """The font of typed text: 12.5 px like the hint. QFont only knows whole pixels (13), so the 13 px font is
        narrowed to 12.5/13 (QFont.setStretch): the text is as wide as the canvas' 12.5 px and the cursor and the
        selection, which QLineEdit draws itself, still match the letters."""
        doel = text_px()
        pixels = max(1, math.floor(doel + 0.5))
        f = QFont(bar_font(400, doel))
        f.setPixelSize(pixels)
        f.setStretch(max(1, round(100 * doel / pixels)))
        return f

    def thema_veranderd(self) -> None:
        straal = self.height() // 2 if self.pill else px(TITLE_BAR["button_radius"])
        # Text starts at 32 px: 1 border + 10 padding (pill: 12) + 13 magnifier + 8 gap (QLineEdit adds 2 itself). With focus the
        # border is 2 px, like every BugOS QLineEdit, and the padding 1 px less, so the text does not move.
        links = self.text_x() - 1 - 2
        rechts = px(4)
        f = self.typed_font()
        self.setFont(f)
        # font-size here too: the app's QLineEdit rule (13 px) would win over setFont otherwise. The stretch of
        # setFont stays, a style sheet cannot set one.
        self.setStyleSheet(
            f"QLineEdit#titlebar_search {{ background: {self.field_colour()}; border: 1px solid {K['rand']}; "
            f"border-radius: {straal}px; padding: 0 {rechts}px 0 {links}px; font-size: {f.pixelSize()}px; "
            f"font-weight: 400; color: {K['tekst']}; selection-background-color: {K['accent']}; }}"
            f"QLineEdit#titlebar_search:focus {{ border: 2px solid {K['accent']}; "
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
        paint_glyph(p, "search", vak, "tekst3", TITLE_BAR["glyph_line"] * g / 24)
        if not self.text():
            x = self.text_x()
            draw_text(p, QRectF(x, 0, self.width() - x - px(8), self.height()), self.placeholderText(), "tekst3", 400)
        p.end()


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
        if isinstance(w, TitleTabBar) and el == QStyle.PrimitiveElement.PE_FrameTabBarBase:
            return
        super().drawPrimitive(el, opt, p, w)


class TitleTabBar(QTabBar):
    """Tabs in the bar (text editor, terminal, PDF): 26 high, corners 6, 10 px padding, 4 px apart (the bar's gap, so
    the first tab starts 4 px after the ≡ and the '+' of TitleBar.add_new_tab 4 px after the last tab). The open tab
    is on knop in 12.5 px medium, the others 12.5 px regular in tekst3; each tab is as wide as its own text, as in the
    canvas. A red dot = not saved (set_unsaved). The x to close shows on the open tab and under the mouse. Tabs still
    move with drag and drop."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("titlebar_tabs")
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
        self.setFixedHeight(px(TITLE_BAR["tab_height"]))
        self._onder = -1
        self.currentChanged.connect(self._gekozen)

    def set_unsaved(self, index: int, unsaved: bool) -> None:
        """The red dot before the name: this document has changes that are not saved."""
        self.setTabData(index, {**(self.tabData(index) or {}), "unsaved": unsaved})
        self._herschik(index)

    def is_unsaved(self, index: int) -> bool:
        data = self.tabData(index)
        return bool(isinstance(data, dict) and data.get("unsaved"))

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
        return px(TITLE_BAR["gap"]) if i > 0 else 0

    def tile_width(self, i: int) -> float:
        """The width of tab i's tile: padding, dot, text and x, as the canvas measures them (not rounded)."""
        breed = text_width(self.tabText(i), self.tab_weight(i)) + 2 * px(TITLE_BAR["tab_pad"])
        if self.is_unsaved(i):
            breed += px(6) + px(TITLE_BAR["tab_gap"])
        if self.tabsClosable():
            breed += px(16) + px(4)
        return breed

    def tabSizeHint(self, i: int) -> QSize:  # noqa: N802
        # Rounded up, so the text never gets '…' for a fraction of a pixel; a long name stops at 220 px.
        return QSize(self.spacing(i) + min(math.ceil(self.tile_width(i) - 0.01), px(220)),
                     px(TITLE_BAR["tab_height"]))

    def minimumTabSizeHint(self, i: int) -> QSize:  # noqa: N802
        return QSize(self.spacing(i) + px(60), px(TITLE_BAR["tab_height"]))

    def tile_rect(self, i: int, rect: QRectF | None = None) -> QRectF:
        """The tile of tab i: its tab rect without the spacing in front of it."""
        r = QRectF(self.tabRect(i) if rect is None else rect)
        return r.adjusted(self.spacing(i), 0, 0, 0)

    def label_rect(self, i: int, rect: QRectF | None = None) -> QRectF:
        """Where tab i's name is painted (after the dot, before the x)."""
        r = self.tile_rect(i, rect)
        x = r.x() + px(TITLE_BAR["tab_pad"])
        if self.is_unsaved(i):
            x += px(6) + px(TITLE_BAR["tab_gap"])
        rechts = r.right() - px(TITLE_BAR["tab_pad"]) - (px(20) if self.tabsClosable() else 0)
        return QRectF(x, r.y(), max(0.0, rechts - x), r.height())

    def paint_tab(self, p: QPainter, opt) -> None:
        i = opt.tabIndex if opt.tabIndex >= 0 else self.currentIndex()
        open_ = bool(opt.state & QStyle.StateFlag.State_Selected)
        r = self.tile_rect(i, QRectF(opt.rect))
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        straal = px(TITLE_BAR["tab_radius"])
        if open_ or i == self._onder:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_kleur("knop") if open_ else _kleur("vlak_hover"))
            p.drawRoundedRect(r, straal, straal)
        if self.is_unsaved(i):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_kleur("accent" if not bugos_ui.DONKER else "accent_gekozen"))
            d = px(6)
            p.drawEllipse(QRectF(r.x() + px(TITLE_BAR["tab_pad"]), r.center().y() - d / 2, d, d))
        draw_text(p, self.label_rect(i, QRectF(opt.rect)), self.tabText(i), "tekst" if open_ else "tekst3",
                  TITLE_BAR["title_weight"] if open_ else 400)
        p.restore()

    def tabInserted(self, index: int) -> None:  # noqa: N802
        super().tabInserted(index)
        if self.tabsClosable():
            self._knoppen()

    def setTabsClosable(self, aan: bool) -> None:  # noqa: N802
        super().setTabsClosable(aan)
        self._knoppen()

    def _knoppen(self) -> None:
        """Our own x on each tab; it only shows on the open tab and under the mouse."""
        if not self.tabsClosable():
            return
        for i in range(self.count()):
            k = self.tabButton(i, QTabBar.ButtonPosition.RightSide)
            if not isinstance(k, BarButton):
                k = BarButton("close", t("Tabblad sluiten", "Close tab"), "tab")
                k.glyph_px = 10
                k.setFixedSize(px(16), px(16))
                k.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                k.clicked.connect(lambda _c=False, b=k: self._sluit(b))
                self.setTabButton(i, QTabBar.ButtonPosition.RightSide, k)
            k.setVisible(i == self.currentIndex() or i == self._onder)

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
    other-apps pattern (14 px padding, no menu). centre: 'window' centres the centre zone on the window (Settings,
    Store); 'between' centres it in the free room between what is on the left and what is on the right, as the canvas
    does with a flex-grow middle (Calculator, Snipping Tool).

    The bar's minimumSizeHint covers what is on the left (as narrow as it can go), the centre and the right, so a
    window with the bar in its layout never gets so narrow that the centre is cut off or overlaps the sides."""

    menu_requested = Signal()

    def __init__(self, parent: QWidget | None = None, *, tool: bool = False, line: bool = True,
                 surface: str = "achter", overlay: bool = False, side_width: int | None = None,
                 buttons: tuple[str, ...] = WindowButtons.NAMES, title_only: bool = False, centre: str = "window"):
        super().__init__(parent)
        if centre not in ("window", "between"):
            raise ValueError(f"centre must be 'window' or 'between', not {centre!r}")
        self.centre_mode = centre
        self.setObjectName("titlebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.tool = tool
        self.line = line and not overlay
        self.surface = surface
        self.overlay = overlay
        self.auto_hide = False   # set_overlay: hide after 2 s without pointer movement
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
        rechts.setSpacing(0)
        rechts.addStretch(1)
        self.right_layout = QHBoxLayout()
        self.right_layout.setSpacing(px(TITLE_BAR["gap"]))
        rechts.addLayout(self.right_layout)
        self._gap = QWidget()
        self._gap.setFixedWidth(px(TITLE_BAR["gap_before_window_buttons"]))
        self._gap.hide()
        rechts.addWidget(self._gap)
        self.window_buttons = WindowButtons(buttons)
        rechts.addWidget(self.window_buttons)
        self.title: TitleLabel | None = None
        self.menu_button: BarButton | None = None
        self.back_button: BarButton | None = None
        self.forward_button: BarButton | None = None
        self.search: TitleSearch | None = None
        self.tabs: TitleTabBar | None = None
        self.new_tab_button: BarButton | None = None
        self.actions: list[BarButton] = []
        self.left_fill = False   # the left zone reaches up to the centre zone (Files' path)
        self._druk: QPointF | None = None
        self._bewogen = False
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
        """The ≡ button (28x26) at the left. It opens `menu` 4 px under the bar and looks pressed while it is open.
        ink: the glyph colour at rest; tekst2 next to tabs (step 2), tekst next to the app's name (steps 8 to 10)."""
        k = BarButton("menu", tip or t("Menu", "Menu"), "menu")
        k.ink = ink
        k.setObjectName("titlebar_menu")
        k.setCheckable(True)
        k.menu_ = menu

        def open_menu() -> None:
            # Step 2: the menu opens 4 px under the bar, its left edge on the button's.
            k.setChecked(True)
            menu.popup(self.mapToGlobal(QPoint(self.left_zone.x() + k.x(), self.bar_height + px(4))))

        k.clicked.connect(lambda _c=False: open_menu())
        menu.aboutToHide.connect(lambda: k.setChecked(False))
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
        """Back (28x26 chevron). setEnabled(False) dims it when there is nowhere to go back to."""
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
            self.title.overlay = self.overlay
            self._left_add(self.title, px(gap) - px(TITLE_BAR["gap"]))
        else:
            self.title.set_text(text)
            self._layout()
        return self.title

    def add_tabs(self, tabbar: TitleTabBar | None = None) -> TitleTabBar:
        """The tabs, in the left zone after the ≡ (4 px). They take the room up to the right zone."""
        self.tabs = tabbar or TitleTabBar()
        self._left_add(self.tabs)
        return self.tabs

    def add_new_tab(self, callback, tip: str = "") -> BarButton:
        """The 26x26 '+' (13 px glyph, tekst3) right after the last tab, 4 px from it, as in canvas step 2."""
        k = BarButton("plus", tip or t("Nieuw tabblad", "New tab"), "tab")
        k.setObjectName("titlebar_new_tab")
        k.clicked.connect(lambda _c=False: callback())
        self.new_tab_button = k
        self._left_add(k)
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

    def set_search(self, widget: QLineEdit | str, width: int = 340, pill: bool = False) -> QLineEdit:
        """A search field in the centre: a hint text makes a TitleSearch, or pass your own field."""
        veld = TitleSearch(widget, width, pill) if isinstance(widget, str) else widget
        self.search = veld
        self.set_centre(veld)
        return veld

    def set_centre(self, widget: QWidget) -> QWidget:
        """Anything for the middle: a segment (Calculator, Task Manager) or the document name."""
        self.centre_layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        self._layout()
        return widget

    set_segment = set_centre

    def add_action(self, glyph: str, tip: str, callback=None, checkable: bool = False) -> BarButton:
        """A 32x26 icon button at the right, before the window buttons (search, print, view)."""
        k = BarButton(glyph, tip, "action")
        k.overlay = self.overlay
        k.setObjectName("titlebar_action")
        k.setCheckable(checkable)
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

    def set_action_gap(self, gap: int) -> None:
        """The room between the last action and the window buttons: 12 px (step 2), 8 in the Photos viewer, none in
        Task Manager (canvas steps 8 and 9)."""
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
        When even that is too narrow (a window with a fixed minimum below the bar's), a long title gets '…'."""
        right_w = self.right_zone.sizeHint().width()
        right_x = b - self.pad_right - right_w
        left_w = min(self.left_zone.sizeHint().width(), max(0, right_x - centre_w - self.pad_left))
        left_w = max(left_w, min(self.left_zone.minimumSizeHint().width(), right_x - self.pad_left))
        left_x = self.pad_left + left_w
        self.left_zone.setGeometry(self.pad_left, 0, max(0, left_w), h)
        self.right_zone.setGeometry(right_x, 0, max(0, right_w), h)
        self.centre_zone.setGeometry(left_x, 0, max(0, right_x - left_x), h)

    def _layout(self) -> None:
        self._sync_gap()   # an action that was hidden or shown since
        hints = (self.minimumSizeHint(), self.sizeHint())
        if hints != self._hints:
            # What the bar needs changed (a title, an action, large letters): the window's layout must know.
            self._hints = hints
            self.updateGeometry()
        b, h = self.width(), self.bar_height
        zijde = self._side()
        midden = self.centre_zone.sizeHint().width() if self.centre_layout.count() else 0
        if midden and self.tabs is None and not self.left_fill:
            room = (b - midden) // 2   # the room each side has when the centre is centred on the window
            fits = room >= max(self.pad_left + self.left_zone.minimumSizeHint().width(),
                               self.right_zone.sizeHint().width() + self.pad_right)
            if self.centre_mode == "between" or not fits:
                self._between(b, h, midden)
                return
        if midden and b - 2 * zijde < midden:
            # Too narrow: the centre keeps its width and stays centred, a long title gets '…' instead.
            zijde = max(self.right_zone.sizeHint().width() + self.pad_right, (b - midden) // 2)
        if self.tabs is not None and not self.centre_layout.count():
            # Tabs and nothing in the middle (text editor, terminal, PDF): the tabs get everything up to the right zone.
            links_b = b - zijde - self.pad_left
        elif self.left_fill:
            # Up to the centre zone, 8 px before it (Files' path); without a centre, up to the right zone.
            midden_x = (b - midden) // 2 if midden else b - zijde
            links_b = midden_x - px(8) - self.pad_left
        else:
            links_b = zijde - self.pad_left
        self.left_zone.setGeometry(self.pad_left, 0, max(0, links_b), h)
        self.right_zone.setGeometry(b - zijde, 0, max(0, zijde - self.pad_right), h)
        self.centre_zone.setGeometry(zijde, 0, max(0, b - 2 * zijde), h)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._layout()

    def sizeHint(self) -> QSize:  # noqa: N802
        if self.centre_mode == "between":
            return QSize(self.pad_left + self.left_zone.sizeHint().width() + self.centre_zone.sizeHint().width()
                         + self.right_zone.sizeHint().width() + self.pad_right, self.height())
        return QSize(2 * self._side() + self.centre_zone.sizeHint().width(), self.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """The left zone as narrow as it goes (a title can get '…', tabs scroll), the whole centre (a segment or the
        Snipping Tool's tools cannot shrink; a search field has its fixed width) and the whole right zone."""
        centre_w = self.centre_zone.minimumSizeHint().width() if self.centre_layout.count() else 0
        return QSize(self.pad_left + self.left_zone.minimumSizeHint().width() + centre_w
                     + self.right_zone.sizeHint().width() + self.pad_right, self.height())

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.LayoutRequest:
            self._layout()
        return super().event(e)

    # ---------------------------------------------------------------------------------------------- paint ---
    def bar_colour(self) -> QColor | None:
        if self.overlay:
            return None
        return _kleur(K.get(self.surface, self.surface))

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        kleur = self.bar_colour()
        if kleur is not None:
            p.fillRect(0, 0, self.width(), self.bar_height, kleur)
        if self.line:
            p.fillRect(0, self.bar_height, self.width(), 1, _kleur("rand"))
        p.end()

    def thema_veranderd(self) -> None:
        self.update()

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

    def mousePressEvent(self, e) -> None:  # noqa: N802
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
        if self._druk is not None and not self._bewogen and e.buttons() & Qt.MouseButton.LeftButton:
            if (e.position() - self._druk).manhattanLength() >= QApplication.startDragDistance():
                self._bewogen = True
                venster = self.window().windowHandle()
                if venster is not None:
                    venster.startSystemMove()
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        self._druk = None
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            e.accept()
            toggle_maximized(self.window())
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
