#!/usr/bin/env python3
"""Test van de pagina Microsoft 365 in de BugOS Winkel: elke app van Microsoft 365 als regel, met Installeren, en
daarna Openen en Verwijderen. Wens van de eigenaar (2026-11): 'de lijst met de apps van Microsoft 365, met een knop
om te installeren'.

Wat we nagaan:
  - de lijst (bugos_windows.OFFICE): minstens Word, Excel, PowerPoint, Outlook, OneDrive, Teams, OneNote en To Do;
    elke app een eigen sleutel, een eigen pictogram (zelf getekend in tools/icons/apps.py, geen plaatje van
    Microsoft) en één regel uitleg in het Nederlands en het Engels. Werkt een app alleen met een account van werk of
    school, dan zegt die regel dat;
  - de adressen: elk adres komt door het PATROON van bugos-webapp (bugos-webapp zelf, met nep-programma's), en
    Outlook is het adres voor een eigen Microsoft-account (outlook.live.com), niet de zakelijke dienst
    (outlook.office.com: daar krijg je met een eigen account een foutmelding);
  - de starters: Installeren schrijft precies één starter (naam, ook in het Nederlands, uitleg, adres, pictogram); de
    vaste apps (Welkom, bugos-windows office aan) zijn Word, Excel, PowerPoint, Outlook, OneDrive en Teams; bijwerken
    bij het inloggen brengt een oud adres bij, maar zet nooit iets terug dat je weghaalde;
  - de pagina in de Winkel: per app de knoppen die bij de stand horen, Installeren en Verwijderen voor elke app,
    Openen start de web-app, 'Alles installeren', de melding, de focus, en 'Mijn apps' daarna;
  - past de pagina op een laptop van 1280 x 800, bij 75, 100, 125 en 150 % en met grote letters, in het Nederlands en
    het Engels, zonder opzij te schuiven? Dezelfde regels als tools/test_native_layout.py (T-FIT), maar dan voor deze
    pagina, met niets, de vaste apps en alles geïnstalleerd, en de hele pagina (ook wat je pas ziet na schuiven).

Er verandert niets aan je computer: alles gebeurt in een tijdelijke thuismap, met nep-programma's en zonder internet.
Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_store_m365.py
"""

from __future__ import annotations

import configparser
import importlib.machinery
import importlib.util
import json
import math
import os
import re
import resource
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
BRON = BIN / "bugos-store"
WEBAPP = BIN / "bugos-webapp"
sys.dont_write_bytecode = True

# De pagina moet passen op een laptop van 1280 x 800, bij deze schalen (zoals T-FIT in test_native_layout.py), en bij
# 100 % met 'Grote letters'. In het Nederlands én het Engels: de Nederlandse teksten zijn vaak langer.
SCHALEN = ("0.75", "1", "1.25", "1.5")
TALEN = ("nl_NL.UTF-8", "en_US.UTF-8")
SCHERM = (1280, 800)
TITELBALK = 30   # de titelbalk die KWin boven een venster zet (zoals TITELBALK_ECHT in test_native_layout.py)


def taakbalk_hoogte() -> int:
    """De hoogte van de BugOS-taakbalk, uit de Plasma-indeling zelf (zoals taakbalk_hoogte() in
    test_native_layout.py; dat bestand kun je niet importeren, want het draait bij het laden meteen zijn eigen test)."""
    js = (ROOT / "system_files/usr/share/plasma/look-and-feel/org.bugos.desktop/contents/layouts/"
          "org.kde.plasma.desktop-layout.js").read_text(encoding="utf-8")
    m = re.search(r"panel\.height\s*=\s*2\s*\*\s*Math\.floor\(gridUnit\s*\*\s*([\d.]+)\s*/\s*2\)", js)
    return 2 * math.floor(18 * float(m.group(1)) / 2) if m else 48


def omgeving(tmp: Path, taal: str) -> dict:
    """Een tijdelijke thuismap en de voorbeeldstand van de Winkel (geen flatpak, geen internet), vóór Qt laadt.
    XDG_DATA_DIRS wijst naar een lege map: dan telt de Winkel geen programma's van deze computer mee (die maken de
    pagina's anders bij iedereen anders)."""
    thuis = tmp / "thuis"
    for m in (".config", ".local/share/applications", ".cache"):
        (thuis / m).mkdir(parents=True, exist_ok=True)
    (tmp / "sys-share" / "applications").mkdir(parents=True, exist_ok=True)
    return {
        "HOME": str(thuis), "XDG_DATA_HOME": str(thuis / ".local/share"), "XDG_CONFIG_HOME": str(thuis / ".config"),
        "XDG_CACHE_HOME": str(thuis / ".cache"), "XDG_DATA_DIRS": str(tmp / "sys-share"),
        "BUGOS_APPSTREAM": str(tmp / "appstream"), "BUGOS_WINKEL_VOORBEELD": "1", "BUGOS_GEINSTALLEERD": "",
        "BUGOS_MEERDERE": "1", "BUGOS_THEMA": "licht", "BUGOS_LETTERS": str(ROOT / "system_files/usr/share/fonts/bugos"),
        "WINEPREFIX": str(thuis / ".local/share/bugos/windows"), "LC_ALL": taal, "LANG": taal,
    }


def laad_winkel(naam: str):
    """bugos-store als module, met de modules uit deze map (niet die van de computer zelf: de Winkel zet
    /usr/lib/bugos/python vooraan in sys.path, en op een BugOS-computer pakte de test dan stilletjes de oude)."""
    kopie = Path(tempfile.mkdtemp(prefix="bugos-m365-bron-")) / "bugos-store"
    kopie.write_text(BRON.read_text(encoding="utf-8").replace("/usr/lib/bugos/python", str(PY)), encoding="utf-8")
    lader = importlib.machinery.SourceFileLoader(naam, str(kopie))
    spec = importlib.util.spec_from_loader(naam, lader)
    m = importlib.util.module_from_spec(spec)
    sys.modules[naam] = m
    lader.exec_module(m)
    return m


# ============================================================================ schermtest (in een eigen proces) ===

def pas(schaal: str, taal: str, groot: bool) -> int:
    """Bouw de Winkel op een scherm van 1280 x 800 bij deze schaal, ga naar Microsoft 365 en kijk in drie standen
    (niets, de vaste apps, alles geïnstalleerd) of alles past. Drukt per stand 'STAAT naam regels knoppen' af, en per
    probleem 'PAS stand wat'. Ook de namen van de regels ('TITELS [...]'), zodat de ouder de taal kan nakijken."""
    sys.path.insert(0, str(PY))
    import bugos_ui
    import bugos_windows
    from PySide6.QtCore import QEventLoop, QThreadPool, QTimer
    from PySide6.QtWidgets import QAbstractItemView, QAbstractScrollArea, QApplication, QLabel, QPushButton, QWidget

    if groot:
        bugos_ui.letter_schaal = lambda _f: 1.5   # zoals KDE 'Grote letters' (en test_native_layout.py --groot)
    winkel = laad_winkel("bugos_winkel_m365_pas")
    app = QApplication.instance() or bugos_ui.maak_app("bugos-store", "bugos-store", ["bugos-store"])
    winkel.start = lambda *a: True   # niets echt starten
    w = winkel.Winkel(winkel.lees_catalogus(ROOT / "system_files/usr/share/bugos/store.json"))
    bugos_ui.pas_in_scherm(w)        # zoals uitvoeren(): het venster past op het scherm
    w.show()
    taakbalk = taakbalk_hoogte()

    def wacht(ms: int = 120) -> None:
        lus = QEventLoop()
        QTimer.singleShot(ms, lus.quit)
        lus.exec()
        QApplication.processEvents()

    def kijk() -> list[str]:
        """De regels van kijk() in test_native_layout.py (T-FIT): het venster past, niets schuift opzij, geen
        afgeknipte tekst, geen knop smaller dan zijn tekst."""
        wacht()
        scherm = w.screen() or QApplication.primaryScreen()
        hoog = scherm.geometry().height() - taakbalk - TITELBALK
        fout = []
        if w.width() > scherm.geometry().width() or w.height() > hoog:
            fout.append(f"venster {w.width()}x{w.height()} > {scherm.geometry().width()}x{hoog}")
        for x in w.findChildren(QWidget):
            if not x.isVisible() or x.visibleRegion().isEmpty():
                continue
            if isinstance(x, QAbstractScrollArea) and not isinstance(x, QAbstractItemView):
                if x.horizontalScrollBar().maximum() > 1:
                    fout.append(f"schuift opzij {x.horizontalScrollBar().maximum()} px ({type(x).__name__})")
            elif isinstance(x, QLabel) and x.text() and x.wordWrap() and (x.pixmap() is None or x.pixmap().isNull()):
                if x.heightForWidth(x.width()) > x.height() + 1:
                    fout.append(f"tekst afgeknipt {x.text()[:40]!r}")
            elif isinstance(x, QPushButton) and x.text() and x.sizeHint().width() > x.width() + 1:
                fout.append(f"knop te smal {x.text()[:40]!r} {x.width()}<{x.sizeHint().width()}")
        return fout

    def hele_pagina() -> list[str]:
        """kijk() op elke hoogte van de pagina: wat buiten beeld staat, slaat kijk() over (visibleRegion leeg), en
        met veertien apps staat het meeste pas na schuiven in beeld. Stapjes van een half scherm, en de onderkant."""
        balk = w.scroll.verticalScrollBar()
        fout: list[str] = []
        stap = max(40, w.scroll.viewport().height() // 2)
        for waarde in list(range(0, balk.maximum() + 1, stap)) + [balk.maximum()]:
            balk.setValue(waarde)
            fout += [f for f in kijk() if f not in fout]
        balk.setValue(0)
        return fout

    # Eerst het werk op de achtergrond af laten lopen (lokaal_laden bij het starten bouwt de pagina opnieuw).
    for _ in range(50):
        if QThreadPool.globalInstance().activeThreadCount() == 0:
            break
        wacht(100)
    rijen = {w.lijst.sleutel(i): i for i in range(w.lijst.count())}
    w.lijst.setCurrentRow(rijen["_m365"])
    wacht(200)
    for staat, zet in (("niets", lambda: None), ("vast", bugos_windows.office_aan),
                       ("alles", lambda: bugos_windows.office_aan(alles=True))):
        zet()
        w.toon()
        regels = [r for k in w.lokaal_kaarten for r in k.findChildren(winkel.AppRij)]
        knoppen = sum(len(r.acties) for r in regels)
        if staat == "niets":
            print("TITELS " + json.dumps([r.titel.text() for r in regels], ensure_ascii=False), flush=True)
        for f in hele_pagina():
            print(f"PAS {staat} {f}", flush=True)
        print(f"STAAT {staat} {len(regels)} {knoppen}", flush=True)
    sys.stdout.flush()
    os._exit(0)   # niet wachten op draadjes van de Winkel


def start_kind(schaal: str, taal: str, groot: bool) -> tuple[str, subprocess.Popen, Path]:
    """pas() in een eigen proces (QT_SCALE_FACTOR kan maar één keer per proces), met een eigen thuismap en een
    scherm van 1280 x 800. Geeft (naam van de ronde, proces, map). Wat het proces zegt, gaat naar uit.txt en
    fout.txt in die map, niet naar een pijp: tien processen tegelijk die veel waarschuwingen geven, zouden anders
    kunnen blijven hangen tot de ouder leest (en die leest pas aan het eind)."""
    naam = f"{schaal}{' grote letters' if groot else ''} {taal[:2]}"
    tmp = Path(tempfile.mkdtemp(prefix=f"bugos-m365-pas-{schaal}-{taal[:2]}-"))
    conf = tmp / "scherm.json"
    conf.write_text(json.dumps({"screens": [{"name": "s", "x": 0, "y": 0, "width": SCHERM[0], "height": SCHERM[1],
                                             "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
    env = dict(os.environ)
    env.pop("LANGUAGE", None)
    env.update(omgeving(tmp, taal))
    env.update(QT_QPA_PLATFORM=f"offscreen:configfile={conf}", QT_SCALE_FACTOR=schaal, PYTHONDONTWRITEBYTECODE="1")
    opdracht = [sys.executable, str(Path(__file__).resolve()), "--pas", schaal, taal] + (["--groot"] if groot else [])
    with open(tmp / "uit.txt", "w", encoding="utf-8") as uit, open(tmp / "fout.txt", "w", encoding="utf-8") as fout:
        proces = subprocess.Popen(opdracht, env=env, cwd=str(tmp), stdout=uit, stderr=fout)
    return naam, proces, tmp


if len(sys.argv) > 3 and sys.argv[1] == "--pas":
    sys.exit(pas(sys.argv[2], sys.argv[3], "--groot" in sys.argv))


# ================================================================================================ in dit proces ===

# De schermtest loopt in eigen processen: die starten we meteen, dan lopen ze terwijl dit proces de rest nakijkt.
KINDEREN = [start_kind(s, taal, False) for taal in TALEN for s in SCHALEN]
KINDEREN += [start_kind("1", taal, True) for taal in TALEN]

TMP = Path(tempfile.mkdtemp(prefix="bugos-m365-test-"))
os.environ.pop("LANGUAGE", None)
os.environ.update(omgeving(TMP, "nl_NL.UTF-8"))   # de test kijkt naar de Nederlandse teksten
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(PY))
EIGEN_MAP = Path(os.environ["XDG_DATA_HOME"]) / "applications"
fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


def starter(sleutel: str) -> Path:
    return EIGEN_MAP / f"bugos-m365-{sleutel}.desktop"


def lees_starter(pad: Path) -> dict:
    """De [Desktop Entry] van een starter als dict (hoofdletters in de sleutels blijven: Name[nl])."""
    c = configparser.ConfigParser(interpolation=None)
    c.optionxform = str
    c.read(pad, encoding="utf-8")
    return dict(c["Desktop Entry"]) if c.has_section("Desktop Entry") else {}


def m365_starters() -> list[str]:
    """Welke starters van Microsoft 365 er nu zijn (de sleutels, op naam)."""
    return sorted(p.name[len("bugos-m365-"):-len(".desktop")] for p in EIGEN_MAP.glob("bugos-m365-*.desktop"))


import bugos_alle_apps as alle  # noqa: E402
import bugos_windows as w  # noqa: E402

SLEUTELS = [a.sleutel for a in w.OFFICE]
VAST = ["word", "excel", "powerpoint", "outlook", "onedrive", "teams"]
# Apps die alleen werken met een account van werk of school: hun regel uitleg moet dat zeggen (en de andere niet).
ALLEEN_WERK = {"teams-werk"}

# ============================================================================================== de lijst ===
klopt({"word", "excel", "powerpoint", "outlook", "onedrive", "teams", "onenote", "todo"} <= set(SLEUTELS),
      f"de lijst: minstens Word, Excel, PowerPoint, Outlook, OneDrive, Teams, OneNote en To Do ({SLEUTELS})")
klopt(len(set(SLEUTELS)) == len(SLEUTELS) and all(re.fullmatch(r"[a-z][a-z0-9-]*", s) for s in SLEUTELS),
      "de lijst: elke sleutel één keer, alleen kleine letters, cijfers en - (hij komt in een bestandsnaam)")
klopt([a.sleutel for a in w.OFFICE if a.kern] == VAST,
      "de vaste apps (Welkom, bugos-windows office aan): Word, Excel, PowerPoint, Outlook, OneDrive en Teams")
klopt(SLEUTELS[:4] == ["word", "excel", "powerpoint", "outlook"],
      "de lijst begint met de apps die mensen het meest kennen (Word, Excel, PowerPoint, Outlook)")


def regel_goed(tekst: str) -> bool:
    """Eén korte regel: geen regeleinde (dat maakt de starter kapot), een hoofdletter vooraan en een punt achteraan."""
    return bool(tekst) and "\n" not in tekst and "\r" not in tekst and len(tekst) <= 80 and tekst[0].isupper() \
        and tekst.endswith(".")


klopt(all(regel_goed(a.uitleg_nl) and regel_goed(a.uitleg_en) for a in w.OFFICE),
      "elke app: één korte regel uitleg in het Nederlands en het Engels")
klopt(all(a.naam and "\n" not in a.naam + a.naam_nl for a in w.OFFICE)
      and w.office_app("agenda").naam_nl == "Outlook-agenda",
      "elke app een naam; de agenda heet in het Nederlands Outlook-agenda")
_werk = {a.sleutel for a in w.OFFICE if "alleen" in a.uitleg_nl.lower() and "werk of school" in a.uitleg_nl
         and "only" in a.uitleg_en.lower() and "work or school" in a.uitleg_en}
klopt(_werk == ALLEEN_WERK,
      f"wat alleen met een account van werk of school werkt, zegt dat in zijn regel (en de rest niet) ({_werk})")

# ============================================================================================== de adressen ===
_adressen = [a.adres for a in w.OFFICE]
klopt(len(set(_adressen)) == len(_adressen), "elke app een eigen adres")
klopt(w.office_app("outlook").adres == "https://outlook.live.com/mail/"
      and not any("outlook.office.com" in x for x in _adressen),
      "Outlook: het adres voor een eigen Microsoft-account (outlook.live.com), niet de zakelijke dienst")
klopt(w.office_app("teams").adres.startswith("https://teams.live.com/")
      and w.office_app("teams-werk").adres.startswith("https://teams.microsoft.com/"),
      "Teams: teams.live.com voor een eigen account, teams.microsoft.com voor werk of school")
NEP = TMP / "nep"
NEP.mkdir()
LOG = TMP / "webapp.log"
for _naam, _inhoud in (("bugos-browser", "exit 0\n"),                       # geen browser gekozen
                       ("flatpak", "exit 1\n"),                             # geen enkele browser als Flatpak
                       ("xdg-open", f'echo "xdg-open $*" >> "{LOG}"\n')):   # dan gewoon openen: dat schrijven we op
    (NEP / _naam).write_text("#!/usr/bin/bash\n" + _inhoud)
    (NEP / _naam).chmod(0o755)


def webapp(adres: str) -> tuple[int, str]:
    """bugos-webapp zelf, met nep-programma's: (code, wat hij deed of zei)."""
    LOG.unlink(missing_ok=True)
    r = subprocess.run(["bash", str(WEBAPP), adres], capture_output=True, text=True, timeout=30,
                       env={**os.environ, "PATH": f"{NEP}:{os.environ.get('PATH', '/usr/bin:/bin')}"})
    return r.returncode, (LOG.read_text().strip() if LOG.exists() else r.stderr.strip())


_niet = [(a.sleutel, webapp(a.adres)) for a in w.OFFICE]
_niet = [(s, uit) for s, (code, uit) in _niet if code != 0 or uit != f"xdg-open {w.office_app(s).adres}"]
klopt(not _niet, f"elk adres komt door het PATROON van bugos-webapp en gaat open ({_niet})")
klopt(webapp("https://x.nl/$(id)")[0] == 2 and webapp("http://word.cloud.microsoft/")[0] == 2,
      "(controle op de controle: bugos-webapp weigert echt een raar adres en http)")

# The taskbar finds a web app's starter by the window's app_id (StartupWMClass). Edge names an --app window
# 'msedge-<host>_<path with / as _>-Default'; without that line the window got KDE's generic 'W' icon (2026-12-13).
NEP2 = TMP / "nep-edge"
NEP2.mkdir()
for _naam, _inhoud in (("bugos-browser", "echo com.microsoft.Edge\n"),
                       ("flatpak", f'[ "$1" = info ] && exit 0\necho "flatpak $*" >> "{LOG}"\n')):
    (NEP2 / _naam).write_text("#!/usr/bin/bash\n" + _inhoud)
    (NEP2 / _naam).chmod(0o755)
_thuis = TMP / "thuis-webapp"
_apps = _thuis / ".local/share/applications"
_apps.mkdir(parents=True)
(_apps / "bugos-web-claude.desktop").write_text("[Desktop Entry]\nName=Claude\nExec=bugos-webapp https://claude.ai/\n"
                                                "StartupWMClass=old\nIcon=bugos-web-claude\n")
(_apps / "bugos-m365-outlook.desktop").write_text("[Desktop Entry]\nName=Outlook\n"
                                                  "Exec=bugos-webapp https://outlook.live.com/mail/\n")
(_apps / "eigen.desktop").write_text("[Desktop Entry]\nName=Mine\nExec=bugos-webapp https://claude.ai/ --x\n")
_env2 = {**os.environ, "HOME": str(_thuis), "XDG_DATA_HOME": str(_thuis / ".local/share"),
         "PATH": f"{NEP2}:{os.environ.get('PATH', '/usr/bin:/bin')}"}
for _adres in ("https://claude.ai/", "https://outlook.live.com/mail/", "https://claude.ai/"):
    subprocess.run(["bash", str(WEBAPP), _adres], capture_output=True, text=True, timeout=30, env=_env2)
_claude = (_apps / "bugos-web-claude.desktop").read_text()
_outlook = (_apps / "bugos-m365-outlook.desktop").read_text()
klopt(_claude.count("StartupWMClass=") == 1 and "StartupWMClass=msedge-claude.ai__-Default\n" in _claude
      and "StartupWMClass=msedge-outlook.live.com__mail_-Default\n" in _outlook
      and "StartupWMClass" not in (_apps / "eigen.desktop").read_text()
      and "flatpak run com.microsoft.Edge --app=https://claude.ai/" in LOG.read_text(),
      f"web app window -> its own starter on the taskbar: StartupWMClass is Edge's app_id, once, only in the "
      f"starters for exactly this address ({_claude!r}, {_outlook!r})")

# ============================================================================================ de pictogrammen ===
sys.path.insert(0, str(ROOT / "tools" / "icons"))
try:
    import apps as iconen  # noqa: E402  (tools/icons/apps.py: de pictogrammen van het BugOS-thema)
finally:
    sys.path.remove(str(ROOT / "tools" / "icons"))   # alleen voor deze import (daar staan ook base.py en settings.py)

_svg = {a.sleutel: iconen.EIGEN.get(a.icoon, "") for a in w.OFFICE}
klopt(all(a.icoon == f"bugos-m365-{a.sleutel}" for a in w.OFFICE) and all(_svg.values()),
      f"elke app een eigen pictogram bugos-m365-<sleutel>, getekend in tools/icons/apps.py "
      f"({[s for s, v in _svg.items() if not v]})")
klopt(len(set(_svg.values())) == len(_svg), "geen twee apps met hetzelfde pictogram")


def svg_goed(svg: str) -> bool:
    """Een geldige SVG van 48 x 48, zelf getekend: geen ingeplakt plaatje (zoals een logo van Microsoft)."""
    try:
        boom = ET.fromstring(svg)
    except ET.ParseError:
        return False
    return boom.get("viewBox") == "0 0 48 48" and "<image" not in svg and "base64" not in svg and "href" not in svg


klopt(all(svg_goed(v) for v in _svg.values()), "elk pictogram: een geldige SVG van 48 x 48, zelf getekend")

# ============================================================================================== de starters ===
klopt(not w.office_staat() and not m365_starters(), "begin: niets van Microsoft 365 in het startmenu")
_p = w.office_app_aan("agenda")
_s = lees_starter(_p) if _p else {}
klopt(_p == starter("agenda") and m365_starters() == ["agenda"] and w.office_app_staat("agenda")
      and not w.office_staat(),
      "Installeren (één app): precies die ene starter, en 'Microsoft 365' staat daarmee nog niet aan")
klopt(_s.get("Name") == "Outlook Calendar" and _s.get("Name[nl]") == "Outlook-agenda"
      and _s.get("Exec") == "bugos-webapp https://outlook.live.com/calendar/" and _s.get("Icon") == "bugos-m365-agenda"
      and _s.get("Comment") == w.office_app("agenda").uitleg_en
      and _s.get("Comment[nl]") == w.office_app("agenda").uitleg_nl
      and _s.get("GenericName") == "Microsoft 365" and _s.get("Categories") == "Office;",
      f"de starter: naam (ook in het Nederlands), uitleg, de web-app en het eigen pictogram ({_s})")
# Een onbekende sleutel: niets schrijven en niets weggooien (ook geen bestand met zo'n naam dat er toevallig staat).
(EIGEN_MAP / "bugos-m365-onzin.desktop").write_text("[Desktop Entry]\nType=Application\nName=X\nExec=x\n")
klopt(w.office_app_aan("onzin") is None and w.office_app_aan("../../x") is None and not w.office_app_staat("onzin"),
      "een onbekende app: geen starter")
w.office_app_uit("onzin")
w.office_app_uit("../onzin")
klopt((EIGEN_MAP / "bugos-m365-onzin.desktop").exists(), "een onbekende app: er wordt ook niets weggegooid")
(EIGEN_MAP / "bugos-m365-onzin.desktop").unlink()
_paden = w.office_aan()
klopt(len(_paden) == 6 and w.office_staat() and m365_starters() == sorted(VAST + ["agenda"]),
      f"office_aan (Welkom, bugos-windows office aan): de vaste apps erbij, de agenda blijft ({m365_starters()})")
w.office_app_uit("teams")
klopt(not w.office_staat() and not w.office_bijwerken() and not starter("teams").exists(),
      "zonder Teams staat 'Microsoft 365' niet meer aan, en bijwerken bij het inloggen zet Teams niet terug")
# Wie Outlook had van vóór deze lijst (het zakelijke adres, de oude uitleg), krijgt bij het inloggen het nieuwe.
starter("outlook").write_text(
    "[Desktop Entry]\nType=Application\nName=Outlook\nGenericName=Microsoft 365\nComment=Microsoft 365 Outlook (web)\n"
    "Comment[nl]=Microsoft 365 Outlook (in je browser)\nExec=bugos-webapp https://outlook.office.com/mail/\n"
    "Icon=bugos-m365-outlook\nCategories=Office;\nTerminal=false\nKeywords=microsoft;office;365;outlook;\n")
_eerst = w.office_bijwerken()
klopt(_eerst and lees_starter(starter("outlook")).get("Exec") == "bugos-webapp https://outlook.live.com/mail/"
      and not w.office_bijwerken() and not starter("teams").exists(),
      "bijwerken: een oude Outlook krijgt het adres voor een eigen account (één keer), wat weg is blijft weg")
# Every sign-in (and the Store, for other websites) refreshes the starters. The line of bugos-webapp with which the
# taskbar finds the window's icon stays then (B053). With another address it does not fit any more, and goes.
import bugos_webapps  # noqa: E402

bugos_webapps.WEBAPPS = ROOT / "system_files/usr/share/bugos/webapps.json"
_web = (starter("outlook"), bugos_webapps.aan("youtube"))
for _p in _web:   # you open both, in Edge
    subprocess.run(["bash", str(WEBAPP), lees_starter(_p)["Exec"].split()[1]], capture_output=True, timeout=30,
                   env={**os.environ, "PATH": _env2["PATH"]})


def refreshed(old: str = "", new: str = "") -> tuple:
    """Refresh both starters, after OLD in them became NEW: (what was written again, the window classes, the icons)."""
    for p in _web:
        p.write_text(p.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    changed = (w.office_bijwerken(), bugos_webapps.bijwerken())
    return changed, *([lees_starter(p).get(key) for p in _web] for key in ("StartupWMClass", "Icon"))


_class = ["msedge-outlook.live.com__mail_-Default", "msedge-www.youtube.com__-Default"]
_icons = ["bugos-m365-outlook", "bugos-web-youtube"]
_same, _icon = refreshed("x", "x"), refreshed("Icon=", "Icon=old-")
_address = refreshed("Exec=bugos-webapp https://", "Exec=bugos-webapp https://old.")
klopt(_same == ((False, False), _class, _icons) and _icon == ((True, True), _class, _icons)
      and _address == ((True, True), [None, None], _icons),
      f"refreshing a web app's starter keeps the window class, and does not count it as a change ({_same}, {_icon}, {_address})")
_web[1].unlink()
_lijst = alle.m365_apps()
klopt([a["sleutel"] for a in _lijst] == [f"bugos-m365-{s}" for s in SLEUTELS if starter(s).exists()]
      and next(a for a in _lijst if a["sleutel"] == "bugos-m365-agenda")["naam"] == "Outlook-agenda"
      and all(a["soort"] == "m365" and a["verwijderbaar"] for a in _lijst),
      f"Mijn apps (bugos_alle_apps): in de volgorde van de Winkel, met de Nederlandse naam ({[a['naam'] for a in _lijst]})")
w.office_uit()
klopt(not m365_starters(), "office_uit: alle apps van Microsoft 365 weg, ook de agenda die los geïnstalleerd was")
klopt(len(w.office_aan(alles=True)) == len(w.OFFICE) and m365_starters() == sorted(SLEUTELS),
      "office_aan(alles=True): elke app van de lijst")
w.office_uit()

# The apps of BugOS itself (alle.systeem_apps) come from a cache of what each starter says, kept under a hash of its
# bytes: the same answer as reading every starter, and a starter that changed is read again.
_sys = Path(tempfile.mkdtemp(prefix="bugos-m365-starters-"))
(_sys / "applications").mkdir()
(_sys / "applications" / "org.example.Notes.desktop").write_text(
    "[Desktop Entry]\nType=Application\nName=Notes\nName[nl]=Notities\nExec=notes\nIcon=notes\n", encoding="utf-8")
(_sys / "applications" / "org.example.Hidden.desktop").write_text(
    "[Desktop Entry]\nType=Application\nName=Hidden\nExec=hidden\nNoDisplay=true\n", encoding="utf-8")
(_sys / "applications" / "broken.desktop").write_text("no section header\n", encoding="utf-8")
_oud_dirs = os.environ["XDG_DATA_DIRS"]
os.environ["XDG_DATA_DIRS"] = str(_sys)
_cache = alle._starters_cache_pad()
_cache.unlink(missing_ok=True)
_eerste = alle.systeem_apps()
_tweede = alle.systeem_apps()
klopt(_eerste == _tweede and [a["naam"] for a in _eerste] == ["Notities"] and _cache.is_file()
      and len(json.loads(_cache.read_text(encoding="utf-8"))["starters"]) == 3,
      f"system apps: read once, then the same answer from the cache, hidden and broken starters left out ({[a['naam'] for a in _eerste]})")
(_sys / "applications" / "org.example.Notes.desktop").write_text(
    "[Desktop Entry]\nType=Application\nName=Notes\nName[nl]=Notitieblok\nExec=notes\nIcon=notes\n", encoding="utf-8")
klopt([a["naam"] for a in alle.systeem_apps()] == ["Notitieblok"],
      "system apps: a starter that changed is read again (not the old name from the cache)")
os.environ["XDG_DATA_DIRS"] = _oud_dirs

# ============================================================================================ de pagina in de Winkel ===
winkel = laad_winkel("bugos_winkel_m365_test")
import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer, QThreadPool  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-test", "bugos-test", ["test"])
gestart: list = []
winkel.start = lambda *a: gestart.append(a) or True   # de Winkel roept de naam 'start' van de module aan
(TMP / "geen-apps").mkdir()
winkel.APP_MAPPEN = [TMP / "geen-apps"]
CAT = winkel.lees_catalogus(ROOT / "system_files/usr/share/bugos/store.json")


def wacht(voorwaarde, ms: int = 4000) -> bool:
    klok = QElapsedTimer()
    klok.start()
    while not voorwaarde() and klok.elapsed() < ms:
        app.processEvents()
    return bool(voorwaarde())


def even(ms: int = 50) -> None:
    """Even de Winkel laten werken. Daarna nog één ronde: een regel die in de laatste ronde gebouwd werd, wordt pas in
    de volgende echt getoond (Qt zet 'tonen' van een nieuw onderdeel in de wachtrij), en dan zou isVisibleTo() nog
    False zeggen."""
    wacht(lambda: False, ms)
    app.processEvents()


def rust() -> None:
    """Wacht tot het werk op de achtergrond klaar is: de Winkel leest bij het starten de apps die geen Flatpak zijn
    (lokaal_laden), en bouwt de pagina daarna opnieuw. Gebeurde dat midden in een controle, dan keek de test naar
    regels die net weg waren."""
    pool = QThreadPool.globalInstance()
    wacht(lambda: pool.activeThreadCount() == 0)
    even(100)


venster = winkel.Winkel(CAT)
venster.resize(1180, 760)
venster.show()
rust()
_onderwerp = {venster.lijst.sleutel(i): i for i in range(venster.lijst.count())}
venster.lijst.setCurrentRow(_onderwerp["_m365"])
even()


def regels() -> list:
    """De regels op de pagina (AppRij), in de volgorde waarin ze staan."""
    return [r for k in venster.lokaal_kaarten for r in k.findChildren(winkel.AppRij)]


def knoppen(r) -> list[str]:
    return [k.text() for k in r.acties]


def alles_knop():
    """De knop 'Alles installeren' bovenaan, of None."""
    return next((k for h in venster.lokaal_kaarten for k in h.findChildren(winkel.Knop)
                 if k.objectName() == "m365_alles"), None)


def teksten() -> list[str]:
    return [x.text() for h in venster.lokaal_kaarten for x in h.findChildren(QLabel) if x.text()]


_r = regels()
klopt(venster.kop.text() == "Microsoft 365" and [r.titel.text() for r in _r] == [w.office_naam(a) for a in w.OFFICE]
      and "Outlook-agenda" in [r.titel.text() for r in _r] and "Teams (werk of school)" in [r.titel.text() for r in _r],
      f"de pagina: elke app van de lijst als regel, met de naam in jouw taal ({[r.titel.text() for r in _r]})")
klopt([r.uitleg.text() for r in _r] == ["Web-app (website in een eigen venster) · " + a.uitleg_nl for a in w.OFFICE] and all(r.uitleg.isVisibleTo(venster) for r in _r),
      f"elke regel: één regel uitleg over wat je met de app doet "
      f"({[(r.uitleg.text(), r.uitleg.isVisibleTo(venster)) for r in _r][:3]})")
klopt(all(knoppen(r) == ["Installeren"] for r in _r)
      and all(k.accessibleDescription() == r.titel.text() for r in _r for k in r.acties),
      "niets geïnstalleerd: bij elke app Installeren (de schermlezer hoort ook van welke app)")
_alles = alles_knop()
klopt(_alles is not None and _alles.text() == "Alles installeren" and _alles.isVisibleTo(venster),
      f"bovenaan: Alles installeren ({_alles and (_alles.text(), _alles.isVisibleTo(venster), _alles.isHidden())})")
klopt(any("Office zelf installeren met een .exe kan niet op BugOS." in x for x in teksten())
      and "Apps van Microsoft 365" in teksten(),
      "de eerlijke regel: Office zelf installeren met een .exe kan niet op BugOS")
klopt(not any(isinstance(k, winkel.LokaleKaart) for k in venster.lokaal_kaarten),
      "geen losse kaarten onder de lijst (de pagina zet zijn apps zelf neer)")

# Elke app: Installeren, dan Openen (de web-app met het adres van die app), dan Verwijderen.
_mis = []
for _i, _app in enumerate(w.OFFICE):
    _naam = w.office_naam(_app)
    regels()[_i].acties[0].click()                    # Installeren
    even()
    _rij = regels()[_i]
    _goed = (starter(_app.sleutel).exists() and m365_starters() == [_app.sleutel]
             and knoppen(_rij) == ["Verwijderen", "Openen"]
             and venster.melding.soort == "goed" and venster.melding.tekst.text() == f"{_naam} staat in je startmenu."
             and venster.focusWidget() is _rij.acties[-1])
    gestart.clear()
    _rij.acties[1].click()                            # Openen
    _goed = _goed and gestart == [("bugos-webapp", _app.adres)]
    _rij.acties[0].click()                            # Verwijderen
    even()
    _rij = regels()[_i]
    _goed = (_goed and not m365_starters() and knoppen(_rij) == ["Installeren"]
             and venster.melding.tekst.text() == f"{_naam} is uit je startmenu gehaald."
             and venster.focusWidget() is _rij.acties[0])
    if not _goed:
        _mis.append(_app.sleutel)
klopt(not _mis, f"elke app apart: Installeren zet alleen die app in het startmenu, Openen start zijn web-app, "
                f"Verwijderen haalt hem weg; daarna staat de focus weer op die regel ({_mis})")

# Outlook: Openen opent het adres voor een eigen account.
_o = SLEUTELS.index("outlook")
regels()[_o].acties[0].click()
even()
gestart.clear()
regels()[_o].acties[1].click()
klopt(gestart == [("bugos-webapp", "https://outlook.live.com/mail/")],
      f"Outlook: Openen gaat naar outlook.live.com (een eigen Microsoft-account) ({gestart})")

# Alles installeren: de rest erbij, Outlook blijft; daarna is de knop weg.
alles_knop().click()
even()
_r = regels()
klopt(m365_starters() == sorted(SLEUTELS) and all(knoppen(r) == ["Verwijderen", "Openen"] for r in _r)
      and alles_knop() is None and venster.melding.soort == "goed"
      and venster.melding.tekst.text() == "Alle apps van Microsoft 365 staan in je startmenu.",
      "Alles installeren: elke app in het startmenu, overal Verwijderen en Openen, en de knop is weg")
klopt(all(lees_starter(starter(a.sleutel)).get("Exec") == f"bugos-webapp {a.adres}" for a in w.OFFICE),
      "elke starter opent de web-app met het adres van zijn eigen app")

# Mijn apps: de apps van Microsoft 365 als kaarten, in de volgorde van de pagina, onder één kopje.
venster.lijst.setCurrentRow(_onderwerp["_mijn"])
even()
_kaarten = [k for k in venster.lokaal_kaarten if isinstance(k, winkel.LokaleKaart) and k.app["soort"] == "m365"]
_koppen = [k.text() for k in venster.lokaal_kaarten if type(k) is winkel.QLabel]
klopt([k.app["naam"] for k in _kaarten] == [w.office_naam(a) for a in w.OFFICE]
      and _koppen.count("Ook op deze computer") == 1,
      f"Mijn apps: elke app van Microsoft 365, in dezelfde volgorde, onder één kopje ({_koppen})")

# Terug naar Microsoft 365: één app verwijderen laat de rest staan, en 'Alles installeren' komt terug.
venster.lijst.setCurrentRow(_onderwerp["_m365"])
even()
regels()[SLEUTELS.index("designer")].acties[0].click()
even()
klopt(m365_starters() == sorted(s for s in SLEUTELS if s != "designer") and alles_knop() is not None
      and knoppen(regels()[SLEUTELS.index("designer")]) == ["Installeren"],
      "één app verwijderen: de rest blijft, en Alles installeren staat er weer")
venster.m365_wissel("onzin", True)
even()
klopt("onzin" not in m365_starters() and len(regels()) == len(w.OFFICE), "een onbekende app: niets")


# A full disk (B056): Install and Install all said nothing, and left empty starters, also of apps that were fine before.
def on_full_disk(press) -> None:
    """Press a button while no file can get any content (a real failing write, also for root)."""
    limit, most = resource.getrlimit(resource.RLIMIT_FSIZE)
    venster.melding.zet("")
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, most))
    try:
        press()
        even()
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (limit, most))


_d = SLEUTELS.index("designer")
_voor = {p.name: p.read_text(encoding="utf-8") for p in starter("word").parent.iterdir()}
on_full_disk(lambda: regels()[_d].acties[0].click())
_een = (venster.melding.soort, venster.melding.tekst.text(), knoppen(regels()[_d]))
on_full_disk(lambda: alles_knop().click())
_alle = (venster.melding.soort, venster.melding.tekst.text())
_na = {p.name: p.read_text(encoding="utf-8") for p in starter("word").parent.iterdir()}
klopt(_een == ("fout", "Designer in je startmenu zetten lukte niet. Probeer het nog eens.", ["Installeren"])
      and _alle == ("fout", "Microsoft 365 in je startmenu zetten lukte niet. Probeer het nog eens."),
      f"full disk: Install and Install all say that it did not work ({_een}, {_alle})")
klopt(_na == _voor, f"full disk: no empty starter, and the other apps stay as they were "
      f"({sorted(n for n in _voor.keys() | _na.keys() if _voor.get(n) != _na.get(n))[:4]})")
w.office_uit()
venster.close()

# ============================================================================================ past het op het scherm? ===
for _naam, _proces, _map in KINDEREN:
    try:
        _proces.wait(timeout=300)
    except subprocess.TimeoutExpired:   # bleef hangen: dan telt het als fout (geen STAAT-regels)
        _proces.kill()
        _proces.wait()
    _uit = (_map / "uit.txt").read_text(encoding="utf-8", errors="replace")
    _fout = (_map / "fout.txt").read_text(encoding="utf-8", errors="replace")
    _staten = [r.split()[1:] for r in _uit.splitlines() if r.startswith("STAAT ")]
    _pas = [r[4:] for r in _uit.splitlines() if r.startswith("PAS ")]
    _titels = next((json.loads(r[7:]) for r in _uit.splitlines() if r.startswith("TITELS ")), [])
    # Elke stand moet er zijn, met alle regels: anders zou een proces dat vastliep stilletjes 'goed' zijn.
    _verwacht = [["niets", str(len(w.OFFICE)), str(len(w.OFFICE))],
                 ["vast", str(len(w.OFFICE)), str(len(w.OFFICE) + len(VAST))],
                 ["alles", str(len(w.OFFICE)), str(2 * len(w.OFFICE))]]
    _namen = ([a.naam_nl or a.naam for a in w.OFFICE] if _naam.endswith("nl") else [a.naam for a in w.OFFICE])
    klopt(_proces.returncode == 0 and _staten == _verwacht and not _pas and _titels == _namen,
          f"past op 1280 x 800 bij {_naam}: niets, de vaste apps en alles geïnstalleerd, zonder opzij te schuiven "
          f"({_pas[:4] or _staten or _fout.strip()[-300:]})")

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.stdout.flush()
os._exit(1 if fouten else 0)
