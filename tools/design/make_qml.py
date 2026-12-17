#!/usr/bin/env python3
"""Maakt Design.qml: de BugOS-ontwerptaal (kleuren, maten, letters) voor de QML-menu's.

Eén bron: KLEUREN en MATEN uit bugos_ui.py (via tokens.py). Het startmenu en het
snelmenu krijgen allebei precies hetzelfde bestand, zodat ze er net zo uitzien als
de eigen apps, de KDE-stijl en de Plasma-stijl.

    python3 tools/design/make_qml.py          # schrijf de bestanden
    python3 tools/design/make_qml.py --check  # geef fout als ze niet kloppen (CI)
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tokens import (CONTRAST_THEMES, KLEUREN, LETTERS, MATEN, ROOD_VERLOOP, ROOD_VERLOOP_DONKER, SYSTEM,  # noqa: E402
                    ZWART)

DOELEN = [SYSTEM / "usr/share/plasma/plasmoids" / p / "contents/ui/Design.qml"
          for p in ("org.bugos.startmenu", "org.bugos.quickmenu")]

# Lettermaten in px, dezelfde als het stijlblad van bugos_ui.py.
LETTERMATEN = {
    "klein": 12,   # explanation under a row, section headings
    "tekst": 13,   # plain text and buttons
    "rij": 14,     # the name in a row or tile
    "kop": 16,     # heading of a pop-up or menu (like the app name in the sidebar)
    "held": 22,    # the greeting at the top of the start menu
}

# Hoogtes in px, dezelfde als in de eigen apps.
HOOGTES = {
    "knopHoogte": 32,    # a plain button (a pill: radius rPil)
    "veldHoogte": 36,    # search and input field
    "regelHoogte": 44,   # a row in a list
    "rondeKnop": 32,     # a round button with only an icon
}


def qml_naam(sleutel: str) -> str:
    delen = sleutel.split("_")
    return delen[0] + "".join(d[:1].upper() + d[1:] for d in delen[1:])


def maak() -> str:
    licht, donker = KLEUREN["licht"], KLEUREN["donker"]
    r = ["// Gemaakt door tools/design/make_qml.py uit bugos_ui.py (KLEUREN, MATEN).",
         "// Niet met de hand aanpassen: verander bugos_ui.py en draai de maker opnieuw.",
         "import QtQuick", "", "QtObject {",
         "    property bool donker: false",
         "    // Dark with true black (OLED, Settings > Appearance): the window colour of the scheme is pure black.",
         "    property bool zwart: false",
         "    // A contrast theme (Settings > Easier to see > Contrast themes): 'aquatic', 'desert', 'dusk', 'night-sky'",
         "    // or '' for none. It replaces every colour below (CONTRAST_THEMES in bugos_ui.py).",
         '    property string contrast: ""']
    kleuren = [k for k in licht if k in donker and not licht[k].startswith("rgba") and not donker[k].startswith("rgba")]
    r.append("    readonly property var contrastKleuren: ({")
    for naam, c in CONTRAST_THEMES.items():
        delen = ", ".join(f'{qml_naam(k)}: "{c[k]}"' for k in kleuren)
        r.append(f'        "{naam}": {{ {delen} }},')
    r.append("    })")
    r.append("    readonly property var ck: contrastKleuren[contrast] || null")
    r.append("")
    for k in kleuren:
        a, b = licht[k], donker[k]
        q = qml_naam(k)
        if k in ZWART and not ZWART[k].startswith("rgba"):
            r.append(f'    readonly property color {q}: ck ? ck.{q} : donker ? (zwart ? "{ZWART[k]}" : "{b}") : "{a}"')
        else:
            r.append(f'    readonly property color {q}: ck ? ck.{q} : donker ? "{b}" : "{a}"')
    # The background of a surface drawn straight on the desktop (taskbar, menus, notifications, tooltips, the OSD in
    # bugos-shell): a card (vlak) in light and dark, and with true black the page colour itself, so an OLED screen is
    # off behind it. Its border (rand) and the rows on it (knop, vlakHover) keep it readable.
    r.append(f'    readonly property color surface: ck ? ck.vlak : donker ? (zwart ? "{ZWART["achter"]}" : "{donker["vlak"]}") : "{licht["vlak"]}"')
    r.append(f'    readonly property color verloopBegin: ck ? ck.accent : donker ? "{ROOD_VERLOOP_DONKER[0]}" : "{ROOD_VERLOOP[0]}"')
    r.append(f'    readonly property color verloopEind: ck ? ck.accent : donker ? "{ROOD_VERLOOP_DONKER[1]}" : "{ROOD_VERLOOP[1]}"')
    r.append("")
    r.append(f"    readonly property int rKnop: {MATEN['knop']}     // knoppen, velden, regels")
    r.append(f"    readonly property int rPil: {MATEN['pil']}      // buttons (pills)")
    r.append(f"    readonly property int rKaart: {MATEN['kaart']}    // kaarten en tegels")
    r.append(f"    readonly property int rGroot: {MATEN['groot']}    // pop-ups en panelen")
    r.append(f"    readonly property int schuifSpoor: {MATEN['schuif_spoor']}")
    r.append(f"    readonly property int schuifKnop: {MATEN['schuif_knop']}")
    for k, v in HOOGTES.items():
        r.append(f"    readonly property int {k}: {v}")
    r.append("")
    for k, v in LETTERMATEN.items():
        r.append(f"    readonly property int {qml_naam('letter_' + k)}: {v}")
    r.append(f'    readonly property string letter: "{LETTERS["tekst"]}"')
    r.append(f'    readonly property string kopLetter: "{LETTERS["kop"]}"')
    r.append("}")
    return "\n".join(r) + "\n"


def main(args: list[str]) -> int:
    inhoud = maak()
    fout = 0
    for d in DOELEN:
        if "--check" in args:
            if not d.exists() or d.read_text(encoding="utf-8") != inhoud:
                print(f"Niet bijgewerkt: {d} (draai python3 tools/design/make_qml.py)")
                fout = 1
        else:
            d.write_text(inhoud, encoding="utf-8", newline="\n")
            print(d)
    return fout


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
