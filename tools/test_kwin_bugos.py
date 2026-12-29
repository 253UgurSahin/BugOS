#!/usr/bin/env python3
"""Test van wat BugOS aan KWin (de vensterbeheerder) meegeeft: de vensterwisselaar (Alt+Tab), het voorbeeld bij
vastklikken en de standaardinstellingen in /etc/xdg/kwinrc.

KWin zelf draait hier niet (dit is Ubuntu met PySide6, zoals de controle op GitHub). Daarom:
  1. Vast nakijken (zonder Qt): kwinrc (de sleutels, de namen van de effecten, de groep [Plugins]), het pakket van de
     wisselaar (metadata.json, main.qml), het look-and-feel-pakket, dat de bouw niet zelf in /etc/xdg/kwinrc schrijft,
     en dat de kleuren gelijk zijn aan bugos_ui.py.
  2. De QML laden met nep-onderdelen van KWin en Kirigami (dezelfde namen als in KWin 6.8, nagekeken in Fedora 44):
     KWin.TabBoxSwitcher, KWin.WindowThumbnail, Kirigami.Icon, Kirigami.Theme en Kirigami.Units. Daarmee: laadt het
     zonder fouten, past het paneel op het scherm (ook op 150% en met grote letters, 0 tot 40 vensters), werken de
     pijltjes, Delete, klikken en het kruisje, en volgt het licht/donker.
  3. Met BUGOS_KWIN_FOTO=<map>: plaatjes (licht en donker, 3 en 12 vensters, 100% en 150%) om naar te kijken.

In de echte KWin is dit ook nagekeken (een geneste KWin 6.8.3 in de test-VM met echte vensters en Alt+Tab); wat alleen
in het gebouwde beeld kan, staat in tools/test_image.sh (blok 'KWin').

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_kwin_bugos.py
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# De software-tekenaar van QtQuick: werkt overal (ook zonder grafische kaart) en kan een plaatje van het venster maken.
os.environ.setdefault("QT_QUICK_BACKEND", "software")

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
KWINRC = SYSTEM / "etc/xdg/kwinrc"
PAKKET = SYSTEM / "usr/share/kwin/tabbox/bugos"
MAIN = PAKKET / "contents/ui/main.qml"
RAND = SYSTEM / "usr/share/kwin/outline/bugos/outline.qml"
LNF = SYSTEM / "usr/share/plasma/look-and-feel/org.bugos.desktop/contents/defaults"
FOTO = os.environ.get("BUGOS_KWIN_FOTO", "")

# De effecten van KWin 6.8.3 in Fedora 44 (/usr/share/kwin/builtin-effects/*.json en /usr/share/kwin/effects/*/), zoals
# nagekeken in de test-VM. kwinrc mag alleen deze namen gebruiken: een tikfout zet anders stilletjes niets uit.
# tools/test_image.sh kijkt in het gebouwde beeld of ze daar nog bestaan.
EFFECTEN = {
    "blendchanges", "blur", "colorblindnesscorrection", "colorpicker", "diminactive", "dwellclicker", "fallapart",
    "glide", "hidecursor", "highlightwindow", "invert", "kscreen", "magiclamp", "magnifier", "mouseclick",
    "mousemark", "outputlocator", "overview", "screenedge", "screentransform", "shakecursor", "sheet",
    "showcompositing", "showfps", "showpaint", "slide", "slideback", "slidingnotifications", "slidingpopups",
    "startupfeedback", "systembell", "thumbnailaside", "tileseditor", "touchpoints", "trackmouse", "windowview",
    "wobblywindows", "zoom",
    "cube", "dialogparent", "dimscreen", "eyeonscreen", "fade", "fadedesktop", "fadingpopups", "frozenapp",
    "fullscreen", "login", "logout", "maximize", "scale", "sessionquit", "squash", "translucency", "windowaperture",
}
# Wat uit moet (roadmap #5 en de rustige animaties) en wat aan moet.
MOET_UIT = {"overview", "windowview", "tileseditor", "windowaperture", "eyeonscreen", "fullscreen", "magiclamp",
            "wobblywindows", "glide", "fade", "fallapart", "cube", "sheet"}
# invert: KWin leaves it off, and then the shortcut that Settings > Accessibility names (Win+Ctrl+I) does not exist (B418).
MOET_AAN = {"scale", "squash", "invert"}
# Groepen waarin KWin maar één effect tegelijk aanzet (X-KWin-Exclusive-Category): er moet er hooguit één aan staan.
GROEPEN = {"openen/sluiten": {"scale", "glide", "fade"}, "minimaliseren": {"squash", "magiclamp"},
           "bureaublad tonen": {"windowaperture", "eyeonscreen"}}
# Die regelt BugOS zelf (bugos-light-mode, Instellingen, klaunchrc): niet vastzetten in /etc/xdg.
NIET_HIER = {"blur", "contrast", "slidingpopups", "zoom", "shakecursor", "startupfeedback"}

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


# ===================================================================================================== 1. vast nakijken

def lees_kconfig(pad: Path) -> tuple[dict[str, dict[str, str]], list[str]]:
    """Een KDE-instellingenbestand lezen zoals KConfig dat doet (groepen, sleutel=waarde, # is uitleg).
    Geeft ook de problemen terug: dubbele groepen of sleutels, regels zonder groep, onleesbare regels."""
    groepen: dict[str, dict[str, str]] = {}
    problemen: list[str] = []
    groep = None
    for nr, regel in enumerate(pad.read_text(encoding="utf-8").splitlines(), 1):
        r = regel.strip()
        if not r or r.startswith("#"):
            continue
        if r.startswith("["):
            m = re.fullmatch(r"\[(.+)\]", r)
            if not m:
                problemen.append(f"regel {nr}: kopje onleesbaar")
                continue
            groep = m.group(1)
            if groep in groepen:
                problemen.append(f"regel {nr}: groep [{groep}] staat er twee keer")
            groepen.setdefault(groep, {})
        elif "=" in r:
            if groep is None:
                problemen.append(f"regel {nr}: sleutel zonder groep")
                continue
            k, v = (d.strip() for d in r.split("=", 1))
            if k in groepen[groep]:
                problemen.append(f"regel {nr}: [{groep}] {k} staat er twee keer")
            groepen[groep][k] = v
        else:
            problemen.append(f"regel {nr}: geen sleutel=waarde")
    return groepen, problemen


def test_kwinrc() -> dict[str, dict[str, str]]:
    klopt(KWINRC.is_file(), "kwinrc: system_files/etc/xdg/kwinrc bestaat")
    tekst = KWINRC.read_text(encoding="utf-8")
    klopt("\r" not in tekst and "\t" not in tekst, "kwinrc: gewone regeleinden, geen tabs")
    g, problemen = lees_kconfig(KWINRC)
    klopt(not problemen, f"kwinrc: KConfig kan alles lezen, niets dubbel {problemen[:3]}")

    tab = g.get("TabBox", {})
    klopt(tab.get("LayoutName") == "bugos", f"kwinrc: [TabBox] LayoutName=bugos ({tab.get('LayoutName')})")
    klopt(tab.get("HighlightWindows") == "false", "kwinrc: [TabBox] HighlightWindows=false (geen flitsende vensters)")
    klopt(g.get("Windows", {}).get("SeparateScreenFocus") == "false",
          "B686: kwinrc: after you close the last window on one of two screens, the window that you used before it has the keyboard")
    qml = g.get("Outline", {}).get("QmlPath", "")
    klopt(qml == "kwin/outline/bugos/outline.qml" and (SYSTEM / "usr/share" / qml).is_file(),
          f"kwinrc: [Outline] QmlPath wijst naar een bestand in /usr/share ({qml})")

    plug = g.get("Plugins", {})
    klopt(bool(plug), "kwinrc: er is een groep [Plugins] (de effecten)")
    namen = {k[:-len("Enabled")] for k in plug if k.endswith("Enabled")}
    klopt(all(k.endswith("Enabled") for k in plug), "kwinrc: elke sleutel in [Plugins] eindigt op Enabled")
    klopt(all(v in ("true", "false") for v in plug.values()), "kwinrc: [Plugins] alleen true of false")
    # BugOS's own QML effects: the overview and Snap Assist. KWin only looks in kwin/effects for them. They were in
    # kwin-wayland/effects, and Win+W, Win+Tab and Snap Assist did nothing on any computer (B748).
    eigen = {n for n in ("bugos_overview", "bugos_snapassist")
             if (SYSTEM / "usr/share/kwin/effects" / n / "metadata.json").is_file()}
    klopt(len(eigen) == 2 and not (SYSTEM / "usr/share/kwin-wayland").exists(),
          f"the overview and Snap Assist are in the folder where KWin looks for effects ({sorted(eigen)}) (B748)")
    scripts = {n for n in ("bugos_snaplayouts",) if (SYSTEM / "usr/share/kwin/scripts" / n / "metadata.json").is_file()}
    klopt(plug.get("bugos_snaplayoutsEnabled") == "true" and len(scripts) == 1,
          "kwinrc: BugOS Snap Layouts, a KWin script, is on by default (Settings > Multitasking > Snap layouts)")
    namen -= scripts
    klopt(namen <= EFFECTEN | eigen, f"kwinrc: alleen effecten die KWin 6.8 heeft, of BugOS's own effects (onbekend: {sorted(namen - EFFECTEN - eigen)})")
    klopt(plug.get("bugos_snapassistEnabled") == "true" and "bugos_snapassist" in eigen,
          "kwinrc: BugOS Snap Assist is on by default (Settings > Multitasking > Show snap suggestions)")
    # KWin loads no effect in QML or JavaScript when it draws without a graphics card, unless it is asked to (B749).
    drop_in = SYSTEM / "usr/lib/systemd/user/plasma-kwin_wayland.service.d/50-bugos-effects.conf"
    klopt(drop_in.is_file() and "[Service]\nEnvironment=KWIN_EFFECTS_FORCE_ANIMATIONS=1\n" in drop_in.read_text(),
          "the overview and Snap Assist also work without a graphics card, in a virtual machine (B749)")
    uit = {n for n in namen if plug[n + "Enabled"] == "false"}
    aan = {n for n in namen if plug[n + "Enabled"] == "true"}
    klopt(MOET_UIT <= uit, f"kwinrc: uit: Overzicht, Vensters presenteren, tegel-editor, vliegende vensters, "
                           f"rekken, wiebelen ... (mist: {sorted(MOET_UIT - uit)})")
    klopt(MOET_AAN <= aan, f"kwinrc: aan: rustig openen/sluiten (scale) en minimaliseren naar de taakbalk (squash)")
    for naam, leden in GROEPEN.items():
        klopt(len(leden & aan) <= 1, f"kwinrc: {naam}: hooguit één effect aan ({sorted(leden & aan)})")
    klopt(not (namen & NIET_HIER), f"kwinrc: niets wat BugOS zelf regelt ({sorted(namen & NIET_HIER)})")
    # Per ongeluk in een andere groep (een vergeten [Plugins]-kopje): geen ...Enabled buiten [Plugins].
    elders = [f"[{n}] {k}" for n, s in g.items() if n != "Plugins" for k in s if k.endswith("Enabled")]
    klopt(not elders, f"kwinrc: geen ...Enabled buiten [Plugins] {elders[:3]}")

    schaal = g.get("Effect-scale", {})
    try:
        ok = 0 < int(schaal["Duration"]) <= 250 and all(0.85 <= float(schaal[k]) < 1 for k in ("InScale", "OutScale"))
    except (KeyError, ValueError):
        ok = False
    klopt(ok, f"kwinrc: [Effect-scale] kort en zacht (Duration {schaal.get('Duration')}, InScale {schaal.get('InScale')})")
    klopt(g.get("Effect-slide", {}).get("SlideBackground") == "false",
          "kwinrc: the wallpaper stays where it is when you go to another virtual desktop (B746)")
    klopt(g.get("Effect-overview", {}).get("BorderActivate") == "9", "kwinrc: geen hete hoek linksboven (BorderActivate=9)")
    deco = g.get("org.kde.kdecoration2", {})
    klopt(deco == {"library": "org.bugos.decoration", "ButtonsOnLeft": "M", "ButtonsOnRight": "IAX",
                   "CloseOnDoubleClickOnMenu": "false", "BorderSize": "None", "BorderSizeAuto": "false"}
          and (ROOT / "decoration/CMakeLists.txt").is_file(),
          f"kwinrc: BugOS's own title bar (org.bugos.decoration, no theme key: it follows the colour scheme), the app "
          f"icon on the left (M), buttons on the right IAX, a click on the icon opens the window menu, no border {deco}")
    # The apps that draw their own title bar: KWin's decoration gives them none (decoration/src/ownbar.cpp). Every
    # app id on the list must be a BugOS app with a .desktop file, or a typo would silently keep a double bar.
    eigen = SYSTEM / "usr/share/bugos/own-title-bar"
    ids = []
    if eigen.is_file():
        for regel in eigen.read_text(encoding="utf-8").splitlines():
            regel = regel.split("#", 1)[0].strip()
            if regel:
                ids.append(regel.removesuffix(".desktop"))
    onbekend = [i for i in ids if " " in i or not (SYSTEM / "usr/share/applications" / f"{i}.desktop").is_file()]
    klopt(eigen.is_file() and not onbekend,
          f"own-title-bar: the list exists and every app id on it has a .desktop file ({len(ids)} apps, unknown {onbekend})")
    test_own_title_bar_contract([i for i in ids if i not in onbekend])
    # Plasma writes the look-and-feel defaults into ~/.config/kdedefaults at every login, and that folder comes BEFORE
    # /etc/xdg. So the look-and-feel package must say the same, or Breeze wins (2026-12: the installed 2026.12.08
    # still had KDE's title bar).
    lnf, _problemen = lees_kconfig(LNF)
    klopt(lnf.get("kwinrc][org.kde.kdecoration2") == deco,
          f"look-and-feel: [kwinrc][org.kde.kdecoration2] is the same as kwinrc ({lnf.get('kwinrc][org.kde.kdecoration2')})")
    return g


PYTHON = SYSTEM / "usr/lib/bugos/python"


def app_modules(app_id: str) -> list[Path]:
    """The Python files of a BugOS app: its program in /usr/bin (the first word of Exec= in its .desktop file) and
    every BugOS module it imports, directly or through another BugOS module."""
    desktop = SYSTEM / "usr/share/applications" / f"{app_id}.desktop"
    m = re.search(r"^Exec=(\S+)", desktop.read_text(encoding="utf-8"), re.M) if desktop.is_file() else None
    program = SYSTEM / "usr/bin" / Path(m[1]).name if m else None
    if not program or not program.is_file():
        return []
    seen: dict[Path, None] = {}
    todo = [program]
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        seen[f] = None
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names = [node.module]
            for name in names:
                module = PYTHON / f"{name.split('.')[0]}.py"
                if module.is_file():
                    todo.append(module)
    return list(seen)


def windows_without_own_bar(files: list[Path]) -> list[str]:
    """The dialog classes (QDialog subclasses) in these files that would lose their title bar if their app were on
    /usr/share/bugos/own-title-bar: not modal (no setModal(True) or setWindowModality) and no TitleBar of their own.

    KWin's decoration hides the bar per app id, for every window of the app that is not modal: KDecoration tells it
    nothing about window types or parents, so it cannot tell a second window (Properties, opened with show()) from
    the main one. So each such window must say so itself."""
    classes: dict[str, tuple[list[str], str, str]] = {}
    for f in files:
        text = f.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.ClassDef):
                bases = [b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else "" for b in node.bases]
                classes[node.name] = (bases, ast.get_source_segment(text, node) or "", f.name)

    def is_dialog(name: str, depth: int = 0) -> bool:
        if name == "QDialog":
            return True
        return depth < 10 and name in classes and any(is_dialog(b, depth + 1) for b in classes[name][0])

    own = re.compile(r"setModal\(\s*True\s*\)|setWindowModality\(|\bTitleBar\(")

    def says_so(name: str, depth: int = 0) -> bool:
        """The class, or a class it inherits from (its __init__ runs through super()), makes itself modal or draws
        a TitleBar: ClashDialog(VraagDialoog) is modal because VraagDialoog is."""
        if name not in classes or depth > 10:
            return False
        bases, source, _module = classes[name]
        return bool(own.search(source)) or any(says_so(b, depth + 1) for b in bases)

    return sorted(f"{module}:{name}" for name, (bases, source, module) in classes.items()
                  if any(is_dialog(b) for b in bases) and not says_so(name))


def test_own_title_bar_contract(ids: list[str]) -> None:
    """The contract of /usr/share/bugos/own-title-bar: a listed app gives every window that is not modal its own
    title bar (TitleBar), or makes the window modal (then KWin draws the bar)."""
    for app_id in ids:
        files = app_modules(app_id)
        loose = windows_without_own_bar(files)
        klopt(bool(files) and not loose,
              f"own-title-bar: {app_id}: every dialog window is modal or draws its own TitleBar, or it would have no "
              f"title bar and no close button ({len(files)} files; without: {loose[:4]})")
    # The check itself finds such a window, also through a base class, and accepts every way to say it.
    with tempfile.TemporaryDirectory() as tmp:
        sample = Path(tmp) / "sample.py"
        sample.write_text(
            "class Loose(QDialog):\n    def __init__(self):\n        super().__init__()\n\n"
            "class LooseToo(Loose):\n    pass\n\n"
            "class Modal(QDialog):\n    def __init__(self):\n        super().__init__()\n        self.setModal(True)\n\n"
            "class ModalToo(Modal):\n    pass\n\n"
            "class Own(QDialog):\n    def __init__(self):\n        super().__init__()\n        TitleBar(self)\n\n"
            "class WindowModal(QtWidgets.QDialog):\n    def __init__(self):\n        super().__init__()\n"
            "        self.setWindowModality(Qt.WindowModality.WindowModal)\n", encoding="utf-8")
        loose = windows_without_own_bar([sample])
    klopt(loose == ["sample.py:Loose", "sample.py:LooseToo"],
          f"own-title-bar: the contract check finds a non-modal dialog without its own bar, also a subclass of one, "
          f"and accepts setModal, setWindowModality, a TitleBar and a modal base class ({loose})")


def test_bouw_schrijft_niet_in_kwinrc() -> None:
    """build.sh kopieert kwinrc letterlijk; kwriteconfig6 erop zou de uitleg weghalen (en test_image.sh 1b breken)."""
    slecht = []
    for f in (ROOT / "build_files").rglob("*"):
        if f.is_file() and f.suffix in ("", ".sh"):
            for nr, regel in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                code = regel.split("#", 1)[0]
                if "/etc/xdg/kwinrc" in code:
                    slecht.append(f"{f.name}:{nr}")
    klopt(not slecht, f"bouw: niemand schrijft zelf in /etc/xdg/kwinrc (de uitleg blijft heel) {slecht[:3]}")


def test_pakket(kwinrc: dict[str, dict[str, str]]) -> None:
    meta_pad = PAKKET / "metadata.json"
    try:
        meta = json.loads(meta_pad.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        klopt(False, f"wisselaar: metadata.json leesbaar ({e})")
        return
    kp = meta.get("KPlugin", {})
    naam = kwinrc.get("TabBox", {}).get("LayoutName")
    klopt(meta.get("KPackageStructure") == "KWin/WindowSwitcher",
          "wisselaar: metadata.json is een pakket van de soort KWin/WindowSwitcher")
    klopt(kp.get("Id") == naam == PAKKET.name, f"wisselaar: Id ({kp.get('Id')}) = LayoutName = mapnaam")
    klopt(bool(kp.get("Name")) and bool(kp.get("Description")) and bool(kp.get("Description[en]")),
          "wisselaar: naam en uitleg (Nederlands en Engels)")
    klopt(MAIN.is_file(), "wisselaar: contents/ui/main.qml (waar KWin het zoekt: mainscript ui/main.qml)")
    # Het look-and-feel-pakket zegt hetzelfde (wie het thema opnieuw toepast in KDE, houdt de BugOS-wisselaar).
    lnf, problemen = lees_kconfig(LNF)
    klopt(lnf.get("kwinrc][WindowSwitcher", {}).get("LayoutName") == naam and not problemen,
          f"look-and-feel: [kwinrc][WindowSwitcher] LayoutName={naam}")
    # Alleen onderdelen die KWin zelf ook heeft; een ander BugOS-bestand of een extra module maakt de wisselaar kapot
    # als die ooit ontbreekt ('Window Switcher Broken').
    toegestaan = {"QtQuick", "QtQuick.Window", "org.kde.kirigami", "org.kde.kwin"}
    for f in sorted(PAKKET.rglob("*.qml")) + [RAND]:
        tekst = f.read_text(encoding="utf-8")
        imports = set(re.findall(r"^import\s+(\S+)", tekst, re.M))
        klopt(imports <= toegestaan and "\t" not in tekst,
              f"{f.name}: alleen QtQuick, Kirigami en KWin; geen tabs (anders: {sorted(imports - toegestaan)})")
        klopt('"' + "../" not in tekst and "file:" not in tekst, f"{f.name}: verwijst niet naar bestanden buiten het pakket")


def test_kleuren() -> None:
    """De kleuren in de QML moeten gelijk zijn aan KLEUREN in bugos_ui.py (de ene bron van de ontwerptaal)."""
    sys.path.insert(0, str(ROOT / "tools" / "design"))
    from tokens import KLEUREN, MATEN, ZWART  # noqa: PLC0415

    def snake(naam: str) -> str:
        return re.sub(r"([A-Z])", lambda m: "_" + m.group(1).lower(), naam)

    for f, vertaal in ((PAKKET / "contents/ui/Ontwerp.qml", {}), (RAND, {"zacht": "accent_zacht"})):
        mis = []
        paren = re.findall(r'property color (\w+): donker \? "(#[0-9A-Fa-f]{6})" : "(#[0-9A-Fa-f]{6})"',
                           f.read_text(encoding="utf-8"))
        for naam, donker, licht in paren:
            sleutel = vertaal.get(naam, snake(naam))
            if KLEUREN["licht"].get(sleutel, "").upper() != licht.upper() or \
                    KLEUREN["donker"].get(sleutel, "").upper() != donker.upper():
                mis.append(naam)
        # With a true-black (OLED) variant: donker ? (zwart ? "<ZWART>" : "<dark>") : "<light>".
        drietal = re.findall(r'property color (\w+): donker \? \(zwart \? "(#[0-9A-Fa-f]{6})" : "(#[0-9A-Fa-f]{6})"\) '
                             r': "(#[0-9A-Fa-f]{6})"', f.read_text(encoding="utf-8"))
        for naam, zwart, donker, licht in drietal:
            sleutel = vertaal.get(naam, snake(naam))
            if KLEUREN["licht"].get(sleutel, "").upper() != licht.upper() or \
                    KLEUREN["donker"].get(sleutel, "").upper() != donker.upper() or \
                    ZWART.get(sleutel, "").upper() != zwart.upper():
                mis.append(naam)
        klopt(len(paren) >= 2 and not mis, f"{f.name}: {len(paren) + len(drietal)} colours equal to bugos_ui.py "
              f"({len(drietal)} with true black) (otherwise: {mis})")
    tekst = (PAKKET / "contents/ui/Ontwerp.qml").read_text(encoding="utf-8")
    maten = {k: int(v) for k, v in re.findall(r"property int (r\w+): (\d+)", tekst)}
    klopt(maten == {"rKnop": MATEN["knop"], "rKaart": MATEN["kaart"], "rGroot": MATEN["groot"]},
          f"Ontwerp.qml: hoeken gelijk aan MATEN in bugos_ui.py ({maten})")



def test_title_font() -> None:
    """The window title font (kdeglobals [WM] activeFont, written by build_files/style.sh) is the title of the design:
    TITLE_BAR title_px (12.5 px) at TITLE_BAR title_weight (500). KDE stores points, so 12.5 px is 9.375 pt."""
    sys.path.insert(0, str(ROOT / "tools" / "design"))
    from tokens import TITLE_BAR  # noqa: PLC0415
    style = (ROOT / "build_files" / "style.sh").read_text(encoding="utf-8")
    m = re.search(r'--group WM --key activeFont "([^"]+)"', style)
    delen = m.group(1).split(",") if m else []
    punten = float(delen[1]) if len(delen) > 4 else 0.0
    klopt(len(delen) >= 16 and delen[0] == "Inter" and abs(punten * 96 / 72 - TITLE_BAR["title_px"]) < 1e-6
          and int(delen[4]) == TITLE_BAR["title_weight"],
          f"style.sh: [WM] activeFont is Inter {TITLE_BAR['title_px']} px ({punten} pt), weight "
          f"{TITLE_BAR['title_weight']} ({m.group(1) if m else 'missing'})")
    sys.path.insert(0, str(SYSTEM / "usr/lib/bugos/python"))
    import bugos_config  # noqa: PLC0415, F401  (loads bugos_config_zien in the right order)
    import bugos_config_zien  # noqa: PLC0415
    klopt(abs(bugos_config_zien.TITLE_POINTS - punten) < 1e-9
          and bugos_config_zien.letter("Inter", bugos_config_zien.TITLE_POINTS * 12 / 10, 500).startswith("Inter,11.25,"),
          "Large letters: the window title grows from 9.375 pt to 11.25 pt (12.5 px to 15 px), like the other letters")


# ======================================================================================== 2. laden met nep-onderdelen

def maak_nep_modules(map_: Path) -> None:
    """De nep-onderdelen van KWin en Kirigami die als QML-bestand kunnen (de rest staat in registreer())."""
    (map_ / "TabBoxSwitcher.qml").write_text("""import QtQuick
// Nep: KWin::TabBox::SwitcherItem (KWin 6.8). Kinderen (Instantiator, Window) komen in 'data'.
QtObject {
    default property list<QtObject> data
    property var model: null
    property var screenGeometry: Qt.rect(0, 0, 1920, 1080)
    property bool visible: false
    property int currentIndex: -1
    property bool noModifierGrab: false
    property bool allDesktops: false
    // Alleen voor de test: het venster dat de Instantiator in main.qml maakte.
    readonly property var testVenster: {
        for (let i = 0; i < data.length; i++)
            if (data[i] && data[i].object !== undefined && data[i].object)
                return data[i].object
        return null
    }
}
""", encoding="utf-8")
    # Een nep-venstervoorbeeld: een wit venster met een titelbalk en wat vlakken, in een kleur per venster.
    (map_ / "WindowThumbnail.qml").write_text("""import QtQuick
Item {
    id: t
    property var wId
    readonly property int nr: { let h = 7; const s = String(wId); for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) % 9973; return h }
    readonly property color kleur: ["#DE2F3E", "#2F7BF5", "#1FA35B", "#8B5CF6", "#F2711C", "#0EA5A4"][nr % 6]
    Rectangle {
        anchors.centerIn: parent
        width: Math.min(parent.width, parent.height * 1.6)
        height: width / 1.6
        color: "#FFFFFF"
        border.color: "#8F8888"
        Rectangle { x: 1; y: 1; width: parent.width - 2; height: parent.height * 0.1; color: "#DFDADA" }
        Rectangle { x: parent.width * 0.05; y: parent.height * 0.18; width: parent.width * 0.22; height: parent.height * 0.72; radius: 3; color: "#F2F0F0" }
        Rectangle { x: parent.width * 0.32; y: parent.height * 0.18; width: parent.width * 0.62; height: parent.height * 0.3; radius: 4; color: t.kleur }
        Repeater {
            model: 4
            Rectangle { required property int index; x: parent.width * 0.32; y: parent.height * (0.56 + index * 0.09); width: parent.width * (0.6 - index * 0.1); height: Math.max(2, parent.height * 0.04); radius: height / 2; color: "#CFC9C9" }
        }
    }
}
""", encoding="utf-8")
    # Kirigami.Icon: hier een pad naar een SVG (in KWin een QIcon).
    (map_ / "Icon.qml").write_text("""import QtQuick
Item {
    property var source
    property string fallback
    Image {
        anchors.fill: parent
        fillMode: Image.PreserveAspectFit
        sourceSize.width: width * 2
        sourceSize.height: height * 2
        source: (typeof parent.source === "string" && parent.source.indexOf("/") === 0) ? "file://" + parent.source : ""
    }
}
""", encoding="utf-8")


def registreer(map_: Path) -> None:
    from PySide6.QtCore import Property, QObject, Signal  # noqa: PLC0415
    from PySide6.QtGui import QColor  # noqa: PLC0415
    from PySide6.QtCore import QUrl  # noqa: PLC0415
    from PySide6.QtQml import QmlAttached, QmlNamedElement, QmlSingleton, QmlUncreatable, qmlRegisterType  # noqa: PLC0415

    global QML_IMPORT_NAME, QML_IMPORT_MAJOR_VERSION
    QML_IMPORT_NAME = "org.kde.kirigami"
    QML_IMPORT_MAJOR_VERSION = 2

    class ThemaKoppeling(QObject):
        """Nep: Kirigami.Theme (attached). Alleen wat de QML leest: de kleuren van een gewoon venster."""
        veranderd = Signal()

        def _achter(self):
            # True black (BugOSBlack): the window colour is pure black.
            return QColor(("#000000" if NEP.get("zwart") else "#0B0B0D") if NEP["donker"] else "#F2F0F0")

        def _tekst(self):
            return QColor("#EDEEF1" if NEP["donker"] else "#16171C")

        backgroundColor = Property(QColor, _achter, notify=veranderd)
        textColor = Property(QColor, _tekst, notify=veranderd)

    # QmlNamedElement: een klasse binnen een functie heeft anders de naam 'registreer.<locals>.Theme'.
    @QmlNamedElement("Theme")
    @QmlUncreatable("Theme is alleen een attached property")
    @QmlAttached(ThemaKoppeling)
    class Theme(QObject):  # noqa: F841
        @staticmethod
        def qmlAttachedProperties(self, o):  # noqa: N805
            return ThemaKoppeling(o)

    @QmlNamedElement("Units")
    @QmlSingleton
    class Units(QObject):  # noqa: F841
        # In de echte Kirigami: 200 ms maal de animatiesnelheid van KDE. Hier 0: dan staat alles meteen op zijn plek.
        longDuration = Property(int, lambda self: 0, constant=True)
        shortDuration = Property(int, lambda self: 0, constant=True)

    NEP["klassen"] = (ThemaKoppeling, Theme, Units)   # vasthouden (anders ruimt Python ze op)
    qmlRegisterType(QUrl.fromLocalFile(str(map_ / "Icon.qml")), "org.kde.kirigami", 2, 0, "Icon")
    qmlRegisterType(QUrl.fromLocalFile(str(map_ / "TabBoxSwitcher.qml")), "org.kde.kwin", 3, 0, "TabBoxSwitcher")
    qmlRegisterType(QUrl.fromLocalFile(str(map_ / "WindowThumbnail.qml")), "org.kde.kwin", 3, 0, "WindowThumbnail")


NEP = {"donker": False}
ICONEN = SYSTEM / "usr/share/icons/BugOS/apps/scalable"
VOORBEELD = [("Documenten", "bugos-files"), ("Instellingen", "bugos-settings"),
             ("Winkel", "bugos-store"), ("Brief aan de gemeente over de nieuwe stoep.odt - Tekstverwerker", "kwrite"),
             ("test@bugos: ~ - Terminal", "org.kde.konsole"), ("Taakbeheer", "bugos-task-manager"),
             ("Knipprogramma", "bugos-knip"), ("Welkom bij BugOS", "bugos-welcome"),
             ("Downloads", "bugos-files"), ("Microsoft 365", "bugos-m365"),
             ("Programma's van Windows", "bugos-exe"), ("Back-up", "bugos-backup")]


def vensters(n: int) -> list[dict]:
    uit = []
    for i in range(n):
        titel, icoon = VOORBEELD[i % len(VOORBEELD)]
        uit.append({"caption": titel if i < len(VOORBEELD) else f"{titel} ({i // len(VOORBEELD) + 1})",
                    "icon": str(ICONEN / f"{icoon}.svg"), "windowId": f"venster-{i}", "minimized": i == 4,
                    "closeable": i != 2, "desktopName": "Bureaublad 1"})
    return uit


def maak_model(rijen: list[dict]):
    from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, Slot  # noqa: PLC0415

    class NepVensters(QAbstractListModel):
        """Nep: KWin::TabBox::ClientModel (rollen caption, icon, windowId, minimized, closeable, desktopName)."""
        NAMEN = ["caption", "icon", "windowId", "minimized", "closeable", "desktopName"]

        def __init__(self, r):
            super().__init__()
            self.rijen = list(r)
            self.geactiveerd: list[int] = []
            self.gesloten: list[str] = []

        def rowCount(self, _o=QModelIndex()):  # noqa: N802
            return len(self.rijen)

        def data(self, index, rol):
            i = rol - Qt.ItemDataRole.UserRole - 1
            if 0 <= index.row() < len(self.rijen) and 0 <= i < len(self.NAMEN):
                return self.rijen[index.row()][self.NAMEN[i]]
            return None

        def roleNames(self):  # noqa: N802
            return {Qt.ItemDataRole.UserRole + 1 + i: n.encode() for i, n in enumerate(self.NAMEN)}

        @Slot(int)
        def activate(self, rij):
            self.geactiveerd.append(rij)

        @Slot(int)
        def close(self, rij):
            # Zoals KWin: het venster gaat dicht en verdwijnt uit de lijst (alleen als het dicht mag).
            if 0 <= rij < len(self.rijen) and self.rijen[rij]["closeable"]:
                self.gesloten.append(self.rijen[rij]["caption"])
                self.beginRemoveRows(QModelIndex(), rij, rij)
                del self.rijen[rij]
                self.endRemoveRows()

        @Slot(result=str)
        def longestCaption(self):  # noqa: N802
            return max((r["caption"] for r in self.rijen), key=len, default="")

    return NepVensters(rijen)


class Proef:
    """Eén QML-engine voor alle proeven; elke proef maakt een nieuwe wisselaar."""

    def __init__(self, app):
        from PySide6.QtQml import QQmlEngine  # noqa: PLC0415
        # QtQuick laden: pas dan kent PySide de soort QQuickWindow (contentItem, grabWindow) van het venster.
        import PySide6.QtQuick  # noqa: F401,PLC0415
        self.app = app
        self.engine = QQmlEngine()
        self.waarschuwingen: list[str] = []
        self.engine.warnings.connect(lambda ws: self.waarschuwingen.extend(w.toString() for w in ws))

    def wacht(self, ms: int = 60) -> None:
        from PySide6.QtCore import QCoreApplication, QEvent  # noqa: PLC0415
        eind = time.monotonic() + ms / 1000
        while time.monotonic() < eind:
            self.app.processEvents()
            # deleteLater (de Instantiator ruimt zo het venster op) gebeurt in KWin in de gewone lus; processEvents
            # doet dat niet vanzelf.
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            time.sleep(0.005)

    def open(self, rijen: list[dict], scherm=(0, 0, 1920, 1080), gekozen: int = 1):
        from PySide6.QtCore import QRect, QUrl  # noqa: PLC0415
        from PySide6.QtQml import QQmlComponent  # noqa: PLC0415
        comp = QQmlComponent(self.engine, QUrl.fromLocalFile(str(MAIN)))
        if comp.isError():
            return None, None, None, [e.toString() for e in comp.errors()]
        obj = comp.create()
        model = maak_model(rijen)
        obj.setProperty("model", model)
        obj.setProperty("screenGeometry", QRect(*scherm))
        obj.setProperty("currentIndex", min(gekozen, len(rijen) - 1))
        obj.setProperty("visible", True)
        self.wacht(150)
        # Het venster dat de Instantiator in main.qml maakte (de nep-TabBoxSwitcher geeft het door).
        venster = obj.property("testVenster")
        if venster is not None and not venster.isVisible():
            venster = None
        self._houd = (comp, obj, model)
        return obj, venster, model, []

    def sluit(self, obj) -> None:
        if obj is not None:
            obj.setProperty("visible", False)
            self.wacht(30)
            obj.deleteLater()
            self.wacht(30)


def item(wortel, naam: str):
    """Een item op objectName zoeken langs de zichtbare boom (ook in een GridView, waar findChild niet werkt)."""
    if wortel.objectName() == naam:
        return wortel
    for k in wortel.childItems():
        gevonden = item(k, naam)
        if gevonden is not None:
            return gevonden
    return None


def midden(it):
    from PySide6.QtCore import QPointF  # noqa: PLC0415
    return it.mapToScene(QPointF(it.width() / 2, it.height() / 2)).toPoint()


def test_wisselaar(p: Proef) -> None:
    from PySide6.QtCore import Qt  # noqa: PLC0415
    from PySide6.QtTest import QTest  # noqa: PLC0415

    obj, venster, model, fout = p.open(vensters(3))
    klopt(not fout and venster is not None, f"wisselaar: main.qml laadt en opent een venster bij Alt+Tab {fout[:2]}")
    if venster is None:
        return
    wortel = venster.contentItem()
    klopt(all(item(wortel, f"kaart{i}") is not None for i in range(3)), "wisselaar: een kaart per venster (3)")
    ring = [item(item(wortel, f"kaart{i}"), "ring").isVisible() for i in range(3)]
    klopt(ring == [False, True, False], f"wisselaar: de rode ring staat om het gekozen venster (KWin: het vorige) {ring}")
    g = venster.geometry()
    klopt(abs(g.center().x() - 960) <= 1 and abs(g.center().y() - 540) <= 1, f"wisselaar: midden op het scherm ({g})")
    klopt(venster.color().alpha() == 0, "wisselaar: het venster zelf is doorzichtig (de hoeken en schaduw tekent de QML)")

    # Pijltjes: rechts, rechts (rond), links; omhoog/omlaag in één rij doet niets.
    gezien = []
    for toets in (Qt.Key.Key_Right, Qt.Key.Key_Right, Qt.Key.Key_Left, Qt.Key.Key_Down):
        QTest.keyClick(venster, toets)
        p.wacht(30)
        gezien.append(obj.property("currentIndex"))
    klopt(gezien == [2, 0, 2, 2], f"wisselaar: pijltjes lopen door de kaarten, aan het eind weer rond {gezien}")

    # Muis: over een kaart toont het kruisje alleen daar; klikken kiest en activeert dat venster.
    k0 = item(wortel, "kaart0")
    QTest.mouseMove(venster, midden(k0))
    p.wacht(60)
    zicht = [item(item(wortel, f"kaart{i}"), "sluitKnop").isVisible() for i in range(3)]
    klopt(zicht == [True, False, False], f"wisselaar: kruisje alleen op de kaart onder de muis {zicht}")
    QTest.mouseClick(venster, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, midden(k0))
    p.wacht(60)
    klopt(model.geactiveerd == [0] and obj.property("currentIndex") == 0,
          f"wisselaar: klikken op een kaart haalt dat venster naar voren ({model.geactiveerd})")

    # Kruisje: venster sluiten, de wisselaar blijft open met een kaart minder.
    knop = item(k0, "sluitKnop")
    QTest.mouseClick(venster, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, midden(knop))
    p.wacht(120)
    klopt(model.gesloten == ["Documenten"] and item(wortel, "kaart2") is None and venster.isVisible(),
          f"wisselaar: het kruisje sluit dat venster, de wisselaar blijft open ({model.gesloten})")
    # Delete sluit het gekozen venster (zoals Windows 11), maar niet een venster dat niet dicht mag.
    obj.setProperty("currentIndex", 1)   # nu 'Winkel', die mag niet dicht (closeable false)
    p.wacht(30)
    QTest.keyClick(venster, Qt.Key.Key_Delete)
    p.wacht(60)
    obj.setProperty("currentIndex", 0)
    p.wacht(30)
    QTest.keyClick(venster, Qt.Key.Key_Delete)
    p.wacht(120)
    klopt(model.gesloten == ["Documenten", "Instellingen"],
          f"wisselaar: Delete sluit het gekozen venster, niet een venster dat niet dicht mag ({model.gesloten})")
    k = item(item(wortel, "kaart0"), "sluitKnop")
    QTest.mouseMove(venster, midden(item(wortel, "kaart0")))
    p.wacht(60)
    klopt(not k.isVisible(), "wisselaar: geen kruisje bij een venster dat niet dicht mag")
    p.sluit(obj)
    p.wacht(60)
    klopt(not any(w.objectName() == "bugosWisselaar" and w.isVisible() for w in p.app.topLevelWindows()),
          "wisselaar: dicht (Alt los) ruimt het venster op")

    # Geen open vensters: dat staat er gewoon, in het Nederlands.
    obj, venster, model, _ = p.open([])
    leeg = item(venster.contentItem(), "leeg") if venster else None
    klopt(leeg is not None and leeg.isVisible() and leeg.property("text") == "Geen open vensters",
          "wisselaar: zonder vensters: 'Geen open vensters'")
    p.sluit(obj)


def test_maten(p: Proef) -> None:
    """Past het paneel altijd op het scherm? Ook op 150% (1920x1080 wordt 1280x720 punten), een klein scherm, een
    staand scherm, en met heel veel vensters (dan schuif je, en blijft de gekozen kaart in beeld)."""
    from PySide6.QtGui import QFont, QGuiApplication  # noqa: PLC0415
    schermen = {"1920x1080": (0, 0, 1920, 1080), "150% (1280x720)": (0, 0, 1280, 720), "1366x768": (0, 0, 1366, 768),
                "staand 1080x1920": (0, 0, 1080, 1920), "tweede scherm": (1920, 0, 1920, 1080)}
    for grote_letters in (False, True):
        if grote_letters:
            # 'Grote letters' in BugOS: 12 punten in plaats van 10. Alles groeit mee (schaal 1,2).
            f = QFont(QGuiApplication.font())
            f.setPointSizeF(12)
            QGuiApplication.setFont(f)
        for naam, s in schermen.items():
            for n in (1, 3, 7, 12, 40):
                obj, venster, _m, fout = p.open(vensters(n), scherm=s, gekozen=n - 1)
                if venster is None:
                    klopt(False, f"maten: {naam}, {n} vensters: geen venster {fout[:1]}")
                    continue
                paneel = item(venster.contentItem(), "paneel")
                lijst = item(venster.contentItem(), "lijst")
                g = venster.geometry()
                pw, ph = paneel.width(), paneel.height()
                past = pw <= s[2] * 0.9 + 1 and ph <= s[3] * 0.8 + 1
                binnen = g.left() >= s[0] and g.top() >= s[1] and g.right() <= s[0] + s[2] and g.bottom() <= s[1] + s[3]
                # De laatste kaart (gekozen) moet in beeld zijn, ook als er geschoven moet worden.
                k = item(venster.contentItem(), f"kaart{n - 1}")
                in_beeld = k is not None and lijst.mapFromItem(k, 0, 0).y() >= -1 and \
                    lijst.mapFromItem(k, 0, k.height()).y() <= lijst.height() + 1
                breed = k.width() if k is not None else 0
                ok = past and binnen and in_beeld and breed >= 150 * (1.2 if grote_letters else 1) - 1
                if not ok or n in (3, 12):
                    klopt(ok, f"maten{' (grote letters)' if grote_letters else ''}: {naam}, {n} vensters past "
                              f"(paneel {pw:.0f}x{ph:.0f}, kaart {breed:.0f} breed, gekozen in beeld: {in_beeld})")
                if naam == "1920x1080" and n == 12 and not grote_letters:
                    kol = round(lijst.width() / lijst.property("cellWidth"))
                    klopt(kol == 6 and not lijst.property("interactive"),
                          f"maten: 12 vensters op 1920x1080: 2 rijen van 6, zonder schuiven ({kol} kolommen)")
                if n == 40 and naam == "150% (1280x720)":
                    klopt(bool(lijst.property("interactive")), "maten: 40 vensters op 150%: je kunt schuiven")
                p.sluit(obj)
        if grote_letters:
            f = QFont(QGuiApplication.font())
            f.setPointSizeF(10)
            QGuiApplication.setFont(f)


def test_donker(p: Proef) -> None:
    # (light, dark, true black): the panel, and the card of a window that is not chosen (its own colour, not black).
    for donker, zwart, verwacht, kaart_verwacht in ((False, False, "#f2f0f0", "#ffffff"), (True, False, "#0b0b0d", "#1a1b1f"),
                                                   (True, True, "#000000", "#121316")):
        NEP["donker"], NEP["zwart"] = donker, zwart
        obj, venster, _m, _f = p.open(vensters(3))
        achter = kaart = None
        if venster is not None:
            achter = item(venster.contentItem(), "achtergrond").property("color").name()
            k = item(venster.contentItem(), "kaart0")
            vlak = item(k, "kaartVlak") if k is not None else None
            kaart = vlak.property("color").name() if vlak is not None else None
        naam = "true black" if zwart else "dark" if donker else "light"
        klopt(achter == verwacht and kaart == kaart_verwacht,
              f"switcher: {naam} follows Kirigami.Theme (panel {achter}, card {kaart})")
        p.sluit(obj)
    NEP["donker"], NEP["zwart"] = False, False


def maak_rand(p: Proef):
    """Het voorbeeld bij vastklikken laden met een nep-'outline' (KWin::Outline: active, geometry, ...)."""
    from PySide6.QtCore import Property, QObject, QRect, QUrl, Signal  # noqa: PLC0415
    from PySide6.QtQml import QQmlComponent, QQmlContext  # noqa: PLC0415

    class NepRand(QObject):
        activeChanged = Signal()
        geometryChanged = Signal()
        visualParentGeometryChanged = Signal()
        unifiedGeometryChanged = Signal()

        def __init__(self):
            super().__init__()
            self._a, self._g, self._v = False, QRect(), QRect()

        def toon(self, g: QRect, v: QRect) -> None:
            self._g, self._v = g, v
            self.geometryChanged.emit()
            self.visualParentGeometryChanged.emit()
            self.unifiedGeometryChanged.emit()
            self._a = True
            self.activeChanged.emit()

        def verberg(self) -> None:
            self._a = False
            self.activeChanged.emit()

        active = Property(bool, lambda self: self._a, notify=activeChanged)
        geometry = Property(QRect, lambda self: self._g, notify=geometryChanged)
        visualParentGeometry = Property(QRect, lambda self: self._v, notify=visualParentGeometryChanged)
        unifiedGeometry = Property(QRect, lambda self: self._g.united(self._v) if self._v.isValid() else self._g,
                                   notify=unifiedGeometryChanged)

    nep = NepRand()
    ctx = QQmlContext(p.engine.rootContext())
    ctx.setContextProperty("outline", nep)
    comp = QQmlComponent(p.engine, QUrl.fromLocalFile(str(RAND)))
    if comp.isError():
        return None, nep, [e.toString() for e in comp.errors()]
    venster = comp.create(ctx)
    p._rand = (ctx, comp, venster, nep)
    return venster, nep, []


def test_rand(p: Proef) -> None:
    from PySide6.QtCore import QRect  # noqa: PLC0415
    venster, nep, fout = maak_rand(p)
    klopt(venster is not None, f"vastklikken: outline.qml laadt {fout[:2]}")
    if venster is None:
        return
    klopt(not venster.isVisible(), "vastklikken: onzichtbaar zolang KWin niets laat zien")
    doel, nu = QRect(0, 0, 960, 1040), QRect(300, 200, 800, 600)
    nep.toon(doel, nu)
    p.wacht(80)
    vlak = item(venster.contentItem(), "vlak")
    klopt(venster.isVisible() and venster.geometry() == doel.united(nu), f"vastklikken: zichtbaar, over beide plekken "
                                                                       f"({venster.geometry()})")
    klopt(vlak is not None and (vlak.x(), vlak.y(), vlak.width(), vlak.height()) == (0, 0, 960, 1040),
          f"vastklikken: het vlak staat waar het venster komt "
          f"({vlak and (vlak.x(), vlak.y(), vlak.width(), vlak.height())})")
    voorbeeld = item(venster.contentItem(), "voorbeeld")
    klopt(voorbeeld.property("radius") == 16 and voorbeeld.property("color").alpha() < 255,
          "vastklikken: afgeronde hoeken (16) en doorzichtig, zodat je ziet wat eronder ligt")
    nep.verberg()
    p.wacht(40)
    klopt(not venster.isVisible(), "vastklikken: weg als KWin het weghaalt")
    # Opruimen in de goede volgorde: eerst het venster, dan pas zijn 'outline' (anders klaagt QML bij het afsluiten).
    venster.deleteLater()
    p.wacht(30)


# ================================================================================================== 3. plaatjes maken

def foto_maken(uitmap: Path, schaal: float) -> int:
    """Draait in een eigen proces (QT_SCALE_FACTOR moet vóór Qt gezet zijn): licht en donker, 3 en 12 vensters, en
    het vastklikken, op een BugOS-achtergrond. 150%: een scherm van 1920x1080 beeldpunten is dan 1280x720 punten."""
    from PySide6.QtCore import QRect  # noqa: PLC0415
    from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: PLC0415
    app = QGuiApplication(sys.argv[:1])
    tmp = Path(tempfile.mkdtemp(prefix="bugos-kwin-"))
    maak_nep_modules(tmp)
    registreer(tmp)
    p = Proef(app)
    w, h = round(1920 / schaal), round(1080 / schaal)
    pct = round(schaal * 100)
    for donker in (False, True):
        NEP["donker"] = donker
        thema = "donker" if donker else "licht"
        achter = QImage(str(SYSTEM / "usr/share/wallpapers/bugos/contents" /
                            ("images_dark" if donker else "images") / "3840x2160.jpg"))
        for n in (3, 12):
            obj, venster, _m, fout = p.open(vensters(n), scherm=(0, 0, w, h))
            if venster is None:
                print("FOUT  foto:", fout)
                return 1
            if n == 12:
                from PySide6.QtTest import QTest  # noqa: PLC0415
                k = item(venster.contentItem(), "kaart3")
                QTest.mouseMove(venster, midden(k))   # een kaart onder de muis: kruisje en lichtere kaart
                p.wacht(80)
            beeld = venster.grabWindow()
            doek = achter.scaled(1920, 1080) if not achter.isNull() else QImage(1920, 1080, QImage.Format.Format_RGB32)
            schilder = QPainter(doek)
            g = venster.geometry()
            schilder.drawImage(QRect(round(g.x() * schaal), round(g.y() * schaal), beeld.width(), beeld.height()), beeld)
            schilder.end()
            naam = uitmap / f"wisselaar-{thema}-{n}-{pct}.png"
            doek.save(str(naam))
            print("plaatje", naam)
            p.sluit(obj)
        venster, nep, fout = maak_rand(p)
        nep.toon(QRect(0, 0, w // 2, h), QRect(w // 4, h // 5, w // 2, h // 2))
        p.wacht(80)
        beeld = venster.grabWindow()
        doek = achter.scaled(1920, 1080)
        schilder = QPainter(doek)
        schilder.drawImage(0, 0, beeld)
        schilder.end()
        doek.save(str(uitmap / f"vastklikken-{thema}-{pct}.png"))
        nep.verberg()
        p.wacht(30)
    return 0


def main() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--foto":
        return foto_maken(Path(sys.argv[2]), float(sys.argv[3]))

    kwinrc = test_kwinrc()
    test_bouw_schrijft_niet_in_kwinrc()
    test_pakket(kwinrc)
    test_kleuren()
    test_title_font()

    from PySide6.QtCore import QLocale  # noqa: PLC0415
    from PySide6.QtGui import QGuiApplication  # noqa: PLC0415
    QLocale.setDefault(QLocale(QLocale.Language.Dutch, QLocale.Country.Netherlands))
    app = QGuiApplication(sys.argv[:1])
    with tempfile.TemporaryDirectory(prefix="bugos-kwin-") as tmp:
        maak_nep_modules(Path(tmp))
        registreer(Path(tmp))
        p = Proef(app)
        test_wisselaar(p)
        test_maten(p)
        test_donker(p)
        test_rand(p)
        # Waarschuwingen van QML (een onbekende eigenschap, een fout in een binding) zijn in KWin stille fouten.
        eigen = [w for w in p.waarschuwingen if "/kwin/" in w]
        klopt(not eigen, f"QML: geen waarschuwingen tijdens alle proeven {eigen[:3]}")

    if FOTO:
        Path(FOTO).mkdir(parents=True, exist_ok=True)
        for schaal in ("1", "1.5"):
            env = dict(os.environ, QT_SCALE_FACTOR=schaal, LANG="nl_NL.UTF-8")
            r = subprocess.run([sys.executable, __file__, "--foto", FOTO, schaal], env=env, check=False)
            klopt(r.returncode == 0, f"plaatjes op {float(schaal) * 100:.0f}% in {FOTO}")

    print(f"\n{fouten} fout(en)")
    return 1 if fouten else 0


if __name__ == "__main__":
    sys.exit(main())
