"""App icons for the BugOS theme: only the line icon, no tile.

Redesign of December 2026, round 2 (the owner's choice "A, with thinner lines"): an app icon is just its line drawing
on the 24 grid, with at most one red accent (like the dot of the ladybug). The line is the text colour of the colour
scheme (class ColorScheme-Text with currentColor): KDE recolours it, so it is dark on a light background and light on
a dark one. The accent stays red in both. (Round 1 had a fixed light tile behind every icon; the owner found the
block ugly on the taskbar.)

Placeholders in a glyph: {i} ink (fill), {r} red (line), {rv} red gradient (fill). gum() cuts a round hole in what was
drawn before it, so a shape in front stands free.
"""

from __future__ import annotations

import math
import re

import base as basis
from base import KLEUREN, LIJN, ROOD_VERLOOP

MAP = "apps/scalable"

_L = KLEUREN["licht"]
INKT = _L["tekst"]                      # #16171C: the line where nothing recolours it (KDE does)
ACCENT = _L["accent"]                   # #DE2F3E: fixed, readable on light and dark

SCHAAL = 1.75          # 24 grid -> 42 px on the 48 canvas: the drawing itself is the icon now
DIKTE = 2.1            # line width in px on the 48 canvas: about 1 px at 24 px (the taskbar), thin and calm

# A hole (gum): a marker in the glyph; tegel() masks everything drawn before it.
_GUM = re.compile(r"<!--gum ([0-9.]+) ([0-9.]+) ([0-9.]+)-->")


def _n(x: float) -> str:
    s = f"{x:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _d(x: float) -> str:
    """Dekking (drie decimalen)."""
    return f"{x:.3f}".rstrip("0").rstrip(".")


def tegel(glyph: str, *, schaal: float = 1.0, dx: float = 0, dy: float = 0) -> str:
    """The app icon: the glyph (24 grid) in the middle of the 48 canvas, in the text colour, with a red accent.

    (Still called tegel, "tile", for the callers; there is no tile any more.)
    schaal: optical correction per glyph (1 = standard); the line keeps the same width.
    dx, dy: optical shift, in px on the 48 canvas."""
    s = SCHAAL * schaal
    w = DIKTE / s
    binnen = glyph.format(i="currentColor", r=ACCENT, rv="url(#bugos-rood)")
    defs = ('<linearGradient id="bugos-rood" x1="0" y1="0" x2="0.4" y2="1">'
            f'<stop offset="0" stop-color="{ROOD_VERLOOP[0]}"/><stop offset="1" stop-color="{ROOD_VERLOOP[1]}"/>'
            "</linearGradient>")
    gum_ = _GUM.search(binnen)
    if gum_:
        # Everything before the hole is masked by it; what comes after (the shape in front) is not.
        cx, cy, r = (float(x) for x in gum_.groups())
        defs += ('<mask id="bugos-gum" maskUnits="userSpaceOnUse" x="-4" y="-4" width="32" height="32">'
                 '<rect x="-4" y="-4" width="32" height="32" fill="#fff"/>'
                 f'<circle cx="{_n(cx)}" cy="{_n(cy)}" r="{_n(r)}" fill="#000"/></mask>')
        binnen = (f'<g mask="url(#bugos-gum)">{binnen[:gum_.start()]}</g>' + binnen[gum_.end():])
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">'
        f"{basis.STIJLBLAD}<defs>{defs}</defs>"
        f'<g class="ColorScheme-Text" transform="translate({_n(24 + dx)} {_n(24 + dy)}) scale({_n(s)}) '
        f'translate(-12 -12)" fill="none" stroke="currentColor" stroke-width="{_n(w)}" stroke-linecap="round" '
        f'stroke-linejoin="round">{binnen}</g></svg>'
    )


# The taskbar size: Start and the apps on the taskbar are 24 px. The 48 drawing scaled down to 24 gives lines of about
# 1 px (0.9 px at 20 px): soft and grey. This version is drawn for 24 px itself, with thin crisp lines of 1.25 px, used from
# 16 to 31 px (also at 200 %, in apps/24@2x). From 32 px on, the 48 drawing (apps/scalable).
KLEIN = "apps/24"
KLEIN_2X = "apps/24@2x"
KLEIN_SCHAAL = 0.9
KLEIN_DIKTE = 1.25
basis.map_erbij(KLEIN, Size=24, Context="Applications", Type="Scalable", MinSize=16, MaxSize=31)
basis.map_erbij(KLEIN_2X, Size=24, Scale=2, Context="Applications", Type="Scalable", MinSize=16, MaxSize=31)


def klein(glyph: str, *, schaal: float = 1.0, dx: float = 0, dy: float = 0) -> str:
    """The app icon for the taskbar (24 px): the same glyph and accent as tegel(), with lines of KLEIN_DIKTE px."""
    groot = tegel(glyph, schaal=schaal, dx=dx, dy=dy)
    s = KLEIN_SCHAAL * schaal
    kop, rest = groot.split('<g class="ColorScheme-Text"', 1)
    rest = rest.split(">", 1)[1]
    kop = kop.replace('width="48" height="48" viewBox="0 0 48 48"', 'width="24" height="24" viewBox="0 0 24 24"')
    return (f'{kop}<g class="ColorScheme-Text" transform="translate({_n(12 + dx / 2)} {_n(12 + dy / 2)}) scale({_n(s)}) '
            f'translate(-12 -12)" fill="none" stroke="currentColor" stroke-width="{_n(KLEIN_DIKTE / s)}" '
            f'stroke-linecap="round" stroke-linejoin="round">{rest}')


def symbool(glyph: str, *, schaal: float = 1.0, dx: float = 0, dy: float = 0) -> str:
    """Eenkleurige versie (naam-symbolic): alleen de glyph, kleurt mee met het kleurenschema.

    dx, dy: dezelfde optische verschuiving als op de tegel (omgerekend naar het 24-raster);
    schaal doet hier niet mee, zodat de lijn overal 2 blijft."""
    binnen = _GUM.sub("", glyph.format(i="currentColor", r="currentColor", rv="currentColor"))
    if dx or dy:
        binnen = f'<g transform="translate({_n(dx / SCHAAL)} {_n(dy / SCHAAL)})">{binnen}</g>'
    return basis.symbolisch(binnen)


# ------------------------------------------------------------- bouwstenen ---

def _p(cx: float, cy: float, r: float, hoek: float) -> str:
    a = math.radians(hoek)
    return f"{_n(cx + r * math.cos(a))} {_n(cy + r * math.sin(a))}"


def tandwiel(cx: float, cy: float, ro: float, ri: float, tanden: int = 8, tip: float = 20, voet: float = 32) -> str:
    """Een tandwiel als één lijn: tanden van ri naar ro (tip/voet: breedte in graden)."""
    stap = 360 / tanden
    d = []
    for i in range(tanden):
        a = -90 + i * stap
        d.append(("M" if i == 0 else f"A{_n(ri)} {_n(ri)} 0 0 1 ") + _p(cx, cy, ri, a - voet / 2))
        d.append("L" + _p(cx, cy, ro, a - tip / 2))
        d.append(f"A{_n(ro)} {_n(ro)} 0 0 1 " + _p(cx, cy, ro, a + tip / 2))
        d.append("L" + _p(cx, cy, ri, a + voet / 2))
    d.append(f"A{_n(ri)} {_n(ri)} 0 0 1 " + _p(cx, cy, ri, -90 - voet / 2) + "Z")
    return f'<path d="{"".join(d)}"/>'


def gum(cx: float, cy: float, r: float) -> str:
    """A round hole in what was drawn before (see tegel), so that a shape in front stands free."""
    return f"<!--gum {_n(cx)} {_n(cy)} {_n(r)}-->"


def stip(cx: float, cy: float, r: float = 1.6, kleur: str = "{rv}") -> str:
    return f'<circle cx="{_n(cx)}" cy="{_n(cy)}" r="{_n(r)}" fill="{kleur}" stroke="none"/>'


MAP_LIJN = LIJN["map"]
CIRKEL = '<circle cx="12" cy="12" r="8.5"/>'
VENSTER = '<rect x="3" y="4.5" width="18" height="15" rx="2.5"/>'           # kader van een programmavenster
SCHERM = LIJN["computer"]                                                   # beeldscherm met voet
RUITEN = '<rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M12 4v16M4 12h16"/>'  # venster in vier ruiten

# Een kever (geen lieveheersbeestje: langwerpig, met pootjes en voelsprieten).
_KEVER = ('<rect x="7.5" y="8.5" width="9" height="12" rx="4.5"/>'
          '<path d="M9.6 8.6v-.4a2.4 2.4 0 0 1 4.8 0v.4M10.3 5.6 8.8 4.1M13.7 5.6l1.5-1.5'
          'M7.5 12.5H4.5M16.5 12.5h3M7.6 16.2 5 17.8M16.4 16.2l2.6 1.6M8 10 5.6 8.6M16 10l2.4-1.4"/>')

# Potlood schuin rechtsonder (voor tekst en menu's), en een open blad waar hij in past.
_POTLOOD = '<path d="M19.1 10.9a1.9 1.9 0 0 1 2.7 2.7l-7.1 7.1-3.6.9.9-3.6z"/><path d="m17.4 12.6 2.7 2.7"/>'
_BLAD_OPEN = '<path d="M10 20.5H6.5a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2V9"/>'

# Ladybug in lijn, voor Welkom: ronde schildjes, kopje, middenlijn, vier stippen.
_LIEVEHEERSBEESTJE = (
    '<circle cx="12" cy="13.5" r="7"/>'
    '<path d="M8.74 7.31a3.3 3.3 0 1 1 6.52 0M12 6.5v14"/>'
    + stip(9.2, 11.6, 1.25) + stip(14.8, 11.6, 1.25) + stip(9.4, 16.3, 1.25) + stip(14.6, 16.3, 1.25)
)

# Reddingsboei voor "Er werkt iets niet" (BugOS Hulp): twee rode banden.
_BOEI = (
    '<path d="M5.99 5.99A8.5 8.5 0 0 1 18.01 5.99L14.55 9.45A3.6 3.6 0 0 0 9.45 9.45z" fill="{rv}" stroke="none"/>'
    '<path d="M18.01 18.01A8.5 8.5 0 0 1 5.99 18.01L9.45 14.55A3.6 3.6 0 0 0 14.55 14.55z" fill="{rv}" stroke="none"/>'
    + CIRKEL + '<circle cx="12" cy="12" r="3.6"/>'
    '<path d="M9.45 9.45 5.99 5.99M14.55 9.45l3.46-3.46M14.55 14.55l3.46 3.46M9.45 14.55l-3.46 3.46"/>'
)


# -------------------------------------------------------------- de apps ---
# naam -> (glyph, opties voor tegel())

APPS: dict[str, tuple[str, dict]] = {
    # --- BugOS' eigen apps (hooguit één rood accent) ---
    # Bestanden: de BugOS-map.
    "bugos-files": (MAP_LIJN, {}),
    # Instellingen: een tandwiel met een rood asje.
    "bugos-settings": (tandwiel(12, 12, 8.9, 6.7) + '<circle cx="12" cy="12" r="2.6" stroke="{r}"/>', {}),
    # Winkel: een tas met de rode stip.
    "bugos-store": ('<path d="M5 8.5h14l-.9 10.6a1.6 1.6 0 0 1-1.6 1.4H7.5a1.6 1.6 0 0 1-1.6-1.4z"/>'
                     '<path d="M9 8.5V7a3 3 0 0 1 6 0v1.5"/>' + stip(12, 14.5, 1.7), {}),
    # Welkom: het lieveheersbeestje als lijntekening, met rode stippen.
    "bugos-welcome": (_LIEVEHEERSBEESTJE, {}),
    # Er werkt iets niet: reddingsboei.
    "bugos-help": (_BOEI, {}),
    # Back-up: klok met een pijl terug (rode pijlpunt).
    "bugos-backup": ('<path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3"/><path d="M4.5 4v4.5H9" stroke="{r}"/>'
                     '<path d="M12 8v4l2.8 1.8"/>', {}),
    # Bestanden van Windows: een rode pijl de map in (iets naar rechts: de pijl steekt links uit).
    "bugos-switch": ('<path d="M3.5 10V7a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2V17"/>'
                       '<path d="M2 13.5h9M8 10.5l3 3-3 3" stroke="{r}"/>', {"dx": .6}),
    # Taakbeheer: hartslaglijn met een rode stip aan het eind (nu).
    "bugos-task-manager": ('<path d="M3 12.5h3.5l2.5-6 4 11.5 2.8-7.5 1.7 2h.6"/>' + stip(20, 12.5, 1.6), {}),
    # Schijven (Disks): two drives on top of each other, the lower one with a red light.
    "bugos-disks": ('<rect x="3.5" y="3.5" width="17" height="7.5" rx="2"/><rect x="3.5" y="13" width="17" height="7.5" '
                    'rx="2"/><path d="M7.5 7.25h.01M7.5 16.75h.01"/>' + stip(16.5, 16.75, 1.6), {}),
    # Spelmodus: een spelcontroller met één rode knop.
    "bugos-game-mode": ('<path d="M7 8.5h10a4.5 4.5 0 0 1 4.5 4.5v1a2.5 2.5 0 0 1-4.4 1.6L15.5 14h-7l-1.6 1.6'
                        'A2.5 2.5 0 0 1 2.5 14v-1A4.5 4.5 0 0 1 7 8.5z"/><path d="M7.5 10.5v3M6 12h3M15.5 11.5h.01"/>'
                        '<path d="M17.5 12.5h.01" stroke="{r}"/>', {"schaal": 1.06}),
    # Windows-programma: een venster in vier ruiten.
    "bugos-exe": (RUITEN, {}),
    # Pakket installeren: een doos met rode tape (eerst de tape, zodat de rand van de doos heel blijft).
    "bugos-package": ('<path d="m8 5.5 8 4" stroke="{r}"/>'
                     '<path d="M12 3.5 20 7.5v9l-8 4-8-4v-9z"/><path d="M4 7.5l8 4 8-4M12 11.5v9"/>', {}),
    # Knipprogramma: de hoekjes van een knipsel met een rode schaar erin.
    "bugos-knip": ('<path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 '
                   '1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16"/>'
                   '<circle cx="9.2" cy="14.6" r="1.9" stroke="{r}"/><circle cx="14.8" cy="14.6" r="1.9" stroke="{r}"/>'
                   '<path d="m10.6 13.3 4.4-5.3M13.4 13.3 9 8" stroke="{r}"/>', {}),
    # Teksteditor (bugos-teksteditor, zoals Kladblok): een blad met regels en een rood potlood.
    "bugos-teksteditor": (_BLAD_OPEN + '<path d="M8 8h5M8 11.5h5M8 15h2"/>'
                          + _POTLOOD.replace('<path ', '<path stroke="{r}" '), {"dx": -1.2, "dy": -.5}),
    # Terminal (bugos-terminal): een venster met een prompt en een rood streepje (de cursor).
    "bugos-terminal": (VENSTER + '<path d="M7 9.5l3 2.5-3 2.5"/><path d="M12.5 15h4.5" stroke="{r}"/>', {}),
    # Speciale tekens (bugos-tekens): een venster met een Ω, en een accentje erboven.
    "bugos-tekens": (VENSTER + '<path d="M7.5 16.5h2.6v-1.1a3.3 3.3 0 1 1 3.8 0v1.1h2.6"/>'
                     '<path d="M15.5 8.2l1.6-1.4" stroke="{r}"/>', {}),
    # Foto's (bugos-fotos): een foto met bergen en een rode zon.
    "bugos-fotos": ('<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><path d="m4 17.5 5-4.5 3.5 3 3-2.5 4.5 4"/>'
                    + stip(9, 10, 1.7), {}),
    # Rekenmachine (bugos-rekenmachine): een rekenmachine met een scherm en een rode =-knop.
    "bugos-rekenmachine": ('<rect x="5.5" y="3" width="13" height="18" rx="2.5"/><path d="M8.5 6.5h7v3h-7z"/>'
                           '<path d="M8.6 13h.01M12 13h.01M15.4 13h.01M8.6 16.8h.01M12 16.8h.01"/>'
                           '<path d="M14.4 16h2M14.4 17.8h2" stroke="{r}"/>', {}),
    # PDF-lezer (bugos-pdf): een blad met een omgevouwen hoek en een rood PDF-labeltje.
    "bugos-pdf": ('<path d="M7 3.5h6.5l4.5 4.5v11.5a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1z"/>'
                  '<path d="M13.5 3.5V8H18M9 8.5h2.5"/><rect x="3.5" y="11.5" width="11" height="6" rx="1.2" stroke="{r}"/>'
                  '<path d="M6.3 14.5h5.4" stroke="{r}"/>', {}),
    # Uitpakken (bugos-uitpakken): een doos met een rode rits in het midden.
    "bugos-uitpakken": ('<rect x="3" y="4.5" width="18" height="5" rx="1.5"/>'
                        '<path d="M4.5 9.5v8.5a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V9.5"/>'
                        '<path d="M12 4.5v15M10.6 6.5h2.8M10.6 11h2.8M10.6 15.5h2.8" stroke="{r}"/>', {}),
    # Video's (bugos-videos): een scherm met een rode afspeelknop erin.
    "bugos-videos": ('<rect x="3" y="5" width="18" height="14" rx="3"/>'
                     '<path d="m10.2 9.2 4.8 2.8-4.8 2.8z" fill="{rv}" stroke="{rv}"/>', {}),
    # Muziek (bugos-muziek): twee muzieknoten aan een balk, met een rode stip als noot.
    "bugos-muziek": ('<path d="M9 17.5V6.2l10-2.2v11.5"/><circle cx="6.5" cy="17.5" r="2.5"/>'
                     '<path d="M9 9.6l10-2.2"/>' + stip(16.5, 15.5, 2.5), {}),
    # Quarantaine (een app veilig proberen): een schild met een rood vinkje.
    "bugos-quarantaine": ('<path d="M12 3.5 19 6.2v5.3c0 4.2-2.9 7.5-7 9-4.1-1.5-7-4.8-7-9V6.2z"/>'
                          '<path d="m9 12.2 2.2 2.2 3.9-4.2" stroke="{r}"/>', {}),
    # BugOS installeren: laptop met een rode pijl naar beneden.
    "bugos-install": ('<rect x="4.5" y="5" width="15" height="10.5" rx="1.5"/><path d="M2.5 19h19"/>'
                          '<path d="M12 7.5v5M9.6 10.4 12 12.8l2.4-2.4" stroke="{r}"/>', {}),

    # --- KDE en andere programma's (alleen inkt) ---
    # Alle instellingen (KDE Systeeminstellingen): twee tandwielen.
    "systemsettings": (tandwiel(9.6, 9.6, 6.6, 4.9, 8, 22, 34) + '<circle cx="9.6" cy="9.6" r="1.9"/>'
                       + gum(17.2, 17.2, 6.9) + tandwiel(17.2, 17.2, 4.3, 3.1, 6, 26, 40)
                       + stip(17.2, 17.2, 1.15, "{i}"), {}),
    # Dolphin (voor gevorderden): de map met het teken voor gevorderden.
    "org.kde.dolphin": (MAP_LIJN + '<path d="M9.5 11.5l-2 2 2 2M14.5 11.5l2 2-2 2M12.8 10.9l-1.6 5.2"/>', {}),
    # Terminal: venster met prompt.
    "utilities-terminal": (VENSTER + '<path d="M7 9.5l3 2.5-3 2.5M12.5 15h4.5"/>', {}),
    # Meer apps (Discover): het app-raster met een plusje.
    "plasmadiscover": ('<rect x="4" y="4" width="6.5" height="6.5" rx="1.8"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.8"/>'
                       '<rect x="4" y="13.5" width="6.5" height="6.5" rx="1.8"/><path d="M16.75 13.75v6M13.75 16.75h6"/>', {}),
    # Systeemmonitor (voor gevorderden): venster met een hartslaglijn.
    "utilities-system-monitor": (VENSTER + '<path d="M6.5 12.5h2l1.5-3.5 2.5 7 1.8-4.5 1 1h2.2"/>', {}),
    # Schijfbeheer: taartdiagram met één los stuk.
    "partitionmanager": ('<path d="M11 5a8 8 0 1 0 8 8h-8z"/><path d="M13.5 10.5V3a7.5 7.5 0 0 1 7.5 7.5z"/>', {}),
    # Help (KDE Helpcentrum): vraagteken in een cirkel.
    "help-browser": (CIRKEL + '<path d="M9.6 9.6a2.5 2.5 0 0 1 4.85.85c0 1.65-2.45 2.05-2.45 3.8M12 16.9h.01"/>', {}),
    # Informatiecentrum: i in een cirkel.
    "org.kde.kinfocenter": (CIRKEL + '<path d="M12 11v5.5M12 7.9h.01"/>', {}),
    # Wachtwoordkluis: portemonnee.
    "org.kde.kwalletmanager": ('<rect x="3.5" y="7" width="17" height="12.5" rx="2.5"/>'
                               '<path d="M5.5 7 15 4.4a1.5 1.5 0 0 1 1.9 1.45V7M20.5 11h-3.5a2.25 2.25 0 0 0 0 4.5h3.5M17 13.25h.01"/>', {}),
    # Kate (teksteditor voor gevorderden): blad met codehaakjes en een potlood.
    # Het potlood steekt rechtsonder uit: iets naar links en omhoog, zodat het geheel in het midden staat.
    "kate": (_BLAD_OPEN + '<path d="M9.5 7.5 7.5 9.5l2 2M12 7.5l2 2-2 2M8 15h2.5"/>' + _POTLOOD, {"dx": -1.2, "dy": -.5}),
    # KWrite: blad met tekst en een potlood.
    "kwrite": (_BLAD_OPEN + '<path d="M8 8h5M8 11.5h5M8 15h2"/>' + _POTLOOD, {"dx": -1.2, "dy": -.5}),
    # Ark: archiefdoos.
    "ark": ('<rect x="3" y="4.5" width="18" height="5" rx="1.5"/><path d="M4.5 9.5v8.5a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V9.5"/>'
            '<path d="M10 13.5h4"/>', {}),
    # Spectacle (schermafbeelding): zoekerhoeken met een lens.
    "spectacle": ('<path d="M4 8.5V6a2 2 0 0 1 2-2h2.5M15.5 4H18a2 2 0 0 1 2 2v2.5M20 15.5V18a2 2 0 0 1-2 2h-2.5M8.5 20H6a2 2 0 0 1-2-2v-2.5"/>'
                  '<circle cx="12" cy="12" r="3.5"/>', {}),
    # Filelight: ringdiagram met één gevuld stuk (hoeveel ruimte een map inneemt).
    "filelight": ('<path d="M12 3.5A8.5 8.5 0 0 1 19.36 16.25L15.64 14.1A4.2 4.2 0 0 0 12 7.8z" fill="{i}"/>'
                  + CIRKEL + '<circle cx="12" cy="12" r="4.2"/>', {}),
    # KFind: blad met een vergrootglas.
    "kfind": ('<path d="M11 20.5H6.5a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2V10"/><path d="M8 8h5M8 11.5h2.5"/>'
              '<circle cx="15" cy="15.5" r="3.5"/><path d="m17.6 18.1 2.9 2.9"/>', {}),
    # Speciale tekens: omega.
    "accessories-character-map": ('<path d="M5 18.7h4.2v-1.6a6.2 6.2 0 1 1 5.6 0v1.6H19"/>', {}),
    # Menu bewerken: lijstje met een potlood (de tekening zit laag en rechts op het raster: terugschuiven).
    "kmenuedit": ('<path d="M4 6.5h.01M7.5 6.5h9M4 11h.01M7.5 11h5M4 15.5h.01M7.5 15.5h2"/>' + _POTLOOD,
                  {"dx": -1.2, "dy": -2.2}),
    # Scherm delen (krfb): beeldscherm met een pijl naar buiten.
    "krfb": (SCHERM + '<path d="M9.5 12.5l4.5-4.5M10.5 8H14v3.5"/>', {}),
    # Firewall: schild met een muurtje.
    "firewall-config": ('<path d="M12 3.5l7 2.8v5.2c0 4.3-2.9 7.6-7 9-4.1-1.4-7-4.7-7-9V6.3z"/>'
                        '<path d="M5.2 11.5h13.6M10 4.6v6.9M14.5 11.5v7.4"/>', {}),
    # htop: venster met staafjes.
    "htop": (VENSTER + '<path d="M8 15.5v-2.5M12 15.5v-6.5M16 15.5v-4.5"/>', {}),
    # nvtop: meter met wijzer.
    "nvtop": ('<path d="M4.8 17a8 8 0 1 1 14.4 0"/><path d="m12 13.5 3.6-3.6"/>' + stip(12, 13.5, 1.5, "{i}"), {"dy": 1}),
    # Journal (logboek): blad met regels en tijdstipjes.
    "org.kde.kjournaldbrowser": ('<rect x="4.5" y="3.5" width="15" height="17" rx="2.2"/>'
                                 '<path d="M8 8h.01M11 8h5M8 12h.01M11 12h3.5M8 16h.01M11 16h5"/>', {}),
    # Fout melden: een kever met een uitroepteken.
    "tools-report-bug": (_KEVER + '<path d="M12 11.8v3.6M12 17.6h.01"/>', {}),
    # Foutzoeken starten: een kever met een afspeelknopje.
    "debug-run": (_KEVER + '<path d="M10.8 12.2v4.6l3.8-2.3z"/>', {}),
    # KDE Connect: laptop en telefoon.
    "kdeconnect": ('<rect x="2.5" y="6" width="10.5" height="8" rx="1.5"/><path d="M1.5 17.5h12.5"/>'
                   '<rect x="15.5" y="6" width="6.5" height="12" rx="1.6"/><path d="M18.75 15.5h.01"/>', {"dx": .3}),
    # Emoji kiezen: smiley.
    "preferences-desktop-emoticons": (CIRKEL + '<path d="M9 9.5v1M15 9.5v1M8.5 14a4 4 0 0 0 7 0"/>', {}),
    # Wine: venster in vier ruiten; Winetricks: idem met een plusje.
    "wine": (RUITEN, {}),
    "winetricks": ('<path d="M12 20H6a2.5 2.5 0 0 1-2.5-2.5V6A2.5 2.5 0 0 1 6 3.5h11.5A2.5 2.5 0 0 1 20 6v6"/>'
                   '<path d="M11.75 3.5V20M3.5 11.75h16.5M18 14.5v6M15 17.5h6"/>', {}),
}

# Zelfde tekening, andere naam (KDE vraagt soms de nieuwe of de oude naam).
ALIASSEN = {
    "utilities-terminal": ["org.kde.konsole"],
    "plasmadiscover": ["org.kde.discover"],
    "ark": ["org.kde.ark"],
    "kfind": ["org.kde.kfind"],
    "kwrite": ["org.kde.kwrite"],
    "org.kde.kwalletmanager": ["org.kde.kwalletmanager5"],
}

# Namen waarvan KDE (ook) een eenkleurige -symbolic-versie vraagt (Breeze heeft ze).
SYMBOLISCH = ["kate", "kdeconnect", "krfb", "utilities-terminal", "wine", "debug-run", "tools-report-bug",
              "preferences-desktop-emoticons"]


# Microsoft 365 (web-apps in het startmenu, bugos_windows.OFFICE): geen grijze tegel maar de kleur die mensen bij
# die app kennen, met een witte letter (Word blauw W, Excel groen X, ...) of een eenvoudig wit tekentje (een wolk,
# een agenda, een vinkje). Geen logo's van Microsoft: die zijn beschermd, en dit zijn onze eigen tekeningen. De
# algemene KDE-pictogrammen (een documentje, een map) waren slecht te zien en niet te herkennen.
#
# Elke app heeft een eigen pictogram (bugos-m365-<sleutel>, het veld 'icoon' in bugos_windows.OFFICE; de test
# tools/test_store_m365.py kijkt of ze er allemaal zijn en allemaal verschillen). Ze hebben dezelfde vorm
# (m365_tegel): een afgeronde tegel van 42 x 42 met een verloop van boven naar onder en een donkere haarlijn, zodat
# ze ook op een witte of zwarte achtergrond een rand hebben. Een gat in een wit tekentje (de dagen van de agenda, het
# oog van de pen) krijgt hetzelfde verloop als de tegel (url(#t)): dan lijkt het of je erdoorheen kijkt.
#
# Kleuren: zo dicht mogelijk bij wat mensen kennen (Teams paars-blauw, OneNote paars, Forms groenblauw), en waar
# twee apps op elkaar zouden lijken een andere tint (Clipchamp oranje, Designer roze, Copilot van lucht- naar
# paarsblauw). Een letter of tekentje maakt het verschil waar de kleur hetzelfde is (Outlook O en de agenda).
_M365_LETTERTYPE = "Inter, 'Segoe UI', 'Noto Sans', sans-serif"


def m365_letter(letter: str, x: float = 24) -> str:
    """Een witte hoofdletter op de tegel (W voor Word), standaard in het midden; x schuift hem opzij (Teams voor werk
    of school: ruimte voor de aktetas). Het lettertype is Inter, de letter van BugOS."""
    return (f'<text x="{x}" y="33.5" text-anchor="middle" font-family="{_M365_LETTERTYPE}" font-weight="700" '
            f'font-size="26" fill="#fff">{letter}</text>')


def m365_tegel(boven: str, onder: str, binnen: str) -> str:
    """Een Microsoft 365-pictogram: de gekleurde tegel (verloop van 'boven' naar 'onder') met 'binnen' erop.
    Geeft precies dezelfde bestanden als de vijf pictogrammen die hier eerst los stonden (Word ... OneDrive)."""
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">\n'
            '<defs><linearGradient id="t" x1="0" y1="3" x2="0" y2="45" gradientUnits="userSpaceOnUse">'
            f'<stop offset="0" stop-color="{boven}"/><stop offset="1" stop-color="{onder}"/></linearGradient></defs>\n'
            '<rect x="3" y="3" width="42" height="42" rx="10" fill="url(#t)"/>\n'
            '<rect x="3.5" y="3.5" width="41" height="41" rx="9.5" fill="none" stroke="#000" stroke-opacity=".12"/>\n'
            f'{binnen}\n</svg>\n')


# De witte tekentjes (op het 48-doek, binnen de tegel van 3 tot 45).
# OneDrive: een wolk.
_M365_WOLK = ('<path d="M16 33h18.5a6.5 6.5 0 0 0 .9-12.94A9 9 0 0 0 18.2 18.2 7.4 7.4 0 0 0 16 33z" '
              'fill="#fff"/>')
# Agenda: een kalenderblad met twee ringen bovenop en zes dagen als gaatjes.
_M365_AGENDA = ('<rect x="12" y="14" width="24" height="22" rx="4" fill="#fff"/>'
                '<path d="M18 10.5v6M30 10.5v6" stroke="#fff" stroke-width="3" stroke-linecap="round"/>'
                '<g fill="url(#t)">'
                + "".join(f'<rect x="{x}" y="{y}" width="4" height="3.5" rx="1"/>' for y in (22.5, 28.5)
                          for x in (16, 22, 28))
                + '</g>')
# To Do: een dik vinkje.
_M365_VINK = ('<path d="M14.5 24.5l6 6L33.5 17.5" fill="none" stroke="#fff" stroke-width="4.6" '
              'stroke-linecap="round" stroke-linejoin="round"/>')
# Clipchamp (video's maken): een afspeelknop, iets naar rechts zodat hij in het midden lijkt te staan.
_M365_AFSPELEN = ('<path d="M19.5 15.8v16.4a1.6 1.6 0 0 0 2.45 1.36l13.1-8.2a1.6 1.6 0 0 0 0-2.72l-13.1-8.2'
                  'a1.6 1.6 0 0 0-2.45 1.36z" fill="#fff"/>')
# Designer (ontwerpen): de punt van een pen, met het oog en de spleet.
_M365_PEN = ('<rect x="18" y="11" width="12" height="4.5" rx="1.5" fill="#fff"/>'
             '<path d="M17.5 18h13l3 6.5L24 37l-9.5-12.5z" fill="#fff"/>'
             '<circle cx="24" cy="26" r="2.6" fill="url(#t)"/>'
             '<path d="M24 28.6V37" stroke="url(#t)" stroke-width="1.8"/>')
# Copilot (de AI-assistent): een tekstballon met een sterretje (zoals de vonk bij AI).
_M365_BALLON = ('<path d="M15.5 12.5h17a4 4 0 0 1 4 4v10a4 4 0 0 1-4 4h-9l-6 5v-5h-2a4 4 0 0 1-4-4v-10'
                'a4 4 0 0 1 4-4z" fill="#fff"/>'
                '<path d="M24 16c.5 3 1.7 4.2 4.7 4.7-3 .5-4.2 1.7-4.7 4.7-.5-3-1.7-4.2-4.7-4.7 3-.5 4.2-1.7 4.7-4.7z" '
                'fill="url(#t)"/>')
# Teams voor werk of school: dezelfde T als Teams (iets naar links), met rechtsonder een wit rondje met een aktetas.
# Zo zie je in het startmenu welke van de twee het is (de naam zegt het ook). Een brede tas met een lage handgreep en
# een streep over het midden: een smalle tas met een hoge greep leek op een hangslot (en dat betekent iets anders).
_M365_AKTETAS = ('<circle cx="35.5" cy="35.5" r="9" fill="#fff" stroke="url(#t)" stroke-width="1.6"/>'
                 '<rect x="29.5" y="32.6" width="12" height="7.6" rx="1.8" fill="url(#t)"/>'
                 '<path d="M33 32.6v-1.3a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v1.3" fill="none" stroke="url(#t)" '
                 'stroke-width="1.4"/>'
                 '<path d="M29.5 35.9h12" stroke="#fff" stroke-width="1.1"/>')

EIGEN = {
    # Het pictogram van 'Microsoft 365' zelf (de autostart die de starters bijwerkt): vier tegeltjes W X P O.
    'bugos-m365': '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">\n<rect x="4" y="4" width="19" height="19" rx="5" fill="#185ABD"/><rect x="25" y="4" width="19" height="19" rx="5" fill="#107C41"/>\n<rect x="4" y="25" width="19" height="19" rx="5" fill="#C43E1C"/><rect x="25" y="25" width="19" height="19" rx="5" fill="#0F6CBD"/>\n<g font-family="Inter, \'Segoe UI\', \'Noto Sans\', sans-serif" font-weight="700" font-size="13" fill="#fff" text-anchor="middle">\n<text x="13.5" y="18.5">W</text><text x="34.5" y="18.5">X</text><text x="13.5" y="39.5">P</text><text x="34.5" y="39.5">O</text></g>\n</svg>\n',
    # De vaste apps (Welkom, bugos-windows office aan).
    'bugos-m365-word': m365_tegel("#2B7CD3", "#185ABD", m365_letter("W")),
    'bugos-m365-excel': m365_tegel("#21A366", "#107C41", m365_letter("X")),
    'bugos-m365-powerpoint': m365_tegel("#ED6C47", "#C43E1C", m365_letter("P")),
    'bugos-m365-outlook': m365_tegel("#28A8EA", "#0F6CBD", m365_letter("O")),
    'bugos-m365-onedrive': m365_tegel("#1490DF", "#0364B8", _M365_WOLK),
    'bugos-m365-teams': m365_tegel("#7B83EB", "#4B53BC", m365_letter("T")),
    # De andere apps (los te installeren in de Winkel).
    'bugos-m365-agenda': m365_tegel("#28A8EA", "#0F6CBD", _M365_AGENDA),   # de kleur van Outlook: het hoort erbij
    'bugos-m365-teams-werk': m365_tegel("#7B83EB", "#4B53BC", m365_letter("T", x=21.5) + _M365_AKTETAS),
    'bugos-m365-onenote': m365_tegel("#B65ED8", "#7719AA", m365_letter("N")),
    'bugos-m365-todo': m365_tegel("#3E8EF7", "#1A5FD0", _M365_VINK),
    'bugos-m365-forms': m365_tegel("#1FB3A2", "#03787C", m365_letter("F")),
    'bugos-m365-clipchamp': m365_tegel("#F5A524", "#D35F0A", _M365_AFSPELEN),
    'bugos-m365-designer': m365_tegel("#F06BB0", "#C0246E", _M365_PEN),
}


def maak(b: basis.Bouwer) -> None:
    basis.MAPPEN[MAP]["MinSize"] = 32   # below that: apps/24
    for naam, (glyph, opties) in APPS.items():
        b.schrijf(MAP, naam, tegel(glyph, **opties))
        for map_ in (KLEIN, KLEIN_2X):
            b.schrijf(map_, naam, klein(glyph, **opties))
    for naam, anderen in ALIASSEN.items():
        for map_ in (MAP, KLEIN, KLEIN_2X):
            b.alias(map_, naam, *anderen)
    for naam in SYMBOLISCH:
        glyph, opties = APPS[naam]
        b.schrijf(MAP, naam + "-symbolic", symbool(glyph, **opties))
    for naam, svg in EIGEN.items():
        b.schrijf(MAP, naam, svg)


# ------------------------------------------------- websites als app (AI op het web) ---
# Websites die BugOS als app in het startmenu zet (bugos_webapps; de lijst staat in
# system_files/usr/share/bugos/webapps.json, veld 'icoon'). Net als Microsoft 365 hierboven geen grijze tegel, maar
# een gekleurde tegel met een letter, zodat je ze in het startmenu en op de taakbalk uit elkaar houdt. Nooit het logo
# van het bedrijf (dat is beschermd, en BugOS tekent alles zelf): alleen een kleur en een letter. Elke tegel heeft
# een eigen kleur (groen, paars, blauw, zand, leisteen, geel, oranjerood), zodat er geen twee op elkaar lijken.
# Een eigen stuk onderaan dit bestand, los van Microsoft 365. tools/test_store_catalogus.py kijkt na dat er voor
# elk pictogram uit webapps.json hier een tegel is, en dat maak() hem ook echt schrijft.

_WEB_LETTER = "Inter, 'Segoe UI', 'Noto Sans', sans-serif"   # dezelfde letters als de Microsoft 365-tegels


def web_tegel(boven: str, onder: str, letter: str, grootte: float = 26, inkt: str = "#FFFFFF") -> str:
    """Een tegel voor een website als app, in de vorm van de Microsoft 365-tegels: 42 x 42 op het 48-doek, hoek 10,
    een verloop van boven naar onder, een dunne donkere rand, en in het midden de letter(s) in 'inkt'.

    grootte: de lettergrootte. Eén letter 26 (zoals W, X, P bij Microsoft 365); twee of drie letters kleiner,
    zodat ze binnen de tegel blijven. De basislijn staat zo dat hoofdletters precies in het midden staan (de
    hoogte van een hoofdletter in Inter is ongeveer 0,73 van de lettergrootte).
    inkt: de kleur van de letter; wit, behalve op een lichte tegel (geel), waar wit slecht te lezen is."""
    basislijn = 24 + 0.364 * grootte
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">\n'
        '<defs><linearGradient id="t" x1="0" y1="3" x2="0" y2="45" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0" stop-color="{boven}"/><stop offset="1" stop-color="{onder}"/></linearGradient></defs>\n'
        '<rect x="3" y="3" width="42" height="42" rx="10" fill="url(#t)"/>\n'
        '<rect x="3.5" y="3.5" width="41" height="41" rx="9.5" fill="none" stroke="#000" stroke-opacity=".12"/>\n'
        f'<text x="24" y="{_n(basislijn)}" text-anchor="middle" font-family="{_WEB_LETTER}" font-weight="700" '
        f'font-size="{_n(grootte)}" fill="{inkt}">{letter}</text>\n'
        "</svg>\n"
    )


# naam (zoals in webapps.json) -> tegel
WEB = {
    # ChatGPT: groen, 'GPT' (één letter zou op Copilot of Claude lijken).
    "bugos-web-chatgpt": web_tegel("#1DB38A", "#0B7A5E", "GPT", grootte=15),
    # Microsoft Copilot: paars, 'Co' (C is al van Claude).
    "bugos-web-copilot": web_tegel("#8E6BF2", "#6235D6", "Co", grootte=21),
    # Google Gemini: blauw, G.
    "bugos-web-gemini": web_tegel("#4D8DF6", "#1D58D6", "G"),
    # Claude: zand, C.
    "bugos-web-claude": web_tegel("#D49A72", "#AA6A45", "C"),
    # Perplexity: leisteen (blauwgrijs), P. (Bijna zwart viel weg in een donker startmenu.)
    "bugos-web-perplexity": web_tegel("#62728A", "#3B475B", "P"),
    # Le Chat van Mistral: geel met een donkere M (wit is op geel niet te lezen).
    "bugos-web-lechat": web_tegel("#FFCB52", "#F2A20C", "M", inkt="#1C1D21"),
    # Duck.ai van DuckDuckGo: oranjerood, D.
    "bugos-web-duckai": web_tegel("#EE6A42", "#C8461F", "D"),
    # The Google page of the Store (groep 'google' in webapps.json). Two letters each, so no two tiles read alike
    # (a single 'G' is Gemini, a single 'M' would be Mail, Meet and Maps at once). Each its own colour, picked from
    # around the colour wheel so they stay apart, and loosely suiting the product; never the product's logo.
    # Gmail: rose, 'Gm'.
    "bugos-web-gmail": web_tegel("#E35D6A", "#B83346", "Gm", grootte=20),
    # Google Drive: dark teal, 'Dr'.
    "bugos-web-google-drive": web_tegel("#2E8FA3", "#16606F", "Dr", grootte=20),
    # Google Docs: navy blue (darker than Gemini), 'Do'.
    "bugos-web-google-docs": web_tegel("#3561C9", "#1C3A8F", "Do", grootte=20),
    # Google Sheets: green, 'Sh'.
    "bugos-web-google-sheets": web_tegel("#34B36A", "#1A7F45", "Sh", grootte=20),
    # Google Slides: orange with dark letters (white is hard to read on orange), 'Sl'.
    "bugos-web-google-slides": web_tegel("#FFA726", "#E07B00", "Sl", grootte=20, inkt="#1C1D21"),
    # Google Calendar: sky blue, 'Ca'.
    "bugos-web-google-calendar": web_tegel("#42A5F5", "#1976D2", "Ca", grootte=20),
    # Google Meet: turquoise, 'Me'.
    "bugos-web-google-meet": web_tegel("#22B8CF", "#0B8599", "Me", grootte=20),
    # Google Maps: lime green (land on a map), 'Ma'.
    "bugos-web-google-maps": web_tegel("#7CB342", "#4E8A1E", "Ma", grootte=20),
    # Google Photos: orchid, 'Ph'.
    "bugos-web-google-photos": web_tegel("#D660B8", "#A63490", "Ph", grootte=20),
    # Google Keep: lemon with dark letters (like a sticky note), 'Ke'.
    "bugos-web-google-keep": web_tegel("#FFE066", "#F5C518", "Ke", grootte=20, inkt="#1C1D21"),
    # Google Translate: indigo, 'Tr'.
    "bugos-web-google-translate": web_tegel("#6874E8", "#3F4BC4", "Tr", grootte=20),
    # YouTube: red, 'YT'.
    "bugos-web-youtube": web_tegel("#F2463D", "#C21A12", "YT", grootte=19),
    # YouTube Music: wine red, 'YM' (the same family as YouTube, darker).
    "bugos-web-youtube-music": web_tegel("#C2306B", "#8C1748", "YM", grootte=18),
}
# ------------------------------------------------ the approved glyphs (redesign 2026-12) ---
# Step 4 of the design round: a main line in ink and one accent line in red per app. These replace the older glyphs
# of BugOS' own apps; KDE programs and helpers keep theirs (in ink only), on the same light tile.
def _ontwerp(hoofd: str, accent: str) -> str:
    return f'<path d="{hoofd}"/><path d="{accent}" stroke="{{r}}"/>'


ONTWERP = {
    "bugos-files": ("M3 7.5A2.5 2.5 0 0 1 5.5 5H9l2 2h7.5A2.5 2.5 0 0 1 21 9.5v7a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 16.5z",
                    "M8 14.5h5"),
    "bugos-settings": ("M18.49 9.38L21.03 10.24L21.03 13.76L18.49 14.62L18.44 14.74L19.63 17.14L17.14 19.63L14.74 18.44"
                       "L14.62 18.49L13.76 21.03L10.24 21.03L9.38 18.49L9.26 18.44L6.86 19.63L4.37 17.14L5.56 14.74"
                       "L5.51 14.62L2.97 13.76L2.97 10.24L5.51 9.38L5.56 9.26L4.37 6.86L6.86 4.37L9.26 5.56L9.38 5.51"
                       "L10.24 2.97L13.76 2.97L14.62 5.51L14.74 5.56L17.14 4.37L19.63 6.86L18.44 9.26Z",
                       "M9.5 12a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0-5 0"),
    "bugos-teksteditor": ("M7 3h10a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM9 8h6M9 12h6", "M9 16h3"),
    "bugos-terminal": ("M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM7 10l3 2-3 2", "M13 15h4"),
    "bugos-muziek": ("M9 17V6l10-2v11M5 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0", "M15 15a2 2 0 1 0 4 0a2 2 0 1 0-4 0"),
    "bugos-fotos": ("M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM21 16l-5-5-9 8",
                    "M7.5 10a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0-3 0"),
    "bugos-videos": ("M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z", "M10 9.5v5l4.5-2.5z"),
    "bugos-store": ("M6 8h12l-1 12H7zM9 8V6.5a3 3 0 0 1 6 0V8", "M11 13a1 1 0 1 0 2 0a1 1 0 1 0-2 0"),
    "bugos-rekenmachine": ("M7 3h10a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM8 6.5h8v3H8z"
                           "M8.5 13.5h1M11.5 13.5h1M8.5 17h1M11.5 17h1", "M14.5 13.5h1.5M14.5 17h1.5"),
    "bugos-pdf": ("M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM14 3v5h5", "M8.5 13h7v4h-7z"),
    "bugos-help": ("M4 12a8 8 0 1 0 16 0a8 8 0 1 0-16 0M6.3 6.3l3.6 3.6M14.1 14.1l3.6 3.6M17.7 6.3l-3.6 3.6M9.9 14.1l-3.6 3.6",
                   "M9 12a3 3 0 1 0 6 0a3 3 0 1 0-6 0"),
    "bugos-task-manager": ("M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM6 13h2.5l1.5-4 3 7 1.5-3",
                           "M16.5 13h1.5"),
    "bugos-backup": ("M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4", "M12 8v4l3 2"),
    "bugos-knip": ("M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M20 16v2a2 2 0 0 1-2 2h-2M8 20H6a2 2 0 0 1-2-2v-2",
                   "M10 12a2 2 0 1 0 4 0a2 2 0 1 0-4 0"),
    "bugos-uitpakken": ("M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8", "M8 6l8 4"),
    "bugos-tekens": ("M3 19l5-14 5 14M5.2 14h5.6", "M15.5 15.5a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0-5 0M20.5 13v5.5"),
    "bugos-quarantaine": ("M12 3l7 3v6c0 4-3 7.5-7 9-4-1.5-7-5-7-9V6z", "M9.5 12l2 2 3.5-4"),
    "bugos-switch": ("M5 5h14a1 1 0 0 1 1 1v10H4V6a1 1 0 0 1 1-1zM2 19h20", "M9 11h6M13 9l2 2-2 2"),
    "bugos-game-mode": ("M7 8h10a4 4 0 0 1 4 4v1.5a3 3 0 0 1-5.4 1.8L14 13h-4l-1.6 2.3A3 3 0 0 1 3 13.5V12a4 4 0 0 1 4-4z"
                        "M8 10.5v4M6 12.5h4", "M14.5 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0"),
    "bugos-exe": ("M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4z", "M13 13h7v7h-7z"),
    "bugos-disks": ("M5 4h14a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM5 13h14a2 2 0 0 1 2 2v3"
                    "a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2zM7 7.5h1M7 16.5h1", "M15.5 16.5h2"),
    # "Open link" (bugos-open-link): a globe. Under the name that KDE and other apps use for a web browser.
    "internet-web-browser": ("M3.5 12a8.5 8.5 0 1 0 17 0a8.5 8.5 0 1 0-17 0M12 3.5c-2.4 2.4-3.6 5.2-3.6 8.5s1.2 6.1 3.6 8.5"
                             "c2.4-2.4 3.6-5.2 3.6-8.5s-1.2-6.1-3.6-8.5z", "M5.2 12h13.6"),
}
for _naam, (_hoofd, _accent) in ONTWERP.items():
    APPS[_naam] = (_ontwerp(_hoofd, _accent), {})


# ------------------------------------------------ apps straight from their maker (Store 'direct' apps) ---
# Apps in the Store that are not on Flathub (bugos_store_direct; the 'icon' field of their 'direct' or 'builtin'
# block in store.json). Once installed, an app shows the icon from its own package, as Flathub would; these tiles are
# for the Store card before that, and for an app whose package has no icon. The same rule as the web apps above:
# a colour and letters, never the company's logo. (Claude Desktop and ChatGPT reuse the web app tiles.)
DIRECT = {
    # Technic Launcher: green, T.
    "bugos-direct-technic": web_tegel("#3D9A6B", "#246B47", "T"),
    # CurseForge: rose, CF.
    "bugos-direct-curseforge": web_tegel("#E2557A", "#B32C55", "CF", grootte=19),
    # Java (built into BugOS): brick red, J.
    "bugos-direct-java": web_tegel("#C0504D", "#8E2F2C", "J"),
    # r2modman (Thunderstore mod manager): blue, R2.
    "bugos-direct-r2modman": web_tegel("#3B7DD8", "#24569C", "R2", grootte=19),
    # Developer tools built into BugOS (the Store's 'Developer tools' tab). Git: orange, Git.
    "bugos-direct-git": web_tegel("#E8663D", "#B8441F", "Git", grootte=17),
    # Node.js: green, JS.
    "bugos-direct-node": web_tegel("#5FA04E", "#3B7A2E", "JS", grootte=19),
    # Python: blue, Py.
    "bugos-direct-python": web_tegel("#3E7CB8", "#25568A", "Py", grootte=19),
    # C/C++ build tools: violet, C++.
    "bugos-direct-cpp": web_tegel("#7A62C9", "#523D9E", "C++", grootte=15),
    # GitHub CLI: graphite, gh.
    "bugos-direct-gh": web_tegel("#4A5260", "#2B313B", "gh", grootte=21),
}

# Bij de andere eigen tegels: maak() hierboven schrijft alles uit EIGEN. (Hier toegevoegd in plaats van in EIGEN
# zelf, zodat dit stuk los blijft van de Microsoft 365-tegels.)
EIGEN.update(WEB)
EIGEN.update(DIRECT)
