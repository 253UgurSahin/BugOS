#!/usr/bin/env python3
"""Test van de basis van de BugOS-apps (pakket 'layout'): de maten (compact zoals Windows 11, met de ronde hoeken),
de gedeelde bouwstenen (Groep, KeuzeKaart, Rij, ActieBalk, sectie_met_knop, vraag_ja, vraag_tekst), de tabjes van
Instellingen, en: past elk venster op een laptop van 1280 x 800, bij 75, 100, 125 en 150 %?

Er verandert niets aan je computer: alles draait in de voorbeeldstand, zonder scherm (Qt 'offscreen').
De schermtest draait per schaal in een eigen proces (QT_SCALE_FACTOR kan maar één keer per proces).

Gebruik:  python3 tools/test_native_layout.py            (alles)
          python3 tools/test_native_layout.py --pas 1.5  (alleen de schermtest bij 150 %, drukt 'PAS ...' af)
"""

from __future__ import annotations

import json
import os
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-layout-test-"))

SCALES = ("0.75", "1", "1.25", "1.5")
SCHERM = (1280, 800)


def taakbalk_hoogte() -> int:
    """De hoogte van de BugOS-taakbalk, uit de Plasma-indeling zelf (niet uit bugos_ui: anders toetst de test de code
    met haar eigen getal). Plasma: gridUnit = 18 bij de gewone letter."""
    import math
    import re
    js = (ROOT / "system_files/usr/share/plasma/look-and-feel/org.bugos.desktop/contents/layouts/"
          "org.kde.plasma.desktop-layout.js").read_text(encoding="utf-8")
    m = re.search(r"panel\.height\s*=\s*2\s*\*\s*Math\.floor\(gridUnit\s*\*\s*([\d.]+)\s*/\s*2\)", js)
    return 2 * math.floor(18 * float(m.group(1)) / 2) if m else 48


TAAKBALK_ECHT = taakbalk_hoogte()
TITELBALK_ECHT = 30   # de titelbalk die KWin (Breeze, zonder randen) boven een venster zet

# Bekende problemen in bestanden van een ander pakket (staan in het verslag, met de precieze wijziging). Ze tellen
# niet als fout, maar worden wel gemeld; zodra ze opgelost zijn, verschijnen ze vanzelf niet meer. Elk probleem
# precies: (ronde of None, app, staat, het begin van de melding, iets wat er verderop in moet staan, reden). Een
# ánder probleem op dezelfde pagina telt dus gewoon als fout. Komt een regel in geen enkele ronde meer voor, dan
# meldt de test 'OPGELOST?': dan mag hij hier weg (zo blijft de lijst niet stilletjes iets toestaan).
# (Opgelost en weggehaald: D05 Uiterlijk, D13 Welkom, R03 Back-up en Overstap, R13 Taakbeheer met grote letters.)
BEKEND: list = []   # nu leeg: alles wat hier stond is opgelost


# Welke regels van BEKEND deze keer echt voorkwamen (hun plek in de lijst). De rest is opgelost: 'OPGELOST?'.
BEKEND_GEZIEN: set[int] = set()


def bekend(regel: str, ronde: str = "") -> str:
    """De reden als deze 'PAS app staat melding'-regel (in deze ronde) een bekend probleem is, anders ''."""
    d = regel.split(" ", 3)
    if len(d) < 4:
        return ""
    for i, (ronde_, app_, staat_, begin_, ook_, reden) in enumerate(BEKEND):
        if ronde_ in (None, ronde) and d[1] == app_ and d[2] == staat_ and d[3].startswith(begin_) and ook_ in d[3]:
            BEKEND_GEZIEN.add(i)     # deze bekende regel bestaat nog: hij moet dus (nog) in de lijst blijven
            return reden
    return ""


# Teksten die in het Nederlands en het Engels hetzelfde zijn, en dat ook moeten zijn (namen, merken).
ZELFDE_MAG = {
    "Bugie's HP LaserJet", "Canon PIXMA", "Intel Core i5-1235U", "LibreOffice Writer",
    # The sample computer of Task manager > Performance (bugos_hardware): model and parts are names.
    "Lenovo ThinkPad T14", "Iris Xe Graphics", "Samsung SSD 980",
    # Sample devices of Lighting, Phone Link and Nearby sharing: product and device names.
    "Corsair K95 RGB PLATINUM XT", "Razer Basilisk V3 X HyperSpeed", "Studio PC", "Pixel 8",
    "Adobe Photoshop 2025", "Notepad++ (64-bit x64)", "7-Zip 24.08 (x64)",   # sample programs in Windows apps
    # Sample controllers and games (Devices > Controllers, Gaming > Recent games): product and game names.
    "Xbox Wireless Controller", "Baldur's Gate 3", "Cyberpunk 2077", "Hearts of Iron IV",
    "Home (WireGuard)",   # a sample VPN: the name that somebody gave it
    "In games",   # Controllers: a card heading that is the same in Dutch
    # Namen die het systeem zelf geeft (PipeWire, BlueZ): die vertaalt BugOS niet, ook niet in de voorbeeldstand.
    "Bugie's headphones", "Built-in speakers", "TV (HDMI)",
    # Toetscombinaties (Instellingen > Toetsenbord): die heten in elke taal hetzelfde.
    "Win + ", "Ctrl + ", "Alt + ", "Win, Alt+F1",
    # What is new in a version (Settings > Updates): commit subjects from the build, English in every language.
    "• ",
    # Settings > Graphics card: the sample card's name and its driver line (the driver's own name and the memory).
    "AMD Radeon RX 9070 XT", "amdgpu · ",
    # Settings > Console mode: a display's connector and mode ('DP-1 · 5120 × 2160, 165 Hz'), the same in every language.
    " × ",
    # Settings > Bluetooth > Other devices: the sample devices' model names, as UPower reports them (bugos_gear).
    "Arctis Nova 7", "DualSense Wireless Controller",
    # Settings > Printers and scanning > Scanners and Default apps > Presentations: the sample scanners' and apps' names.
    "Canon TS5300 series", "Epson DS-1630", "LibreOffice ",
    # Settings > Privacy details: product names of the services a connection goes to.
    "Microsoft 365",
    # Settings > Firewall: firewalld's own zone and service names, and app names in the sample.
    "Fedora Workstation", "DHCPv6 Client", "Samba Client", "KDE Connect",
}
# Nederlandse namen in de voorbeeldstand die andere pakketten nog vertalen (D08 in het verslag). Tot dan: gemeld,
# geen fout. Zodra ze vertaald zijn, verschijnen ze vanzelf niet meer (en meldt de test 'OPGELOST?': haal ze weg).
# (De namen van wifi, bluetooth, printers en programma's zijn vertaald en staan nu vast in D08_VOORBEELD, onderaan.)
NL_BEKEND: dict = {}   # nu leeg: ook de namen van Taakbeheer (D08 tools) zijn vertaald


def omgeving(thuis: Path) -> dict:
    """Wat elk proces van deze test nodig heeft (vóór Qt geladen wordt)."""
    (thuis / ".config").mkdir(parents=True, exist_ok=True)
    for m in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"):
        (thuis / m).mkdir(exist_ok=True)
    (thuis / "Documents" / "Letter.odt").write_bytes(b"")
    stick, schijf = thuis.parent / "stick", thuis.parent / "schijf"
    for d in (stick, schijf):
        d.mkdir(exist_ok=True)
    (stick / "BugOS-Switch").mkdir(exist_ok=True)
    # Een stick van BugOS Switch versie 2 (windows-switch/FORMAT.md), met van alles wat: dan toont 'Haal alles van
    # je oude pc' het hele overzicht (elk onderdeel, de programma's) en moet dat op 1280 x 800 passen.
    for m in ("Documents", "Pictures", "Music"):
        (stick / "BugOS-Switch" / m).mkdir(exist_ok=True)
    (stick / "BugOS-Switch" / "Bladwijzers").mkdir(exist_ok=True)
    (stick / "BugOS-Switch" / "Bladwijzers" / "Chrome-Default.json").write_text(
        json.dumps({"roots": {"bookmark_bar": {"children": [{"type": "url", "name": "News", "url": "https://example.org/"}]}}}))
    (stick / "BugOS-Switch" / "achtergrond.jpg").write_bytes(b"jpg")
    (stick / "BugOS-Switch" / "bugos-switch.json").write_text(json.dumps({
        "versie": 2, "gebruiker": "Bugie", "computer": "LIVING-ROOM-PC",
        "instellingen": {"taal": "nl-NL", "notatie": "nl-NL", "tijdzone": "W. Europe Standard Time",
                         "toetsenborden": ["00020409", "00000413"], "donker": True,
                         "muis": {"linkshandig": False, "snelheid": 10, "scrollregels": 3}, "schaal": 125},
        "wifi": [{"naam": "Home-5G", "beveiliging": "WPA2-Personal"}, {"naam": "eduroam", "beveiliging": "WPA2-Enterprise"}],
        "printers": [{"naam": "HP LaserJet", "adres": "192.168.1.40", "standaard": True}],
        "programmas": [{"naam": n} for n in ("Spotify", "Google Chrome", "Microsoft Office Professional Plus 2019",
                                             "7-Zip 23.01 (x64)", "Adobe Photoshop 2024", "Steam", "OneDrive",
                                             "Some Very Specific Tool With A Long Name 2.0")],
        "browsers": [{"browser": "Chrome", "profiel": "Default", "naam": "Person 1",
                      "bladwijzers": "Bladwijzers/Chrome-Default.json"}],
    }), encoding="utf-8")
    return {
        "HOME": str(thuis), "XDG_CONFIG_HOME": str(thuis / ".config"), "XDG_DATA_HOME": str(thuis / ".local/share"),
        "BUGOS_INSTELLINGEN_VOORBEELD": "1", "BUGOS_TAKEN_VOORBEELD": "1", "BUGOS_MEERDERE": "1",
        "BUGOS_THEMA": "licht", "BUGOS_LETTERS": str(ROOT / "system_files/usr/share/fonts/bugos"),
        # Met de echte achtergronden: anders toont Uiterlijk geen plaatjes en zie je niet of ze passen (review R05).
        "BUGOS_ACHTERGRONDEN": str(ROOT / "system_files/usr/share/wallpapers/bugos/contents"),
        "BUGOS_SCHIJVEN": f"{stick}:{schijf}", "BUGOS_LSBLK": "", "BUGOS_GEINSTALLEERD": "org.mozilla.firefox",
        "BUGOS_SYS": str(thuis.parent / "sys"), "LC_ALL": "en_US.UTF-8", "LANG": "en_US.UTF-8",
    }


# ===================================================================== schermtest (in een eigen proces) ===

TASKS_NARROW = (1000, 700)   # Task Manager in a small window (review of the restyle)
HALF_SCHERM = 640   # an app next to another window (Windows-toets + pijl links): de helft van 1280 px (B-02)
SETTINGS_WHOLE = 640   # the narrowest window of Settings with its whole sidebar, at normal letters (B669)
NAMES_LEAST = 110   # Task Manager: the column of names is never narrower than this, at normal letters (B673)
# How large the letters are: BugOS's own Large text (12 points instead of 10), and the most that BugOS follows.
LETTERS = {"--large": 1.2, "--groot": 1.5}


def pas(schaal: str, letters: float = 1.0, teksten: bool = False, smal: bool = False, tasks_narrow: bool = False) -> int:
    """Bouw elke app op een scherm van 1280 x 800 bij deze schaal en druk af wat niet past ('PAS app staat wat').
    letters: see LETTERS. teksten: druk in plaats daarvan elke zichtbare tekst af ('TEKST app staat x').
    smal: op de helft van het scherm (640 px breed), zoals na Windows-toets + pijl links (B-02). De VM-test zag toen
    bij Instellingen op Energie, Scherm, Uiterlijk en Geluid een balk om opzij te schuiven en afgeknipte knoppen; de
    gewone ronde zag dat niet, want daar is het venster 1120 px breed. Settings with larger letters also in the narrowest
    window that shows the whole sidebar (B669).
    tasks_narrow: only Task Manager, its window 1000 x 700 (review of the restyle: with large letters, or in Dutch,
    the Users, Performance and Services pages slid sideways there, while 1280 x 800 fitted)."""
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import (
        QAbstractButton, QAbstractItemView, QAbstractScrollArea, QApplication, QComboBox, QLabel, QLayout, QLineEdit, QPushButton,
        QStyle, QStyleOptionFrame, QToolButton, QWidget,
    )

    import bugos_ui
    from bugos_titlebar import TitleLabel

    echt_maak = bugos_ui.maak_app
    if letters != 1.0:
        bugos_ui.letter_schaal = lambda _f: letters

    def maak_een(*a, **k):
        """Eén QApplication voor alle apps in dit proces."""
        return QApplication.instance() or echt_maak(*a, **k)

    bugos_ui.maak_app = maak_een
    meldingen: list[str] = []

    def wacht(ms: int = 120) -> None:
        lus = QEventLoop()
        QTimer.singleShot(ms, lus.quit)
        lus.exec()
        QApplication.processEvents()

    def problems(app_naam: str, venster: QWidget, hoofdknop_in_beeld: bool) -> list[str]:
        scherm = venster.screen() or QApplication.primaryScreen()
        hoog = scherm.geometry().height() - TAAKBALK_ECHT - TITELBALK_ECHT
        breed = scherm.geometry().width()
        fout: list[str] = []
        if venster.width() > breed or venster.height() > hoog:
            fout.append(f"venster {venster.width()}x{venster.height()} > {breed}x{hoog}")
        for w in venster.findChildren(QWidget):
            if not w.isVisible():
                continue
            if isinstance(w, bugos_ui.Knop) and w.height() < bugos_ui.px(40 if w.property("groot") else 32):
                fout.append(f"button lower than its round ends {w.text()[:40]!r} {w.height()}")   # (B738: square corners)
            if w.visibleRegion().isEmpty():
                # Een rode hoofdknop (Back-up maken, Volgende) hoort altijd in beeld, niet pas na schuiven (R03).
                if hoofdknop_in_beeld and isinstance(w, QPushButton) and w.property("soort") == "hoofd":
                    fout.append(f"hoofdknop buiten beeld {w.text()[:40]!r}")
                continue
            if isinstance(w, QAbstractScrollArea) and not isinstance(w, QAbstractItemView):
                if w.horizontalScrollBar().maximum() > 1:
                    fout.append(f"schuift opzij {w.horizontalScrollBar().maximum()} px ({type(w).__name__})")
            elif isinstance(w, QAbstractItemView) and app_naam == "tasks":
                # Task Manager's tables never slide sideways: columns step aside instead (review of the restyle).
                if w.horizontalScrollBar().maximum() > 1:
                    fout.append(f"table slides sideways {w.horizontalScrollBar().maximum()} px ({w.accessibleName()})")
                # A stretched column gets what the others leave: with too little room for all, only a few letters.
                names = w.header().sectionSize(0) if hasattr(w, "header") else 1 << 20
                if names < bugos_ui.px(NAMES_LEAST):
                    fout.append(f"names cut off: {names} px for that column ({w.accessibleName()})")
            elif app_naam == "tasks" and isinstance(w, QLabel) and w.text() and not w.wordWrap() \
                    and not isinstance(w, TitleLabel) \
                    and (w.pixmap() is None or w.pixmap().isNull()) and w.sizeHint().width() > w.width() + 1:
                # (The name in the title bar shortens itself with '…', or steps aside.)
                fout.append(f"text cut off {w.text()[:40]!r} {w.width()}<{w.sizeHint().width()}")
            elif isinstance(w, QLabel) and w.text() and w.wordWrap() and (w.pixmap() is None or w.pixmap().isNull()):
                if w.heightForWidth(w.width()) > w.height() + 1:
                    fout.append(f"tekst afgeknipt {w.text()[:40]!r}")
            elif isinstance(w, QPushButton) and w.text() and w.sizeHint().width() > w.width() + 1:
                fout.append(f"knop te smal {w.text()[:40]!r} {w.width()}<{w.sizeHint().width()}")
            elif isinstance(w, QLineEdit) and w.placeholderText() and not w.text():   # (B641)
                o = QStyleOptionFrame()
                w.initStyleOption(o)
                room = w.style().subElementRect(QStyle.SubElement.SE_LineEditContents, o, w).width() - 4   # Qt keeps 2 px free on both sides
                room -= w.textMargins().left() + w.textMargins().right()
                room -= sum(b.width() for b in w.findChildren(QToolButton) if b.isVisible() and b.x() < w.width() / 2)
                need = w.fontMetrics().horizontalAdvance(w.placeholderText())
                if need > room:
                    fout.append(f"hint cut off {w.placeholderText()[:40]!r} {room}<{need}")
        return fout

    def kijk(app_naam: str, staat: str, venster: QWidget, hoofdknop_in_beeld: bool = False) -> None:
        wacht()
        if teksten:
            gezien = set()
            for w in venster.findChildren(QWidget):
                if w.isVisible() and isinstance(w, (QLabel, QAbstractButton)) and w.text().strip():
                    gezien.add(" ".join(w.text().split()))
                elif w.isVisible() and isinstance(w, QComboBox) and w.currentText().strip():
                    gezien.add(" ".join(w.currentText().split()))
            for x in sorted(gezien):
                print(f"TEKST {app_naam} {staat} {x}", flush=True)
            return
        fout = problems(app_naam, venster, hoofdknop_in_beeld)
        if fout:   # new numbers just came in: the text is there, its room follows a few ms later. Only what stays counts.
            wacht()
            fout = problems(app_naam, venster, hoofdknop_in_beeld)
        for f in fout:
            meldingen.append(f"PAS {app_naam} {staat} {f}")

    def zet_breed(venster: QWidget, breed: int) -> None:
        """Zoals KWin het venster tegen de linkerkant zet: zo hoog als er vrij is. KWin houdt zich daarbij niet aan de
        kleinste maat van het venster (or of its layout), dus die zetten we hier ook opzij."""
        venster.setMinimumSize(0, 0)
        if venster.layout() is not None:
            venster.layout().setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        scherm = venster.screen() or QApplication.primaryScreen()
        venster.resize(breed, scherm.geometry().height() - TAAKBALK_ECHT - TITELBALK_ECHT)
        wacht(200)

    def staten(app_naam: str, venster: QWidget, g: dict) -> None:
        if smal:
            zet_breed(venster, HALF_SCHERM)
        if app_naam == "settings" and smal:
            for breed in sorted({HALF_SCHERM, bugos_ui.px(SETTINGS_WHOLE)}):
                zet_breed(venster, breed)
                for klasse in g["PAGINAS"]:
                    venster.ga_naar(klasse.sleutel)
                    kijk(app_naam, f"{klasse.sleutel}@{breed}", venster)
        elif app_naam == "settings":
            for klasse in g["PAGINAS"]:
                venster.ga_naar(klasse.sleutel)
                kijk(app_naam, klasse.sleutel, venster)
        elif app_naam == "welcome":
            for i in range(venster.stapels.count()):
                venster.stapels.setCurrentIndex(i)
                kijk(app_naam, ("hallo", "internet", "browser", "uiterlijk", "updates", "jij", "klaar")[i], venster, True)
        elif app_naam == "tasks" and tasks_narrow:
            # Task Manager in a window of 1000 x 700, every advanced page and every part of Performance.
            for _ in range(40):
                if venster.laatste is not None:
                    break
                wacht(100)
            venster.setMinimumSize(0, 0)
            venster.resize(*TASKS_NARROW)
            venster.zet_geavanceerd(True, bewaar=False)
            wacht(200)
            maat = "x".join(map(str, TASKS_NARROW))
            for s in ("programmas", "processes", "performance", "history", "opstarten", "users", "details",
                      "services"):
                venster.ga_naar(s)
                if s != "performance" and venster.laatste is not None:
                    venster.nieuwe_meting(venster.laatste)
                kijk(app_naam, f"adv-{s}@{maat}", venster)
            for sleutel in list(venster.perf.tegels):
                venster.open_perf(sleutel)
                kijk(app_naam, f"adv-performance-{sleutel.rstrip(':')}@{maat}", venster)
        elif app_naam == "tasks":
            for s in ("programmas", "prestaties", "opstarten"):
                venster.ga_naar(s)
                if s == "programmas" and teksten and hasattr(venster, "wissel_achtergrond"):
                    venster.wissel_achtergrond()      # ook de achtergrondtaken (review R04)
                kijk(app_naam, s, venster)
            # The advanced view too (the default): every page of the sidebar, also with large letters and at 150 %.
            # The window must have measured once, so the lists and cards are filled as on a real computer.
            if hasattr(venster, "zet_geavanceerd"):
                for _ in range(40):
                    if venster.laatste is not None:
                        break
                    wacht(100)
                venster.zet_geavanceerd(False, bewaar=False)
                venster.ga_naar("details")
                kijk(app_naam, "details", venster)
                venster.zet_geavanceerd(True, bewaar=False)
                for s in ("processes", "performance", "history", "users", "details", "services"):
                    venster.ga_naar(s)
                    if s != "performance" and venster.laatste is not None:
                        venster.nieuwe_meting(venster.laatste)
                    kijk(app_naam, f"adv-{s}", venster)
        elif app_naam == "files":
            kijk(app_naam, "thuis", venster)
            venster.ga_naar(Path(os.environ["HOME"]) / "Documents")
            wacht(400)
            venster.lijst.selectAll()
            kijk(app_naam, "alles-gekozen", venster)
            # Damaged names (B479): in the middle when there is nothing else in the folder, and as a line above the list.
            old = Path(os.environ["HOME"]) / "Old photos"
            old.mkdir(exist_ok=True)
            for n in (b"caf\xe9.jpg", b"\xeele.jpg"):
                (old / os.fsdecode(n)).write_text("x")
            venster.ga_naar(old)
            kijk(app_naam, "damaged-names", venster)
            assert venster.leeg_herstel.isVisible()
            (old / "ok.txt").write_text("x")
            wacht(600)
            kijk(app_naam, "damaged-names-line", venster)
            assert venster.damaged_line.isVisible()
        elif app_naam == "backup":
            kijk(app_naam, "begin", venster, True)
            # Een back-up die deels lukte: de gele melding en de balk erbij. De knoppen moeten nog te zien zijn (R03).
            venster.melding.zet(g["DEELS_UITLEG"].format(mappen="Documents, Pictures"), "let_op")
            venster.balk.setValue(42)
            venster.balk.show()
            kijk(app_naam, "deels", venster, True)
        elif app_naam == "switch":
            # Het overzicht van een stick van versie 2 (alle onderdelen en de programma's), en de samenvatting na
            # het overzetten (gelukt, kan niet, zelf doen). Beide moeten passen, met de knop Overzetten in beeld.
            kijk(app_naam, "begin", venster, True)
            venster.melding.zet(g["ot"].t("Klaar. Kijk hieronder wat er is gebeurd.", "Done. See below what happened."),
                                "goed")
            venster.toon_samenvatting(g["ot"].voorbeeld_uitslagen())
            kijk(app_naam, "samenvatting", venster, True)
        else:
            kijk(app_naam, "begin", venster)

    APPS = {"settings": "bugos-settings", "welcome": "bugos-welcome", "store": "bugos-store",
            "backup": "bugos-backup", "switch": "bugos-switch", "tasks": "bugos-task-manager", "files": "bugos-files"}
    if teksten:
        APPS = {k: APPS[k] for k in ("settings", "tasks")}
    if tasks_narrow:
        APPS = {"tasks": APPS["tasks"]}
    echt_uitvoeren = bugos_ui.uitvoeren
    for app_naam, programma in APPS.items():
        g: dict = {}

        def uitvoeren(app, venster, app_naam=app_naam, g=g):
            # De echte uitvoeren (die het venster passend maakt), alleen 'exec' kijkt en stopt meteen.
            app.exec = lambda: (staten(app_naam, venster, g), 0)[1]
            try:
                return echt_uitvoeren(app, venster)
            finally:
                del app.exec

        bugos_ui.uitvoeren = uitvoeren
        sys.argv = [str(BIN / programma)] + ([os.environ["HOME"]] if app_naam == "files" else [])
        try:
            g.update(runpy.run_path(str(BIN / programma), run_name="layout_test"))
            if app_naam == "store":   # (runpy geeft een kopie: de functies kijken in hun eigen globals)
                echt_lees = g["lees_catalogus"]
                g["main"].__globals__["lees_catalogus"] = \
                    lambda pad=ROOT / "system_files/usr/share/bugos/store.json": echt_lees(pad)
            (g.get("main") or g["venster"])()
        except Exception as e:  # noqa: BLE001
            meldingen.append(f"PAS {app_naam} start kapot: {type(e).__name__}: {e}")
        print(f"KLAAR {app_naam}", flush=True)
    for m in meldingen:
        print(m, flush=True)
    sys.stdout.flush()
    os._exit(0)   # niet wachten op draadjes van de apps die nog lopen (Hulp, Winkel): die doen er hier niet toe


def kind(schaal: str, *extra: str, taal: str = "en_US.UTF-8") -> list[str]:
    """Draai pas() in een eigen proces (QT_SCALE_FACTOR kan maar één keer per proces) en geef de uitvoer."""
    sleutel = "-".join((schaal,) + extra + (taal[:2],)).replace("--", "")
    thuis = TMP / f"thuis-{sleutel}" / "thuis"
    thuis.mkdir(parents=True)
    conf = TMP / f"scherm-{sleutel}.json"
    conf.write_text(json.dumps({"screens": [{"name": "s", "x": 0, "y": 0, "width": SCHERM[0], "height": SCHERM[1],
                                             "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
    env = dict(os.environ)
    env.pop("LANGUAGE", None)
    env.update(omgeving(thuis))
    env.update(QT_QPA_PLATFORM=f"offscreen:configfile={conf}", QT_SCALE_FACTOR=schaal, PYTHONDONTWRITEBYTECODE="1",
               LC_ALL=taal, LANG=taal)
    try:
        p = subprocess.run([sys.executable, __file__, "--pas", schaal, *extra], env=env, capture_output=True,
                           text=True, timeout=300, cwd=str(TMP))
        regels = p.stdout.splitlines()
        if p.returncode != 0:
            regels.append(f"PAS proces stopte met code {p.returncode}: {p.stderr.strip()[-400:]}")
    except subprocess.TimeoutExpired:
        regels = ["PAS proces bleef hangen (300 s)"]
    return regels


def schermtest() -> list[tuple[str, list[str], list[str]]]:
    """Elke schaal, en 100 % met grote letters: (naam, problemen, klaar-gemelde apps).
    Daarna elke app op een half scherm (640 px, B-02), in het Nederlands (zoals de VM-test, en de Nederlandse woorden
    zijn vaak langer) en in het Engels, also with Large text and with the largest letters: some parts step aside only
    with the largest, and were cut off with Large text (B669, B671, B673)."""
    uit = []
    rondes = [(s, (), s, "en_US.UTF-8") for s in SCALES] + [("1", ("--groot",), "1 grote letters", "en_US.UTF-8")]
    rondes += [("1", (), "1 nl", "nl_NL.UTF-8")]   # every app with the longer Dutch words
    rondes += [("1", ("--smal", *large), " ".join(("1 half scherm", taal[:2], *large)), taal)
               for large in ((), ("--large",), ("--groot",)) for taal in ("nl_NL.UTF-8", "en_US.UTF-8")]
    # Task Manager at 1000 x 700: with large letters in English and Dutch, and with normal letters in Dutch (longer
    # words). Large letters and a narrow window together made the Users page slide sideways.
    rondes += [("1", ("--tasks-narrow", "--groot"), "1 tasks 1000x700 large letters en", "en_US.UTF-8"),
               ("1", ("--tasks-narrow", "--groot"), "1 tasks 1000x700 large letters nl", "nl_NL.UTF-8"),
               ("1", ("--tasks-narrow",), "1 tasks 1000x700 nl", "nl_NL.UTF-8")]
    for schaal, extra, naam, taal in rondes:
        regels = kind(schaal, *extra, taal=taal)
        uit.append((naam, [r for r in regels if r.startswith("PAS ")],
                    [r.split()[1] for r in regels if r.startswith("KLAAR ")]))
    return uit


if len(sys.argv) > 2 and sys.argv[1] == "--pas":
    sys.exit(pas(sys.argv[2], letters=next((n for word, n in LETTERS.items() if word in sys.argv), 1.0),
                 teksten="--teksten" in sys.argv, smal="--smal" in sys.argv, tasks_narrow="--tasks-narrow" in sys.argv))


# ============================================================================================ in dit proces ===

os.environ.pop("LANGUAGE", None)
os.environ.update(omgeving(TMP / "thuis"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import importlib.machinery  # noqa: E402
import importlib.util  # noqa: E402

import bugos_ui  # noqa: E402
from PySide6.QtCore import QObject, QPoint, QRect, QSize, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtGui import QAccessible, QAction, QColor, QContextMenuEvent, QImage, QKeySequence  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QComboBox, QDialog, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)
from painted import is_pill  # noqa: E402

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def contrast(a: str, b: str) -> float:
    def lum(h: str) -> float:
        c = QColor(h)
        uit = []
        for v in (c.redF(), c.greenF(), c.blueF()):
            uit.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
        return 0.2126 * uit[0] + 0.7152 * uit[1] + 0.0722 * uit[2]
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def verwerk(n: int = 3) -> None:
    for _ in range(n):
        QApplication.processEvents()


app = bugos_ui.maak_app("bugos-layout-test", "bugos-layout-test", ["test"])
from bugos_ui import (  # noqa: E402
    K, KLEUREN, LIJN, MATEN, ActieBalk, Groep, KeuzeKaart, Knop, Rij, Schuif, Zijbalk, Zoekveld, label, px,
    sectie_met_knop, vraag_ja, vraag_tekst,
)
import bugos_shell  # noqa: E402
import bugos_widgets  # noqa: E402
from bugos_settings_onderdelen import Keuzes, stijl  # noqa: E402

css = app.styleSheet()

# ------------------------------------------------------------------------------------------- de maten ---
# The redesign of 2026-12 (direction C, "Scherp"): compact, buttons are pills, one typeface (Inter).
klopt(Knop("x").minimumHeight() == px(32), f"P01: a plain button is 32 px high ({Knop('x').minimumHeight()})")
klopt(Knop("x", groot=True).minimumHeight() == px(40), "P02: the big main button is 40 px high")
_box = QMessageBox(QMessageBox.Icon.Question, "Stop?", "Stop the backup?",
                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
_box.show()
verwerk()
_plain = _box.findChildren(QPushButton)
klopt(len(_plain) == 2 and all(b.height() == 32 and is_pill(_box, b) for b in _plain), "B603: the buttons in a question window "
      f"of Qt itself are 32 px high too, with round ends ({', '.join(f'{b.width()} x {b.height()}' for b in _plain)})")
_box.close()
# B738: with Large text a button is higher, and its corners were not.
for _letters in LETTERS.values():
    bugos_ui.SCHAAL = _letters
    app.setStyleSheet(bugos_ui._stijlblad(K))
    _box = QMessageBox(QMessageBox.Icon.Question, "Stop?", "Stop the backup?", QMessageBox.StandardButton.Yes)
    _own = [Knop("Install", "hoofd"), Knop("Install", "gewoon", "lijn:plus"), Knop("Install", "hoofd", groot=True)]
    _page = QWidget()
    _column = QVBoxLayout(_page)
    for _b in _own:
        _column.addWidget(_b)
    _page.show(), _box.show()
    verwerk()
    _all = [(_page, b) for b in _own] + [(_box, b) for b in _box.findChildren(QPushButton)]
    klopt(len(_all) == 4 and all(is_pill(w, b) for w, b in _all),
          f"B738: letters x {_letters}: buttons have round ends ({[(b.height(), is_pill(w, b)) for w, b in _all]})")
    _page.close(), _box.close()
bugos_ui.SCHAAL = 1.0
app.setStyleSheet(css)
klopt("padding: 6px 16px; font-size: 13px" in css and "padding: 5px 15px" in css,
      "P01: buttons have 6 px 16 px inner space (5 px 15 px with the red focus ring), so the size does not jump")
klopt('QPushButton[groot="true"] { padding: 10px 22px;' in css, "P02: the big button has 10 px 22 px inner space")
klopt(Zoekveld("zoek").minimumHeight() == px(32) and "padding: 6px 10px;\n  font-size: 13px" in css,
      "P03: a search or input field is 32 px high, with 13 px letters")
klopt("QComboBox {" in css and "padding: 6px 10px; font-size: 13px" in css, "P04: a drop-down list is compact (6 px 10 px)")
_zb = Zijbalk()
_it = _zb.voeg_toe("lijn:huis", "Home", "start")
klopt(_it.sizeHint().height() == px(34) and "QListWidget#zijbalk::item { padding: 7px 10px;" in css,
      "P05: a row in the sidebar is 34 px high")
klopt("QListWidget#zijbalk::item:selected { background: " + K["knop"] in css,
      "P05: the chosen sidebar row is neutral (a soft surface, not red)")
klopt('QLabel[rol="titel"] { font-family: "Inter"; font-size: 22px; font-weight: 600;' in css
      and 'QLabel[rol="groot"] { font-family: "Inter"; font-size: 32px; font-weight: 300;' in css
      and "font-size: 13px; }" in css.split('QLabel[rol="sub"]')[1].split("\n")[0],
      "P06: page title 22 px semibold, big numbers 32 px thin, the line below 13 px")
klopt("Funnel" not in css, "P06: one typeface: no Funnel Display in the apps any more")
klopt(Schuif().sizeHint() == QSize(44, 24) and Schuif().size() == QSize(44, 24), "P07: the on/off switch is 44 x 24")
klopt("QPushButton#rond { min-width: 36px; max-width: 36px; min-height: 36px; max-height: 36px; border-radius: 18px;" in css
      and "QPushButton#rond_klein { min-width: 32px; max-width: 32px; min-height: 32px; max-height: 32px; border-radius: 16px;" in css,
      "P08: round buttons 36 and 32 px")
_m = bugos_shell.Melding()
klopt(_m.knop.minimumHeight() == px(32), "P10: the button in a notification is 32 px")
klopt(MATEN["knop"] == 8 and MATEN["pil"] == 16 and MATEN["kaart"] == 12 and MATEN["groot"] == 16,
      "T01: corners 8 (fields, rows), 16 (buttons: pills), 12 (cards), 16 (pop-ups)")
klopt("border-radius: 16px;\n  padding: 6px 16px" in css and 'QFrame[kaart="true"] { background:' in css
      and "border-radius: 12px; }" in css, "T01: buttons are pills, cards 12 px")
klopt('QLabel[rol="rij"] { font-size: 14px; font-weight: 500; }' in css
      and "font-size: 12px; }" in css.split('QLabel[rol="klein"]')[1].split("\n")[0],
      "T02: the title of a row is 14 px, the explanation 12 px")

# Grote letters: de knoppen groeien mee (anders zat een letter van 21 px klem in 36 px).
bugos_ui.SCHAAL = 1.5
klopt(Knop("x").minimumHeight() == 48 and Zoekveld("z").minimumHeight() == 48,
      "P01/P03: with 'Large letters' (1.5x) the button and the search field grow along (48 px)")
_sk = sectie_met_knop("Your devices", Knop("Pair a new device", "stil"))
_knop = _sk.findChildren(Knop)[0]
klopt(_sk.height() == 48 and _knop.minimumHeight() == 48, "R06: het kopje met knop groeit mee met grote letters (48 px)")
bugos_ui.SCHAAL = 1.0

# ------------------------------------------------------------------------------------ twee nieuwe iconen ---
for _naam in ("telefoon", "microfoon", "weegschaal"):
    klopt(_naam in LIJN, f"lijn-icoon '{_naam}' bestaat (voor wifi/bluetooth, geluid en energie)")
    _beeld: QImage = bugos_ui.lijn_pixmap(_naam, "#000000", 96).toImage()
    _xs, _ys = [], []
    for _y in range(_beeld.height()):
        for _x in range(_beeld.width()):
            if _beeld.pixelColor(_x, _y).alpha() > 40:
                _xs.append(_x)
                _ys.append(_y)
    _ok = bool(_xs) and min(_xs) >= 4 and max(_xs) <= 92 and min(_ys) >= 4 and max(_ys) <= 92
    # Even groot als de buren (computer, muis): tussen 50 en 90 % van het vak hoog.
    _hoog = (max(_ys) - min(_ys)) / 96 if _xs else 0
    klopt(_ok and 0.5 <= _hoog <= 0.92, f"lijn-icoon '{_naam}' tekent binnen het 24-raster, zo groot als de rest ({_hoog:.2f})")

# B-14: op Energie heeft geen van de drie kaarten een vinkje als icoon. 'Gebalanceerd' had er een, zodat er na een klik
# op 'Zuinig' twee keuzes aangevinkt leken (de rode rand en het vinkje).
import bugos_settings_scherm as _bss  # noqa: E402

klopt(all(_ic != "vink" and _ic in LIJN for _n, _u, _ic in _bss.PROFIEL_TEKST.values())
      and _bss.PROFIEL_TEKST["balanced"][2] == "weegschaal",
      "B-14: Energie: geen vinkje als icoon op een keuzekaart ('Gebalanceerd' heeft een weegschaal)")

# ------------------------------------------------------------------------- R11 schijf-tegeltje (Back-up) ---
_sk_kiezer = bugos_ui.SchijfKiezer("Plug in a USB stick")
_sk_kiezer.zet([("stick", "USB stick", "180 GB free of 256 GB")])
_chips = [c for c in _sk_kiezer.findChildren(bugos_widgets.IcoonChip) if c.neutraal]
klopt(bool(_chips) and all(c.lijn == "usb" and not c.vol for c in _chips),
      "R11: een schijf staat als lijnicoon op een grijs tegeltje; het volgt de tekstkleur, ook in het donker")

# ---------------------------------------------------------------------------------------- D01 lijntjes ---
_g = Groep()
_a, _b, _c = (_g.voeg(label(x)) for x in ("A", "B", "C"))
_g.show()
verwerk()


def _lijnen(g) -> int:
    return sum(1 for i in range(g.lay.count()) if g.lay.itemAt(i).widget() is not None
               and g.lay.itemAt(i).widget().objectName() == "lijn" and not g.lay.itemAt(i).widget().isHidden())


klopt(_lijnen(_g) == 2, f"D01: drie regels, twee lijntjes ({_lijnen(_g)})")
_b.hide()
klopt(_lijnen(_g) == 1, "D01: een verborgen regel laat geen lege strook met een lijntje achter")
_b.show()
klopt(_lijnen(_g) == 2, "D01: komt de regel terug, dan ook zijn lijntje")
_a.hide()
klopt(_lijnen(_g) == 1, "D01: eerste regel weg: geen lijntje bovenaan")
_a.show()
_c.hide()
klopt(_lijnen(_g) == 1, "D01: laatste regel weg: geen lijntje onderaan")
_b.hide()
klopt(_lijnen(_g) == 0, "D01: twee verborgen regels onder elkaar: geen lijntje")
_g.hide()

# --------------------------------------------------------------------------------------- D02 KeuzeKaart ---
_houder = QWidget()
_hl = QVBoxLayout(_houder)
_binnen = QWidget()
_bl = QVBoxLayout(_binnen)
_bl.addWidget(label("I choose when", "kop3"))
_uitleg = label("BugOS asks before it updates. Update your apps with 'Update now' in Settings, whenever it suits "
                "you. You can always change this later.", "klein")
_bl.addWidget(_uitleg)
_kaart = KeuzeKaart(_binnen)
_hl.addWidget(_kaart)
_hl.addStretch(1)
_houder.resize(300, 600)
_houder.show()
verwerk()
_houder.resize(280, 600)
verwerk()
klopt(_uitleg.height() >= _uitleg.heightForWidth(_uitleg.width()) - 1,
      f"D02: een keuzekaart groeit mee met zijn afgebroken uitleg ({_uitleg.height()} >= {_uitleg.heightForWidth(_uitleg.width())})")
_houder.hide()

# ---------------------------------------------------------------------------------------- D03 Rij stapelt ---
_rijhouder = QWidget()
_rl = QVBoxLayout(_rijhouder)
_rl.setContentsMargins(0, 0, 0, 0)
_rg = Groep()
_seen_393 = QAction(Keuzes([("a", "Profile R&D")]).knoppen["a"].text()).iconText()
klopt(_seen_393 == "Profile R&D", f"B393: a choice shows the & of its name, such as a mouse profile ({_seen_393!r})")
_keuzes = Keuzes([(5, "5 min"), (10, "10 min"), (15, "15 min"), (30, "30 min"), (0, "Never")])
_rij = Rij("klok", "Sleep when you do nothing", "Saves power.", _keuzes)
_rg.voeg(_rij)
_schuifrij = Rij("wifi", "Wi-Fi", "On", Schuif(True))
_rg.voeg(_schuifrij)


class _Getal(QWidget):
    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.addWidget(label("12 %", "klein", wrap=False))
        self.setFixedWidth(200)


_getalrij = Rij("app", "Firefox", "", _Getal())
_rg.voeg(_getalrij)
_rl.addWidget(_rg)
_rijhouder.resize(500, 400)
_rijhouder.show()
verwerk(5)
klopt(_rij._gestapeld and _rij.rechts.geometry().top() >= _rij.titel.geometry().bottom(),
      "D03: te smal (500 px): de keuzes gaan onder de tekst, zoals Windows 11")
klopt(_rij.rechts.geometry().right() <= _rij.width() <= 500, "D03: gestapeld valt er niets rechts buiten de regel")
_eenregel = 26 + 24 + 28 + _rij.titel.sizeHint().width() + _rij.rechts.sizeHint().width()
klopt(_rij.minimumSizeHint().width() < _eenregel,
      f"D03: de regel mag smaller dan één regel breed ({_rij.minimumSizeHint().width()} < {_eenregel}; nooit smaller "
      f"dan de keuzes zelf)")
klopt(not _getalrij._gestapeld, "D03: getallen (zoals in Taakbeheer) blijven altijd rechts onder hun kopjes")
_rijhouder.resize(1000, 400)
verwerk(5)
klopt(not _rij._gestapeld and abs(_rij.rechts.geometry().center().y() - _rij.height() // 2) <= 4,
      "D03: weer breed genoeg (1000 px): de keuzes staan weer rechts, in het midden")
for _ in range(3):   # heen en weer: niets blijft achter
    _rijhouder.resize(500, 400)
    verwerk(3)
    _rijhouder.resize(1000, 400)
    verwerk(3)
klopt(_rij.layout().itemAt(1).layout().count() == 2, "D03: na vaak heen en weer staan er geen lege plekken in de regel")
_rijhouder.resize(320, 400)
verwerk(5)
klopt(not _schuifrij._gestapeld, "D03: een regel met alleen een schuifje stapelt niet (ook niet bij 320 px)")
# Een titel die zelfs gestapeld niet op één regel past (grote letters, 150 %): hij breekt af, nooit afgeknipt.
_lang = Rij("muis", "Lost the pointer? Shake the mouse quickly and it grows for a moment", "", Schuif(False))
_rg.voeg(_lang)
_rijhouder.resize(340, 500)
verwerk(5)
klopt(_lang.titel.wordWrap() and _lang.titel.height() >= _lang.titel.heightForWidth(_lang.titel.width()) - 1
      and _lang.titel.geometry().right() <= _lang.width(),
      f"R10: een te lange titel breekt af in plaats van afgeknipt te worden ({_lang.titel.width()} px breed)")
_rijhouder.resize(1000, 500)
verwerk(5)
klopt(not _lang.titel.wordWrap() and not _lang._gestapeld, "R10: weer breed genoeg: de titel staat weer op één regel")


class _NooitStapel(Rij):
    STAPELBAAR = False


_nooit = _NooitStapel("klok", "Sleep when you do nothing", "", Keuzes([(1, "One"), (2, "Two"), (3, "Three")]))
klopt(not _nooit._kan_stapelen(), "D03: met STAPELBAAR = False blijft wat rechts staat rechts")
_rijhouder.hide()

# ------------------------------------------------------------------------------------ D04 knoppenbalk ---
_venster = QWidget()
_venster.resize(1400, 400)
_balk = ActieBalk(_venster)
for _s, _ic, _w in (("open", "openen", "Open"), ("kopie", "kopieer", "Copy"), ("knip", "schaar", "Cut"),
                    ("naam", "potlood", "Rename"), ("weg", "prullenbak", "Delete")):
    _balk.knop(_s, _ic, _w, lambda: None)
_balk.klaar()
_venster.show()
_balk.toon(2)
_balk.plaats(QRect(0, 0, 400, 300))
verwerk()
klopt(all(not k.text() and k.toolTip() and k.accessibleName() == k.toolTip() for k in _balk.knoppen.values()),
      "D04: te smal: alleen icoontjes, met het woord als tip en voor de schermlezer")
_balk.plaats(QRect(0, 0, 1400, 300))
verwerk()
klopt([k.text() for k in _balk.knoppen.values()] == ["Open", "Copy", "Cut", "Rename", "Delete"],
      "D04: weer breed genoeg: de woorden staan er weer")
_balk.knoppen["weg"].setText("Stop")
_balk.plaats(QRect(0, 0, 400, 300))
_balk.plaats(QRect(0, 0, 1400, 300))
klopt(_balk.knoppen["weg"].text() == "Stop", "D04: een tekst die de app later zet, blijft (bijv. 'Stop' in Taakbeheer)")
_weg = _balk.knoppen["weg"]
klopt(not _weg.accessibleName() and not _weg.toolTip(),
      "D04: met woorden geen vaste naam: de schermlezer leest het woord dat er nu staat")
_weg.setText("End")                         # zoals Taakbeheer: 'Sluiten' wordt 'Beëindigen'
_balk.plaats(QRect(0, 0, 1400, 300))
klopt(_weg.text() == "End" and not _weg.accessibleName(), "D04: de app zet 'End': de schermlezer zegt 'End', niet 'Delete'")
_balk.plaats(QRect(0, 0, 400, 300))
klopt(not _weg.text() and _weg.accessibleName() == "End" and _weg.toolTip() == "End",
      "D04: daarna te smal: het icoontje heet 'End' (tip en schermlezer), niet het oude woord")
_balk.plaats(QRect(0, 0, 1400, 300))
_weg.setText("Close")
_balk.plaats(QRect(0, 0, 400, 300))
klopt(_weg.accessibleName() == "Close" and _weg.toolTip() == "Close",
      "D04: smal - breed - nieuw woord - smal: de naam loopt niet een stap achter")
_weg.setText("Stop")
_balk.plaats(QRect(0, 0, 400, 300))
klopt(not _weg.text() and _weg.accessibleName() == "Stop", "D04: een nieuw woord terwijl alleen icoontjes passen: tip en naam volgen")
_balk.plaats(QRect(0, 0, 1400, 300))
klopt(_weg.text() == "Stop" and not _weg.toolTip(), "D04: weer breed: het nieuwe woord staat er, zonder overbodige tip")
_venster.hide()

# ---------------------------------------------------------------------------------- D09 gekozen keuze ---
def _streep(knop) -> tuple[bool, bool]:
    """Teken een gekozen StreepKnop: is er onderaan in het midden een rode streep, en zijn de hoeken onderaan vrij
    (een korte rechte streep, geen rand die in de ronde hoeken omhoog buigt)?"""
    beeld = knop.grab().toImage()
    rood = QColor(K["accent"])

    def is_rood(x, y) -> bool:
        c = beeld.pixelColor(x, y)
        return abs(c.red() - rood.red()) < 40 and abs(c.green() - rood.green()) < 40 and abs(c.blue() - rood.blue()) < 40

    h = beeld.height()
    midden = any(is_rood(beeld.width() // 2, y) for y in range(h - 7, h))
    # Een rand onderaan buigt in de ronde hoeken omhoog (tot ~12 px hoog); daar staat nooit tekst.
    hoeken = any(is_rood(x, y) for x in list(range(0, 12)) + list(range(beeld.width() - 12, beeld.width()))
                 for y in range(h - 12, h))
    return midden, not hoeken


for _thema in ("licht", "donker"):
    K.clear()
    K.update(KLEUREN[_thema])
    _st = stijl()
    _regel = next((r for r in _st.split("}") if "QPushButton#keus:checked" in r), "")
    klopt(K["accent_gekozen"] in _regel and K["accent_zacht"] in _regel and "border-bottom" not in _regel,
          f"D09 ({_thema}): de gekozen keuze is zacht rood met rode letters (zoals de zijbalk), geen gebogen rand")
    klopt(contrast(K["accent_gekozen"], K["accent_zacht"]) >= 4.5,
          f"D09 ({_thema}): de rode letters halen 4,5:1 op het zachtrode vlak "
          f"({contrast(K['accent_gekozen'], K['accent_zacht']):.2f}:1)")
    klopt(contrast(K["accent"], K["accent_zacht"]) >= 3.0,
          f"D09 ({_thema}): de streep haalt 3:1 tegen het zachtrode vlak "
          f"({contrast(K['accent'], K['accent_zacht']):.2f}:1, WCAG 1.4.11)")
    _kz = Keuzes([(1, "5 min"), (2, "10 min")])
    _kz.setStyleSheet(_st)
    _kz.zet(2)
    _k2 = _kz.knoppen[2]
    klopt(isinstance(_k2, bugos_ui.StreepKnop), f"D09 ({_thema}): elke keuze is een StreepKnop")
    _mid, _vrij = _streep(_k2)
    klopt(_mid and _vrij, f"D09 ({_thema}): gekozen = een korte rechte streep onderaan in het midden, de hoeken vrij")
    _mid, _ = _streep(_kz.knoppen[1])
    klopt(not _mid, f"D09 ({_thema}): een keuze die niet gekozen is, heeft geen streep")
K.clear()
K.update(KLEUREN["licht"])

# ------------------------------------------------------------------------------------- D10 kopje + knop ---
_sk = sectie_met_knop("Printers", Knop("Add a printer", "stil"))
_knop = _sk.findChildren(Knop)[0]
klopt(_sk.height() == 32 and _knop.height() <= 32 and _knop.property("klein") == "true",
      "D10: een kopje met een knop is even hoog als een kopje (32 px), met een compacte stille knop")
klopt('QPushButton[klein="true"] { padding: 4px 8px; }' in css, "D10: de compacte knop heeft weinig binnenruimte")
klopt(hasattr(bugos_ui, "sectie_met_knop") and hasattr(bugos_ui, "vraag_ja") and hasattr(bugos_ui, "vraag_tekst"),
      "D10/D11: de nieuwe hulpjes komen ook uit bugos_ui")

# -------------------------------------------------------------------------------------------- D11 vragen ---
_gezien: list = []
_echt_exec = QDialog.exec


def _nep_exec(antwoord, tekst=None):
    def exec_(self):
        _gezien.append(self)
        if tekst is not None and getattr(self, "veld", None) is not None:
            self.veld.setText(tekst)
        return QDialog.DialogCode.Accepted if antwoord else QDialog.DialogCode.Rejected
    return exec_


QDialog.exec = _nep_exec(True)
klopt(vraag_ja(None, "Remove printer?", "It is gone afterwards.", "Remove") is True, "D11: vraag_ja: 'ja' geeft True")
_d = _gezien[-1]
_knoppen = [w for w in _d.findChildren(Knop)]
klopt(_d.kop.property("rol") == "kop2" and _d.layout().contentsMargins().left() == 24,
      "D11: de vraag heeft een kop en ruime marges, zoals KiesDialoog")
klopt([k.text() for k in _knoppen] == ["Cancel", "Remove"] and _knoppen[1].property("soort") == "hoofd"
      and _knoppen[0].property("soort") == "stil", "D11: rechts 'Annuleren' (stil) en dan de rode knop")
klopt(_d.standaard == "Remove", "D11: Enter kiest gewoon 'ja'")
QDialog.exec = _nep_exec(False)
klopt(vraag_ja(None, "Go back?", "…", "Go back", enter_is_nee=True) is False and _gezien[-1].standaard == "Cancel",
      "D11: enter_is_nee: Enter doet niets (Annuleren), en Annuleren geeft False (U380)")
QDialog.exec = _nep_exec(True, "Bugie")
klopt(vraag_tekst(None, "Your name", "How should BugOS call you?", "Old") == "Bugie",
      "D11: vraag_tekst geeft de getypte tekst")
QDialog.exec = _nep_exec(True)
vraag_tekst(None, "Rename", "New name", "Letter.odt", kies_tot=6)
klopt(_gezien[-1].veld.selectedText() == "Letter", "D11: kies_tot: alleen de naam zonder '.odt' is gekozen")
vraag_tekst(None, "Wi-Fi password", "For Home-5G", wachtwoord=True)
_d = _gezien[-1]
klopt(_d.veld.echoMode() == QLineEdit.EchoMode.Password and _d.oog is not None and not _d.veld.toolTip(),
      "D11: wachtwoord: bolletjes, 'Laten zien' erbij, en het staat nergens in een tip")
QDialog.exec = _nep_exec(False)
klopt(vraag_tekst(None, "Your name", "?", "Bugie") is None, "D11: Annuleren bij vraag_tekst geeft None")
QDialog.exec = _echt_exec


def _druk(d, wie, toets=Qt.Key.Key_Return) -> str:
    """Open de vraag echt, zet de focus op 'wie' (zoals met Tab) en druk op een toets: wat gebeurt er?"""
    def doe():
        w_ = getattr(d, wie)
        w_.setFocus(Qt.FocusReason.TabFocusReason)
        verwerk()
        QTest.keyClick(w_, toets)
    QTimer.singleShot(50, doe)
    QTimer.singleShot(3000, d.reject)    # nooit blijven hangen
    return "ja" if d.exec() == QDialog.DialogCode.Accepted else "nee"


_V = bugos_shell.VraagDialoog
klopt(_druk(_V(None, "Remove printer?", "x", "Remove"), "nee") == "nee",
      "D11: Tab naar 'Annuleren' + Enter = annuleren (de printer blijft)")
klopt(_druk(_V(None, "Remove printer?", "x", "Remove"), "ja") == "ja", "D11: Tab naar 'Verwijderen' + Enter = verwijderen")
klopt(_druk(_V(None, "Go back?", "x", "Go back", enter_is_nee=True), "ja") == "ja",
      "D11: enter_is_nee, Tab naar 'Teruggaan' + Enter = teruggaan (Enter doet de knop waar je op staat)")
klopt(_druk(_V(None, "Go back?", "x", "Go back", enter_is_nee=True), "nee") == "nee",
      "D11: enter_is_nee, Enter op 'Annuleren' = annuleren")
klopt(_druk(_V(None, "Rename", "New name", "Rename", veld=True, waarde="Letter.odt"), "nee") == "nee",
      "D11: vraag_tekst, Tab naar 'Annuleren' + Enter = annuleren (de naam blijft)")
klopt(_druk(_V(None, "Rename", "New name", "Rename", veld=True, waarde="Letter.odt"), "veld") == "ja",
      "D11: vraag_tekst, Enter in het tekstveld = OK")
klopt(_druk(_V(None, "Wi-Fi", "pw", "Connect", veld=True, wachtwoord=True), "oog") == "ja",
      "D11: Enter op 'Laten zien' verstuurt (het is een vinkje, geen eigen knop); spatie zet het om")
_d = _V(None, "Wi-Fi", "pw", "Connect", veld=True, wachtwoord=True)
_d.show()
verwerk()
_d.oog.setFocus()
QTest.keyClick(_d.oog, Qt.Key.Key_Space)
klopt(_d.oog.isChecked() and _d.isVisible(), "D11: spatie op 'Laten zien' laat het wachtwoord zien en sluit de vraag niet")
_d.close()
for _uitleg in ("Sure?", "Your computer restarts with the previous version of BugOS. Your files stay where they are.",
                "A much longer explanation that goes on. " * 6):
    _d = _V(None, "Go back to the previous version?", _uitleg, "Go back", enter_is_nee=True)
    _d.show()
    verwerk()
    _gat = _d.ja.geometry().top() - _d.uitleg.geometry().bottom()
    klopt(_gat <= 24 and _d.uitleg.height() >= _d.uitleg.heightForWidth(_d.uitleg.width()) - 1,
          f"D11: geen lege strook boven de knoppen ({_gat} px) en de uitleg is heel ({len(_uitleg)} tekens)")
    _d.close()

# A long file name has no space in it, and a QLabel breaks between words only: the end of the name (.pdf or .exe) fell off, or
# the window became as wide as the name (B408). So two names that differ only at the end have to give two pictures.
_LONG = "Screenshot_20261222_143015_com.google.android.apps.nexuslauncher_edited_final_version_2_for_mum_and_for_dad"


def _in_window(widget: QWidget, say) -> QWidget:
    w_ = QWidget()
    _column = QVBoxLayout(w_)
    _column.addWidget(widget)
    _column.addStretch(1)
    w_.resize(700, 300)
    w_.show()
    verwerk()
    say(widget)
    return w_


def _toast(name: str) -> QWidget:
    return _in_window(bugos_shell.Melding(), lambda m: m.toon(f"'{name}' goes to the trash", "goed", knop="Undo", actie=lambda: None))


for _where, _make, _wide in (
        ("the title of a question", lambda n: _V(None, f"Delete '{n}'?", "It is gone afterwards.", "Delete"), px(560)),
        ("the text of a question", lambda n: _V(None, "Replace?", f"'{n}' already exists.\n\nThe old file will be gone.", "Replace"), px(560)),
        ("a message with a button", _toast, 700),
        ("a banner", lambda n: _in_window(bugos_widgets.Banner(), lambda b: b.zet(f"'{n}' cannot be opened", "fout")), 700)):
    _pictures = []
    for _end in (".pdf", ".exe"):
        _w408 = _make(_LONG + _end)
        _w408.show()
        verwerk(6)
        _pictures.append(_w408.grab().toImage())
        _w408.close()
    klopt(_pictures[0] != _pictures[1] and _w408.width() <= _wide,
          f"a long name: {_where} shows its end too, in a window of {_w408.width()} (at most {_wide})")
    _lab = next(w for w in _w408.findChildren(QLabel) if _LONG in w.text())
    klopt(_lab.height() == _lab.heightForWidth(_lab.width()), f"a long name: {_where} is as high as its lines")
    _said = QAccessible.queryAccessibleInterface(_lab).text(QAccessible.Text.Name)
    klopt(_said == _lab.text() and _said.replace(_LONG, "").isascii(), f"a long name: the screen reader hears {_where} as it is written")

# What you copy out of a question is the name itself, however you copy it.
_name = "\u062a\u0642\u0631\u064a\u0631_" * 20 + "\U0001f600" * 60 + _LONG + ".pdf"
_text = f"'{_name}' already exists.\n\nThe old file will be gone."
_d = _V(None, "Replace?", _text, "Replace")
_d.show()
verwerk(6)
klopt(_d.uitleg.text() == _text and _d.width() <= px(560), "a long name: Arabic, emoji and Latin letters in one name fit too")
_d.uitleg.setSelection(0, bugos_shell.qt_len(QLabel.text(_d.uitleg)))
_clip = QApplication.clipboard()
for _how in ("Ctrl+C", "the menu"):
    _clip.setText("")
    if _how == "Ctrl+C":
        QTest.keySequence(_d.uitleg, QKeySequence.StandardKey.Copy)
    else:
        QApplication.sendEvent(_d.uitleg, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(5, 5), _d.uitleg.mapToGlobal(QPoint(5, 5))))
        _menu = QApplication.activePopupWidget()
        next(a for a in _menu.actions() if "Copy" in a.text().replace("&", "")).trigger()
        _menu.close()
    verwerk()
    klopt(_clip.text() == _text, f"a long name: {_how} copies the text as it is ({len(_clip.text())} of {len(_text)} characters)")
_d.close()
# A name that fits on a line of its own goes to the next line whole.
_d = _V(None, "Replace?", "This file is there already, do you want to replace " + "x" * 50 + "?", "Replace")
_d.show()
verwerk(6)
klopt(QLabel.text(_d.uitleg) == _d.uitleg.text(), "a long name: a name that fits on one line is not broken")
_d.close()

# ----------------------------------------------------------------------------- op het scherm (helper) ---
_scherm = QApplication.primaryScreen()
_vrij = bugos_ui.vrije_ruimte(_scherm)
klopt(_vrij is not None and (_scherm.availableGeometry() != _scherm.geometry()
                            or _vrij.height() == _scherm.geometry().height() - bugos_ui.TAAKBALK),
      "R02: zegt het scherm niet waar de taakbalk is (Wayland), dan gaat die er zelf af (48 px)")
(_b2, _h2), _min = bugos_ui.schermmaat((5000, 5000), (5000, 5000))
klopt(_b2 <= _vrij.width() and _h2 <= _vrij.height() - bugos_ui.TITELBALK and _min == (_b2, _h2),
      "R02/R09: een te groot venster wordt zo groot als er vrij is, met ruimte voor de titelbalk")
_groot = QWidget()
_groot.resize(4000, 3000)
bugos_ui.pas_in_scherm(_groot)
klopt(_groot.width() <= _vrij.width() and _groot.height() <= _vrij.height() - bugos_ui.TITELBALK,
      "R02: pas_in_scherm (in uitvoeren) maakt ook Welkom, Hulp en Back-up passend")
_klein = QWidget()
_klein.resize(300, 200)
bugos_ui.pas_in_scherm(_klein)
klopt(_klein.size() == QSize(300, 200), "R02: een venster dat past, blijft zoals het is")

# ------------------------------------------------------------------------------- Instellingen zelf ---
lader = importlib.machinery.SourceFileLoader("bugos_settings_layout", str(BIN / "bugos-settings"))
spec = importlib.util.spec_from_loader("bugos_settings_layout", lader)
inst = importlib.util.module_from_spec(spec)
sys.modules["bugos_settings_layout"] = inst
lader.exec_module(inst)
w = inst.Instellingen()
w.show()
verwerk()
klopt(w.height() <= _vrij.height() - bugos_ui.TITELBALK, f"R09: Instellingen laat ruimte voor zijn titelbalk ({w.height()})")
# 2026-12: the pages of a section are sub-pages in the sidebar, not tabs at the top of the page. Every page is a page
# of the window itself, with its own title, and nothing in the window is a segmented choice between pages.
klopt(not hasattr(inst, "GroepPagina") and all(isinstance(w.stapel.widget(i), inst.Blad) for i in range(w.stapel.count())),
      "sub-pages: every page is a page of the window itself (no group page with tabs at the top)")
w.ga_naar("scherm")
verwerk()
_sch = w.paginas["scherm"]
klopt(_sch.titel is not None and _sch.titel.isVisible() and _sch.titel.text() == _sch.naam(),
      f"sub-pages: a sub-page shows its own title ({_sch.titel.text() if _sch.titel is not None else None!r})")
# The rows: a sub-page row is a little lower than a section row, and its text starts where the text of its section
# starts (indented under the icon of the section).
_nav = w.nav
_rij_sectie = next(_r for _r in range(_nav.count()) if _nav.sleutel(_r) == "beeld")
_rij_deel = next(_r for _r in range(_nav.count()) if _nav.sleutel(_r) == "uiterlijk")
_vr_s, _vr_d = _nav.visualItemRect(_nav.item(_rij_sectie)), _nav.visualItemRect(_nav.item(_rij_deel))
klopt(_vr_d.height() < _vr_s.height() and _vr_d.top() > _vr_s.bottom() and _vr_d.left() == _vr_s.left(),
      f"sub-pages: a sub-page row is lower than its section ({_vr_d.height()} < {_vr_s.height()}) and right under it")
_beeld = w.grab().toImage()


def _tekst_begin(vr: QRect) -> int:
    """The x of the first dark (light, in dark) pixel of a sidebar row: where its icon or text starts."""
    _y0 = _nav.viewport().mapTo(w, vr.topLeft()).y()
    _x0 = _nav.viewport().mapTo(w, vr.topLeft()).x()
    _achter = QColor(K["achter"]).lightness()
    for _x in range(_x0, _x0 + vr.width()):
        if any(abs(_beeld.pixelColor(_x, _y).lightness() - _achter) > 60 for _y in range(_y0 + 4, _y0 + vr.height() - 4)):
            return _x
    return -1


_ic = _nav.iconSize().width()
klopt(_tekst_begin(_vr_d) >= _tekst_begin(_vr_s) + 12,
      f"sub-pages: a sub-page starts with its own icon, indented from the icon of its section "
      f"({_tekst_begin(_vr_d)} > {_tekst_begin(_vr_s)} + {_ic})")
# B-13: zoek 'printer' en klik het resultaat: dan is Printers open (vroeger: alleen het gekozen tabje zag er gekozen
# uit; nu de rij in de zijbalk).
w.ga_naar("start")
w.activateWindow()
verwerk()
if QApplication.activeWindow() is not w and hasattr(QApplication, "setActiveWindow"):
    QApplication.setActiveWindow(w)    # zonder scherm (offscreen) wordt een venster niet vanzelf actief
    verwerk()
klopt(QApplication.activeWindow() is w, "B-13: het venster is actief (anders kan de test de focus niet zien)")
w.zoekveld.setText("printer")
verwerk()
_resultaat = next((r for r in w.paginas["start"].zoek_kaart.findChildren(Rij) if r.isVisible()
                   and r.titel.text() == w.paginas["printers"].naam()), None)
klopt(_resultaat is not None, "B-13: zoeken op 'printer' vindt Printers")
if _resultaat is not None:
    if hasattr(QApplication, "setActiveWindow"):
        QApplication.setActiveWindow(w)   # (offscreen: nog een keer, het zoeken kan het actief-zijn kwijtraken)
    _resultaat.setFocus(Qt.FocusReason.MouseFocusReason)
    verwerk()
    _resultaat.geklikt.emit()
    verwerk()
    klopt(w.huidige() == "printers" and _nav.sleutel(_nav.currentRow()) == "printers"
          and _nav.zichtbare_delen() == ["bluetooth", "telefoon", "nearby", "printers", "muis", "toetsenbord", "shortcuts",
                                     "controllers", "headset", "lighting"],
          f"B-13: the search result opens Devices > Printers in the sidebar ({w.huidige()}, {_nav.zichtbare_delen()})")
w.zoekveld.setText("")
verwerk()
# B-15: de groene melding ('Klaar…') zweeft bovenaan over de pagina: de knoppen eronder blijven op hun plek als hij
# verschijnt en weer verdwijnt (eerst schoof alles ~60 px omlaag, en viel een klik op '100%' naast de knop).
w.ga_naar("scherm")
from PySide6.QtCore import QThreadPool as _Pool15  # noqa: E402

_Pool15.globalInstance().waitForDone(5000)   # eerst wat de pagina leest (dat verandert de uitleg bovenaan)
verwerk(5)
_sch = w.paginas["scherm"]
_k100 = _sch.grootte.knoppen[1.0]
# Op een vaste maat waarop de pagina stil ligt. (Op sommige maten, bijv. 840 x 700, schommelt de pagina Scherm zelf al:
# de schuifbalk gaat aan en uit en de regels springen. Dat is ouder dan deze test en staat los van de melding.)
_maat15, _min15 = w.size(), w.minimumSize()
w.setMinimumSize(0, 0)
w.resize(900, 552)
verwerk(10)
_voor = _k100.mapTo(w, QPoint(0, 0))
_sch.melding.toon("Done. Some programs only change after you open them again.", "goed")
verwerk()
_tijdens = _k100.mapTo(w, QPoint(0, 0))
# The page is a page of its own (a sub-page in the sidebar): the message floats over its title, above the first card.
_mg = QRect(_sch.melding.mapTo(_sch, QPoint(0, 0)), _sch.melding.size())
_eerste_kaart = min(g.mapTo(_sch, QPoint(0, 0)).y() for g in _sch.findChildren(Groep) if g.isVisible())
klopt(_sch.melding.isVisible() and _voor == _tijdens,
      f"B-15: de melding verschijnt en de knop '100%' blijft op zijn plek ({_voor.y()} -> {_tijdens.y()})")
klopt(_sch.melding.parentWidget() is _sch and _mg.top() >= 0 and _mg.bottom() < _eerste_kaart and _mg.width() > 300,
      f"B-15: the message lies over the page title, above the first card ({_mg.getRect()}, card at y={_eerste_kaart})")
_sch.melding.hide()
verwerk()
klopt(_k100.mapTo(w, QPoint(0, 0)) == _voor, "B-15: de melding verdwijnt en de knop '100%' blijft op zijn plek")
# En de pagina schommelt niet: op 840 x 700 ging de schuifbalk steeds aan en uit en sprongen de regels (de regel
# 'Draaien' ging onder en naast de tekst). Nu gaat een Rij pas weer naast elkaar met wat ruimte over (RIJ_SPELING).
_schommel = []
for _breed in range(800, 904, 8):
    w.resize(_breed, 700)
    verwerk(3)
    _ys = []
    for _ in range(6):
        verwerk(3)
        _ys.append(_k100.mapTo(w, QPoint(0, 0)).y())
    if len(set(_ys[2:])) > 1:
        _schommel.append(f"{_breed}: {_ys}")
klopt(not _schommel, "Scherm schommelt niet (schuifbalk aan/uit) bij 800-900 x 700"
      + "".join(f"\n        {x}" for x in _schommel))
w.setMinimumSize(_min15)
w.resize(_maat15)
verwerk()
# B-02: Kolommen (Start: vier snelle schuifjes, Energie: drie kaarten). Breed: alles naast elkaar; smal: 4 -> 2 -> 1,
# nooit 3 + 1; een verborgen kaart laat geen gat achter.
_kol = inst.Kolommen(12)
_kaartjes = []
for _i in range(4):
    _kj = QWidget()
    _kj.setMinimumWidth(120)
    _kaartjes.append(_kol.voeg(_kj))
_kol.show()
for _breed, _verwacht in ((600, 4), (500, 2), (260, 2), (200, 1)):
    _kol.resize(_breed, 300)
    verwerk()
    klopt(_kol.kolommen == _verwacht, f"B-02: Kolommen met vier kaarten op {_breed} px: {_verwacht} naast elkaar "
                                      f"({_kol.kolommen})")
_kol.resize(600, 300)
_kaartjes[1].hide()
verwerk()
klopt(_kol.kolommen == 3 and _kaartjes[2].x() < _kaartjes[3].x() and _kaartjes[0].x() < _kaartjes[2].x(),
      "B-02: een verborgen kaart (geen wifi) laat geen gat achter: de andere drie schuiven op")
klopt(_kol.minimumSizeHint().width() == 120, "B-02: Kolommen wordt zo smal als de breedste kaart (dan onder elkaar)")
_kol.hide()
# B718: with 11 or 13 cards (Taskbar) they all stood under each other, because a row was not full.
_rows718 = {}
for _n in (3, 4, 5, 11, 13):
    _long = inst.Kolommen(12)
    for _i in range(_n):
        _kj = QWidget()
        _kj.setMinimumWidth(120)
        _long.voeg(_kj)
    _long.show()
    for _breed in (260, 400, 530):
        _long.resize(_breed, 300)
        verwerk()
        _rows718.setdefault(_n, []).append(_long.kolommen)
    _long.hide()
klopt(_rows718 == {3: [2, 3, 3], 4: [2, 2, 4], 5: [2, 3, 3], 11: [2, 3, 4], 13: [2, 3, 4]},
      f"B718: a long list of cards has as many next to each other as fit, and never one alone under one row ({_rows718})")
# B-02: een rij keuzes loopt door naar een tweede regel in plaats van de pagina breder te maken.
_kz = Keuzes([(1, "5 min"), (2, "10 min"), (3, "30 min"), (4, "1 hour"), (0, "Never")])
klopt(isinstance(_kz.layout(), inst.Doorloop) and _kz.minimumSizeHint().width() < _kz.sizeHint().width() // 2
      and _kz.heightForWidth(_kz.minimumSizeHint().width()) > _kz.heightForWidth(_kz.sizeHint().width()),
      "B-02: Keuzes zijn smaller te maken dan alles naast elkaar (dan meer regels)")
w.ga_naar("wifi")
verwerk()
_enkel = w.paginas["wifi"].titel.mapTo(w, QPoint(0, 0)).y()
w.ga_naar("bluetooth")
verwerk()
_groep = w.paginas["bluetooth"].titel.mapTo(w, QPoint(0, 0)).y()
klopt(_groep == _enkel, f"D12: a sub-page has its title just as high as a page on its own ({_enkel} -> {_groep})")
# D01 in het echt: wifi heeft een verborgen regel 'Kabel'
w.ga_naar("wifi")
verwerk()
_wifi = w.paginas["wifi"]
for _g in _wifi.findChildren(Groep):
    for _i in range(_g.lay.count()):
        _x = _g.lay.itemAt(_i).widget()
        if _x is not None and _x.objectName() == "lijn" and not _x.isHidden():
            _na = _g.lay.itemAt(_i + 1).widget() if _i + 1 < _g.lay.count() else None
            klopt(_na is not None and not _na.isHidden(), "D01: op Wifi staat geen lijntje boven een verborgen regel")
# D07: Over deze computer
w.ga_naar("over")
verwerk()
_over = w.paginas["over"]
klopt(len(_over.info) == 6 and _over.info[0][1] == "44.20261110" and "fc44" in _over.info[-1][1],
      "D07: de voorbeeldstand toont zes geloofwaardige regels (niet de computer waarop de test draait)")
_rijen = [x for x in _over.findChildren(QWidget, "info") if x.isVisible()]
_waarden = [x.findChildren(QLabel)[1] for x in _rijen]
klopt(_rijen and all(lab.width() > 300 and lab.height() < 30 for lab in _waarden),
      "D07: een waarde krijgt de vrije breedte en past op één regel")
# D08: Engelse voorbeeldnamen
import bugos_config as bi  # noqa: E402

bi._VB["aanwijzers"] = None
klopt(bi.aanwijzers()[0].naam == "Logitech mouse", "D08: de voorbeeldmuis heeft een Engelse naam op een Engels scherm")
# D11 in Instellingen: 'Terug naar de vorige versie' is de BugOS-vraag (Enter = Annuleren)
QDialog.exec = _nep_exec(False)
_gestart: list = []
_up = w.paginas["updates"]
_oud = _up.updates
_up.updates = lambda wat: _gestart.append(wat)
_up.vraag_terug()
klopt(isinstance(_gezien[-1], bugos_shell.VraagDialoog) and _gezien[-1].standaard == "Cancel" and not _gestart,
      "D11: 'Terug naar de vorige versie?' is de gedeelde vraag; Enter doet niets")
_up.updates = _oud
QDialog.exec = _echt_exec

# D05: Uiterlijk. Drie plaatjes van 176 x 99 met 'Eigen foto kiezen' ernaast pasten niet (de pagina schoof opzij,
# de knop werd afgeknipt). Nu: plaatjes van 144 x 81 in een Doorloop, de knop op een eigen regel eronder. Of het
# echt past, ziet T-FIT hieronder (elke schaal); hier staat de opbouw vast, ook voor wat T-FIT niet draait (150 %
# met grote letters: dan is er naast de zijbalk maar 391 px vrij).
w.ga_naar("uiterlijk")
verwerk()
_ui = w.paginas["uiterlijk"]
# getattr: is de opbouw ooit anders, dan een gewone FOUT (en loopt de rest van de test door) in plaats van een crash.
_plaatjes, _eigen = getattr(_ui, "plaatjes", None), getattr(_ui, "eigen", None)
_alles = [_plaatjes.itemAt(_i).widget() for _i in range(_plaatjes.count())] if _plaatjes is not None else []
_pl = [k for k in _alles if k.objectName() == "plaatje"]
_plus = getattr(_ui, "plus", None)
klopt(isinstance(_plaatjes, inst.Doorloop) and len(_pl) == 3 and all(k.iconSize() == QSize(144, 81) for k in _pl)
      and _alles[-1:] == [_plus],
      f"D05: Appearance: {len(_pl)} pictures of 144 x 81 and the dashed '+' tile last, in a Doorloop")
klopt(bool(_pl) and _eigen is not None and _eigen.height() >= 32 and not _eigen.icon().isNull()
      and _eigen.mapTo(_ui, QPoint(0, 0)).y() < _pl[0].mapTo(_ui, QPoint(0, 0)).y()
      and _eigen.width() >= _eigen.sizeHint().width(),
      "D05 / step 7: 'Choose a photo' is a button with an icon above the pictures, with its whole width")
if isinstance(_plaatjes, inst.Doorloop) and _pl:
    # De Doorloop zelf, op een vaste breedte (hoe breed de pagina hier is, hangt af van het scherm van de test).
    _plek = _plaatjes.geometry()     # waar de plaatjes nu echt liggen: straks weer terug
    for _breed, _regels in ((600, 1), (391, 2)):
        _plaatjes.setGeometry(QRect(_plek.x(), _plek.y(), _breed, _plaatjes.heightForWidth(_breed)))
        klopt(len({k.y() for k in _pl}) == _regels and all(k.geometry().right() < _plek.x() + _breed for k in _pl),
              f"D05: {_breed} px breed: de plaatjes staan op {_regels} regel(s) en niets steekt rechts uit")
    _plaatjes.setGeometry(_plek)
# The theme pictures: at most 264 px; with little room they share the line (their minimum never won).
klopt(all(k.maximumWidth() == px(264) for k in _ui.thema.values()) and len(_ui.thema) == 2
      and not hasattr(_ui, "thema_auto"),
      "D05: the theme pictures are not wider than 264 px; only Light and Dark, no greyed-out 'coming later' tile")

# T-ALIGN: op elke pagina beginnen de kaarten (en keuzekaarten) links op dezelfde lijn als de titel. Kaarten naast
# elkaar (Energie: drie profielen) tellen per regel: de linkse moet op de lijn staan (D06: 9 px ingesprongen).
from bugos_ui import KeuzeKaart as _KK  # noqa: E402

BEKEND_UITLIJNING: dict = {}   # nu leeg: D06 (Energie) is opgelost
_uitlijning_gezien: set[str] = set()   # welke bekende meldingen er deze keer echt waren
_scheef = []
for _klasse in inst.PAGINAS:
    w.ga_naar(_klasse.sleutel)
    verwerk()
    _blad = w.paginas[_klasse.sleutel]
    _binnen = _blad.widget()
    if _blad.titel is None:
        continue
    # (In a group the page title is hidden: the group header has it, with the same margin. Then the explanation line,
    # or on Start (no title at all) the left margin of the page.)
    _ref = next((x for x in (_blad.titel, _blad.sub) if x is not None and x.isVisible()), None)
    _x0 = _ref.mapTo(_binnen, QPoint(0, 0)).x() if _ref is not None else _blad.lay.contentsMargins().left()
    _regels: dict[int, int] = {}
    for _k in _binnen.findChildren(QWidget):
        if not _k.isVisible() or not (_k.property("kaart") or isinstance(_k, _KK)):
            continue
        _ouder, _genest = _k.parentWidget(), False
        while _ouder is not None and _ouder is not _binnen:
            if _ouder.property("kaart") or isinstance(_ouder, _KK):
                _genest = True     # een kaart in een kaart: die volgt de buitenste
                break
            _ouder = _ouder.parentWidget()
        if _genest:
            continue
        _p = _k.mapTo(_binnen, QPoint(0, 0))
        _regels[_p.y()] = min(_regels.get(_p.y(), 10 ** 6), _p.x())
    _fout = sorted({_x for _x in _regels.values() if abs(_x - _x0) > 1})
    if _fout:
        _melding = f"{_klasse.sleutel}: titel op x={_x0}, kaarten op x={_fout}"
        if _melding in BEKEND_UITLIJNING:
            print(f"BEKEND T-ALIGN {_melding}  <- {BEKEND_UITLIJNING[_melding]}")
            _uitlijning_gezien.add(_melding)
        else:
            _scheef.append(_melding)
klopt(not _scheef, "T-ALIGN: op elke pagina beginnen de kaarten op dezelfde lijn als de titel"
      + "".join(f"\n        {x}" for x in _scheef))
for _melding, _reden in BEKEND_UITLIJNING.items():
    if _melding not in _uitlijning_gezien:   # geen fout: wel een teken dat de regel weg mag
        print(f"OPGELOST? BEKEND_UITLIJNING {_melding!r} kwam niet meer voor: haal hem weg  <- {_reden}")

w.close()
verwerk()

# ------------------------------------------------------------------------- past elk venster? (T-FIT) ---
for _naam, _problemen, _klaar in schermtest():
    # The 'tasks' rounds build only Task Manager; the others all seven apps (Troubleshoot, once its own app, is a page
    # of Settings).
    klopt(len(_klaar) == (1 if "tasks" in _naam else 7),
          f"T-FIT {_naam}: alle apps van deze ronde zijn gebouwd en bekeken ({', '.join(_klaar)})")
    _echt = []
    for _p in _problemen:
        _reden = bekend(_p, _naam)
        if _reden:
            print(f"BEKEND {_p}  <- {_reden}")
        else:
            _echt.append(_p)
    klopt(not _echt, f"T-FIT {_naam}: op 1280x800 past alles: geen venster te groot (taakbalk {TAAKBALK_ECHT} px, "
                     f"titelbalk {TITELBALK_ECHT} px), niets schuift opzij, niets afgeknipt, de hoofdknop in beeld"
                     + "".join(f"\n        {x}" for x in _echt[:25]))
# Een bekende regel die in geen enkele ronde meer voorkwam, is opgelost: geen fout, maar hij mag uit BEKEND (anders
# zou hij later stilletjes hetzelfde probleem weer toestaan).
for _i, _b in enumerate(BEKEND):
    if _i not in BEKEND_GEZIEN:
        print(f"OPGELOST? BEKEND {_b[1]} {_b[2]} {_b[3]!r} kwam in geen enkele ronde meer voor: haal hem weg  "
              f"<- {_b[5]}")

# ----------------------------------------------------------- Engels scherm, geen Nederlandse woorden (T-NL) ---
# Taalgestuurd (review R04): elke zichtbare tekst van Instellingen en Taakbeheer, in het Engels én in het
# Nederlands. Wat in beide talen precies hetzelfde is en uit meer dan één woord bestaat, is vergeten te vertalen.
# Namen en merken mogen (ZELFDE_MAG); wat andere pakketten nog vertalen, wordt gemeld (NL_BEKEND).
_talen = {}
for _taal in ("en_US.UTF-8", "nl_NL.UTF-8"):
    _talen[_taal[:2]] = {tuple(r.split(" ", 3)[1:]) for r in kind("1", "--teksten", taal=_taal)
                         if r.startswith("TEKST ") and len(r.split(" ", 3)) == 4}
klopt(len(_talen["en"]) > 300 and len(_talen["nl"]) > 300,
      f"T-NL: Instellingen en Taakbeheer gaven hun teksten in beide talen ({len(_talen['en'])}/{len(_talen['nl'])})")
_nl_tekst = {x[2] for x in _talen["nl"]}
_verdacht = []
for _app, _staat, _tekst in sorted(_talen["en"]):
    if _tekst in NL_BEKEND:
        print(f"BEKEND T-NL {_app} {_staat} {_tekst!r}  <- {NL_BEKEND[_tekst]}")
        continue
    if _tekst not in _nl_tekst or " " not in _tekst or sum(c.isalpha() for c in _tekst) < 4 \
            or _tekst.startswith("BugOS ") or any(x in _tekst for x in ZELFDE_MAG):
        continue        # één woord (een naam als 'Firefox') of een getal is vaak in beide talen hetzelfde
    _verdacht.append(f"{_app} {_staat} {_tekst!r}")
klopt(not _verdacht, "T-NL: op een Engels scherm staat niets wat in het Nederlands precies hetzelfde is (vergeten te "
                     "vertalen)" + "".join(f"\n        {x}" for x in _verdacht[:30]))
for _tekst, _reden in NL_BEKEND.items():
    if not any(x[2] == _tekst for x in _talen["en"]):   # geen fout: wel een teken dat de regel weg mag
        print(f"OPGELOST? NL_BEKEND {_tekst!r} staat niet meer op het Engelse scherm: haal hem weg  <- {_reden}")
# D08 (netwerk en printers): de namen uit de voorbeeldstand (voor foto's en tests) staan in het Engels op het Engelse
# scherm. De vergelijking hierboven slaat losse woorden ('Buren', 'Muis') en namen met een merk ('Canon PIXMA (boven)')
# over, dus hier precies: (pagina, Nederlands, Engels). Het Engels moet op zijn pagina staan (anders keek de test niet
# naar die namen), het Nederlands nergens op het Engelse scherm.
D08_VOORBEELD = [
    ("wifi", "Buren", "Neighbours"),                                    # bugos_config_netwerk.py: netwerken()
    ("wifi", "Bibliotheek gratis", "Library free Wi-Fi"),
    ("bluetooth", "Muis", "Mouse"),                                     # bugos_config_netwerk.py: bt_apparaten()
    ("bluetooth", "Telefoon", "Phone"),
    ("printers", "Canon PIXMA (boven)", "Canon PIXMA (upstairs)"),      # bugos_config_meldingen.py: printers()
    # bugos_config_meldingen.py: _VB_APPS. The page shows, per kind of file, only what opens it now: since BugOS has
    # its own apps, those are Photos, Music, Videos, PDF reader, Archives and Text editor.
    ("programmas", "Foto's", "Photos"),
    ("programmas", "Muziek", "Music"),
    ("programmas", "Video's", "Videos"),
    ("programmas", "PDF-lezer", "PDF reader"),
    ("programmas", "Uitpakken", "Archives"),
    ("programmas", "Teksteditor", "Text editor"),   # tekstbestanden (A-14)
]
_d08 = [f"{_pagina}: {_nl!r} -> {_en!r}" for _pagina, _nl, _en in D08_VOORBEELD
        if ("settings", _pagina, _en) not in _talen["en"] or any(x[2] == _nl for x in _talen["en"])]
klopt(not _d08, "D08: wifi, bluetooth, printers en programma's tonen hun voorbeeldnamen in het Engels op een Engels "
                "scherm" + "".join(f"\n        {x}" for x in _d08))
klopt(any(x[2].startswith("Logitech mouse") for x in _talen["en"]),
      "D08: de voorbeeldmuis heet 'Logitech mouse' op het Engelse scherm")

# The focus ring of the red main button (2026-12): a red ring with a gap around it when you Tab to it, nothing after a
# mouse click (a border right on the red was a dark line in the light theme, and it also stayed after every click).
from PySide6.QtWidgets import QHBoxLayout  # noqa: E402

_fw = QWidget()
_fl = QHBoxLayout(_fw)
_fl.setContentsMargins(20, 20, 20, 20)
_fveld = QLineEdit()
_fl.addWidget(_fveld)
_fknop = QPushButton("Installeren")
_fknop.setProperty("soort", "hoofd")
_fknop.setMinimumHeight(32)
bugos_ui.focus_ring_volgen(_fknop)   # (a Knop does this itself)
_fl.addWidget(_fknop)
_fw.show()
_fveld.setFocus()
verwerk()
QTest.keyClick(_fveld, Qt.Key.Key_Tab)
verwerk()


def _ring():
    return next((r for r in _fw.findChildren(bugos_ui.FocusRing) if r.isVisible()), None)


_r = _ring()
_beeld = _fw.grab().toImage()
_g = _fknop.geometry()
_rand = _beeld.pixelColor(_g.center().x(), _g.top() - 3)     # on the ring: 3 px above the button
_gat = _beeld.pixelColor(_g.center().x(), _g.top() - 1)      # the gap between ring and button
klopt(QApplication.focusWidget() is _fknop and _r is not None and _r.geometry() == _g.adjusted(-5, -5, 5, 5)
      and abs(_rand.red() - QColor(K["accent"]).red()) < 40 and _rand.green() < 120
      and _gat.name() != _rand.name(),
      f"focus ring: Tab to the red button: a red ring 2 px outside it, with a gap ({_rand.name()}, {_gat.name()})")
QTest.keyClick(_fknop, Qt.Key.Key_Backtab)
verwerk()
klopt(_ring() is None, "focus ring: gone when the focus leaves the button")
QTest.mouseClick(_fknop, Qt.MouseButton.LeftButton)
verwerk()
klopt(QApplication.focusWidget() is _fknop and _ring() is None, "focus ring: not after a mouse click")
QTest.keyClick(_fknop, Qt.Key.Key_Backtab)
QTest.keyClick(_fveld, Qt.Key.Key_Tab)
verwerk()
_fknop.deleteLater()   # the button goes while it has the ring: no crash afterwards
verwerk()
QTest.keyClick(_fveld, Qt.Key.Key_A)
verwerk()
klopt(_fveld.text() == "a", "focus ring: a button that is removed with its ring does not break the app")
# The ring watches the buttons themselves, not every event of the app (that cost Task Manager 30 ms a second).
import shiboken6  # noqa: E402
if shiboken6.isValid(_fknop):
    _fknop.hide()   # (deleteLater above may not have run yet)
_fk2 = bugos_ui.Knop("Later rood", "rand")
_fl.addWidget(_fk2)
_fk2.setProperty("soort", "hoofd")   # (the Store turns 'Open' into 'Install' like this)
_los = QPushButton("Los")
_los.setProperty("soort", "hoofd")
_fl.addWidget(_los)
verwerk()
_fveld.setFocus()
verwerk()
QTest.keyClick(_fveld, Qt.Key.Key_Tab)
verwerk()
klopt(QApplication.focusWidget() is _fk2 and _ring() is not None,
      "focus ring: a Knop that becomes a main button later gets the ring too")
QTest.keyClick(_fk2, Qt.Key.Key_Tab)
verwerk()
klopt(QApplication.focusWidget() is _los and _los.property("ring") is True,
      "focus ring: a plain main button (not a Knop) gets ring=true from the keyboard too")
QTest.keyClick(_los, Qt.Key.Key_Backtab)
QTest.keyClick(_fk2, Qt.Key.Key_Tab)
verwerk()
klopt(QApplication.focusWidget() is _los and _ring() is not None, "focus ring: ... and has the ring the next time")
_filters = [f for f in QApplication.instance().findChildren(QObject) if type(f).__name__ == "_FocusRingWacht"]
klopt(len(_filters) == 1, f"focus ring: one watcher for the whole app ({len(_filters)})")
_fw.close()

# B400: the ring stays whole when the control fills its own box, moves along with a page that scrolls, and also shows on
# a switch that is on and a card that is chosen (they have the accent colour themselves).
_bw = QWidget()
_bw.resize(420, 300)
_bl = QVBoxLayout(_bw)
_bl.setContentsMargins(20, 20, 20, 20)
_tight = QWidget()
_tl = QHBoxLayout(_tight)
_tl.setContentsMargins(0, 0, 0, 0)
_tk = bugos_ui.Knop("Stop", "hoofd")
_tl.addWidget(_tk)
_bl.addWidget(_tight)
_page = bugos_shell.Pagina()
_pin = QWidget()
_pl = QVBoxLayout(_pin)
_on = bugos_ui.Schuif(True)
_on.setAccessibleName("On")
_pl.addWidget(_on)
_card = bugos_ui.KeuzeKaart(QLabel("Card"))
_card.setChecked(True)
_pl.addWidget(_card)
_far = QLabel("x")
_far.setFixedHeight(600)
_pl.addWidget(_far)
_page.setWidget(_pin)
_bl.addWidget(_page)
_bw.show()
_bw.activateWindow()
verwerk()


def _around(w: QWidget) -> tuple[bool, str]:
    """Is there a whole ring in the accent colour around this control, 2 px outside it (left, right, top and bottom)?"""
    p = w.mapTo(_bw, QPoint(0, 0))
    im = _bw.grab().toImage()
    mx, my = p.x() + w.width() // 2, p.y() + w.height() // 2
    spots = [(p.x() - 3, my), (p.x() + w.width() + 2, my), (mx, p.y() - 3), (mx, p.y() + w.height() + 2)]
    colours = [im.pixelColor(*s) for s in spots]
    want = QColor(K["accent"])
    return all(abs(c.red() - want.red()) + abs(c.green() - want.green()) + abs(c.blue() - want.blue()) < 60
               for c in colours), " ".join(c.name() for c in colours)


_tk.clearFocus()   # (the window gave it the focus when it opened)
_tk.setFocus(Qt.FocusReason.ShortcutFocusReason)
verwerk()
klopt(*(lambda r: (r[0], f"focus ring: a button that fills its own box has the whole ring ({r[1]})"))(_around(_tk)))
_seen = []
for _w, _what in ((_on, "a switch that is on"), (_card, "a chosen card")):
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    verwerk()
    _seen.append(type(QApplication.focusWidget()).__name__)
    klopt(*(lambda r: (QApplication.focusWidget() is _w and r[0],
                       f"focus ring: {_what} shows it too, around itself ({_seen[-1]}: {r[1]})"))(_around(_w)))
_page.verticalScrollBar().setValue(10)
verwerk()
klopt(*(lambda r: (r[0], f"focus ring: it moves along when the page scrolls ({r[1]})"))(_around(_card)))
_bw.close()

# Only keyboard focus shows a ring (docs/BRAND.md): not when a window opens and Qt gives its first button the focus,
# not after setFocus() in code, not after a click; a text field always shows that you type in it.
_gw = QWidget()
_gl = QHBoxLayout(_gw)
_g1 = bugos_ui.Knop("First")
_g2 = bugos_ui.Knop("Second", "rand")
_gh = bugos_ui.Knop("Main", "hoofd")
_gl.addWidget(_g1)
_gl.addWidget(_g2)
_gl.addWidget(_gh)
_gw.show()
_gw.activateWindow()
verwerk()
_eerste = QApplication.focusWidget()
klopt(_eerste is not None and _eerste.property("ring") is not True and _ring() is None,
      f"focus ring: none on the first button when a window opens ({type(_eerste).__name__})")
_gh.setFocus()
verwerk()
klopt(_gh.property("ring") is not True and not [r for r in _gw.findChildren(bugos_ui.FocusRing) if r.isVisible()],
      "focus ring: none after setFocus() in code, also not on the red button")
QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab)
verwerk()
klopt(QApplication.focusWidget() is _g2 and _g2.property("ring") is True and _gh.property("ring") is not True,
      "focus ring: Shift+Tab moves the ring (ring=true on the new button, off the old one)")
def _is_accent(colour) -> bool:
    return abs(colour.red() - QColor(K["accent"]).red()) < 40 and colour.green() < 120


# (around the button with an outline: a ring in the place of its outline hardly shows)
_kleur = _gw.grab().toImage().pixelColor(_g2.geometry().center().x(), _g2.geometry().top() - 3)
klopt(_is_accent(_kleur), f"focus ring: the button with an outline and ring=true has a red ring around it ({_kleur.name()})")
QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab)
verwerk()
_kleur = _gw.grab().toImage().pixelColor(_g1.geometry().center().x(), _g1.geometry().top() + 1)
klopt(QApplication.focusWidget() is _g1 and _is_accent(_kleur),
      f"focus ring: the ordinary button with ring=true has a red edge ({_kleur.name()})")
QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
verwerk()
QTest.mouseClick(_g1, Qt.MouseButton.LeftButton)
verwerk()
klopt(QApplication.focusWidget() is _g1 and _g1.property("ring") is not True and _g2.property("ring") is not True,
      "focus ring: a click takes the ring away and gives none")
_gw.close()

# B695: after a menu, a drop-down list or a question that you used with the keyboard, you are back where you were: the ring is
# there again. Qt clears its mark when the focus comes back by itself, so you did not see where you were until the next Tab.
_mw = QWidget()
_ml = QVBoxLayout(_mw)
_m_first, _m_open, _m_ask = bugos_ui.Knop("First"), bugos_ui.Knop("More", "hoofd"), bugos_ui.Knop("Ask")
_m_drop, _m_list, _m_menu = QComboBox(), QListWidget(), QMenu(_mw)
_m_drop.addItems(["One", "Two", "Three"])
_m_list.addItems(["One", "Two", "Three"])
_m_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
for _w in (_m_first, _m_open, _m_drop, _m_list, _m_ask):
    _ml.addWidget(_w)
for _name in ("A", "B", "C"):
    _m_menu.addAction(_name)


def _question() -> None:
    dialog = QDialog(_mw)
    inside = QHBoxLayout(dialog)
    for name in ("Yes", "No"):
        button = bugos_ui.Knop(name)
        button.clicked.connect(dialog.accept)
        inside.addWidget(button)
    dialog.exec()


_m_open.clicked.connect(lambda: _m_menu.exec(_m_open.mapToGlobal(QPoint(0, 40))))
_m_list.customContextMenuRequested.connect(lambda at: _m_menu.exec(_m_list.viewport().mapToGlobal(at)))
_m_ask.clicked.connect(_question)
_mw.show()
_mw.activateWindow()
verwerk()


def _after(w: QWidget, how: str, *keys) -> tuple[bool, bool]:
    """Open what this control opens, and press these keys in there. (Were you in there and are you back, has the control the ring
    then?)"""
    inside = []

    def press() -> None:
        for key in keys:
            on = QApplication.activePopupWidget() or QApplication.activeModalWidget()
            inside.append(on is not None)
            QTest.keyClick(on and on.focusWidget() or on or w, key)

    QTimer.singleShot(50, press)
    if how == "menu key":
        QApplication.sendEvent(w, QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, QPoint(5, 5), w.mapToGlobal(QPoint(5, 5))))
    elif how == "mouse":
        QTest.mouseClick(w, Qt.MouseButton.LeftButton)
    else:
        QTest.keyClick(w, Qt.Key.Key_Space)
    QTest.qWait(150)
    if not _mw.isActiveWindow():     # (a window manager does this)
        _mw.activateWindow()
        verwerk()
    return len(inside) == len(keys) and all(inside) and QApplication.focusWidget() is w, w.property("ring") is True


_K = Qt.Key
_ways = [("a menu, Esc", _m_open, "keyboard", _K.Key_Down, _K.Key_Escape),
         ("a menu, Enter", _m_open, "keyboard", _K.Key_Down, _K.Key_Return),
         ("a drop-down list", _m_drop, "keyboard", _K.Key_Down, _K.Key_Return),
         ("the menu of a row", _m_list, "menu key", _K.Key_Down, _K.Key_Return),
         ("a question", _m_ask, "keyboard", _K.Key_Tab, _K.Key_Space)]
_seen = {}
for _what, _w, *_way in _ways:
    _m_first.setFocus()
    while QApplication.focusWidget() is not _w:
        QTest.keyClick(QApplication.focusWidget(), _K.Key_Tab)
    _seen[_what] = _after(_w, *_way)
klopt(set(_seen.values()) == {(True, True)}, f"B695: after a menu, a drop-down list or a question you see where you are ({_seen})")
_m_first.setFocus()
_seen = [_after(_m_open, "mouse", _K.Key_Down, _K.Key_Escape)]
QTest.keyClick(_m_open, _K.Key_Tab)
_seen.append((_after(_m_drop, "keyboard", _K.Key_Down, _K.Key_Return)))
QTest.mouseClick(_m_first, Qt.MouseButton.LeftButton)
_seen.append((QApplication.focusWidget() is _m_first, any(w.property("ring") is True for w in (_m_first, _m_drop))))
klopt(_seen == [(True, False), (True, True), (True, False)],
      f"B695: and with the mouse there is none, before and after it ({_seen})")
_after(_m_open, "mouse", _K.Key_Escape)
QTest.keyClick(_m_open, _K.Key_Tab)
_seen = [_m_drop.hasFocus() and _m_drop.property("ring") is True]
_mw.close()
verwerk()
_mw.show()
_mw.activateWindow()
verwerk()
_seen += [_m_drop.hasFocus(), _m_drop.property("ring") is True]
klopt(_seen == [True, True, False], f"B695: a window that you closed and open again does not begin with a ring ({_seen})")
_mw.close()

print(f"\n{fouten} fout(en).")
sys.exit(1 if fouten else 0)
