#!/usr/bin/env python3
"""Test van de sneltoetsen zoals in Windows: geen enkele Windows-toets opent nog een KDE-programma.

Wat er getest wordt, zonder KDE en zonder iets aan je computer te veranderen (alles in een tijdelijke map):
  A. style.sh: de sed-regels voor Dolphin en Spectacle en de functie kde_sneltoetsen_uit, echt gedraaid (met
     set -euo pipefail, zoals build.sh) op een kopie van het echte .desktop-bestand van Spectacle
     (tools/sneltoetsen/org.kde.spectacle.desktop, ongewijzigd uit spectacle-6.8.3-1.fc44.x86_64.rpm van Fedora 44)
     en een nagemaakte /usr/share/applications en /usr/share/kglobalaccel (KWin 6.8 leest allebei): daarna geen
     enkele X-KDE-Shortcuts meer bij Spectacle, Dolphin, de KDE-instellingen, het emojivenster, KRunner en de
     Systeemmonitor (de rest van de bestanden blijft), de eigen sneltoetsbestanden van de laatste drie weg, en geen
     KDE-programma meer met een toets van BugOS. Twee keer draaien en ontbrekende bestanden: geen fout.
  B. bugos-panel, stap 8 (sneltoetsen_windows), echt gedraaid met een nagemaakte kglobalaccel (een nep-gdbus die
     antwoordt zoals kglobalaccel in KWin 6.8.3 in de test-VM): wat hij omzet, dat hij van je eigen keuze afblijft,
     dat hij geen dubbele toets maakt (kglobalaccel zelf houdt die niet tegen), dat elke regel maar één keer gaat, dat
     hij wacht als iets nog niet kan, en dat het in beide sessies werkt (BugOS-sessie en klassiek). Ook: de
     toetscodes kloppen met Qt (QKeySequence), en de volgorde van de regels.
  C. bugos-knip: lukt de foto niet, dan geen KDE-schermafbeelding (spectacle --region) meer, maar een BugOS-vraag
     (opnieuw proberen of sluiten). Met BUGOS_SNELTOETSEN_FOTO=<map>: ook een foto van die vraag.
  D. De toetsenkaart (KAART hieronder): elke toets klopt met wat de bouw en bugos-panel doen, en staat in
     docs/PROGRAMMAS.md ("Sneltoetsen zoals in Windows").
  E. tools/test_image.sh kijkt het in het gebouwde beeld na, en de bouw (build.yml) draait deze test.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_sneltoetsen.py
"""
from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QKeySequence  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STYLE = ROOT / "build_files/style.sh"
PANEEL = ROOT / "system_files/usr/bin/bugos-panel"
KNIP = ROOT / "system_files/usr/bin/bugos-knip"
APPS = ROOT / "system_files/usr/share/applications"
DOCS = ROOT / "docs/PROGRAMMAS.md"
SPECTACLE = ROOT / "tools/sneltoetsen/org.kde.spectacle.desktop"
FOTO = os.environ.get("BUGOS_SNELTOETSEN_FOTO", "")
fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def lees(pad: Path) -> str:
    # In een Windows-kopie van de repo staan CRLF-regeleinden; git en het beeld hebben LF.
    return pad.read_text(encoding="utf-8").replace("\r\n", "\n")


def code(naam: str) -> int:
    """De Qt-toetscode van één toets ("Meta+Up"), zoals kglobalaccel hem over D-Bus stuurt."""
    reeks = QKeySequence(naam, QKeySequence.SequenceFormat.PortableText)
    if reeks.count() != 1:
        raise ValueError(f"geen enkele toets: {naam!r}")
    return reeks[0].toCombined()


def toetsen_in(tekst: str) -> list[str]:
    """De toetsen achter X-KDE-Shortcuts= (met komma's, of een letterlijke \\t ertussen, zoals bij het touchpad)."""
    return [t.strip() for t in tekst.replace("\\t", ",").split(",") if t.strip()]


STYLE_TEKST = lees(STYLE)
PANEEL_TEKST = lees(PANEEL)

# De toetsen die KDE zelf zet, nagekeken in de test-VM (Fedora 44, KWin en Plasma 6.8.3): het tweede veld
# ('standaard') in ~/.config/kglobalshortcutsrc, en wat kglobalaccel in een eigen, virtuele KWin teruggaf
# (shortcutKeys/defaultShortcutKeys, 2026-11-30). Alleen de acties die stap 8 omzet of die de toetsenkaart noemt.
KDE_683 = {
    ("kwin", "Switch to Desktop 1"): {"Ctrl+F1", "Meta+F1"},
    ("kwin", "Switch to Desktop 2"): {"Ctrl+F2", "Meta+F2"},
    ("kwin", "Switch to Desktop 3"): {"Ctrl+F3", "Meta+F3"},
    ("kwin", "Switch to Desktop 4"): {"Ctrl+F4", "Meta+F4"},
    ("kwin", "ExposeClass"): {"Ctrl+F7", "Meta+F7"},
    ("kwin", "Expose"): {"Ctrl+F9", "Meta+F9"},
    ("kwin", "ExposeAll"): {"Launch (C)", "Ctrl+F10", "Meta+F10"},
    ("kwin", "Window Quick Tile Top"): {"Meta+Up"},
    ("kwin", "Window Quick Tile Bottom"): {"Meta+Down"},
    ("kwin", "Window Quick Tile Left"): {"Meta+Left"},
    ("kwin", "Window Quick Tile Right"): {"Meta+Right"},
    ("kwin", "Window Maximize"): {"Meta+PgUp"},
    ("kwin", "Window Minimize"): {"Meta+PgDown"},
    ("kwin", "Window Restore"): {"Meta+Backspace"},
    ("kwin", "Window Close"): {"Alt+F4"},
    ("kwin", "Show Desktop"): {"Meta+D"},
    ("kwin", "Walk Through Windows"): {"Alt+Tab", "Meta+Tab"},
    ("kwin", "BugOS Task View"): {"Meta+Tab"},          # (BugOS's own overview; KWin's switcher is first and has the key)
    ("kwin", "Window to Next Screen"): {"Meta+Shift+Right"},
    ("kwin", "Window to Previous Screen"): {"Meta+Shift+Left"},
    ("kwin", "Switch One Desktop to the Left"): {"Meta+Ctrl+Left"},
    ("kwin", "Switch One Desktop to the Right"): {"Meta+Ctrl+Right"},
    ("kwin", "view_zoom_in"): {"Meta++", "Meta+="},
    ("kwin", "view_zoom_out"): {"Meta+-"},
    ("plasmashell", "show dashboard"): {"Ctrl+F12"},
    ("plasmashell", "activate application launcher"): {"Meta", "Alt+F1"},
    # The screen reader (KGA_683 below): Windows key + Ctrl + Enter is added, like Narrator on Windows. The keys belong to
    # "[Desktop Action toggleScreenReader]" in that file, so that is what kglobalaccel calls the action (B425).
    ("org.kde.screenreader.desktop", "toggleScreenReader"): {"Meta+Alt+S"},
    ("ksmserver", "Lock Session"): {"Screensaver", "Meta+L"},
    ("ksmserver", "Log Out"): {"Ctrl+Alt+Del"},
}
# kglobalaccel (in KWin 6.8.3) vindt de standaardtoetsen van programma's op twee plekken (globalshortcutsregistry.cpp,
# nagekeken in de VM met een eigen, virtuele KWin): de bestanden in /usr/share/kglobalaccel, en elke app in
# /usr/share/applications met X-KDE-Shortcuts (ook een verborgen app). Beide zoals in de test-VM (Kinoite 44).
# Apps met een eigen sneltoets in /usr/share/applications (naast Spectacle, Dolphin en de KDE-instellingen hieronder):
APPS_683 = {
    "org.kde.konsole.desktop": "X-KDE-Shortcuts=Ctrl+Alt+T",
    "org.kde.plasma-systemmonitor.desktop": "X-KDE-Shortcuts=Meta+Esc",
    "org.kde.plasma.emojier.desktop": "X-KDE-Shortcuts=Meta+.,Meta+Ctrl+Alt+Shift+Space",
}
# De bestanden in /usr/share/kglobalaccel: een koppeling naar /usr/share/applications (Spectacle, Dolphin, de
# KDE-instellingen) of, zoals hier, een eigen bestand van het pakket.
KGA_683 = {
    "org.kde.konsole.desktop": "X-KDE-Shortcuts=Ctrl+Alt+T",
    "org.kde.krunner.desktop": "X-KDE-Shortcuts=Alt+Space,Alt+F2,Search",
    "org.kde.kscreen.desktop": "X-KDE-Shortcuts=Display,Meta+P",
    "org.kde.plasma-systemmonitor.desktop": "X-KDE-Shortcuts=Meta+Esc",
    "org.kde.plasma.emojier.desktop": "X-KDE-Shortcuts=Meta+.,Meta+Ctrl+Alt+Shift+Space",
    "org.kde.screenreader.desktop": "X-KDE-Shortcuts=Meta+Alt+S",
    "org.kde.touchpadshortcuts.desktop": "X-KDE-Shortcuts=Touchpad Toggle\\tMeta+Ctrl+Touchpad Toggle",
}
# Toetsen die bij BugOS horen (of die naar het programma moeten gaan): geen KDE-onderdeel mag ze na de bouw nog hebben.
WINDOWS = {"Meta+R", "Meta+S", "Meta+Up", "Meta+Down", "Print", "Meta+Print", "Shift+Print", "Meta+Shift+S",
           "Meta+Esc", "Meta+.", "Alt+Space", "Alt+F2", "Meta+E", "Meta+I", "Tools"} | {f"Ctrl+F{n}" for n in range(1, 13)}


# --- A. style.sh ---------------------------------------------------------------------------------------------------
_blok = re.search(r"^# >>> sneltoetsen.*?\n(.*?)^# <<< sneltoetsen\n", STYLE_TEKST, re.S | re.M)
klopt(_blok is not None and "kde_sneltoetsen_uit() {" in _blok.group(1),
      "A1: style.sh heeft de functie kde_sneltoetsen_uit tussen de merktekens")
klopt(re.search(r"^kde_sneltoetsen_uit /usr/share/applications /usr/share/kglobalaccel$", STYLE_TEKST, re.M) is not None,
      "A1: style.sh roept hem aan op /usr/share/applications en /usr/share/kglobalaccel")
# Het hele stuk over sneltoetsen, zoals de bouw het draait: van Dolphin (Win+E) tot en met de koppelingen van de
# BugOS-apps in /usr/share/kglobalaccel. Daarin staan de twee oude sed-regels (die vast blijven: tools/test_knip.py en
# tools/test_os_system.sh kijken ernaar), de functie en de lus.
_stuk = re.search(r"^sed -i 's/\^X-KDE-Shortcuts=Meta\+E\$//'.*?^for app in bugos-task-manager [^\n]*\n.*?^done\n",
                  STYLE_TEKST, re.S | re.M)
klopt(_stuk is not None and "kde_sneltoetsen_uit /usr/share/applications" in (_stuk.group(0) if _stuk else ""),
      "A1: in style.sh staat de functie tussen de sed-regels en de koppelingen van de BugOS-apps")
klopt("Tools,Meta+I" not in STYLE_TEKST and "X-KDE-Shortcuts=Tools" not in STYLE_TEKST,
      "A1: style.sh laat de KDE-instellingen de toets 'Tools' niet meer houden")
SPECTACLE_TEKST = lees(SPECTACLE)
klopt(hashlib.sha256(SPECTACLE_TEKST.encode("utf-8")).hexdigest()
      == "2f698cce9dfc961a7da473d547b3788c7b1c55f0daccf4fc0de52ed376766077",
      "A2: de kopie van Spectacle is precies die uit spectacle-6.8.3-1.fc44 (sha256 zoals in rpm -q --dump)")
_spec_toetsen = [r.split("=", 1)[1] for r in SPECTACLE_TEKST.splitlines() if r.startswith("X-KDE-Shortcuts=")]
klopt(len(_spec_toetsen) == 8 and "Meta+Shift+R,Meta+R" in _spec_toetsen and "Shift+Print" in _spec_toetsen,
      f"A2: Spectacle 6.8.3 meldt 8 sneltoetsregels aan, ook Win+R en Shift+PrtSc ({_spec_toetsen})")

DOLPHIN = "[Desktop Entry]\nType=Application\nName=Dolphin\nExec=dolphin %u\nX-KDE-Shortcuts=Meta+E\n"
INSTELLINGEN = ("[Desktop Entry]\nExec=systemsettings\nX-KDE-Shortcuts=Tools,Meta+I\nName=System Settings\n\n"
                "[Desktop Action kcm-users]\nName=Users\nExec=systemsettings kcm_users\n")


def maak_wortel(d: Path, kopie_spectacle: bool = False) -> tuple[Path, Path]:
    """Een nagemaakte /usr/share/applications en /usr/share/kglobalaccel zoals in Kinoite 44 (de VM)."""
    apps, kga = d / "applications", d / "kglobalaccel"
    apps.mkdir()
    kga.mkdir()
    (apps / "org.kde.spectacle.desktop").write_text(SPECTACLE_TEKST, encoding="utf-8", newline="\n")
    (apps / "org.kde.dolphin.desktop").write_text(DOLPHIN, encoding="utf-8", newline="\n")
    (apps / "systemsettings.desktop").write_text(INSTELLINGEN, encoding="utf-8", newline="\n")
    for app in ("bugos-task-manager", "bugos-files", "bugos-settings", "bugos-knip"):
        shutil.copy(APPS / f"{app}.desktop", apps / f"{app}.desktop")
    for naam in ("org.kde.dolphin.desktop", "systemsettings.desktop", "org.kde.spectacle.desktop"):
        if naam == "org.kde.spectacle.desktop" and kopie_spectacle:
            (kga / naam).write_text(SPECTACLE_TEKST, encoding="utf-8", newline="\n")
        else:
            (kga / naam).symlink_to(apps / naam)   # zoals in de VM: een koppeling naar /usr/share/applications
    for naam, regel in KGA_683.items():
        (kga / naam).write_text(f"[Desktop Entry]\nName={naam}\n{regel}\n", encoding="utf-8", newline="\n")
    for naam, regel in APPS_683.items():
        (apps / naam).write_text(f"[Desktop Entry]\nType=Application\nNoDisplay=true\nName={naam}\nExec={naam}\n{regel}\n",
                                 encoding="utf-8", newline="\n")
    return apps, kga


def draai_style(apps: Path, kga: Path, code_: str) -> subprocess.CompletedProcess:
    """Een stuk style.sh met set -euo pipefail (zoals build.sh), met de echte mappen vervangen door de nagemaakte."""
    code_ = code_.replace("/usr/share/applications", str(apps)).replace("/usr/share/kglobalaccel", str(kga))
    return subprocess.run(["bash", "-c", "set -euo pipefail\n" + code_], capture_output=True, text=True, timeout=60)


def kde_toetsen(apps: Path, kga: Path) -> list[tuple[str, str]]:
    """Wat kglobalaccel zou lezen, op allebei de plekken: (bestand, toets) voor elk KDE-programma (koppelingen
    gevolgd; de BugOS-apps niet)."""
    uit = []
    for f in sorted(kga.glob("*.desktop")) + sorted(apps.glob("*.desktop")):
        if f.name.startswith("bugos-") or not f.exists():
            continue
        for regel in lees(f).splitlines():
            if regel.startswith("X-KDE-Shortcuts="):
                uit += [(f"{f.parent.name}/{f.name}", t) for t in toetsen_in(regel.split("=", 1)[1])]
    return uit


def bezette_toetsen(apps: Path, kga: Path) -> list[str]:
    """De toetsen uit de Windows-lijst die een KDE-programma na de bouw nog heeft."""
    return [f"{f}: {t}" for f, t in kde_toetsen(apps, kga) if t in WINDOWS]


if _blok and _stuk and shutil.which("bash"):
    with tempfile.TemporaryDirectory() as t:
        apps, kga = maak_wortel(Path(t))
        u = draai_style(apps, kga, _stuk.group(0))
        na = lees(apps / "org.kde.spectacle.desktop")
        klopt(u.returncode == 0, f"A3: het stuk uit style.sh draait zonder fout ({u.returncode}, {u.stderr.strip()[:300]})")
        klopt("X-KDE-Shortcuts" not in na, "A3: Spectacle heeft geen enkele sneltoets meer (ook niet in de acties)")
        _voor = [r for r in SPECTACLE_TEKST.splitlines() if r.strip() and not r.startswith("X-KDE-Shortcuts=")]
        klopt([r for r in na.splitlines() if r.strip()] == _voor,
              "A3: verder is Spectacle precies hetzelfde (namen, Exec, alle acties): de stille motor van het Knipprogramma")
        klopt("X-KDE-Shortcuts" not in lees(apps / "org.kde.dolphin.desktop")
              and "X-KDE-Shortcuts" not in lees(apps / "systemsettings.desktop")
              and "Exec=systemsettings kcm_users" in lees(apps / "systemsettings.desktop"),
              "A3: Dolphin (Win+E) en de KDE-instellingen (Win+I en 'Tools') hebben geen sneltoets meer")
        _weg = ["org.kde.plasma.emojier.desktop", "org.kde.krunner.desktop", "org.kde.plasma-systemmonitor.desktop"]
        klopt(not any((kga / n).exists() for n in _weg),
              "A4: het emojivenster (Win+.), KRunner (Alt+Spatie, Alt+F2) en de Systeemmonitor (Win+Esc) zijn uit "
              "/usr/share/kglobalaccel")
        _blijft = [n for n in KGA_683 if n not in _weg and n != "org.kde.konsole.desktop"]
        klopt(all(lees(kga / n) == f"[Desktop Entry]\nName={n}\n{KGA_683[n]}\n" for n in _blijft)
              and "X-KDE-Shortcuts" not in lees(kga / "org.kde.konsole.desktop"),
              f"A4: the screen chooser (Win+P), the screen reader and the touchpad keep their keys; Konsole loses Ctrl+Alt+T to the BugOS Terminal ({_blijft})")
        # kglobalaccel 6.8 leest ook elke app in /usr/share/applications met X-KDE-Shortcuts: zonder dit hielden het
        # emojivenster en de Systeemmonitor in de VM hun toets, ook zonder hun bestand in /usr/share/kglobalaccel.
        _app_na = {n: lees(apps / n) for n in APPS_683}
        klopt(all("X-KDE-Shortcuts" not in _app_na[n] and f"Exec={n}" in _app_na[n]
                  for n in ("org.kde.plasma.emojier.desktop", "org.kde.plasma-systemmonitor.desktop"))
              and "X-KDE-Shortcuts" not in _app_na["org.kde.konsole.desktop"],
              "A4: ook hun app in /usr/share/applications heeft geen sneltoets meer (die leest KWin 6.8 ook), Konsole ook niet")
        klopt(all((kga / n).is_symlink() for n in ("org.kde.spectacle.desktop", "org.kde.dolphin.desktop",
                                                   "systemsettings.desktop")),
              "A4: de koppelingen van Spectacle, Dolphin en de KDE-instellingen blijven koppelingen (sed -i op het doel)")
        _bugos = {n: os.readlink(kga / f"{n}.desktop") for n in ("bugos-task-manager", "bugos-files", "bugos-settings",
                                                                  "bugos-knip") if (kga / f"{n}.desktop").is_symlink()}
        klopt(len(_bugos) == 4 and all(v == f"../applications/{n}.desktop" for n, v in _bugos.items()),
              f"A4: de BugOS-apps staan in /usr/share/kglobalaccel als koppeling ({_bugos})")
        _bezet = bezette_toetsen(apps, kga)
        klopt(not _bezet, f"A5: geen KDE-programma heeft nog een toets van BugOS, op geen van beide plekken ({_bezet})")
        klopt(sorted({t for _, t in kde_toetsen(apps, kga)}) == sorted(
              {"Display", "Meta+P", "Meta+Alt+S", "Touchpad Toggle", "Meta+Ctrl+Touchpad Toggle"}),
              f"A5: wat KDE-programma's nog hebben: alleen Win+P, de schermlezer en het touchpad "
              f"({sorted({t for _, t in kde_toetsen(apps, kga)})})")
        u2 = draai_style(apps, kga, _blok.group(1) + "kde_sneltoetsen_uit /usr/share/applications /usr/share/kglobalaccel\n")
        klopt(u2.returncode == 0 and lees(apps / "org.kde.spectacle.desktop") == na,
              f"A6: nog een keer draaien: geen fout, en niets verandert ({u2.returncode}, {u2.stderr.strip()[:200]})")
    with tempfile.TemporaryDirectory() as t:
        # Een andere Fedora: Spectacle's sneltoetsbestand is een eigen kopie, geen koppeling. Dan gaat het daar ook uit.
        apps, kga = maak_wortel(Path(t), kopie_spectacle=True)
        u = draai_style(apps, kga, _stuk.group(0))
        klopt(u.returncode == 0 and not (kga / "org.kde.spectacle.desktop").is_symlink()
              and "X-KDE-Shortcuts" not in lees(kga / "org.kde.spectacle.desktop"),
              f"A6: is Spectacle's sneltoetsbestand een eigen kopie, dan gaan de toetsen daar ook uit ({u.returncode})")
    with tempfile.TemporaryDirectory() as t:
        # Zonder één van deze KDE-bestanden (een nieuwe KDE, of een ander pakket weg): de bouw mag niet breken.
        apps, kga = Path(t) / "applications", Path(t) / "kglobalaccel"
        apps.mkdir()
        kga.mkdir()
        u = draai_style(apps, kga, _blok.group(1) + "kde_sneltoetsen_uit /usr/share/applications /usr/share/kglobalaccel\n")
        klopt(u.returncode == 0 and not any(apps.iterdir()) and not any(kga.iterdir()),
              f"A6: zonder Spectacle, Dolphin, KDE-instellingen en KDE-sneltoetsbestanden: geen fout ({u.returncode}, "
              f"{u.stderr.strip()[:200]})")
else:
    klopt(False, "A3: het stuk over sneltoetsen in style.sh is niet te vinden (of geen bash)")


# --- B. bugos-panel, stap 8 ----------------------------------------------------------------------------------------
_codes_blok = re.search(r"^declare -A SNELTOETS_CODE=\(\n(.*?)^\)\n", PANEEL_TEKST, re.S | re.M)
SNELTOETS_CODE: dict[str, int] = {}
if _codes_blok:
    for naam1, naam2, getal in re.findall(r'\[(?:"([^"]+)"|([^]"]+))\]=(\d+)', _codes_blok.group(1)):
        SNELTOETS_CODE[naam1 or naam2] = int(getal)
_fout_codes = {n: c for n, c in SNELTOETS_CODE.items() if code(n) != c}
klopt(len(SNELTOETS_CODE) >= 20 and not _fout_codes,
      f"B1: elke toetscode in bugos-panel klopt met Qt (QKeySequence) ({len(SNELTOETS_CODE)} toetsen; fout: {_fout_codes})")
klopt(SNELTOETS_CODE.get("Meta") == int(Qt.Key.Key_Meta.value) == 16777250,
      "B1: 'Meta' is de Windows-toets alleen (Qt::Key_Meta), zoals kglobalaccel hem teruggaf in de VM")

_regels_blok = re.search(r"^SNELTOETS_REGELS=\(\n(.*?)^\)\n", PANEEL_TEKST, re.S | re.M)
REGELS: list[dict] = []
if _regels_blok:
    for r in re.findall(r'^    "([^"\n]*)"$', _regels_blok.group(1), re.M):
        delen = r.split("|")
        if len(delen) == 5:
            REGELS.append({"id": delen[0], "onderdeel": delen[1], "actie": delen[2],
                           "kde": [x for x in delen[3].split(",") if x], "bugos": [x for x in delen[4].split(",") if x]})
klopt(len(REGELS) == 16 and len({r["id"] for r in REGELS}) == len(REGELS),
      f"B2: 16 regels in stap 8, elk met een eigen id ({[r['id'] for r in REGELS]})")
klopt(all("'" not in r["onderdeel"] + r["actie"] and '"' not in r["onderdeel"] + r["actie"] for r in REGELS),
      "B2: geen aanhalingstekens in de namen (ze gaan tussen enkele aanhalingstekens naar D-Bus)")
_onbekend = sorted({t for r in REGELS for t in r["kde"] + r["bugos"] if t not in SNELTOETS_CODE})
klopt(not _onbekend, f"B2: elke toets uit de regels heeft een code ({_onbekend})")
_anders = {r["id"]: (sorted(r["kde"]), sorted(KDE_683.get((r["onderdeel"], r["actie"]), {"?"})))
           for r in REGELS if set(r["kde"]) != KDE_683.get((r["onderdeel"], r["actie"]))}
klopt(not _anders, f"B2: de 'toetsen van KDE' in elke regel zijn echt die van KWin en Plasma 6.8.3 (VM) ({_anders})")
_overview = lees(ROOT / "system_files/usr/share/kwin/effects/bugos_overview/contents/ui/main.qml")
klopt(re.search(r'name: "BugOS Task View"\n[^\n]*\n\s*sequence: "Meta\+Tab"', _overview) is not None,
      "B2: the overview of BugOS asks KWin for Win+Tab, by the name in step 8 (B751)")
# Een toets die een regel erbij zet, moet vrij zijn: niet in de KDE-toetsen van een latere regel of van een andere
# actie die KDE kent (anders blijft die regel steeds wachten), of eerder vrijgemaakt door een vorige regel.
_volgorde = []
for i, r in enumerate(REGELS):
    for t in set(r["bugos"]) - set(r["kde"]):
        vrijgemaakt = any(t in v["kde"] and t not in v["bugos"] for v in REGELS[:i])
        ook_bij = [f"{o}/{a}" for (o, a), k in KDE_683.items() if t in k and (o, a) != (r["onderdeel"], r["actie"])]
        if ook_bij and not vrijgemaakt:
            _volgorde.append(f"{r['id']}: {t} ({ook_bij})")
klopt(not _volgorde, f"B2: elke toets die erbij komt, is vrij of al vrijgemaakt door een eerdere regel ({_volgorde})")

NEP_GDBUS = r'''#!/usr/bin/env python3
# Nep-gdbus voor tools/test_sneltoetsen.py: een kleine kglobalaccel, zoals die in KWin 6.8.3 (nagekeken in de VM met
# een eigen, virtuele KWin): dezelfde methodes en precies dezelfde tekst terug. Net zo slordig als de echte:
# setForeignShortcutKeys houdt een dubbele toets niet tegen, isGlobalShortcutAvailable zegt wel eerlijk of een toets
# al van een actie is, en een onbekende actie geeft gewoon 'geen toetsen'. Elke aanroep komt in het logboek.
import json, os, re, sys
pad = os.environ["NEP_KGA"]
with open(pad, encoding="utf-8") as f:
    s = json.load(f)
args = sys.argv[1:]
with open(pad + ".log", "a", encoding="utf-8") as f:
    f.write(json.dumps(args) + "\n")
methode = args[args.index("--method") + 1] if "--method" in args else ""
rest = args[args.index("--method") + 2:] if "--method" in args else []
if methode.endswith("NameHasOwner"):
    print("(true,)" if rest and rest[0] in s.get("namen", []) else "(false,)")
    sys.exit(0)
if not methode.startswith("org.kde.KGlobalAccel."):
    sys.exit(0)   # Plasma (evaluateScript) e.d.: stil
if "org.kde.kglobalaccel" not in s.get("namen", []) or s.get("antwoord") == "geen":
    print("Error: GDBus.Error:org.freedesktop.DBus.Error.ServiceUnknown: The name is not activatable", file=sys.stderr)
    sys.exit(1)
if s.get("antwoord") == "vreemd":
    print("(true,)")
    sys.exit(0)
acties = s["acties"]   # "onderdeel|actie" -> {"nu": [codes], "std": [codes]}
def actie(tekst):
    delen = re.findall(r"'([^']*)'", tekst)
    return acties.get(delen[0] + "|" + delen[1]) if len(delen) == 4 else None
def reeksen(codes):
    return "([" + ", ".join("([%d, 0, 0, 0],)" % c for c in codes) + "],)" if codes else "(@a(ai) [],)"
naam = methode.rsplit(".", 1)[1]
if naam in ("shortcutKeys", "defaultShortcutKeys"):
    a = actie(rest[0])
    print(reeksen([] if a is None else a["nu" if naam == "shortcutKeys" else "std"]))
elif naam == "isGlobalShortcutAvailable":
    print("(false,)" if any(int(rest[0]) in a["nu"] for a in acties.values()) else "(true,)")
elif naam == "setForeignShortcutKeys":
    a = actie(rest[0])
    codes = [] if rest[1] == "@a(ai) []" else [int(x) for x in re.findall(r"\(\[(-?\d+), 0, 0, 0\],\)", rest[1])]
    if a is not None:
        a["nu"] = codes
        with open(pad, "w", encoding="utf-8") as f:
            json.dump(s, f)
    print("()")
else:
    print("Error: GDBus.Error:org.freedesktop.DBus.Error.UnknownMethod", file=sys.stderr)
    sys.exit(1)
'''
ALLE_MERKEN = ["paneel-hernoemd-1", "paneel-standaard-1", "paneel-systeemvak-1", "paneel-taakbalkruimte-1",
               "paneel-verhouding-2", "paneel-bureaubladmenu-1", "paneel-systeemvak-2", "paneel-sneltoets-1"]


class Kga:
    """bugos-panel in een tijdelijke map, met de nep-gdbus (en een stille qdbus6 en sleep) op PATH."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.thuis = tmp / "thuis"
        self.merk = self.thuis / ".config" / "bugos"
        self.merk.mkdir(parents=True)
        self.staat_pad = tmp / "kga.json"
        self.script = tmp / "paneel"
        self.script.write_text(PANEEL_TEKST.replace("/usr/share/bugos", str(ROOT / "system_files/usr/share/bugos")),
                               encoding="utf-8", newline="\n")
        (self.bin / "gdbus").write_text(NEP_GDBUS, encoding="utf-8", newline="\n")
        for naam in ("qdbus6", "sleep", "notify-send", "kdialog"):
            (self.bin / naam).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8", newline="\n")
        for p in self.bin.iterdir():
            p.chmod(0o755)

    def zet(self, acties: dict, namen=("org.kde.kglobalaccel", "org.kde.plasmashell"), antwoord: str = "") -> None:
        self.staat_pad.write_text(json.dumps({"acties": acties, "namen": list(namen), "antwoord": antwoord}),
                                  encoding="utf-8")
        Path(str(self.staat_pad) + ".log").write_text("", encoding="utf-8")

    def staat(self) -> dict:
        return json.loads(self.staat_pad.read_text(encoding="utf-8"))["acties"]

    def log(self) -> list[list[str]]:
        return [json.loads(r) for r in Path(str(self.staat_pad) + ".log").read_text(encoding="utf-8").splitlines() if r]

    def gezet(self) -> list[list[str]]:
        """De setForeignShortcutKeys-aanroepen: [actie-id, toetsen] zoals ze naar D-Bus gingen."""
        return [a[-2:] for a in self.log() if "org.kde.KGlobalAccel.setForeignShortcutKeys" in a]

    def klaar(self) -> list[str]:
        f = self.merk / "paneel-sneltoetsen-klaar"
        return f.read_text(encoding="utf-8").split() if f.exists() else []

    def draai(self, bugos_sessie: bool = True) -> subprocess.CompletedProcess:
        """bugos-panel standaard, zoals bij het inloggen. Het logboek begint leeg: het laat alleen deze keer zien."""
        Path(str(self.staat_pad) + ".log").write_text("", encoding="utf-8")
        env = dict(os.environ, HOME=str(self.thuis), XDG_CONFIG_HOME=str(self.thuis / ".config"),
                   PATH=f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}", NEP_KGA=str(self.staat_pad),
                   LANG="nl_NL.UTF-8", LANGUAGE="")
        for k in ("LC_ALL", "LC_MESSAGES", "BUGOS_SCHIL"):
            env.pop(k, None)
        if bugos_sessie:
            env["BUGOS_SCHIL"] = "1"
        else:
            # Klassiek: de stappen 0 tot 7 zijn al gedaan (die test tools/test_native_shell.py); alleen stap 8 telt.
            for m in ALLE_MERKEN:
                (self.merk / m).touch()
        return subprocess.run(["bash", str(self.script), "standaard"], env=env, capture_output=True, text=True,
                              timeout=120)


def actie_staat(onderdeel: str, actie: str, nu, std=None) -> tuple[str, dict]:
    """Een actie in de nagemaakte kglobalaccel: toetsnamen -> codes (nu = de toetsen nu, std = die van het programma)."""
    nu_codes = [code(t) for t in nu]
    return f"{onderdeel}|{actie}", {"nu": nu_codes, "std": [code(t) for t in (nu if std is None else std)]}


def kde_vers(sessie: str = "bugos") -> dict:
    """Een gebruiker die nooit aan de toetsen kwam, net na het inloggen (zoals de VM gaf). In de BugOS-sessie meldt
    bugos-shell de Windows-toets aan zonder standaard (VM: defaultShortcutKeys leeg, zie integrator), en Plasma's
    Ctrl+F12 bestaat er niet (Plasma draaide nooit). Spectacle heeft na de bouw geen toetsen meer."""
    acties = dict(actie_staat(o, a, sorted(k)) for (o, a), k in KDE_683.items()
                  if (o, a) != ("plasmashell", "show dashboard") or sessie == "klassiek")
    if sessie == "bugos":
        acties.update([actie_staat("plasmashell", "activate application launcher", ["Meta", "Alt+F1"], [])])
    acties.update([actie_staat("org.kde.spectacle.desktop", "RecordRegion", []),
                   actie_staat("org.kde.konsole.desktop", "_launch", ["Ctrl+Alt+T"])])
    return acties


def toetsen_van(staat: dict, onderdeel: str, actie: str) -> set[int]:
    return set(staat.get(f"{onderdeel}|{actie}", {}).get("nu", []))


def bugos_doel(r: dict) -> set[int]:
    return {code(t) for t in r["bugos"]}


def dubbel(staat: dict) -> list[str]:
    """Toetsen die na de stap bij twee acties horen (kglobalaccel zelf houdt dat niet tegen)."""
    gezien: dict[int, str] = {}
    uit = []
    for naam, a in staat.items():
        for c in a["nu"]:
            if c in gezien:
                uit.append(f"{QKeySequence(c).toString()}: {gezien[c]} en {naam}")
            gezien[c] = naam
    return uit


ALLE_IDS = [r["id"] for r in REGELS]
if REGELS and shutil.which("bash"):
    # B3: een nieuwe gebruiker in de BugOS-sessie (bugos-shell).
    with tempfile.TemporaryDirectory() as t:
        k = Kga(Path(t))
        k.zet(kde_vers("bugos"))
        u = k.draai()
        s = k.staat()
        _mis = [r["id"] for r in REGELS if r["id"] != "bureaublad-tonen"
                and toetsen_van(s, r["onderdeel"], r["actie"]) != bugos_doel(r)]
        klopt(u.returncode == 0 and not _mis,
              f"B3: BugOS-sessie, nieuwe gebruiker: elke regel zet de toetsen van BugOS ({u.returncode}, nog niet: {_mis})")
        klopt(toetsen_van(s, "kwin", "Switch to Desktop 4") == {code("Meta+F4")}
              and toetsen_van(s, "kwin", "Window Maximize") == {code("Meta+Up"), code("Meta+PgUp")}
              and toetsen_van(s, "kwin", "Window Restore") == {code("Meta+Down"), code("Meta+Backspace")}
              and toetsen_van(s, "kwin", "Window Quick Tile Top") == set()
              and toetsen_van(s, "plasmashell", "activate application launcher")
              == {code("Meta"), code("Alt+F1"), code("Meta+R"), code("Meta+S")},
              "B3: Ctrl+F4 is vrij (Win+F4 blijft), Win+pijl omhoog maximaliseert, Win+pijl omlaag zet terug, Win+R en "
              "Win+S openen het startmenu")
        klopt(toetsen_van(s, "kwin", "Window Minimize") == {code("Meta+PgDown")}
              and toetsen_van(s, "kwin", "Show Desktop") == {code("Meta+D")}
              and toetsen_van(s, "org.kde.konsole.desktop", "_launch") == {code("Ctrl+Alt+T")},
              "B3: andere toetsen (Win+PgDn, Win+D, Konsole) blijven precies zoals ze waren")
        klopt(not dubbel(s), f"B3: geen toets hoort daarna bij twee acties ({dubbel(s)})")
        klopt(k.klaar() == [i for i in ALLE_IDS if i != "bureaublad-tonen"],
              f"B3: elke regel is onthouden, behalve Ctrl+F12: Plasma heeft die nog nooit aangemeld ({k.klaar()})")
        _max = [g for g in k.gezet() if g[0] == "['kwin','Window Maximize','kwin','Window Maximize']"]
        klopt(_max == [["['kwin','Window Maximize','kwin','Window Maximize']", "[([285212691, 0, 0, 0],), ([285212694, 0, 0, 0],)]"]],
              f"B3: naar kglobalaccel gaat precies wat de echte verwacht: vier namen, elke toets als vier codes ({_max})")
        _leeg = [g for g in k.gezet() if g[0] == "['kwin','Window Quick Tile Top','kwin','Window Quick Tile Top']"]
        klopt(_leeg == [["['kwin','Window Quick Tile Top','kwin','Window Quick Tile Top']", "@a(ai) []"]],
              f"B3: geen toets is '@a(ai) []', zoals in de VM ({_leeg})")
        _volg = [g[0] for g in k.gezet()]
        klopt(_volg.index("['kwin','Window Quick Tile Top','kwin','Window Quick Tile Top']")
              < _volg.index("['kwin','Window Maximize','kwin','Window Maximize']"),
              "B3: Win+pijl omhoog gaat eerst van de bovenste helft af, en dan pas naar maximaliseren")
        # KWin gives a key to the first that asks, and that is its own switcher: Win+Tab never opened Task view (B751).
        _tab = [g for g in k.gezet() if "Walk Through Windows'" in g[0] or "BugOS Task View" in g[0]]
        klopt([(g[0].split("'")[3], g[1]) for g in _tab] == [("Walk Through Windows", "[([150994945, 0, 0, 0],)]"),
                                                             ("BugOS Task View", "[([285212673, 0, 0, 0],)]")],
              f"B3: Win+Tab leaves the window switcher (Alt+Tab stays), and then Task view asks for it again ({_tab})")
        # B4: nog een keer inloggen: wat klaar is, wordt niet meer bekeken; alleen Ctrl+F12 nog (bestaat nog niet).
        u = k.draai()
        _vraag = [a for a in k.log() if any(x.startswith("org.kde.KGlobalAccel.") for x in a)]
        klopt(u.returncode == 0 and not k.gezet()
              and all("['plasmashell','show dashboard','plasmashell','show dashboard']" in a for a in _vraag),
              f"B4: de volgende keer inloggen: niets meer veranderd, alleen Ctrl+F12 nog gevraagd ({len(_vraag)} vragen)")
        # B5: je opent een keer de klassieke sessie: Plasma meldt Ctrl+F12 aan. Stap 8 draait daar ook.
        s = k.staat()
        s.update([actie_staat("plasmashell", "show dashboard", ["Ctrl+F12"])])
        k.zet(s)
        u = k.draai(bugos_sessie=False)
        klopt(u.returncode == 0 and toetsen_van(k.staat(), "plasmashell", "show dashboard") == set()
              and k.klaar() == [i for i in ALLE_IDS if i != "bureaublad-tonen"] + ["bureaublad-tonen"],
              f"B5: klassieke sessie: daar draait stap 8 ook, en nu gaat Ctrl+F12 eraf ({u.returncode}, {k.klaar()[-2:]})")
        # B6: wat klaar is, blijft van jou: zet je later zelf een toets van KDE terug, dan laat BugOS die staan.
        s = k.staat()
        s.update([actie_staat("kwin", "Window Quick Tile Top", ["Meta+Up"]),
                  actie_staat("kwin", "Window Maximize", ["Meta+PgUp"]),
                  actie_staat("kwin", "Switch to Desktop 1", ["Ctrl+F1", "Meta+F1"])])
        k.zet(s)
        u = k.draai()
        klopt(u.returncode == 0 and not k.gezet() and toetsen_van(k.staat(), "kwin", "Window Quick Tile Top") == {code("Meta+Up")},
              "B6: zet je daarna zelf de toetsen van KDE terug, dan blijft dat zo (elke regel maar één keer)")

    # B7: je eigen keuzes (van vóór deze stap) blijven, en BugOS maakt nooit een dubbele toets.
    with tempfile.TemporaryDirectory() as t:
        k = Kga(Path(t))
        s = kde_vers("bugos")
        s.update([actie_staat("kwin", "Window Quick Tile Top", ["Meta+Up", "Meta+Shift+Up"]),   # zelf gekozen
                  actie_staat("kwin", "Switch to Desktop 1", ["Ctrl+F1"]),                     # Win+F1 zelf weg
                  actie_staat("kwin", "Window Restore", [], ["Meta+Backspace"]),               # zelf leeggemaakt
                  actie_staat("kwin", "Expose", ["Meta+F9", "Ctrl+F9"])])                      # andere volgorde
        k.zet(s)
        u = k.draai()
        s = k.staat()
        klopt(toetsen_van(s, "kwin", "Window Quick Tile Top") == {code("Meta+Up"), code("Meta+Shift+Up")}
              and toetsen_van(s, "kwin", "Switch to Desktop 1") == {code("Ctrl+F1")}
              and toetsen_van(s, "kwin", "Window Restore") == set()
              and {"helft-boven", "bureaublad-1", "terugzetten"} <= set(k.klaar()),
              "B7: wat je zelf koos of leegmaakte, blijft van jou (en is onthouden)")
        klopt(toetsen_van(s, "kwin", "Window Maximize") == {code("Meta+PgUp")} and "maximaliseren" not in k.klaar(),
              "B7: is Win+pijl omhoog van jou (bovenste helft), dan blijft maximaliseren zoals het was en wacht de regel")
        klopt(not dubbel(s), f"B7: geen dubbele toetsen ({dubbel(s)})")
        klopt(toetsen_van(s, "kwin", "Expose") == {code("Meta+F9")},
              "B7: de volgorde van de toetsen maakt niet uit (kglobalaccel bewaart een verzameling)")
        # Een ander programma heeft Win+R: het startmenu krijgt hem niet (en Win+S dus ook nog niet), de regel wacht.
        s.update([actie_staat("org.voorbeeld.app.desktop", "_launch", ["Meta+R"])])
        s.update([actie_staat("plasmashell", "activate application launcher", ["Meta", "Alt+F1"], [])])
        k.zet(s)
        (k.merk / "paneel-sneltoetsen-klaar").write_text("", encoding="utf-8")
        u = k.draai()
        s = k.staat()
        klopt(toetsen_van(s, "plasmashell", "activate application launcher") == {code("Meta"), code("Alt+F1")}
              and "startmenu-zoeken" not in k.klaar() and not dubbel(s),
              "B7: heeft een ander programma Win+R al, dan blijft het startmenu zoals het was en wacht de regel")

    # B8: niets te doen als kglobalaccel er niet is of vreemd antwoordt: niets veranderd, niets onthouden.
    for _naam, _namen, _antwoord in (("niet op de bus", ("org.kde.plasmashell",), ""),
                                      ("antwoordt met een fout", ("org.kde.kglobalaccel", "org.kde.plasmashell"), "geen"),
                                      ("antwoordt vreemd", ("org.kde.kglobalaccel", "org.kde.plasmashell"), "vreemd")):
        with tempfile.TemporaryDirectory() as t:
            k = Kga(Path(t))
            k.zet(kde_vers("bugos"), namen=_namen, antwoord=_antwoord)
            _voor = k.staat()
            u = k.draai()
            klopt(u.returncode == 0 and not k.gezet() and k.staat() == _voor and not k.klaar(),
                  f"B8: kglobalaccel {_naam}: niets veranderd, niets onthouden (de volgende keer opnieuw) ({u.returncode})")

    # B9: BugOS-sessie, bugos-shell is er (nog) niet: KWin's regels gaan door, de Windows-toets wacht.
    with tempfile.TemporaryDirectory() as t:
        k = Kga(Path(t))
        s = kde_vers("bugos")
        del s["plasmashell|activate application launcher"]
        k.zet(s, namen=("org.kde.kglobalaccel",))
        u = k.draai()
        _wacht = [i for i in ALLE_IDS if i not in k.klaar()]
        klopt(u.returncode == 0 and _wacht == ["bureaublad-tonen", "startmenu-zoeken"],
              f"B9: zonder bugos-shell: KWin's toetsen gaan om, het startmenu en Ctrl+F12 wachten ({_wacht})")
        _wacht_shell = [a for a in k.log() if a[-1:] == ["org.kde.plasmashell"]]
        klopt(len(_wacht_shell) >= 2, f"B9: eerst even gewacht op bugos-shell ({len(_wacht_shell)} keer gevraagd)")

    # B10: zo staat het in bugos-panel: stap 8 alleen bij 'standaard', in de BugOS-sessie vóór het stoppen, en in de
    # klassieke sessie na stap 7 en vóór het slot.
    _schil = re.search(r'^if \[ "\$\{BUGOS_SCHIL:-\}" = 1 \]; then\n(.*?)^fi\n', PANEEL_TEKST, re.S | re.M)
    klopt(_schil is not None and re.search(r'if \[ "\$WAT" = standaard \]; then\n(.*?)\n        sneltoetsen_windows\n',
                                           _schil.group(1), re.S) is not None
          and _schil.group(1).index("sneltoetsen_windows") < _schil.group(1).index("exit 0"),
          "B10: in de BugOS-sessie draait alleen stap 8, en alleen bij 'standaard'")
    _std = PANEEL_TEKST[PANEEL_TEKST.find("standaard:*)"):]
    klopt("MARKER7" in _std and _std.find("sneltoetsen_windows") > _std.rfind('touch "$MARKER7"')
          and _std.find("sneltoetsen_windows") < _std.find('plasma_script "$JS slot($(slot_na));"'),
          "B10: in de klassieke sessie draait stap 8 na stap 7 en vóór het slot")
else:
    klopt(False, "B3: geen regels voor stap 8 gevonden in bugos-panel (of geen bash)")


# --- C. bugos-knip -------------------------------------------------------------------------------------------------
KNIP_TEKST = lees(KNIP)
# In de code (niet in de uitleg, die vertelt wat het vroeger deed): geen start("spectacle", ...) en geen "--region".
klopt(not re.search(r"start\(\s*[\"']spectacle", KNIP_TEKST) and not re.search(r"[\"']--region[\"']", KNIP_TEKST),
      "C1: bugos-knip opent nooit meer KDE's eigen schermafbeelding (spectacle --region)")

os.environ.update(BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"), LANGUAGE="nl", LC_ALL="nl_NL.UTF-8")
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))
_lader = importlib.machinery.SourceFileLoader("knip", str(KNIP))
knip = importlib.util.module_from_spec(importlib.util.spec_from_loader("knip", _lader))
_lader.exec_module(knip)
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = knip.maak_app("bugos-knip", "bugos-knip", ["test"])
_vragen: list[tuple] = []
_gestopt: list[bool] = []
_antwoord = [False]


def _nep_vraag(ouder, titel, tekst, ja, nee="", enter_is_nee=False):
    _vragen.append((ouder, titel, tekst, ja, nee))
    return _antwoord[0]


_echte_vraag = knip.bugos_ui.vraag_ja
knip.bugos_ui.vraag_ja = _nep_vraag
app.quit = lambda: _gestopt.append(True)
_vraag_zelf: tuple = ()
try:
    # The two ways it can fail: there is no photo, and what there is is not a picture (empty, or half written).
    for _bron, _hoe in ((KNIP, "no picture"), (Path(tempfile.gettempdir()) / "bestaat-niet-sneltoetsen.png", "no photo")):
        os.environ["BUGOS_KNIP_BRON"] = str(_bron)
        _vragen.clear()
        _gestopt.clear()
        knip.knippen(None)
        klopt(len(_vragen) == 1 and _vragen[0][0] is None and _vragen[0][1] == "Schermafbeelding lukte niet"
              and _vragen[0][3:] == ("Opnieuw proberen", "Sluiten") and _gestopt and "soon" not in knip.ACTIEF,
              f"C2: the photo did not work ({_hoe}): our own question; 'Close' stops the program ({_vragen[:1]})")
    _vraag_zelf = _vragen[0][1:] if _vragen else ()
    _vragen.clear()
    _gestopt.clear()
    _antwoord[0] = True
    knip.knippen(None)
    _antwoord[0] = False
    klopt(len(_vragen) == 1 and not _gestopt, "C3: 'Try again': the program stays")
    QTest.qWait(700)        # (the question has to be gone from the screen first)
    klopt(len(_vragen) == 2 and _gestopt, f"C3: ... and takes a new photo ({len(_vragen)} questions, the second got 'Close')")
    # Via 'Nieuw' in de bewerker (er is al een knipsel): de bewerker komt terug, met de vraag erop; opnieuw = 'Nieuw'.
    _vragen.clear()
    _gestopt.clear()
    _antwoord[0] = True
    bw = knip.Bewerker()
    bw.pad = Path(tempfile.gettempdir()) / "vorig-knipsel.png"
    _nieuw: list[int] = []
    bw.nieuw_knipsel = lambda sec: _nieuw.append(sec)
    knip.knippen(bw)
    klopt(bw.isVisible() and _vragen and _vragen[0][0] is bw and _nieuw == [0] and not _gestopt,
          f"C4: na 'Nieuw' in de bewerker: het vorige knipsel komt terug, en opnieuw proberen gaat als 'Nieuw' ({_nieuw})")
    _antwoord[0] = False
    _nieuw.clear()
    knip.knippen(bw)
    klopt(bw.isVisible() and not _nieuw and not _gestopt,
          "C4: ... en 'Sluiten' laat de bewerker met het vorige knipsel open (het programma stopt niet)")
    bw.close()
finally:
    knip.bugos_ui.vraag_ja = _echte_vraag
# De echte vraag tekenen (BugOS-stijl) met precies de tekst die bugos-knip meegaf, en als er een fotomap is: bewaren
# om naar te kijken (licht en donker).
from bugos_shell import VraagDialoog  # noqa: E402

_d = VraagDialoog(None, *(_vraag_zelf or ("?", "?", "?", "?")))
_d.show()
app.processEvents()
klopt(len(_vraag_zelf) == 4 and _d.ja.text() == "Opnieuw proberen" and _d.nee.text() == "Sluiten"
      and _d.standaard == "Opnieuw proberen" and "Knipprogramma" in _vraag_zelf[1],
      f"C5: de vraag: rood 'Opnieuw proberen' (Enter), stil 'Sluiten', in gewone woorden ({_vraag_zelf[1:2]})")
if FOTO:
    Path(FOTO).mkdir(parents=True, exist_ok=True)
    _d.grab().save(str(Path(FOTO) / "knip-geen-foto.png"))
    knip.bugos_ui.zet_thema(True, app)
    app.processEvents()
    _d.grab().save(str(Path(FOTO) / "knip-geen-foto-donker.png"))
_d.close()


# --- D. De toetsenkaart --------------------------------------------------------------------------------------------
def desktop_toetsen(naam: str) -> set[str]:
    """Every key the file registers: the X-KDE-Shortcuts of [Desktop Entry] and of each [Desktop Action] group
    (kglobalaccel reads both, as Spectacle's own file shows)."""
    tekst = lees(APPS / naam)
    return {t for r in tekst.splitlines() if r.startswith("X-KDE-Shortcuts=") for t in toetsen_in(r.split("=", 1)[1])}


def in_regels(toets: str) -> list[str]:
    return [r["id"] for r in REGELS if toets in r["bugos"]]


def vrijgemaakt(toets: str) -> bool:
    """Haalt stap 8 deze toets bij KDE weg (en zet geen regel hem ergens anders neer)?"""
    return any(toets in r["kde"] and toets not in r["bugos"] for r in REGELS) and not in_regels(toets)


# Per Windows-toets (zoals hij in docs/PROGRAMMAS.md staat): wat hem regelt, en hoe de test dat nakijkt.
#   app:     een BugOS-app (zijn .desktop-bestand, X-KDE-Shortcuts) -> (bestand, toetsen)
#   stap8:   bugos-panel stap 8 zet hem op een actie van KWin of Plasma -> (regel-id, toetsen)
#   kde:     KDE's eigen standaard, die al net als in Windows werkt -> (onderdeel, actie, toetsen)
#   vrij:    doet niets meer (gaat naar het programma) -> toetsen; stap 8 of style.sh haalt ze bij KDE weg
KAART = [
    ("Win+R", "stap8", ("startmenu-zoeken", ["Meta+R"])),
    ("Win+S", "stap8", ("startmenu-zoeken", ["Meta+S"])),
    ("Win+E", "app", ("bugos-files.desktop", ["Meta+E"])),
    ("Win+I", "app", ("bugos-settings.desktop", ["Meta+I"])),
    ("PrtSc", "app", ("bugos-knip.desktop", ["Print"])),
    ("Win+Shift+S", "app", ("bugos-knip.desktop", ["Meta+Shift+S"])),
    ("Ctrl+Shift+Esc", "app", ("bugos-task-manager.desktop", ["Ctrl+Shift+Esc"])),
    ("Win+Esc", "app", ("bugos-task-manager.desktop", ["Meta+Esc"])),
    ("Win+PrtSc, Shift+PrtSc", "app", ("bugos-knip.desktop", ["Meta+Print", "Shift+Print"])),
    ("Win+pijl omhoog", "stap8", ("maximaliseren", ["Meta+Up"])),
    ("Win+pijl omlaag", "stap8", ("terugzetten", ["Meta+Down"])),
    ("Win+pijl links", "kde", ("kwin", "Window Quick Tile Left", ["Meta+Left"])),
    ("Win+pijl rechts", "kde", ("kwin", "Window Quick Tile Right", ["Meta+Right"])),
    ("Win+Shift+pijl links", "kde", ("kwin", "Window to Previous Screen", ["Meta+Shift+Left"])),
    ("Win+Ctrl+pijl links", "kde", ("kwin", "Switch One Desktop to the Left", ["Meta+Ctrl+Left"])),
    ("Win+D", "kde", ("kwin", "Show Desktop", ["Meta+D"])),
    ("Win+L", "kde", ("ksmserver", "Lock Session", ["Meta+L"])),
    ("Win+plus", "kde", ("kwin", "view_zoom_in", ["Meta++"])),
    ("Alt+Tab", "kde", ("kwin", "Walk Through Windows", ["Alt+Tab"])),
    ("Alt+F4", "kde", ("kwin", "Window Close", ["Alt+F4"])),
    ("Ctrl+Alt+Del", "kde", ("ksmserver", "Log Out", ["Ctrl+Alt+Del"])),
    ("Ctrl+F1 tot Ctrl+F4", "vrij", ["Ctrl+F1", "Ctrl+F2", "Ctrl+F3", "Ctrl+F4"]),
    ("Ctrl+F7, Ctrl+F9, Ctrl+F10", "vrij", ["Ctrl+F7", "Ctrl+F9", "Ctrl+F10"]),
    ("Ctrl+F12", "vrij", ["Ctrl+F12"]),
    ("Win+.", "vrij", ["Meta+."]),
    ("Alt+Spatie, Alt+F2", "vrij", ["Alt+Space", "Alt+F2"]),
    ("Win+Ctrl+PrtSc", "vrij", ["Meta+Ctrl+Print"]),
    ("Win+Shift+R, Win+Ctrl+R", "vrij", ["Meta+Shift+R", "Meta+Ctrl+R"]),
    # Not a Windows key (the Game Bar is Win+G): BugOS's own, for the performance overlay in games.
    ("Win+Alt+F", "app", ("bugos-performance-overlay.desktop", ["Meta+Alt+F"])),
    # Captures, as in the Xbox Game Bar: save the last seconds, start or stop a recording.
    ("Win+Alt+G", "app", ("bugos-captures.desktop", ["Meta+Alt+G"])),
    ("Win+Alt+R", "app", ("bugos-captures.desktop", ["Meta+Alt+R"])),
    # As in Windows 11 (Left Alt+Left Shift+PrtSc): the last contrast theme on or off.
    ("Alt+Shift+PrtSc", "app", ("bugos-contrast.desktop", ["Alt+Shift+Print"])),
]
# Wat de bouw aan KDE-sneltoetsen overlaat (A3, op allebei de plekken): daaruit volgt welke toetsen KDE-programma's nog
# hebben.
_kde_bestanden: list[str] = []
if _stuk and shutil.which("bash"):
    with tempfile.TemporaryDirectory() as t:
        _apps, _kga = maak_wortel(Path(t))
        draai_style(_apps, _kga, _stuk.group(0))
        _kde_bestanden = [toets for _, toets in kde_toetsen(_apps, _kga)]
_alle_bugos_apps = {n: desktop_toetsen(n) for n in ("bugos-files.desktop", "bugos-settings.desktop",
                                                     "bugos-knip.desktop", "bugos-task-manager.desktop",
                                                     "bugos-performance-overlay.desktop", "bugos-captures.desktop",
                                                     "bugos-contrast.desktop")}
for label, soort, wat in KAART:
    if soort == "app":
        bestand, toetsen = wat
        klopt(set(toetsen) <= _alle_bugos_apps[bestand] and not set(toetsen) & set(_kde_bestanden),
              f"D1: {label}: {bestand} heeft {toetsen}, en geen KDE-programma heeft die toets nog")
    elif soort == "stap8":
        rid, toetsen = wat
        r = next((x for x in REGELS if x["id"] == rid), None)
        klopt(r is not None and set(toetsen) <= set(r["bugos"]) and not set(toetsen) & set(r["kde"])
              and all(in_regels(t) == [rid] for t in toetsen) and not set(toetsen) & set(_kde_bestanden),
              f"D1: {label}: bugos-panel stap 8 zet {toetsen} op '{rid}' ({r['onderdeel'] if r else '?'} / "
              f"{r['actie'] if r else '?'}), en nergens anders")
    elif soort == "kde":
        onderdeel, actie, toetsen = wat
        klopt(set(toetsen) <= KDE_683.get((onderdeel, actie), set())
              and all((t in r["kde"]) == (t in r["bugos"]) for r in REGELS for t in toetsen),
              f"D1: {label}: KDE's eigen {onderdeel} / {actie} ({toetsen}), en stap 8 komt er niet aan")
    else:
        # Niemand heeft hem nog: geen KDE-sneltoetsbestand na de bouw, geen BugOS-app, en stap 8 haalt hem bij KWin of
        # Plasma weg (of KWin en Plasma hadden hem niet).
        bij_kde = [t for t in wat if t in _kde_bestanden]
        klopt(all(vrijgemaakt(t) or (t not in _kde_bestanden and not in_regels(t)) for t in wat)
              and not any(t in v for v in _alle_bugos_apps.values() for t in wat) and not bij_kde,
              f"D1: {label}: doet niets meer (geen KDE-programma, geen BugOS-app) ({wat}; nog bij KDE: {bij_kde})")
# Elke toets uit de Windows-lijst is ergens geregeld: door een BugOS-app, door stap 8, of hij doet bewust niets.
# (Ctrl+F5, F6, F8 en F11 had KDE nooit; de toets 'Tools' staat in de docs als losse regel.)
_geregeld = {t for _, s, w in KAART if s != "kde" for t in (w if s == "vrij" else w[-1])}
_niet_op_kaart = sorted(WINDOWS - _geregeld - {"Tools"} - {f"Ctrl+F{n}" for n in (5, 6, 8, 11)})
klopt(not _niet_op_kaart, f"D2: elke toets uit de Windows-lijst staat op de kaart ({_niet_op_kaart})")
DOCS_TEKST = lees(DOCS)
_sectie = re.search(r"^## Sneltoetsen zoals in Windows\n(.*?)(?=^## |\Z)", DOCS_TEKST, re.S | re.M)
_ontbreekt = [label for label, _, _ in KAART if not _sectie or label not in _sectie.group(1)]
klopt(_sectie is not None and not _ontbreekt,
      f"D3: docs/PROGRAMMAS.md heeft 'Sneltoetsen zoals in Windows' met elke toets van de kaart ({_ontbreekt})")
klopt(_sectie is not None and "paneel-sneltoetsen-klaar" in _sectie.group(1) and "kde_sneltoetsen_uit" in _sectie.group(1),
      "D3: de docs zeggen waar het geregeld is (style.sh kde_sneltoetsen_uit, bugos-panel stap 8)")


# --- F. The performance overlay shortcut (Meta+Alt+F) --------------------------------------------------------------
# bugos-performance-overlay.desktop: hidden (NoDisplay), its Exec flips the overlay, and the key is BugOS's alone: no
# other BugOS .desktop, no KDE default file (before or after the build), no KWin/Plasma default action and no step-8
# rule of bugos-panel has it. Settings > Keyboard and docs/PROGRAMMAS.md list it.
OVERLAY = "Meta+Alt+F"
_ov = lees(APPS / "bugos-performance-overlay.desktop")
klopt("Exec=bugos-game-mode overlay toggle" in _ov.splitlines() and "NoDisplay=true" in _ov.splitlines()
      and "Name=Performance overlay" in _ov.splitlines() and f"X-KDE-Shortcuts={OVERLAY}" in _ov.splitlines(),
      "F1: bugos-performance-overlay.desktop: hidden, runs 'bugos-game-mode overlay toggle', registers Meta+Alt+F")
_declared = [n.name for n in sorted(APPS.glob("*.desktop")) for r in lees(n).splitlines()
             if r.startswith("X-KDE-Shortcuts=") and OVERLAY in toetsen_in(r.split("=", 1)[1])]
klopt(_declared == ["bugos-performance-overlay.desktop"],
      f"F2: Meta+Alt+F is declared exactly once among the BugOS .desktop files ({_declared})")
_kde_defaults = set().union(*KDE_683.values()) | {t for v in (*APPS_683.values(), *KGA_683.values())
                                                  for t in toetsen_in(v.split("=", 1)[1])} | set(
    t for r in SPECTACLE_TEKST.splitlines() if r.startswith("X-KDE-Shortcuts=") for t in toetsen_in(r.split("=", 1)[1]))
klopt(OVERLAY not in _kde_defaults and OVERLAY not in _kde_bestanden,
      "F3: Meta+Alt+F is not a KDE default (KWin, Plasma, ksmserver, Konsole, KRunner, Spectacle, screen reader ...)")
klopt(not in_regels(OVERLAY) and not any(OVERLAY in r["kde"] for r in REGELS),
      "F3: bugos-panel step 8 neither sets nor frees Meta+Alt+F")
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))
import bugos_config_meer  # noqa: E402
klopt(("spel", ("Prestatie-overlay", "Performance overlay"), "Win + Alt + F") in bugos_config_meer.SNELTOETSEN,
      "F4: Settings > Keyboard lists the performance overlay shortcut (bugos_config_meer.SNELTOETSEN)")


# --- G. The Captures shortcuts (Meta+Alt+G, Meta+Alt+R) -----------------------------------------------------------
# bugos-captures.desktop: hidden, one [Desktop Action] per key, each runs bugos-captures. The keys are BugOS's alone:
# no other BugOS .desktop, no KDE default after the build (Spectacle's Meta+Alt+R is removed by style.sh), no step-8
# rule. Settings > Keyboard lists both.
_cap = lees(APPS / "bugos-captures.desktop")
_cap_groepen = dict(re.findall(r"^\[([^\]]+)\]\n(.*?)(?=^\[|\Z)", _cap, re.S | re.M))
_cap_app = _cap_groepen.get("Desktop Entry", "").splitlines()
klopt("NoDisplay=true" in _cap_app and not any(r.startswith("X-KDE-Shortcuts=") for r in _cap_app),
      "G1: bugos-captures.desktop is hidden; its keys live on the actions, not on the app itself")
for _actie, _exec, _toets in (("SaveReplay", "bugos-captures replay", "Meta+Alt+G"),
                              ("Record", "bugos-captures record", "Meta+Alt+R")):
    _g = _cap_groepen.get(f"Desktop Action {_actie}", "").splitlines()
    klopt(f"Exec={_exec}" in _g and f"X-KDE-Shortcuts={_toets}" in _g,
          f"G1: [Desktop Action {_actie}] runs '{_exec}' on {_toets}")
    _waar = [n.name for n in sorted(APPS.glob("*.desktop")) if _toets in desktop_toetsen(n.name)]
    klopt(_waar == ["bugos-captures.desktop"], f"G2: {_toets} is declared exactly once among the BugOS .desktop files ({_waar})")
    klopt(_toets not in set().union(*KDE_683.values()) and _toets not in _kde_bestanden
          and not in_regels(_toets) and not any(_toets in r["kde"] for r in REGELS),
          f"G3: {_toets} is not a KDE default after the build, and bugos-panel step 8 leaves it alone")
klopt("Meta+Alt+R" in {t for r in SPECTACLE_TEKST.splitlines() if r.startswith("X-KDE-Shortcuts=")
                       for t in toetsen_in(r.split("=", 1)[1])},
      "G3: Spectacle 6.8.3 itself has Meta+Alt+R (the build takes it away, so Captures can have it)")
klopt(("film", ("Clip bewaren", "Save a clip"), "Win + Alt + G") in bugos_config_meer.SNELTOETSEN
      and ("film", ("Opnemen starten of stoppen", "Start or stop recording"), "Win + Alt + R") in bugos_config_meer.SNELTOETSEN,
      "G4: Settings > Keyboard lists both Captures shortcuts (bugos_config_meer.SNELTOETSEN)")


# --- H. The contrast theme shortcut (Alt+Shift+Print) ---------------------------------------------------------------
# bugos-contrast.desktop: hidden, runs 'bugos-theme contrast toggle'. Windows 11 uses Left Alt+Left Shift+PrtSc;
# KGlobalAccel does not tell left and right apart. The key is BugOS's alone, and Settings > Keyboard lists it.
CONTRAST_KEY = "Alt+Shift+Print"
_ct = lees(APPS / "bugos-contrast.desktop").splitlines()
klopt("Exec=bugos-theme contrast toggle" in _ct and "NoDisplay=true" in _ct and "Name=Contrast themes" in _ct
      and f"X-KDE-Shortcuts={CONTRAST_KEY}" in _ct,
      "H1: bugos-contrast.desktop: hidden, runs 'bugos-theme contrast toggle', registers Alt+Shift+Print")
_waar = [n.name for n in sorted(APPS.glob("*.desktop")) if CONTRAST_KEY in desktop_toetsen(n.name)]
klopt(_waar == ["bugos-contrast.desktop"], f"H2: Alt+Shift+Print is declared exactly once among the BugOS .desktop files ({_waar})")
klopt(CONTRAST_KEY not in _kde_defaults and CONTRAST_KEY not in _kde_bestanden and not in_regels(CONTRAST_KEY)
      and not any(CONTRAST_KEY in r["kde"] for r in REGELS),
      "H3: Alt+Shift+Print is not a KDE default (Spectacle has Print, Shift+Print, Meta+Print ...), and step 8 leaves it")
klopt(("contrast", ("Contrastthema aan of uit", "Contrast theme on or off"), "Alt + Shift + PrtSc")
      in bugos_config_meer.SNELTOETSEN, "H4: Settings > Keyboard lists the contrast theme shortcut")
# With SysRq on (Fedora: 16) the kernel keeps Alt + PrtSc to itself until Alt is let go, and then passes it on without Shift. So the
# shortcut did nothing when Shift went up before Alt (B745). A later file of the same folder wins from systemd's 50-default.conf.
_sysctl = sorted((ROOT / "system_files/usr/lib/sysctl.d").glob("*.conf"))
_sysrq = [f.name for f in _sysctl if re.search(r"^kernel\.sysrq *= *0$", lees(f), re.M)]
klopt(len(_sysrq) == 1 and _sysrq[0] > "50-default.conf",
      f"H5: the kernel does not keep Alt + PrtSc to itself: Alt + Shift + PrtSc works whichever key goes up first (B745) ({_sysrq})")


# --- E. Het gebouwde beeld en de bouw ------------------------------------------------------------------------------
BEELD = lees(ROOT / "tools/test_image.sh")
_beeld = re.search(r"^# >>> sneltoetsen.*?^# <<< sneltoetsen$", BEELD, re.S | re.M)
klopt(_beeld is not None and all(n in _beeld.group(0) for n in (
    "org.kde.plasma.emojier.desktop org.kde.krunner.desktop org.kde.plasma-systemmonitor.desktop",
    "org.kde.spectacle.desktop org.kde.dolphin.desktop systemsettings.desktop", "Window Maximize", "Window Restore",
    "activate application launcher", "test_sneltoetsen.py")),
      "E1: tools/test_image.sh kijkt in het beeld dezelfde bestanden en acties na, en draait deze test daar ook")
_beeld_acties = re.findall(r'"([A-Z][A-Za-z ]+|[a-z][a-z ]+)"', _beeld.group(0)) if _beeld else []
klopt(all(r["actie"] in _beeld_acties or r["actie"].startswith(("Switch to Desktop", "Expose"))
          or (r["onderdeel"].endswith(".desktop") and f"Desktop Action {r['actie']}" in _beeld.group(0)
              and f"/usr/share/kglobalaccel/{r['onderdeel']}" in _beeld.group(0))
          for r in REGELS),
      "E1: elke actie die stap 8 gebruikt, kijkt test_image.sh na in KWin of Plasma (behalve de genummerde en Expose*; "
      "an action of a .desktop file by its name in the file in /usr/share/kglobalaccel)")
WORKFLOW = lees(ROOT / ".github/workflows/build.yml")
_paneel = WORKFLOW.find("run: bash tools/test_panel.sh")
_hier = WORKFLOW.find("python3 tools/test_sneltoetsen.py")
# Direct erna: tussen de regel die test_panel.sh draait en deze test staat precies één nieuwe stap (deze).
klopt(_paneel > 0 and _hier > _paneel and WORKFLOW[_paneel:_hier].count("- name:") == 1,
      "E2: build.yml draait deze test, direct na de taakbalktest (test_panel.sh)")

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.stdout.flush()
os._exit(1 if fouten else 0)
