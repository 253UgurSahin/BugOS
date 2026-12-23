#!/usr/bin/env python3
"""Makes the contrast themes (Aquatic, Desert, Dusk, Night sky) for everything outside the BugOS apps.

Writes, for each theme in CONTRAST_THEMES of bugos_ui.py (via tokens.py):
  system_files/usr/share/color-schemes/BugOSContrast<Name>.colors     the KDE colour scheme (KDE and Qt programs,
                                                                     GTK programs through KDE's colors.css, the
                                                                     title bars, and the BugOS shell's palette)
  system_files/usr/share/Kvantum/BugOSContrast<Name>/                 the Kvantum style (buttons, fields, lists) made
                                                                     by the same code as BugOS's own (tools/kvantum)

bugos-theme applies them ('bugos-theme contrast <name>'); the BugOS apps take the same palette from bugos_ui.py and
the shell from Design.qml (tools/design/make_qml.py). One source, so a contrast theme looks the same everywhere.

    python3 tools/design/make_contrast.py          # write the files
    python3 tools/design/make_contrast.py --check  # exit 1 when they are not up to date (tools/test_contrast_themes.py)
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "kvantum"))

from tokens import (CONTRAST_NAMES, CONTRAST_SCHEMES, CONTRAST_SELECTION, CONTRAST_THEMES, REPO,  # noqa: E402
                    is_donker, rgb)
import kvconfig  # noqa: E402
import palette  # noqa: E402
from svg_theme import maak_svg  # noqa: E402

SCHEMES = REPO / "system_files" / "usr" / "share" / "color-schemes"
KVANTUM = REPO / "system_files" / "usr" / "share" / "Kvantum"


def _rgb(h: str) -> str:
    return ",".join(str(v) for v in rgb(h))


def kvantum_palette(name: str) -> dict:
    """The Kvantum palette of BugOS (tools/kvantum/palette.py) for this contrast theme, with the parts that differ:
    the accent instead of the red gradient, the theme's own selection colours, tooltips on the page colour with an
    outline, and no shadow."""
    thema = f"contrast-{name}"
    k = palette.palet(thema)
    sel_bg, sel_fg = CONTRAST_SELECTION[name]
    k.update({
        "verloop": (k["accent"], k["accent"]),
        "selectie": sel_bg, "selectie_alt": sel_bg, "selectie_tekst": sel_fg,
        "link": k["accent"],
        "tip": k["achter"], "tip_tekst": k["tekst"], "tip_rand": k["rand_sterk"],
        "balk": k["rand"], "balk_hover": k["tekst"], "focus_streep": k["accent"], "spoor": k["rand"],
        "uit_tekst": k["tekst3"], "schaduw_alpha": 0.0, "bol": k["tekst"], "bol_rand": k["achter"],
        "vink_vlak": k["accent"], "standaard_tint": k["accent"] + "33",
        "box": k["rand_sterk"], "box_off": k["rand"], "menu_ring": k["accent"],
    })
    return k


def colour_scheme(name: str) -> str:
    """A complete KDE colour scheme: every group, so nothing falls back to Breeze's colours."""
    k = CONTRAST_THEMES[name]
    sel_bg, sel_fg = CONTRAST_SELECTION[name]
    nl, en = CONTRAST_NAMES[name]
    scheme = CONTRAST_SCHEMES[name]

    def group(bg: str, alt: str, fg: str, link: str, focus: str = k["accent"], hover: str = k["accent_hover"]) -> list[str]:
        return [f"BackgroundAlternate={_rgb(alt)}", f"BackgroundNormal={_rgb(bg)}",
                f"DecorationFocus={_rgb(focus)}", f"DecorationHover={_rgb(hover)}",
                f"ForegroundActive={_rgb(fg)}", f"ForegroundInactive={_rgb(k['tekst3'] if fg == k['tekst'] else fg)}",
                f"ForegroundLink={_rgb(link)}", f"ForegroundNegative={_rgb(k['fout'])}",
                f"ForegroundNeutral={_rgb(k['let_op'])}", f"ForegroundNormal={_rgb(fg)}",
                f"ForegroundPositive={_rgb(k['goed'])}", f"ForegroundVisited={_rgb(k['accent_lijn'])}"]

    lines = ["# Made by tools/design/make_contrast.py from CONTRAST_THEMES in bugos_ui.py: do not edit by hand.",
             "[General]", f"ColorScheme={scheme}", f"Name=BugOS {en}", f"Name[nl]=BugOS {nl}", "shadeSortColumn=false",
             "", "[KDE]", "contrast=10", "",
             "[ColorEffects:Disabled]", f"Color={_rgb(k['achter'])}", "ColorAmount=0", "ColorEffect=0",
             "ContrastAmount=0.65", "ContrastEffect=1", "IntensityAmount=0", "IntensityEffect=0", "",
             "[ColorEffects:Inactive]", "ChangeSelectionColor=false", f"Color={_rgb(k['achter'])}", "ColorAmount=0",
             "ColorEffect=0", "ContrastAmount=0", "ContrastEffect=0", "Enable=false", "IntensityAmount=0",
             "IntensityEffect=0", ""]
    groups = {
        "Colors:Window": group(k["achter"], k["achter"], k["tekst"], k["accent"]),
        "Colors:View": group(k["vlak"], k["vlak_hover"], k["tekst"], k["accent"]),
        "Colors:Button": group(k["knop"], k["knop_hover"], k["tekst"], k["accent"]),
        "Colors:Header": group(k["achter"], k["achter"], k["tekst"], k["accent"]),
        "Colors:Header][Inactive": group(k["achter"], k["achter"], k["tekst"], k["accent"]),
        "Colors:Selection": group(sel_bg, sel_bg, sel_fg, sel_fg),
        # No tooltip shows its last two: Plasma's drawings use them (KNOB_EDGE and RUN_START in tools/plasma/buttons_draw.py).
        "Colors:Tooltip": group(k["achter"], k["achter"], k["tekst"], k["accent"], k["accent_tekst"], k["accent"]),
        "Colors:Complementary": group(k["achter"], k["achter"], k["tekst"], k["accent"]),
    }
    for title, body in groups.items():
        lines += [f"[{title}]", *body, ""]
    lines += ["[WM]", f"activeBackground={_rgb(k['achter'])}", f"activeBlend={_rgb(k['tekst'])}",
              f"activeForeground={_rgb(k['tekst'])}", f"inactiveBackground={_rgb(k['achter'])}",
              f"inactiveBlend={_rgb(k['tekst3'])}", f"inactiveForeground={_rgb(k['tekst3'])}"]
    return "\n".join(lines) + "\n"


def files() -> dict[Path, str]:
    out: dict[Path, str] = {}
    for name in CONTRAST_THEMES:
        scheme = CONTRAST_SCHEMES[name]
        thema = f"contrast-{name}"
        # The Kvantum generator names its themes in these two tables; the contrast themes join them here.
        palette.THEMAS[thema] = (scheme, scheme)
        kvconfig.THEMA_EN[thema] = f"contrast theme {CONTRAST_NAMES[name][1]}, " + \
            ("dark" if is_donker(thema) else "light")
        k = kvantum_palette(name)
        out[SCHEMES / f"{scheme}.colors"] = colour_scheme(name)
        out[KVANTUM / scheme / f"{scheme}.kvconfig"] = kvconfig.maak_kvconfig(thema, k).replace(
            "Gemaakt door tools/kvantum/make.py", "Gemaakt door tools/design/make_contrast.py (met tools/kvantum)")
        out[KVANTUM / scheme / f"{scheme}.svg"] = maak_svg(k)
    return out


def main(args: list[str]) -> int:
    failed = 0
    for path, text in files().items():
        if "--check" in args:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                print(f"Not up to date: {path.relative_to(REPO)} (run python3 tools/design/make_contrast.py)")
                failed = 1
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            print(path.relative_to(REPO))
    return failed


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
