"""BugOS-ontwerptaal voor alles buiten de eigen apps (pictogrammen, KDE-stijl, Plasma-stijl).

Eén bron: de kleuren en de lijn-iconen komen rechtstreeks uit
system_files/usr/lib/bugos/python/bugos_ui.py (KLEUREN en LIJN), zodat de
eigen apps en de rest van het systeem nooit uit elkaar lopen. Dit bestand
leest ze zonder Qt te laden (met ast), en voegt de maten uit docs/BRAND.md toe.

Gebruik:  from tokens import KLEUREN, LIJN, MATEN, ROOD_VERLOOP, kleuren_voor
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BUGOS_UI = REPO / "system_files" / "usr" / "lib" / "bugos" / "python" / "bugos_ui.py"
SYSTEM = REPO / "system_files"


def _lees_constanten(pad: Path, namen: set[str]) -> dict:
    boom = ast.parse(pad.read_text(encoding="utf-8"))
    uit = {}
    for knoop in boom.body:
        doelen = []
        if isinstance(knoop, ast.Assign):
            doelen = [d.id for d in knoop.targets if isinstance(d, ast.Name)]
            waarde = knoop.value
        elif isinstance(knoop, ast.AnnAssign) and isinstance(knoop.target, ast.Name):
            doelen = [knoop.target.id]
            waarde = knoop.value
        for naam in doelen:
            if naam in namen and waarde is not None:
                uit[naam] = ast.literal_eval(waarde)
    return uit


_C = _lees_constanten(BUGOS_UI, {"KLEUREN", "ZWART", "LIJN", "ROOD", "TINTEN", "MATEN", "TITLE_BAR", "WINDOW_GLYPHS",
                                 "CONTRAST_THEMES", "CONTRAST_SELECTION", "CONTRAST_NAMES", "CONTRAST_SCHEMES"})

#: {"licht": {...}, "donker": {...}}: achter, zijbalk, vlak, rand, tekst, tekst2, accent, ...
KLEUREN: dict[str, dict[str, str]] = _C["KLEUREN"]
#: "True black (OLED)": only the colours that differ from KLEUREN["donker"].
ZWART: dict[str, str] = _C["ZWART"]
#: The three themes the generators make: light, dark, and dark with true black (BugOSBlack).
THEMA_NAMEN = ("licht", "donker", "zwart")


#: Contrast themes (Settings > Easier to see): full palettes, the selection colours, names and KDE colour schemes.
CONTRAST_THEMES: dict[str, dict[str, str]] = _C["CONTRAST_THEMES"]
CONTRAST_SELECTION: dict[str, tuple[str, str]] = _C["CONTRAST_SELECTION"]
CONTRAST_NAMES: dict[str, tuple[str, str]] = _C["CONTRAST_NAMES"]
CONTRAST_SCHEMES: dict[str, str] = _C["CONTRAST_SCHEMES"]
#: The contrast themes as generator theme names ("contrast-aquatic", ...): made by tools/design/make_contrast.py.
CONTRAST_THEMA_NAMEN = tuple(f"contrast-{n}" for n in CONTRAST_THEMES)


def kleuren_voor(thema: str) -> dict[str, str]:
    """The full set of colours for "licht", "donker" or "zwart" (dark with true black), or a contrast theme
    ("contrast-aquatic")."""
    if thema.startswith("contrast-"):
        return dict(CONTRAST_THEMES[thema.removeprefix("contrast-")])
    if thema == "zwart":
        return {**KLEUREN["donker"], **ZWART}
    return dict(KLEUREN[thema])


def is_donker(thema: str) -> bool:
    if thema.startswith("contrast-"):
        r, g, b = rgb(kleuren_voor(thema)["achter"])
        return r * 299 + g * 587 + b * 114 < 128000
    return thema != "licht"

#: BugOS-lijniconen: naam -> SVG-binnenkant op een raster van 24 x 24 (lijn 2, ronde uiteinden).
LIJN: dict[str, str] = _C["LIJN"]
ROOD: str = _C["ROOD"]
TINTEN: dict[str, str] = _C["TINTEN"]

#: Het verloop van de lieveheersbeestjesvleugel: koraal -> rood (aan-knoppen, schuifjes).
ROOD_VERLOOP = ("#FF5C50", "#DE2F3E")
ROOD_VERLOOP_DONKER = ("#FF5C50", "#EA3B4B")

#: Maten uit docs/BRAND.md ("Shapes"), in pixels bij schaal 1.
MATEN: dict = _C["MATEN"]
#: The window title bar (design canvas step 2) and its glyphs on the 24 grid.
TITLE_BAR: dict = _C["TITLE_BAR"]
WINDOW_GLYPHS: dict[str, str] = _C["WINDOW_GLYPHS"]

LETTERS = {"tekst": "Inter", "kop": "Inter", "code": "JetBrains Mono"}  # one typeface since the 2026-12 redesign


def rgb(hexkleur: str) -> tuple[int, int, int]:
    h = hexkleur.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


if __name__ == "__main__":
    print(len(LIJN), "lijn-iconen:", ", ".join(sorted(LIJN)))
    for thema in THEMA_NAMEN:
        k = kleuren_voor(thema)
        print(thema, {n: k[n] for n in ("achter", "vlak", "rand", "tekst", "tekst2", "accent", "accent_zacht")})
