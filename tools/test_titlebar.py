#!/usr/bin/env python3
"""Test of the BugOS title bar (bugos_titlebar: TitleBar, WindowButtons, TitleSearch, TitleTabBar), design step 2.

Everything runs offscreen, without KWin or D-Bus: QWindow.startSystemMove and show_window_menu are replaced, and the
painted pixels of grabbed widgets are compared with the palette in bugos_ui.py. Each run is a child process (one
theme, scale and language each), so a theme, a scale factor or BUGOS_TITLEBAR never leaks into the next run:

  - light, dark and true black at 100 %, dark at 200 %, light at 150 % (a fractional scale), English and Dutch;
  - BUGOS_TITLEBAR=kwin: another title bar is active, so the window buttons are hidden;
  - Settings, the first app on the bar (design step 7), in light, dark and true black.

Checked:
  - sizes: 38 px (44 for tools) plus a 1 px rand hairline when line=True, 32x30 menu and back buttons at x=8, 44x30
    window buttons flush right at width-6 in the order minimize, maximize, close, all 6 px from the top;
  - the centre zone is truly centred on the window, also when one side is wider, and with side_width;
  - a long title with nothing in the middle stops 12 px before the right zone (cut off with '…'), and a too-wide centre
    keeps 12 px from both side zones, in windows from 900 down to 500 px;
  - at the window's own minimum width (seven bar patterns: ≡ + name + badge, title only, a long title, a centred or
    'between' segment, ...) every item on the left gets its minimum, a short app name stays whole and the 12 px gaps
    stay;
  - full screen: a double-click on the bar does not maximize (or calls on_fullscreen_double_click), no drag;
  - stage mode (Photos viewer): the dark tokens in every theme, a dark hairline;
  - the title: 12.5 px (painted with a scaled font: Qt rounds font pixel sizes), weight 500, and the painted text is
    as wide as the metrics say; dimmed (tekst3) when the window is not active;
  - glyphs: crisp straight strokes (one fully inked pixel row for the minimize line), the maximize glyph flips to
    restore with the window state;
  - hover, pressed and close states through the painted pixels (knop_hover, knop_druk, knop_hoofd with a white glyph);
  - drag: a press alone never moves the window, a move past the drag distance calls startSystemMove exactly once;
    double-click toggles maximize (not for a fixed-size window); right-click opens the window menu; the buttons
    minimize, maximize and close the window;
  - keyboard: the window buttons never take the focus; ≡ and Back are reachable with Tab; no focus ring at the start;
  - accessible names in English and Dutch;
  - live theme switching (light -> dark -> true black -> light) repaints the bar in the new colours;
  - full screen hides the bar; the overlay bar is see-through, hides after 2 s and comes back on pointer movement;
  - the title's baseline at 100 %, 150 % and 200 % (y=23 at 100 %, never lower and within 0.5 px above it);
  - the search field one step below the bar (knop in light, vlak in dark), 2 px accent border with focus, typed
    text as wide as 12.5 px text, the hint painted at the full 12.5 px (not narrowed like the typed text);
  - tabs: 26 px high, the first tile at x=40 and tiles 4 px apart, every name whole (no '…'), the open tab on knop,
    the unsaved dot in the accent colour, the '+' of add_new_tab 4 px after the last tab, empty space moves the
    window;
  - the search field at every width (1400 px down to as narrow as the bar goes; also in Settings, Store, Files, Music,
    Videos and Characters themselves, light and dark, English and Dutch, large letters, 200 %): never wider than its
    design width, never narrower than its minimum, never over the window buttons or anything else on the bar, 12 px
    before the actions, the hint whole or cut off with '…', no title cut down to a lone '…'; below its minimum it
    folds into a 36x30 magnifier that a click, typing or Ctrl+F opens over the bar and Escape or leaving it empty
    folds again; a field the app hides stays hidden;
  - Venster(titlebar=True) keeps the app_menu and k_menu aliases (menu=True puts the ≡ in the bar);
  - own_title_bar_active(): only with the BugOS decoration in kwinrc AND the app on /usr/share/bugos/own-title-bar
    (the user's kwinrc before the system one), so under Aurorae or Breeze no window gets two sets of buttons;
  - a live switch of the decoration in kwinrc (Breeze, Aurorae and back) hides and shows the buttons of open windows;
  - the list: every id has a .desktop file and its program uses the title bar.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_titlebar.py
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
PYTHON = SYSTEM / "usr" / "lib" / "bugos" / "python"
LIST = SYSTEM / "usr" / "share" / "bugos" / "own-title-bar"

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


# ======================================================================== the search field at every window width ===

FIT_WIDTHS = (1400, 1000, 800, 640, 520, 440, 400, 360, 320, 280, 240, 200)


def bar_items(bar) -> list[tuple[str, tuple[int, int, int, int]]]:
    """(name, (x, y, w, h) in bar coordinates) of every visible thing on the bar: its buttons, the search field,
    other widgets in the zones, and each title as far as its text is painted."""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QWidget

    import bugos_titlebar as tb
    items = []
    zones = (bar.left_zone, bar.centre_zone, bar.right_zone)
    for x in bar.findChildren(QWidget):
        if not x.isVisibleTo(bar) or x.parentWidget() not in (*zones, bar.window_buttons):
            continue
        if type(x) is QWidget or x is bar.window_buttons:
            continue   # the 12 px spacer, the buttons' container
        p = x.mapTo(bar, QPoint(0, 0))
        if isinstance(x, tb.TitleLabel):
            tekst = x.shown_text()
            if not tekst:
                continue
            breed = x.margin_left + math.ceil(tb.text_width(tekst, x.weight))
            items.append((f"title {tekst!r}", (p.x(), p.y(), min(x.width(), breed), x.height())))
        else:
            items.append((x.objectName() or type(x).__name__, (p.x(), p.y(), x.width(), x.height())))
    return items


def search_fit(check, tag: str, bar, gap_px: int, px) -> str:
    """Check a bar with a TitleSearch at the width it has now; return search_state()."""
    import bugos_titlebar as tb
    veld = bar.search
    state = bar.search_state()
    b = bar.width()
    items = bar_items(bar)
    botsen = [(n1, n2) for i, (n1, r1) in enumerate(items) for n2, r2 in items[i + 1:]
              if r1[0] < r2[0] + r2[2] and r2[0] < r1[0] + r1[2]]
    check(not botsen and all(r[0] >= 0 and r[0] + r[2] <= b for _n, r in items),
          f"{tag} {b} px ({state}): nothing on the bar overlaps or sticks out ({botsen or ''})")
    titels = [x for x in bar.findChildren(tb.TitleLabel) if x.isVisibleTo(bar)]
    alleen = [x.shown_text() for x in titels if x.shown_text() and (
        x.shown_text().removesuffix("…") == "" or (x.shown_text() != x.text()
                                                    and len(x.shown_text()) - 1 < x.meaningful_chars()))]
    check(not alleen, f"{tag} {b} px: no title is cut down to a lone '…' or a stub ({alleen})")
    rechts = [r for n, r in items if r[0] >= bar.right_zone.x()]
    eerste_rechts = min((r[0] for r in rechts), default=b - bar.pad_right)
    links = [r for n, r in items if r[0] + r[2] <= bar.left_zone.x() + bar.left_zone.width()
             and bar.left_zone.isVisibleTo(bar) and r[0] < bar.centre_zone.x()]
    if state in ("full", "open"):
        f = veld.mapTo(bar, veld.rect().topLeft())
        hint = veld.hint_shown()
        ruimte = veld.width() - veld.text_x() - veld.hint_right()
        check(veld.isVisibleTo(bar) and not bar.search_button.isVisibleTo(bar)
              and veld.width() <= px(veld.design_width) and (state == "open" or veld.width() >= px(veld.min_width)),
              f"{tag} {b} px ({state}): the field is {veld.width()} px, between its minimum {px(veld.min_width)} "
              f"and its design width {px(veld.design_width)}")
        check(f.x() + veld.width() <= eerste_rechts - gap_px,
              f"{tag} {b} px: the field stops {gap_px} px before the actions and window buttons "
              f"({f.x() + veld.width()} vs {eerste_rechts})")
        check(all(r[0] + r[2] <= f.x() - px(8) for r in links),
              f"{tag} {b} px: what is on the left ends at least 8 px before the field")
        check((hint == veld.placeholderText() or (hint.endswith("…") and len(hint) > 1))
              and tb.text_width(hint, 400) <= ruimte + 0.5,
              f"{tag} {b} px: the hint fits, whole or cut off with '…' ({hint!r})")
    elif state == "folded":
        k = bar.search_button
        kp = k.mapTo(bar, k.rect().topLeft())
        check(k.isVisibleTo(bar) and not veld.isVisibleTo(bar) and k.size().toTuple() == (min(px(36), max(36, px(27))), px(30))
              and k.glyph == "search" and k.kind == "action",
              f"{tag} {b} px: folded into a {k.width()}x{k.height()} magnifier like the bar's actions")
        voor = eerste_rechts - (px(4) if rechts else 0)
        check(kp.x() + k.width() <= voor and all(r[0] + r[2] <= kp.x() - px(8) for r in links),
              f"{tag} {b} px: the magnifier sits before the actions ({kp.x() + k.width()} vs {eerste_rechts}), "
              f"clear of the left side")
    return state


def title_steady(check, tag: str, shown: list[tuple[int, str, str]], keep_px: float) -> None:
    """The title as the window narrows (shown: (width, whole title, painted text) from wide to narrow): once hidden
    it stays hidden, and a title no wider than keep_px never comes back longer (the reviewer saw 'Settings' vanish
    at 360 px and come back next to the magnifier at 320)."""
    import bugos_titlebar as tb
    weg = False
    vorige = None
    slecht = []
    for breed, heel, tekst in shown:
        if weg and tekst:
            slecht.append((breed, tekst))
        weg = weg or (heel != "" and tekst == "")
        if (vorige is not None and tb.text_width(heel) <= keep_px
                and len(tekst.removesuffix("…")) > len(vorige.removesuffix("…"))):
            slecht.append((breed, f"{vorige!r} -> {tekst!r}"))
        vorige = tekst
    check(not slecht, f"{tag} the title never vanishes and comes back, nor grows back, as the window narrows "
                      f"{slecht[:3] or ''} ({[t for _b, _h, t in shown]})")


# =============================================================================== child: one theme, scale, language ===

def child(theme: str, scale: str, lang: str) -> int:
    sys.path.insert(0, str(PYTHON))
    sys.dont_write_bytecode = True
    from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
    from PySide6.QtGui import (
        QAccessible, QColor, QContextMenuEvent, QCursor, QFontMetricsF, QImage, QKeySequence, QMouseEvent, QShortcut, QWindow,
    )
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication, QLabel, QLineEdit, QMenu, QStyle, QStyleOptionTab, QTabBar, QVBoxLayout, QWidget,
    )

    import bugos_titlebar as tb
    import bugos_ui
    from bugos_ui import K, TITLE_BAR, TitleBar

    app = bugos_ui.maak_app("bugos-settings", "bugos-settings", ["bugos-settings"])
    tag = f"[{theme} {scale}x {lang}]"
    kwin = os.environ.get("BUGOS_TITLEBAR") == "kwin"

    # ------------------------------------------------------------------------------------------ helpers ---
    def wait(ms: int = 30) -> None:
        QTest.qWait(ms)

    def image(w: QWidget):
        pm = w.grab()
        return pm.toImage(), pm.devicePixelRatio()

    def pixel(img, dpr, x: float, y: float) -> QColor:
        return img.pixelColor(int(x * dpr), int(y * dpr))

    def near(c: QColor, d: QColor | str, tol: int = 6) -> bool:
        d = QColor(K.get(d, d)) if isinstance(d, str) else d
        return abs(c.red() - d.red()) <= tol and abs(c.green() - d.green()) <= tol and abs(c.blue() - d.blue()) <= tol

    def hexs(c: QColor) -> str:
        return c.name().upper()

    def called(w: QWidget) -> str:
        """What a screen reader calls this widget: "Button", "CheckBox"."""
        return QAccessible.queryAccessibleInterface(w).role().name

    def ink_rows(img, dpr, x0, y0, w, h, bg: QColor, tol: int = 40) -> dict[int, int]:
        """{device row: number of inked pixels} in a logical rect."""
        rows = {}
        for y in range(int(y0 * dpr), int((y0 + h) * dpr)):
            n = 0
            for x in range(int(x0 * dpr), int((x0 + w) * dpr)):
                c = img.pixelColor(x, y)
                if abs(c.red() - bg.red()) + abs(c.green() - bg.green()) + abs(c.blue() - bg.blue()) > tol:
                    n += 1
            if n:
                rows[y] = n
        return rows

    def make_window(**kw) -> tuple[QWidget, TitleBar, QLineEdit]:
        w = QWidget()
        w.setObjectName("venster")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar = TitleBar(**kw)
        lay.addWidget(bar)
        inhoud = QLineEdit()
        inhoud.setObjectName("content")
        lay.addWidget(inhoud)
        lay.addStretch(1)
        w.resize(1000, 300)
        return w, bar, inhoud

    def show(w: QWidget) -> None:
        w.show()
        w.activateWindow()
        wait(60)

    def mouse(widget: QWidget, kind, pos: QPointF, button=Qt.MouseButton.LeftButton,
              buttons=Qt.MouseButton.LeftButton) -> None:
        e = QMouseEvent(kind, pos, widget.mapToGlobal(pos.toPoint()).toPointF(), button, buttons,
                        Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(widget, e)

    def at(fn, top: QWidget, button, mod, pos: QPoint) -> None:
        """QTest sends a mouse event to the widget it is given, not to the child under the pointer: find that first."""
        target = top.childAt(pos) or top
        fn(target, button, mod, target.mapFrom(top, pos))

    # Replace what needs KWin.
    moves = []
    QWindow.startSystemMove = lambda self: moves.append(self) or True
    menus = []
    tb.show_window_menu = lambda bar=None: menus.append(bar)

    # ------------------------------------------------------------------------------------ the main window ---
    w, bar, content = make_window()
    menu = QMenu(w)
    menu.addAction("Item")
    k_menu = bar.add_menu(menu)
    bar.set_title("notities.txt")
    search = bar.set_search("Zoek een instelling", 340)
    k_action = bar.add_action("plus", "New", checkable=True)
    show(w)
    W = w.width()
    H = TITLE_BAR["height"]

    check(bar.height() == H + 1 and bar.bar_height == H, f"{tag} bar is 38 px plus a 1 px hairline ({bar.height()})")
    check(bar.mapTo(w, QPoint(0, 0)) == QPoint(0, 0) and bar.width() == W, f"{tag} bar starts at 0,0, full width")
    mpos = k_menu.mapTo(w, QPoint(0, 0))
    check((mpos.x(), mpos.y(), k_menu.width(), k_menu.height()) == (8, 4, 32, 30),
          f"{tag} ≡ is 32x30 at x=8, y=4 ({mpos.x()},{mpos.y()} {k_menu.width()}x{k_menu.height()})")
    knoppen = bar.window_buttons.buttons()
    if kwin:
        check(bar.window_buttons.isHidden() and not bar.window_buttons.isVisible(),
              f"{tag} BUGOS_TITLEBAR=kwin: another title bar has the window buttons, ours are hidden")
        check(not tb.own_title_bar_active(), f"{tag} own_title_bar_active() is False with BUGOS_TITLEBAR=kwin")
    else:
        rects = [(k.mapTo(w, QPoint(0, 0)).x(), k.mapTo(w, QPoint(0, 0)).y(), k.width(), k.height()) for k in knoppen]
        check([k.property("window_button") for k in knoppen] == ["min", "max", "close"]
              and rects[0][0] < rects[1][0] < rects[2][0],
              f"{tag} window buttons in Windows order: minimize, maximize, close")
        check(all(r[2:] == (44, 30) and r[1] == 4 for r in rects) and rects[2][0] + 44 == W - 6
              and rects[1][0] + 44 == rects[2][0] and rects[0][0] + 44 == rects[1][0],
              f"{tag} window buttons 44x30, 4 px from the top, side by side, flush right at width-6 ({rects})")
        apos = k_action.mapTo(w, QPoint(0, 0)).x()
        # A bar without the 4 px gap rhythm (step 2's 'actions, 12 px, min'): 12 px. With it (window_button_gap=4,
        # below): the bar's 4 px gap, the 12 px spacer, 4 px again (steps 3 and 3b: 1134 -> 1154).
        check(rects[0][0] - (apos + 36) == TITLE_BAR["gap_before_window_buttons"],
              f"{tag} 12 px between the action buttons and the window buttons ({rects[0][0] - apos - 36})")
    spos = search.mapTo(w, QPoint(0, 0))
    check(abs(spos.x() + search.width() / 2 - W / 2) <= 0.5 and search.size().toTuple() == (340, 28) and spos.y() == 5,
          f"{tag} search 340x28 truly centred on the window (centre {spos.x() + search.width() / 2}, window {W / 2})")
    veld = "vlak" if bugos_ui.DONKER else "knop"
    img, dpr = image(search)
    check(near(pixel(img, dpr, 300, 13), veld, 2) and near(pixel(img, dpr, 300, 0), "rand", 3),
          f"{tag} the search field is {veld} ({hexs(pixel(img, dpr, 300, 13))}), one step below the bar, with a rand "
          f"border ({hexs(pixel(img, dpr, 300, 0))})")
    getypt = QFontMetricsF(search.font()).horizontalAdvance("Bluetooth")
    check(abs(getypt - tb.text_width("Bluetooth", 400)) <= 0.5 and search.font().weight() == 400,
          f"{tag} typed text is as wide as 12.5 px text, like the hint ({getypt:.2f} vs "
          f"{tb.text_width('Bluetooth', 400):.2f})")
    # The hint is painted with the bar's own font, not narrowed by the field's stretch (the typed text's 12.5/13).
    img, dpr = image(search)
    veldkleur = pixel(img, dpr, search.width() - 4, search.height() / 2)
    hint_x = search.text_x()
    kolommen = [x for x in range(int(hint_x * dpr), int((search.width() - 8) * dpr))
                if any(abs(img.pixelColor(x, y).lightness() - veldkleur.lightness()) > 30
                       for y in range(int(4 * dpr), int(22 * dpr)))]
    hint_breed = (kolommen[-1] - kolommen[0] + 1) / dpr if kolommen else 0.0
    # (Inked width: the tight bounds of the glyphs. Narrowed to the field's stretch it would be 4 px less.)
    hint_echt = QFontMetricsF(tb.bar_font(400)).tightBoundingRect("Zoek een instelling").width() / tb.TEXT_SCALE
    check(kolommen and abs(hint_breed - hint_echt) <= 1.0,
          f"{tag} the hint is painted at the full 12.5 px width ({hint_breed:.1f} px, the metrics say "
          f"{hint_echt:.1f})")

    # Title: size, weight, painted width.
    title = bar.title
    f = tb.bar_font()
    check(abs(tb.text_px() - 12.5) < 1e-9 and f.pixelSize() == round(12.5 * tb.TEXT_SCALE) and f.weight() == 500,
          f"{tag} title 12.5 px (painted from {f.pixelSize()} px / {tb.TEXT_SCALE}), weight {f.weight()}")
    img, dpr = image(bar)
    bgc = bar.bar_colour()
    tpos = title.mapTo(bar, QPoint(0, 0))
    cols = [x for x in range(int(tpos.x() * dpr), int((tpos.x() + title.width()) * dpr))
            if any(abs(img.pixelColor(x, y).lightness() - bgc.lightness()) > 40
                   for y in range(int(8 * dpr), int(30 * dpr)))]
    breed = (cols[-1] - cols[0] + 1) / dpr if cols else 0
    check(cols and abs(breed - tb.text_width("notities.txt")) <= 1.6,
          f"{tag} painted title is {breed:.1f} px wide, the 12.5 px metrics say {tb.text_width('notities.txt'):.1f}")
    check(tpos.x() == 8 + 32 + 8, f"{tag} title starts 8 px after the ≡ ({tpos.x()})")

    # The title's vertical place at 100, 150 and 200 %, whatever QT_SCALE_FACTOR this run has: a title 'I' rendered
    # into images of each device pixel ratio. Its rows that are at least half inked give the cap top and the baseline.
    proef = tb.TitleLabel("I")
    proef.resize(40, H)

    def title_ink(ratio: float) -> tuple[float, float]:
        beeld = QImage(math.ceil(40 * ratio), math.ceil(H * ratio), QImage.Format.Format_ARGB32)
        beeld.setDevicePixelRatio(ratio)
        beeld.fill(bgc)
        proef.render(beeld)
        kleur = proef.colour()
        half = (abs(kleur.red() - bgc.red()) + abs(kleur.green() - bgc.green()) + abs(kleur.blue() - bgc.blue())) // 2
        rijen = sorted(ink_rows(beeld, ratio, 0, 0, 40, H, bgc, half))
        return (rijen[0] / ratio, (rijen[-1] + 1) / ratio) if rijen else (0.0, 0.0)

    inkt = {r: title_ink(r) for r in (1.0, 1.5, 2.0)}
    check(inkt[1.0][1] == 23, f"{tag} at 100 % the title's baseline is at y=23, as Chromium draws the canvas "
                              f"({inkt[1.0][1]})")
    for r in (1.5, 2.0):
        boven, onder = inkt[r][0] - inkt[1.0][0], inkt[r][1] - inkt[1.0][1]
        # The baseline lies on a device pixel; the cap top is measured to the nearest half-inked device row.
        check(-0.5 - 1e-6 <= onder <= 1e-6 and abs(boven) <= 0.5 + 0.5 / r + 1e-6,
              f"{tag} at {r:g}x the title is never lower than at 100 % and within 0.5 px of it, like the canvas at "
              f"that scale (cap top {boven:+.2f}, baseline {onder:+.2f})")
    donkerste = min((img.pixelColor(x, y) for x in cols for y in range(int(8 * dpr), int(30 * dpr))),
                    key=lambda c: abs(c.lightness() - bgc.lightness()) * -1) if cols else QColor()
    check(near(donkerste, "tekst", 12), f"{tag} active title in tekst ({hexs(donkerste)} vs {K['tekst']})")

    # Hairline and background.
    check(near(pixel(img, dpr, W / 2, H), "rand", 2) and near(pixel(img, dpr, 300, H - 1), bgc, 2)
          and near(pixel(img, dpr, 300, 2), "achter", 2),
          f"{tag} bar in achter ({hexs(pixel(img, dpr, 300, 2))}) with a rand hairline at y=38 "
          f"({hexs(pixel(img, dpr, W / 2, H))})")
    w2, bar2, _c2 = make_window(line=False)
    show(w2)
    check(bar2.height() == H, f"{tag} line=False: no hairline, 38 px ({bar2.height()})")
    w3, bar3, _c3 = make_window(tool=True)
    show(w3)
    check(bar3.height() == TITLE_BAR["tool_height"] + 1, f"{tag} tool=True: 44 px ({bar3.height() - 1})")
    for x in (w2, w3):
        x.close()
    w.activateWindow()
    wait(40)

    # Truly centred, also with a wide left side or a fixed side width.
    w4, bar4, _c4 = make_window(side_width=232)
    bar4.add_back(lambda: None)
    bar4.set_title("Instellingen")
    s4 = bar4.set_search("Zoek", 340)
    show(w4)
    l4 = bar4.left_zone.geometry()
    p4 = s4.mapTo(w4, QPoint(0, 0))
    check(l4.x() == 8 and l4.width() == 232 and abs(p4.x() + 170 - w4.width() / 2) <= 0.5,
          f"{tag} side_width=232: left zone 8..240, the search still centred ({p4.x() + 170} vs {w4.width() / 2})")
    bar4.set_title("A very long title that is much wider than the right side")
    wait(20)
    p4 = s4.mapTo(w4, QPoint(0, 0))
    check(abs(p4.x() + 170 - w4.width() / 2) <= 0.5 and bar4.right_zone.geometry().right() == w4.width() - 6 - 1,
          f"{tag} a wide left side widens the right side too: the search stays centred ({p4.x() + 170})")
    w4.close()

    # Glyphs: crisp straight strokes.
    w.activateWindow()   # the side windows above took the focus
    wait(60)
    if not kwin:
        mn, mx, cl = knoppen
        img, dpr = image(mn)
        rows = ink_rows(img, dpr, 0, 0, 44, 30, bgc)
        inkt = mn.colours()[1]
        vol = [y for y, n in rows.items() if all(near(img.pixelColor(x, y), inkt, 10)
                                                    for x in range(int(19 * dpr), int(25 * dpr)))]
        check(w.isActiveWindow() and near(inkt, "tekst2", 0), f"{tag} active window: glyphs in tekst2")
        check(rows and max(rows) - min(rows) + 1 <= round(1.6 * dpr) + 1 and len(vol) >= int(1.6 * dpr),
              f"{tag} minimize line is crisp: {len(rows)} inked device rows, {len(vol)} fully inked")
        img, dpr = image(mx)
        rows = ink_rows(img, dpr, 0, 0, 44, 30, bgc)
        hoog = (max(rows) - min(rows) + 1) / dpr if rows else 0
        check(8 <= hoog <= 9.5, f"{tag} maximize glyph: a 7 px square with a 1.6 px line ({hoog:.1f} px high)")
        check(mx.glyph == "maximize" and mx.accessibleName() in ("Maximize", "Maximaliseren"),
              f"{tag} maximize shows the maximize glyph ({mx.glyph})")

        # Hover, pressed, close.
        def tile(k) -> QColor:
            i, d = image(k)
            return pixel(i, d, 3, 13)

        rust = tile(mn)
        QApplication.sendEvent(mn, QEvent(QEvent.Type.Enter))
        QApplication.sendEvent(cl, QEvent(QEvent.Type.Enter))
        img, dpr = image(cl)
        wit = [img.pixelColor(x, y) for x in range(int(20 * dpr), int(24 * dpr))
               for y in range(int(13 * dpr), int(17 * dpr))]
        check(near(rust, bgc, 2) and near(tile(mn), "knop_hover") and near(tile(cl), "knop_hoofd")
              and any(near(c, QColor("#FFFFFF"), 8) for c in wit),
              f"{tag} hover: minimize on knop_hover ({hexs(tile(mn))}), close on knop_hoofd ({hexs(tile(cl))}) with a "
              f"white cross, nothing at rest ({hexs(rust)})")
        img, dpr = image(mn)
        donker = min((img.pixelColor(x, y) for x in range(int(12 * dpr), int(20 * dpr))
                      for y in range(int(11 * dpr), int(15 * dpr))),
                     key=lambda c: abs(c.lightness() - QColor(K["knop_hover"]).lightness()) * -1)
        check(near(donker, "tekst", 14), f"{tag} hover: the glyph turns tekst ({hexs(donker)})")
        mn.setDown(True)
        cl.setDown(True)
        check(near(tile(mn), "knop_druk") and near(tile(cl), "knop_hoofd_druk"),
              f"{tag} pressed: knop_druk ({hexs(tile(mn))}) and knop_hoofd_druk ({hexs(tile(cl))})")
        mn.setDown(False)
        cl.setDown(False)
        QApplication.sendEvent(mn, QEvent(QEvent.Type.Leave))
        QApplication.sendEvent(cl, QEvent(QEvent.Type.Leave))
        check(near(tile(cl), bgc, 2), f"{tag} leave: close back to the bar colour")

    # Drag, double-click, right-click.
    leeg = QPointF(W / 2 + 260, 19)   # empty space between the search field and the right zone
    check(bar.childAt(leeg.toPoint()) in (None, bar.centre_zone, bar.right_zone, bar.left_zone),
          f"{tag} the test point is empty bar")
    check(bar.childAt(QPoint(tpos.x() + 5, 19)) is not title, f"{tag} the title lets the mouse through to the bar")
    moves.clear()
    at(QTest.mousePress, w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, leeg.toPoint())
    check(not moves, f"{tag} a press alone does not move the window")
    mouse(bar, QEvent.Type.MouseMove, leeg + QPointF(1, 0))
    check(not moves, f"{tag} a move within the drag distance does not move the window")
    mouse(bar, QEvent.Type.MouseMove, leeg + QPointF(QApplication.startDragDistance() + 2, 0))
    mouse(bar, QEvent.Type.MouseMove, leeg + QPointF(QApplication.startDragDistance() + 9, 3))
    check(len(moves) == 1, f"{tag} a move past the drag distance calls startSystemMove once ({len(moves)})")
    at(QTest.mouseRelease, w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, leeg.toPoint())
    moves.clear()
    at(QTest.mousePress, w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(tpos.x() + 5, 19))
    mouse(bar, QEvent.Type.MouseMove, QPointF(tpos.x() + 30, 19))
    check(len(moves) == 1, f"{tag} dragging the title moves the window too")
    at(QTest.mouseRelease, w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(tpos.x() + 30, 19))

    at(QTest.mouseDClick, w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, leeg.toPoint())
    wait(60)
    if not kwin:
        check(w.isMaximized() and bar.window_buttons.max.glyph == "restore"
              and bar.window_buttons.max.accessibleName() in ("Restore", "Vorige grootte"),
              f"{tag} double-click maximizes; the glyph turns into restore ({bar.window_buttons.max.glyph})")
    else:
        check(w.isMaximized(), f"{tag} double-click maximizes")
    leeg = QPointF(search.mapTo(w, QPoint(0, 0)).x() + 340 + 20, 19)   # the window changed size
    at(QTest.mouseDClick, w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, leeg.toPoint())
    wait(60)
    check(not w.isMaximized() and bar.window_buttons.max.glyph == "maximize", f"{tag} a second double-click restores")
    menus.clear()

    def context(top: QWidget, pos: QPoint) -> QWidget:
        target = top.childAt(pos) or top
        QApplication.sendEvent(target, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, target.mapFrom(top, pos),
                                                         top.mapToGlobal(pos)))
        return target

    leeg = QPointF(search.mapTo(w, QPoint(0, 0)).x() + 340 + 20, 19)   # and back again
    doel = context(w, leeg.toPoint())
    check(len(menus) == 1 and menus[0] is bar,
          f"{tag} right-click on empty bar opens the window menu ({len(menus)}, at {type(doel).__name__})")
    if not kwin:
        context(w, bar.window_buttons.min.mapTo(w, QPoint(16, 13)))
        check(len(menus) == 2, f"{tag} right-click on a window button opens the window menu too, like Windows")
    check(search.contextMenuPolicy() == Qt.ContextMenuPolicy.DefaultContextMenu,
          f"{tag} the search field keeps its own right-click menu (cut, copy, paste)")
    wait(30)
    w.activateWindow()
    wait(30)

    fixed, fbar, _fc = make_window()
    fixed.setFixedSize(500, 300)
    show(fixed)
    at(QTest.mouseDClick, fixed, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(420, 19))
    wait(40)
    check(not fixed.isMaximized(), f"{tag} a fixed-size window does not maximize on double-click")
    fixed.close()
    w.activateWindow()
    wait(30)

    # ≡ menu: 4 px under the bar, pressed while open.
    plekken = []
    oud_popup = QMenu.popup
    QMenu.popup = lambda self, pos, *_a: plekken.append(pos)
    QApplication.sendEvent(k_menu, QEvent(QEvent.Type.Leave))
    tiles = [k_menu.colours()[0]]
    k_menu.click()
    tiles.append(k_menu.colours()[0])
    check(plekken and plekken[0] == w.mapToGlobal(QPoint(8, H + 4)) and tiles == [None, QColor(K["knop_hover"])],
          f"{tag} ≡ opens its menu 4 px under the bar at x=8, and looks pressed while open "
          f"({plekken[0] - w.mapToGlobal(QPoint(0, 0)) if plekken else None})")
    said = called(k_menu)
    menu.aboutToHide.emit()
    check(k_menu.colours()[0] is None, f"{tag} ≡ looks normal again when the menu closes")
    check(said == called(k_menu) == "Button", f"{tag} a screen reader calls ≡ a button, not a check box ({said}, {called(k_menu)})")
    QMenu.popup = oud_popup

    # Keyboard.
    check(all(k.focusPolicy() == Qt.FocusPolicy.NoFocus for k in bar.window_buttons.findChildren(QWidget)
              if isinstance(k, tb.BarButton)), f"{tag} the window buttons never take the focus")
    ringen = [x.objectName() for x in w.findChildren(QWidget) if x.property("ring") is True]
    check(not ringen, f"{tag} no focus ring at the start ({ringen})")
    content.setFocus()
    gezien = []
    for _ in range(8):
        QTest.keyClick(QApplication.focusWidget() or w, Qt.Key.Key_Tab)
        gezien.append(QApplication.focusWidget())
    check(k_menu in gezien and not any(isinstance(x, tb.BarButton) and x.kind in ("window", "close") for x in gezien),
          f"{tag} Tab reaches ≡ and the search, never a window button")
    check(k_menu.property("ring") is True or k_menu not in gezien[-1:], f"{tag} ≡ shows its ring after Tab")
    search.setFocus()
    wait(20)
    img, dpr = image(search)
    rand = [pixel(img, dpr, 300, y / dpr) for y in range(0, round(2 * dpr))]
    binnen = pixel(img, dpr, 300, 2 + 1 / dpr)
    check(search.hasFocus() and all(near(c, "accent", 12) for c in rand) and not near(binnen, "accent", 40),
          f"{tag} with focus the search field has a 2 px accent border, like every BugOS field "
          f"({[hexs(c) for c in rand]}, inside {hexs(binnen)})")
    content.setFocus()

    # Accessible names.
    if lang == "nl":
        names = ["Minimaliseren", "Maximaliseren", "Sluiten"]
    else:
        names = ["Minimize", "Maximize", "Close"]
    echt = [k.accessibleName() for k in (bar.window_buttons.min, bar.window_buttons.max, bar.window_buttons.close_)]
    check(echt == names and k_menu.accessibleName() == "Menu" and title.accessibleName() == "notities.txt",
          f"{tag} accessible names in {lang}: {echt}, menu {k_menu.accessibleName()!r}, "
          f"title {title.accessibleName()!r}")

    # Inactive window dims.
    ander = QWidget()
    ander.resize(200, 100)
    ander.show()
    ander.activateWindow()
    wait(60)
    if not w.isActiveWindow():
        img, dpr = image(bar)
        donkerste = min((img.pixelColor(x, y) for x in cols for y in range(int(8 * dpr), int(30 * dpr))),
                        key=lambda c: abs(c.lightness() - bgc.lightness()) * -1)
        check(near(donkerste, "tekst3", 12), f"{tag} inactive window: title in tekst3 ({hexs(donkerste)})")
        if not kwin:
            check(bar.window_buttons.min.colours()[1] == QColor(K["tekst3"]),
                  f"{tag} inactive window: glyphs in tekst3")
    else:
        check(False, f"{tag} another window takes the activation")
    ander.close()
    w.activateWindow()
    wait(60)
    check(bar.title.active, f"{tag} active again: title back in tekst")

    # Live theme switching.
    if theme == "licht":
        for donker, zwart, achter in ((True, False, bugos_ui.KLEUREN["donker"]["achter"]),
                                      (True, True, bugos_ui.ZWART["achter"]),
                                      (False, False, bugos_ui.KLEUREN["licht"]["achter"])):
            bugos_ui.zet_thema(donker, app, zwart=zwart)
            wait(20)
            img, dpr = image(bar)
            check(near(pixel(img, dpr, 300, 2), QColor(achter), 2) and near(pixel(img, dpr, 300, H), "rand", 2),
                  f"{tag} live switch to {'black' if zwart else 'dark' if donker else 'light'}: bar {achter}, "
                  f"hairline {K['rand']} ({hexs(pixel(img, dpr, 300, 2))})")
            if not kwin:
                QApplication.sendEvent(bar.window_buttons.close_, QEvent(QEvent.Type.Enter))
                i2, d2 = image(bar.window_buttons.close_)
                check(near(pixel(i2, d2, 3, 13), "knop_hoofd"),
                      f"{tag} ... close hover in {K['knop_hoofd']} ({hexs(pixel(i2, d2, 3, 13))})")
                QApplication.sendEvent(bar.window_buttons.close_, QEvent(QEvent.Type.Leave))

    # A click next to a button is for the button: above and below it, and in the corner of the window (the easiest place to
    # hit when it is maximized). Real clicks, on what is under the pointer.
    if not kwin:
        done = []
        for name, k in (("min", mn), ("max", mx), ("close", cl)):
            k.blockSignals(True)
        for k, name in ((k_menu, "menu"), (k_action, "new")):
            k.blockSignals(True)
        real_click = tb.BarButton.click
        tb.BarButton.click = lambda self: done.append(self)
        try:
            for spot, want in ((QPoint(W - 1, 0), cl), (QPoint(W - 3, 20), cl), (QPoint(W - 20, 1), cl),
                               (QPoint(W - 20, H - 1), cl), (QPoint(W - 6 - 44 - 20, 0), mx), (QPoint(1, 0), k_menu),   # (0, 0 is "the middle" for QTest)
                              
                               (QPoint(20, 1), k_menu)):
                done.clear()
                target = w.childAt(spot) or w
                at(QTest.mouseClick, w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
                check(done == [want], f"{tag} a click at {spot.toTuple()} is for {want.accessibleName()} "
                                      f"({type(target).__name__}: {[d.accessibleName() for d in done]})")
            done.clear()
            QTest.mousePress(bar, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(W - 1, 0))
            check(cl.isDown(), f"{tag} pressed in the corner: close looks pressed")
            QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(300, 20))
            check(not done and not cl.isDown(), f"{tag} let go somewhere else: nothing happens")
            done.clear()
            at(QTest.mouseClick, w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(200, 1))
            check(not done, f"{tag} a click on the bar itself is for no button")
        finally:
            tb.BarButton.click = real_click
            for k in (mn, mx, cl, k_menu, k_action):
                k.blockSignals(False)

    # Full screen hides the bar.
    w.showFullScreen()
    wait(60)
    check(bar.isHidden(), f"{tag} full screen hides the bar")
    w.showNormal()
    wait(60)
    check(bar.isVisible(), f"{tag} leaving full screen shows it again")

    # Tabs, as in canvas step 2: ≡ 8..40, 4 px, the first tile at 44, tiles 4 px apart, the '+' 4 px after the last.
    wt, bt, _ct = make_window(line=True)
    bt.add_menu(QMenu(wt))
    tabs = bt.add_tabs()
    tabs.addTab("notities.txt")
    tabs.addTab("boodschappen.txt")
    tabs.set_unsaved(0, True)
    nieuw = []
    plus = bt.add_new_tab(lambda: nieuw.append(1))
    show(wt)
    tpos = tabs.mapTo(wt, QPoint(0, 0))
    check(tabs.height() == 28 and tpos.y() == 5 and tabs.tabRect(0).height() == 28,
          f"{tag} tabs are 28 px high, 5 px from the top ({tabs.height()} at y={tpos.y()})")
    t0, t1 = tabs.tile_rect(0), tabs.tile_rect(1)
    check(tpos.x() + t0.x() == 44 and t1.x() - (t0.x() + t0.width()) == 4,
          f"{tag} the first tab's tile starts at x=44, 4 px after the ≡; the next tile 4 px further "
          f"({tpos.x() + t0.x()}, {t1.x() - (t0.x() + t0.width())})")
    ppos = plus.mapTo(wt, QPoint(0, 0))
    check(plus.size().toTuple() == (28, 28) and ppos.y() == 5 and ppos.x() == tpos.x() + t1.x() + t1.width() + 4
          and plus.colours()[1] == QColor(K["tekst3"]) and plus.accessibleName() in ("New tab", "Nieuw tabblad"),
          f"{tag} add_new_tab: a 28x28 '+' in tekst3, 4 px after the last tab ({ppos.x()} vs "
          f"{tpos.x() + t1.x() + t1.width() + 4})")
    plus.click()
    check(nieuw == [1], f"{tag} the '+' calls back")
    img, dpr = image(tabs)
    check(near(pixel(img, dpr, t0.x() + 4, 13), "knop") and
          near(pixel(img, dpr, t0.x() + 10 + 3, 13), "accent" if not bugos_ui.DONKER else "accent_gekozen", 30),
          f"{tag} the open tab is on knop ({hexs(pixel(img, dpr, t0.x() + 4, 13))}) with the unsaved dot "
          f"({hexs(pixel(img, dpr, t0.x() + 13, 13))})")
    check(near(pixel(img, dpr, t1.x() + 4, 13), bt.bar_colour(), 2), f"{tag} the other tab has no tile")

    def label_ink(i: int) -> float:
        """The painted width of tab i's name (from its first to its last inked column)."""
        bild, d = image(tabs)
        r = tabs.label_rect(i)
        kolommen = [x for x in range(int(r.x() * d), int((r.x() + r.width() + 6) * d))
                    if any(abs(bild.pixelColor(x, y).lightness() - bt.bar_colour().lightness()) > 40
                           and not near(bild.pixelColor(x, y), "knop", 8) for y in range(int(8 * d), int(20 * d)))]
        return (kolommen[-1] - kolommen[0] + 1) / d if kolommen else 0.0

    for i in (0, 1):
        breed = label_ink(i)
        echt = tb.text_width(tabs.tabText(i), tabs.tab_weight(i))
        check(abs(breed - echt) <= 1.6, f"{tag} tab {tabs.tabText(i)!r} shows its whole name, no '…' "
                                       f"(painted {breed:.1f} px, the text is {echt:.1f})")
    tabs.set_unsaved(1, True)
    wait(20)
    breed = label_ink(1)
    check(abs(breed - tb.text_width("boodschappen.txt", 400)) <= 1.6 and tabs.is_unsaved(1),
          f"{tag} a dot added later makes the tab wider, the name still whole ({breed:.1f} px)")
    moves.clear()
    leeg_tabs = QPoint(int(tabs.tabRect(1).right()) + 40, 13)
    QTest.mousePress(tabs, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, leeg_tabs)
    mouse(bt, QEvent.Type.MouseMove, QPointF(tabs.mapTo(bt, leeg_tabs)) + QPointF(30, 0))
    check(len(moves) == 1 and tabs.currentIndex() == 0, f"{tag} empty space next to the tabs moves the window")
    QTest.mouseRelease(tabs, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, leeg_tabs)
    t1 = tabs.tile_rect(1)
    QTest.mouseClick(tabs, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(t1.x()) - 2, 13))
    check(tabs.currentIndex() == 0, f"{tag} a click between two tiles opens no tab (it is bar)")
    QTest.mouseClick(tabs, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, t1.center().toPoint())
    check(tabs.currentIndex() == 1, f"{tag} a click on a tab still opens it")
    wait(20)
    breed = label_ink(1)
    check(abs(breed - tb.text_width("boodschappen.txt", 500)) <= 1.6,
          f"{tag} the newly opened tab grows to its medium name, still whole ({breed:.1f} px)")
    wt.close()

    # Overlay (Videos).
    wo = QWidget()
    wo.resize(800, 400)
    lay = QVBoxLayout(wo)
    lay.setContentsMargins(0, 0, 0, 0)
    stage = QLabel()
    stage.setStyleSheet("background: #102030;")
    lay.addWidget(stage)
    ob = TitleBar(stage, overlay=True)
    ob.add_back(lambda: None)
    ob.set_title("Vakantie 2026")
    show(wo)
    ob._overlay_plaats()
    ob.show()
    wait(30)
    img, dpr = image(wo)
    check(ob.geometry().topLeft() == QPoint(0, 0) and ob.width() == stage.width() and ob.height() == H
          and near(pixel(img, dpr, 400, 3), QColor("#102030"), 3) and ob.title.colour() == QColor(K["accent_tekst"]),
          f"{tag} overlay: see-through over the video ({hexs(pixel(img, dpr, 400, 3))}), light title, no line")
    QCursor.setPos(wo.mapToGlobal(QPoint(400, 300)))   # the pointer on the video, not on the bar
    ob._verberg.setInterval(50)
    ob._verberg.start()
    wait(150)
    check(ob.isHidden(), f"{tag} overlay hides after its timeout without pointer movement")
    mouse(stage, QEvent.Type.MouseMove, QPointF(100, 100), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton)
    check(ob.isVisible(), f"{tag} overlay comes back when the pointer moves")
    ob.set_overlay(False)
    wo.close()

    # The pieces the editor, terminal and PDF reader use: a note, step buttons, tab glyphs and the x rules.
    wn, bn, _ = make_window()
    bn.add_menu(QMenu(wn))
    note = bn.add_note("3 differences")
    step = bn.add_action('<path d="M12 18.5V5.5M7.5 10L12 5.5 16.5 10"/>', "Previous difference", kind="step")
    show(wn)
    wait(30)
    check(note.objectName() == "titlebar_note" and note.ink == "tekst2" and note.weight == 400
          and note.margin_right == bugos_ui.px(6)
          and note.mapTo(wn, QPoint(note.width(), 0)).x() <= step.mapTo(wn, QPoint(0, 0)).x(),
          f"{tag} add_note: a quiet tekst2 label with 6 px after it, before the actions")
    check((step.width(), step.height()) == (32, 30) and step.mapTo(wn, QPoint(0, 0)).y() == 4,
          f"{tag} step button is 32x30 at y=4 ({step.width()}x{step.height()})")
    simg, sdpr = image(step)
    edge = pixel(simg, sdpr, 0, 13)
    check(near(edge, "rand", 12), f"{tag} step button has a 1 px rand border ({hexs(edge)} vs {K['rand']})")
    check(step.colours() == (None, QColor(K["tekst2"])), f"{tag} step button idle: no tile, tekst2 glyph")
    wn.close()

    tt = tb.TitleTabBar(close="hover", close_alone=False)
    tt.addTab("one")
    check(tt.ink_inactive == "tekst3", f"{tag} TitleTabBar draws the other tabs' names in tekst3 by default")
    check(tt.minimumSizeHint().width() <= tt.sizeHint().width(),
          f"{tag} one short tab: the minimum size is not wider than the tab ({tt.minimumSizeHint().width()} vs "
          f"{tt.sizeHint().width()})")
    tt._zet_onder(0)
    check(not tt.shows_x(0), f"{tag} close_alone=False: no x while there is only one tab")
    tt.addTab("two")
    tt._zet_onder(1)
    check(tt.shows_x(1) and not tt.shows_x(0), f"{tag} close='hover': the x only on the tab under the pointer")
    w0 = tt.tile_width(0)
    tt.set_glyph(0, "search")
    check(tt.glyph(0) == "search" and abs(tt.tile_width(0) - w0 - 13 - TITLE_BAR["tab_gap"]) < 0.01,
          f"{tag} set_glyph: a 13 px glyph and the tab gap before the name")
    tt.set_glyph(0, None)
    check(tt.glyph(0) is None and abs(tt.tile_width(0) - w0) < 0.01, f"{tag} set_glyph(None) takes the glyph away")
    # B393: an & in the name of a file: the tab keeps it, a screen reader says it, and it is no Alt key that jumps to the tab.
    named = tb.TitleTabBar()
    named.addTab("Q&A.txt")
    named.addTab("two")
    named.setTabText(1, "R&D.txt")
    named.set_unsaved(1, True)   # lays the tabs out again
    spoken = [QAccessible.queryAccessibleInterface(named).child(i).text(QAccessible.Text.Name) for i in (0, 1)]
    keys = [QKeySequence.mnemonic(QTabBar.tabText(named, i)).toString() for i in (0, 1)]
    check([named.tabText(i) for i in (0, 1)] == ["Q&A.txt", "R&D.txt"] and spoken == ["Q&A.txt", "R&D.txt"] and keys == ["", ""],
          f"{tag} an & in a tab's name is shown and spoken, and is no Alt key ({spoken}, {keys})")
    ta = tb.TitleTabBar(close="active")
    ta.addTab("a.pdf")
    ta.addTab("b.pdf")
    ta.setCurrentIndex(0)
    check(ta.reserves_x(0) and ta.shows_x(0) and not ta.reserves_x(1) and not ta.shows_x(1),
          f"{tag} close='active': only the open tab has (and keeps room for) its x")

    # The x of a tab: an 8 px cross in a 24x24 button (it was 6 px in 16x16), centred in its room after the name.
    wx = QWidget()
    wx.resize(600, 40)
    ta.setParent(wx)
    ta.move(8, 6)
    show(wx)
    kx = ta.tabButton(0, QTabBar.ButtonPosition.RightSide)
    voorschot = tb.TitleTabBar.X_ROOM
    check(isinstance(kx, tb.BarButton) and abs(kx.glyph_px * 12 / 24 + kx.line - 8) < 0.01 and kx.line == 1.4
          and (kx.width(), kx.height()) == (24, 24),
          f"{tag} tab x: an 8 px cross (with its round ends), 24x24 to click")
    breed0 = tb.text_width("a.pdf", 500) + 2 * TITLE_BAR["tab_pad"] + TITLE_BAR["tab_gap"] + voorschot
    check(abs(ta.tile_width(0) - breed0) < 0.01,
          f"{tag} tab x: the open tab keeps room for it ({ta.tile_width(0):.2f} vs {breed0:.2f})")
    kr = ta.close_rect(QRectF(ta.tabRect(0)))
    midden = ta.tile_rect(0).right() - TITLE_BAR["tab_pad"] - voorschot / 2
    check(abs(kr.center().x() - midden) <= 0.5 and kx.geometry().center().x() - kr.center().x() <= 1,
          f"{tag} tab x: centred in the room of '×' ({kr.center().x()} vs {midden:.2f})")
    zacht = tb._meng(QColor(K["tekst3"]), QColor(K["knop"]), 0.8)
    check(kx.colours() == (None, zacht) and abs(zacht.lightness() - QColor(K["knop"]).lightness())
          < abs(QColor(K["tekst3"]).lightness() - QColor(K["knop"]).lightness()),
          f"{tag} tab x at rest: tekst3 softened toward the tile ({hexs(kx.colours()[1])}), lighter than the name")
    ximg, xdpr = image(kx)
    bg = pixel(ximg, xdpr, 1, 1)
    inkt = ink_rows(ximg, xdpr, 0, 0, 24, 24, bg, 60)
    hoog = (max(inkt) - min(inkt) + 1) / xdpr if inkt else 0
    check(7 <= hoog <= 9, f"{tag} tab x: about 8 px of ink ({hoog:.1f} px)")
    wx.close()

    # An x that only shows under the mouse (text editor, terminal) never shortens the name: it fades the end.
    th = tb.TitleTabBar(close="hover")
    th.addTab("notities.txt")
    th.addTab("boodschappen.txt")
    wh = QWidget()
    wh.resize(600, 40)
    th.setParent(wh)
    th.move(8, 6)
    show(wh)
    voor = th.label_rect(1)
    th._zet_onder(1)
    wait(20)
    na = th.label_rect(1)
    check(th.shows_x(1) and voor == na and th.tabRect(1).width() == th.tabSizeHint(1).width(),
          f"{tag} hover x: the name keeps its room under the mouse ({voor.width():.1f} -> {na.width():.1f})")
    himg, hdpr = image(th)
    kh = th.close_rect(QRectF(th.tabRect(1)))
    onder = pixel(himg, hdpr, kh.center().x() - 5, 13)
    check(near(onder, "vlak_hover", 4), f"{tag} hover x: the end of the name fades into the tile under the x "
                                        f"({hexs(onder)})")
    th._zet_onder(-1)
    wh.close()

    # Many tabs: the bar scrolls before it cuts a short name (QTabBar squeezes every tab to minimumTabSizeHint
    # first), with flat 28x28 chevrons at its right end and no Fusion zig-zag.
    wv = QWidget()
    wv.resize(420, 40)
    tv = tb.TitleTabBar(close="hover")
    tv.setParent(wv)
    tv.setGeometry(8, 5, 400, 28)
    for _n in range(16):
        tv.addTab("Naamloos")
    show(wv)
    tv.setCurrentIndex(8)
    wait(30)
    pijlen = [k for k in tv.scroll_buttons() if k.isVisible()]
    check(all(tv.minimumTabSizeHint(i).width() == tv.tabSizeHint(i).width() for i in range(tv.count())),
          f"{tag} overflow: a short name's minimum is its whole tab ({tv.minimumTabSizeHint(1).width()} vs "
          f"{tv.tabSizeHint(1).width()})")
    lang_ = tb.TitleTabBar()
    lang_.addTab("een heel lange bestandsnaam met nog meer woorden erin.txt")
    check(lang_.minimumTabSizeHint(0).width() == tb.px(tb.TitleTabBar.MIN_TAB) < lang_.tabSizeHint(0).width(),
          f"{tag} overflow: a long name is cut to {tb.TitleTabBar.MIN_TAB} px before the bar scrolls")
    zichtbaar = [i for i in range(tv.count()) if tv.tabRect(i).right() > 0 and tv.tabRect(i).left() < 344]
    check(len(pijlen) == 2 and all((k.width(), k.height()) == (28, 28) for k in pijlen)
          and max(k.geometry().right() for k in pijlen) == tv.width() - 1
          and all(tv.label_rect(i).width() + 0.5 >= tb.text_width("Naamloos", tv.tab_weight(i)) for i in zichtbaar),
          f"{tag} overflow: two 28x28 scroll buttons at the right end, the names stay whole "
          f"({[k.geometry().getRect() for k in pijlen]})")
    opt = QStyleOptionTab()
    tv.initStyleOption(opt, 0)
    check(tv.style().subElementRect(QStyle.SubElement.SE_TabBarTearIndicatorLeft, opt, tv).isEmpty(),
          f"{tag} overflow: no torn-tab zig-zag left of the first tab")
    pimg, pdpr = image(pijlen[0])
    hoek = pixel(pimg, pdpr, 0, 0)
    check(near(hoek, "achter", 3) and near(pixel(pimg, pdpr, 25, 25), "achter", 3),
          f"{tag} overflow: the scroll buttons are flat on the bar, no Fusion box ({hexs(hoek)})")
    p_inkt = ink_rows(pimg, pdpr, 0, 0, 28, 28, hoek, 60)
    check(bool(p_inkt), f"{tag} overflow: the scroll buttons carry a chevron")
    QApplication.sendEvent(pijlen[1], QEvent(QEvent.Type.Enter))
    pimg, pdpr = image(pijlen[1])
    check(near(pixel(pimg, pdpr, 3, 13), "knop_hover", 3),
          f"{tag} overflow: a scroll button under the mouse gets the knop_hover tile "
          f"({hexs(pixel(pimg, pdpr, 3, 13))})")
    QApplication.sendEvent(pijlen[1], QEvent(QEvent.Type.Leave))
    wv.close()

    # The gap between the window buttons: 0 by default (no dead strip between two of them), or what a bar asks.
    if not kwin:
        wg, bg_, _ = make_window(window_button_gap=4)
        ka = bg_.add_action("search", "Find")
        show(wg)
        xs = [k.mapTo(wg, QPoint(0, 0)).x() for k in bg_.window_buttons.buttons()]
        check(xs == [wg.width() - 6 - 44 - 96, wg.width() - 6 - 44 - 48, wg.width() - 6 - 44],
              f"{tag} window_button_gap=4: buttons 48 px apart, close flush right ({xs})")
        ax = ka.mapTo(wg, QPoint(0, 0)).x()
        check(xs[0] - (ax + 36) == TITLE_BAR["gap_before_window_buttons"] + 2 * TITLE_BAR["gap"],
              f"{tag} window_button_gap=4: 20 px (4 + 12 + 4) from the last action to minimize, as in steps 3 and 3b "
              f"({xs[0] - ax - 36})")
        bg_.set_window_button_gap(0)
        wait(20)
        xs = [k.mapTo(wg, QPoint(0, 0)).x() for k in bg_.window_buttons.buttons()]
        ax = ka.mapTo(wg, QPoint(0, 0)).x()
        check(xs[1] - xs[0] == 44 and xs[2] - xs[1] == 44 and xs[0] - (ax + 36) == TITLE_BAR["gap_before_window_buttons"],
              f"{tag} set_window_button_gap(0): touching again, 12 px after the last action ({xs}, {ax})")
        wg.close()

    # Colours of its own (the terminal's dark bar while BugOS is light): bar, title, glyphs, window buttons and
    # tabs all take the given tokens; None gives the app's K back.
    wp, bp, _ = make_window()
    bp.add_menu(QMenu(wp))
    pt = bp.add_tabs()
    pt.addTab("~/Projecten")
    pt.set_unsaved(0, True)
    show(wp)
    ander = bugos_ui.thema_kleuren(not bugos_ui.DONKER, False)
    bp.set_palette(ander)
    wait(20)
    pimg, pdpr = image(bp)
    tile0 = pt.tile_rect(0)
    tpos0 = pt.mapTo(bp, QPoint(0, 0))
    check(near(pixel(pimg, pdpr, 600, 2), QColor(ander["achter"]), 2)
          and near(pixel(pimg, pdpr, 600, H), QColor(ander["rand"]), 2)
          and near(pixel(pimg, pdpr, tpos0.x() + tile0.x() + 3, 19), QColor(ander["knop"]), 2)
          and bp.menu_button.colours()[1] == QColor(ander["tekst2"])
          and (kwin or bp.window_buttons.close_.colours()[1] == QColor(ander["tekst2"])),
          f"{tag} set_palette: bar, hairline, open tab and glyphs in the given tokens "
          f"({hexs(pixel(pimg, pdpr, 600, 2))})")
    stip = pixel(pimg, pdpr, tpos0.x() + tile0.x() + 13, 19)
    check(near(stip, QColor(ander["accent_gekozen" if QColor(ander["achter"]).lightness() < 128 else "accent"]), 30),
          f"{tag} set_palette: the unsaved dot follows the bar, not the app ({hexs(stip)})")
    bp.set_palette(None)
    wait(20)
    pimg, pdpr = image(bp)
    check(near(pixel(pimg, pdpr, 600, 2), "achter", 2) and bp.menu_button.colours()[1] == QColor(K["tekst2"]),
          f"{tag} set_palette(None): the app's own colours again")
    wp.close()

    # A detailed action glyph gets a thinner line (the PDF reader's printer); a menu glyph can rest in tekst.
    wd, bd, _ = make_window()
    kd = bd.add_action('<path d="M7 9V3h10v6M7 17H4v-7h16v7h-3M7 14h10v7H7z"/>', "Print", line=tb.DETAIL_LINE)
    km = bd.add_menu(QMenu(wd))
    km.rest_ink = "tekst"
    show(wd)
    check(kd.line == tb.DETAIL_LINE == 1.2 and km.colours()[1] == QColor(K["tekst"]),
          f"{tag} add_action(line=DETAIL_LINE) and a menu glyph resting in tekst")
    lab = tb.TitleLabel("Prullenbak")
    breed_l = lab.sizeHint().width()
    lab.margin_left = 4
    check(lab.sizeHint().width() == breed_l + 4, f"{tag} TitleLabel.margin_left adds room before the text")
    wd.close()

    # A long title with nothing in the middle (the Videos overlay: 'name · folder'): it is cut off with '…' 12 px
    # before the right zone and never runs under the window buttons, also in a narrow window.
    wl, bl, _cl = make_window(line=False)
    bl.add_back(lambda: None)
    lang_ = ("De allerlangste aflevering van het seizoen met een ondertitel die maar doorgaat en doorgaat "
             "· Een heel lange seriemap met een lange naam")
    bl.set_title(lang_, gap=6)
    wl.resize(800, 300)
    show(wl)
    for breedte in (800, 500):
        wl.resize(breedte, 300)
        wait(30)
        t_eind = bl.title.mapTo(bl, QPoint(bl.title.width(), 0)).x()
        r_x = bl.right_zone.x()
        knop_x = bl.window_buttons.mapTo(bl, QPoint(0, 0)).x() if not kwin else bl.width() - bl.pad_right
        check(r_x >= 0 and t_eind + TITLE_BAR["gap_before_window_buttons"] <= min(r_x, knop_x)
              and bl.title.width() < tb.text_width(lang_) and bl.right_zone.geometry().right() == bl.width() - 6 - 1,
              f"{tag} a long title at {breedte} px stops 12 px before the right zone and gets '…' (title ends at "
              f"{t_eind}, right zone at {r_x}, window buttons at {knop_x})")
    wl.close()

    # A centre wider than the room between the side zones (Photos: a long file name, a narrow window): 12 px from
    # each side zone, centred, and squeezed rather than running into the (i) button.
    wc, bc, _cc = make_window(side_width=232)
    bc.add_menu(QMenu(wc))
    bc.set_title("Foto's")
    midden_ = tb.TitleLabel("IMG_20260714_183522_vakantie_kroatie_strand_zonsondergang_met_de_hele_familie.jpg")
    bc.set_centre(midden_)
    bc.add_action("info", "Info", checkable=True)
    for breedte in (900, 640):
        wc.resize(breedte, 300)
        show(wc)
        wait(30)
        cz, lz, rz = bc.centre_zone.geometry(), bc.left_zone.geometry(), bc.right_zone.geometry()
        gap = TITLE_BAR["gap_before_window_buttons"]
        check(cz.x() - (lz.x() + lz.width()) >= gap and rz.x() - (cz.x() + cz.width()) >= gap
              and abs(cz.x() + cz.width() / 2 - breedte / 2) <= 1 and midden_.width() <= cz.width(),
              f"{tag} a too-wide centre at {breedte} px keeps 12 px from both sides and stays centred "
              f"(left ..{lz.x() + lz.width()}, centre {cz.x()}..{cz.x() + cz.width()}, right {rz.x()}..)")
    wc.close()

    # A window at its own minimum width (the bar sets that minimum for most small apps): every item of the left
    # zone gets at least its minimum, a short app name stays whole (never just '…'), a badge is not cut off, and the
    # 12 px that _layout() keeps before the right zone (or around a window-centred centre) is part of the minimum.
    from bugos_widgets import Chip, Segment
    gap = TITLE_BAR["gap_before_window_buttons"]

    def cloud_backup(bar, w):
        bar.add_menu(QMenu(w))
        bar.set_title("Cloud backup", gap=6)
        bar.add_left(Chip("Beta", "let_op"), tb.px(8) - tb.px(TITLE_BAR["gap"]))

    def android_apps(bar, w):
        bar.add_menu(QMenu(w))
        bar.set_title("Android apps")
        bar.add_left(Chip("Not available", "let_op"), tb.px(8) - tb.px(TITLE_BAR["gap"]))

    def help_(bar, w):
        bar.add_menu(QMenu(w))
        bar.add_back(lambda: None)
        bar.add_forward(lambda: None)
        bar.set_title("Help")

    def title_only(bar, w):
        bar.set_title("Windows programs")

    def long_title(bar, w):
        bar.add_back(lambda: None)
        bar.set_title("A very long episode name of this season · A long series folder", gap=6)

    def segment_window(bar, w):
        bar.add_menu(QMenu(w))
        bar.set_title("Task Manager")
        bar.set_centre(Segment(["Processes", "Performance", "Startup"]))
        bar.add_action("info", "Info")

    def segment_between(bar, w):
        bar.add_menu(QMenu(w))
        bar.set_title("Calculator")
        bar.set_centre(Segment(["Standard", "Scientific"]))

    gevallen = [
        ("Cloud backup (min, close)", {"line": False, "buttons": ("min", "close")}, cloud_backup),
        ("Android apps", {"buttons": ("min", "close")}, android_apps),
        ("Help", {}, help_),
        ("title only", {"title_only": True}, title_only),
        ("a long title", {"line": False}, long_title),
        ("a window-centred segment", {}, segment_window),
        ("a segment between the zones", {"centre": "between"}, segment_between),
    ]
    for naam, kw, bouw in gevallen:
        wm, bm, _cm = make_window(**kw)
        bouw(bm, wm)
        show(wm)
        breedte = wm.minimumSizeHint().width()
        wm.resize(breedte, 300)
        wait(30)
        te_smal = []
        lz = bm.left_zone
        for kind in lz.findChildren(QWidget):
            if kind.parent() is not lz or kind.isHidden():
                continue
            nodig = kind.minimumSizeHint().width() if kind.minimumSizeHint().isValid() else kind.sizeHint().width()
            einde = kind.x() + kind.width()
            if kind.width() < nodig or einde > lz.width():
                te_smal.append(f"{kind.objectName() or type(kind).__name__} {kind.width()}/{nodig}")
        titel = bm.title.text()
        heel = len(titel) > tb.TitleLabel.KEEP_WHOLE or bm.title.width() >= int(tb.text_width(titel) + 0.999)
        begin = bm.title.width() > tb.text_width(titel[:8])
        links_eind = lz.x() + lz.width()
        if bm.centre_layout.count():
            inhoud = bm.centre_layout.itemAt(0).widget()
            c_x = inhoud.mapTo(bm, QPoint(0, 0)).x()
            ruimte = c_x - links_eind >= (0 if bm.centre_mode == "between" else gap) \
                and bm.right_zone.x() - (c_x + inhoud.width()) >= (0 if bm.centre_mode == "between" else gap) \
                and inhoud.width() >= inhoud.minimumSizeHint().width()
        else:
            ruimte = bm.right_zone.x() - links_eind >= gap
        check(not te_smal and heel and begin and ruimte and bm.right_zone.geometry().right() == bm.width() - 7,
              f"{tag} {naam} at the window's minimum width ({breedte} px): every left item gets its minimum "
              f"{te_smal or ''}, the name '{titel}' whole or its start readable ({bm.title.width()} px), the gaps kept")
        wm.close()

    # Full screen: a double-click on the bar does not maximize (it would leave full screen behind the app's back);
    # the app may handle it (Videos: back out of full screen its own way). Dragging does not move the window either.
    wf, bf, _cf = make_window(overlay=False)
    bf.set_title("Film")
    show(wf)
    wf.showFullScreen()
    wait(60)
    bf.show()   # (a full-screen window hides a normal bar; the Videos overlay stays: show it to click on it)
    wait(30)
    QTest.mouseDClick(bf, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(400, 19))
    wait(60)
    check(wf.isFullScreen() and not wf.isMaximized(), f"{tag} a double-click on the bar in full screen does nothing")
    gevraagd = []
    bf.on_fullscreen_double_click = lambda: gevraagd.append(1)
    QTest.mouseDClick(bf, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(400, 19))
    wait(60)
    check(gevraagd == [1] and wf.isFullScreen(), f"{tag} ... or what the app asks for (on_fullscreen_double_click)")
    moves.clear()
    QTest.mousePress(bf, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(400, 19))
    mouse(bf, QEvent.Type.MouseMove, QPointF(440, 19))
    QTest.mouseRelease(bf, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(440, 19))
    check(not moves, f"{tag} dragging the bar of a full-screen window does not move it")
    tb.toggle_maximized(wf)
    wait(40)
    check(wf.isFullScreen() and not wf.isMaximized(), f"{tag} toggle_maximized leaves a full-screen window alone")
    wf.close()

    # Stage mode (the Photos viewer, canvas step 8): the dark tokens in every theme, a dark hairline.
    ws, bs, _cs = make_window()
    bs.add_menu(QMenu(ws), ink="tekst")
    bs.set_title("Foto's")
    bs.set_stage(True, "vlak_hover")
    show(ws)
    donker = tb.stage_tokens()
    img, dpr = image(bs)
    check(near(pixel(img, dpr, 300, 3), QColor(donker["vlak_hover"]), 2) and near(pixel(img, dpr, 300, H),
                                                                               QColor(donker["rand"]), 2)
          and bs.title.colour() == QColor(donker["tekst"]) and bs.menu_button.colours()[1] == QColor(donker["tekst"])
          and (kwin or bs.window_buttons.min.colours()[1] == QColor(donker["tekst2"])),
          f"{tag} stage bar: dark surface {hexs(pixel(img, dpr, 300, 3))} (vlak_hover {donker['vlak_hover']}), "
          f"dark hairline {hexs(pixel(img, dpr, 300, H))}, light title and glyphs")
    if not bugos_ui.DONKER:
        check(donker is bugos_ui.KLEUREN["donker"], f"{tag} in light the stage takes the dark palette")
    else:
        check(donker is K, f"{tag} in dark and true black the stage takes the theme's own tokens")
    bs.set_stage(False, "achter")
    img, dpr = image(bs)
    check(near(pixel(img, dpr, 300, 3), "achter", 2) and bs.title.colour() == QColor(K["tekst"]),
          f"{tag} stage off: the bar of every app again ({hexs(pixel(img, dpr, 300, 3))})")
    ws.close()

    # centre='between' (Calculator, Snipping Tool): the centre sits in the middle of the free room between what is on
    # the left and the right, as the canvas' flex-grow middle; the bar's minimum width covers a fixed centre group, so
    # a window never gets so narrow that it is cut off; the window's first focus goes to the content, not to ≡.
    px = bugos_ui.px
    wb, bb, cb = make_window(centre="between", buttons=("min", "close"))
    km = bb.add_menu(QMenu(wb))
    group = QWidget()
    group.setFixedSize(px(200), px(26))
    bb.set_centre(group)
    wb.resize(px(420), 300)
    show(wb)

    def room() -> tuple[int, int, int]:
        # The right zone starts at the window buttons (or at the edge, under a KWin bar without them).
        return (km.mapTo(wb, QPoint(0, 0)).x() + km.width(), bb.right_zone.mapTo(wb, QPoint(0, 0)).x(),
                group.mapTo(wb, QPoint(0, 0)).x())

    links, rechts, gx = room()
    check(abs(gx + group.width() / 2 - (links + rechts) / 2) <= 1,
          f"{tag} centre='between': the group is centred between ≡ and the window buttons ({links}, {gx}, {rechts})")
    natuurlijk = px(8) + px(32) + px(200) + (0 if kwin else 2 * px(44)) + px(6)
    check(bb.minimumSizeHint().width() == natuurlijk and wb.minimumSizeHint().width() >= natuurlijk,
          f"{tag} the bar's minimum width covers ≡, the whole centre group and the buttons "
          f"({bb.minimumSizeHint().width()}, window {wb.minimumSizeHint().width()}, needs {natuurlijk})")
    wb.resize(px(100), 300)
    wait(30)
    links, rechts, gx = room()
    check(wb.width() >= natuurlijk and group.width() == px(200) and links <= gx and gx + group.width() <= rechts,
          f"{tag} at the window's minimum width ({wb.width()}) the centre group is whole and overlaps nothing")
    focus = QApplication.focusWidget()
    check(focus is cb and wb.focusWidget() is cb,
          f"{tag} a new window's first focus goes to its content, not to ≡ "
          f"({type(focus).__name__ if focus else None}:{focus.objectName() if focus else ''})")
    seen = []
    for _ in range(4):
        QTest.keyClick(QApplication.focusWidget() or wb, Qt.Key.Key_Tab)
        seen.append(QApplication.focusWidget())
    check(km in seen, f"{tag} ≡ is still reachable with Tab ({[type(x).__name__ for x in seen]})")
    wb.close()

    # A window whose content cannot take the focus yet when it is shown (Cloud backup while it looks for rclone):
    # Qt would give it to ≡ on activation; the bar takes it away again.
    wd, dbar, dc = make_window()
    dbar.add_menu(QMenu(wd))
    dc.setEnabled(False)
    show(wd)
    wait(30)
    check(QApplication.focusWidget() is not dbar.menu_button,
          f"{tag} ≡ does not keep the first focus when the content could not take it "
          f"({type(QApplication.focusWidget()).__name__ if QApplication.focusWidget() else None})")
    wd.close()

    # centre='window' keeps the group centred on the window while it fits, and falls back to the free room between
    # the zones when the sides would overlap it.
    ww, wbar, _wc = make_window(buttons=("min", "max", "close"))
    wbar.add_menu(QMenu(ww))
    wbar.set_title("Title", gap=6)
    wgroup = QWidget()
    wgroup.setFixedSize(px(200), px(26))
    wbar.set_centre(wgroup)
    ww.resize(px(800), 300)
    show(ww)
    gx = wgroup.mapTo(ww, QPoint(0, 0)).x()
    check(abs(gx + wgroup.width() / 2 - ww.width() / 2) <= 1, f"{tag} centre='window': centred on the window ({gx})")
    ww.resize(px(100), 300)
    wait(30)
    gx = wgroup.mapTo(ww, QPoint(0, 0)).x()
    knop_x = wbar.right_zone.mapTo(ww, QPoint(0, 0)).x() + wbar.right_zone.width() - wbar.right_zone.sizeHint().width()
    check(wgroup.width() == px(200) and gx >= px(8) + px(32) and gx + wgroup.width() <= knop_x,
          f"{tag} centre='window' at the minimum width ({ww.width()}): the group is whole, between ≡ and the buttons "
          f"({gx}..{gx + wgroup.width()}, buttons at {knop_x})")
    # B673: KWin puts a window in half of the screen without looking at its smallest size (Task Manager with large
    # letters: the tabs next to its name were cut off). The name gives way, the group and the buttons stay whole.
    ww.setMinimumSize(0, 0)
    ww.layout().setSizeConstraint(QVBoxLayout.SizeConstraint.SetNoConstraint)
    named = []
    whole = px(8) + px(32) + px(6) + px(200) + wbar.right_zone.sizeHint().width() + px(6)   # all but the name
    for width in (whole + px(10), whole, px(800)):
        ww.resize(width, 300)
        wait(30)
        gx = wgroup.mapTo(ww, QPoint(0, 0)).x()
        ends = wbar.right_zone.mapTo(ww, QPoint(0, 0)).x()
        named.append((ww.width() == width, wgroup.width() == px(200) and gx + px(200) <= ends,
                      wbar.title.width() >= wbar.title.sizeHint().width()))
    check(named == [(True, True, False), (True, True, False), (True, True, True)],
          f"{tag} B673: a window that is narrower than its bar needs: the name gives way to what is in the middle ({named})")
    ww.close()

    # remove_menu (Archives' progress window): no ≡, and the name alone at 14 px, the title-only pattern.
    wr, rbar, _rc = make_window(buttons=("close",))
    rk = rbar.add_menu(QMenu(wr))
    rbar.set_title("Archives", gap=6)
    show(wr)
    rbar.remove_menu()
    wait(20)
    check(rbar.menu_button is None and rk.isHidden() and rbar.title.mapTo(wr, QPoint(0, 0)).x() == px(14),
          f"{tag} remove_menu: no ≡, the name alone at 14 px ({rbar.title.mapTo(wr, QPoint(0, 0)).x()})")
    wr.close()

    # The search field at every width (the owner: the search bar did not fit in smaller windows). Bars like
    # Settings, Store, Files and Music, each window from 1400 px down to as narrow as it goes.
    gap = px(TITLE_BAR["gap_before_window_buttons"])
    vormen = []
    ws_, bs_, cs_ = make_window(side_width=232)
    bs_.add_back(lambda: None)
    bs_.set_title(tb.t("Instellingen", "Settings"))
    bs_.set_search(tb.t("Zoek een instelling", "Search settings"), 340)
    vormen.append(("settings", ws_, bs_, cs_))
    ws_, bs_, cs_ = make_window()
    bs_.add_menu(QMenu(ws_), ink="tekst")
    bs_.set_title(tb.t("Winkel", "Store"))
    bs_.set_search(tb.t("Zoek een app, bijvoorbeeld \"foto's bewerken\"",
                        "Search for an app, for example \"edit photos\""), 400, pill=True)
    vormen.append(("store", ws_, bs_, cs_))
    ws_, bs_, cs_ = make_window(window_button_gap=4)
    bs_.add_back(lambda: None)
    bs_.add_forward(lambda: None)
    pad_ = QLabel("Documenten / Werk / Offertes")
    pad_.setObjectName("path")
    pad_.setMinimumWidth(px(60))   # (like Files' path, which shortens its folder names)
    bs_.add_left(pad_, px(8), fill=True)
    bs_.set_search(tb.t("Zoek in deze map", "Search this folder"), 320)
    for g in ("grid", "list", "columns"):
        bs_.add_action("plus", g)
    vormen.append(("files", ws_, bs_, cs_))
    ws_, bs_, cs_ = make_window(side_width=232)
    bs_.add_menu(QMenu(ws_), ink="tekst")
    bs_.set_title(tb.t("Muziek", "Music"))
    bs_.set_search(tb.t("Muziek zoeken…", "Search music…"), 340)
    vormen.append(("music", ws_, bs_, cs_))
    for naam, ws_, bs_, cs_ in vormen:
        ws_.setMinimumWidth(0)
        show(ws_)
        staten = []
        titels = []
        for breed in FIT_WIDTHS:
            ws_.resize(breed, 300)
            wait(20)
            staten.append(search_fit(check, f"{tag} [{naam}]", bs_, gap, px))
            if bs_.title is not None:
                titels.append((breed, bs_.title.text(), bs_.title.shown_text()))
        if titels:
            title_steady(check, f"{tag} [{naam}]", titels, px(bs_.TITLE_KEEP))
            if breed >= 1000:
                check(bs_.search.width() == px(bs_.search.design_width) and staten[-1] == "full",
                      f"{tag} [{naam}] {breed} px: the field keeps its design width ({bs_.search.width()})")
        check(staten.count("folded") >= 1 and staten == sorted(staten, key=("full", "folded").index),
              f"{tag} [{naam}] full while there is room, then folded into the magnifier ({staten})")
        met_veld = (bs_.pad_left + bs_.left_zone.minimumSizeHint().width() + px(bs_.search.min_width)
                    + bs_.right_zone.sizeHint().width() + bs_.pad_right)
        check(bs_.minimumSizeHint().width() < met_veld and ws_.width() <= max(FIT_WIDTHS[-1], met_veld),
              f"{tag} [{naam}] the field does not hold the window wide: the bar goes down to "
              f"{bs_.minimumSizeHint().width()} px, the window to {ws_.width()}")
        ws_.close()

    # Folded, opened, folded again: Settings as narrow as it goes.
    naam, ws_, bs_, cs_ = vormen[0]
    veld, k = bs_.search, bs_.search_button
    getypt = []
    veld.textChanged.connect(getypt.append)
    show(ws_)
    ws_.resize(200, 300)
    wait(30)
    check(bs_.search_state() == "folded" and k.accessibleName() == veld.placeholderText() and k.toolTip(),
          f"{tag} the magnifier is named after the field ({k.accessibleName()!r}) and has a tip")
    k.click()
    wait(30)
    f = veld.mapTo(bs_, veld.rect().topLeft())
    naast = bs_.left_zone.isVisible()
    check(bs_.search_state() == "open" and veld.isVisible() and veld.hasFocus() and not k.isVisible()
          and (not naast or (veld.width() >= px(veld.OPEN_MIN) and not bs_.title.shown_text())),
          f"{tag} a click on the magnifier opens the field over the bar, with the focus (beside Back: {naast}, "
          f"{veld.width()} px)")
    search_fit(check, f"{tag} [open]", bs_, gap, px)
    check(f.x() == bs_.pad_left or f.x() >= bs_.pad_left, f"{tag} the opened field starts at the bar's padding")
    QTest.keyClick(veld, Qt.Key.Key_Escape)
    wait(30)
    check(bs_.search_state() == "folded" and k.hasFocus() and bs_.left_zone.isVisible(),
          f"{tag} Escape folds the field again; the magnifier keeps the focus")
    QTest.keyClick(k, Qt.Key.Key_A)
    wait(30)
    check(bs_.search_state() == "open" and veld.text() == "a" and getypt[-1:] == ["a"] and veld.hasFocus(),
          f"{tag} typing on the magnifier opens the field and the letter goes in ({veld.text()!r}, textChanged "
          f"{getypt})")
    cs_.setFocus()
    wait(30)
    check(bs_.search_state() == "folded" and veld.text() == "a" and k.colours()[0] is not None and called(k) == "Button"
          and bs_.left_zone.isVisible() and bs_.back_button.isVisible(),
          f"{tag} a field with a search folds when the focus leaves: Back and the title are back, the search stays "
          f"and the magnifier is lit ({bs_.search_state()}, {veld.text()!r})")
    k.click()
    wait(30)
    check(bs_.search_state() == "open" and veld.text() == "a" and veld.hasFocus(),
          f"{tag} the magnifier opens it again with its search")
    veld.clear()
    cs_.setFocus()
    wait(30)
    check(bs_.search_state() == "folded" and k.colours()[0] is None, f"{tag} the empty field folds when the focus leaves")
    sc = QShortcut(QKeySequence.StandardKey.Find, ws_, activated=veld.setFocus)
    QTest.keyClick(ws_, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    wait(30)
    check(bs_.search_state() == "open" and veld.hasFocus(), f"{tag} Ctrl+F (the app's setFocus) opens a folded field")
    veld.setText("wifi")
    cs_.setFocus()
    ws_.resize(1000, 300)
    wait(30)
    check(bs_.search_state() == "full" and veld.width() == px(340) and veld.text() == "wifi",
          f"{tag} wide again: the field is back in the bar with its search ({bs_.search_state()}, {veld.width()})")
    ws_.resize(200, 300)
    wait(30)
    check(bs_.search_state() == "folded" and k.lit,
          f"{tag} narrow again with a search: folded, the magnifier lit (knop) to show a search is on")
    # The focus stays in the field when the window gets too narrow for it (a resize, KWin tiling the window).
    veld.clear()
    ws_.resize(1000, 300)
    wait(30)
    veld.setFocus()
    wait(20)
    ws_.resize(200, 300)
    wait(30)
    QTest.keyClick(QApplication.focusWidget() or ws_, Qt.Key.Key_X)
    wait(20)
    check(bs_.search_state() == "open" and veld.hasFocus() and veld.text() == "x",
          f"{tag} narrowed while the field has the focus: it opens over the bar and keeps the focus, typing goes "
          f"on in it ({bs_.search_state()}, {type(QApplication.focusWidget()).__name__}, {veld.text()!r})")
    # Wide enough again while the magnifier has the focus (after Escape): the field takes it over.
    QTest.keyClick(veld, Qt.Key.Key_Escape)
    wait(30)
    ws_.resize(1000, 300)
    wait(30)
    check(bs_.search_state() == "full" and veld.hasFocus() and not k.isVisible(),
          f"{tag} widened while the magnifier has the focus: the field in the bar has it "
          f"({type(QApplication.focusWidget()).__name__})")
    cs_.setFocus()
    # Opened in a bar where it still gets OPEN_MIN px beside Back, Back stays (and the title steps aside).
    for breed in range(520, 199, -4):
        ws_.resize(breed, 300)
        wait(5)
        if bs_.search_state() != "folded":
            continue
        k.click()
        wait(20)
        if bs_.left_zone.isVisible():
            break
        QTest.keyClick(veld, Qt.Key.Key_Escape)
        wait(20)
    check(bs_.search_state() == "open" and bs_.left_zone.isVisible() and bs_.back_button.isVisible()
          and veld.width() >= px(veld.OPEN_MIN) and not bs_.title.shown_text(),
          f"{tag} {ws_.width()} px: opened beside Back while it gets at least {px(veld.OPEN_MIN)} px "
          f"({veld.width()}), the title steps aside")
    search_fit(check, f"{tag} [open beside Back]", bs_, gap, px)
    QTest.keyClick(veld, Qt.Key.Key_Escape)
    wait(20)
    veld.hide()
    wait(20)
    check(bs_.search_state() == "none" and not k.isVisible() and not veld.isVisible(),
          f"{tag} a field the app hides (Files in the Trash) stays hidden, and so does its magnifier")
    ws_.resize(1000, 300)
    wait(20)
    check(not veld.isVisible(), f"{tag} ... also at another width")
    veld.show()
    wait(20)
    check(bs_.search_state() == "full" and veld.isVisible(), f"{tag} shown again by the app: back in the bar")

    # Escape in the open state folds the field and keeps its search (the magnifier lit); a second Escape, on the
    # folded magnifier, clears it.
    cs_.setFocus()
    ws_.resize(200, 300)
    wait(30)
    k.click()
    wait(20)
    QTest.keyClicks(veld, "dns")
    QTest.keyClick(veld, Qt.Key.Key_Escape)
    wait(30)
    check(bs_.search_state() == "folded" and veld.text() == "dns" and k.lit and k.hasFocus(),
          f"{tag} Escape in the opened field folds it and keeps the search, the magnifier lit "
          f"({bs_.search_state()}, {veld.text()!r}, lit {k.lit})")
    QTest.keyClick(k, Qt.Key.Key_Escape)
    wait(30)
    check(bs_.search_state() == "folded" and veld.text() == "" and not k.lit and getypt[-1:] == [""],
          f"{tag} a second Escape, on the folded magnifier, clears the search ({veld.text()!r})")

    # An app that clears (or fills) the field with its signals blocked (Files going to another folder, the Store
    # choosing a topic): the magnifier follows the field's text, not only textChanged.
    def lit_on_screen() -> bool:
        img = k.grab().toImage()
        return img.pixelColor(2, img.height() // 2) == tb._kleur("knop", k)

    veld.setText("abc")
    wait(20)
    check(k.lit and lit_on_screen(), f"{tag} a folded field with a search: the magnifier is lit")
    veld.blockSignals(True)
    veld.clear()
    veld.blockSignals(False)
    wait(20)
    check(not k.lit and not lit_on_screen(),
          f"{tag} cleared with its signals blocked: the magnifier is not lit any more")
    veld.blockSignals(True)
    QLineEdit.setText(veld, "xyz")     # (as C++ or a QLineEdit method would: no Python override in between)
    veld.blockSignals(False)
    check(lit_on_screen(), f"{tag} filled with its signals blocked: the magnifier is painted lit")
    veld.blockSignals(True)
    QLineEdit.clear(veld)
    veld.blockSignals(False)
    check(not lit_on_screen(), f"{tag} emptied again behind its back: painted unlit")
    bs_._layout()
    check(not k.lit, f"{tag} ... and the bar's layout brings the state in line")

    # The magnifier's tooltip follows the field's: Music and Videos set 'Search (Ctrl+F)' after set_search.
    veld.setToolTip("Search (Ctrl+F)")
    wait(10)
    check(k.toolTip() == "Search (Ctrl+F)", f"{tag} the magnifier's tooltip follows the field's ({k.toolTip()!r})")
    sc.setEnabled(False)
    ws_.close()

    # A title is never cut down to a lone '…': it shows whole, cut off with at least 4 letters, or not at all.
    for tekst in ("Instellingen", "Settings", "Store", "Muziek", "Untitled document.txt"):
        lab = tb.TitleLabel(tekst)
        slecht = [(x, lab.shown_text(x)) for x in range(0, 220)
                  if lab.shown_text(x) not in ("", tekst)
                  and (not lab.shown_text(x).endswith("…") or len(lab.shown_text(x)) - 1 < lab.meaningful_chars())]
        check(not slecht, f"{tag} the title {tekst!r} is whole, meaningfully cut or hidden at every width {slecht[:3]}")

    # Buttons do what they say.
    if not kwin:
        bar.window_buttons.max.click()
        wait(40)
        check(w.isMaximized(), f"{tag} maximize button maximizes")
        bar.window_buttons.max.click()
        wait(40)
        check(not w.isMaximized(), f"{tag} restore button restores")
        bar.window_buttons.min.click()
        wait(40)
        check(w.isMinimized(), f"{tag} minimize button minimizes")
        w.showNormal()
        wait(40)
        bar.window_buttons.close_.click()
        wait(40)
        check(not w.isVisible(), f"{tag} close button closes the window")
    print(f"CHILD-FAILURES {failures}", flush=True)
    return 1 if failures else 0


# ===================================================================== child: Settings, the first app on the bar ===

def settings_child(theme: str) -> int:
    import runpy
    sys.path.insert(0, str(PYTHON))
    sys.dont_write_bytecode = True
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel, QMenu, QMenuBar, QWidget
    import bugos_ui

    tag = f"[Settings {theme}]"

    def kijk() -> None:
        QTest.qWait(400)
        app = QApplication.instance()
        w = next(x for x in app.topLevelWidgets() if x.isVisible() and x.width() > 300)
        w.activateWindow()
        QTest.qWait(50)
        bar = w.titlebar
        check(isinstance(bar, bugos_ui.TitleBar) and bar.mapTo(w, QPoint(0, 0)) == QPoint(0, 0)
              and bar.width() == w.width() and bar.height() == 39, f"{tag} the title bar is on top, full width, 38+1 px")
        legacy = [x.objectName() for x in w.findChildren(QWidget) if x.isVisible()
                  and x.objectName() in ("vensterkop", "tabbalk", "kopbalk", "bovenbalk", "boven", "menubalk", "appmenu")]
        check(not legacy and not [m for m in w.findChildren(QMenuBar) if m.isVisible()],
              f"{tag} no old header row, no ≡, no menu bar ({legacy})")
        back = bar.back_button
        bp = back.mapTo(w, QPoint(0, 0))
        check((bp.x(), bp.y(), back.width(), back.height()) == (8, 4, 32, 30) and not back.isEnabled()
              and back is w.terug_knop, f"{tag} Back 32x30 at x=8, dimmed without history")
        tp = bar.title.mapTo(w, QPoint(0, 0))
        check(tp.x() == 48 and bar.title.text() in ("Instellingen", "Settings") and w.naam_label is bar.title,
              f"{tag} the title '{bar.title.text()}' at x=48, 12.5 px medium")
        z = w.zoekveld
        zp = z.mapTo(w, QPoint(0, 0))
        check(z is bar.search and z.size().toTuple() == (340, 28) and zp.y() == 5
              and abs(zp.x() + 170 - w.width() / 2) <= 0.5 and z.placeholderText() in ("Zoek een instelling",
                                                                                      "Search settings"),
              f"{tag} the search field 340x28 in the middle ({zp.x() + 170} vs {w.width() / 2})")
        zij = w.zij.mapTo(w, QPoint(0, 0))
        check(bar.left_zone.geometry().right() + 1 == w.zij.width() and zij.y() == 39,
              f"{tag} the left zone ends where the sidebar ends ({bar.left_zone.geometry().right() + 1} vs "
              f"{w.zij.width()}); the sidebar starts under the hairline")
        knoppen = bar.window_buttons.buttons()
        check(len(knoppen) == 3 and knoppen[-1].mapTo(w, QPoint(0, 0)).x() + 44 == w.width() - 6,
              f"{tag} minimize, maximize, close flush right")
        w.ga_naar("wifi")
        QTest.qWait(30)
        check(back.isEnabled(), f"{tag} Back lights up after opening another page")
        back.click()
        QTest.qWait(30)
        check(w.huidige() == "start" and not back.isEnabled(), f"{tag} Back goes back to Start ({w.huidige()})")
        w.zoekveld.setText("wifi")
        check(w.huidige() == "start", f"{tag} typing in the search field searches")
        w.zoekveld.setText("")
        ringen = [x.objectName() for x in w.findChildren(QWidget) if x.property("ring") is True]
        check(not ringen, f"{tag} no focus ring at the start")
        namen = [x for x in w.findChildren(QLabel) if x.isVisible() and x.property("rol") == "appnaam"]
        check(not namen, f"{tag} the old 16 px app name is gone (the title in the bar is the name)")
        check(isinstance(w.app_menu, QMenu) and w.k_menu is None and bar.menu_button is None,
              f"{tag} Venster(titlebar=True) keeps the kopbalk aliases: app_menu is a menu, k_menu None (no ≡)")
        from bugos_shell import Venster
        v = Venster("Test", titlebar=True, menu=True)
        v.app_menu.addAction("Item")
        v.show()
        QTest.qWait(30)
        kp = v.k_menu.mapTo(v, QPoint(0, 0)) if v.k_menu is not None else QPoint(-1, -1)
        check(v.k_menu is v.titlebar.menu_button and v.k_menu.menu_ is v.app_menu and (kp.x(), kp.y()) == (8, 4),
              f"{tag} Venster(titlebar=True, menu=True): the bar's ≡ at x=8 opens app_menu ({kp.x()},{kp.y()})")
        v.close()
        print(f"CHILD-FAILURES {failures}", flush=True)
        os._exit(1 if failures else 0)

    QApplication.exec = lambda self: kijk()
    pad = SYSTEM / "usr" / "bin" / "bugos-settings"
    sys.argv = [str(pad)]
    runpy.run_path(str(pad), run_name="__main__")
    return 1


# ============================================================================ a live switch of the decoration ===

def live_child() -> int:
    """Switch the decoration in kwinrc while windows are open, as System Settings or bugos-theme does (KConfig puts a
    new file in place): the own window buttons go away under Breeze (one set, KWin's) and come back under the BugOS
    decoration, also for a window made under Breeze. Found in a real KWin 6.8 session: the buttons were decided once,
    when the bar was made, so a switch to Breeze gave two sets and a switch back none."""
    sys.path.insert(0, str(PYTHON))
    sys.dont_write_bytecode = True
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

    config = Path(os.environ["XDG_CONFIG_HOME"])
    (config.parent / "xdg").mkdir(exist_ok=True)
    os.environ["XDG_CONFIG_DIRS"] = str(config.parent / "xdg")
    lijst = config.parent / "own-title-bar"
    lijst.write_text("bugos-settings\n", encoding="utf-8")
    os.environ["BUGOS_OWN_TITLE_BAR_LIST"] = str(lijst)

    def decoration(lib: str) -> None:
        nieuw = config / "kwinrc.new"
        nieuw.write_text(f"[org.kde.kdecoration2]\nlibrary={lib}\ntheme=\n", encoding="utf-8")
        os.replace(nieuw, config / "kwinrc")   # like KConfig: a new file in place of the old one

    decoration("org.bugos.decoration")
    import bugos_titlebar as tb
    import bugos_ui
    from bugos_ui import TITLE_BAR, TitleBar

    class FakeGui:   # a real session (Wayland), not the offscreen platform, where the answer is always yes
        @staticmethod
        def platformName():  # noqa: N802
            return "wayland"

        @staticmethod
        def desktopFileName():  # noqa: N802
            return "bugos-settings"

    tb.QGuiApplication = FakeGui
    app = bugos_ui.maak_app("bugos-settings", "bugos-settings", ["bugos-settings"])
    app.setQuitOnLastWindowClosed(False)

    def make() -> tuple[QWidget, TitleBar]:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = TitleBar()
        bar.add_action("plus", "New")
        lay.addWidget(bar)
        lay.addStretch(1)
        w.resize(900, 200)
        w.show()
        QTest.qWait(60)
        return w, bar

    def wait_for(fn, ms: int = 3000) -> bool:
        for _ in range(ms // 50):
            if fn():
                return True
            QTest.qWait(50)
        return fn()

    def right_edge(bar: TitleBar, w: QWidget) -> int:
        a = bar.actions[0]
        return a.mapTo(w, QPoint(0, 0)).x() + a.width()

    w1, bar1 = make()
    W = w1.width()
    check(not bar1.window_buttons.isHidden() and bar1._gap.isVisible(),
          "[live] BugOS decoration: our own window buttons and the 12 px before them")
    met_knoppen = right_edge(bar1, w1)
    decoration("org.kde.breeze")
    check(wait_for(lambda: bar1.window_buttons.isHidden()),
          "[live] switch to Breeze: our window buttons go (KWin's bar has them), so a window never has two sets")
    QTest.qWait(50)
    check(not bar1._gap.isVisible() and right_edge(bar1, w1) == W - TITLE_BAR["pad_right"],
          f"[live] under Breeze the actions move up to the right edge ({met_knoppen} -> {right_edge(bar1, w1)})")
    w2, bar2 = make()
    check(bar2.window_buttons.isHidden(), "[live] a window made under Breeze has no window buttons of its own")
    bar1.window_buttons.set_wanted(False)   # Videos in full screen
    w3, bar3 = make()
    w3.deleteLater()   # a closed window: the switch must skip it
    QTest.qWait(50)
    decoration("org.bugos.decoration")
    check(wait_for(lambda: not bar2.window_buttons.isHidden()),
          "[live] back to the BugOS decoration: the window made under Breeze gets its window buttons")
    knoppen = bar2.window_buttons.buttons()
    QTest.qWait(50)
    check(knoppen[-1].mapTo(w2, QPoint(0, 0)).x() + 44 == W - 6 and bar2._gap.isVisible(),
          "[live] ... flush right at width-6, with the 12 px gap before them")
    check(bar1.window_buttons.isHidden(), "[live] an app that hid its buttons (full screen) keeps them hidden")
    bar1.window_buttons.set_wanted(True)
    check(not bar1.window_buttons.isHidden() and right_edge(bar1, w1) == met_knoppen,
          "[live] ... and gets them back when it wants them again, at the same place as before")
    decoration("org.kde.kwin.aurorae")   # a second new file: the watch must have followed the first replace
    check(wait_for(lambda: bar1.window_buttons.isHidden() and bar2.window_buttons.isHidden()),
          "[live] a second switch (Aurorae) is seen too")
    (config / "kwinrc").unlink()   # no kwinrc of the user's own: the system's (none here) counts
    decoration("org.bugos.decoration")
    check(wait_for(lambda: not bar1.window_buttons.isHidden()), "[live] a kwinrc that was removed and written again")
    print(f"CHILD-FAILURES {failures}", flush=True)
    return 0


# ========================================================================== own_title_bar_active, without Qt windows ===

def detection() -> None:
    sys.path.insert(0, str(PYTHON))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import bugos_titlebar as tb

    class FakeGui:
        name = "wayland"
        app_id = "bugos-settings"

        @classmethod
        def platformName(cls):  # noqa: N802
            return cls.name

        @classmethod
        def desktopFileName(cls):  # noqa: N802
            return cls.app_id

    echte = tb.QGuiApplication
    tb.QGuiApplication = FakeGui
    tmp = Path(tempfile.mkdtemp(prefix="bugos-titlebar-"))
    user, defaults, system = tmp / "user", tmp / "kdedefaults", tmp / "xdg"
    for m in (user, defaults, system):
        m.mkdir()
    lijst = tmp / "own-title-bar"
    lijst.write_text("# comment\n\nbugos-settings   # the first\nbugos-files\n", encoding="utf-8")
    oud = {k: os.environ.get(k) for k in ("XDG_CONFIG_HOME", "XDG_CONFIG_DIRS", "BUGOS_OWN_TITLE_BAR_LIST",
                                          "BUGOS_TITLEBAR")}
    os.environ.pop("BUGOS_TITLEBAR", None)
    os.environ["XDG_CONFIG_HOME"] = str(user)
    os.environ["XDG_CONFIG_DIRS"] = f"{defaults}:{system}"
    os.environ["BUGOS_OWN_TITLE_BAR_LIST"] = str(lijst)

    def rc(map_: Path, lib: str | None) -> None:
        f = map_ / "kwinrc"
        if lib is None:
            f.unlink(missing_ok=True)
        else:
            f.write_text(f"[Plugins]\nblurEnabled=false\n\n[org.kde.kdecoration2]\nlibrary={lib}\nButtonsOnRight=IAX\n",
                         encoding="utf-8")

    check(tb.own_title_bar_ids() == {"bugos-settings", "bugos-files"},
          f"list: comments and empty lines are skipped ({sorted(tb.own_title_bar_ids())})")
    rc(system, "org.kde.kwin.aurorae")
    check(not tb.own_title_bar_active(), "Aurorae (the fallback): our window buttons stay hidden, even for a listed app")
    rc(system, "org.bugos.decoration")
    check(tb.own_title_bar_active(), "the BugOS decoration and a listed app: our own window buttons")
    check(not tb.own_title_bar_active("org.kde.dolphin"), "the BugOS decoration and an app not on the list: KWin's")
    FakeGui.app_id = "bugos-files"
    check(tb.own_title_bar_active(), "the app id comes from the app (desktopFileName)")
    FakeGui.app_id = "bugos-files.desktop"
    check(tb.own_title_bar_active(), "an app id given with '.desktop' (maak_app('bugos-pdf', 'bugos-pdf.desktop')) "
                                     "counts as the id without it, as on Wayland")
    FakeGui.app_id = "bugos-settings"
    rc(user, "org.kde.breeze")
    check(not tb.own_title_bar_active(), "the user's own kwinrc (Breeze) wins over the system's")
    rc(user, None)
    rc(defaults, "org.kde.kwin.aurorae")
    check(not tb.own_title_bar_active(), "Plasma's kdedefaults (Aurorae) wins over /etc/xdg")
    rc(defaults, None)
    rc(user, "org.bugos.decoration")
    rc(system, "org.kde.kwin.aurorae")
    check(tb.own_title_bar_active(), "the user's kwinrc with the BugOS decoration counts")
    (user / "kwinrc").write_text("[org.kde.kdecoration2]\nButtonsOnRight=IAX\nlibrary[$d]\n", encoding="utf-8")
    rc(system, "org.bugos.decoration")
    check(not tb.own_title_bar_active() and tb._kwinrc_library() == "",
          "'library[$d]' in the user's kwinrc (kwriteconfig6 --delete) hides the system's BugOS decoration: KWin "
          "draws Breeze, so our window buttons stay hidden")
    rc(user, "org.bugos.decoration")
    os.environ["BUGOS_TITLEBAR"] = "kwin"
    check(not tb.own_title_bar_active(), "BUGOS_TITLEBAR=kwin: never")
    os.environ["BUGOS_TITLEBAR"] = "own"
    rc(user, None)
    check(tb.own_title_bar_active(), "BUGOS_TITLEBAR=own: always")
    os.environ.pop("BUGOS_TITLEBAR")
    FakeGui.name = "offscreen"
    check(tb.own_title_bar_active(), "offscreen (tests, screenshots): no window manager, so our own buttons")
    FakeGui.name = "wayland"
    os.environ["BUGOS_OWN_TITLE_BAR_LIST"] = str(tmp / "missing")
    rc(system, "org.bugos.decoration")
    check(not tb.own_title_bar_active(), "no list file: KWin draws the bar")
    # The repository as it ships: kwinrc says org.bugos.decoration, so a listed app (Settings) draws its own window
    # buttons and an app that is not on the list keeps KWin's bar.
    os.environ["XDG_CONFIG_HOME"] = str(tmp / "empty")
    os.environ["XDG_CONFIG_DIRS"] = str(SYSTEM / "etc" / "xdg")
    os.environ["BUGOS_OWN_TITLE_BAR_LIST"] = str(LIST)
    lib = tb._kwinrc_library()
    check(tb.own_title_bar_active("bugos-settings") and lib == tb.DECORATION,
          f"the shipped kwinrc ({lib}): Settings draws its own window buttons under org.bugos.decoration")
    check(not tb.own_title_bar_active("org.kde.dolphin"),
          "the shipped kwinrc: an app that is not on the list keeps KWin's bar")
    for k, v in oud.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    tb.QGuiApplication = echte
    subprocess.run(["rm", "-rf", str(tmp)], check=False)


def the_list() -> None:
    """Every id on own-title-bar has a .desktop file, and its program builds a TitleBar; every program that builds a
    TitleBar is on the list (the decoration hides the server bar for exactly these apps)."""
    ids = {r.split("#", 1)[0].strip() for r in LIST.read_text(encoding="utf-8").splitlines()} - {""}
    check(ids and all(re.fullmatch(r"[a-z0-9.-]+", i) for i in ids), f"own-title-bar: plain desktop ids ({sorted(ids)})")
    for i in sorted(ids):
        check((SYSTEM / "usr/share/applications" / f"{i}.desktop").is_file(), f"own-title-bar: {i}.desktop exists")
    bouwers = set()
    for pad in sorted((SYSTEM / "usr/bin").glob("bugos-*")):
        try:
            tekst = pad.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        # The window may live in the program's own modules (bugos-files: bugos_files_venster.py).
        stam = pad.name.replace("-", "_")
        for module in sorted(PYTHON.glob(f"{stam}_*.py")):
            tekst += module.read_text(encoding="utf-8")
        if re.search(r"titlebar=True|TitleBar\(|InstallWindow\(|rustig\.kopbalk\(", tekst):
            m = re.search(r'maak_app\(\s*"[^"]*",\s*"([^"]+)"', tekst)
            bouwers.add((m.group(1) if m else pad.name).removesuffix(".desktop"))   # maak_app takes both forms
    check(bouwers == ids, f"own-title-bar lists exactly the programs that draw the bar ({sorted(bouwers)} vs {sorted(ids)})")


# ============================================================== child: the apps with a search field in the bar ===

SEARCH_APPS = {"settings": "bugos-settings", "store": "bugos-store", "files": "bugos-files", "music": "bugos-muziek",
               "videos": "bugos-videos", "characters": "bugos-tekens"}


def apps_child(theme: str, lang: str, large: str) -> int:
    """Every app with a search field in its bar, at FIT_WIDTHS and at its own minimum width: nothing overlaps, the
    field stays within its widths, the hint fits, no lone '…', and Ctrl+F opens a folded field."""
    import runpy
    sys.path.insert(0, str(PYTHON))
    sys.dont_write_bytecode = True
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit

    import bugos_ui
    from bugos_ui import TITLE_BAR

    groot = large == "large"
    if groot:
        bugos_ui.letter_schaal = lambda _f: 1.5   # KDE 'Large letters', as test_native_layout does
    echt_maak = bugos_ui.maak_app
    bugos_ui.maak_app = lambda *a, **k: QApplication.instance() or echt_maak(*a, **k)
    vensters = {}

    def uitvoeren(_app, venster):
        vensters["w"] = venster
        venster.show()
        return 0

    bugos_ui.uitvoeren = uitvoeren
    for naam, programma in SEARCH_APPS.items():
        tag = f"[{naam} {theme} {lang}{' large' if groot else ''}]"
        vensters.clear()
        thuis = Path(os.environ["HOME"])
        sys.argv = [str(SYSTEM / "usr/bin" / programma)] + ([str(thuis)] if naam == "files" else [])
        try:
            g = runpy.run_path(sys.argv[0], run_name="titlebar_test")
            if naam == "store":   # the catalogue of the repository (runpy gives a copy: patch main's globals)
                echt_lees = g["lees_catalogus"]
                g["main"].__globals__["lees_catalogus"] = \
                    lambda pad=SYSTEM / "usr/share/bugos/store.json": echt_lees(pad)
            g["main"]()
        except Exception as e:  # noqa: BLE001
            check(False, f"{tag} starts ({type(e).__name__}: {e})")
            continue
        w = vensters.get("w")
        if w is None:
            check(False, f"{tag} starts (no window)")
            continue
        w.activateWindow()
        QTest.qWait(300)
        bar = w.titlebar
        minimum = w.minimumWidth()
        check(bar.minimumSizeHint().width() <= minimum,
              f"{tag} the bar fits the app's own minimum width ({bar.minimumSizeHint().width()} <= {minimum})")
        gap = bugos_ui.px(TITLE_BAR["gap_before_window_buttons"])
        w.setMinimumWidth(0)   # KWin can make a window narrower (tiling, a small screen); the bar copes with that too
        staten = []
        titels = []
        smalst = None   # the narrowest width the bar allows
        for breed in sorted({*FIT_WIDTHS, minimum}, reverse=True):
            w.resize(breed, w.height())
            QTest.qWait(30)
            if w.width() < bar.minimumSizeHint().width():
                continue   # narrower than the bar itself allows: KWin keeps a window at its minimum size
            smalst = w.width()
            onder = " (below its minimum)" if w.width() < minimum else ""
            if naam == "characters":
                pil = w.zoekveld
                items = bar_items(bar)
                botsen = [(n1, n2) for i, (n1, r1) in enumerate(items) for n2, r2 in items[i + 1:]
                          if r1[0] < r2[0] + r2[2] and r2[0] < r1[0] + r1[2]]
                hint = pil.hint_shown()
                check(not botsen and pil.width() >= pil.minimumWidth() and (
                    hint == pil.placeholderText() or hint.endswith("…")),
                    f"{tag} {w.width()} px{onder}: the search pill fills the bar, nothing overlaps, the hint "
                    f"fits ({pil.width()} px, {hint[-12:]!r})")
                continue
            staten.append(search_fit(check, f"{tag}{onder}", bar, gap, bugos_ui.px))
            if bar.title is not None and not bar.title.isHidden():
                titels.append((w.width(), bar.title.text(), bar.title.shown_text()))
            if w.width() >= minimum:
                # With large letters a window with a fixed minimum (Videos: 560) can be too narrow for the field and
                # the whole app name: then the field folds and the name stays (it does not vanish for the field).
                heel = (bar.title is not None and bar.title.text() != ""
                        and bar.title.shown_text() == bar.title.text())
                check(staten[-1] == "full" or (groot and staten[-1] == "folded" and heel),
                      f"{tag} {w.width()} px: at or above the app's minimum width the field is in the bar, or with "
                      f"large letters folded beside the whole app name ({staten[-1]})")
        if naam != "characters":
            check(staten == sorted(staten, key=("full", "folded").index),
                  f"{tag} full while there is room, then folded ({staten})")
            if titels:
                title_steady(check, tag, titels, bugos_ui.px(bar.TITLE_KEEP))
            if staten[-1] == "folded":
                veld = bar.search
                w.resize(smalst, w.height())
                w.activateWindow()
                QTest.qWait(60)
                QTest.keyClick(w, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
                QTest.qWait(60)
                if naam == "store":
                    # Ctrl+F is the Store's 'Search all apps'; the field is reached with setFocus, as its pages do.
                    veld.setFocus()
                    QTest.qWait(30)
                check(bar.search_state() == "open" and veld.hasFocus(),
                      f"{tag} {w.width()} px: Ctrl+F opens the folded field over the bar ({bar.search_state()}, "
                      f"focus {type(QApplication.focusWidget()).__name__}, active {w.isActiveWindow()})")
                search_fit(check, f"{tag} [open]", bar, gap, bugos_ui.px)
                QTest.keyClick(veld, Qt.Key.Key_Escape)
                QTest.qWait(30)
                check(bar.search_state() == "folded", f"{tag} Escape folds it again")
                # The reviewer: focus the field in a wide window, make it narrow, type: the letter went elsewhere.
                w.resize(1000, w.height())
                QTest.qWait(30)
                QLineEdit.setFocus(veld, Qt.FocusReason.OtherFocusReason)
                QTest.qWait(30)
                w.resize(smalst, w.height())
                QTest.qWait(60)
                fw = QApplication.focusWidget()
                QTest.keyClick(fw or w, Qt.Key.Key_X)
                QTest.qWait(30)
                # (Typing in Settings and the Store deactivates the offscreen window: the field stays its window's
                # focus widget, which gets the focus back when the window is active again.)
                check(bar.search_state() == "open" and veld.text() == "x"
                      and (veld.hasFocus() or w.focusWidget() is veld),
                      f"{tag} narrowed to {w.width()} px while the field has the focus: it opens over the bar and "
                      f"what is typed goes in ({bar.search_state()}, {type(fw).__name__}, {veld.text()!r})")
                search_fit(check, f"{tag} [open after narrowing]", bar, gap, bugos_ui.px)
                QTest.keyClick(veld, Qt.Key.Key_Escape)
                QTest.qWait(30)
        w.setMinimumWidth(minimum)
        w.close()
        QTest.qWait(30)
    print(f"CHILD-FAILURES {failures}", flush=True)
    sys.stdout.flush()
    os._exit(0)   # do not wait for the apps' threads (Store, Music)


# ============================================================================================================ main ===

def run_child(args: list[str], env_extra: dict[str, str]) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="bugos-titlebar-run-"))
    (tmp / "home" / ".config").mkdir(parents=True)
    # A large offscreen screen (the default is 800x600), so a window can really maximize and Settings gets its own
    # size, also at QT_SCALE_FACTOR=2.
    scherm = tmp / "screen.json"
    scherm.write_text(json.dumps({"screens": [{"name": "test", "x": 0, "y": 0, "width": 3840, "height": 2160,
                                               "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
    env = dict(os.environ)
    env.pop("LANGUAGE", None)
    env.update({"HOME": str(tmp / "home"), "XDG_CONFIG_HOME": str(tmp / "home/.config"), "XDG_RUNTIME_DIR": str(tmp),
                "QT_QPA_PLATFORM": f"offscreen:configfile={scherm}", "BUGOS_LETTERS": str(SYSTEM / "usr/share/fonts/bugos"),
                "BUGOS_MEERDERE": "1", "BUGOS_INSTELLINGEN_VOORBEELD": "1", "PYTHONDONTWRITEBYTECODE": "1",
                "BUGOS_ACHTERGRONDEN": str(SYSTEM / "usr/share/wallpapers/bugos/contents")})
    env.update(env_extra)
    p = subprocess.run([sys.executable, __file__, *args], env=env, capture_output=True, text=True, timeout=300,
                       cwd=str(tmp))
    global failures
    regels = [r for r in p.stdout.splitlines() if r.startswith(("OK", "FAIL"))]
    for r in regels:
        print(r, flush=True)
    m = re.search(r"CHILD-FAILURES (\d+)", p.stdout)
    if m is None:
        print("FAIL  " + " ".join(args) + ": the run did not finish\n" + (p.stderr or "")[-1500:], flush=True)
        failures += 1
    else:
        failures += int(m.group(1))
    subprocess.run(["rm", "-rf", str(tmp)], check=False)


def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1] == "--child":
        return child(*sys.argv[2:5])
    if len(sys.argv) >= 2 and sys.argv[1] == "--settings":
        return settings_child(sys.argv[2])
    if len(sys.argv) >= 2 and sys.argv[1] == "--live":
        return live_child()
    if len(sys.argv) >= 2 and sys.argv[1] == "--apps":
        return apps_child(*sys.argv[2:5])
    the_list()
    detection()
    runs = [
        (("licht", "1", "en"), {}), (("donker", "1", "en"), {}), (("zwart", "1", "nl"), {}),
        (("donker", "2", "en"), {"QT_SCALE_FACTOR": "2"}), (("licht", "1.5", "nl"), {"QT_SCALE_FACTOR": "1.5"}),
        (("licht", "1", "en"), {"BUGOS_TITLEBAR": "kwin"}),
    ]
    for (theme, scale, lang), extra in runs:
        loc = "nl_NL.UTF-8" if lang == "nl" else "en_US.UTF-8"
        run_child(["--child", theme, scale, lang], {"BUGOS_THEMA": theme, "LC_ALL": loc, "LANG": loc, **extra})
    run_child(["--live"], {"BUGOS_THEMA": "licht", "LC_ALL": "en_US.UTF-8", "LANG": "en_US.UTF-8"})
    for theme in ("licht", "donker", "zwart"):
        run_child(["--settings", theme], {"BUGOS_THEMA": theme, "LC_ALL": "nl_NL.UTF-8", "LANG": "nl_NL.UTF-8"})
    # The apps with a search field in the bar, at every width: light and dark, English and Dutch, normal and large
    # letters, and at 200 %.
    for (theme, lang, large), extra in ((("licht", "en", "normal"), {}), (("donker", "nl", "large"), {}),
                                        (("donker", "en", "normal"), {"QT_SCALE_FACTOR": "2"})):
        loc = "nl_NL.UTF-8" if lang == "nl" else "en_US.UTF-8"
        run_child(["--apps", theme, lang, large], {"BUGOS_THEMA": theme, "LC_ALL": loc, "LANG": loc,
                                                   "QT_AUDIO_BACKEND": "pulseaudio", "BUGOS_WINKEL_GEEN_VERVERS": "1",
                                                   "BUGOS_TAKEN_VOORBEELD": "1", **extra})
    print(f"\n{failures} failure(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
