#!/usr/bin/env python3
"""Test of the BugOS colours (KLEUREN and ZWART in bugos_ui.py) and of what is made from them.

  - contrast (WCAG): text, links, status colours and the red buttons on every surface they sit on, in light, dark and
    true black (OLED); the "off" switch track 3:1;
  - dark is built for OLED: a near-black base, clear steps up (base -> card -> hover; button -> hover -> pressed), no
    blue cast in the greys, and true black really is #000000;
  - every generated part has the true-black variant with pure black: the KDE colour scheme BugOSBlack, the Kvantum
    style, the title bar, the terminal, Windows programs and the QML menus (Design.qml); dark tooltips are dark;
  - the BugOS apps: BUGOS_THEMA=zwart gives pure black, the system's BugOSBlack counts as dark, and zet_thema() can
    switch true black on and off while an app is open;
  - Settings > Appearance has the true-black switch, and it calls bugos-theme.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_palette.py
"""

from __future__ import annotations

import configparser
import os
import re
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
sys.path.insert(0, str(ROOT / "tools" / "design"))
sys.path.insert(0, str(SYSTEM / "usr/lib/bugos/python"))

from tokens import THEMA_NAMEN, kleuren_voor  # noqa: E402

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


def rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def lum(h: str) -> float:
    def lin(v: int) -> float:
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


# ============================================================================================ contrast
for thema in THEMA_NAMEN:
    k = kleuren_voor(thema)
    pairs = [(t, s, 4.5) for t in ("tekst", "tekst2") for s in ("achter", "vlak", "vlak_hover", "knop", "knop_hover")]
    # (tekst3 is for a page and a card, not for a button. WCAG does not count what is off, text_off: tools/test_contrast_themes.py)
    pairs += [("tekst3", s, 4.5) for s in ("achter", "vlak", "vlak_hover")]
    pairs += [("tekst", "knop_druk", 4.5), ("tekst", "accent_zacht", 4.5), ("accent_gekozen", "accent_zacht", 4.5),
              ("accent_tekst", "knop_hoofd", 4.5), ("accent_tekst", "knop_hoofd_hover", 4.5),
              ("accent_tekst", "knop_hoofd_druk", 4.5), ("schuif_uit", "vlak", 3.0),
              ("goed", "goed_zacht", 4.5), ("let_op", "let_op_zacht", 4.5), ("fout", "fout_zacht", 4.5),
              ("accent", "achter", 4.5 if thema != "licht" else 4.0)]
    pairs += [(s, "vlak", 4.5) for s in ("goed", "let_op", "fout")]
    low = [(a, b, round(contrast(k[a], k[b]), 2)) for a, b, m in pairs if contrast(k[a], k[b]) < m]
    check(not low, f"{thema}: text, links, status colours and red buttons reach WCAG AA on their surfaces {low}")

# You also have to see where things are: the chosen row, the edge of a button, a card, a folder. (Until 2026-12 a chosen row was 1.06:1
# on the page in light, an outline 1.4:1 and a folder 1.4:1.) The contrast themes have outlines of their own.
SEE = [("tekst2", "achter", 7), ("tekst2", "vlak", 7), ("tekst3", "achter", 5.5), ("tekst3", "vlak", 5.5),       # quiet text
       ("rand_sterk", "achter", 3), ("rand_sterk", "vlak", 3), ("schuif_uit", "achter", 3),                      # what you can click
       ("rand", "achter", 1.4), ("rand", "vlak", 1.5),                                                           # a card, a line
       ("vlak", "achter", 1.12),
       ("knop", "achter", 1.2), ("knop", "vlak", 1.3), ("knop_hover", "achter", 1.35), ("knop_hover", "knop", 1.12),   # chosen, under the mouse
       ("knop_druk", "knop_hover", 1.15), ("text_off", "vlak", 3),
       ("map_achter", "achter", 3), ("map_voor", "achter", 2.6), ("map_teken", "map_voor", 3)]                   # a folder and its sign
for thema in ("licht", "donker", "zwart"):
    k = kleuren_voor(thema)
    low = [(a, b, round(contrast(k[a], k[b]), 2), m) for a, b, m in SEE if contrast(k[a], k[b]) < m]
    check(not low, f"{thema}: you see what is chosen, where a button and a card end, and the folders {low}")
    check(contrast(k["text_off"], k["achter"]) < contrast(k["tekst3"], k["achter"]) / 1.4, f"{thema}: and what is off still looks off")

# ============================================================================================ built for OLED
for thema in ("donker", "zwart"):
    k = kleuren_voor(thema)
    check(lum(k["achter"]) < 0.004, f"{thema}: the base is (near) black ({k['achter']})")
    steps = [k["achter"], k["vlak"], k["vlak_hover"]]
    check(all(lum(a) < lum(b) for a, b in zip(steps, steps[1:])) and contrast(k["vlak"], k["achter"]) >= 1.08,
          f"{thema}: clear elevation, base < card < hover ({steps}, card/base {contrast(k['vlak'], k['achter']):.2f})")
    knoppen = [k["knop"], k["knop_hover"], k["knop_druk"]]
    check(all(lum(a) < lum(b) for a, b in zip(knoppen, knoppen[1:])),
          f"{thema}: buttons: rest < hover < pressed ({knoppen})")
    grey = [n for n in ("achter", "vlak", "vlak_hover", "knop", "knop_hover", "rand", "rand_sterk")
            if max(rgb(k[n])) - min(rgb(k[n])) > 8]
    check(not grey, f"{thema}: neutral greys, no blue cast that turns purple on OLED ({grey})")
licht = kleuren_voor("licht")
check(lum(licht["knop"]) > lum(licht["knop_hover"]) > lum(licht["knop_druk"]), "licht: buttons: rest > hover > pressed")
check(kleuren_voor("zwart")["achter"] == "#000000" and kleuren_voor("zwart")["zijbalk"] == "#000000",
      "true black: the page and the sidebar are #000000")
SAME = ("tekst", "tekst2", "tekst3", "accent", "accent_hover", "accent_tekst", "accent_gekozen", "knop_hoofd",
        "goed", "let_op", "fout")
check(all(kleuren_voor("zwart")[n] == kleuren_voor("donker")[n] for n in SAME),
      "true black: text and red are those of dark (only surfaces differ)")


# ============================================================================================ generated parts
def ini(pad: Path) -> configparser.ConfigParser:
    c = configparser.ConfigParser(interpolation=None, strict=False)
    c.optionxform = str
    c.read_string(pad.read_text(encoding="utf-8"))
    return c


schemes = SYSTEM / "usr/share/color-schemes"
black = ini(schemes / "BugOSBlack.colors")
dark = ini(schemes / "BugOSDark.colors")
check(black.get("General", "ColorScheme") == "BugOSBlack" and black.get("Colors:Window", "BackgroundNormal") == "0,0,0"
      and black.get("WM", "activeBackground") == "0,0,0",
      "colour scheme BugOSBlack: windows and title bars are 0,0,0")
check(dark.get("Colors:Window", "BackgroundNormal") == ",".join(map(str, rgb(kleuren_voor("donker")["achter"]))),
      "colour scheme BugOSDark: the window colour is the new dark base")
for c, naam in ((dark, "BugOSDark"), (black, "BugOSBlack")):
    tip = c.get("Colors:Tooltip", "BackgroundNormal")
    check(sum(int(v) for v in tip.split(",")) < 150, f"{naam}: tooltips are dark (no bright flash on OLED) ({tip})")
kv = (SYSTEM / "usr/share/Kvantum/BugOSBlack/BugOSBlack.kvconfig").read_text(encoding="utf-8")
check(re.search(r"^window\.color=#000000$", kv, re.M) is not None and
      (SYSTEM / "usr/share/Kvantum/BugOSBlack/BugOSBlack.svg").is_file(),
      "Kvantum BugOSBlack: window.color=#000000, with its SVG")
check((SYSTEM / "usr/share/aurorae/themes/BugOSBlack/decoration.svg").is_file()
      and "#000000" in (SYSTEM / "usr/share/aurorae/themes/BugOSBlack/decoration.svg").read_text(encoding="utf-8").upper(),
      "title bar BugOSBlack: there, in pure black")
kon = (SYSTEM / "usr/share/konsole/BugOSBlack.colorscheme").read_text(encoding="utf-8")
check("[Background]\nColor=0,0,0" in kon and (SYSTEM / "usr/share/konsole/BugOSBlack.profile").is_file(),
      "terminal BugOSBlack: black background, and a profile")
check('"Background"="0 0 0"' in (SYSTEM / "usr/share/bugos/wine/zwart.reg").read_text(encoding="utf-8"),
      "Windows programs: zwart.reg with a black desktop")
for plasmoid in ("org.bugos.startmenu", "org.bugos.quickmenu"):
    d = (SYSTEM / f"usr/share/plasma/plasmoids/{plasmoid}/contents/ui/Design.qml").read_text(encoding="utf-8")
    check("property bool zwart" in d and 'achter: ck ? ck.achter : donker ? (zwart ? "#000000"' in d,
          f"{plasmoid}: Design.qml knows true black")
    # The surface of what bugos-shell draws straight on the desktop: pure black with true black, a card otherwise.
    check(f'surface: ck ? ck.vlak : donker ? (zwart ? "#000000" : "{kleuren_voor("donker")["vlak"]}") : "{kleuren_voor("licht")["vlak"]}"' in d,
          f"{plasmoid}: Design.qml has a surface colour: #000000 with true black, the card colour (vlak) otherwise")
for qml, naam in ((SYSTEM / "usr/share/bugos/shell/Shell.qml", "the desktop shell"),
                  (SYSTEM / "usr/share/plasma/plasmoids/org.bugos.startmenu/contents/ui/StartMenu.qml", "start menu"),
                  (SYSTEM / "usr/share/plasma/plasmoids/org.bugos.quickmenu/contents/ui/QuickMenu.qml", "quick menu")):
    check("zwart:" in qml.read_text(encoding="utf-8"), f"{naam}: passes true black on to Design")

# ============================================================================================ the BugOS apps
os.environ["BUGOS_THEMA"] = "zwart"
import bugos_ui  # noqa: E402

app = bugos_ui.maak_app("test-palette", "test.desktop", ["test"])
check(bugos_ui.DONKER and bugos_ui.ZWART_AAN and bugos_ui.K["achter"] == "#000000",
      "BUGOS_THEMA=zwart: a BugOS app is dark with pure black")
check(app.palette().window().color().name() == "#000000", "the Qt palette follows (window #000000)")
os.environ.pop("BUGOS_THEMA")
# The wallpaper in the apps (Welcome, the hero cards): the true-black Dot with true black, unless a preview asks for
# light or dark itself.
_dot = "/usr/share/wallpapers/bugos/contents/{thema}/3840x2160.jpg"
os.environ["BUGOS_ACHTERGROND"] = str(SYSTEM) + _dot
check(bugos_ui.achtergrond_pad() == str(SYSTEM) + _dot.format(thema="images_black")
      and bugos_ui.achtergrond_pad(True) == str(SYSTEM) + _dot.format(thema="images_dark"),
      f"true black: the apps show the true-black Dot; a dark preview stays dark ({bugos_ui.achtergrond_pad()})")
bugos_ui.zet_thema(True, app, zwart=False)
check(bugos_ui.K["achter"] == kleuren_voor("donker")["achter"] and not bugos_ui.ZWART_AAN,
      "zet_thema(zwart=False): back to dark while open")
check(bugos_ui.achtergrond_pad() == str(SYSTEM) + _dot.format(thema="images_dark"),
      f"plain dark: the apps show the dark Dot, as before ({bugos_ui.achtergrond_pad()})")
os.environ.pop("BUGOS_ACHTERGROND")
bugos_ui.zet_thema(True, app, zwart=True)
check(bugos_ui.K["achter"] == "#000000", "zet_thema(zwart=True): true black while open")
bugos_ui.zet_thema(False, app)
check(bugos_ui.K["achter"] == kleuren_voor("licht")["achter"] and not bugos_ui.ZWART_AAN,
      "light switches true black off (it only counts in dark)")

import tempfile  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / "kdeglobals").write_text("[General]\nColorScheme=BugOSBlack\n", encoding="utf-8")
    old = os.environ.get("XDG_CONFIG_HOME"), os.environ.get("XDG_CONFIG_DIRS")
    os.environ["XDG_CONFIG_HOME"], os.environ["XDG_CONFIG_DIRS"] = tmp, tmp + "/none"
    check(bugos_ui.systeem_donker() is True and bugos_ui.systeem_zwart() is True,
          "the system on BugOSBlack: the apps see dark, with true black")
    for k_, v in zip(("XDG_CONFIG_HOME", "XDG_CONFIG_DIRS"), old):
        if v is None:
            os.environ.pop(k_, None)
        else:
            os.environ[k_] = v

ss = bugos_ui._stijlblad(bugos_ui.thema_kleuren(True))
check("QPushButton:pressed" in ss and 'QPushButton[soort="hoofd"]:pressed' in ss and "QPushButton#tegel:pressed" in ss,
      "buttons have a pressed state (one step past hover)")

scherm = (SYSTEM / "usr/lib/bugos/python/bugos_settings_scherm.py").read_text(encoding="utf-8")
config = (SYSTEM / "usr/lib/bugos/python/bugos_config_scherm.py").read_text(encoding="utf-8")
check('t("Echt zwart (OLED)", "True black (OLED)")' in scherm and "bi.zet_zwart" in scherm,
      "Settings > Appearance: a 'True black (OLED)' switch")
check('"bugos-theme", "zwart"' in config, "the switch asks bugos-theme (which switches every part)")

print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
