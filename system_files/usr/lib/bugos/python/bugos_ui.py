"""Het BugOS-ontwerpsysteem: gedeelde bouwstenen voor alle BugOS-apps.

Jip-en-Janneke: hier staan de "legosteentjes" die elke BugOS-app gebruikt,
zodat alle apps er hetzelfde uitzien en hetzelfde praten.

  Taal        t("Nederlands", "English")
  Starten     start(...), draai(...), kde_instelling(...)
  Uiterlijk   maak_app(...)  -> kleuren (licht/donker), lettertypes, stijl
  Bouwstenen  Kop, Knop, Kaart, Tegel, IcoonChip, Schuif, SchakelRij,
              Zoekveld, Zijbalk, Banner, Chip, Voortgang, Sectie

Kleuren en maten komen uit één plek (KLEUREN hieronder), zodat alles klopt
met de huisstijl in docs/BRAND.md.

De code staat in een paar bestanden naast dit bestand, maar apps halen alles
gewoon uit bugos_ui: bugos_base (taal, starten), bugos_widgets (bouwstenen),
bugos_pages (grotere onderdelen) en bugos_shell (de schil van een app).
"""

from __future__ import annotations

import contextlib
import os
import re
from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QGuiApplication, QIcon, QIconEngine, QPainter, QPalette, QPen,
                           QPixmap)
from PySide6.QtWidgets import (QAbstractScrollArea, QApplication, QCheckBox, QComboBox, QLabel, QPushButton, QRadioButton,
                               QScrollArea, QSplitter, QStyle, QWidget)

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "bugos"
_SHARE = Path(__file__).resolve().parents[3] / "share/bugos"   # /usr/share/bugos (or the one of this repository)


# =================================================================== taal ===
# Taal en programma's starten staan in bugos_base (zonder Qt).

import bugos_pictures  # noqa: E402
from bugos_base import (  # noqa: E402, F401  (doorgeven: apps halen dit uit bugos_ui)
    _CATALOGUS, TAAL, VERTALINGEN, _catalogus, _taal, bestaat, button_text, disk_full, draai, kde_instelling, number, open_folder,
    platte_tip, size_text, start, t, thread_run, zoeksleutel,
)


# ============================================================== huisstijl ===

ROOD = "#DE2F3E"

KLEUREN = {
    "licht": {
        # Kleine tekst haalt overal minstens 4,5:1 contrast (WCAG AA): tekst3, goed en let_op iets donkerder (U137).
        "achter": "#F2F0F0", "zijbalk": "#F2F0F0", "vlak": "#FFFFFF", "vlak_hover": "#F4F2F2",
        "rand": "#CFC9C9", "rand_sterk": "#8F8888", "tekst": "#16171C", "tekst2": "#454A56",
        "tekst3": "#565B69", "accent": "#DE2F3E", "accent_hover": "#C82434", "accent_tekst": "#FFFFFF",
        # The words and the icon of every control that is off, always the same grey. It is lighter than tekst3, or a quiet button
        # (tekst2) looks the same on and off (B675). In a contrast theme it is also the grey of the outline, as in Windows.
        "text_off": "#7E828F",
        "accent_zacht": "#FBDFE0", "accent_lijn": "#E58A92", "goed": "#0B6B3E", "goed_zacht": "#E3F5EC",
        "let_op": "#7E4B00", "let_op_zacht": "#FFF3DC", "fout": "#B81B32", "fout_zacht": "#FDE8EA",
        "schaduw": "rgba(22,23,28,0.06)", "knop": "#DFDADA", "knop_hover": "#D3CDCD", "schuif_uit": "#7C7676",
        "map_voor": "#8D93A1", "map_achter": "#6B7180", "map_teken": "#FFFFFF",
        # Hoofdknoppen: wit op rood haalt 4,5:1; gekozen tekst op accent_zacht ook (U273).
        "knop_hoofd": "#DE2F3E", "knop_hoofd_hover": "#C82434", "accent_gekozen": "#B81B2C",
        # Pressed: one step past hover (rest -> hover -> pressed), the same in every app.
        "knop_druk": "#C4BDBD", "knop_hoofd_druk": "#B21F2E",
    },
    "donker": {
        # Dark, redone for OLED and other deep-black screens (2026-12): near-black base with clear elevation steps
        # (base -> card/list -> control -> hover), neutral greys without the old blue cast, and a richer red tint for
        # what you chose. Text keeps 4.5:1 or more on cards and lists (WCAG AA; checked in tools/test_os_apps.py,
        # U273, and tools/test_palette.py).
        "achter": "#0B0B0D", "zijbalk": "#0B0B0D", "vlak": "#1A1B1F", "vlak_hover": "#24252A",
        "rand": "#3A3B41", "rand_sterk": "#65676D", "tekst": "#EDEEF1", "tekst2": "#C0C4CD",
        "tekst3": "#A2A7B2", "accent": "#EA3B4B", "accent_hover": "#F25262", "accent_tekst": "#FFFFFF",
        "text_off": "#7C818B",
        "accent_zacht": "#4A1720", "accent_lijn": "#9A3344", "goed": "#3FD17F", "goed_zacht": "#0F2A1C",
        "let_op": "#F2B544", "let_op_zacht": "#2F2612", "fout": "#FF6B70", "fout_zacht": "#3A1418",
        "schaduw": "rgba(0,0,0,0.5)", "knop": "#2F3035", "knop_hover": "#3C3D44", "schuif_uit": "#8A8D97",
        "map_voor": "#8B92A1", "map_achter": "#656B79", "map_teken": "#0B0B0D",
        # In het donker is het accent lichter (voor rode tekst); de hoofdknop is donkerder, zodat wit erop 4,5:1
        # haalt, en wordt bij aanwijzen nog donkerder (U273).
        "knop_hoofd": "#D02C3C", "knop_hoofd_hover": "#BC2434", "accent_gekozen": "#FF7D89",
        "knop_druk": "#494B53", "knop_hoofd_druk": "#A81F2E",
    },
}

# "True black (OLED)": an optional variant of dark (Settings > Appearance). Only what differs from KLEUREN["donker"]:
# the page is pure black (#000: an OLED pixel is then simply off), cards and controls are lifted just enough to stay
# visible, and the soft tints are a little deeper. The colour scheme, Kvantum style, title bar and terminal profile
# for it are all called BugOSBlack (made by the generators in tools/, from these values).
ZWART = {
    "achter": "#000000", "zijbalk": "#000000", "vlak": "#121316", "vlak_hover": "#1D1E22",
    "rand": "#34363C", "rand_sterk": "#5F6167", "knop": "#2A2B30", "knop_hover": "#35363C",
    "accent_zacht": "#3D121A", "accent_lijn": "#8A2C3C", "goed_zacht": "#0A2215", "fout_zacht": "#300F13",
    "schaduw": "rgba(0,0,0,0.6)", "map_voor": "#848B9A", "map_achter": "#5E6472", "knop_druk": "#42444B",
    "text_off": "#747983",
}


# Contrast themes (Settings > Easier to see > Contrast themes), like Windows 11's Aquatic, Desert, Dusk and Night sky.
# Each is a full palette with the same keys as KLEUREN: few colours, every surface the page colour (cards and controls
# show by their outline, see _stijlblad), and every text colour at least 7:1 on every surface it is drawn on (WCAG AAA;
# checked by tools/test_palette.py). A contrast theme overrides light or dark, true black and the red accent. The
# colour scheme, Kvantum style and shell colours for it are made from these values (tools/design/make_contrast.py,
# tools/design/make_qml.py); bugos-theme applies it ('bugos-theme contrast <name>').
CONTRAST_THEMES = {
    "aquatic": {
        "achter": "#202020", "zijbalk": "#202020", "vlak": "#202020", "vlak_hover": "#2C2C2C", "rand": "#A6A6A6",
        "rand_sterk": "#FFFFFF", "tekst": "#FFFFFF", "tekst2": "#FFFFFF", "tekst3": "#CFCFCF", "accent": "#75E9FC",
        "text_off": "#A6A6A6",
        "accent_hover": "#A3F1FD", "accent_tekst": "#202020", "accent_zacht": "#163A42", "accent_lijn": "#75E9FC",
        "goed": "#7DF0A0", "goed_zacht": "#173322", "let_op": "#FFE070", "let_op_zacht": "#3A3315", "fout": "#FFA8AC",
        "fout_zacht": "#40201F", "schaduw": "rgba(0,0,0,0)", "knop": "#202020", "knop_hover": "#2C2C2C",
        "schuif_uit": "#CFCFCF", "map_voor": "#CFCFCF", "map_achter": "#A6A6A6", "map_teken": "#202020",
        "knop_hoofd": "#75E9FC", "knop_hoofd_hover": "#A3F1FD", "accent_gekozen": "#75E9FC", "knop_druk": "#363636",
        "knop_hoofd_druk": "#5AD3E8",
    },
    "desert": {
        "achter": "#FFFAEF", "zijbalk": "#FFFAEF", "vlak": "#FFFAEF", "vlak_hover": "#F7F0E2", "rand": "#676767",
        "rand_sterk": "#3D3D3D", "tekst": "#3D3D3D", "tekst2": "#3D3D3D", "tekst3": "#474747", "accent": "#164B5E",
        "text_off": "#676767",
        "accent_hover": "#0F3644", "accent_tekst": "#FFFAEF", "accent_zacht": "#EAF2F3", "accent_lijn": "#1C5E75",
        "goed": "#174A24", "goed_zacht": "#E6F2E6", "let_op": "#6B4200", "let_op_zacht": "#FBEFD2", "fout": "#8E1B1B",
        "fout_zacht": "#F9E3DE", "schaduw": "rgba(0,0,0,0)", "knop": "#FFFAEF", "knop_hover": "#F7F0E2",
        "schuif_uit": "#555555", "map_voor": "#676767", "map_achter": "#3D3D3D", "map_teken": "#FFFAEF",
        "knop_hoofd": "#903909", "knop_hoofd_hover": "#7A3008", "accent_gekozen": "#7E3108", "knop_druk": "#F0E7D5",
        "knop_hoofd_druk": "#652806",
    },
    "dusk": {
        "achter": "#2D3236", "zijbalk": "#2D3236", "vlak": "#2D3236", "vlak_hover": "#373D42", "rand": "#A6A6A6",
        "rand_sterk": "#B6F6F0", "tekst": "#FFFFFF", "tekst2": "#FFFFFF", "tekst3": "#DCDCDC", "accent": "#70EBDE",
        "text_off": "#A6A6A6",
        "accent_hover": "#9CF2E9", "accent_tekst": "#212D3B", "accent_zacht": "#1E3E41", "accent_lijn": "#70EBDE",
        "goed": "#8EF0A8", "goed_zacht": "#24402F", "let_op": "#FFE27A", "let_op_zacht": "#46402A", "fout": "#FFB0B3",
        "fout_zacht": "#4A2E31", "schaduw": "rgba(0,0,0,0)", "knop": "#2D3236", "knop_hover": "#373D42",
        "schuif_uit": "#D2D2D2", "map_voor": "#D2D2D2", "map_achter": "#A6A6A6", "map_teken": "#2D3236",
        "knop_hoofd": "#A1BFDE", "knop_hoofd_hover": "#B3CCE6", "accent_gekozen": "#70EBDE", "knop_druk": "#3B4146",
        "knop_hoofd_druk": "#C6DAEE",
    },
    "night-sky": {
        "achter": "#000000", "zijbalk": "#000000", "vlak": "#000000", "vlak_hover": "#161616", "rand": "#A6A6A6",
        "rand_sterk": "#FFEE32", "tekst": "#FFFFFF", "tekst2": "#FFFFFF", "tekst3": "#C4C4C4", "accent": "#A6A6FF",
        "text_off": "#A6A6A6",
        "accent_hover": "#C2C2FF", "accent_tekst": "#000000", "accent_zacht": "#1F1A33", "accent_lijn": "#D6B4FD",
        "goed": "#6FF08F", "goed_zacht": "#0E2A16", "let_op": "#FFEE32", "let_op_zacht": "#2E2A08", "fout": "#FF9EA3",
        "fout_zacht": "#331214", "schaduw": "rgba(0,0,0,0)", "knop": "#000000", "knop_hover": "#161616",
        "schuif_uit": "#C4C4C4", "map_voor": "#C4C4C4", "map_achter": "#8C8C8C", "map_teken": "#000000",
        "knop_hoofd": "#D6B4FD", "knop_hoofd_hover": "#E4CCFE", "accent_gekozen": "#D6B4FD", "knop_druk": "#262626",
        "knop_hoofd_druk": "#EEDDFE",
    },
}
# Selected text in other programs (the colour scheme's Selection group), as in Windows: (background, text), 7:1 too.
CONTRAST_SELECTION = {"aquatic": ("#8EE3F0", "#263B50"), "desert": ("#8A3608", "#FFF5E3"),
                      "dusk": ("#A1BFDE", "#212D3B"), "night-sky": ("#D6B4FD", "#2B2B2B")}
# The names people see (Dutch, English) and the KDE colour scheme of each theme.
CONTRAST_NAMES = {"aquatic": ("Water", "Aquatic"), "desert": ("Woestijn", "Desert"), "dusk": ("Schemer", "Dusk"),
                  "night-sky": ("Nachthemel", "Night sky")}
CONTRAST_SCHEMES = {"aquatic": "BugOSContrastAquatic", "desert": "BugOSContrastDesert",
                    "dusk": "BugOSContrastDusk", "night-sky": "BugOSContrastNightSky"}
# What is a surface in a palette. The rest lies on it.
_SURFACES = {"achter", "zijbalk", "vlak", "vlak_hover", "knop", "knop_hover", "knop_druk", "accent_tekst", "accent_zacht", "goed_zacht",
             "let_op_zacht", "fout_zacht", "map_teken"}


def contrast_is_dark(name: str) -> bool:
    """Is this contrast theme a dark one (light text on a dark page)? Only Desert is light."""
    h = CONTRAST_THEMES[name]["achter"].lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return r * 299 + g * 587 + b * 114 < 128000


def thema_kleuren(donker: bool, zwart: bool = False, contrast: str = "") -> dict[str, str]:
    """The colours for light, dark, or dark with true black (zwart only counts in dark). A contrast theme (its key in
    CONTRAST_THEMES) replaces all of them."""
    if contrast in CONTRAST_THEMES:
        return dict(CONTRAST_THEMES[contrast])
    if not donker:
        return dict(KLEUREN["licht"])
    return {**KLEUREN["donker"], **ZWART} if zwart else dict(KLEUREN["donker"])


# Maten: één schaal voor het hele systeem (eigen apps, menu's, KDE-stijl, Plasma, vensterbalk).
# tools/design/tokens.py leest deze, dus de KDE- en Plasma-stijl gebruiken precies dezelfde getallen.
MATEN = {
    "knop": 8,           # corners of input fields, list rows, menu items, tooltips
    "pil": 16,           # buttons are pills: the radius is half of their height (32 px)
    "kaart": 12,         # corners of cards, tiles, groups and windows' inner panels
    "groot": 16,         # corners of pop-ups, panels and dialogs
    "stappen": (4, 8, 12, 16, 24, 32, 48),
    "lijn": 2,           # lijndikte van de pictogrammen op het 24-raster
    "schuif_spoor": 6,   # height of a slider's track
    "schuif_knop": 18,   # diameter of a slider's knob
}

# The window title bar from the design canvas (step 2, "Scherp"): one 38 px bar for every window.
# Read by bugos_titlebar (our own apps), the KWin decoration (tools/decoration/make.py) and tools/design/tokens.py,
# so the bar drawn by an app and the bar drawn by KWin are the same size. Pixels at scale 1.
TITLE_BAR = {
    "height": 38,                 # the bar; tools with a toolbar in the bar (Snipping Tool, Characters) use tool_height
    "tool_height": 44,
    "pad_left": 8,                # own apps: the menu or back button starts here
    "pad_left_title_only": 14,    # other apps: icon + title start here
    "pad_right": 6,
    "gap": 4,                     # between items in our own apps
    "gap_title_only": 10,         # between the icon and the title in other apps
    "icon": 16,                   # app icon in front of the title (other apps)
    # Big enough to hit without aiming (they were 28 and 32 x 26). A click right above, below or outside of one is for it
    # too (TitleBar.near_button, and the padding in the KWin decoration): the corner of the screen closes the window.
    "menu_button": (32, 30),
    "window_button": (44, 30),    # minimize, maximize, close: Windows order, flush right, touching
    "action_button": (36, 30),
    "button_radius": 6,
    "glyph": 12,                  # window button glyph size
    "menu_glyph": 14,
    "glyph_line": 1.6,            # real stroke width in logical px
    "title_px": 12.5,
    "title_weight": 500,          # Inter medium (docs/BRAND.md)
    "tab_height": 28,
    "tab_radius": 6,
    "tab_pad": 10,
    "tab_gap": 8,
    "side_zone": 232,
    "gap_before_window_buttons": 12,
    "window_radius": 10,          # all four corners
    "outline": 1,                 # colour: rand (rand_sterk in a contrast theme)
    "shadow": {"licht": (0, 12, 30, "rgba(40,30,30,0.10)"), "donker": (0, 12, 30, "rgba(0,0,0,0.18)")},
}

# The glyphs of the title bar on the 24 grid (drawn at TITLE_BAR["glyph"] px with a real TITLE_BAR["glyph_line"] stroke).
WINDOW_GLYPHS = {
    "minimize": '<path d="M5 12h14"/>',
    "maximize": '<rect x="5" y="5" width="14" height="14" rx="3"/>',
    # restore: two equal windows, the back one 5.5 grid units (2.75 px) up and to the right. With a real 1.6 px line
    # (2 device px at 100-150 %, 3 at 175-200 %) and the lines snapped to whole pixels, that leaves at least one clear
    # device pixel between the two shapes at every scale; closer, they melt into one blob (decoration-test checks it).
    "restore": '<rect x="5" y="10.5" width="8.5" height="8.5" rx="2"/><path d="M10.5 5h6A2.5 2.5 0 0 1 19 7.5v6"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "back": '<path d="M15 6l-6 6 6 6"/>',
    "forward": '<path d="M9 6l6 6-6 6"/>',
    "search": '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>',   # 13 px, in the search field
    "plus": '<path d="M12 5v14M5 12h14"/>',                                    # 13 px, the new-tab button
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',      # Photos' details toggle
}

# Kleuren voor de pictogramtegeltjes (zoals bij een telefoon).
TINTEN = {
    "rood": "#E5383F", "oranje": "#F2711C", "geel": "#E8A317", "groen": "#1FA35B", "blauw": "#2F7BF5",
    "paars": "#8B5CF6", "roze": "#E2457A", "turkoois": "#0EA5A4", "grijs": "#6B7280",
}

# One typeface for everything (redesign 2026-12): big numbers and titles are thin Inter, headings semibold Inter.
DISPLAY = "Inter"
K: dict[str, str] = dict(KLEUREN["licht"])  # actieve kleuren (wordt gezet door maak_app)
DONKER = False
ZWART_AAN = False   # dark with true black (OLED), see ZWART
CONTRAST = ""       # the contrast theme in use (a key of CONTRAST_THEMES), or "" for none
# Hoeveel groter de letters zijn dan gewoon (KDE: 10 punten gewoon, 12 bij 'Grote letters'). maak_app zet hem,
# en alle letters van de BugOS-apps (die in pixels staan) groeien mee (U067).
SCHAAL = 1.0


def px(n: float) -> int:
    """Een lettergrootte in pixels, meegegroeid met 'Grote letters'."""
    return max(1, round(n * SCHAAL))


def letter_schaal(f: QFont) -> float:
    """De lettergrootte van KDE (10 punten is gewoon, 12 bij 'Grote letters') als factor, tussen 1 en 2."""
    punten = f.pointSizeF()
    # Tot 1,5 keer: de tegels en vaste vakjes groeien mee, maar daarboven past het ontwerp niet meer (U085).
    return min(1.5, max(1.0, punten / 10)) if punten > 0 else 1.0


def schaal_css(css: str) -> str:
    """Zet elke 'font-size: 14px' in een stijlblad om naar de grootte die bij SCHAAL hoort."""
    if SCHAAL == 1.0:
        return css
    return re.sub(r"font-size:\s*(\d+(?:\.\d+)?)px", lambda m: f"font-size: {px(float(m.group(1)))}px", css)


def _vast_thema() -> bool:
    """BUGOS_THEMA (previews, tests) fixes the theme: licht, donker, zwart, or contrast:<name>."""
    keuze = os.environ.get("BUGOS_THEMA") or ""
    return keuze in ("licht", "donker", "zwart") or keuze.removeprefix("contrast:") in CONTRAST_THEMES


def _kies_thema(app: QApplication) -> bool:
    keuze = os.environ.get("BUGOS_THEMA") or ""
    if keuze.removeprefix("contrast:") in CONTRAST_THEMES:
        return contrast_is_dark(keuze.removeprefix("contrast:"))
    if keuze in ("licht", "donker", "zwart"):
        return keuze != "licht"
    try:
        schema = app.styleHints().colorScheme()
        if schema == Qt.ColorScheme.Dark:
            return True
        if schema == Qt.ColorScheme.Light:
            return False
    except AttributeError:
        pass
    return app.palette().color(QPalette.ColorRole.Window).lightness() < 128


def _lees_kdeglobals(pad: Path) -> dict[str, dict[str, str]]:
    """De groepen en sleutels van één kdeglobals-bestand ({groep: {sleutel: waarde}}).

    Een eigen kleine lezer (geen kreadconfig6): hij draait in de app zelf, elke keer dat kdeglobals verandert,
    en mag dan niet wachten op een ander programma. KDE schrijft [Groep] en sleutel=waarde; een sleutel kan een
    achtervoegsel zoals [$i] hebben, dat laten we weg. Kan het bestand niet gelezen worden: leeg."""
    groepen: dict[str, dict[str, str]] = {}
    groep = ""
    try:
        regels = pad.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return groepen
    for regel in regels:
        regel = regel.strip()
        if not regel or regel.startswith("#"):
            continue
        if regel.startswith("[") and regel.endswith("]"):
            groep = regel[1:-1]
            continue
        if "=" in regel:
            sleutel, waarde = regel.split("=", 1)
            sleutel = re.sub(r"\[\$[a-z]+\]$", "", sleutel.strip())
            groepen.setdefault(groep, {})[sleutel] = waarde.strip()
        elif regel.endswith("[$d]"):
            # 'key[$d]' (kwriteconfig6 --delete when a system file has the key): deleted here, and the system files
            # below do not count either; KDE then uses its built-in default. An empty value stops the lookup.
            groepen.setdefault(groep, {})[regel[:-4].strip()] = ""
    return groepen


def _kdeglobals_lezer():
    """A function (group, key) -> value over ~/.config/kdeglobals and the system files, or None without any."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    mappen = [config] + [Path(m) for m in (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if m]
    bestanden = [m / "kdeglobals" for m in mappen if (m / "kdeglobals").is_file()]
    if not bestanden:
        return None
    gelezen = [_lees_kdeglobals(b) for b in bestanden]

    def lees(groep: str, sleutel: str) -> str | None:
        for g in gelezen:   # the user's own file goes before the system's
            waarde = g.get(groep, {}).get(sleutel)
            if waarde is not None:
                return waarde
        return None
    return lees


def systeem_contrast() -> str:
    """The contrast theme the system uses (its colour scheme is one of CONTRAST_SCHEMES), or "". BUGOS_THEMA
    (previews, tests) answers without looking: contrast:<name> is that theme, anything else none."""
    if _vast_thema():
        keuze = (os.environ.get("BUGOS_THEMA") or "").removeprefix("contrast:")
        return keuze if keuze in CONTRAST_THEMES else ""
    lees = _kdeglobals_lezer()
    schema = (lees("General", "ColorScheme") or "") if lees is not None else ""
    return next((naam for naam, s in CONTRAST_SCHEMES.items() if s == schema), "")


def systeem_zwart() -> bool:
    """Is the system on dark with true black (the colour scheme BugOSBlack, Settings > Appearance)?
    BUGOS_THEMA=zwart (previews, tests) says yes without looking."""
    keuze = os.environ.get("BUGOS_THEMA")
    if _vast_thema():
        return keuze == "zwart"
    lees = _kdeglobals_lezer()
    return lees is not None and (lees("General", "ColorScheme") or "") == "BugOSBlack"


def systeem_donker() -> bool | None:
    """Staat het systeem (KDE) nu op donker? Dezelfde regel als 'bugos-theme status' en Instellingen (U325):
    BugOSDark is donker, BugOSLight of niets is licht, een ander schema is donker als de vensters donker zijn.
    BugOSBlack (dark with true black) is dark too.

    Leest ~/.config/kdeglobals en daarna de systeembestanden (/etc/xdg), net als KDE. None: er is geen
    kdeglobals (bijvoorbeeld in een test buiten KDE), dan weten we het niet en verandert er niets."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    mappen = [config] + [Path(m) for m in (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if m]
    bestanden = [m / "kdeglobals" for m in mappen if (m / "kdeglobals").is_file()]
    if not bestanden:
        return None

    def lees(groep: str, sleutel: str) -> str | None:
        # Het eerste bestand dat de sleutel heeft, wint (het eigen bestand gaat voor dat van het systeem).
        for b in bestanden:
            waarde = _lees_kdeglobals(b).get(groep, {}).get(sleutel)
            if waarde is not None:
                return waarde
        return None

    schema = lees("General", "ColorScheme") or ""
    if schema in ("BugOSDark", "BugOSBlack", "BugOSLight", ""):
        return schema in ("BugOSDark", "BugOSBlack")
    try:
        r, g, b = (int(x) for x in (lees("Colors:Window", "BackgroundNormal") or "").split(",")[:3])
    except ValueError:
        return False
    return r * 299 + g * 587 + b * 114 < 128000


def row_colors(chosen: bool, k: dict[str, str] = K) -> dict[str, str]:
    """K for what paints the rows of a list. The soft surface of a chosen row is (nearly) the page in a contrast theme: there the row has
    the theme's selection colours, one for every surface and the other for all that lies on it (B696). k: the colours around it, if they
    are not those of the app (the title bar of a dark terminal, the photo viewer): there it has their text colour as its surface."""
    if not (chosen and CONTRAST):
        return k
    surface, text = CONTRAST_SELECTION[CONTRAST] if k is K else (k["tekst"], k["achter"])
    return {name: surface if name in _SURFACES else text for name in k}


def chosen_css(surface: str, text: str = "tekst", edge: str = "") -> str:
    """The same in a style sheet: 'background: ...; color: ...;' of the chosen row, or of a button that is on. edge: the colour of its
    border too."""
    k = row_colors(True)
    return f"background: {k[surface]}; color: {k[text]};" + (f" border-color: {k[surface if CONTRAST else edge]};" if edge else "")


def selection_css(surface: str = "accent", text: str = "accent_tekst", k: dict[str, str] = K) -> str:
    """The colours of text that you select, for a field with a style sheet of its own: these two in light and dark, those of the theme
    itself in a contrast theme (B719). k: as in row_colors."""
    if CONTRAST:
        k, surface, text = row_colors(True, k), "knop", "tekst"
    return f"selection-background-color: {k[surface]}; selection-color: {k[text]};"


def row_ring_css(up: int, side: int, *lists: str, button: bool = False) -> str:
    """The style rules for the keyboard's ring on the row that you are on, inside its edge: a row with this padding does not move. On the
    chosen row the accent colour hardly shows: there it is the stronger red of what you chose. In a contrast theme it has the colour of
    the text, with some of the surface around it. button: the rows are buttons."""
    def rule(row: str, body: str) -> str:
        return ", ".join(name + row for name in lists) + f" {{ {body} }}\n"

    ring = rule('[ring="true"]' if button else '[ring="true"]::item:focus', f"border: 2px solid {K['accent']}; padding: {up - 2}px {side - 2}px;")
    if CONTRAST:
        ring += rule(':checked[ring="true"]' if button else '[ring="true"]::item:focus:selected',
                     f"border: 2px solid {row_colors(True)['tekst']}; margin: 3px; background-clip: margin; padding: {up - 5}px {side - 5}px;")
    else:
        ring += rule(':checked[ring="true"]' if button else '[ring="true"]::item:focus:selected', f"border-color: {K['accent_gekozen']};")
    return ring


def tree_arrows_css(tree: str = "QTreeView") -> str:
    """The style rules for the arrows of a tree with a contrast theme: light or dark, like the text of their row. (Qt's own arrows, and
    those of an app, have one colour for every row.)"""
    if not CONTRAST:
        return ""
    rules = []
    for state, colors in (("", K), (":selected", row_colors(True))):
        tint = "" if QColor(colors["tekst"]).lightness() > 127 else "-dark"
        rules += [f'{tree}::branch:has-children:{way}{state} {{ image: url("{_SHARE}/tree-{way}{tint}.svg"); }}\n' for way in ("closed", "open")]
    return "".join(rules)


def _laad_lettertypes() -> None:
    mappen = [Path("/usr/share/fonts/bugos"), Path("/usr/share/bugos/lettertypes")]
    extra = os.environ.get("BUGOS_LETTERS")
    if extra:
        mappen.append(Path(extra))
    for m in mappen:
        if m.is_dir():
            for f in sorted(m.glob("*.ttf")):
                QFontDatabase.addApplicationFont(str(f))


def _stijlblad(k: dict[str, str]) -> str:
    # The chosen part of a segmented choice: white on light, a lifted grey on dark (step 3 and 9 designs). A contrast theme has
    # no surfaces that differ a little: there it has the colours of what you select, like a chosen row (B677).
    licht = k["achter"] == KLEUREN["licht"]["achter"]
    chosen, chosen_text = CONTRAST_SELECTION.get(CONTRAST, ("", k["tekst"]))
    k = {**k, "segment_gekozen": chosen or (k["vlak"] if licht else k["knop_hover"]), "segment_tekst": chosen_text,
         # In the title bar (canvas step 9) the chosen item stands out clearly from the track on dark: knop_druk is
         # the token nearest the canvas' #34373F on #1F2127 (knop_hover is half that step).
         "segment_balk": chosen or (k["vlak"] if licht else k["knop_druk"]),
         # The tick of a check box that is on: white, or dark on the light accent colour of a contrast theme.
         "tick": _SHARE / ("tick.svg" if QColor(k["accent_tekst"]).lightness() > 127 else "tick-dark.svg")}
    return schaal_css(f"""
* {{ outline: 0; }}
QWidget {{ color: {k['tekst']}; font-size: 13px; }}
/* What is off: one grey for everything (B675). What has a text colour of its own needs a rule of its own, after that colour. */
QWidget:disabled {{ color: {k['text_off']}; }}
QWidget#venster, QWidget#pagina, QScrollArea, QScrollArea > QWidget > QWidget#pagina {{ background: {k['achter']}; }}
QScrollArea {{ border: none; }}
QLabel {{ background: transparent; }}
/* Type scale (redesign 2026-12): one typeface. Big numbers and names are thin, headings semibold. */
QLabel[rol="titel"] {{ font-family: "{DISPLAY}"; font-size: 22px; font-weight: 600; letter-spacing: -0.3px; }}
QLabel[rol="groot"] {{ font-family: "{DISPLAY}"; font-size: 32px; font-weight: 300; letter-spacing: -1px; }}
QLabel[rol="kop2"] {{ font-family: "{DISPLAY}"; font-size: 16px; font-weight: 600; }}
QLabel[rol="kop3"] {{ font-size: 14px; font-weight: 600; }}
QLabel[rol="rij"] {{ font-size: 14px; font-weight: 500; }}
QLabel[rol="sub"] {{ color: {k['tekst2']}; font-size: 13px; }}
QLabel[rol="klein"] {{ color: {k['tekst2']}; font-size: 12px; }}
QLabel[rol="fout"] {{ color: {k['fout']}; font-size: 12px; }}
QLabel[rol="sectie"] {{ color: {k['tekst2']}; font-size: 12px; font-weight: 600; }}
QLabel[rol="sub"]:disabled, QLabel[rol="klein"]:disabled, QLabel[rol="sectie"]:disabled {{ color: {k['text_off']}; }}
/* The app's name at the top left, after the ≡ menu: the same in every app
   (Venster, the quiet pattern, the media apps). */
QLabel[rol="appnaam"], QLabel#appnaam_klein {{ font-family: "{DISPLAY}"; font-size: 16px; font-weight: 600; letter-spacing: -0.2px; }}

QFrame[kaart="true"] {{ background: {k['vlak']}; border: 1px solid {k['rand']}; border-radius: 12px; }}
QFrame[kaart="accent"] {{ background: {k['accent_zacht']}; border: 1px solid {k['accent_lijn']}; border-radius: 12px; }}
QFrame#lijn {{ background: {k['rand']}; max-height: 1px; min-height: 1px; border: none; }}

QPushButton {{ background: {k['knop']}; color: {k['tekst']}; border: 1px solid transparent; border-radius: {px(32) // 2}px;
  padding: 6px 16px; font-size: 13px; font-weight: 600; }}
QPushButton:hover {{ background: {k['knop_hover']}; }}
QPushButton:pressed {{ background: {k['knop_druk']}; }}
QPushButton[ring="true"] {{ border: 2px solid {k['accent']}; padding: 5px 15px; }}
QPushButton[soort="hoofd"] {{ background: {k['knop_hoofd']}; color: {k['accent_tekst']}; }}
QPushButton[soort="hoofd"]:hover {{ background: {k['knop_hoofd_hover']}; }}
QPushButton[soort="hoofd"]:pressed {{ background: {k['knop_hoofd_druk']}; }}
QPushButton[soort="hoofd"][ring="true"] {{ border: 2px solid transparent; }}
QPushButton[soort="hoofd"]:disabled {{ background: {k['knop']}; color: {k['text_off']}; }}
QPushButton[soort="stil"] {{ background: transparent; color: {k['tekst2']}; }}
QPushButton[soort="stil"]:hover {{ background: {k['knop']}; color: {k['tekst']}; }}
QPushButton[soort="stil"]:pressed {{ background: {k['knop_hover']}; color: {k['tekst']}; }}
QPushButton[soort="stil"]:disabled {{ color: {k['text_off']}; }}
QPushButton[soort="rand"] {{ background: transparent; border: 1px solid {k['rand_sterk']}; }}
QPushButton[soort="rand"]:hover {{ background: {k['knop']}; }}
QPushButton[soort="rand"]:pressed {{ background: {k['knop_hover']}; }}
QPushButton[soort="rand"]:disabled {{ border-color: {k['rand']}; }}
QPushButton[soort="rand"][ring="true"] {{ border: 2px solid {k['rand_sterk']}; padding: 5px 15px; }}
QPushButton[groot="true"] {{ padding: 10px 22px; font-size: 14px; border-radius: {px(40) // 2}px; }}
QPushButton[groot="true"][ring="true"] {{ padding: 9px 21px; }}
QPushButton[klein="true"] {{ padding: 4px 8px; }}
QPushButton[klein="true"][ring="true"] {{ padding: 3px 7px; }}
/* Qt's own question windows: 32 px high, as Knop. On a lower button Qt leaves the round corners out. */
QDialogButtonBox QPushButton, QColorDialog QPushButton {{ min-height: {px(32) - 14}px; }}

QPushButton#tegel {{ background: {k['vlak']}; border: 1px solid {k['rand']}; border-radius: 12px; padding: 0; text-align: left; }}
QPushButton#tegel:hover {{ background: {k['vlak_hover']}; border: 1px solid {k['rand_sterk']}; }}
QPushButton#tegel:pressed {{ background: {k['knop']}; border: 1px solid {k['rand_sterk']}; }}
QPushButton#tegel[ring="true"] {{ border: 2px solid {k['accent']}; }}
QPushButton#keuze {{ background: {k['vlak']}; border: 2px solid {k['rand']}; border-radius: 12px; padding: 0; text-align: left; }}
QPushButton#keuze:hover {{ border: 2px solid {k['rand_sterk']}; }}
QPushButton#keuze:checked {{ border: 2px solid {k['accent']}; background: {k['vlak']}; }}
QPushButton#keuze:checked:disabled {{ border: 2px solid {k['text_off']}; }}

QPushButton#tekstlink {{ background: transparent; border: none; padding: 5px 0; color: {k['accent_gekozen']};
  font-size: 13px; }}
QPushButton#tekstlink:hover {{ text-decoration: underline; }}
QPushButton#tekstlink:disabled {{ color: {k['text_off']}; }}

QLineEdit {{ background: {k['vlak']}; border: 1px solid {k['rand']}; border-radius: 8px; padding: 6px 10px;
  font-size: 13px; selection-background-color: {k['accent']}; }}
QLineEdit:focus {{ border: 2px solid {k['accent']}; padding: 5px 9px; }}
/* The example text in an empty field. Without a colour of its own Qt paints it half as strong as what you type (B693). */
QLineEdit, QTextEdit, QPlainTextEdit {{ placeholder-text-color: {k['tekst3']}; }}
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled {{ placeholder-text-color: {k['text_off']}; }}

QComboBox {{ background: {k['vlak']}; border: 1px solid {k['rand']}; border-radius: 8px; padding: 6px 10px; font-size: 13px; }}
QComboBox[ring="true"], QComboBox:editable:focus {{ border: 2px solid {k['accent']}; padding: 5px 9px; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
/* An open list: its rows look like the entries of a menu (B692). */
QComboBox QAbstractItemView {{ background: {k['vlak']}; border: 1px solid {k['rand']}; border-radius: 10px; padding: 4px;
  outline: 0; }}
QComboBox QAbstractItemView::item {{ padding: 7px 5px; border-radius: 6px; color: {k['tekst']}; }}
QComboBox QAbstractItemView::item:selected {{ background: {k['knop']}; color: {k['tekst']}; }}

/* A list to choose from, in a dialog (Open with, Add an app). */
QListWidget#keuzelijst {{ background: {k['vlak']}; border: 1px solid {k['rand']}; border-radius: 12px; padding: 6px;
  outline: 0; font-size: 14px; }}
QListWidget#keuzelijst::item {{ padding: 6px 12px; border-radius: 10px; color: {k['tekst']}; }}
QListWidget#keuzelijst::item:hover {{ background: {k['knop']}; }}
QListWidget#keuzelijst::item:selected {{ {chosen_css('accent_zacht', 'accent_gekozen')} font-weight: 600; }}
{row_ring_css(6, 12, 'QListWidget#keuzelijst')}

/* Sidebar: calm and neutral. The chosen item is bold on a soft surface, not red (redesign 2026-12). */
QListWidget#zijbalk {{ background: transparent; border: none; outline: 0; font-size: 13px; }}
QListWidget#zijbalk::item {{ padding: 7px 10px; border-radius: 8px; margin: 1px 0; color: {k['tekst2']}; }}
/* A section whose sub-page is open (Settings): the text colour, without the tile. (Qt ignores font-weight on an
   ::item: the sidebar's painter in bugos_pages makes it and the chosen row bold.) */
QListWidget#zijbalk::item:checked {{ color: {k['tekst']}; }}
QListWidget#zijbalk::item:hover {{ background: {k['knop']}; color: {k['tekst']}; }}
QListWidget#zijbalk::item:selected {{ {chosen_css('knop')} font-weight: 600; }}
{row_ring_css(7, 10, 'QListWidget#zijbalk')}
QWidget#zijkant {{ background: {k['zijbalk']}; border: none; }}
/* Venster(kopbalk=True), step 3: one top row over the whole width and a thin status line at the bottom. One surface
   per window (docs/BRAND.md): both have the window colour, like the title bar above, and no line under or over them. */
QWidget#vensterkop {{ background: {k['achter']}; border: none; }}
QWidget#statusregel {{ background: {k['achter']}; border: none; }}
QWidget#statusregel QLabel {{ color: {k['tekst3']}; font-size: 12px; }}
/* Venster(titlebar=True): the status line of step 3, 26 px, 11.5 px text, a hairline on top. */
QWidget#statusregel[titlebar="true"] {{ border-top: 1px solid {k['rand']}; }}
QWidget#statusregel[titlebar="true"] QLabel {{ font-size: 8.625pt; }}

QProgressBar {{ background: {k['knop']}; border: none; border-radius: 3px; min-height: 6px; max-height: 6px;
  color: transparent; text-align: center; }}
QProgressBar::chunk {{ border-radius: 3px; background: {k['accent']}; }}
QProgressBar#dun {{ border-radius: 3px; min-height: 6px; max-height: 6px; }}
QProgressBar#dun::chunk {{ background: {k['tekst3']}; border-radius: 3px; }}
QProgressBar#dun[vol="true"]::chunk {{ background: {k['let_op']}; }}

QFrame#rij {{ background: transparent; border-radius: 8px; }}
QFrame#rij[klikbaar="true"]:hover {{ background: {k['knop']}; }}
QFrame#rij[rowtarget="true"] {{ background: {k['vlak_hover']}; }}
QFrame#rij[klikbaar="true"][ring="true"] {{ background: {k['knop']}; border: 2px solid {k['accent']}; }}
QPushButton#rond {{ min-width: 36px; max-width: 36px; min-height: 36px; max-height: 36px; border-radius: 18px;
  background: {k['knop']}; border: none; padding: 0; }}
QPushButton#rond:hover {{ background: {k['knop_hover']}; }}
QPushButton#rond:pressed {{ background: {k['knop_druk']}; }}
QPushButton#rond[ring="true"] {{ border: 2px solid {k['accent']}; min-width: 32px; max-width: 32px; min-height: 32px;
  max-height: 32px; }}
QPushButton#rond:disabled {{ background: transparent; }}
QPushButton#rond_klein {{ min-width: 32px; max-width: 32px; min-height: 32px; max-height: 32px; border-radius: 16px;
  background: transparent; border: none; padding: 0; }}
QPushButton#rond_klein:hover {{ background: {k['knop_hover']}; }}
QPushButton#rond_klein:pressed {{ background: {k['knop_druk']}; }}
QPushButton#rond_klein[ring="true"] {{ border: 2px solid {k['accent']}; min-width: 28px; max-width: 28px;
  min-height: 28px; max-height: 28px; }}
QPushButton#appmenu {{ min-width: 32px; max-width: 32px; min-height: 28px; max-height: 28px; border-radius: 6px;
  background: transparent; border: none; padding: 0; }}
QPushButton#appmenu:hover, QPushButton#appmenu:checked {{ background: {k['knop']}; }}
QPushButton#appmenu[ring="true"] {{ border: 2px solid {k['accent']}; min-width: 28px; max-width: 28px; min-height: 24px;
  max-height: 24px; }}
QPushButton#appmenu::menu-indicator {{ image: none; width: 0; }}
QFrame#segment {{ background: {k['knop']}; border-radius: 8px; border: none; }}
QFrame#segment QPushButton {{ background: transparent; border: none; border-radius: 6px; padding: 0 10px;
  min-height: 26px; max-height: 26px; font-size: 12px; font-weight: 500; color: {k['tekst2']}; }}
QFrame#segment QPushButton:hover:!checked {{ color: {k['tekst']}; }}
QFrame#segment QPushButton:checked {{ background: {k['segment_gekozen']}; color: {k['segment_tekst']}; font-weight: 600; }}
QFrame#segment QPushButton:disabled {{ color: {k['text_off']}; }}
QFrame#segment QPushButton[ring="true"] {{ border: 2px solid {k['accent']}; padding: 0 8px; min-height: 22px;
  max-height: 22px; }}
/* A segment in the window title bar (canvas step 9, Task Manager): items padded 12, regular until chosen. */
QFrame#segment[titlebar="true"] QPushButton {{ padding: 0 12px; font-weight: 400; }}
QFrame#segment[titlebar="true"] QPushButton[ring="true"] {{ padding: 0 10px; }}
QFrame#segment[titlebar="true"] QPushButton:checked {{ background: {k['segment_balk']}; font-weight: 600; }}
QFrame#melding {{ background: {k['knop']}; border-radius: 10px; }}
QFrame#melding[soort="goed"] {{ background: {k['goed_zacht']}; }}
QFrame#melding[soort="fout"] {{ background: {k['fout_zacht']}; }}
QFrame#melding[soort="let_op"] {{ background: {k['let_op_zacht']}; }}
QFrame#actiebalk {{ background: {k['vlak']}; border: 1px solid {k['rand']}; border-radius: 16px; }}
QPushButton#balkknop {{ background: transparent; border: none; border-radius: 8px; padding: 8px 12px;
  font-size: 13px; font-weight: 600; color: {k['tekst']}; }}
QPushButton#balkknop:hover {{ background: {k['knop']}; }}
QPushButton#balkknop:pressed {{ background: {k['knop_hover']}; }}
QPushButton#balkknop:disabled {{ color: {k['text_off']}; }}
QPushButton#balkknop[ring="true"] {{ background: {k['knop']}; border: 2px solid {k['accent']}; padding: 7px 12px; }}
QFrame#streep {{ background: {k['rand']}; min-width: 1px; max-width: 1px; border: none; }}

/* Lijsten met kolommen (Muziek, Uitpakken, ...): een rustige kop zonder het glimmende verloop van Fusion, zoals in
   Taakbeheer, en een zachte kleur onder de muis. */
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: {k['vlak']}; color: {k['tekst2']}; border: none; border-bottom: 1px solid {k['rand']};
  padding: 8px 10px; font-size: 13px; font-weight: 600; }}
QHeaderView::section:hover {{ color: {k['tekst']}; }}
QHeaderView::down-arrow, QHeaderView::up-arrow {{ width: 10px; height: 10px; subcontrol-position: center right;
  right: 6px; }}
QTreeView, QTableView {{ background: {k['vlak']}; border: none; alternate-background-color: {k['vlak']}; }}
QTreeView::item, QTableView::item {{ padding: 4px 2px; border: none; }}
QTableView[ring="true"] {{ border: 2px solid {k['accent']}; }}
QTableView::item:hover {{ background: {k['vlak_hover']}; }}
QTableView::item:selected {{ {chosen_css('accent_zacht')} }}
/* A tree paints the surfaces of its rows and the keyboard's ring itself (Tree and TreeList in bugos_widgets). */
QTreeView {{ selection-background-color: transparent; outline: 0; }}
QTreeView::item {{ padding: 6px 7px; }}
QTreeView::item:selected {{ color: {row_colors(True)['tekst']}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {k['rand_sterk']}; border-radius: 3px; min-height: 40px; }}
QScrollBar::handle:vertical:hover {{ background: {k['tekst3']}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; width: 0; background: none; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px 4px; }}
QScrollBar::handle:horizontal {{ background: {k['rand_sterk']}; border-radius: 3px; min-width: 40px; }}
QScrollBar::handle:horizontal:hover {{ background: {k['tekst3']}; }}

QMenu {{ background: {k['vlak']}; border: 1px solid {k['rand']}; border-radius: 10px; padding: 5px; }}
QMenu::item {{ padding: 7px 22px 7px 10px; border-radius: 6px; color: {k['tekst']}; }}
QMenu::item:selected {{ background: {k['knop']}; }}
QMenu::item:disabled {{ color: {k['text_off']}; }}
QMenu::icon {{ padding-left: 8px; }}
QMenu::separator {{ height: 1px; background: {k['rand']}; margin: 6px 8px; }}
/* D-16: de tooltip volgt het thema (donker vlak in donker, licht in licht), met een rand zodat hij loskomt van wat
   eronder ligt. Eerst was hij omgekeerd (de tekstkleur als achtergrond): een fel licht vlak in het donkere thema. */
QToolTip {{ background: {k['vlak']}; color: {k['tekst']}; border: 1px solid {k['rand_sterk']}; border-radius: 6px; padding: 5px 9px; }}
QCheckBox, QRadioButton {{ spacing: 10px; font-size: 13px; min-height: 28px; }}
/* The box and the circle: 18 px, as in the KDE apps (tools/kvantum/svg_theme.py). Fusion draws them a little darker than
   the window: on a dark window nothing was left of an empty one (B407). */
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; border: 1px solid {k['tekst3']}; border-radius: 6px;
  background: {k['vlak']}; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {k['tekst']}; }}
QCheckBox::indicator:checked {{ border-color: {k['accent']}; background: {k['accent']}; image: url("{k['tick']}"); }}
QRadioButton::indicator:checked {{ border-color: {k['accent']}; background: qradialgradient(cx:0.5, cy:0.5, radius:0.5,
  fx:0.5, fy:0.5, stop:0 {k['accent_tekst']}, stop:0.36 {k['accent_tekst']}, stop:0.46 {k['accent']}, stop:1 {k['accent']}); }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ border-color: {k['rand_sterk']}; background: {k['achter']}; }}
QCheckBox::indicator:checked:disabled {{ border-color: {k['text_off']}; background: {k['text_off']}; }}
QRadioButton::indicator:checked:disabled {{ border-color: {k['text_off']}; background: qradialgradient(cx:0.5, cy:0.5, radius:0.5,
  fx:0.5, fy:0.5, stop:0 {k['vlak']}, stop:0.36 {k['vlak']}, stop:0.46 {k['text_off']}, stop:1 {k['text_off']}); }}
QSlider {{ min-height: 28px; }}
QSlider::groove:horizontal {{ height: 6px; border-radius: 3px; background: {k['schuif_uit']}; }}
QSlider::sub-page:horizontal {{ height: 6px; border-radius: 3px;
  background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF5C50, stop:1 {k['accent']}); }}
QSlider::handle:horizontal {{ width: 18px; height: 18px; margin: -6px 0; border-radius: 9px; background: #FFFFFF;
  border: 1px solid {k['rand_sterk']}; }}
QSlider::groove:horizontal:disabled, QSlider::sub-page:horizontal:disabled {{ background: {k['knop']}; }}
QSlider[ring="true"]::handle:horizontal {{ border: 3px solid {k['accent']}; }}
""") + (_contrast_stijlblad(k) if CONTRAST else "")


def _contrast_stijlblad(k: dict[str, str]) -> str:
    """With a contrast theme every surface has the page colour, so controls and cards show by a clear outline (like
    Windows' contrast themes), and the slider is the theme's accent instead of the red gradient. Selected text and
    rows use the theme's selection colours (CONTRAST_SELECTION, 7:1)."""
    sel, sel_tekst = CONTRAST_SELECTION.get(CONTRAST, (k["accent"], k["accent_tekst"]))
    return schaal_css(f"""
QLineEdit, QTextEdit, QPlainTextEdit, QAbstractItemView {{ selection-background-color: {sel};
  selection-color: {sel_tekst}; }}
QTreeView {{ selection-background-color: transparent; }}
QPushButton {{ border: 1px solid {k['rand_sterk']}; }}
QPushButton[soort="hoofd"] {{ border: 1px solid {k['knop_hoofd']}; }}
QPushButton[ring="true"], QPushButton[soort="rand"][ring="true"] {{ border: 2px solid {k['accent']}; }}
QFrame[kaart="true"], QPushButton#tegel, QPushButton#keuze, QLineEdit, QComboBox, QFrame#segment {{
  border: 1px solid {k['rand_sterk']}; }}
QPushButton#tegel[ring="true"], QPushButton#keuze[ring="true"] {{ border: 2px solid {k['accent']}; }}
/* The chosen part with the keyboard on it: a little smaller, so that the ring around it stands free (_ring_corner). */
QFrame#segment QPushButton:checked[ring="true"] {{ border: 2px solid {k['achter']}; }}
/* A round button that is on (Shuffle, Compare side by side): in light and dark only its icon has another colour. */
QPushButton#rond_klein:checked:enabled {{ {chosen_css('knop')} }}
/* The entry of a menu or of an open list that you are on: the soft surface of light and dark is the page's colour here (B691). */
QMenu::item, QComboBox QAbstractItemView::item {{ border: 2px solid transparent; }}
QMenu::item {{ padding: 5px 20px 5px 8px; }}
QComboBox QAbstractItemView::item {{ padding: 5px 3px; }}
QMenu::item:selected, QComboBox QAbstractItemView::item:selected {{ border-color: {k['accent']}; }}
QMenu#spelermenu::item:selected {{ border-color: white; }}   /* over a film: dark in every theme */
/* What is off has a grey outline, and the chosen part of a segmented choice a grey surface. */
QPushButton:disabled, QPushButton[soort="hoofd"]:disabled, QPushButton[soort="rand"]:disabled, QPushButton#tegel:disabled,
QPushButton#keuze:disabled, QLineEdit:disabled, QComboBox:disabled, QFrame#segment:disabled {{ border-color: {k['rand']}; }}
QFrame#segment QPushButton:checked:disabled, QFrame#segment[titlebar="true"] QPushButton:checked:disabled {{
  background: {k['rand']}; color: {k['achter']}; }}
{tree_arrows_css()}
QCheckBox::indicator:unchecked:enabled, QRadioButton::indicator:unchecked:enabled {{ border-color: {k['rand_sterk']}; }}
QCheckBox::indicator:unchecked:disabled, QRadioButton::indicator:unchecked:disabled {{ border-color: {k['rand']}; }}
QSlider::sub-page:horizontal {{ background: {k['accent']}; }}
QSlider::handle:horizontal {{ background: {k['tekst']}; border: 2px solid {k['achter']}; }}
QSlider::groove:horizontal:disabled, QSlider::sub-page:horizontal:disabled, QSlider::handle:horizontal:disabled {{
  background: {k['rand']}; }}
""")


def _palet(k: dict[str, str]) -> QPalette:
    p = QPalette()
    rollen = {
        QPalette.ColorRole.Window: k["achter"], QPalette.ColorRole.WindowText: k["tekst"],
        QPalette.ColorRole.Base: k["vlak"], QPalette.ColorRole.AlternateBase: k["vlak_hover"],
        QPalette.ColorRole.Text: k["tekst"], QPalette.ColorRole.Button: k["knop"],
        QPalette.ColorRole.ButtonText: k["tekst"], QPalette.ColorRole.Highlight: k["accent"],
        QPalette.ColorRole.HighlightedText: k["accent_tekst"], QPalette.ColorRole.PlaceholderText: k["tekst3"],
        QPalette.ColorRole.ToolTipBase: k["tekst"], QPalette.ColorRole.ToolTipText: k["achter"],
        QPalette.ColorRole.Mid: k["rand"], QPalette.ColorRole.Midlight: k["rand"],
        QPalette.ColorRole.Link: k["accent"],
    }
    if CONTRAST in CONTRAST_SELECTION:   # a contrast theme: its own selection colours (7:1), not the accent
        rollen[QPalette.ColorRole.Highlight], rollen[QPalette.ColorRole.HighlightedText] = CONTRAST_SELECTION[CONTRAST]
    for rol, kleur in rollen.items():
        p.setColor(rol, QColor(kleur))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(k["text_off"]))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(k["text_off"]))
    return p


def _een_naam(naam: str) -> str:
    """Het adres waarop een open programma luistert. In de eigen runtime-map (/run/user/<uid>, alleen voor jou):
    een naam in de gedeelde /tmp kan een ander account op deze computer bezetten (U219)."""
    map_ = os.environ.get("XDG_RUNTIME_DIR", "")
    if map_ and os.path.isdir(map_) and os.stat(map_).st_uid == os.getuid():
        return os.path.join(map_, f"bugos-{naam}")
    return f"bugos-{naam}-{os.getuid()}"


def al_open(naam: str, args: Sequence[str], never_two: bool = False, files: bool = False) -> bool:
    """Is dit programma al open (voor deze gebruiker)? Dan krijgt dat venster de opdracht (bijv. de pagina) en
    komt het naar voren; geef True terug, dan stopt deze tweede start (U208).
    Alleen als het open venster 'ok' terugzegt: hangt het, of is het net aan het afsluiten, dan gewoon een
    nieuw venster (U220).
    never_two: for a program that must not run twice (two Text editors would write the same session). A window that is
    too busy to answer has the request all the same and does it when it is ready, so this start stops there too. Only
    when it lets go of the connection (it is closing) does this start go on (B431).
    files: the arguments are names of files. The open window runs in another folder than the terminal where you typed
    'notes.txt', so it gets the whole name (B441)."""
    if os.environ.get("BUGOS_MEERDERE"):   # voor tests: elke start een eigen venster
        return False
    from PySide6.QtNetwork import QLocalSocket
    sok = QLocalSocket()
    sok.connectToServer(_een_naam(naam))
    if not sok.waitForConnected(300):
        return False
    import json as _json
    if files:
        args = [a if not a or a.startswith("-") or "://" in a else os.path.abspath(os.path.expanduser(a)) for a in args]
    # Het startbewijs van Plasma meegeven: zonder dat mag een Wayland-venster niet naar voren komen (U218).
    bericht = {"args": list(args), "token": os.environ.get("XDG_ACTIVATION_TOKEN", "")}
    sok.write(_json.dumps(bericht).encode() + b"\n")
    sok.flush()
    sok.waitForBytesWritten(500)
    antwoord = b""
    while b"ok" not in antwoord and sok.waitForReadyRead(2000):
        antwoord += bytes(sok.readAll())
    taken = b"ok" in antwoord or (never_two and sok.state() == QLocalSocket.LocalSocketState.ConnectedState)
    sok.disconnectFromServer()
    return taken


def _naar_voren(venster: QWidget, token: str) -> None:
    """Een open venster weer laten zien zoals het was: gemaximaliseerd blijft gemaximaliseerd, alleen
    geminimaliseerd gaat eraf (U217)."""
    if token:
        os.environ["XDG_ACTIVATION_TOKEN"] = token   # Qt gebruikt dit bij activateWindow (Wayland) (U218)
    venster.setWindowState(venster.windowState() & ~Qt.WindowState.WindowMinimized)
    venster.show()
    venster.raise_()
    venster.activateWindow()
    if not token and QGuiApplication.platformName().startswith("wayland"):
        # Zonder startbewijs (gestart vanuit een BugOS-app, zoals 'Apps verwijderen' in Bestanden) mag een venster op
        # Wayland zichzelf niet naar voren halen: het bleef achter het andere venster staan en het leek alsof er niets
        # gebeurde. KWin zelf mag het wel: een scriptje dat dit venster actief maakt. Op de achtergrond (niet wachten).
        import threading
        from bugos_base import kwin_script, naar_voren_script
        threading.Thread(target=kwin_script, args=(naar_voren_script(os.getpid()), "bugos-naar-voren"),
                         daemon=True).start()


def _start_slot(naam: str):
    """Use as 'with _start_slot(naam):' round al_open and _begin_luisteren. One start at a time: of four files opened at
    once from Files, two starts could both see that nothing was open yet, and both went on (B431)."""
    address = _een_naam(naam)
    if address.startswith("/") and not os.environ.get("BUGOS_MEERDERE"):
        import fcntl
        try:
            slot = open(address + ".lock", "w")  # noqa: SIM115  (the caller's 'with' closes it, and that lets go)
            fcntl.flock(slot, fcntl.LOCK_EX)
            return slot
        except OSError:
            pass
    return contextlib.nullcontext()


_VROEG: dict = {}   # naam -> QLocalServer die al luistert terwijl het venster nog gebouwd wordt (U388)


def _begin_luisteren(naam: str, ouder):
    from PySide6.QtNetwork import QLocalServer
    server = QLocalServer(ouder)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(_een_naam(naam))   # een oude, achtergebleven naam (na een crash)
    if not server.listen(_een_naam(naam)):
        return None
    return server


def luister(naam: str, venster: QObject, on_start: Callable[[list[str], str], bool] | None = None) -> None:
    """Een tweede start van dit programma brengt dit venster naar voren (en geeft de opdracht door aan
    venster.tweede_start(args), als het venster dat kent) (U208).
    on_start(args, token): for a program without one main window (the Snipping tool, with the app as 'venster'). It takes
    over what the other start asks, or says False: then that one goes on by itself and is the one from now on (B511).
    Quickly: the other start waits for the answer."""
    if os.environ.get("BUGOS_MEERDERE"):
        return
    server = _VROEG.pop(naam, None) or _begin_luisteren(naam, venster)
    if server is None:
        return
    from PySide6.QtCore import QTimer

    def nieuw() -> None:
        sok = server.nextPendingConnection()
        if sok is None:
            return
        buffer = bytearray()

        def lees() -> None:
            import json as _json
            buffer.extend(bytes(sok.readAll()))
            if b"\n" not in buffer:
                return   # nog niet alles binnen
            try:
                bericht = _json.loads(bytes(buffer).split(b"\n", 1)[0].decode() or "{}")
            except ValueError:
                bericht = {}
            buffer.clear()
            if isinstance(bericht, list):   # het oude formaat
                bericht = {"args": bericht}
            if not isinstance(bericht, dict):
                bericht = {}
            if on_start is not None:
                if sok.waitForDisconnected(0):
                    return   # we were too busy to answer in time, so the other start has done it itself
                if on_start([str(a) for a in bericht.get("args") or []], str(bericht.get("token") or "")):
                    sok.write(b"ok")
                    sok.flush()
                else:
                    server.close()   # (first: that takes the name away, and the other start takes it now)
                    sok.disconnectFromServer()
                return
            # Answer first, then work, and not in here: a large file or a message takes longer than the second start
            # waits, and by the end of it this socket can be gone (B431).
            sok.write(b"ok")
            sok.flush()
            QTimer.singleShot(0, lambda: doe(bericht))

        def doe(bericht: dict) -> None:
            args = [str(a) for a in bericht.get("args") or []]
            _naar_voren(venster, str(bericht.get("token") or ""))   # (first: a message is then seen too)
            if hasattr(venster, "tweede_start"):
                try:
                    venster.tweede_start(args)
                except Exception:  # noqa: BLE001  een rare opdracht mag het open venster niet laten vallen
                    pass
            # Je opent het opnieuw: dan niet meer vanzelf dichtgaan als een klus klaar is (U221).
            for vlag in ("sluit_na", "sluit_na_update"):
                if getattr(venster, vlag, False):
                    setattr(venster, vlag, False)

        sok.readyRead.connect(lees)
        sok.disconnected.connect(sok.deleteLater)
        if sok.bytesAvailable():   # al binnen voor we luisterden (U395)
            lees()

    server.newConnection.connect(nieuw)
    # Kwam er al iets binnen voor de handler er was (bijv. een dialoog vóór het venster)? Dan nu afhandelen (U395).
    while server.hasPendingConnections():
        nieuw()
    venster._een_server = server


# ============================================================ focus ring ===
# Keyboard focus is a 2 px red ring, and only keyboard focus (docs/BRAND.md, "One way to point and choose"), like
# :focus-visible on the web. Qt's own ':focus' in a style sheet is no good for that: it is also true when a window
# opens and Qt hands the focus to its first button (a red ring around the ≡ button or the default button of a dialog
# before anyone touched the keyboard), after a mouse click, and after setFocus() in code.
#
# How it works: Qt itself marks a window with WA_KeyboardFocusChange when the focus moved with Tab, Shift+Tab or a
# shortcut key, and clears it again when the focus moves by mouse or by code. One slot on the app's focusChanged signal
# (no event filter: a Python filter on the whole app cost Task Manager some 30 ms a second) gives the widget that gets
# the focus the dynamic property ring=true when its window has that mark, and takes it off the widget that loses it.
# Style sheets ask for [ring="true"] instead of :focus (text fields keep :focus: you type in them, so their focus
# always shows, as with :focus-visible), and widgets that paint themselves ask ring_zichtbaar(self).
#
# Qt also clears that mark when the focus comes back by itself: a menu, a drop-down list or a dialog closes, or you come
# back from another window. The control that had the ring when you left gets it back then (B695).
#
# The red main button (soort='hoofd') and the one with an outline ('rand') get their ring as a see-through layer around the button, with a small gap, like the
# round buttons in the menus: a border on the button itself was a dark line right on the red. Not a QGraphicsEffect:
# painting after drawSource() in a Python effect crashes PySide when the window is grabbed. The same layer for every
# control that has the accent colour on its edge or surface once it is chosen (a card, a picture, a switch that is on):
# a ring in that colour does not show there (B400). Such a control asks for it with ring_around().
_RING_RUIMTE = 5   # the layer is this much larger than the button on every side: 2 px gap, 2 px ring, 1 px air
RING_PILL = 99     # ring_around: the control has round ends


def ring_around(w: QWidget, corner: int, only_contrast: bool = False) -> None:
    """The keyboard focus ring of this control goes around it, with a gap, and not on its edge. 'corner': the corner of the
    control itself, in px (RING_PILL: round ends). only_contrast: for a control that has an outline there (see _ring_corner);
    in light and dark its ring is on its edge."""
    w.setProperty("ring_corner_contrast" if only_contrast else "ring_corner", corner)


def _ring_corner(w: QWidget) -> int | None:
    """The corner of a control that gets the ring around it; None when its style sheet or its painting shows the ring."""
    corner = w.property("ring_corner")
    if corner is None and CONTRAST:
        corner = w.property("ring_corner_contrast")
    if corner is not None:
        return corner
    if isinstance(w, (QCheckBox, QRadioButton)):
        return 6
    if isinstance(w, QScrollArea):
        return 8    # text that scrolls (a page or a list with stops of its own has ClickFocus)
    if isinstance(w, QPushButton) and w.property("soort") in ("hoofd", "rand"):   # (on the outline of "rand" the ring hardly shows)
        return RING_PILL
    if CONTRAST:    # every control has an outline there already: a ring in its place hardly changes anything
        if isinstance(w, QPushButton) and w.property("soort") is not None:
            return RING_PILL
        if isinstance(w, QComboBox):
            return 8
        if w.property("kaart") == "true":
            return 12
        if w.parentWidget() is not None and w.parentWidget().objectName() == "segment":
            return 6    # (on its edge you do not see it when this part is the chosen one)
        if w.objectName() == "rond_klein" and w.isCheckable():
            return RING_PILL
    return None


class WheelSteps:
    """The movements of a mouse wheel in whole steps. One notch of an ordinary wheel is 120. A touchpad and a fine wheel send
    many small parts: they add up. The other way starts again."""

    def __init__(self, size: int = 120) -> None:
        self.size = size
        self.rest = 0

    def add(self, delta: int) -> int:
        """The steps that this movement (angleDelta) makes complete: more than 0 is up."""
        self.rest = delta if delta * self.rest < 0 else self.rest + delta
        steps = int(self.rest / self.size)
        self.rest -= steps * self.size
        return steps


def accent_on_dark() -> str:
    """The accent colour for what lies on a surface that is dark in every theme (a photo, a film): white when it is a dark colour itself
    (Desert)."""
    return K["accent"] if QColor(K["accent"]).lightness() >= 100 else "#FFFFFF"


def ring_zichtbaar(w: QWidget) -> bool:
    """Does this widget have the keyboard focus, so that it shows its focus ring now?"""
    return w.hasFocus() and w.property("ring") is True


def paint_ring(p: QPainter, r: QRectF, corner: float, color: QColor, inside: bool = False) -> None:
    """The focus ring in the painter of a control: on its edge, or 3 px inside it (on the surface of what is chosen, see row_ring_css)."""
    edge = 4 if inside else 1
    p.setPen(QPen(color, 2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(r.adjusted(edge, edge, -edge, -edge), corner - edge, corner - edge)


def paint_item_ring(p: QPainter, option, r: QRectF, corner: float, color: QColor | None = None, chosen: bool = False) -> None:
    """In the painter of a list: the focus ring on the item you are on, when you came with the keyboard. color: for a list
    that is dark in every theme. chosen: this item has the surface of a chosen row (see row_ring_css)."""
    lijst = option.widget
    if option.state & QStyle.StateFlag.State_HasFocus and lijst is not None and lijst.property("ring") is True:
        inside = bool(chosen and CONTRAST)
        paint_ring(p, r, corner, color or QColor(row_colors(True)["tekst"] if inside else K["accent_gekozen" if chosen else "accent"]), inside)


class FocusRing(QWidget):
    """A 2 px ring in the accent colour 2 px outside a button (round like the button). Clicks go through it."""

    def __init__(self, knop: QWidget, corner: int = 20):
        # In the nearest parent that has room for it: a card often fills its own parent, and a ring in there is cut off.
        # Not outside what scrolls, so that it moves along, and never in a splitter (that makes a pane of every child).
        moves, plek = [knop], knop.parentWidget()
        while not plek.isWindow():
            ouder = plek.parentWidget()
            if not isinstance(plek, QSplitter) and (
                    plek.rect().contains(self._rond(knop, plek)) or isinstance(ouder, QSplitter)
                    or isinstance(ouder.parentWidget(), QAbstractScrollArea)):
                break
            moves.append(plek)
            plek = ouder
        super().__init__(plek)
        self.moves = moves   # what makes it move: the button and the parents in between
        self.knop = knop
        self.corner = corner
        self.setObjectName("bugos_focus_ring")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volg()
        self.show()

    @staticmethod
    def _rond(knop: QWidget, plek: QWidget) -> QRect:
        r = _RING_RUIMTE
        return QRect(knop.mapTo(plek, QPoint(0, 0)), knop.size()).adjusted(-r, -r, r, r)

    def volg(self) -> None:
        self.setGeometry(self._rond(self.knop, self.parentWidget()) & self.parentWidget().rect())
        self.setVisible(self.knop.isVisible())
        self.raise_()

    def paintEvent(self, _e) -> None:  # noqa: N802 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(K.get("accent", "#DE2F3E")), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)   # the middle of the 2 px line, 3 px outside the button
        straal = min(r.height() / 2, self.corner + 3.0)   # as round as the control, plus the gap
        p.drawRoundedRect(r, straal, straal)
        p.end()


class _FocusRingWacht(QObject):
    """Gives the widget with the keyboard focus the property ring=true (and a FocusRing layer for a control that gets it
    around it), and keeps that layer on the control while it moves. One per app (maak_app)."""

    _VOLGEN = (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Hide)

    def __init__(self, ouder: QObject):
        super().__init__(ouder)
        self.ring: FocusRing | None = None

    def _weg(self) -> None:
        import shiboken6
        if self.ring is not None and shiboken6.isValid(self.ring):   # gone with a window that closed: nothing to do
            for w in self.ring.moves:
                if shiboken6.isValid(w):
                    w.removeEventFilter(self)
            self.ring.hide()
            self.ring.deleteLater()
        self.ring = None

    def eventFilter(self, obj, e) -> bool:  # noqa: N802 (Qt name)
        # Only installed on the one control that has a ring around it now, and its parents: follow it when it moves, hides
        # or shows.
        if e.type() in self._VOLGEN and self.ring is not None:
            import shiboken6
            if shiboken6.isValid(self.ring) and shiboken6.isValid(self.ring.knop):
                self.ring.volg()
        return False

    def focus_veranderd(self, oud, nieuw) -> None:
        import shiboken6
        if oud is not None and not shiboken6.isValid(oud):
            oud = None
        other = oud is None or nieuw is None or not shiboken6.isValid(nieuw) or oud.window() is not nieuw.window()
        if oud is not None:
            back = other and oud.property("ring") is True
            oud.setProperty("ring_back", back)
            if back:      # but a window that closes now begins without a ring the next time
                QTimer.singleShot(0, oud, lambda: oud.window().isVisible() or oud.setProperty("ring_back", False))
            _zet_ring(oud, False)
        if self.ring is not None and (not shiboken6.isValid(self.ring) or self.ring.knop is not nieuw):
            self._weg()
        if nieuw is None or not shiboken6.isValid(nieuw):
            return
        venster = nieuw.window()
        if other and nieuw.property("ring_back") is True:
            venster.setAttribute(Qt.WidgetAttribute.WA_KeyboardFocusChange)
        aan = venster is not None and venster.testAttribute(Qt.WidgetAttribute.WA_KeyboardFocusChange)
        _zet_ring(nieuw, aan)
        corner = _ring_corner(nieuw)
        if aan and corner is not None and nieuw.parentWidget() is not None and self.ring is None:
            self.ring = FocusRing(nieuw, corner)
            for w in self.ring.moves:
                w.installEventFilter(self)


def _zet_ring(w: QWidget, aan: bool) -> None:
    """Set or clear ring=true on a widget, and let its style sheet look again (only when it changes)."""
    if (w.property("ring") is True) == aan:
        return
    w.setProperty("ring", aan)
    stijl = w.style()
    stijl.unpolish(w)
    stijl.polish(w)
    w.update()


_RING_WACHT: list[_FocusRingWacht] = []


def _ring_wacht() -> _FocusRingWacht | None:
    import shiboken6
    app = QApplication.instance()
    if app is None:
        return None
    if not _RING_WACHT or not shiboken6.isValid(_RING_WACHT[0]):
        _RING_WACHT[:] = [_FocusRingWacht(app)]
        app.focusChanged.connect(_RING_WACHT[0].focus_veranderd)
    return _RING_WACHT[0]


def focus_ring_volgen(_knop: QWidget | None = None) -> None:
    """Make sure this app gives keyboard focus rings (a Knop calls this; every widget is covered once it runs)."""
    _ring_wacht()


def focus_ring_aan(app: QApplication) -> None:
    """The keyboard focus ring for this app (maak_app does this)."""
    _ring_wacht()


def name_clear_button(field) -> None:
    """Give the x that clears a text field (QLineEdit.setClearButtonEnabled) a name: Qt leaves it nameless, so a
    screen reader only said 'button'. Call it right after setClearButtonEnabled(True)."""
    from PySide6.QtWidgets import QToolButton
    for b in field.findChildren(QToolButton):
        if not b.accessibleName() and not b.text():
            b.setAccessibleName(t("Wissen", "Clear"))


# ================================================================ motion ===
# Soft transitions for the BugOS apps (2026-12, "transitions"): a page that comes into view in a stack (a sidebar or
# tab switch) fades in instead of popping, the switch (Schuif) glides, and buttons have a pressed state one step past
# hover. Only what is cheap: an opacity effect on the new page for a moment, removed again right after.
# Off when KDE's animation speed is 0 (the light mode for slow computers, or someone's own choice), with
# BUGOS_ANIMATIES=0, and on the offscreen platform (tests and screenshots see the final picture at once).
# BUGOS_ANIMATIES=1 turns them on anyway (for a preview).

DUUR_PAGINA = 170   # ms at animation speed 1; KDE's AnimationDurationFactor scales it


def animatie_factor() -> float:
    """KDE's animation speed (kdeglobals [KDE] AnimationDurationFactor; 0 = no animations)."""
    keuze = os.environ.get("BUGOS_ANIMATIES")
    if keuze == "0":
        return 0.0
    if keuze != "1" and QGuiApplication.platformName() in ("offscreen", "minimal"):
        return 0.0
    lees = _kdeglobals_lezer()
    try:
        factor = float((lees("KDE", "AnimationDurationFactor") if lees else None) or 1.0)
    except ValueError:
        factor = 1.0
    return max(0.0, min(factor, 3.0))


def motion_time(ms: int) -> int:
    """How long a movement of ms takes at KDE's animation speed, also when that changed while the program is open (B415).
    0: no movement, straight to the end."""
    return round(ms * (_BEWEGING[0] if _BEWEGING else animatie_factor()))


def vervaag_in(w: QWidget, duur: int = DUUR_PAGINA) -> None:
    """Fade a widget in from transparent (for a page or a panel that appears). Does nothing without animations."""
    from PySide6.QtCore import QEasingCurve, QPropertyAnimation
    from PySide6.QtWidgets import QGraphicsOpacityEffect
    if not motion_time(duur) or w.graphicsEffect() is not None:   # someone else's effect (a shadow): leave it alone
        return
    effect = QGraphicsOpacityEffect(w)
    effect.setOpacity(0.0)
    w.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", effect)
    anim.setDuration(motion_time(duur))
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def klaar() -> None:
        try:
            if w.graphicsEffect() is effect:
                w.setGraphicsEffect(None)   # a lasting effect would slow down every repaint of the page
        except RuntimeError:   # the page is already gone
            pass
    anim.finished.connect(klaar)
    anim.start()


_BEWEGING: list[float] = []   # the animation speed, read when the app starts and when KDE's settings change


class _PaginaOvergang(QObject):
    """Watches the whole app: a page in a QStackedWidget that becomes visible fades in (not the first page of a
    stack, which appears together with its window)."""

    def eventFilter(self, obj, e) -> bool:  # noqa: N802 (Qt name)
        if e.type() == QEvent.Type.Show and isinstance(obj, QWidget):
            from PySide6.QtWidgets import QStackedWidget
            stapel = obj.parentWidget()
            if isinstance(stapel, QStackedWidget) and stapel.currentWidget() is obj and \
                    not obj.property("bugos_geen_overgang"):
                if stapel.property("bugos_gezien"):
                    vervaag_in(obj)
                else:
                    stapel.setProperty("bugos_gezien", True)
        return False


def overgangen_aan(app: QApplication) -> None:
    """Soft page transitions in this app (maak_app does this). A page can opt out with the property
    bugos_geen_overgang=True (a video or a live preview that should not be drawn through an effect)."""
    _BEWEGING[:] = [animatie_factor()]
    if _BEWEGING[0] <= 0 or app.property("bugos_overgangen"):
        return
    filt = _PaginaOvergang(app)
    app.installEventFilter(filt)
    app.setProperty("bugos_overgangen", True)


# Where the .desktop files of the BugOS apps are: /usr/share/applications next to /usr/lib/bugos/python (in the
# repository: system_files/usr/share/applications, so the tests read the same files).
APPLICATIONS = Path(__file__).resolve().parents[3] / "share" / "applications"


def desktop_entry(desktop_id: str) -> dict[str, str]:
    """The keys of the [Desktop Entry] group of a BugOS app's .desktop file; empty when there is no such file."""
    try:
        text = (APPLICATIONS / f"{desktop_id}.desktop").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    entry: dict[str, str] = {}
    group = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            group = line[1:-1]
        elif group == "Desktop Entry" and "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            entry.setdefault(key.strip(), value.strip())
    return entry


def app_identity(desktop_file: str) -> tuple[str, str, str]:
    """(desktop id, icon name, app name) of a BugOS app, from its .desktop file.

    The desktop id is the file name without '.desktop': Qt makes it the window's app id on Wayland, and KWin finds
    the .desktop file by it, for the icon in the title bar, the taskbar and Alt+Tab and the app's name. So the icon
    the app gives its own windows is the Icon= of that same file, never a guess from the name. The name (Name, or
    Name[nl] in Dutch) is the title of a window that has no title of its own."""
    desktop_id = desktop_file.removesuffix(".desktop")
    entry = desktop_entry(desktop_id)
    name = entry.get("Name", "")
    return desktop_id, entry.get("Icon", desktop_id), t(entry.get("Name[nl]", name), name) if name else ""


def maak_app(naam: str, bureaublad_bestand: str, args: Sequence[str], een_keer: bool | Callable[[], str] = False,
             never_two: bool = False, files: bool = False) -> QApplication:
    """Maak de QApplication met de BugOS-stijl (licht of donker, vanzelf).
    een_keer: is het programma al open, dan komt dat venster naar voren en stopt deze start (U208). A function: it gives
    the name to look for, for a program that is not one for the whole account (the Snipping tool: one per session, B511).
    never_two: with een_keer, also when that window is too busy to answer; files: it opens files (see al_open)."""
    global DONKER, SCHAAL
    app = QApplication(list(args))
    if een_keer:
        one = een_keer() if callable(een_keer) else naam
        app.setProperty("bugos_een_keer", one)
        with _start_slot(one):
            if al_open(one, list(args)[1:], never_two, files):
                raise SystemExit(0)
            # Meteen luisteren, nog vóór het venster gebouwd is: een tweede start in die tijd (dubbelklik op het
            # snelmenu) opende anders een tweede venster (U388). Wat dan binnenkomt, wordt afgehandeld zodra het
            # venster er is (de tweede start wacht tot 2 s op 'ok').
            if not os.environ.get("BUGOS_MEERDERE"):
                vroeg = _begin_luisteren(one, app)
                if vroeg is not None:
                    _VROEG[one] = vroeg
    app.setApplicationName(naam)
    # The app's own icon, from its .desktop file: the title bar (the icon on the left), the taskbar and Alt+Tab show
    # the same tile as the start menu. Never setApplicationDisplayName: Qt would then add " — <name>" to every window
    # title, and the icon already says which app it is.
    desktop_id, icon_name, app_name = app_identity(bureaublad_bestand)
    app.setDesktopFileName(desktop_id)
    app.setWindowIcon(QIcon.fromTheme(icon_name, QIcon.fromTheme("bugos-logo", QIcon("/usr/share/bugos/logo.svg"))))
    app.setProperty("bugos_app_name", app_name)
    _laad_lettertypes()
    global ZWART_AAN, CONTRAST
    DONKER = _kies_thema(app)
    CONTRAST = systeem_contrast()
    ZWART_AAN = DONKER and not CONTRAST and systeem_zwart()
    K.clear()
    K.update(thema_kleuren(DONKER, ZWART_AAN, CONTRAST))
    app.setStyle("Fusion")
    app.setPalette(_palet(K))
    # Inter is de BugOS-letter; gebruik hem als het systeem een algemene letter geeft.
    f = app.font()
    SCHAAL = letter_schaal(f)
    if f.family() in ("Sans Serif", "DejaVu Sans", "Noto Sans", "Cantarell", "") and \
            "Inter" in QFontDatabase.families():
        f.setFamily("Inter")
    f.setPixelSize(px(14))
    app.setFont(f)
    app.setStyleSheet(_stijlblad(K))
    focus_ring_aan(app)
    overgangen_aan(app)
    # De teksten van BugOS zijn Nederlands of Engels, dus van links naar rechts. Zonder dit draait Qt het hele
    # venster om zodra KDE een Arabische vertaling laadt: pijlen en schuifjes de verkeerde kant op (U275).
    app.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    # Licht/donker live volgen: zet iemand het om (snelmenu, Instellingen, Welkom), dan kleurt dit venster
    # meteen mee in plaats van pas na opnieuw openen (A-03, B-10).
    app.setProperty("bugos_stijl", _stijl_adres(app))   # onze stijl, zie zet_thema
    _volg_systeem(app)
    return app


# ========================================================= licht/donker live ===
# Een BugOS-app kiest zijn kleuren bij het starten (maak_app). Zet iemand daarna licht/donker om, dan volgt de
# app nu meteen (A-03, B-10): zet_thema() vult K opnieuw, zet het palet en het stijlblad van de app opnieuw, en
# vraagt elk venster en onderdeel dat zijn kleuren zelf 'vastlegde' om ze opnieuw te zetten.
#
# Hoe een onderdeel meedoet: geef het een methode thema_veranderd(). zet_thema() roept die aan bij elk
# onderdeel dat er een heeft (bijvoorbeeld een venster dat zijn eigen stijlblad maakt, of een Chip met een
# vaste kleur). Wat in paintEvent K leest, hoeft niets te doen: dat tekent bij de volgende keer vanzelf goed.
# De BugOS-lijnicoontjes (lijn_icoon) tekenen zichzelf ook live; een QLabel met een icoontje krijgt het via
# zet_label_icoon(), dan tekent zet_thema() het opnieuw.


def _stijl_adres(app: QApplication) -> int:
    """Het geheugenadres van de stijl van de app (0 zonder stijl): zo zien we of iemand anders hem verving."""
    import shiboken6
    stijl = app.style()
    return int(shiboken6.getCppPointer(stijl)[0]) if stijl is not None else 0


def zet_thema(donker: bool, app: QApplication | None = None, zwart: bool | None = None,
              contrast: str | None = None) -> bool:
    """Zet de kleuren van deze app op licht of donker, terwijl hij open is. True als er iets veranderde.
    zwart: dark with true black (OLED); None keeps what it was. contrast: a contrast theme (a key of CONTRAST_THEMES,
    "" for none); None keeps what it was. A contrast theme decides dark or light itself.

    Ook als het thema hetzelfde bleef, zetten we de stijl (Fusion) en het palet terug: KDE kan bij een wissel
    van de programmastijl (bugos-theme stuurt StyleChanged, A-01) zijn eigen stijl en palet in de app zetten."""
    global DONKER, ZWART_AAN, CONTRAST
    app = app or QApplication.instance()
    if app is None:
        return False
    if _stijl_adres(app) != app.property("bugos_stijl"):
        # KDE zette (na StyleChanged) een andere stijl in de app (Kvantum); BugOS-apps tekenen op Fusion.
        # Herkennen aan het adres van de stijl: met een stijlblad is app.style() Qt's stijlblad-laag (zonder
        # naam), en die maakt Qt alleen nieuw als er een andere stijl onder komt.
        app.setStyle("Fusion")
        app.setStyleSheet(_stijlblad(K))
        app.setProperty("bugos_stijl", _stijl_adres(app))
    contrast = CONTRAST if contrast is None else (contrast if contrast in CONTRAST_THEMES else "")
    if contrast:
        donker = contrast_is_dark(contrast)
    zwart = ZWART_AAN if zwart is None else zwart
    zwart = bool(zwart and donker and not contrast)
    if donker == DONKER and zwart == ZWART_AAN and contrast == CONTRAST:
        app.setPalette(_palet(K))
        return False
    DONKER, ZWART_AAN, CONTRAST = donker, zwart, contrast
    K.clear()
    K.update(thema_kleuren(donker, zwart, contrast))
    app.setPalette(_palet(K))
    app.setStyleSheet(_stijlblad(K))
    app.setProperty("bugos_stijl", _stijl_adres(app))   # ons eigen nieuwe stijlblad is geen vreemde stijl
    _LIJN_CACHE.clear()
    for w in app.allWidgets():
        doe = getattr(w, "thema_veranderd", None)
        if callable(doe):
            try:
                doe()
            except RuntimeError:   # het onderdeel is net weggegooid (C++ al weg): overslaan
                pass
            except Exception:  # noqa: BLE001  (één onderdeel dat faalt, mag de rest van het venster niet tegenhouden)
                import traceback
                traceback.print_exc()
        bewaard = getattr(w, "_bugos_icoon", None)
        if bewaard is not None and isinstance(w, QLabel):
            try:
                zet_label_icoon(w, *bewaard)
            except RuntimeError:
                pass
    for w in app.allWidgets():
        w.update()   # opnieuw tekenen: paintEvent leest de nieuwe K, lijnicoontjes de nieuwe kleur
    return True


def _volg_systeem(app: QApplication) -> None:
    """Houd kdeglobals in de gaten: verandert het kleurenschema, dan zet_thema().

    Waarom het bestand en niet alleen Qt's colorSchemeChanged: BugOS-apps zetten hun eigen palet, en Qt meldt
    niet altijd een wissel tussen twee schema's van KDE. Het bestand is de plek waar bugos-theme (en KDE) de
    keuze opschrijft. KDE schrijft kdeglobals door een nieuw bestand op zijn plek te zetten; dan raakt de
    wachter het bestand kwijt, dus na elke melding zetten we hem opnieuw. Een korte timer (300 ms) voegt de
    meldingen van één wissel samen (kleurenschema, stijl, Plasma-stijl schrijven allemaal in kdeglobals).
    BUGOS_THEMA=licht/donker (voorbeelden, tests): vast thema, niet volgen."""
    if _vast_thema():
        return
    from PySide6.QtCore import QFileSystemWatcher, QTimer
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    bestand = config / "kdeglobals"
    wachter = QFileSystemWatcher(app)
    timer = QTimer(app)
    timer.setSingleShot(True)
    timer.setInterval(300)

    def bewaak() -> None:
        # Het bestand als het er is; anders de dichtstbijzijnde map die er al is (een nieuw account heeft soms
        # nog geen ~/.config): dan zien we het bestand of de map verschijnen en kijken we daarna verder.
        if bestand.is_file():
            if str(bestand) not in wachter.files():
                wachter.addPath(str(bestand))
            return
        map_ = config
        while not map_.is_dir() and map_.parent != map_:
            map_ = map_.parent
        if map_.is_dir() and str(map_) not in wachter.directories():
            wachter.addPath(str(map_))

    def kijk() -> None:
        bewaak()
        overgangen_aan(app)
        nu = systeem_donker()
        if nu is not None:
            zet_thema(nu, app, zwart=nu and systeem_zwart(), contrast=systeem_contrast())

    wachter.fileChanged.connect(lambda _p: timer.start())
    wachter.directoryChanged.connect(lambda _p: timer.start())
    timer.timeout.connect(kijk)
    try:   # Qt 6.5+: KDE meldt ook zelf een wissel van licht/donker
        app.styleHints().colorSchemeChanged.connect(lambda *_a: timer.start())
    except AttributeError:
        pass
    bewaak()
    app._bugos_thema_wachter = (wachter, timer)   # bewaren: anders ruimt Python ze op


def zet_label_icoon(lbl: QLabel, ic, maat: int | QSize) -> None:
    """Zet een icoontje als plaatje in een QLabel, en onthoud het zodat zet_thema() het opnieuw tekent.

    ic: een QIcon, of een functie die er een geeft (zoals logo_icoon: in donker een ander logo)."""
    lbl._bugos_icoon = (ic, maat)
    icoon_ = ic() if callable(ic) else ic
    lbl.setPixmap(icoon_.pixmap(maat if isinstance(maat, QSize) else QSize(maat, maat)))


# ========================================================= op het scherm ===
# Een venster mag nooit groter zijn dan het scherm: op een laptop van 1280x800 bij 150 % is er maar 853 x 485 vrij.
# Valt de onderkant eraf, dan zie je de knop 'Volgende' niet meer en kom je niet verder (Bugie-test).

TAAKBALK = 48    # de BugOS-taakbalk onderin (logische px, zie de plasma-indeling: 2 * floor(gridUnit * 2.7 / 2))
TITELBALK = 40   # ruimte voor de titelbalk die KWin boven het venster zet (Breeze, zonder randen: ~30 px)


def vrije_ruimte(scherm=None) -> QRect | None:
    """Waar een venster mag staan: het scherm zonder de taakbalk. Onder Wayland weet Qt niet waar de taakbalk staat
    (availableGeometry is dan het hele scherm): dan trekken we hem er zelf af."""
    scherm = scherm or QGuiApplication.primaryScreen()
    if scherm is None:
        return None
    vrij = scherm.availableGeometry()
    if vrij.width() <= 0 or vrij.height() <= 0:
        return None
    if vrij == scherm.geometry():
        vrij = vrij.adjusted(0, 0, 0, -min(TAAKBALK, vrij.height() // 4))
    return vrij


def schermmaat(maat: tuple[int, int], minimum: tuple[int, int] | None = None, scherm=None
               ) -> tuple[tuple[int, int], tuple[int, int] | None]:
    """(maat, minimum) van een venster, ingekort tot wat er op het scherm vrij is (met de titelbalk erbij)."""
    vrij = vrije_ruimte(scherm)
    if vrij is None:
        return maat, minimum
    b, h = vrij.width(), max(200, vrij.height() - TITELBALK)
    maat = (min(maat[0], b), min(maat[1], h))
    if minimum is not None:
        minimum = (min(minimum[0], b), min(minimum[1], h))
    return maat, minimum


def pas_in_scherm(venster: QWidget) -> None:
    """Maak een venster dat te groot is (Welkom 1000x680, Hulp 880x760 ...) zo groot als er op het scherm vrij is.
    Een venster zonder eigen maat laat Qt zelf passen (adjustSize)."""
    if not venster.isWindow() or venster.windowState() & (Qt.WindowState.WindowMaximized | Qt.WindowState.WindowFullScreen):
        return
    scherm = venster.screen() if hasattr(venster, "screen") else None
    (b, h), minimum = schermmaat((venster.width(), venster.height()),
                                 (venster.minimumWidth(), venster.minimumHeight()), scherm)
    if minimum is not None and minimum != (venster.minimumWidth(), venster.minimumHeight()):
        venster.setMinimumSize(*minimum)
    if venster.testAttribute(Qt.WidgetAttribute.WA_Resized) and (b, h) != (venster.width(), venster.height()):
        venster.resize(b, h)


def uitvoeren(app: QApplication, venster: QWidget) -> int:
    """Toon het venster, wacht tot de gebruiker klaar is en ruim netjes op.

    Het venster moet weg zijn vóórdat de app verdwijnt, anders crasht Qt bij
    het afsluiten. Geef daarom het venster direct mee: uitvoeren(app, Venster())."""
    if app.property("bugos_een_keer"):
        luister(str(app.property("bugos_een_keer")), venster)
    if not venster.windowTitle():
        # Without a title, Qt would show the program name ('bugos-settings'): use the app's name instead.
        venster.setWindowTitle(str(app.property("bugos_app_name") or ""))
    pas_in_scherm(venster)   # elk venster past op het scherm, met zijn titelbalk erbij (U133)
    venster.show()
    code = app.exec()
    server = getattr(venster, "_een_server", None)
    if server is not None:
        server.close()   # wie nu start, krijgt een eigen venster in plaats van niets (U220)
    venster.hide()
    if getattr(venster, "cannot_stop", None) and venster.cannot_stop():
        # Something of it waits for a drive that does not answer, and Qt would wait for that here, for good (B667). What has
        # to be saved is saved by now: closeEvent() did that.
        _sys.stdout.flush()
        os._exit(code)
    venster.deleteLater()
    del venster
    import gc
    gc.collect()
    return code


def kleur(naam: str) -> QColor:
    return QColor(K.get(naam, naam))


# ============================================================ lijn-iconen ===
# Eigen BugOS-pictogrammen: 24 x 24, lijn van 2, ronde uiteinden. Dezelfde
# stijl als op de website, zodat alles één familie is. Gebruik: "lijn:naam".

LIJN = {
    "ster": '<path d="M12 3.6l2.6 5.2 5.7.8-4.1 4 1 5.7L12 16.6l-5.2 2.7 1-5.7-4.1-4 5.7-.8z"/>',
    "wereld": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.3 2.5 3.5 5.3 3.5 8.5s-1.2 6-3.5 8.5c-2.3-2.5-3.5-5.3-3.5-8.5s1.2-6 3.5-8.5z"/>',
    "document": '<path d="M7 3.5h6.5l4.5 4.5v11.5a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1z"/><path d="M13.5 3.5V8H18M9 12.5h6M9 16h4"/>',
    "foto": '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="10" r="1.5"/><path d="m4 17.5 5-4.5 3.5 3 3-2.5 4.5 4"/>',
    "muziek": '<path d="M9 17.5V6.5l10-2v11"/><circle cx="6.5" cy="17.5" r="2.5"/><circle cx="16.5" cy="15.5" r="2.5"/>',
    "spel": '<path d="M7 8.5h10a4.5 4.5 0 0 1 4.5 4.5v1a2.5 2.5 0 0 1-4.4 1.6L15.5 14h-7l-1.6 1.6A2.5 2.5 0 0 1 2.5 14v-1A4.5 4.5 0 0 1 7 8.5z"/><path d="M7.5 10.5v3M6 12h3M15.5 11.5h.01M17.5 12.5h.01"/>',
    "praten": '<path d="M5.5 4.5h13a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H11l-4.5 3.5v-3.5h-1a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z"/>',
    "leren": '<path d="M2.5 9.5 12 5l9.5 4.5L12 14z"/><path d="M6.5 11.5v4c1.4 1.5 3.3 2.5 5.5 2.5s4.1-1 5.5-2.5v-4M21.5 9.5v4.5"/>',
    "handig": '<path d="M14.7 6.3a3.8 3.8 0 0 0 5 5L12 19a2.1 2.1 0 0 1-3-3l7.7-7.7a3.8 3.8 0 0 1-2-2z"/>',
    "code": '<path d="m8.5 8-4 4 4 4M15.5 8l4 4-4 4M13.5 5.5l-3 13"/>',
    "terminal": '<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="m7 9.5 3 2.5-3 2.5M12.5 15h4.5"/>',
    # Speciale tekens (bugos-tekens): de groepen in de zijbalk.
    "aanhaling": '<path d="M5 17.5c2-1 3.5-3 3.5-6V7H5v4.5h3.5M14 17.5c2-1 3.5-3 3.5-6V7H14v4.5h3.5"/>',
    "euro": '<path d="M17.5 6.5A7 7 0 1 0 17.5 17.5M4.5 10.5h9M4.5 13.5h9"/>',
    "som": '<path d="M5 7.5h5M7.5 5v5M14 7.5h5M5.5 15l4 4M9.5 15l-4 4M14 15.5h5M14 18.5h5"/>',
    "getal": '<path d="M10 4 8 20M16 4l-2 16M4.5 9h15M4 15h15"/>',
    "pijlen": '<path d="M4 8.5h15l-3.5-3.5M20 15.5H5l3.5 3.5"/>',
    "omega": '<path d="M4.5 19.5h5v-2.2a7 7 0 1 1 5 0v2.2h5"/>',
    "vormen": '<rect x="3.5" y="13" width="7.5" height="7.5" rx="1.2"/><circle cx="16.8" cy="16.8" r="3.7"/><path d="M12 3.5 16.5 10.5h-9z"/>',
    # Music: a playlist (lines with a note) and a radio (a box with a speaker and an aerial).
    "afspeellijst": '<path d="M3 6h12M3 11h12M3 16h7"/><path d="M19 17V7.5l2.5-1"/><circle cx="16.5" cy="17" r="2.5"/>',
    "radio": '<rect x="3" y="8" width="18" height="12" rx="2"/><path d="M7 8l10-4.5"/><circle cx="15.5" cy="14" r="2.5"/>'
             '<path d="M6.5 12h4M6.5 16h4"/>',
    # Photos: crop (two corner brackets that overlap) and compare (two photos side by side).
    "bijsnijden": '<path d="M7 3v12.5a1.5 1.5 0 0 0 1.5 1.5H21M3 7h12.5A1.5 1.5 0 0 1 17 8.5V21"/>',
    "vergelijken": '<rect x="3" y="5" width="7.5" height="14" rx="1.5"/><rect x="13.5" y="5" width="7.5" height="14" rx="1.5"/>',
    "kader": '<rect x="4" y="4" width="16" height="16" rx="1.5"/><path d="M12 4v16M4 12h16"/>',
    "smiley": '<circle cx="12" cy="12" r="9"/><path d="M8.5 14.5a4.5 4.5 0 0 0 7 0M9 9.5h.01M15 9.5h.01"/>',
    "hart": '<path d="M12 20s-7.5-4.6-7.5-10.2A4.1 4.1 0 0 1 12 7.4a4.1 4.1 0 0 1 7.5 2.4C19.5 15.4 12 20 12 20z"/>',
    "dier": '<circle cx="6.5" cy="10.5" r="1.7"/><circle cx="10" cy="6.5" r="1.7"/><circle cx="14" cy="6.5" r="1.7"/><circle cx="17.5" cy="10.5" r="1.7"/><path d="M12 12c-3 0-5.5 3.6-5.5 5.6 0 1.5 1.3 2.5 2.9 2.1.9-.2 1.7-.6 2.6-.6s1.7.4 2.6.6c1.6.4 2.9-.6 2.9-2.1 0-2-2.5-5.6-5.5-5.6z"/>',
    "eten": '<path d="M4.5 9h12v4a5.5 5.5 0 0 1-5.5 5.5h-1A5.5 5.5 0 0 1 4.5 13zM16.5 10.5h1.5a2.5 2.5 0 0 1 0 5h-1.8M8 3.5v2.5M12 3.5v2.5"/>',
    "vlag": '<path d="M5.5 21V4M5.5 4.5h11l-2.5 4 2.5 4h-11"/>',
    # Een grote vonk met een kleintje erbij: het onderwerp AI in de Winkel (store.json). Geen logo van een bedrijf,
    # wel het teken dat veel apps voor 'AI' gebruiken, in de BugOS-lijnstijl. De grote vonk staat iets links en
    # lager, zodat het geheel (met het kleintje rechtsboven) in het midden van het 24-raster valt.
    "ai": '<path d="M10.5 5.5c.5 4.3 2.7 6.5 7 7-4.3.5-6.5 2.7-7 7-.5-4.3-2.7-6.5-7-7 4.3-.5 6.5-2.7 7-7z"/>'
          '<path d="M18.5 4v4M16.5 6h4"/>',
    "vink": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "huis": '<path d="M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5h-5v5H5a1 1 0 0 1-1-1z"/>',
    "schakelaar": '<rect x="2.5" y="7" width="19" height="10" rx="5"/><circle cx="16.5" cy="12" r="2.5"/>',
    "computer": '<rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="M8.5 20h7M12 16.5V20"/>',
    # Een envelop: e-mail (Haal alles van je oude pc: Thunderbird en Outlook).
    "mail": '<rect x="3.5" y="5.5" width="17" height="13" rx="2"/><path d="m4 7.5 8 6 8-6"/>',
    "wifi": '<path d="M2.8 9.2a13.5 13.5 0 0 1 18.4 0M5.8 12.6a9 9 0 0 1 12.4 0M8.9 16a4.6 4.6 0 0 1 6.2 0M12 19.4h.01"/>',
    "wifi_goed": '<path d="M2.8 9.2a13.5 13.5 0 0 1 18.4 0" opacity="0.3"/><path d="M5.8 12.6a9 9 0 0 1 12.4 0M8.9 16a4.6 4.6 0 0 1 6.2 0M12 19.4h.01"/>',
    "wifi_zwak": '<path d="M2.8 9.2a13.5 13.5 0 0 1 18.4 0M5.8 12.6a9 9 0 0 1 12.4 0" opacity="0.3"/><path d="M8.9 16a4.6 4.6 0 0 1 6.2 0M12 19.4h.01"/>',
    # Een netwerkstekker met kabel: voor 'verbonden via de kabel' (A-09), zodat een pc zonder wifi geen wifi-teken krijgt.
    "kabel": '<rect x="7" y="3.5" width="10" height="9" rx="1.5"/><path d="M10 3.5v3M14 3.5v3M9.5 12.5v2.5h5v-2.5M12 15v5.5"/>',
    "bluetooth": '<path d="m7 7.5 10 9-5 4.5V3l5 4.5-10 9"/>',
    "geluid": '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M15.5 9a4.2 4.2 0 0 1 0 6M18.3 6.4a8 8 0 0 1 0 11.2"/>',
    "printer": '<path d="M7 8.5V3.5h10v5"/><rect x="3.5" y="8.5" width="17" height="8" rx="2"/><path d="M7 13.5h10v7H7z"/>',
    "opslag": '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><path d="M3.5 13.5h17M7.5 16.3h.01M10.5 16.3h.01"/>',
    # Drives, one look per kind (Files sidebar, Storage, Disks; the icon theme takes them too, tools/icons/places).
    # The drive BugOS runs from: the drive with a small ladybug (body and the line between the wings) on top.
    "systeemschijf": '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><path d="M3.5 13.5h17M7.5 16.3h.01M10.5 16.3h.01"/>'
                     '<circle cx="12" cy="9.2" r="2.2"/><path d="M12 7v4.4"/>',
    # A solid-state drive (SATA SSD or NVMe): a flat stick with two memory chips.
    "ssd": '<rect x="2.5" y="7" width="19" height="10" rx="2"/><rect x="5.5" y="10" width="4.5" height="4" rx=".8"/>'
           '<rect x="12" y="10" width="4.5" height="4" rx=".8"/><path d="M19 10.5v3"/>',
    # A hard disk with a spinning platter: the case, the platter and its middle, and the arm.
    "hdd": '<rect x="4" y="3" width="16" height="18" rx="2.5"/><circle cx="12" cy="10.5" r="4.5"/>'
           '<path d="M12 10.5h.01M8 17.5h.01M15.5 13l1.5 4"/>',
    # An external drive: a portable drive with its cable.
    "schijf_extern": '<rect x="3.5" y="3" width="11" height="15" rx="2.5"/><path d="M7 14.5h4"/>'
                     '<path d="M9 18v1a2 2 0 0 0 2 2h6.5a2 2 0 0 0 2-2V9.5M18 6.5h3v3h-3z"/>',
    # A network drive: a drive with the network line under it.
    "netwerkschijf": '<rect x="3.5" y="3" width="17" height="10" rx="2.5"/><path d="M7.5 8h.01M10.5 8h.01"/>'
                     '<path d="M12 13v4.5M3.5 20h6M14.5 20h6"/><circle cx="12" cy="20" r="2"/>',
    "wolk": '<path d="M17.5 19H8.5a5.5 5.5 0 1 1 5.3-7h1.2l1.3-.5a4 4 0 0 1 1.2 7.5z"/>',
    # Disks (bugos-disks): two drives on top of each other, like tools/icons/places_svg.py EIGEN["schijven"].
    "schijven": '<rect x="3.5" y="3.5" width="17" height="7.5" rx="2"/><rect x="3.5" y="13" width="17" height="7.5" rx="2"/>'
                '<path d="M7.5 7.25h.01M10.5 7.25h.01M7.5 16.75h.01M10.5 16.75h.01"/>',
    # A graphics card: the board with a fan, and the connector pins below (the Store's Drivers page, Task manager).
    "videokaart": '<rect x="2.5" y="6" width="19" height="10" rx="2"/><circle cx="9" cy="11" r="2.5"/>'
                  '<path d="M15 9.5h3.5M15 12.5h3.5M6 16v2.5M10 16v2.5M14 16v2.5"/>',
    "verversen": '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4v4.5H15"/>',
    "schijf": '<rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M9.5 6.5h5M12 17.5h.01"/>',
    "klok": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "terug": '<path d="M9 7 4.5 11.5 9 16"/><path d="M5 11.5h9.5a5 5 0 0 1 0 10H12"/>',
    "film": '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><path d="m10 9.5 4.5 2.5-4.5 2.5z"/>',
    "download": '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14"/>',
    # A pin (Quick access in Files): the head, the body and the needle.
    "punaise": '<path d="M9 3.5h6M10 3.5v5l-3 4h10l-3-4v-5M12 12.5v8"/>',
    "map": '<path d="M3.5 7a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
    # Een doos (deksel en bak): een programma (.exe, .deb ...) of een archief (.zip) in Bestanden, zoals in het
    # pictogramthema (tools/icons/places_folders.py, EIGEN["doos"]). Eerst tekende Bestanden daar een map (D-15).
    "doos": '<rect x="3.5" y="4.5" width="17" height="4.5" rx="1.5"/><path d="M5 9v9.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V9M10 12.5h4"/>',
    "map-plus": '<path d="M3.5 7a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><path d="M12 10.5v6M9 13.5h6"/>',
    "links": '<path d="m14.5 5.5-6.5 6.5 6.5 6.5"/>',
    "rechts": '<path d="m9.5 5.5 6.5 6.5-6.5 6.5"/>',
    "prullenbak": '<path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 12a1.5 1.5 0 0 0 1.5 1.5h6a1.5 1.5 0 0 0 1.5-1.5l1-12M10 11v6M14 11v6"/>',
    "uitwerpen": '<path d="M12 4.5 4.5 13h15z"/><path d="M5 18.5h14"/>',
    "usb": '<path d="M8 10.5V4.5h8v6"/><rect x="6" y="10.5" width="12" height="10" rx="2.5"/><path d="M10.5 7h.01M13.5 7h.01"/>',
    "kopieer": '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>',
    "plak": '<rect x="5" y="4.5" width="14" height="16" rx="2"/><path d="M9 4.5V3.5h6v1M9 10h6M9 13.5h6M9 17h3"/>',
    "schaar": '<circle cx="6.5" cy="7" r="2.5"/><circle cx="6.5" cy="17" r="2.5"/><path d="M8.7 8.3 19.5 18M8.7 15.7 19.5 6"/>',
    "potlood": '<path d="M4.5 19.5 5.5 15 15.5 5a2.1 2.1 0 0 1 3 3l-10 10z"/><path d="m13.5 7 3 3"/>',
    "openen": '<path d="M13.5 4.5h6v6M19.5 4.5 11 13M17.5 13.5v5a1.5 1.5 0 0 1-1.5 1.5H6a1.5 1.5 0 0 1-1.5-1.5V8A1.5 1.5 0 0 1 6 6.5h5"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.8v.01"/>',
    "oog": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
    "kruis": '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    "uitroep": '<path d="M12 3.8 2.8 19.5h18.4z"/><path d="M12 9.5v4.5M12 16.8v.3"/>',
    "zoek": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    # Settings: the sidebar and rows that had the icon of something else.
    "taakbalk": '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M3 15h18M9.5 17.3h.01M12 17.3h.01M14.5 17.3h.01"/>',
    "sneltoets": '<rect x="3.5" y="3.5" width="17" height="17" rx="3.5"/><path d="m8 14 4-4.5 4 4.5"/>',
    "schild": '<path d="M12 3.5 5 6v5.5c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6z"/>',
    "sleutel": '<circle cx="8" cy="15.5" r="4"/><path d="m11 12.5 8.5-8.5M15.5 8l3 3"/>',
    "standaard_app": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.8"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.8"/>'
                     '<rect x="4" y="13.5" width="6.5" height="6.5" rx="1.8"/><path d="m13.5 17 2.3 2.3 4.2-4.6"/>',
    "geschiedenis": '<path d="M4 12a8 8 0 1 0 2.6-5.9L4 8.5M4 4v4.5h4.5M12 8v4.3l2.8 1.7"/>',
    "microfoon_uit": '<path d="M9 9v2.5a3 3 0 0 0 4.7 2.5M15 11.2V6.5a3 3 0 0 0-5.7-1.3M5.5 11.5a6.5 6.5 0 0 0 10.7 5M18.5 11.5a6.5 6.5 0 0 1-.6 2.7'
                     'M12 18v2.5M9 20.5h6M4 3.5l16 17"/>',
    "linkshandig": '<rect x="7" y="3.5" width="10" height="17" rx="5"/><path d="M12 3.5v7M7 10.5h10"/>'
                   '<path d="M8.3 9.5V8.5A4 4 0 0 1 11 4.7v4.8z" fill="{k}" stroke="none"/>',
    "scrollen": '<path d="M12 4v16M8 7.5 12 3.5l4 4M8 16.5l4 4 4-4"/>',
    "tabel": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M3.5 9.5h17M3.5 14.5h17M9.5 9.5v10"/>',
    "meter": '<path d="M5.2 18a9 9 0 1 1 13.6 0M12 13.5l4-4.5"/><path d="M12 13.5h.01"/>',
    "winkel": '<path d="M5.5 8.5h13l-1 11.5h-11z"/><path d="M9 10.5V7a3 3 0 0 1 6 0v3.5"/>',
    "afmelden": '<path d="M13.5 4H6.5A1.5 1.5 0 0 0 5 5.5v13A1.5 1.5 0 0 0 6.5 20h7M10 12h10.5M17 8.5l3.5 3.5-3.5 3.5"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "tv": '<rect x="3" y="7" width="18" height="12" rx="2"/><path d="m8.5 3.5 3.5 3.5 3.5-3.5"/>',
    "laptop": '<rect x="4.5" y="5" width="15" height="10.5" rx="1.5"/><path d="M2.5 19h19"/>',
    "kaart": '<path d="M9 3.5h7.5A1.5 1.5 0 0 1 18 5v14a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 6 19V6.5z"/>'
             '<path d="M10 7V9.5M13 7V9.5M16 7V9.5"/>',
    "cd": '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="2.5"/>',
    "slot": '<rect x="5.5" y="10.5" width="13" height="10" rx="2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/>',
    "meer": '<circle cx="5.5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18.5" cy="12" r="1.2"/>',
    "kolommen": '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><path d="M9.25 5V19M14.75 5V19"/>',
    "apps": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.8"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.8"/>'
            '<rect x="4" y="13.5" width="6.5" height="6.5" rx="1.8"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.8"/>',
    "grafiek": '<path d="M3 12.5h3.5l2.5-6 4 11.5 2.8-7.5 1.7 2H21"/>',
    # Files: Storage (how the space on your drives is used).
    "taart": '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5V12h8.5"/>',
    "aan": '<path d="M12 3.5v8"/><path d="M6.6 6.8a7.5 7.5 0 1 0 10.8 0"/>',
    "onder": '<path d="m6.5 9.5 5.5 5.5 5.5-5.5"/>',
    "batterij": '<rect x="3" y="7" width="16" height="10" rx="2.2"/><path d="M21.5 10.5v3M6.5 10.5v3"/>',
    "palet": '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.5 0 1.9-1 1.3-2.1-.6-1.1.2-2.4 1.6-2.4H17a3.5 3.5 0 0 0 3.5-3.5'
             'C20.5 7.3 16.7 3.5 12 3.5z"/><circle cx="7.8" cy="11" r="1"/><circle cx="11.5" cy="7.6" r="1"/>'
             '<circle cx="15.8" cy="9.4" r="1"/>',
    "zon": '<circle cx="12" cy="12" r="3.8"/><path d="M12 2.8v2.2M12 19v2.2M2.8 12H5M19 12h2.2M5.5 5.5l1.6 1.6'
           'M16.9 16.9l1.6 1.6M5.5 18.5l1.6-1.6M16.9 7.1l1.6-1.6"/>',
    "maan": '<path d="M19.5 14.6A8 8 0 1 1 9.4 4.5a6.4 6.4 0 0 0 10.1 10.1z"/>',
    "contrast": '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="{k}"/>',
    "muis": '<rect x="7" y="3.5" width="10" height="17" rx="5"/><path d="M12 3.5v5M7 10.5h10"/>',
    "bel": '<path d="M6.5 16.5v-5.5a5.5 5.5 0 0 1 11 0v5.5l1.5 2h-14z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
    "persoon": '<circle cx="12" cy="8" r="4"/><path d="M4.5 20.5a7.5 7.5 0 0 1 15 0"/>',
    "gezin": '<circle cx="9" cy="8" r="3.3"/><path d="M2.8 19.5a6.2 6.2 0 0 1 12.4 0"/><circle cx="16.8" cy="9.6" r="2.5"/><path d="M15.6 14.1a4.9 4.9 0 0 1 5.6 4.9"/>',
    "toetsenbord": '<rect x="2.5" y="6.5" width="19" height="11" rx="2"/><path d="M6 10h.01M9.5 10h.01M13 10h.01'
                   'M16.5 10h.01M6 13.5h.01M9.5 13.5h3.5M16.5 13.5h.01"/>',
    "letter": '<path d="M5 19 12 4.5 19 19M7.6 13.5h8.8"/>',
    "telefoon": '<rect x="7" y="2.5" width="10" height="19" rx="2.2"/><path d="M10.5 18.5h3"/>',
    "microfoon": '<rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5M9 20.5h6"/>',
    # Settings > Devices > Headset and Lighting.
    "koptelefoon": '<path d="M4.5 15v-3a7.5 7.5 0 0 1 15 0v3"/><rect x="3.5" y="13.5" width="4" height="7" rx="1.6"/>'
                   '<rect x="16.5" y="13.5" width="4" height="7" rx="1.6"/>',
    "lamp": '<path d="M9.5 17.5h5M10.5 20.5h3"/><path d="M12 3.5a5.8 5.8 0 0 0-3.4 10.5c.6.5.9 1.1.9 1.8v.2h5v-.2'
            'c0-.7.3-1.3.9-1.8A5.8 5.8 0 0 0 12 3.5z"/>',
    # Een weegschaal: 'Gebalanceerd' op Energie. Daar stond eerst een vinkje, zodat het leek alsof er twee keuzes
    # aangevinkt waren als je 'Zuinig' koos (B-14).
    "weegschaal": '<path d="M12 4v16M8.5 20h7M5 7h14"/><path d="M5 7l-2.5 6h5zM19 7l-2.5 6h5z"/>'
                  '<path d="M2.5 13a2.5 2.5 0 0 0 5 0M16.5 13a2.5 2.5 0 0 0 5 0"/>',
    # Knipprogramma (bugos-knip): de gereedschappen en de manieren van knippen.
    "markeer": '<path d="m14.5 4.5 5 5-8 8H7.5v-4z"/><path d="M4 20.5h16"/>',
    "gum": '<path d="m9 19.5-4.5-4.5a1.8 1.8 0 0 1 0-2.5l8-8a1.8 1.8 0 0 1 2.5 0l4.5 4.5a1.8 1.8 0 0 1 0 2.5L12 19.5z"/>'
           '<path d="M9 19.5h11M8 9.5l6.5 6.5"/>',
    "ongedaan": '<path d="M9 7.5 4.5 12 9 16.5"/><path d="M4.5 12H15a4.5 4.5 0 0 1 0 9h-2"/>',
    "opnieuw": '<path d="m15 7.5 4.5 4.5-4.5 4.5"/><path d="M19.5 12H9a4.5 4.5 0 0 0 0 9h2"/>',
    "rechthoek": '<path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 '
                 '1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16"/>',
    # Snipping Tool: circle something, point at something.
    "ellips": '<ellipse cx="12" cy="12" rx="8.5" ry="6.5"/>',
    "pijl": '<path d="M5 19 18.5 5.5M11 5.5h7.5V13"/>',
    "schermen": '<rect x="2.5" y="5" width="11" height="8" rx="1.5"/><rect x="10.5" y="10" width="11" height="8" rx="1.5"/>'
                '<path d="M6 16.5h4M16 20.5"/>',
    "opslaan": '<path d="M5.5 3.5h10l3 3v12a2 2 0 0 1-2 2h-11a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2z"/>'
               '<path d="M8 3.5v5h7v-5M8 20.5v-6h8v6"/>',
    # Teksteditor en Foto's: een nieuw tabblad, zoeken omhoog, een map openen, draaien, schermvullend.
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "min": '<path d="M5 12h14"/>',
    "boven": '<path d="m6.5 14.5 5.5-5.5 5.5 5.5"/>',
    "map_open": '<path d="M3.5 18.5v-11a2 2 0 0 1 2-2h3.5l2 2h6.5a2 2 0 0 1 2 2v1.5"/>'
                '<path d="M3.5 18.5 6.2 11.6a1.5 1.5 0 0 1 1.4-1h12.4a1 1 0 0 1 .93 1.37L18.6 17.6a1.5 1.5 0 0 1-1.4.9z"/>',
    "draai_links": '<path d="M4.5 4.5v4.5H9"/><path d="M5 9a7.5 7.5 0 1 1-.5 6"/>',
    "draai_rechts": '<path d="M19.5 4.5v4.5H15"/><path d="M19 9a7.5 7.5 0 1 0 .5 6"/>',
    "vol_scherm": '<path d="M4 9V5.5A1.5 1.5 0 0 1 5.5 4H9M15 4h3.5A1.5 1.5 0 0 1 20 5.5V9M20 15v3.5a1.5 1.5 0 0 1-1.5 '
                  '1.5H15M9 20H5.5A1.5 1.5 0 0 1 4 18.5V15"/>',
    "inzoomen": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5M8.5 11h5M11 8.5v5"/>',
    "uitzoomen": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5M8.5 11h5"/>',
    "afdrukken": '<path d="M7 9V4h10v5"/><rect x="3.5" y="9" width="17" height="7.5" rx="2"/>'
                 '<path d="M7 14h10v6H7z"/>',
    # PDF-lezer: de zijbalk (inhoud en pagina's) aan of uit.
    "zijbalk": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M9.5 4.5v15M5.8 8.5h1.6M5.8 11.5h1.6"/>',
    # Files: the preview pane, and Sort.
    "voorbeeldvenster": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M14 4.5v15M16.4 8.5h1.7M16.4 11.5h1.7"/>',
    "sorteren": '<path d="M8 19V5M4.8 8.2 8 5l3.2 3.2M16 5v14M12.8 15.8 16 19l3.2-3.2"/>',
    # Muziek en Video's: de knoppen van de speler ({k}: gevuld, in de kleur van de lijn).
    "afspelen": '<path d="M8 5.5v13l10.5-6.5z" fill="{k}"/>',
    "pauze": '<path d="M8.5 5.5v13M15.5 5.5v13" stroke-width="3"/>',
    "vorige_nummer": '<path d="M18 6v12l-9-6z" fill="{k}"/><path d="M6.5 6v12"/>',
    "volgende_nummer": '<path d="M6 6v12l9-6z" fill="{k}"/><path d="M17.5 6v12"/>',
    "shuffle": '<path d="M3.5 7h3c4.7 0 5.3 10 10 10h4M18 14.5l2.5 2.5-2.5 2.5M3.5 17h3c1.5 0 2.5-1 3.3-2.4'
               'M13.2 9.4C14 8 15 7 16.5 7h4M18 4.5 20.5 7 18 9.5"/>',
    "herhaal": '<path d="M17 4.5 19.5 7 17 9.5M4.5 11.5V10a3 3 0 0 1 3-3h12M7 19.5 4.5 17 7 14.5'
               'M19.5 12.5V14a3 3 0 0 1-3 3h-12"/>',
    "herhaal_een": '<path d="M17 4.5 19.5 7 17 9.5M4.5 11.5V10a3 3 0 0 1 3-3h12M7 19.5 4.5 17 7 14.5'
                   'M19.5 12.5V14a3 3 0 0 1-3 3h-12M11 10.8l1.5-.8v4"/>',
    "geluid_uit": '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="m15.5 9.5 5 5M20.5 9.5l-5 5"/>',
    "menu": '<path d="M4.5 7h15M4.5 12h15M4.5 17h15"/>',
    "lijst": '<path d="M9 7h10.5M9 12h10.5M9 17h10.5M4.5 7h.01M4.5 12h.01M4.5 17h.01"/>',
    # Video's: ondertitels, 10 seconden terug/vooruit, en terug uit volledig scherm.
    "ondertitel": ('<rect x="3.5" y="5" width="17" height="14" rx="2.5"/>'
                   '<path d="M7 12.5h4M13.5 12.5H17M7 15.5h6.5M16 15.5h1"/>'),
    "terugspoelen": '<path d="M11.5 7v10L4.5 12z" fill="{k}"/><path d="M19.5 7v10l-7-5z" fill="{k}"/>',
    "vooruitspoelen": '<path d="M12.5 7v10l7-5z" fill="{k}"/><path d="M4.5 7v10l7-5z" fill="{k}"/>',
    "klein_scherm": '<path d="M9 4v3.5A1.5 1.5 0 0 1 7.5 9H4M15 4v3.5A1.5 1.5 0 0 0 16.5 9H20M20 15h-3.5a1.5 1.5 0 0 0-1.5 '
                    '1.5V20M4 15h3.5A1.5 1.5 0 0 1 9 16.5V20"/>',
}


def lijn_pixmap(naam: str, kleur_: str | QColor, px: int, dikte: float = 2.0) -> QPixmap:
    """Teken een BugOS-lijnicoon op px x px beeldpunten (doorzichtige achtergrond)."""
    from PySide6.QtSvg import QSvgRenderer
    k = QColor(K.get(kleur_, kleur_) if isinstance(kleur_, str) else kleur_).name()
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{k}" '
           f'stroke-width="{dikte}" stroke-linecap="round" stroke-linejoin="round">'
           f'{LIJN.get(naam, "").replace("{k}", k)}</svg>')     # {k}: een gevuld stuk in dezelfde kleur
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    return pm


# Getekende lijnicoontjes, zodat een knop niet bij elke keer tekenen de SVG opnieuw maakt. De sleutel bevat de
# echte kleur (#rrggbb), dus na een wissel van licht/donker tekent alles vanzelf in de nieuwe kleur.
_LIJN_CACHE: dict[tuple, QPixmap] = {}
# Python-kant van de icoon-tekenaars bewaren: QIcon houdt alleen de C++-kant vast. Ruimt Python de Python-kant
# op, dan kan Qt onze pixmap() niet meer aanroepen (en tekent hij niets). Een paar honderd kleine objecten.
_LIJN_TEKENAARS: list = []


class _LijnTekenaar(QIconEngine):
    """Tekent een BugOS-lijnicoon op het moment dat Qt hem nodig heeft, in de kleur van NU (A-03).

    Eerst maakte lijn_icoon vaste plaatjes in de kleur van het moment van maken: na een wissel naar donker
    bleven de icoontjes in de open app donkergrijs op donker. kleur_ en gekozen zijn een naam uit K
    ('tekst2', 'accent') of een vaste kleur; een naam wordt bij elke keer tekenen opnieuw opgezocht."""

    def __init__(self, naam: str, kleur_: str | QColor, gekozen: str | QColor | None, row_button: bool = False):
        super().__init__()
        self.naam, self.kleur_, self.gekozen, self.row_button = naam, kleur_, gekozen, row_button
        _LIJN_TEKENAARS.append(self)

    def _pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State, schaal: float = 1.0) -> QPixmap:
        # De gekozen stand (in een lijst) in 'gekozen'; zonder 'gekozen' gewoon de normale kleur.
        off = mode == QIcon.Mode.Disabled
        chosen = mode == QIcon.Mode.Selected or (self.row_button and state == QIcon.State.On and not off)
        kleur_ = self.gekozen if (chosen and self.gekozen is not None) else self.kleur_
        if chosen and isinstance(kleur_, str) and kleur_ in K:
            kleur_ = row_colors(True)[kleur_]
        if off and isinstance(kleur_, str) and kleur_ in K:
            kleur_, off = "text_off", False   # the grey of the words next to it (B675)
        n = max(1, round(min(size.width(), size.height()) * schaal))
        echt = QColor(K.get(kleur_, kleur_) if isinstance(kleur_, str) else kleur_).name()
        sleutel = (self.naam, echt, n, off)
        pm = _LIJN_CACHE.get(sleutel)
        if pm is None:
            if len(_LIJN_CACHE) > 2000:   # nooit onbeperkt groeien (veel maten bij inzoomen)
                _LIJN_CACHE.clear()
            pm = lijn_pixmap(self.naam, echt, n)
            if off:
                # A fixed colour lies on a film, a photo or a dark pill. Qt's own grey for "off" is white there in the light theme:
                # just as if it were on (B675). So the same colour, faint.
                clear, pm = pm, QPixmap(n, n)
                pm.fill(Qt.GlobalColor.transparent)
                p = QPainter(pm)
                p.setOpacity(0.4)
                p.drawPixmap(0, 0, clear)
                p.end()
            _LIJN_CACHE[sleutel] = pm
        pm = QPixmap(pm)   # een kopie: de beeldpuntverhouding hieronder mag de bewaarde niet veranderen
        pm.setDevicePixelRatio(schaal)
        return pm

    def pixmap(self, size, mode, state):
        return self._pixmap(size, mode, state)

    def scaledPixmap(self, size, mode, state, scale):  # noqa: N802 (Qt-naam)
        # Qt vraagt bij 150 % of 200 % om een scherp plaatje: size in logische punten, scale de verhouding.
        return self._pixmap(size, mode, state, scale or 1.0)

    def paint(self, painter, rect, mode, state):
        apparaat = painter.device()
        schaal = apparaat.devicePixelRatioF() if apparaat is not None else 1.0
        painter.drawPixmap(rect, self._pixmap(rect.size(), mode, state, schaal))

    def actualSize(self, size, mode, state):  # noqa: N802, ARG002
        # Een lijnicoon is vierkant en kan elke maat aan.
        kant = min(size.width(), size.height())
        return QSize(kant, kant)

    def clone(self):
        return _LijnTekenaar(self.naam, self.kleur_, self.gekozen, self.row_button)

    def key(self):
        return "bugos-lijn"


def lijn_icoon(naam: str, kleur_: str | QColor = "tekst2", maat: int = 20,
               gekozen: str | QColor | None = "accent", row_button: bool = False) -> QIcon:
    """Een QIcon van een lijnicoon; de gekozen stand (in een lijst) is rood.

    Het icoon tekent zichzelf bij elke keer tekenen in de kleur van dat moment (licht of donker), zie
    _LijnTekenaar. maat is de gewone maat; Qt vraagt zelf om grotere plaatjes bij een hogere schaal. row_button: for a button that looks
    like a chosen row when it is on (chosen_css)."""
    del maat   # alleen nog voor de leesbaarheid van de aanroepen: de tekenaar kan elke maat aan
    # One painter per icon and colour, shared by every QIcon that asks for it: a page that rebuilds its rows on each
    # refresh would otherwise add a painter to _LIJN_TEKENAARS every time, for as long as the window is open.
    sleutel = (naam, _kleur_sleutel(kleur_), _kleur_sleutel(gekozen), row_button)
    ic = _LIJN_ICONEN.get(sleutel)
    if ic is None:
        ic = _LIJN_ICONEN[sleutel] = QIcon(_LijnTekenaar(naam, kleur_, gekozen, row_button))
        _LIJN_VAN[ic.cacheKey()] = (naam, kleur_, gekozen, row_button)
    return QIcon(ic)


_LIJN_ICONEN: dict[tuple, QIcon] = {}
_LIJN_VAN: dict[int, tuple] = {}     # the key of a line icon (a copy has the same one) -> what it was made of


def icon_like_words(ic: QIcon, kleur_: str) -> QIcon:
    """This line icon in the colour of the words next to it. A red or green one says something: that keeps its own (B687)."""
    naam, was, gekozen, row_button = _LIJN_VAN.get(ic.cacheKey(), ("", None, None, False))
    return lijn_icoon(naam, kleur_, gekozen=gekozen, row_button=row_button) if was in ("tekst", "tekst2") else ic


def _kleur_sleutel(kleur_: str | QColor | None) -> object:
    """A colour as a dictionary key: a name from K stays a name (looked up when drawn), a fixed colour its value."""
    return kleur_ if kleur_ is None or isinstance(kleur_, str) else ("rgba", QColor(kleur_).rgba())


def icoon(naam: str) -> QIcon:
    """'lijn:naam' -> eigen lijnicoon, anders het pictogram uit het thema."""
    if naam.startswith("lijn:"):
        return lijn_icoon(naam[5:])
    return bugos_pictures.icon(naam)


# ===================================================== de rest van bugos_ui ===
# Pas hier, onderaan: deze bestanden gebruiken zelf de kleuren en iconen hierboven.

from bugos_widgets import (  # noqa: E402, F401  (doorgeven: apps halen dit uit bugos_ui)
    Banner, Chip, DropDown, FilterList, Groep, IcoonChip, Kaart, KeuzeKaart, Knop, RowRing, SchakelRij, Schakelaar, Schuif, Segment,
    StreepKnop, Tegel, Tree, TreeList,
    aligned, announce, for_once, gewone_knop, hoofdknop, label, lettertype, lijn, titel, uitleg, wit_icoon,
)
from bugos_pages import (  # noqa: E402, F401
    Held, Plooi, SchijfKiezer, Voortgang, Zijbalk, Zoekveld, achtergrond_beeld, achtergrond_pad, kader, kop, kop_met_icoon,
    logo_icoon, merk_label, pagina, raster, ronde_pixmap, schijf_info, schuifbaar, sectie, sectie_met_knop,
)
from bugos_shell import (  # noqa: E402, F401
    LEESBREEDTE, ZIJBALK_BREEDTE, ActieBalk, Melding, Pagina, Rij, Venster, app_kop, app_naam_label, leeg_groep, menu_knop,
    ronde_knop,
    vraag_ja,
    vraag_tekst,
)
import sys as _sys  # noqa: E402

# The title bar. Imported first by itself (a test), bugos_titlebar is still half loaded here: it then puts these names
# into bugos_ui itself when it is done (the end of bugos_titlebar.py).
if "bugos_titlebar" not in _sys.modules:
    from bugos_titlebar import (  # noqa: E402, F401
        BarButton, TitleBar, TitleLabel, TitleSearch, TitleTabBar, WindowButtons, own_title_bar_active, paint_glyph,
        show_window_menu,
    )
