#!/usr/bin/env python3
"""Contrast themes (Settings > Easier to see > Contrast themes): WCAG AAA and every part that follows them.

  A. Every text and control colour pair of the four themes (Aquatic, Desert, Dusk, Night sky) meets WCAG AAA: 7:1,
     for normal text, quiet text, links, selected text, the main button, and the status colours. (What is off: J.)
  B. The generated files are up to date (tools/design/make_contrast.py --check) and the KDE colour schemes carry the
     same colours (window, view, button, selection, link, tooltip), also checked at 7:1. So do the title bars that
     KWin draws (decoration/src/bugos_tokens.h).
  C. The BugOS apps: BUGOS_THEMA=contrast:<name> and zet_thema(contrast=...) switch the palette and style sheet; true
     black is off under a contrast theme; off again gives the light or dark theme back.
  D. The shell: Design.qml of the Start menu and the quick menu has the four palettes, and Shell.qml reads
     ~/.config/bugos/contrast.
  E. Settings: the page lists None and the four themes with a preview each, Apply calls bugos-theme, the page is Beta,
     Easier to see links to it, and the shortcut file exists.
  F. What is open already follows a change of theme: pictures, links and two small windows (B422).
  G. What is really painted, measured in the picture, in every theme: check boxes and radio buttons (B407), and what
     lies on the accent colour, such as the knob of a switch and the icon of a main button (B397), the chosen part of a
     segmented choice (B677), and the title bar over a video (B399).
  H. The same for the check boxes and radio buttons of KDE's programs (Kvantum) and of Plasma (B602), and for Plasma's
     switch, slider and progress bar (B617).
  I. What BugOS's layer for GTK and GNOME programs paints on the accent colour (B618).
  J. What is off looks off, in every theme: each kind of control that BugOS has, on and off next to each other (B675).
  K. A drop-down list has an arrow, a long value does not lie under it, and the wheel is for the page around it (B676).
  L. You see which entry of a menu or of an open list you are on, also in the menus of KDE's programs (B691, B692).
  M. You can read the example text in an empty field ("e.g. 1-3, 5"), and it is quieter than what you type (B693).
  N. You see which row of a list or a sidebar is chosen, and you can read what is on it: every list of the apps (B696).
  O. You see which tool, view, option or tab is on, with the ring of the keyboard on it too (B701).
  P. You can read and see the text that you select, and what Find and Compare point out in a text (B719).
  Q. The line icon of a button has the colour of the words next to it, also while you point at it (B687).

Run: QT_QPA_PLATFORM=offscreen python3 tools/test_contrast_themes.py
"""

from __future__ import annotations

import atexit
import configparser
import os
import shutil
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
sys.path.insert(0, str(SYSTEM / "usr/lib/bugos/python"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# A clean home, so the theme the computer running the test uses does not leak in.
_HOME = tempfile.mkdtemp(prefix="bugos-contrast-")
atexit.register(shutil.rmtree, _HOME, True)
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = _HOME
os.environ.pop("BUGOS_THEMA", None)

failures = 0


def check(ok: bool, text: str) -> None:
    global failures
    print(("OK    " if ok else "FAIL  ") + text)
    if not ok:
        failures += 1


import bugos_ui  # noqa: E402
from painted import is_red, luminance, mark_on, pixels, ratio  # noqa: E402

# --- A. WCAG AAA ------------------------------------------------------------------------------------------------
SURFACES = ("achter", "zijbalk", "vlak", "vlak_hover", "knop", "knop_hover", "knop_druk", "accent_zacht")
PAIRS = [(f, b) for f in ("tekst", "tekst2", "tekst3") for b in SURFACES]
PAIRS += [("accent", b) for b in ("achter", "vlak", "vlak_hover", "knop", "knop_hover")]
PAIRS += [("accent_gekozen", b) for b in ("accent_zacht", "vlak", "achter", "vlak_hover")]
PAIRS += [("accent_tekst", b) for b in ("knop_hoofd", "knop_hoofd_hover", "knop_hoofd_druk")]
for status in ("goed", "let_op", "fout"):
    PAIRS += [(status, f"{status}_zacht"), (status, "vlak"), (status, "achter")]

check(set(bugos_ui.CONTRAST_THEMES) == {"aquatic", "desert", "dusk", "night-sky"}
      and set(bugos_ui.CONTRAST_THEMES) == set(bugos_ui.CONTRAST_SELECTION) == set(bugos_ui.CONTRAST_NAMES)
      == set(bugos_ui.CONTRAST_SCHEMES), "four contrast themes, each with a selection colour, a name and a scheme")
light_keys = set(bugos_ui.KLEUREN["licht"])
for name, k in bugos_ui.CONTRAST_THEMES.items():
    check(set(k) >= light_keys, f"{name}: has every colour key the light theme has ({sorted(light_keys - set(k))})")
    low = [(f, b, round(ratio(k[f], k[b]), 2)) for f, b in PAIRS if ratio(k[f], k[b]) < 7]
    check(not low, f"{name}: every text and control pair is at least 7:1 (WCAG AAA) ({low})")
    sel_bg, sel_fg = bugos_ui.CONTRAST_SELECTION[name]
    check(ratio(sel_bg, sel_fg) >= 7, f"{name}: selected text on the selection is at least 7:1 "
                                      f"({ratio(sel_bg, sel_fg):.2f})")
    check(ratio(k["rand_sterk"], k["achter"]) >= 3, f"{name}: control outlines stand off the page (3:1, WCAG 1.4.11)")
    check(bugos_ui.contrast_is_dark(name) == (luminance(k["achter"]) < 0.2), f"{name}: dark or light by its background")

# --- B. Generated files -------------------------------------------------------------------------------------------
r = subprocess.run([sys.executable, str(ROOT / "tools/design/make_contrast.py"), "--check"], capture_output=True,
                   text=True)
check(r.returncode == 0, f"make_contrast.py --check: the colour schemes and Kvantum styles are up to date "
                         f"({(r.stdout + r.stderr).strip()[-200:]})")
r = subprocess.run([sys.executable, str(ROOT / "tools/design/make_qml.py"), "--check"], capture_output=True, text=True)
check(r.returncode == 0, "make_qml.py --check: Design.qml is up to date")


def rgb(value: str) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(int(x) for x in value.split(",")[:3]))


for name, scheme in bugos_ui.CONTRAST_SCHEMES.items():
    path = SYSTEM / f"usr/share/color-schemes/{scheme}.colors"
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    ok = path.is_file()
    if ok:
        cp.read(path, encoding="utf-8")
    check(ok and cp.get("General", "ColorScheme", fallback="") == scheme,
          f"{name}: {path.name} exists and names itself {scheme}")
    if not ok:
        continue
    k = bugos_ui.CONTRAST_THEMES[name]
    sel_bg, sel_fg = bugos_ui.CONTRAST_SELECTION[name]
    low = []
    for group in ("Colors:Window", "Colors:View", "Colors:Button", "Colors:Tooltip", "Colors:Header"):
        bg = rgb(cp.get(group, "BackgroundNormal"))
        for key in ("ForegroundNormal", "ForegroundLink", "ForegroundInactive", "ForegroundNegative",
                    "ForegroundNeutral", "ForegroundPositive"):
            if ratio(rgb(cp.get(group, key)), bg) < 7:
                low.append(f"{group}/{key}")
    sel = cp["Colors:Selection"]
    if ratio(rgb(sel["ForegroundNormal"]), rgb(sel["BackgroundNormal"])) < 7:
        low.append("Colors:Selection")
    check(not low, f"{name}: every foreground of the KDE colour scheme is 7:1 on its background ({low})")
    check(rgb(cp.get("Colors:Window", "BackgroundNormal")) == k["achter"].upper()
          and rgb(sel["BackgroundNormal"]) == sel_bg.upper(),
          f"{name}: the KDE colour scheme has the same window and selection colours as the BugOS apps")
    kv = SYSTEM / f"usr/share/Kvantum/{scheme}"
    check((kv / f"{scheme}.kvconfig").is_file() and (kv / f"{scheme}.svg").is_file(),
          f"{name}: a Kvantum style {scheme} (KDE and Qt apps follow)")

# The title bars that KWin draws. Without colours of their own they had BugOS's ordinary greys: 3.8:1 in Dusk (B344).
r = subprocess.run([sys.executable, str(ROOT / "tools/decoration/make.py"), "--check"], capture_output=True, text=True)
check(r.returncode == 0, f"tools/decoration/make.py --check: the colours of the title bar are up to date ({r.stdout.strip()})")
_bar = (ROOT / "decoration/src/bugos_tokens.h").read_text(encoding="utf-8")
for name, scheme in bugos_ui.CONTRAST_SCHEMES.items():
    _m = re.search(r'ColourSet \w+ = \{"' + scheme + r'", ([^}]+)\}', _bar)
    _c = [f"#{v.removeprefix('0x')}" for v in _m[1].split(", ")] if _m else []
    # The order of struct ColourSet: bar, title, buttons, title and buttons of another window, hairline, hover, pressed, close (hover,
    # pressed), its glyph, line around the window.
    low = [f"{what} {ratio(_c[a], _c[b]):.1f}" for what, a, b in (
        ("title", 1, 0), ("buttons", 2, 0), ("another window", 3, 0), ("hover", 1, 5), ("pressed", 1, 6), ("close", 9, 7),
        ("close pressed", 9, 8), ("line around the window", 10, 0)) if ratio(_c[a], _c[b]) < 7] if _c else ["no colours"]
    check(not low, f"{name}: the title bar is 7:1 as well ({low})")

# --- C. The BugOS apps --------------------------------------------------------------------------------------------
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

os.environ["BUGOS_THEMA"] = "contrast:night-sky"
app = bugos_ui.maak_app("bugos-settings", "bugos-settings", ["test-contrast"])
# Letters without smooth edges: every pixel of a word then has the colour of that word. With smooth edges a thin letter has not one
# pixel of its own colour, and which letter that is depends on the font settings of the computer that runs this test.
letters = app.font()
letters.setStyleStrategy(QFont.StyleStrategy.NoAntialias)
app.setFont(letters)
check(bugos_ui.CONTRAST == "night-sky" and bugos_ui.DONKER and not bugos_ui.ZWART_AAN
      and bugos_ui.K["achter"] == bugos_ui.CONTRAST_THEMES["night-sky"]["achter"],
      "BUGOS_THEMA=contrast:night-sky: the app opens in Night sky (dark, no true black)")
check(app.palette().color(app.palette().ColorRole.Highlight).name().upper()
      == bugos_ui.CONTRAST_SELECTION["night-sky"][0].upper(),
      "Night sky: the Qt palette's selection is the theme's selection colour")
bugos_ui.zet_thema(True, app, zwart=True, contrast="desert")
check(bugos_ui.CONTRAST == "desert" and not bugos_ui.DONKER and not bugos_ui.ZWART_AAN
      and bugos_ui.K["tekst"] == bugos_ui.CONTRAST_THEMES["desert"]["tekst"],
      "zet_thema(contrast='desert'): light, whatever dark/true black asked")
sheet = app.styleSheet()
check(bugos_ui.CONTRAST_THEMES["desert"]["rand_sterk"] in sheet, "Desert: the style sheet outlines controls")
bugos_ui.zet_thema(True, app, zwart=True, contrast="")
check(bugos_ui.CONTRAST == "" and bugos_ui.DONKER and bugos_ui.ZWART_AAN
      and bugos_ui.K == bugos_ui.thema_kleuren(True, True), "contrast off: dark with true black again")
os.environ.pop("BUGOS_THEMA", None)

# --- D. The shell -------------------------------------------------------------------------------------------------
for plasmoid in ("org.bugos.startmenu", "org.bugos.quickmenu"):
    d = (SYSTEM / f"usr/share/plasma/plasmoids/{plasmoid}/contents/ui/Design.qml").read_text(encoding="utf-8")
    check('property string contrast: ""' in d and all(f'"{n}"' in d for n in bugos_ui.CONTRAST_THEMES)
          and all(k["achter"] in d for k in bugos_ui.CONTRAST_THEMES.values()),
          f"{plasmoid}: Design.qml has the four contrast palettes")
shell = (SYSTEM / "usr/share/bugos/shell/Shell.qml").read_text(encoding="utf-8")
check('instellingen.lees("contrast")' in shell and "contrast: root.contrast" in shell,
      "the shell reads ~/.config/bugos/contrast and passes it to its colours, Start and the quick menu")

# --- E. Settings and the shortcut ---------------------------------------------------------------------------------
import bugos_config as bi  # noqa: E402

bi.VOORBEELD = True
import bugos_settings_contrast as sc  # noqa: E402
from bugos_settings_onderdelen import BETA_PAGES  # noqa: E402
from PySide6.QtCore import QThreadPool  # noqa: E402


class FakeWindow:
    def ga_naar(self, _key):
        pass


bi._VB["contrast"] = ""
page = sc.ContrastPage(FakeWindow())


def settle() -> None:
    for _ in range(4):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


settle()
check(list(page.previews) == ["", "aquatic", "desert", "dusk", "night-sky"]
      and all(pv.accessibleName() for pv in page.previews.values()),
      "Settings: None and the four themes, each a named preview")
check(page.previews[""].isChecked() and not page.apply_button.isEnabled(), "Settings: None is chosen; Apply waits")
page.previews["aquatic"].click()
check(page.apply_button.isEnabled(), "Settings: another theme picked: Apply is enabled")
page.apply_button.click()
settle()
check(bi.contrast() == "aquatic" and bugos_ui.CONTRAST == "aquatic" and not page.apply_button.isEnabled(),
      "Settings: Apply turns Aquatic on, and Settings itself follows")
page.previews[""].click()
page.apply_button.click()
settle()
check(bi.contrast() == "" and bugos_ui.CONTRAST == "", "Settings: None + Apply turns it off")
check("contrast" in BETA_PAGES, "Settings: the page carries the Beta label")
zien = (SYSTEM / "usr/lib/bugos/python/bugos_settings_zien.py").read_text(encoding="utf-8")
check('ga_naar("contrast")' in zien, "Settings > Easier to see links to Contrast themes")
calls: list[list[str]] = []
bi.VOORBEELD = False
_draai = bi.draai
bi.draai = lambda *a, **_k: (calls.append(list(a)), (0, ""))[1]
try:
    bi.zet_contrast("dusk")
    bi.zet_contrast("")
    bad = bi.zet_contrast("rainbow")
finally:
    bi.draai = _draai
check(calls == [["bugos-theme", "contrast", "dusk"], ["bugos-theme", "contrast", "none"]] and bad is False,
      f"zet_contrast runs 'bugos-theme contrast <name>' ('none' to turn it off), and refuses unknown names ({calls})")
desktop = (SYSTEM / "usr/share/applications/bugos-contrast.desktop").read_text(encoding="utf-8").splitlines()
check("X-KDE-Shortcuts=Alt+Shift+Print" in desktop and "Exec=bugos-theme contrast toggle" in desktop
      and "NoDisplay=true" in desktop, "the shortcut: Alt+Shift+Print runs 'bugos-theme contrast toggle'")
workflow = (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")
check("tools/test_contrast_themes.py" in workflow, "CI runs this test")

# --- F. What is open already follows a change of theme (B422) -------------------------------------------------------
import runpy  # noqa: E402

from PySide6.QtWidgets import QVBoxLayout, QWidget  # noqa: E402

import bugos_files_computer as fc  # noqa: E402
import bugos_files_onderdelen as fo  # noqa: E402
import bugos_print_dialog as pd  # noqa: E402
import bugos_rustig as rustig  # noqa: E402
import bugos_settings_dependencies as deps  # noqa: E402
import bugos_settings_netwerk as net  # noqa: E402
from bugos_settings_scherm import keuze_kaart  # noqa: E402

os.environ["BUGOS_PYTHON"] = str(SYSTEM / "usr/lib/bugos/python")
Stopped = runpy.run_path(str(SYSTEM / "usr/bin/bugos-app-stopped"), run_name="app_stopped")["Stopped"]


def dependency_line():
    line = deps.DependencyLine(deps.BY_KEY["taskbar-tray-dock"])
    line.show_text({})
    return line


def error_line():
    row, text = net.fout_regel()
    text.setText("That did not work.")
    return row


def print_window():
    window = pd.PrintDialog({"title": "Invoice"}, printers_fn=lambda: [], options_fn=lambda *_a: {})
    while window.waiting():         # a thread asks for the printers
        app.processEvents()
    return window


def card_with_rows():
    """A card whose row comes when it is on the screen already, as on every page that waits for its data (B741)."""
    window = QWidget()
    lay = QVBoxLayout(window)
    card = bugos_ui.Groep()
    lay.addWidget(card)
    lay.addStretch(1)
    window.resize(420, 200)
    window.show()
    app.processEvents()
    for name in ("One", "Two"):
        card.voeg(bugos_ui.Rij("map", name, "A text of the row"))
    app.processEvents()
    return window


for what, make in (
        ("a card with rows", card_with_rows),
        ("a line about another setting, with its link", dependency_line),
        ("the icon on the card of a power mode", lambda: keuze_kaart("batterij", "Best power efficiency", "Longer battery life")),
        ("the icon of a row in Quarantine and Switch", lambda: rustig.lijn_rij("map", "Name", "Text")),
        ("the icon and the words of an error in Wi-Fi", error_line),
        ("the window Print", print_window),
        ("the window of an app that stopped", lambda: Stopped({"name": "Kate", "id": "org.kde.kate"}))):
    pictures = []
    for before, after in ((False, True), (True, True), (True, False), (False, False)):
        bugos_ui.zet_thema(before, app, zwart=False, contrast="")
        part = make()
        part.show()
        app.processEvents()
        bugos_ui.zet_thema(after, app)
        app.processEvents()
        pictures.append(part.grab().toImage())
        part.close()
    check(pictures[0] == pictures[1] and pictures[2] == pictures[3],
          f"open during a change of theme, it looks as when it is opened after it: {what}"
          f" (light to dark {pictures[0] == pictures[1]}, dark to light {pictures[2] == pictures[3]})")

# --- G. What is really painted, in every theme ----------------------------------------------------------------------
from PySide6.QtWidgets import QCheckBox, QRadioButton, QStyle, QStyleOptionButton  # noqa: E402

THEMES = {"light": (False, False, ""), "dark": (True, False, ""), "true black": (True, True, ""),
          **{name: (bugos_ui.contrast_is_dark(name), False, name) for name in bugos_ui.CONTRAST_THEMES}}


def set_theme(name: str) -> None:
    dark, black, contrast = THEMES[name]
    bugos_ui.zet_thema(dark, app, zwart=black, contrast=contrast)


def painted(part) -> tuple[list[str], list[str], str]:
    """(the colours in the box of a check box or radio button, those in the middle of it, the colour of the window)."""
    window = QWidget()
    part.setParent(window)
    part.move(12, 12)
    part.adjustSize()
    window.resize(part.width() + 24, part.height() + 24)
    window.show()
    app.processEvents()
    opt = QStyleOptionButton()
    opt.initFrom(part)
    kind = QStyle.SubElement.SE_CheckBoxIndicator if isinstance(part, QCheckBox) else QStyle.SubElement.SE_RadioButtonIndicator
    r = part.style().subElementRect(kind, opt, part).translated(part.pos())
    image = window.grab().toImage()
    box, middle = ([image.pixelColor(x, y).name() for y in range(b.top(), b.bottom() + 1) for x in range(b.left(), b.right() + 1)]
                   for b in (r, r.adjusted(4, 4, -4, -4)))
    window.close()
    return box, middle, image.pixelColor(2, 2).name()


def share(colours: list[str], against: str, least: float) -> int:
    """How many of these pixels stand out from one colour."""
    return sum(ratio(c, against) >= least for c in colours)


for name in THEMES:
    set_theme(name)
    accent = bugos_ui.K["accent"]
    for kind in (QCheckBox, QRadioButton):
        off, on, off_grey, on_grey = kind("a"), kind("a"), kind("a"), kind("a")
        on.setChecked(True)
        on_grey.setChecked(True)
        off_grey.setEnabled(False)
        on_grey.setEnabled(False)
        shots = [painted(part) for part in (off, on, off_grey, on_grey)]
        (empty_box, _m, window), (full_box, middle, _w), (grey_box, _m, _w), (grey_full, _m, _w) = shots
        word = "check box" if kind is QCheckBox else "radio button"
        edge = share(empty_box, window, 3)   # (a line of 1 px around a circle is only sharp on its four sides)
        check(edge >= (30 if kind is QCheckBox else 12),
              f"{name}: you see an empty {word} (its edge has 3:1 or more against the window: {edge} pixels)")
        surface, mark = share(full_box, window, 3), share(middle, accent, 3)
        check(surface >= 150 and mark >= 12, f"{name}: a {word} that is on is a surface in the accent colour with a clear mark on it"
              f" ({surface} and {mark} pixels)")
        check(grey_box != empty_box and grey_full != full_box, f"{name}: a {word} that you cannot change looks different")


import bugos_files_drag as fd  # noqa: E402
from bugos_titlebar import BarButton, TitleBar  # noqa: E402
from bugos_welcome_panel import Keuzerondje  # noqa: E402
from bugos_widgets import Knop, Schuif, Segment  # noqa: E402
from PySide6.QtCore import QPoint, QRect, QSize, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QStandardItem, QStandardItemModel  # noqa: E402
from PySide6.QtWidgets import QPushButton  # noqa: E402

photo_icon = runpy.run_path(str(SYSTEM / "usr/bin/bugos-settings"), run_name="settings")["foto_icoon"]
model = QStandardItemModel()
for row in range(3):
    model.appendRow(QStandardItem(f"{row}.txt"))


def grab(part: QWidget):
    part.show()
    app.processEvents()
    image = part.grab().toImage()
    part.close()
    return image


def close_button():
    button = BarButton("close", "Close", "close")
    button._hover = True   # (the mouse is on it)
    return grab(button)


def welcome_choice():
    card = QPushButton()
    card.setCheckable(True)
    card.setChecked(True)
    return grab(Keuzerondje("Dark", card))


def switched_off():
    part = Knop("", "hoofd", "lijn:opslaan")
    part.setEnabled(False)
    return grab(part)


for name in THEMES:
    set_theme(name)
    k = bugos_ui.K
    letter = photo_icon("Ann", "", 32)().pixmap(QSize(32, 32), 1.0).toImage()
    seen = {
        "the knob of a switch that is on": mark_on(grab(Schuif(True)), k["accent"]),
        "the knob of a switch that is off": mark_on(grab(Schuif(False)), k["schuif_uit"]),
        "the icon of a main button": mark_on(grab(Knop("", "hoofd", "lijn:opslaan")), k["knop_hoofd"]),
        "the icon of a main button that is off": mark_on(switched_off(), k["knop"]),
        "Close with the mouse on it": mark_on(close_button(), k["knop_hoofd"]),
        "the tick of a choice in Welcome": mark_on(welcome_choice(), k["accent"]),
        "the number on files that you drag": mark_on(fd.drag_pixmap([model.index(r, 0) for r in range(3)])[0].toImage(),
                                                     k["accent"]),
        "your first letter in Settings": mark_on(letter, k["accent"], QRect(6, 6, 20, 20)),
    }
    # (light and dark have white on red, 4:1 or more; a contrast theme promises 7:1. A switch that is off needs 3:1.)
    least = {what: 6.5 if THEMES[name][2] else 3 for what in seen}
    least["the icon of a main button that is off"] = 1.5
    bad = {what: round(value, 2) for what, value in seen.items() if value < least[what]}
    check(not bad, f"{name}: you see what lies on the accent colour"
          + (f": not {bad}" if bad else f" (at least {min(v for w, v in seen.items() if 'off' not in w):.1f}:1)"))


def pairs(one: QImage, other: QImage) -> Counter:
    """The two colours that these pictures have in the same spot, and how often."""
    rgb = [x.convertToFormat(QImage.Format.Format_RGB32) for x in (one, other)]       # (kept: constBits() does not keep its picture)
    a, b = (memoryview(x.constBits()).cast("I") for x in rgb)
    return Counter({(f"#{p & 0xFFFFFF:06x}", f"#{q & 0xFFFFFF:06x}"): n for (p, q), n in Counter(zip(a, b)).items()})


def clear_change(one: QImage, other: QImage) -> int:
    """How many pixels of these two pictures differ 3:1 or more."""
    return sum(n for (a, b), n in pairs(one, other).items() if a != b and ratio(a, b) >= 3)


# A segmented choice ('DEG | RAD'). In a contrast theme every surface is the page: which part is chosen? (B677)
for name in bugos_ui.CONTRAST_THEMES:
    set_theme(name)
    page = QColor(bugos_ui.K["achter"]).name()
    for where in ("a window", "the title bar"):
        window = QWidget()
        window.setObjectName("venster")
        window.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        window.resize(220, 60)
        group = Segment(["DEG", "RAD"], 0, "Angle")
        group.setParent(window)
        if where == "the title bar":
            group.setProperty("titlebar", "true")
        group.adjustSize()
        group.move(20, 14)
        window.show()
        window.activateWindow()
        app.processEvents()
        chosen, rest = group.knoppen


        def place(part: QWidget) -> QRect:
            return QRect(part.mapTo(window, QPoint(0, 0)), part.size())


        picture = window.grab().toImage()
        surface, other = (picture.pixelColor(place(part).left() + 4, place(part).center().y()).name() for part in (chosen, rest))
        text = mark_on(picture, surface, place(chosen))
        edge = min(ratio(picture.pixelColor(x, group.geometry().center().y()).name(), page) for x in (group.x(), group.geometry().right()))
        check(ratio(surface, other) >= 3 and text >= 6.5 and edge >= 3, f"{name}, {where}: you see which part of a segmented choice is "
              f"chosen ({ratio(surface, other):.1f}:1), you can read it ({text:.1f}:1) and you see where the choice ends ({edge:.1f}:1)")
        rings = []
        for part in (chosen, rest):
            window.setFocus()
            app.processEvents()
            without = window.grab().toImage()
            part.setFocus(Qt.FocusReason.ShortcutFocusReason)   # (counts as the keyboard, as Tab does)
            app.processEvents()
            rings.append(clear_change(window.grab().toImage(), without) / (2 * (part.width() + part.height())))
        check(min(rings) >= 1.3, f"{name}, {where}: with the keyboard on it you see a ring around the chosen part, and around another part "
              f"({rings[0]:.1f} and {rings[1]:.1f} px)")
        window.close()

# The title bar over a video: a dark strip in every theme, so white in every theme.
os.environ["BUGOS_TITLEBAR"] = "own"   # (with its own minimize, maximize and close)
for name in THEMES:
    set_theme(name)
    film = QWidget()
    film.setObjectName("film")
    film.setStyleSheet("QWidget#film { background: black; }")
    film.resize(600, 80)
    bar = TitleBar(film, line=False, overlay=True)
    back = bar.add_back(lambda: None, "Back")
    title = bar.set_title("Film", gap=6)
    film.show()
    film.activateWindow()
    app.processEvents()
    parts = {"Back": back, "the title": title, **{b.accessibleName(): b for b in bar.window_buttons.buttons()}}


    def on_the_film() -> list[float]:
        picture = film.grab().toImage()
        return [round(mark_on(picture, "#000000", QRect(part.mapTo(film, part.rect().topLeft()), part.size())), 1)
                for part in parts.values()]


    at_rest = on_the_film()
    for part in (back, *bar.window_buttons.buttons()[:2]):
        part._hover = True   # (the mouse is on it)
    under_mouse = on_the_film()
    back._hover = False
    back.setFocus()
    back.setProperty("ring", True)   # (reached with Tab)
    edge = back.mapTo(film, back.rect().center())
    ring = ratio(film.grab().toImage().pixelColor(edge.x(), back.mapTo(film, back.rect().topLeft()).y() + 1).name(), "#000000")
    check(len(parts) == 5 and back.hasFocus() and min(at_rest + under_mouse) >= 12 and ring >= 3,
          f"{name}: over a video you see {', '.join(parts)} ({at_rest}), also with the mouse on them ({under_mouse}), and the "
          f"focus ring ({ring:.1f}:1)")
    film.close()

# --- H. The controls of KDE's programs and of Plasma (B602, B617) ---------------------------------------------------
# Kvantum has a drawing for each theme. Plasma has one, and KSvg puts the colours of the KDE colour scheme in its style sheet.
from PySide6.QtCore import QByteArray, QRectF  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

KDE_STYLES = {"light": ("BugOS", "BugOSLight"), "dark": ("BugOSDark", "BugOSDark"), "true black": ("BugOSBlack", "BugOSBlack"),
              **{name: (scheme, scheme) for name, scheme in bugos_ui.CONTRAST_SCHEMES.items()}}
KSVG_COLOURS = {"Text": ("Colors:Window", "ForegroundNormal"), "Background": ("Colors:Window", "BackgroundNormal"),
                "Highlight": ("Colors:Selection", "BackgroundNormal"), "ViewBackground": ("Colors:View", "BackgroundNormal"),
                "ButtonBackground": ("Colors:Button", "BackgroundNormal"), "ButtonFocus": ("Colors:Button", "DecorationFocus"),
                "TooltipFocus": ("Colors:Tooltip", "DecorationFocus"), "TooltipHover": ("Colors:Tooltip", "DecorationHover")}


def plasma_svg(widget: str, scheme: configparser.ConfigParser) -> QSvgRenderer:
    drawing = (SYSTEM / f"usr/share/plasma/desktoptheme/bugos/widgets/{widget}.svg").read_text(encoding="utf-8")
    used = set(re.findall(r'class="ColorScheme-(\w+)"', drawing))
    sheet = "".join(f".ColorScheme-{c}{{color:{rgb(scheme.get(*KSVG_COLOURS[c]))};}}" for c in used)
    drawing, n = re.subn(r'(<style[^>]*id="current-color-scheme">).*?(</style>)', rf"\g<1>{sheet}\g<2>", drawing, flags=re.S)
    check(n == 1, f"Plasma: {widget}.svg has one style sheet for KSvg to fill in")
    return QSvgRenderer(QByteArray(drawing.encode()))


def drawn(on: str, *parts: tuple[QSvgRenderer, str, float], side: int = 72) -> QImage:
    """These parts (of so many pixels) on top of each other, on a surface in this colour, four times as large."""
    picture = QImage(side, side, QImage.Format.Format_RGB32)
    picture.fill(QColor(on))
    painter = QPainter(picture)
    for svg, part, size in parts:
        if not svg.elementExists(part):
            check(False, f"{part} is in the drawing")
        svg.render(painter, part, QRectF(side / 2 - size * 2, side / 2 - size * 2, size * 4, size * 4))
    painter.end()
    return picture


for name, (style, scheme) in KDE_STYLES.items():
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    cp.read(SYSTEM / f"usr/share/color-schemes/{scheme}.colors", encoding="utf-8")
    accent, card = rgb(cp.get(*KSVG_COLOURS["ButtonFocus"])), rgb(cp.get(*KSVG_COLOURS["ViewBackground"]))
    kde = QSvgRenderer(str(SYSTEM / f"usr/share/Kvantum/{style}/{style}.svg"))
    marks, radio, button = (plasma_svg(w, cp) for w in ("checkmarks", "radiobutton", "button"))
    for where, boxes, ticks in (
            ("KDE's programs", {"check box": [(kde, "checkbox-normal", 18)], "radio button": [(kde, "radio-normal", 18)]},
             {"tick": [(kde, "checkbox-checked-normal", 18)], "line": [(kde, "checkbox-tristate-normal", 18)],
              "dot": [(kde, "radio-checked-normal", 18)]}),
            ("Plasma", {"check box": [(button, "16-16-normal-center", 16)], "radio button": [(radio, "normal", 16)]},
             {"tick": [(marks, "checkbox", 16)], "dot": [(radio, "checked", 16), (radio, "symbol", 6)],
              "old dot": [(marks, "radiobutton", 16)]})):
        seen = {what: max(ratio(c, card) for c in pixels(drawn(card, *parts))) for what, parts in boxes.items()}
        check(min(seen.values()) >= 3, f"{name}, {where}: you see the edge of an empty check box and radio button (3:1) "
              f"({', '.join(f'{what} {v:.1f}' for what, v in seen.items())})")
        seen = {what: mark_on(drawn(card, *parts), accent) for what, parts in ticks.items()}
        check(min(seen.values()) >= 3, f"{name}, {where}: you see the tick and the dot on the accent colour (3:1) "
              f"({', '.join(f'{what} {v:.1f}' for what, v in seen.items())})")

    # The filled part runs from coral to red. A contrast theme has its accent only.
    slider, switch = plasma_svg("slider", cp), plasma_svg("switch", cp)
    begins = {"slider": (slider, "groove-highlight-topleft"), "switch": (switch, "active-left"),
              "progress bar": (plasma_svg("bar_meter_horizontal", cp), "bar-active-topleft"),
              "upright progress bar": (plasma_svg("bar_meter_vertical", cp), "bar-active-bottomleft")}
    seen = {what: next(c for c, _n in pixels(drawn(card, (*part, 16))).most_common() if c != QColor(card).name())
            for what, part in begins.items()}
    start = accent if name in bugos_ui.CONTRAST_THEMES else "#FF5C50"
    check(set(seen.values()) == {start.lower()}, f"{name}, Plasma: the filled part starts in {start} "
          f"({', '.join(f'{what} {c}' for what, c in seen.items())})")
    # The knob, as SwitchIndicator.qml of Plasma takes it from the drawing.
    knobs = {"on": "handle-active" if switch.elementExists("handle-active") else "handle", "under the mouse": "handle-hover",
             "pressed": "handle-pressed"}
    seen = {what: mark_on(drawn(accent, (switch, part, 24), side=120), accent) for what, part in knobs.items()}
    check(min(seen.values()) >= 3, f"{name}, Plasma: you see the knob of a switch that is on (3:1) "
          f"({', '.join(f'{what} {v:.1f}' for what, v in seen.items())})")
    if name not in bugos_ui.CONTRAST_THEMES:
        on, off = (drawn(accent, (switch, part, 24), side=120) for part in (knobs["on"], "handle"))
        check(on == off, f"{name}, Plasma: that knob is the same white one as in a switch that is off")

# --- I. GTK and GNOME programs (B618) --------------------------------------------------------------------------------
# KDE gives them the colours of the colour scheme by name (colors.css), and bugos-theme puts BugOS's own layer next to it.
import importlib.util  # noqa: E402

gtk_spec = importlib.util.spec_from_file_location("gtk_preview", ROOT / "tools/gtk/preview.py")
gtk_preview = importlib.util.module_from_spec(gtk_spec)
gtk_spec.loader.exec_module(gtk_preview)
GTK_LAYERS = SYSTEM / "usr/share/bugos/gtk"
# What GNOME (libadwaita) shows text in the accent colour on: a window and a card. It makes a readable form of the accent for that
# itself, with --standalone-color-oklab.
GNOME = {"light": (("#FAFAFB", "#FFFFFF"), "min(l, 0.5) a b"), "dark": (("#222226", "#333337"), "max(l, 0.85) a b")}


def oklab_from(colour: str, how: str) -> str:
    """CSS oklab(from <colour> min(l, 0.5) a b), or with max: the same colour, not lighter or not darker than that."""
    least, limit = re.fullmatch(r"(min|max)\(l, ([\d.]+)\) a b", how).groups()
    r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    x, y, z = ((r * n + g * o + b * q) ** (1 / 3) for n, o, q in (
        (0.4122214708, 0.5363325363, 0.0514459929), (0.2119034982, 0.6806995451, 0.1073969566), (0.0883024619, 0.2817188376, 0.6299787005)))
    light = {"min": min, "max": max}[least](0.2104542553 * x + 0.7936177850 * y - 0.0040720468 * z, float(limit))
    a, b = 1.9779984951 * x - 2.4285922050 * y + 0.4505937099 * z, 0.0259040371 * x + 0.7827717662 * y - 0.8086757660 * z
    x, y, z = ((light + n * a + o * b) ** 3 for n, o in (
        (0.3963377774, 0.2158037573), (-0.1055613458, -0.0638541728), (-0.0894841775, -1.2914855480)))
    rgb_ = (4.0767416621 * x - 3.3077115913 * y + 0.2309699292 * z, -1.2684380046 * x + 2.6097574011 * y - 0.3413193965 * z,
            -0.0041960863 * x - 0.7034186147 * y + 1.7076147010 * z)
    return "#" + "".join(f"{round(255 * (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055)):02X}"
                         for v in (min(1, max(0, w)) for w in rgb_))


_seen = {("#EA3B4B", "min(l, 0.59) a b"): "#DF2E42", ("#DE2F3E", "min(l, 0.5) a b"): "#BE0023", ("#EA3B4B", "max(l, 0.85) a b"): "#FF8C90",
         ("#A6A6FF", "max(l, 0.85) a b"): "#C2C3FF", ("#DE2F3E", "min(l, 0.59) a b"): "#DE2F3E"}
check(all(oklab_from(*k) == v for k, v in _seen.items()), "a colour made from the accent is calculated here as GTK 4.22 shows it "
      f"({[oklab_from(*k) for k in _seen]})")

for name, (_style, scheme) in KDE_STYLES.items():
    contrast = name in bugos_ui.CONTRAST_THEMES
    for version in ("3.0", "4.0"):
        layer = GTK_LAYERS / f"gtk-{version}-contrast.css"
        if not contrast or not layer.exists():
            layer = GTK_LAYERS / f"gtk-{version}.css"
        css = layer.read_text(encoding="utf-8")
        names = dict(re.findall(r"@define-color (\w+) ([^;]+);", css + gtk_preview.colors_css(SYSTEM / f"usr/share/color-schemes/{scheme}.colors")))

        def shown(colour: str) -> str:
            changed = re.fullmatch(r"oklab\(from (@\w+) (.*)\)", colour)
            if changed:
                return oklab_from(shown(changed[1]), changed[2])
            return shown(names[colour[1:]]) if colour.startswith("@") else colour.upper()

        accent = shown("@theme_button_decoration_focus_breeze")
        if version == "4.0":
            root = {k: shown(v) for k, v in re.findall(r"--accent-(\S+): ([^;]+);", re.search(r":root \{(.*?)\}", css, re.S)[1])}
            on_button = ratio(root["fg-color"], root["bg-color"])
            check(on_button >= (7 if contrast else 4.5) and shown("@accent_fg_color") == root["fg-color"],
                  f"{name}: you read the text on a main button of a GNOME program ({on_button:.1f}:1)")
            places, readable = GNOME["dark" if (bugos_ui.contrast_is_dark(name) if contrast else name != "light") else "light"]
            text = root.get("color") or oklab_from(root["bg-color"], readable)
            low = min(ratio(text, place) for place in places)
            check(low >= (7 if contrast else 4.5), f"{name}: you read a link of a GNOME program ({text}, {low:.1f}:1)")
        rules = re.findall(r"switch(?::checked)?(?: >)? slider \{([^}]*)\}", css)      # the last one is that of a switch that is on
        knob = max(ratio(shown(c), accent) for c in re.findall(r"#[0-9A-Fa-f]{6}|@\w+", rules[-1]))
        check(knob >= 3, f"{name}, GTK {version[0]}: you see the knob of a switch that is on ({knob:.1f}:1)")
        starts = {shown(c) for c in re.findall(r"linear-gradient\(to right, ([^,]+),", css)}
        check(starts == {accent if contrast else "#FF5C50"}, f"{name}, GTK {version[0]}: a filled switch and slider start in "
              f"{' and '.join(sorted(starts))} (the accent is {accent})")

# --- J. What is off looks off (B675) ----------------------------------------------------------------------------------
# A kind of control with a colour of its own needs a rule of its own for "off": without one it looked the same on and off.
import bugos_pages  # noqa: E402
import bugos_settings_onderdelen as settings_parts  # noqa: E402
import bugos_shell  # noqa: E402
import bugos_titlebar  # noqa: E402
import bugos_widgets  # noqa: E402
from PySide6.QtCore import QTime  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit, QMenu, QSlider, QTabBar, QTimeEdit, QVBoxLayout,
)


def named(name: str) -> QPushButton:
    button = QPushButton("Text")
    button.setObjectName(name)
    if name == "tekstlink":
        bugos_ui.ring_around(button, 4)
    button.setIcon(bugos_ui.lijn_icoon("kopieer", "tekst", 18, gekozen=None))
    return button


def checked(part):
    part.setChecked(True)
    return part


def round_and_on() -> QPushButton:
    """As Shuffle in Music, which is turned off while the radio plays."""
    button = bugos_shell.ronde_knop("kopieer", "Copy", klein=True)
    button.setCheckable(True)
    return checked(button)


def styled(part, sheet: str):
    part.setStyleSheet(sheet)
    return part


def choices(chosen: str = "never") -> settings_parts.Keuzes:
    part = settings_parts.Keuzes([("never", "Never"), ("always", "Always")])
    part.zet(chosen)
    return styled(part, settings_parts.stijl())   # (every page of Settings has it)


def title_choice() -> Segment:
    part = Segment(["Standard", "Scientific"], 0, "Kind")
    part.setProperty("titlebar", "true")
    return part


def drop_down(*rows: str) -> bugos_widgets.DropDown:
    part = bugos_widgets.DropDown()
    part.addItems(rows or ("A4", "Letter"))
    return part


class MenuEntry(QMenu):
    """A menu with one entry: that is what is turned off."""

    def __init__(self):
        super().__init__()
        self.setStyleSheet("QMenu { border: none; }")   # (the outline of a menu is not its entry)
        self.addAction(bugos_ui.lijn_icoon("kopieer", "tekst2", 16, gekozen=None), "Text")

    def setEnabled(self, on: bool) -> None:  # noqa: N802 (Qt name)
        self.actions()[0].setEnabled(on)


def card() -> bugos_widgets.KeuzeKaart:
    inside = QWidget()
    lines = QVBoxLayout(inside)
    lines.addWidget(bugos_widgets.label("Dark", "kop3"))
    lines.addWidget(bugos_widgets.label("Easy on the eyes", "klein"))
    return bugos_widgets.KeuzeKaart(inside)


def command_button():
    import bugos_files_bar
    return styled(bugos_files_bar.CommandButton("kopieer", "Copy"), bugos_files_bar.style())


KINDS = {
    "button": lambda: Knop("Text", "gewoon", "lijn:kopieer"), "main button": lambda: Knop("Text", "hoofd", "lijn:kopieer"),
    "quiet button": lambda: Knop("Text", "stil"), "outlined button": lambda: Knop("Text", "rand"),
    "text link": lambda: named("tekstlink"), "button of an action bar": lambda: named("balkknop"),
    "round button": lambda: bugos_shell.ronde_knop("kopieer", "Copy"), "small round button": lambda: bugos_shell.ronde_knop("kopieer", "Copy", True),
    "small round button that is on": round_and_on, "menu button": lambda: bugos_shell.menu_knop(QMenu()), "switch": lambda: Schuif(False), "switch that is on": lambda: Schuif(True),
    "segmented choice": lambda: Segment(["Glass", "Solid"], 0, "Background"), "segmented choice in the title bar": title_choice,
    "choices of a row": choices, "check box": lambda: QCheckBox("Text"), "check box that is on": lambda: checked(QCheckBox("Text")),
    "radio button": lambda: QRadioButton("Text"), "radio button that is on": lambda: checked(QRadioButton("Text")),
    "slider": lambda: QSlider(Qt.Orientation.Horizontal), "slider with its number": lambda: settings_parts.Regelaar(50),
    "text field": lambda: QLineEdit("Text"), "search field": lambda: bugos_pages.Zoekveld("Search"),
    "drop-down list": drop_down, "time": lambda: QTimeEdit(QTime(9, 30)),
    "tile": lambda: bugos_widgets.Tegel("lijn:map", "Files", "Your folders", lambda: None),
    "card to choose": card, "card that is chosen": lambda: checked(card()),
    "row": lambda: bugos_shell.Rij("map", "Title", "Line", klikbaar=True),
    "icon and arrow of a row": lambda: bugos_shell.Rij("map", "", klikbaar=True), "entry of a menu": MenuEntry,
    "button of the command bar in Files": command_button,
    "text button": lambda: styled(rustig.tekst_knop("Undo everything"), rustig.stijl()),
    "red text button": lambda: styled(rustig.tekst_knop("Undo everything", rood=True), rustig.stijl()),
    "icon in the title bar": lambda: BarButton("search", "Search"),
}
WITHOUT_WORDS = {"switch", "switch that is on", "slider", "icon in the title bar"}   # as faint as they like
# What BugOS never turns off, so it has no look for that. Turn one of these off, and it needs a rule and a place in KINDS.
NEVER_OFF = {
    "kind",                                                     # a filter button of Files: there or not there
    "TitleSearch", "SearchButton", "TitleTabBar", "teksttab",   # the search field and the tabs of a window
    "plaatje", "plaatjeplus", "stijlplaatje", "themaplaatje",   # pictures to choose from (Appearance, Taskbar)
    "meer", "nav", "navsectie", "kruimel", "groepknop", "statusknop", "zijkeuze",   # moving about in a window
    "zoomknop",                                                 # says how large, and says nothing while there is no picture
    "zoekschakel", "zoekactie", "vorm", "toastknop", "kopieerpil",   # Text Editor's search bar, Photos, Capture
    "spoelknop", "cc", "snelknop", "pil", "pil_hoofd",          # over the film in Videos
    "platteknop",                                               # Stop in Backup
}


def on_and_off(make, keyboard: bool = False) -> tuple[QImage, QImage]:
    """This control in a window, and the same after it is turned off. keyboard: while the keyboard is on it."""
    window = QWidget()
    window.setObjectName("venster")
    window.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    part = make()
    part.setParent(window)
    part.move(10, 10)
    part.resize(part.sizeHint().expandedTo(QSize(20 if isinstance(part, QAbstractButton) and not part.layout() else 180, 20)))
    window.resize(part.width() + 20, part.height() + 20)
    window.show()
    window.activateWindow()
    app.processEvents()
    window.setFocus()
    app.processEvents()
    stop = next((w for w in (part, *part.findChildren(QWidget)) if w.focusPolicy() & Qt.FocusPolicy.TabFocus), None)
    if keyboard and stop is not None:
        stop.setFocus(Qt.FocusReason.ShortcutFocusReason)   # (counts as the keyboard, as Tab does)
        app.processEvents()
    on = window.grab().toImage()
    part.setEnabled(False)
    for _ in range(2):   # (the ring goes when the focus does)
        app.processEvents()
    off = window.grab().toImage()
    for w in (part, *part.findChildren(QWidget)):
        covered.update({type(w).__name__, f"#{w.objectName()}", f"soort {w.property('soort')}"})
    window.close()
    return on, off


def far(one: str, other: str) -> int:
    """The largest step in red, green or blue between two colours."""
    return max(abs(int(one[i:i + 2], 16) - int(other[i:i + 2], 16)) for i in (1, 3, 5))


def buttons_with_a_colour(text: str) -> set[str]:
    """The names of the buttons that this file gives a text colour of their own."""
    rules = re.findall(r'(?:^|[\n}"])\s*([^\n{}"]*QPushButton#\w+[^\n{}]*)\{\{(.*?)\}\}', text, re.S)
    return {n for sel, body in rules if ":" not in sel and re.search(r"(?<![-\w])color:", body) for n in re.findall(r"QPushButton#(\w+)", sel)}


CHOSEN = {"switch": (lambda: Schuif(True), lambda: Schuif(False)), "check box": (KINDS["check box that is on"], KINDS["check box"]),
          "radio button": (KINDS["radio button that is on"], KINDS["radio button"]), "card": (KINDS["card that is chosen"], card),
          "segmented choice": tuple(lambda i=i: Segment(["One", "Two"], i, "Kind") for i in (0, 1)),
          "choices of a row": (choices, lambda: choices("always"))}
covered: set[str] = set()
for name in THEMES:
    set_theme(name)
    k = bugos_ui.K
    page = QColor(k["achter"]).name()
    grey, places = k["text_off"], {surface: k[surface] for surface in ("achter", "vlak", "knop")}
    readable, apart = min(ratio(grey, c) for c in places.values()), min(ratio(grey, k[c]) for c in ("tekst", "tekst2"))
    check(readable >= (4.5 if THEMES[name][2] else 2.6) and apart >= 1.5, f"{name}: the grey of what is off is readable on a page, a card "
          f"and a button ({readable:.1f}:1), and not like the text of what is on ({apart:.1f}:1)")
    same, faint, ring_left = {}, {}, []
    for kind, make in KINDS.items():
        on, off = on_and_off(make)
        clear = {pair: n for pair, n in pairs(on, off).items() if ratio(pair[0], page) >= 3}    # what you see of it when it is on
        stays = sum(n for pair, n in clear.items() if ratio(*pair) < 1.3 and far(*pair) < 40) / sum(clear.values())
        if stays > 1 / 3:   # (the knob of a switch and of a slider is white in both)
            same[kind] = f"{stays:.0%}"
        left = sorted((ratio(b, page) for (_a, b), n in pairs(on, off).items() for _ in range(n)), reverse=True)[12]   # (a word has more pixels)
        if left < (1.3 if kind in WITHOUT_WORDS else 2.5):
            faint[kind] = f"{left:.1f}:1"
        with_ring, without = on_and_off(make, keyboard=True)
        if without != off or (with_ring == on and kind != "entry of a menu"):   # (a menu has no ring, but a line that lights up)
            ring_left.append(kind)
    check(not same, f"{name}: each of {len(KINDS)} kinds of control looks off when it is off"
          + (f": not {same} (how much of it stays the same)" if same else ""))
    check(not faint, f"{name}: you can still read what is off" + (f": not {faint}" if faint else ""))
    check(not ring_left, f"{name}: the ring of the keyboard goes when the control with it is turned off" + (f": not {ring_left}" if ring_left else ""))
    seen = {what: sum(n for (a, b), n in pairs(*(on_and_off(make)[1] for make in both)).items() if ratio(a, b) >= 1.1)
            for what, both in CHOSEN.items()}
    check(min(seen.values()) >= 100, f"{name}: of what is off you still see which one is chosen"
          + (f": not {({w: n for w, n in seen.items() if n < 100})} (pixels)" if min(seen.values()) < 100 else ""))
    # An icon with a colour of its own, white over a film or on a dark pill: Qt made it as light as it was, or white.
    film, white = QColor("#14151A"), bugos_ui.lijn_icoon("terug", "#FFFFFF", 18, gekozen=None)
    clearest = []
    for mode in (QIcon.Mode.Normal, QIcon.Mode.Disabled):
        shot = QImage(24, 24, QImage.Format.Format_RGB32)
        shot.fill(film)
        painter = QPainter(shot)
        white.paint(painter, QRect(3, 3, 18, 18), Qt.AlignmentFlag.AlignCenter, mode)
        painter.end()
        clearest.append(max(ratio(c, film.name()) for c, _ in pairs(shot, shot)))
    check(2.5 <= clearest[1] <= clearest[0] / 2, f"{name}: a white icon over a film is grey when it is off, and still to be seen "
          f"({clearest[0]:.1f}:1 on, {clearest[1]:.1f}:1 off)")

# A new kind of button or field has to join the table above.
CONTROLS = (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit, QTabBar)
kit = {module.__name__: module for module in (bugos_widgets, bugos_pages, bugos_shell, bugos_titlebar, settings_parts, rustig)}
classes = {n for module in kit.values() for n, c in vars(module).items()
           if isinstance(c, type) and c.__module__ == module.__name__ and issubclass(c, CONTROLS)}
missing = sorted(classes - covered - NEVER_OFF)
check(len(classes) >= 10 and not missing, f"every kind of control of BugOS's own ({len(classes)} classes) is in the table" + (f": not {missing}" if missing else ""))
missing, names, kinds, other_grey = [], set(), set(), []
OTHER_GREY = ("#legenda", "#spelermenu", '[bezig="true"]', "#segment")   # a legend, over a film, a Store button that counts, on the grey itself
for path in [*sorted((ROOT / "system_files/usr/lib/bugos/python").glob("*.py")), *sorted((ROOT / "system_files/usr/bin").glob("bugos-*"))]:
    text = path.read_text(encoding="utf-8", errors="replace")
    kinds |= set(re.findall(r'QPushButton\[soort="(\w+)"\]', text))
    other_grey += [f"{sel.strip()} ({path.name})" for sel, body in re.findall(r"([^\n{}]*:disabled) *\{\{(.*?)\}\}", text, re.S)
                   if re.search(r"(?<![-\w])color:(?!.*text_off)", body) and not any(name in sel for name in OTHER_GREY)]
    for button in buttons_with_a_colour(text) - NEVER_OFF:
        names.add(button)
        if f"#{button}" not in covered and (path.stem in kit or path.stem == "bugos_ui" or f"QPushButton#{button}:disabled" not in text):
            missing.append(f"{button} ({path.name})")
check(len(names) >= 5 and not missing, f"every button with a text colour of its own ({', '.join(sorted(names))}) has one for off"
      + (f": not {missing}" if missing else ""))
check(not other_grey, "every rule for off gives the same grey, text_off" + (f": not {other_grey}" if other_grey else ""))
missing = sorted(kinds - {c.removeprefix("soort ") for c in covered})
check(len(kinds) >= 3 and not missing, f"every kind of button in the style sheet ({', '.join(sorted(kinds))}) is in the table" + (f": not {missing}" if missing else ""))

# --- K. The arrow of a drop-down list (B676) --------------------------------------------------------------------------
from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QScrollArea, QStyleOptionComboBox, QTabWidget  # noqa: E402

for name in THEMES:
    set_theme(name)
    arrows, clear, shown = [], [], []
    for letters in (1.0, 1.2, 1.5):   # normal, Large text, and the largest that BugOS goes along with
        bugos_ui.SCHAAL = letters
        app.setStyleSheet(bugos_ui._stijlblad(bugos_ui.K))
        pictures = []
        for text in ("", "A4 (210 x 297 mm)"):
            part = drop_down(text)
            part.resize(120, part.sizeHint().height())
            part.show()
            app.processEvents()
            pictures.append(part.grab().toImage())
            option = QStyleOptionComboBox()
            part.initStyleOption(option)
            part.close()
        place = QRect(120 - 14 - bugos_ui.px(16), 4, bugos_ui.px(16) + 4, part.height() - 8)
        arrows.append(mark_on(pictures[0], pictures[0].pixelColor(20, part.height() // 2).name(), place))
        clear.append(pictures[0].copy(place) == pictures[1].copy(place) and pictures[0] != pictures[1])
        shown.append((option.currentText, part.currentText()))
    check(min(arrows) >= 4.5, f"{name}: a drop-down list has an arrow, also with Large text ({min(arrows):.1f}:1)")
    check(all(clear) and all(cut.endswith("…") and whole == "A4 (210 x 297 mm)" for cut, whole in shown),
          f"{name}: a value that does not fit ends in …, and never lies under the arrow ({[cut for cut, _ in shown]})")
bugos_ui.SCHAAL = 1.0
values = []
for page in (QScrollArea(), QTabWidget()):
    part = drop_down()
    page.setWidget(part) if isinstance(page, QScrollArea) else page.addTab(part, "")
    page.show()
    QTest.wheelEvent(page.windowHandle(), QPointF(part.mapTo(page, part.rect().center())), QPoint(0, -120))
    values.append(part.currentText())
    page.close()
check(values == ["A4", "Letter"], f"the wheel over a list chooses the next value, but on a page that scrolls it is for the page ({values})")

# --- L. The entry of a menu or of an open list that you are on (B691, B692) -------------------------------------------
# Light and dark give it a soft surface. In a contrast theme that surface is (nearly) the page: there it has an outline.
FILM_MENU = "".join(re.findall(r"QMenu#spelermenu[^{}]*\{\{[^{}]*\}\}", (SYSTEM / "usr/bin/bugos-videos").read_text(encoding="utf-8")))
FILM_MENU = FILM_MENU.replace("{{", "{").replace("}}", "}")   # the menus over a film are dark in every theme
check(FILM_MENU.count("{") >= 4, "the look of the menus over a film in Videos is found")


def rows_of(kind: str, at: int) -> tuple[QImage, list[QRect]]:
    """A picture of this menu or of this list when it is open, while you are on this entry, and the places of its entries."""
    icon = bugos_ui.lijn_icoon("map", "tekst2", 16, gekozen=None) if "icons" in kind else QIcon()
    around = styled(QWidget(), FILM_MENU)
    part = QMenu(around) if "menu" in kind else drop_down()
    if isinstance(part, QMenu):
        part.setObjectName("spelermenu" if "film" in kind else "")
        for text in ("Open", "Copy", "Rename"):
            part.addAction(icon, text)
        part.popup(QPoint(0, 0))
        part.setActiveAction(part.actions()[at])
        window, rows = part, [part.actionGeometry(action) for action in part.actions()]
    else:
        part.clear()
        for text in ("Open", "Copy", "Rename"):
            part.addItem(icon, text)
        part.setEditable("type" in kind)
        part.setCurrentIndex(at)
        part.resize(180, 34)
        part.show()
        part.showPopup()
        view = part.view()
        window = view.window()
        rows = [view.visualRect(part.model().index(i, 0)) for i in range(3)]
        rows = [QRect(view.viewport().mapTo(window, r.topLeft()), r.size()) for r in rows]
    app.processEvents()
    picture = window.grab().toImage()
    window.close()
    part.close()
    return picture, rows


def mark(on: QImage, off: QImage, row: QRect, back: str) -> tuple[float, float]:
    """How well the entry that you are on stands out: its surface, and the weakest side of the line around it."""
    sides = []
    for x, y, dx, dy in ((row.center().x(), row.top(), 0, 1), (row.center().x(), row.bottom(), 0, -1),
                         (row.left(), row.center().y(), 1, 0), (row.right(), row.center().y(), -1, 0)):
        spots = [(x + n * dx, y + n * dy) for n in range(2)]
        sides.append(min(ratio(on.pixelColor(*spot).name(), off.pixelColor(*spot).name()) for spot in spots))
    return ratio(pixels(on, row.adjusted(4, 4, -4, -4)).most_common(1)[0][0], back), min(sides)


for name in THEMES:
    set_theme(name)
    soft, line, moved = {}, {}, []
    for kind in ("menu", "menu with icons", "menu over a film", "list", "list with icons", "list to type in"):
        (on, rows), (off, places) = rows_of(kind, 0), rows_of(kind, 1)
        back = pixels(off, places[0].adjusted(4, 4, -4, -4)).most_common(1)[0][0]
        soft[kind], line[kind] = mark(on, off, rows[0], back)
        words = [[(x, y) for y in range(places[0].top() + 4, places[0].bottom() - 3) for x in range(places[0].left() + 4, places[0].right() - 3)
                  if ratio(picture.pixelColor(x, y).name(), back) >= 3] for picture in (on, off)]
        starts = [(min(x for x, _y in spots), min(y for _x, y in spots)) for spots in words]
        if rows != places or max(abs(a - b) for a, b in zip(*starts)) > 1:   # (a colour of its own: the soft edge of a letter can differ)
            moved.append(kind)
    best = line if name in bugos_ui.CONTRAST_THEMES else soft
    least = 4.5 if name in bugos_ui.CONTRAST_THEMES else 1.1
    check(min(best.values()) >= least, f"{name}: you see which entry of a menu or of an open list you are on ("
          + ", ".join(f"{kind} {much:.2f}" for kind, much in best.items()) + f":1, at least {least})")
    check(not moved, f"{name}: nothing in it moves when you are on it" + (f": not {moved}" if moved else ""))
    # The menus of KDE's programs, drawn by Kvantum.
    style, scheme = KDE_STYLES[name]
    kde = QSvgRenderer(str(SYSTEM / f"usr/share/Kvantum/{style}/{style}.svg"))
    card = QColor(bugos_ui.K["vlak"]).name()
    seen = {part: max(ratio(c, card) for c in pixels(drawn(card, (kde, f"{element}-{state}-{side}", 8))))
            for element in ("menuitem", "rmenuitem", "menubaritem", "rmenubaritem") for state in ("focused", "pressed", "toggled")
            for side in ("top", "bottom", "left", "right") for part in (f"{element} {state} {side}",)}
    check(min(seen.values()) >= least, f"{name}, KDE's programs: the same ({min(seen.values()):.2f}:1)")

# --- M. The example text in an empty field (B693) ----------------------------------------------------------------------
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit  # noqa: E402


def field_text(make, typed: bool, on: bool = True) -> float:
    """The contrast of the text in this field: what you typed, or the example of an empty field."""
    window, part, words = QWidget(), make(), "For example the pages 1-3, 5"
    window.setObjectName("venster")
    window.resize(260, 60)
    part.setParent(window)
    part.setGeometry(10, 10, 240, 40)
    part.setPlaceholderText(words)
    if typed:
        (part.setText if isinstance(part, QLineEdit) else part.setPlainText)(words)
    part.setEnabled(on)
    picture = grab(window)
    place = QRect(20, 14, 200, 28)
    return mark_on(picture, pixels(picture, place).most_common(1)[0][0], place)


for name in THEMES:
    set_theme(name)
    seen = {kind: (field_text(make, False), field_text(make, True), field_text(make, False, on=False)) for kind, make in (
        ("a line", QLineEdit), ("a search field", lambda: bugos_pages.Zoekveld("Search")), ("a page", QPlainTextEdit), ("notes", QTextEdit))}
    least = 7 if name in bugos_ui.CONTRAST_THEMES else 4.5
    check(all(example >= least and typed >= 1.1 * example and off >= 2.5 for example, typed, off in seen.values()),
          f"{name}: you can read the example text in an empty field, and it is quieter than what you type (example, typed, example when the "
          f"field is off: {({kind: tuple(round(v, 1) for v in values) for kind, values in seen.items()})})")

# --- N. The chosen row of a list or a sidebar (B696) -------------------------------------------------------------------
# Light and dark give it a soft surface. In a contrast theme that surface is (nearly) the page: there the row has the theme's
# selection colours, and so has what lies on it.
import bugos_files_details  # noqa: E402
import bugos_files_kolommen  # noqa: E402
import bugos_files_onderdelen  # noqa: E402
import bugos_files_tegels  # noqa: E402
import bugos_kiezer_onderdelen  # noqa: E402
import bugos_tasks_kit  # noqa: E402
import bugos_teksteditor_code  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from unittest.mock import MagicMock, patch  # noqa: E402
from bugos_files_links import FILE, FOLDER, KIND_ROL  # noqa: E402
from bugos_files_plekken import PAD_ROL  # noqa: E402
from PySide6.QtGui import QPixmap  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractItemView, QFrame, QListView, QListWidget, QListWidgetItem, QTableWidget, QTableWidgetItem, QTreeView, QTreeWidget, QTreeWidgetItem,
)

APPS = {name: runpy.run_path(str(SYSTEM / f"usr/bin/bugos-{name}"), run_name=name)
        for name in ("muziek", "videos", "pdf", "fotos", "teksteditor", "uitpakken", "quarantaine")}
WORDS = ("Music", "Photos", "Videos")


def sheet_of(window: type) -> str:
    """The style sheet that this window of an app gives itself."""
    me = MagicMock(**{"status_font.return_value.pixelSize.return_value": 12})
    window.thema_veranderd(me)
    return me.setStyleSheet.call_args[0][0]


def sign() -> QIcon:
    return bugos_ui.lijn_icoon("map", "tekst3", 16, gekozen=None)


def listed(name: str, sheet: str = "", kind=QListWidget, columns: int = 1):
    """A list with this name, in the style sheet of its window: three rows with an icon, the first one of a tree with a row under it."""
    view = kind()
    view.setObjectName(name)
    for r, word in enumerate(WORDS):
        if isinstance(view, QListWidget):
            view.addItem(QListWidgetItem(sign(), word))
        elif isinstance(view, QTableWidget):
            view.setRowCount(3)
            view.setColumnCount(1)
            view.setItem(r, 0, QTableWidgetItem(sign(), word))
        elif isinstance(view, QTreeWidget):
            view.setColumnCount(columns)
            view.addTopLevelItem(QTreeWidgetItem([word] + ["3 MB"] * (columns - 1)))
            view.topLevelItem(r).setIcon(0, sign())
    if isinstance(view, QTreeWidget):
        QTreeWidgetItem(view.topLevelItem(0), ["One more"])
    elif isinstance(view, QTreeView):
        rows = QStandardItemModel(view)
        for word in WORDS:
            rows.appendRow(QStandardItem(sign(), word))
        rows.item(0).appendRow(QStandardItem("One more"))
        view.setModel(rows)
    return styled(view, sheet) if sheet else view


def files(view, painter=None):
    """A list of Files or of Open and Save: two folders and a paper."""
    rows = QStandardItemModel(3, 4, view)
    for r, (name, kind) in enumerate((("Music", FOLDER), ("Photos", FOLDER), ("notes.txt", FILE))):
        for c, text in enumerate((name, "3 MB", "Text document", "21-12-2026 14:05")):
            rows.setItem(r, c, QStandardItem(text))
            rows.item(r, c).setData(f"/home/ann/{name}", PAD_ROL)
            rows.item(r, c).setData(kind, KIND_ROL)
    if painter is not None:
        painter.setParent(view)
        view.setItemDelegate(painter)
    view.setModel(rows)
    return view


NO_PICTURES = SimpleNamespace(pixmap=lambda _path: None, heeft_voorbeeld=lambda _path: False, bezig=set())


def pictures(view):
    """As pictures next to each other, not under each other."""
    view.setViewMode(QListView.ViewMode.IconMode)
    return view


def sidebar(sub_pages: bool = False, only_icons: bool = False, extra: bool = False) -> bugos_pages.Zijbalk:
    bar = bugos_pages.Zijbalk()
    for icon, word in zip(("lijn:muziek", "lijn:beeld", "lijn:film"), WORDS):
        bar.voeg_toe(icon, word, word)
        bar.item(bar.count() - 1).setData(bugos_files_onderdelen.EXTRA_ROL, "12 GB" if extra else None)
    if sub_pages:
        bar.voeg_deel("Albums", "Albums", "Music", 0)
        bar.zet_open("" if only_icons else "Music")
        bar.fold(only_icons)
    if extra:
        bar.setItemDelegate(bugos_files_onderdelen.ZijbalkTekenaar(bar))
    return bar


def programs():
    table = bugos_tasks_kit.TmTable({1: "processor"})
    rows = QStandardItemModel(3, 3, table)
    for r, word in enumerate(WORDS):
        for c, text in enumerate((word, "23%", "Running")):
            rows.setItem(r, c, QStandardItem(text))
        rows.item(r, 0).setData("2 processes", bugos_tasks_kit.SUB_ROLE)
        rows.item(r, 1).setData(0.6, bugos_tasks_kit.FRACTION_ROLE)
        rows.item(r, 2).setData("goed", bugos_tasks_kit.DOT_ROLE)
        rows.item(r, 2).setForeground(QColor(bugos_ui.K["tekst2"]))
    rows.item(0, 0).setIcon(sign())
    rows.item(0, 0).appendRow(QStandardItem("One more"))
    table.setModel(rows)
    return styled(table, bugos_tasks_kit.stijl())


def songs():
    model = APPS["muziek"]["NummerModel"]()
    model.rijen = [SimpleNamespace(pad=word, toon_titel=word, toon_artiest="Ann", toon_album="Live", duur=200, nummer=1) for word in WORDS]
    model.huidig = "Videos"     # this one plays: a small loudspeaker before its name
    view = APPS["muziek"]["maak_tabel"](model)
    model.setParent(view)
    return styled(view, sheet_of(APPS["muziek"]["Muziek"]))


def of_music(name: str, kind=QListWidget, columns: int = 1):
    return lambda: listed(name, sheet_of(APPS["muziek"]["Muziek"]), kind, columns)


def albums():
    view = pictures(of_music("albums")())
    view.setItemDelegate(APPS["muziek"]["AlbumTekenaar"]({}, view))
    return view


def videos():
    view = APPS["videos"]["maak_rooster"]("Videos")
    for word in WORDS[:2]:
        view.addItem(QListWidgetItem(word))
        view.item(view.count() - 1).setData(APPS["videos"]["DATA"] + 2, "12 min")
        view.item(view.count() - 1).setData(APPS["videos"]["DATA"] + 3, ("", 720_000, None))
    return view


def photos():
    view = pictures(listed("strook", sheet_of(APPS["fotos"]["Fotos"])))
    for r, colour in enumerate(("#4A7A3A", "#C9A227", "#3A5A9A")):
        photo = QPixmap(48, 48)
        photo.fill(QColor(colour))
        icon = QIcon(photo)
        icon.addPixmap(photo, QIcon.Mode.Selected)
        view.item(r).setText("")
        view.item(r).setIcon(icon)
    return view


def commands():
    view = listed("paletlijst", sheet_of(APPS["teksteditor"]["Teksteditor"]))
    for r, word in enumerate(WORDS):
        view.item(r).setData(Qt.ItemDataRole.UserRole + 1, (word, "Ctrl+Shift+P"))
    bugos_teksteditor_code.PaletRegel.maak(view)
    return view


def apps_to_try():
    with patch.object(bugos_ui, "uitvoeren", lambda _app, window: window):
        window = APPS["quarantaine"]["kiezer"]()
    view = window.lijst
    view.clear()
    for word in WORDS:
        view.addItem(QListWidgetItem(sign(), word))
    view.setParent(None)
    return view


class Sections(QWidget):
    """The sidebar of Music: its buttons say which page is open. folds: a narrow window (True), a wide one again (False)."""

    def __init__(self, *pages: str, folds: tuple[bool, ...] = ()):
        super().__init__()
        me = MagicMock()
        bar = APPS["muziek"]["Muziek"]._maak_zijbalk(me)
        bar.setParent(self)
        self.setStyleSheet(sheet_of(APPS["muziek"]["Muziek"]))
        for on in folds:
            APPS["muziek"]["Muziek"].fold(me, on)
        self.rows = [me.nav[page] for page in pages]


LISTS = {
    "sidebar": sidebar, "sidebar with sub-pages": lambda: sidebar(sub_pages=True), "sidebar of only icons": lambda: sidebar(True, True),
    "places in Files": lambda: sidebar(extra=True), "list to choose from": lambda: listed("keuzelijst"),
    "tree": lambda: listed("", kind=bugos_ui.TreeList), "table": lambda: listed("", kind=QTableWidget),
    "files as tiles": lambda: pictures(files(QListView(), bugos_files_tegels.TegelTekenaar(NO_PICTURES, {}, {}))),
    "files in columns": lambda: files(QListView(), bugos_files_kolommen.RijTekenaar(NO_PICTURES)),
    "files in a list": lambda: files(bugos_files_details.Details()),
    "files in Open and Save": lambda: files(QListView(), bugos_kiezer_onderdelen.RijTekenaar(
        NO_PICTURES, {}, lambda index: (index.data(KIND_ROL) == FOLDER, 3_000_000, 1_766_000_000))),
    "programs in Task Manager": programs, "commands in Text Editor": commands,
    "files in Text Editor": lambda: listed("boom", sheet_of(APPS["teksteditor"]["Teksteditor"]), bugos_teksteditor_code.Boom),
    "songs": songs, "albums": albums, "playlists in the sidebar": of_music("zijlijsten"), "playlists": of_music("lijsten"),
    "artists": of_music("artiesten"), "play queue": of_music("wachtrij"),
    "radio stations": of_music("zenders", APPS["muziek"]["StationTree"], 2),
    "pages of Music": lambda: Sections("nummers", "radio"), "pages of Music as icons": lambda: Sections("lijsten", "radio", folds=(True,)),
    "Playlists in the sidebar of Music": lambda: Sections("lijsten", "radio", folds=(True, False)),
    "videos": videos, "photos at the bottom": photos,
    "contents of a PDF": lambda: listed("inhoud", sheet_of(APPS["pdf"]["PdfLezer"]), bugos_ui.Tree),
    "files in an archive": lambda: listed("lijst", sheet_of(APPS["uitpakken"]["Uitpakken"]), lambda: APPS["uitpakken"]["Lijst"](MagicMock()), 3),
    "apps in Quarantine": apps_to_try,
}
# Each row of these has one surface that goes from end to end. (Qt gives the arrow in front of a row one of its own.)
TREES = {"tree", "files in a list", "programs in Task Manager", "files in Text Editor", "songs", "radio stations", "contents of a PDF",
         "files in an archive"}
# These have no ring on the row that you are on.
NO_RING = {
    "table",                                                            # (BugOS has none: a frame around it, for another program)
    "albums",                                                           # (a line around the chosen one, which goes along with the keyboard)
    "commands in Text Editor",                                          # (the keyboard stays in the field above it)
}
# What shows the chosen one in another way.
OTHER_LISTS = {
    "#paginas",      # the pages of a PDF: a line in the accent colour around the picture
    "_OpenRow",      # an open drop-down list: see L
    "PaneelRij",     # the playlist next to a film, dark in every theme: the one that plays says so
}
listed_here: set[str] = set()


def chosen_rows(make) -> tuple[list[QImage], list[QRect], QImage]:
    """Pictures of this list with its first and with its last row chosen, where those two rows are, and the first picture with the
    keyboard on the list."""
    window = QWidget()
    window.setObjectName("venster")
    window.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    window.resize(560, 300)
    view = make()
    view.setParent(window)
    view.setGeometry(10, 10, 540, 280)
    window.show()
    window.activateWindow()
    shots, places = [], []
    for last in (False, True):
        if isinstance(view, Sections):
            for button in view.rows:
                button.setChecked(button is view.rows[-1 if last else 0])
            stop, button = view.rows[0], view.rows[-1 if last else 0]
            row = QRect(button.mapTo(window, QPoint(0, 0)), button.size())
            listed_here.add(f"#{stop.objectName()}")
        else:
            index = view.model().index(view.model().rowCount() - 1 if last else 0, 0)
            view.setCurrentIndex(index)
            app.processEvents()
            stop, row = view, view.visualRect(index)
            if isinstance(view, QTreeView):
                row = QRect(0, row.top(), view.viewport().width(), row.height())
            row.translate(view.viewport().mapTo(window, QPoint(0, 0)))
            listed_here.update({f"#{view.objectName()}", type(view.itemDelegateForIndex(index)).__name__, type(view).__name__})
        window.setFocus()
        app.processEvents()
        shots.append(window.grab().toImage())
        places.append(row)
        if not last:
            stop.setFocus(Qt.FocusReason.ShortcutFocusReason)   # (counts as the keyboard, as Tab does)
            app.processEvents()
            ring = window.grab().toImage()
    window.close()
    return shots, places, ring


def pieces(picture: QImage, row: QRect, back: str, least: float) -> list[QRect]:
    """What is drawn on this row, from left to right: an icon, a word, a number."""
    inside = row.adjusted(4, 3, -4, -3)
    found: list[QRect] = []
    for x in range(inside.left(), inside.right() + 1):
        if any(ratio(colour, back) >= least for colour in pixels(picture, QRect(x, inside.top(), 1, inside.height()))):
            if found and x - found[-1].right() <= 7:
                found[-1].setRight(x)
            else:
                found.append(QRect(x, inside.top(), 1, inside.height()))
    return found


def on_own_paper(on: QImage, off: QImage, area: QRect, back: str, least: float) -> int:
    """How many pixels of an icon you see as well as before, because the icon has a sheet of its own in the colour of the list (a paper):
    the sheet does not change when the row is chosen, and the lines and letters are on that and not on the surface of the row."""
    under, area = QColor(back).rgb(), area & on.rect()
    clear = {}
    count = 0
    for y in range(area.top(), area.bottom() + 1):
        for x in range(area.left(), area.right() + 1):
            ink = on.pixel(x, y)
            if ink == under or ink != off.pixel(x, y):
                continue
            if ink not in clear:
                clear[ink] = ratio(QColor(ink).name(), back) >= least
            count += clear[ink] and any(on.valid(i, j) and on.pixel(i, j) == under
                                        for i, j in ((x - 3, y), (x + 3, y), (x, y - 3), (x, y + 3)))
    return count


# The measure itself: a line on a sheet of its own counts, the same line right on the surface of the row does not.
_off, _on = (QImage(40, 40, QImage.Format.Format_RGB32) for _ in range(2))
_off.fill(QColor("#1a1b1f"))
_on.fill(QColor("#3c3d44"))
for _picture in (_off, _on):
    for _x in range(4, 16):
        for _y in range(4, 36):
            _picture.setPixelColor(_x, _y, QColor("#65676d" if _x == 10 else "#1a1b1f"))
    for _y in range(4, 36):
        _picture.setPixelColor(30, _y, QColor("#65676d"))
_two = [on_own_paper(_on, _off, _area, "#1a1b1f", 2.5) for _area in (QRect(0, 0, 20, 40), QRect(24, 0, 16, 40))]
check(_two == [32, 0], f"the measure: lines on a sheet of their own are clear, lines right on the surface are not counted ({_two})")

for name in THEMES:
    set_theme(name)
    strong = name in bugos_ui.CONTRAST_THEMES
    seen, lost, no_ring, loose, corners = {}, [], [], [], []
    for kind, make in LISTS.items():
        (first, last), rows, ring = chosen_rows(make)
        for on, off, row in ((first, last, rows[0]), (last, first, rows[1])):
            back, surface = (pixels(shot, row.adjusted(4, 4, -4, -4)).most_common(1)[0][0] for shot in (off, on))
            # What differs between chosen and not chosen: a surface, or a line around it (2 px wide, that is 4).
            differs = sum(n for (a, b), n in pairs(on.copy(row), off.copy(row)).items() if a != b and ratio(a, b) >= (4.5 if strong else 1.05))
            seen[kind] = min(seen.get(kind, 99), round(differs / (row.width() + row.height()), 1))
            if kind == "videos":
                row = row.adjusted(0, 145, 0, 0)    # (a picture has colours of its own: only the words under it)
            least = 3 if strong else 2
            for piece in pieces(off, row, back, least + 0.5):
                clear, was = (sum(n for colour, n in pixels(shot, piece.adjusted(-3, 0, 3, 0)).items() if ratio(colour, under) >= limit)
                              for shot, under, limit in ((on, surface, least), (off, back, least + 0.5)))
                if clear < was / 2:
                    clear += on_own_paper(on, off, piece.adjusted(-3, 0, 3, 0), back, least + 0.5)
                if clear < was / 3:
                    lost.append(f"{kind}, {piece.left() - row.left()} to {piece.right() - row.left()} px")
        around = rows[0].adjusted(-6, -6, 6, 6) & first.rect()
        on_it = clear_change(ring.copy(around), first.copy(around))
        if kind not in NO_RING and on_it < 1.8 * (rows[0].width() + rows[0].height()):
            no_ring.append(kind)
        if kind not in NO_RING and clear_change(ring, first) - on_it > 60:
            loose.append(kind)
        front = pixels(first, QRect(rows[0].topLeft(), QSize(24, rows[0].height())))
        surface = pixels(first, rows[0]).most_common(1)[0][0]
        corner = QRect(rows[0].topLeft(), QSize(2, 2))
        # (A few red pixels are the edge of an icon on the red surface.)
        if kind in TREES and (first.copy(corner) != last.copy(corner)
                              or not strong and any(n > 24 and is_red(QColor(colour)) and ratio(colour, surface) > 1.5
                                                    for colour, n in front.items())):
            corners.append(kind)
    if not strong:
        del seen["Playlists in the sidebar of Music"]   # (a small heading: its words get darker)
    weak = {kind: much for kind, much in seen.items() if much < 1.5}
    check(not weak, f"{name}: you see which row is chosen in each of {len(seen)} kinds of list" + (f": not {weak}" if weak else ""))
    check(not lost, f"{name}: you can read the words, icons and numbers on it" + (f": not {lost}" if lost else ""))
    check(not no_ring, f"{name}: with the keyboard you see a ring on it" + (f": not {no_ring}" if no_ring else ""))
    check(not loose, f"{name}: and not around the list" + (f": {loose}" if loose else ""))
    check(not corners, f"{name}: the surface of a chosen row has round ends, with no other one in front of it (B710)" +
          (f": not {corners}" if corners else ""))

check(bugos_ui._SURFACES <= set(bugos_ui.K), "the names of the surfaces are colours of the palette (row_colors)")
# A new list with a look of its own has to join the table above.
looks: dict[str, str] = {}
for path in [*sorted((ROOT / "system_files/usr/lib/bugos/python").glob("*.py")), *sorted((ROOT / "system_files/usr/bin").glob("bugos-*"))]:
    text = path.read_text(encoding="utf-8", errors="replace")
    looks.update({look: path.name for look in [f"#{n}" for n in re.findall(r"(?<!QMenu)#(\w+)::item:selected", text)]
                  + re.findall(r"class (\w+)\(QStyledItemDelegate\)", text)})
missing = sorted(f"{look} ({where})" for look, where in looks.items() if look not in listed_here | OTHER_LISTS)
check(len(looks) >= 20 and not missing, f"every list with a look of its own ({len(looks)} rules and painters) is in the table"
      + (f": not {missing}" if missing else ""))

# --- O. A small choice that is on: a tool, a view, an option (B701) ----------------------------------------------------
# Light and dark give it a soft surface or another colour. In a contrast theme those are (nearly) what the other choices have: there it
# has the theme's selection colours, as a chosen row has (N), or a line that the others do not have.
import bugos_rustig  # noqa: E402
import bugos_settings_contrast  # noqa: E402
import bugos_settings_scherm  # noqa: E402
import bugos_settings_taakbalk  # noqa: E402
import bugos_titlebar  # noqa: E402
from PySide6.QtGui import QCursor  # noqa: E402

APPS["knip"] = runpy.run_path(str(SYSTEM / "usr/bin/bugos-knip"), run_name="knip")
QCursor.setPos(3000, 3000)      # (a title bar button under the mouse looks pointed at)


def on_off(name: str, sheet: str) -> QPushButton:
    """A button with this name that can be on, for a rule in this style sheet."""
    button = QPushButton("Text")
    button.setObjectName(name)
    button.setCheckable(True)
    button.sheet = sheet
    return button


def wallpaper() -> QPushButton:
    button = on_off("plaatje", settings_parts.stijl())
    bugos_ui.ring_around(button, 12)
    return button


def out_of(bar: QWidget, button: QPushButton, sheet: str) -> QPushButton:
    """This button without the bar that it comes from, and the style sheet of its window."""
    button.setParent(None)
    button.sheet = sheet
    return button


def search_option(name: str) -> QPushButton:
    bar = APPS["teksteditor"]["Zoekbalk"](MagicMock())
    return out_of(bar, getattr(bar, name), bar.styleSheet())


def crop_shape() -> QPushButton:
    me = MagicMock()
    bar = APPS["fotos"]["Fotos"]._make_crop_bar(me)
    return out_of(bar, me.crop_shapes["4:3"], sheet_of(APPS["fotos"]["Fotos"]))


def pdf_part_of_sidebar() -> QPushButton:
    me = MagicMock(inhoud_model=QStandardItemModel(), **{"doc.pageCount.return_value": 1})
    bar = APPS["pdf"]["Blad"]._maak_zijbalk(me)
    return out_of(bar, me.k_inhoud, sheet_of(APPS["pdf"]["PdfLezer"]))


def pdf_tool() -> QPushButton:
    bar = APPS["pdf"]["Bewerkbalk"](MagicMock())
    return out_of(bar, bar.knoppen["text"], sheet_of(APPS["pdf"]["PdfLezer"]))


def signature(drawn=None) -> QPushButton:
    button = APPS["pdf"]["HandtekeningVak"](SimpleNamespace(handtekening=drawn))
    button.setMinimumWidth(230)
    button.sheet = sheet_of(APPS["pdf"]["PdfLezer"])
    return button


def capture_tool() -> QPushButton:
    button = APPS["knip"]["tool_button"]("pen", "potlood", "Pen", "P")
    button.sheet = APPS["knip"]["bewerker_stijl"]()
    return button


def bar_button(kind: str) -> bugos_titlebar.BarButton:
    button = bugos_titlebar.BarButton("search", "Text", kind)
    button.setCheckable(True)
    return button


class Tab(bugos_titlebar.TitleTabBar):
    """The first of two tabs in a title bar."""

    def __init__(self) -> None:
        super().__init__()
        for text in ("Two.txt", "Three.txt"):
            self.addTab(text)

    def setChecked(self, on: bool) -> None:  # noqa: N802
        self.setCurrentIndex(0 if on else 1)


def in_player(name: str) -> QPushButton:
    """Shuffle, repeat or the play queue, from the bar at the bottom of Music."""
    music, me = APPS["muziek"]["Muziek"], MagicMock(nav={}, radio=None)
    me.bar = music._maak_spelerbalk(me)
    button = me.nav[name] if name in me.nav else getattr(me, name)
    button.sheet = sheet_of(music)

    def follow(on: bool) -> None:
        me.wachtrij.shuffle, me.wachtrij.herhaal = on, "alles" if on else "uit"
        music.toon(me, "wachtrij" if on else "nummers")
        music._knoppen_bij(me)
    button.toggled.connect(follow)
    follow(False)
    return button


def filter_button():
    """One of All, Archives, Programs, ... above the files."""
    import bugos_files_find
    button = bugos_files_find.KindBar().buttons["archives"]
    button.sheet = bugos_files_find.style()
    button.setText("Archives  3")
    return button


def preview_button():
    """Preview, at the right of the command bar in Files."""
    import bugos_files_bar
    button = bugos_files_bar.CommandButton("voorbeeldvenster", "Preview")
    button.sheet = bugos_files_bar.style()
    button.setCheckable(True)
    return button


SWITCHES = {
    "Match case in Text Editor": lambda: search_option("hoofdletters"),
    "Wrap around in Text Editor": lambda: search_option("teruglopen"),
    "shape of Crop in Photos": crop_shape, "tool of the PDF reader": pdf_tool, "signature in the PDF reader": signature,
    "your own signature": lambda: signature(([[(0.0, 1.0), (0.3, 0.0), (0.6, 1.0), (1.0, 0.0)]], 3.0)),     # (dark ink: B713)
    "Contents of the PDF reader": pdf_part_of_sidebar, "tool of Capture": capture_tool,
    "view of Files": lambda: bar_button("action"), "open menu in a title bar": lambda: bar_button("menu"),
    "open tab in a title bar": Tab, "filter button of Files": filter_button, "Preview in Files": preview_button,
    "Shuffle in Music": lambda: in_player("k_shuffle"), "Repeat in Music": lambda: in_player("k_herhaal"),
    "Play queue in Music": lambda: in_player("wachtrij"),
    "background": wallpaper, "card": KINDS["card to choose"], "light or dark": lambda: bugos_settings_scherm.ThemaPlaatje("licht", "Light"),
    "shape of the taskbar": lambda: bugos_settings_taakbalk.StijlPlaatje("dock", "Dock"),
    "contrast theme": lambda: bugos_settings_contrast.ContrastPreview("desert"),
}
# What shows that it is on in another way.
OTHER_SWITCHES = {
    "#nav", "#navsectie",       # the sidebar of Music: see N
    "#segment", "Schuif",       # a segmented choice and a switch: see G
    "#keus", "#teksttab", "StreepKnop",     # a line under the word
    "#appmenu",                 # the menu itself is open
}
on_here: set[str] = set()


def switched(make, on: bool, keyboard: bool = False) -> tuple[QImage, QRect]:
    """A picture of this button in a window, and where it is."""
    window = QWidget()
    window.setObjectName("venster")
    window.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    button = make()
    button.setParent(window)
    window.setStyleSheet(getattr(button, "sheet", ""))
    button.setChecked(on)
    button.move(10, 10)
    button.resize((button.layout() or button).sizeHint().expandedTo(QSize(26, 20)))
    window.resize(button.width() + 20, button.height() + 20)
    window.show()
    window.activateWindow()
    window.setFocus()
    app.processEvents()
    if keyboard:
        button.setFocus(Qt.FocusReason.ShortcutFocusReason)     # (counts as the keyboard, as Tab does)
        app.processEvents()
    picture, place = window.grab().toImage(), button.geometry()
    if isinstance(button, QTabBar):
        place = button.tabRect(0).translated(button.pos())
    on_here.update({f"#{button.objectName()}", type(button).__name__, *(str(p, "ascii") for p in button.dynamicPropertyNames())})
    button.setParent(None)
    window.close()
    return picture, place


for name in THEMES:
    set_theme(name)
    strong = name in bugos_ui.CONTRAST_THEMES
    seen, words, no_ring = {}, {}, []
    for kind, make in SWITCHES.items():
        (on, place), (off, place_off) = switched(make, True), switched(make, False)
        size = place.width() + place.height()
        clear = sum(n for (a, b), n in pairs(on, off).items() if a != b and ratio(a, b) >= (4.5 if strong else 1.05))
        seen[kind] = round(clear / size, 1)
        if kind not in ("background", "light or dark", "shape of the taskbar", "contrast theme"):   # (these are pictures)
            back = pixels(on, place.adjusted(4, 4, -4, -4)).most_common(1)[0][0]
            words[kind] = round(max(ratio(colour, back) for colour in pixels(on, place.adjusted(6, 6, -6, -6))), 1)
        for state, plain, before in ((True, on, place), (False, off, place_off)):
            ring, there = switched(make, state, keyboard=True)
            if make().focusPolicy() & Qt.FocusPolicy.TabFocus and (there != before or clear_change(ring, plain) < 2.4 * size):
                no_ring.append(f"{kind}, {'on' if state else 'off'}")
    if strong:      # (a dark terminal in Desert, a light one in the others)
        own = bugos_ui.thema_kleuren(not bugos_ui.contrast_is_dark(name), False)
        bar = bugos_titlebar.TitleBar()
        bar.set_palette(own)
        menu = bugos_titlebar.BarButton("menu", "Menu", "menu", bar)
        menu.set_lit(True)
        tile, ink = (c.name() for c in menu.colours())
        check(ratio(tile, own["achter"]) >= 4.5 and ratio(ink, tile) >= 6.5,
              f"{name}: also in a title bar with other colours ({ratio(tile, own['achter']):.1f}:1, {ratio(ink, tile):.1f}:1)")
    weak = {kind: much for kind, much in seen.items() if much < (1.5 if strong else 0.5)}
    check(not weak, f"{name}: you see which one is on in each of {len(seen)} small choices" + (f": not {weak}" if weak else ""))
    pale = {kind: much for kind, much in words.items() if much < (6.5 if strong else 3)}
    check(not pale, f"{name}: you can read what is on it" + (f": not {pale}" if pale else ""))
    check(not no_ring, f"{name}: with the keyboard you see a ring on it" + (f": not {no_ring}" if no_ring else ""))

# A new one with a look of its own has to join the table above.
looks = {}
for path in [*sorted((ROOT / "system_files/usr/lib/bugos/python").glob("*.py")), *sorted((ROOT / "system_files/usr/bin").glob("bugos-*"))]:
    text = path.read_text(encoding="utf-8", errors="replace")
    looks.update({look: path.name for look in [f"#{n}" for n in re.findall(r"#(\w+)(?:\[[^]]*\])?(?: QPushButton)?:checked", text)]
                  + re.findall(r'\[(\w+)="true"\]:checked', text)
                  + [n for n, body in re.findall(r"^class (\w+)\(.*?:\n(.*?)(?=^\S|\Z)", text, re.M | re.S) if "self.setCheckable(True)" in body]})
missing = sorted(f"{look} ({where})" for look, where in looks.items() if look not in on_here | OTHER_SWITCHES)
check(len(looks) >= 15 and not missing, f"every button that can be on, with a look of its own ({len(looks)}), is in the table"
      + (f": not {missing}" if missing else ""))

# --- P. Text that you select, and words that Find or Compare points out (B719) ----------------------------------------
# A field with colours of its own for that: the soft colour of light and dark is a bright one in a contrast theme (letters of the page on
# it cannot be read), and a tint can hardly be seen there.
import bugos_files_venster  # noqa: E402
import bugos_teksteditor_vergelijk  # noqa: E402

EDITOR, READER = APPS["teksteditor"]["Teksteditor"], APPS["pdf"]["PdfLezer"]


def text_field(kind: type, name: str = "", sheet: str = ""):
    part = kind()
    part.setObjectName(name)
    return styled(part, sheet)


def path_field() -> QLineEdit:
    me = MagicMock()
    bugos_files_venster.Bestanden.stijl_pad_invoer(me)
    return text_field(QLineEdit, "pad_invoer", me.pad_invoer.setStyleSheet.call_args[0][0])


def page_number() -> QLineEdit:
    part = text_field(QLineEdit, "paginaveld")
    part.pill = text_field(QFrame, "balk", sheet_of(READER))        # (it has no surface of its own: white letters on the dark bar)
    part.setParent(part.pill)
    return part


FIELDS = {
    "field": lambda: text_field(QLineEdit), "large field": lambda: text_field(QPlainTextEdit), "text with a layout": lambda: text_field(QTextEdit),
    "Text Editor": lambda: styled(APPS["teksteditor"]["Blad"](), sheet_of(EDITOR)),
    "Compare in Text Editor": lambda: styled(bugos_teksteditor_vergelijk.Vak("rechts"), sheet_of(EDITOR)),
    "search field in a title bar": lambda: bugos_titlebar.TitleSearch("Search"), "path in Files": path_field, "page number of a PDF": page_number,
}


def select(part) -> None:
    if isinstance(part, QLineEdit):
        part.setSelection(4, 3)
        return
    cursor = part.textCursor()
    cursor.setPosition(4)
    cursor.setPosition(7, cursor.MoveMode.KeepAnchor)
    part.setTextCursor(cursor)


def selected_by_find(part) -> None:
    select(part)
    part.clearFocus()       # (the keyboard is in the field of Find then)


def found(part) -> None:
    me = MagicMock(_slow=None)
    me._patroon.return_value = (re.compile("HHH"), None)
    me._treffers.return_value = (None, "", [], [(4, 7)])
    EDITOR._markeer(me, part)


def changed(part) -> None:
    part.zet(["one HHH two"], {0}, lambda _nr: [(4, 7)])


def new_line(part) -> QRect:
    part.zet(["one HHH two"], {0}, lambda _nr: [])
    row = part._blok_vak(part.document().firstBlock()).toRect()
    return QRect(part.nummers.x(), row.top() + 2, part.nummers.width(), row.height() - 4)       # (of its number)


MARKS = {**{f"selected in {what}": (make, select) for what, make in FIELDS.items()},
         "the place where Find is": (FIELDS["Text Editor"], selected_by_find), "found by Find": (FIELDS["Text Editor"], found),
         "changed, in Compare": (FIELDS["Compare in Text Editor"], changed), "number of a new line": (FIELDS["Compare in Text Editor"], new_line)}


def place_of(part, at: int) -> QRect:
    """Where the cursor stands in its window, in front of this letter."""
    if isinstance(part, QLineEdit):
        part.setCursorPosition(at)
        return part.cursorRect().translated(part.pos() if part.parentWidget() else QPoint())
    cursor = part.textCursor()
    cursor.setPosition(at)
    part.setTextCursor(cursor)
    return part.cursorRect().translated(part.viewport().pos())


def marked(part, how) -> tuple[str, str, float]:
    """The surface that HHH gets in 'one HHH two', the one it had, and the contrast of its letters with the new one."""
    window = part.window()
    for each in (part, window):
        each.resize(260, 80)
    if isinstance(part, bugos_teksteditor_vergelijk.Vak):
        part.zet(["one HHH two"], set(), lambda _nr: [])
    else:
        (part.setText if isinstance(part, QLineEdit) else part.setPlainText)("one HHH two")
    window.show()
    app.processEvents()
    start, end = place_of(part, 4), place_of(part, 7)
    word = QRect(QPoint(start.center().x() + 2, start.top() + 2), QPoint(end.center().x() - 3, end.bottom() - 2))
    before = window.grab().toImage()
    place = how(part) or word
    app.processEvents()
    after = window.grab().toImage()
    window.close()
    was, now = (pixels(picture, place).most_common(1)[0][0] for picture in (before, after))
    return now, was, max(ratio(colour, now) for colour in pixels(after, place))


for name in THEMES:
    set_theme(name)
    strong = name in bugos_ui.CONTRAST_THEMES
    seen = {what: marked(make(), how) for what, (make, how) in MARKS.items()}
    # (White on the red of a selection is 4.0:1 in the dark themes.)
    pale = {what: f"{clear:.1f}:1" for what, (_now, _was, clear) in seen.items() if clear < (7 if strong else 3.9)}
    check(not pale, f"{name}: you can read the text that you select in {len(FIELDS)} kinds of field, and what Find and Compare point out"
          + (f": not {pale}" if pale else ""))
    weak = {what: f"{ratio(now, was):.1f}:1" for what, (now, was, _clear) in seen.items() if ratio(now, was) < (3 if strong else 1.1)}
    check(not weak, f"{name}: and you see where it is" + (f": not {weak}" if weak else ""))
    here, others = (QColor(seen[what][0]) for what in ("the place where Find is", "found by Find"))
    apart = max(abs(one - other) for one, other in zip(here.getRgb(), others.getRgb()))
    check(apart >= (60 if strong else 30), f"{name}: the place where Find is has another colour than the other places ({here.name()}, {others.name()})")

# A new field with a colour of its own for selected text has to join the table above.
looks = {}
for path in [*sorted((ROOT / "system_files/usr/lib/bugos/python").glob("*.py")), *sorted((ROOT / "system_files/usr/bin").glob("bugos-*"))]:
    text = path.read_text(encoding="utf-8", errors="replace")
    looks.update({field: path.name for field, body in re.findall(r"#(\w+) \{\{((?:(?!\}\}).)*)", text, re.S)
                  if re.search(r"selection-background-color: (?!transparent)|selection_css\(", body)})
missing = sorted(f"#{field} ({where})" for field, where in looks.items() if field not in {make().objectName() for make in FIELDS.values()})
check(len(looks) >= 3 and not missing, f"every field with a colour of its own for selected text ({', '.join(sorted(looks))}) is in the table"
      + (f": not {missing}" if missing else ""))

# --- Q. The icon and the words of a button (B687) ----------------------------------------------------------------
from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtGui import QEnterEvent, QMouseEvent, QRegion  # noqa: E402

STATES = ("at rest", "pointed at", "pressed", "off")


def icon_and_words(make, state: str) -> tuple[str, str]:
    """The colours of this button's icon and of its words. The icon is large here, so that a line of it has its full colour."""
    button = make()
    button.setIconSize(QSize(54, 54))
    button.resize(button.sizeHint())
    button.setEnabled(state != "off")
    button.setDown(state == "pressed")
    button.show()
    if state == "pointed at":
        middle = QPointF(button.rect().center())
        for kind in (QEvent.Type.Enter, QEvent.Type.MouseMove):
            button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse)
            app.sendEvent(button, QEnterEvent(middle, middle, middle) if kind == QEvent.Type.Enter else
                          QMouseEvent(kind, middle, middle, Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    paper = QPixmap(button.size())
    paper.fill(QColor(bugos_ui.K["achter"]))
    button.render(paper, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    picture, side = paper.toImage(), button.iconSize().width()
    inside = QRect(16, 5, picture.width() - 32, picture.height() - 10)      # (without its edge)
    back = pixels(picture, inside).most_common(1)[0][0]
    first = next(x for x in range(inside.left(), inside.right())
                 if any(far(picture.pixelColor(x, y).name(), back) > 40 for y in range(inside.top(), inside.bottom())))
    parts = (QRect(first, inside.top(), side, inside.height()), QRect(QPoint(first + side, inside.top()), inside.bottomRight()))
    icon, words = (next(c for c, _times in pixels(picture, part).most_common() if c != back) for part in parts)
    return icon, words


for name in THEMES:
    set_theme(name)
    seen = {(kind, state): icon_and_words(lambda kind=kind: Knop("Hill", kind, "lijn:plus"), state)
            for kind in ("stil", "gewoon", "rand", "hoofd") for state in STATES}
    other = {f"{kind}, {state}": f"{icon} next to {words}" for (kind, state), (icon, words) in seen.items() if far(icon, words) > 8}
    check(not other, f"{name}: the icon of a button has the colour of its words (4 kinds of button: {', '.join(STATES)})"
          + (f": not {other}" if other else ""))
    if name not in bugos_ui.CONTRAST_THEMES:       # (there every word is as clear as it can be)
        check(seen["stil", "at rest"] != seen["stil", "pointed at"], f"{name}: a quiet button is clearer while you point at it")

print()
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
