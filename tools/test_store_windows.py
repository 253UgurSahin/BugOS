#!/usr/bin/env python3
"""Test van de pagina Windows-programma's in de BugOS Winkel (bugos-store: pagina_windows, windows_lijsten) en van
bugos_wine_apps: 'Gebruikte je dit op Windows?' (apps van Flathub, installeren met flatpak) en een paar echte
Windows-programma's (van de maker zelf via GitHub, gecontroleerd met sha256, dan bugos-exe).

Alles is nep: het internet (urlopen in bugos_wine_apps vervangen door een eigen functie), flatpak, wine,
bugos-exe, kioclient en gio (scriptjes in een tijdelijke map). Er verandert niets aan je computer, en er gaat niets
het internet op.

Wat we nagaan:
  A. bugos_wine_apps, zonder venster:
     - windows-apps.json: geldig, echte app-ids (dezelfde regel als bugos_apps), geen dubbele; een kapot bestand of
       een kapotte regel laat de Winkel niet vallen;
     - de patronen kiezen uit de echte lijsten van 2026-11-30 precies het installatieprogramma voor een 64-bits pc;
     - de namen in de cache laten bugos-exe niet vragen 'BugOS heeft al KWrite' (alternatives.txt) en zien eruit als
       een installatieprogramma (voor Annuleren);
     - de vraag aan GitHub: User-Agent 'BugOS', geen account; te vaak gevraagd (met hoe lang wachten), geen
       internet, een fout antwoord, een concept;
     - de vingerafdruk: klopt (bestand staat er, niet uitvoerbaar, geen .part), klopt niet, ontbreekt, een andere
       soort, onleesbaar; een adres van buiten het project; alleen HTTPS; te veel of te weinig bytes; een
       verbinding die wegvalt; stoppen; de cache opnieuw gebruiken en oude versies opruimen;
     - herkennen op naam (wine uninstaller --list), de starter om te openen, en een nieuwe starter zien;
  B. de pagina in de Winkel: de kopjes, elke regel met de juiste knoppen per toestand (Installeren, Installeren…,
     Openen, Verwijderen; een app die in BugOS zelf zit; een echt Windows-programma dat er al is), installeren en
     verwijderen met flatpak, en een echt Windows-programma ophalen tot en met bugos-exe en daarna 'Openen'.
     Een fout (vingerafdruk klopt niet of ontbreekt, te vaak gevraagd, geen internet, geen Wine) geeft een
     melding en start niets;
  C. past alles op een scherm van 1280 x 800 bij 100, 125 en 150 %, in het Nederlands en het Engels: niets schuift
     opzij, niets afgeknipt, geen knop te smal (dezelfde regels als T-FIT in tools/test_native_layout.py), ook
     tijdens het installeren. Elke schaal in een eigen proces (QT_SCALE_FACTOR kan maar één keer per proces).

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_store_windows.py
          (intern: tools/test_store_windows.py --pas <schaal> <taal>  = de schermtest van één ronde)
"""

from __future__ import annotations

import email.message
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import math
import os
import re
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BRON = ROOT / "system_files" / "usr" / "bin" / "bugos-store"
DATA = ROOT / "system_files" / "usr" / "share" / "bugos"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SCHALEN = ("1", "1.25", "1.5")
SCHERM = (1280, 800)
TITELBALK = 30   # de titelbalk die KWin boven een venster zet (zoals in test_native_layout.py)


def taakbalk_hoogte() -> int:
    """De hoogte van de taakbalk, uit de Plasma-indeling zelf (precies zoals tools/test_native_layout.py)."""
    try:
        js = (ROOT / "system_files/usr/share/plasma/look-and-feel/org.bugos.desktop/contents/layouts/"
              "org.kde.plasma.desktop-layout.js").read_text(encoding="utf-8")
    except OSError:
        return 48
    m = re.search(r"panel\.height\s*=\s*2\s*\*\s*Math\.floor\(gridUnit\s*\*\s*([\d.]+)\s*/\s*2\)", js)
    return 2 * math.floor(18 * float(m.group(1)) / 2) if m else 48


# ======================================================================== nep-programma's en nep-thuismap ===

FLATPAK = r'''#!/usr/bin/bash
# Nep-flatpak: onthoudt de geïnstalleerde apps in $NEP_FLATPAKS en schrijft elke opdracht in $NEP_LOG.
echo "flatpak $*" >> "$NEP_LOG"
case "$1 $2 $3" in
    "list --app --columns=application") cat "$NEP_FLATPAKS"; exit 0 ;;
    "list --app --columns=application,name,origin")
        while read -r i; do [ -n "$i" ] && printf '%s\t%s\tflathub\n' "$i" "${i##*.}"; done < "$NEP_FLATPAKS"
        exit 0 ;;
esac
case "$1" in
    install)
        # install --system -y flathub <id>: even bezig, zoals de echte.
        /usr/bin/sleep 0.4
        echo "$5" >> "$NEP_FLATPAKS"
        exit 0 ;;
    uninstall)
        # uninstall -y <id>
        /usr/bin/sleep 0.2
        grep -vx -- "$3" "$NEP_FLATPAKS" > "$NEP_FLATPAKS.nieuw"
        mv "$NEP_FLATPAKS.nieuw" "$NEP_FLATPAKS"
        exit 0 ;;
esac
exit 0
'''

WINE = r'''#!/usr/bin/bash
# Nep-wine: 'uninstaller --list' geeft de regels uit $NEP_WINELIJST ({sleutel}|||Naam), zoals de echte.
if [ "$1 $2" = "uninstaller --list" ]; then
    cat "$NEP_WINELIJST"
fi
exit 0
'''

BUGOS_EXE = r'''#!/usr/bin/bash
# Nep-bugos-exe: schrijft op welk bestand hij kreeg (met de vingerafdruk), en doet na een tel alsof het
# installatieprogramma klaar is: het programma in de lijst van Wine en een starter in het startmenu, zoals Wine die
# maakt (~/.local/share/applications/wine/Programs/...).
[ "$1" = --install ] && shift
echo "bugos-exe $1 $(sha256sum "$1" | cut -d' ' -f1)" >> "$NEP_LOG"
/usr/bin/sleep 0.3
case "$(basename "$1")" in
    7-zip-*) naam="7-Zip 26.06 (x64)"; starter="7-Zip File Manager"; map="7-Zip" ;;
    notepad-plus-plus-*) naam="Notepad++ (64-bit x64)"; starter="Notepad++"; map="" ;;
    winmerge-*) naam="WinMerge 2.16.60.2 x64"; starter="WinMerge"; map="WinMerge" ;;
    *) exit 1 ;;
esac
mkdir -p "$WINEPREFIX" && : > "$WINEPREFIX/system.reg"
echo "{nep-$RANDOM}|||$naam" >> "$NEP_WINELIJST"
# Snelkoppeling uitgezet in het installatieprogramma: dan maakt Wine geen starter.
[ -n "${NEP_GEEN_STARTER:-}" ] && exit 0
doel="$XDG_DATA_HOME/applications/wine/Programs/$map"
mkdir -p "$doel"
printf '[Desktop Entry]\nName=%s\nExec=env WINEPREFIX="%s" wine nep.lnk\nType=Application\n' \
    "$starter" "$WINEPREFIX" > "$doel/$starter.desktop"
# Wine zet er soms ook een starter voor het verwijderprogramma bij: die mag 'Openen' nooit kiezen.
printf '[Desktop Entry]\nName=Uninstall %s\nExec=wine weg.lnk\nType=Application\n' "$starter" \
    > "$doel/Uninstall $starter.desktop"
exit 0
'''


def logger(naam: str) -> str:
    return f'#!/usr/bin/bash\necho "{naam} $*" >> "$NEP_LOG"\nexit 0\n'


def maak_nep(tmp: Path, met_wine: bool = True) -> dict:
    """Een tijdelijke thuismap en de nep-programma's in tmp. Geeft de omgeving (env) die erbij hoort.

    XDG_RUNTIME_DIR zonder systemd: dan start bugos_base.start() een programma gewoon (zonder systemd-run).
    BUGOS_WINE wijst naar de nep-wine (die er met met_wine=False nog niet is: 'geen Wine op deze computer')."""
    thuis = tmp / "thuis"
    (thuis / ".config").mkdir(parents=True, exist_ok=True)
    (tmp / "run").mkdir(exist_ok=True)
    (tmp / "appstream").mkdir(exist_ok=True)
    (tmp / "sys-share" / "applications").mkdir(parents=True, exist_ok=True)
    nep = tmp / "nep-bin"
    nep.mkdir(exist_ok=True)
    for naam, inhoud in (("flatpak", FLATPAK), ("bugos-exe", BUGOS_EXE), ("kioclient", logger("kioclient")),
                         ("gio", logger("gio")), ("bugos-windows", logger("bugos-windows"))):
        (nep / naam).write_text(inhoud)
        (nep / naam).chmod(0o755)
    if met_wine:
        zet_wine(tmp)
    (tmp / "log.txt").write_text("")
    (tmp / "flatpaks.txt").write_text("org.gimp.GIMP\n")
    (tmp / "wine-lijst.txt").write_text("")
    return {
        "HOME": str(thuis), "XDG_DATA_HOME": str(thuis / ".local" / "share"),
        "XDG_CONFIG_HOME": str(thuis / ".config"), "XDG_CACHE_HOME": str(thuis / ".cache"),
        "XDG_DATA_DIRS": str(tmp / "sys-share"), "XDG_RUNTIME_DIR": str(tmp / "run"),
        "WINEPREFIX": str(thuis / ".local" / "share" / "bugos" / "windows"), "BUGOS_WINE": str(nep / "wine"),
        "BUGOS_APPSTREAM": str(tmp / "appstream"), "BUGOS_MEERDERE": "1", "BUGOS_WINKEL_GEEN_VERVERS": "1",
        "NEP_LOG": str(tmp / "log.txt"), "NEP_FLATPAKS": str(tmp / "flatpaks.txt"),
        "NEP_WINELIJST": str(tmp / "wine-lijst.txt"), "PATH": f"{nep}:/usr/bin:/bin",
    }


def zet_wine(tmp: Path) -> None:
    """Nu wel Wine op de computer (de nep-wine)."""
    (tmp / "nep-bin" / "wine").write_text(WINE)
    (tmp / "nep-bin" / "wine").chmod(0o755)


def schoon_omgeving() -> None:
    """Wat de test niet mag beïnvloeden: de voorbeeldstand (foto's) en een taal die KDE zou kiezen."""
    for weg in ("LANGUAGE", "BUGOS_GEINSTALLEERD", "BUGOS_INSTELLINGEN_VOORBEELD", "BUGOS_WINKEL_VOORBEELD",
                "BUGOS_APPICONEN"):
        os.environ.pop(weg, None)


# ============================================================================== het nep-internet ===

def koppen(waarden: dict) -> email.message.Message:
    """Kopregels van een antwoord, zoals urllib ze geeft (hoofdletters tellen niet bij get())."""
    m = email.message.Message()
    for sleutel, waarde in waarden.items():
        m[sleutel] = str(waarde)
    return m


class NepAntwoord(io.BytesIO):
    """Een antwoord zoals urlopen het geeft: read(), geturl() (het adres na het doorsturen) en 'with'.
    traag: seconden per read (dan zie je de voortgang); breek_na: na zo veel bytes valt de verbinding weg."""

    def __init__(self, data: bytes, url: str, traag: float = 0.0, breek_na: int | None = None):
        super().__init__(data)
        self.url, self.traag, self.breek_na = url, traag, breek_na
        self.status = 200
        self.headers = koppen({"Content-Length": len(data)})

    def geturl(self) -> str:
        return self.url

    def read(self, n=-1):
        if self.traag:
            time.sleep(self.traag)
        if self.breek_na is not None:
            if self.tell() >= self.breek_na:
                raise ConnectionResetError("de verbinding viel weg")
            if n is not None and n >= 0:
                n = min(n, self.breek_na - self.tell())
        return super().read(n)


# api: 'eigenaar/project' -> de beschrijving van de nieuwste versie (dict of bytes) of een fout om te gooien;
# bestanden: download-adres -> {'data', 'naar' (adres na doorsturen), 'traag', 'breek_na'} of een fout;
# gevraagd: elke vraag (adres, User-Agent, Authorization, time-out).
NET: dict = {"api": {}, "bestanden": {}, "gevraagd": []}


def nep_urlopen(verzoek, timeout=None):
    url = verzoek.full_url
    NET["gevraagd"].append((url, verzoek.get_header("User-agent"), verzoek.get_header("Authorization"), timeout))
    m = re.fullmatch(r"https://api\.github\.com/repos/([^/]+/[^/]+)/releases/latest", url)
    antwoord = NET["api"].get(m.group(1)) if m else NET["bestanden"].get(url)
    if antwoord is None:
        raise HTTPError(url, 404, "Not Found", koppen({}), io.BytesIO(b""))
    if isinstance(antwoord, BaseException):
        raise antwoord
    if m:
        data = antwoord if isinstance(antwoord, bytes) else json.dumps(antwoord).encode()
        return NepAntwoord(data, url)
    if isinstance(antwoord.get("fout"), BaseException):
        raise antwoord["fout"]
    return NepAntwoord(antwoord["data"], antwoord.get("naar", url), antwoord.get("traag", 0.0),
                       antwoord.get("breek_na"))


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def release(repo: str, tag: str, bestanden: list, traag: float = 0.0) -> dict:
    """Een nep-'release' zoals api.github.com hem geeft, en de bestanden erin op het nep-internet.
    bestanden: [(naam, inhoud, digest)]; digest None = de echte sha256, anders precies die waarde (ook leeg)."""
    lijst = []
    for naam, data, digest in bestanden:
        url = f"https://github.com/{repo}/releases/download/{tag}/{naam}"
        lijst.append({"name": naam, "size": len(data), "state": "uploaded", "browser_download_url": url,
                      "digest": f"sha256:{sha(data)}" if digest is None else digest,
                      "content_type": "application/x-msdownload"})
        # GitHub stuurt een download door naar zijn eigen opslag (HTTPS).
        NET["bestanden"][url] = {"data": data, "naar": f"https://release-assets.githubusercontent.com/nep/{naam}",
                                 "traag": traag}
    return {"tag_name": tag, "name": tag, "draft": False, "prerelease": False, "assets": lijst}


# De echte bestandsnamen van de nieuwste versies op 2026-11-30 (research: api.github.com/repos/.../releases/latest),
# met de echte vingerafdruk van het installatieprogramma dat BugOS moet kiezen.
ECHT = {
    "notepad-plus-plus": ("v8.9.9.1", [
        "npp.8.9.9.1.checksums.sha256", "npp.8.9.9.1.checksums.sha256.sig", "npp.8.9.9.1.Installer.arm64.exe",
        "npp.8.9.9.1.Installer.arm64.exe.sig", "npp.8.9.9.1.Installer.exe", "npp.8.9.9.1.Installer.exe.sig",
        "npp.8.9.9.1.Installer.x64.exe", "npp.8.9.9.1.Installer.x64.exe.sig", "npp.8.9.9.1.Installer.x64.msi",
        "npp.8.9.9.1.Installer.x64.msi.sig", "npp.8.9.9.1.portable.7z", "npp.8.9.9.1.portable.arm64.zip",
        "npp.8.9.9.1.portable.minimalist.x64.7z", "npp.8.9.9.1.portable.x64.zip", "npp.8.9.9.1.portable.zip"],
        "npp.8.9.9.1.Installer.x64.exe", "ce3267f5c4e7e42f847e00f4b20234da6150647203033cdde34a69593efc3152"),
    "7-zip": ("26.06", [
        "7z2606-arm.exe", "7z2606-arm64.exe", "7z2606-extra.7z", "7z2606-linux-arm.tar.xz",
        "7z2606-linux-arm64.tar.xz", "7z2606-linux-x64.tar.xz", "7z2606-linux-x86.tar.xz", "7z2606-mac-x64.tar.xz",
        "7z2606-mac.tar.xz", "7z2606-src.7z", "7z2606-src.tar.xz", "7z2606-x64.exe", "7z2606-x64.msi", "7z2606.exe",
        "7z2606.msi", "7zr.exe", "lzma2606.7z"],
        "7z2606-x64.exe", "9b697f65ecc2d9b0152f5ee96d72dde522a7827690349d9307935dacf40f42ec"),
    "winmerge": ("v2.16.60.2", [
        "winmerge-2.16.60.2-ARM-exe.zip", "winmerge-2.16.60.2-ARM-pdb.7z", "winmerge-2.16.60.2-ARM64-exe.zip",
        "winmerge-2.16.60.2-ARM64-pdb.7z", "WinMerge-2.16.60.2-ARM64-Setup.exe", "winmerge-2.16.60.2-exe.zip",
        "winmerge-2.16.60.2-full-src.7z", "winmerge-2.16.60.2-pdb.7z", "WinMerge-2.16.60.2-Setup.exe",
        "winmerge-2.16.60.2-x64-exe.zip", "winmerge-2.16.60.2-x64-pdb.7z", "WinMerge-2.16.60.2-x64-PerUser-Setup.exe",
        "WinMerge-2.16.60.2-x64-Setup.exe"],
        "WinMerge-2.16.60.2-x64-Setup.exe", "7b31e9fe35c8be9537237ba30a6b67941855ff0a47721432cc7dde1743f20b34"),
}


def laad_winkel(naam: str = "bugos_winkel_windows_test"):
    """bugos-store als module (zonder .py), zoals tools/test_native_store.py."""
    lader = importlib.machinery.SourceFileLoader(naam, str(BRON))
    spec = importlib.util.spec_from_loader(naam, lader)
    m = importlib.util.module_from_spec(spec)
    sys.modules[naam] = m
    lader.exec_module(m)
    return m


# =============================================================== C (in een eigen proces): past alles? ===

def pas(schaal: str, taal: str) -> None:
    """Eén ronde van de schermtest (in een eigen proces, zie main): de pagina Windows-programma's op 1280 x 800 bij
    deze schaal en taal, gewoon en tijdens het installeren, van boven tot onder. Drukt 'PAS <staat> <wat>' af voor
    elk probleem, en 'KLAAR' aan het eind."""
    tmp = Path(os.environ["BUGOS_TEST_TMP"])
    # Twee Windows-programma's op de computer (één met een lange, echte naam), en Kate in BugOS zelf.
    (tmp / "wine-lijst.txt").write_text("{1}|||Notepad++ (64-bit x64)\n"
                                        "{2}|||Microsoft Visual Studio Tools for Applications 2017\n")
    prefix = Path(os.environ["WINEPREFIX"])
    prefix.mkdir(parents=True, exist_ok=True)
    (prefix / "system.reg").write_text("")
    (tmp / "flatpaks.txt").write_text("org.gimp.GIMP\norg.libreoffice.LibreOffice\n")
    import bugos_alle_apps as alle
    import bugos_wine_apps as wa
    winkel = laad_winkel()
    import bugos_ui
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import (QAbstractItemView, QAbstractScrollArea, QApplication, QLabel, QPushButton,
                                   QWidget)

    app = QApplication.instance() or bugos_ui.maak_app("bugos-store", "bugos-store", ["bugos-store"])
    winkel.start = lambda *a: True
    apps = tmp / "apps"
    apps.mkdir(exist_ok=True)
    (apps / "org.kde.kate.desktop").write_text("[Desktop Entry]\nType=Application\nName=Kate\nExec=kate\n")
    winkel.APP_MAPPEN = [apps]
    geladen = [0]
    echt = alle.lokale_apps

    def tel(*a, **k):
        try:
            return echt(*a, **k)
        finally:
            geladen[0] += 1

    alle.lokale_apps = tel
    v = winkel.Winkel(winkel.lees_catalogus(DATA / "store.json"))
    bugos_ui.pas_in_scherm(v)
    v.show()
    taakbalk = taakbalk_hoogte()

    def wacht(ms: int = 150) -> None:
        lus = QEventLoop()
        QTimer.singleShot(ms, lus.quit)
        lus.exec()
        app.processEvents()

    def kijk(staat: str) -> None:
        """Dezelfde regels als kijk() in tools/test_native_layout.py (T-FIT)."""
        wacht()
        scherm = v.screen() or QApplication.primaryScreen()
        fout: list[str] = []
        if v.width() > scherm.geometry().width() or v.height() > scherm.geometry().height() - taakbalk - TITELBALK:
            fout.append(f"venster {v.width()}x{v.height()}")
        for x in v.findChildren(QWidget):
            if not x.isVisible() or x.visibleRegion().isEmpty():
                continue
            if isinstance(x, QAbstractScrollArea) and not isinstance(x, QAbstractItemView):
                if x.horizontalScrollBar().maximum() > 1:
                    fout.append(f"schuift opzij {x.horizontalScrollBar().maximum()} px")
            elif isinstance(x, QLabel) and x.text() and x.wordWrap() and (x.pixmap() is None or x.pixmap().isNull()):
                if x.heightForWidth(x.width()) > x.height() + 1:
                    fout.append(f"tekst afgeknipt {x.text()[:40]!r}")
            elif isinstance(x, QPushButton) and x.text() and x.sizeHint().width() > x.width() + 1:
                fout.append(f"knop te smal {x.text()[:40]!r} {x.width()}<{x.sizeHint().width()}")
        for f in sorted(set(fout)):
            print(f"PAS {staat} {f}", flush=True)

    def overal(staat: str) -> None:
        """De hele pagina, niet alleen het stuk bovenaan: kijk() slaat over wat buiten beeld is, dus in stappen van
        een scherm omlaag schuiven en telkens kijken."""
        balk = v.scroll.verticalScrollBar()
        stap = max(50, balk.pageStep() - 40)
        plek = 0
        while True:
            balk.setValue(plek)
            kijk(f"{staat}@{balk.value()}")
            if balk.value() >= balk.maximum():
                break
            plek += stap
        balk.setValue(0)

    rijen = {v.lijst.sleutel(i): i for i in range(v.lijst.count())}
    eind = time.monotonic() + 20
    while geladen[0] < 2 and time.monotonic() < eind:   # de lijst van Wine (op de achtergrond)
        wacht(50)
    v.lijst.setCurrentRow(rijen["_windows"])
    wacht(300)
    regels = [r for k in v.lokaal_kaarten for r in k.findChildren(winkel.AppRij)]
    print(f"REGELS {len(regels)}", flush=True)
    overal("gewoon")
    # Tijdens het installeren: een app van Flathub (Bezig… 45%, met de melding erboven) en een echt
    # Windows-programma (de langste melding: 'wordt gedownload… 45%').
    v.bezig_met, v.voortgang = "org.kde.kolourpaint", (45, 1, 2)
    v.meld(v.bezig_tekst("KolourPaint"), "bezig")
    zip7 = next(p for p in wa.lees()["wine"] if p["sleutel"] == "7-zip")
    v.wine_bezig, v.wine_stand, v._wine_programma = "7-zip", {"fase": "downloaden", "gedaan": 45, "totaal": 100}, zip7
    v.windows_ververs()
    v._wine_tik()
    overal("bezig")
    print("KLAAR", flush=True)
    sys.stdout.flush()
    os._exit(0)   # niet wachten op draadjes die nog lopen


def schermtest() -> list[tuple[str, list[str], bool, int]]:
    """Elke schaal en taal in een eigen proces. Geeft per ronde (naam, problemen, klaar, aantal regels)."""
    uit = []
    for schaal in SCHALEN:
        for taal in ("nl_NL.UTF-8", "en_US.UTF-8"):
            tmp = Path(tempfile.mkdtemp(prefix=f"bugos-winwin-pas-{schaal}-{taal[:2]}-"))
            env = dict(os.environ)
            env.pop("LANGUAGE", None)
            env.update(maak_nep(tmp))
            conf = tmp / "scherm.json"
            conf.write_text(json.dumps({"screens": [{"name": "s", "x": 0, "y": 0, "width": SCHERM[0],
                                                     "height": SCHERM[1], "logicalDpi": 96, "logicalBaseDpi": 96,
                                                     "dpr": 1}]}))
            env.update(QT_QPA_PLATFORM=f"offscreen:configfile={conf}", QT_SCALE_FACTOR=schaal, LC_ALL=taal,
                       LANG=taal, BUGOS_THEMA="licht", BUGOS_TEST_TMP=str(tmp), PYTHONDONTWRITEBYTECODE="1",
                       BUGOS_LETTERS=str(ROOT / "system_files/usr/share/fonts/bugos"))
            naam = f"{taal[:2]} {schaal}"
            try:
                p = subprocess.run([sys.executable, __file__, "--pas", schaal, taal[:2]], env=env, capture_output=True,
                                   text=True, timeout=300, cwd=str(tmp))
                regels = p.stdout.splitlines()
            except subprocess.TimeoutExpired:
                regels, p = ["PAS hangt (meer dan 5 minuten)"], None
            problemen = [r[4:] for r in regels if r.startswith("PAS ")]
            aantal = next((int(r.split()[1]) for r in regels if r.startswith("REGELS ")), 0)
            klaar = "KLAAR" in regels
            if not klaar and p is not None:
                problemen.append("kapot: " + " | ".join(p.stderr.strip().splitlines()[-4:]))
            uit.append((naam, problemen, klaar, aantal))
    return uit


if len(sys.argv) >= 4 and sys.argv[1] == "--pas":
    schoon_omgeving()
    pas(sys.argv[2], sys.argv[3])

# ================================================================================ de test zelf ===
schoon_omgeving()
TMP = Path(tempfile.mkdtemp(prefix="bugos-winkel-windows-"))
os.environ.update(maak_nep(TMP, met_wine=False))
os.environ["LC_ALL"] = "nl_NL.UTF-8"   # de test kijkt naar de Nederlandse teksten
LOG = TMP / "log.txt"
fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


def fout_van(doe) -> object:
    """De WineFout die doe() gooit (of de uitkomst als er niets misging)."""
    try:
        return doe()
    except wa.WineFout as e:
        return e


def code_van(uitkomst) -> str:
    return uitkomst.code if isinstance(uitkomst, wa.WineFout) else f"geen fout ({uitkomst!r})"


import bugos_apps  # noqa: E402
import bugos_wine_apps as wa  # noqa: E402
import bugos_windows  # noqa: E402

wa.urlopen = nep_urlopen

# ============================================================== A. windows-apps.json ===
data = wa.lees()
ruw = json.loads((DATA / "windows-apps.json").read_text(encoding="utf-8"))
klopt(wa.WINDOWS_APPS == DATA / "windows-apps.json",
      f"windows-apps.json: de module vindt het bestand naast de andere bestanden van BugOS ({wa.WINDOWS_APPS})")
klopt(len(data["alternatieven"]) == len(ruw["alternatieven"]) >= 20 and len(data["wine"]) == len(ruw["wine"]) == 3,
      f"windows-apps.json: elke regel is geldig ({len(data['alternatieven'])} apps, {len(data['wine'])} programma's)")
klopt(wa.APP_ID.pattern == bugos_apps.APP_ID.pattern
      and all(bugos_apps.APP_ID.match(a["id"]) for a in data["alternatieven"]),
      "windows-apps.json: elk app-id is een echt Flathub-id (dezelfde regel als bugos_apps.APP_ID)")
_ids = [a["id"].lower() for a in data["alternatieven"]]
klopt(len(_ids) == len(set(_ids)) and "org.mozilla.thunderbird" in [a["id"] for a in data["alternatieven"]]
      and "io.missioncenter.missioncenter" not in _ids,
      "windows-apps.json: geen app twee keer; Thunderbird met het nieuwe id; niets in plaats van BugOS' eigen "
      "Taakbeheer")
klopt([p["sleutel"] for p in data["wine"]] == ["notepad-plus-plus", "7-zip", "winmerge"]
      and [p["repo"] for p in data["wine"]] == ["notepad-plus-plus/notepad-plus-plus", "ip7z/7zip",
                                                 "WinMerge/winmerge"],
      "windows-apps.json: Notepad++, 7-Zip en WinMerge, elk van het project van de maker zelf (geen SumatraPDF)")
_kapot = TMP / "kapot.json"
_kapot.write_text("{ dit is geen json")
_half = TMP / "half.json"
_goed_prog = {"naam": "X", "repo": "a/b", "bestand": "x", "herken": "x", "starter": "x", "nl": "a", "en": "b"}
_half.write_text(json.dumps({"alternatieven": [
    {"windows": "Paint", "id": "org.kde.kolourpaint", "naam": "KolourPaint", "nl": "a", "en": "b"},
    {"windows": "X", "id": "-rf.x.y", "naam": "X", "nl": "a", "en": "b"},
    {"windows": "Y", "id": "org.kde.kolourpaint", "naam": "Twee keer", "nl": "a", "en": "b"},
    "geen regel"], "wine": [
    {**_goed_prog, "sleutel": "../weg"},
    {**_goed_prog, "sleutel": "ok", "repo": "a/b/../c"},
    {**_goed_prog, "sleutel": "ok2", "bestand": "("},
    {**_goed_prog, "sleutel": "ok3"}]}))
_h = wa.lees(_half)
klopt(wa.lees(_kapot) == {"alternatieven": [], "wine": []} and wa.lees(TMP / "bestaat-niet.json")["wine"] == []
      and [a["naam"] for a in _h["alternatieven"]] == ["KolourPaint"]
      and [p["sleutel"] for p in _h["wine"]] == ["ok3"],
      "windows-apps.json: een kapot bestand geeft lege lijsten; een kapotte regel (raar id, '..', een fout patroon, "
      "dubbel) valt weg")

PROG = {p["sleutel"]: p for p in data["wine"]}

# ============================================================== A. het juiste bestand kiezen ===
_namen = {}
for _sleutel, (_tag, _bestanden, _goed, _echt_sha) in ECHT.items():
    _rel = {"tag_name": _tag, "assets": [
        {"name": n, "size": 1000, "state": "uploaded",
         "browser_download_url": f"https://github.com/{PROG[_sleutel]['repo']}/releases/download/{_tag}/{n}",
         "digest": f"sha256:{_echt_sha}" if n == _goed else "sha256:" + "0" * 64} for n in _bestanden]}
    _info = fout_van(lambda: wa.kies(_rel, PROG[_sleutel]))
    _namen[_sleutel] = _info["bestand"] if isinstance(_info, dict) else ""
    klopt(isinstance(_info, dict) and _info["origineel"] == _goed and _info["sha256"] == _echt_sha,
          f"kiezen: uit de echte lijst van {PROG[_sleutel]['naam']} precies het installatieprogramma voor een "
          f"64-bits pc ({_info['origineel'] if isinstance(_info, dict) else code_van(_info)})")
klopt(_namen == {"notepad-plus-plus": "notepad-plus-plus-8.9.9.1-setup.exe", "7-zip": "7-zip-26.06-setup.exe",
                 "winmerge": "winmerge-2.16.60.2-setup.exe"},
      f"kiezen: de naam in de cache is '<programma>-<versie>-setup.exe' ({sorted(_namen.values())})")

# bugos-exe kijkt eerst naar de bestandsnaam (alternatives.txt, en Microsoft Office): na 'Installeren' bij de echte
# Windows-versie mag hij niet vragen 'BugOS heeft al KWrite'. Dezelfde regels als zoek_alternatief in bugos-exe.
_regels = [r.split("|") for r in (DATA / "alternatives.txt").read_text(encoding="utf-8").splitlines()
           if r.strip() and not r.startswith("#")]


def alternatief_voor(bestand: str) -> str:
    klein = bestand.lower()
    for delen in _regels:
        woord = delen[0]
        if (klein.startswith(woord[1:]) if woord.startswith("^") else woord in klein):
            return delen[1]
    return ""


klopt(all(not alternatief_voor(n) and not bugos_windows.is_office_installatie(n) and "setup" in n
          for n in _namen.values()) and len(_regels) > 10,
      "bugos-exe: de namen in de cache lijken niet op iets uit alternatives.txt of op Microsoft Office (geen vraag "
      "'BugOS heeft al ...' na je eigen keuze), en met 'setup' erin is Annuleren geen 'werkt niet'"
      + "".join(f"; {n} -> {alternatief_voor(n)}" for n in _namen.values() if alternatief_voor(n)))
klopt(wa.schone_versie("v8.9.9.1") == "8.9.9.1" and wa.schone_versie("26.06") == "26.06"
      and wa.schone_versie("../../x y") == "x_y" and wa.schone_versie(None) == "nieuw"
      and wa.schone_versie("v") == "v" and "-" not in wa.schone_versie("1-2-3") and "/" not in wa.schone_versie("a/b"),
      "kiezen: het versienummer in de bestandsnaam is altijd veilig (geen '/', '..', spatie of '-')")

# ============================================================== A. de vraag aan GitHub ===
NP = PROG["notepad-plus-plus"]
_inhoud = os.urandom(300_000)
NET["api"]["notepad-plus-plus/notepad-plus-plus"] = release(
    "notepad-plus-plus/notepad-plus-plus", "v8.9.9.1",
    [("npp.8.9.9.1.Installer.x64.exe", _inhoud, None), ("npp.8.9.9.1.Installer.arm64.exe", b"arm", None),
     ("npp.8.9.9.1.Installer.x64.exe.sig", b"sig", None)])
NET["gevraagd"].clear()
_info = fout_van(lambda: wa.nieuwste(NP))
_vraag = NET["gevraagd"][0] if NET["gevraagd"] else ("", "", "", None)
klopt(isinstance(_info, dict) and _info["versie"] == "8.9.9.1" and _info["sha256"] == sha(_inhoud)
      and _info["grootte"] == len(_inhoud)
      and _vraag[0] == "https://api.github.com/repos/notepad-plus-plus/notepad-plus-plus/releases/latest"
      and _vraag[1] == "BugOS" and _vraag[2] is None and _vraag[3] == wa.TIJD,
      f"GitHub: één vraag naar de nieuwste versie, als 'BugOS' en zonder account, met een time-out ({_vraag})")

_reset = int(time.time()) + 30 * 60
NET["api"]["a/b"] = HTTPError("x", 403, "Forbidden", koppen({"X-RateLimit-Remaining": "0",
                                                             "X-RateLimit-Reset": _reset}), io.BytesIO(b""))
_p = {**NP, "repo": "a/b"}
_f = fout_van(lambda: wa.nieuwste(_p))
klopt(code_van(_f) == "te_vaak" and 29 <= _f.minuten <= 31 and "30 minuten" in _f.tekst("Notepad++"),
      f"GitHub: te vaak gevraagd (403, 0 over): over hoeveel minuten het weer kan ({code_van(_f)}, "
      f"{getattr(_f, 'minuten', '')}: {_f.tekst('Notepad++') if isinstance(_f, wa.WineFout) else ''!r})")
NET["api"]["a/b"] = HTTPError("x", 429, "Too Many", koppen({"Retry-After": 61}), io.BytesIO(b""))
_f = fout_van(lambda: wa.nieuwste(_p))
_f1 = wa.WineFout("te_vaak", 1)
klopt(code_van(_f) == "te_vaak" and _f.minuten == 2 and "over een minuut" in _f1.tekst("X"),
      f"GitHub: 429 met Retry-After is ook te vaak (afgerond naar boven); 'over een minuut' in het enkelvoud "
      f"({getattr(_f, 'minuten', '')})")
NET["api"]["a/b"] = HTTPError("x", 403, "Forbidden", koppen({"X-RateLimit-Remaining": "12"}), io.BytesIO(b""))
_f403 = fout_van(lambda: wa.nieuwste(_p))
NET["api"]["a/b"] = HTTPError("x", 500, "Oeps", koppen({}), io.BytesIO(b""))
_f500 = fout_van(lambda: wa.nieuwste(_p))
_f404 = fout_van(lambda: wa.nieuwste({**NP, "repo": "c/bestaat-niet"}))
klopt(code_van(_f403) == "github" and code_van(_f500) == "github" and code_van(_f404) == "niet_gevonden"
      and "geen goed antwoord" in _f404.tekst("Notepad++"),
      "GitHub: een andere 403, een 500 of 404: 'GitHub gaf geen goed antwoord' (geen 'te vaak')")
NET["api"]["a/b"] = URLError("Name or service not known")
_fnet = fout_van(lambda: wa.nieuwste(_p))
NET["api"]["a/b"] = TimeoutError("te traag")
_ftijd = fout_van(lambda: wa.nieuwste(_p))
klopt(code_van(_fnet) == "geen_internet" and code_van(_ftijd) == "geen_internet"
      and "geen verbinding met internet" in _fnet.tekst("Notepad++"),
      "GitHub: geen internet of te traag: 'er is geen verbinding met internet'")
NET["api"]["a/b"] = b"{ geen json"
_fjson = fout_van(lambda: wa.nieuwste(_p))
NET["api"]["a/b"] = {**release("a/b", "v1", [("npp.1.Installer.x64.exe", b"x", None)]), "prerelease": True}
_ftest = fout_van(lambda: wa.nieuwste(_p))
klopt(code_van(_fjson) == "github" and code_van(_ftest) == "github",
      "GitHub: een kapot antwoord of een testversie: niet gebruiken")


def met_bestanden(bestanden: list, repo: str = "notepad-plus-plus/notepad-plus-plus") -> object:
    NET["api"][repo] = release(repo, "v1", bestanden)
    return fout_van(lambda: wa.nieuwste(NP))


klopt(code_van(met_bestanden([("npp.1.Installer.x64.exe", b"x", "")])) == "geen_controle"
      and code_van(met_bestanden([("npp.1.Installer.x64.exe", b"x", "sha512:" + "a" * 128)])) == "geen_controle"
      and code_van(met_bestanden([("npp.1.Installer.x64.exe", b"x", "sha256:xyz")])) == "geen_controle"
      and code_van(met_bestanden([("npp.1.Installer.x64.exe", b"x", "sha256:" + "a" * 63)])) == "geen_controle"
      and wa.sha256_van("SHA256:" + "AB" * 32) == "ab" * 32,
      "vingerafdruk: geen, een andere soort of onleesbaar: niet installeren ('kan niet controleren')")
NET["api"]["notepad-plus-plus/notepad-plus-plus"] = release("notepad-plus-plus/notepad-plus-plus", "v1",
                                                            [("npp.1.Installer.x64.exe", b"x", None)])
NET["api"]["notepad-plus-plus/notepad-plus-plus"]["assets"][0]["digest"] = None
_fnone = fout_van(lambda: wa.nieuwste(NP))
klopt(code_van(_fnone) == "geen_controle" and "vingerafdruk" in _fnone.tekst("Notepad++"),
      "vingerafdruk: digest null (oudere bestanden bij GitHub): niet installeren, en dat zeggen")
_rel = release("notepad-plus-plus/notepad-plus-plus", "v1", [("npp.1.Installer.x64.exe", b"x", None)])
_rel["assets"][0]["browser_download_url"] = "https://example.org/npp.1.Installer.x64.exe"
NET["api"]["notepad-plus-plus/notepad-plus-plus"] = _rel
_fander = fout_van(lambda: wa.nieuwste(NP))
_rel = release("notepad-plus-plus/notepad-plus-plus", "v1", [("npp.1.Installer.x64.exe", b"x", None)])
_rel["assets"][0]["browser_download_url"] = ("http://github.com/notepad-plus-plus/notepad-plus-plus/releases/"
                                             "download/v1/npp.1.Installer.x64.exe")
NET["api"]["notepad-plus-plus/notepad-plus-plus"] = _rel
_fhttp = fout_van(lambda: wa.nieuwste(NP))
klopt(code_van(_fander) == "geen_bestand" and code_van(_fhttp) == "geen_bestand",
      "kiezen: een download-adres buiten het project van de maker, of zonder HTTPS: nooit")
klopt(code_van(met_bestanden([("npp.1.Installer.arm64.exe", b"x", None)])) == "geen_bestand"
      and code_van(met_bestanden([("npp.1.Installer.x64.exe", b"", None)])) == "geen_bestand"
      and code_van(met_bestanden([("npp.1.Installer.x64.exe", b"x", None), ("npp.2.Installer.x64.exe", b"y", None)]))
      == "geen_bestand" and "geen installatieprogramma" in wa.melding("geen_bestand", "Notepad++"),
      "kiezen: geen, een leeg of meer dan één passend bestand: liever niets dan het verkeerde")

# Wave 2: the GitHub part is shared with the Store's direct apps (bugos_github_release, the 'github' resolver of
# r2modman). One code path: the same pick, the same digest rule, and Wine keeps its own rule that only .exe/.msi go.
import bugos_github_release as gh  # noqa: E402

_rel = release("notepad-plus-plus/notepad-plus-plus", "v2", [("npp.2.Installer.x64.exe", b"twee", None)])
_shared = fout_van(lambda: gh.pick(_rel, "notepad-plus-plus/notepad-plus-plus", NP["bestand"]))
_wine = fout_van(lambda: wa.kies(_rel, NP))
_zip = fout_van(lambda: wa.kies(release("notepad-plus-plus/notepad-plus-plus", "v2",
                                        [("npp.2.Installer.x64.exe.zip", b"zip", "")]),
                                {**NP, "bestand": r"^npp\.[0-9.]+\.Installer\.x64\.exe"}))
klopt(getattr(wa, "gh", None) is gh and wa.REPO is gh.REPO and isinstance(_shared, dict) and isinstance(_wine, dict)
      and _wine["sha256"] == _shared["sha256"] == sha(b"twee") and _wine["adres"] == _shared["url"]
      and code_van(_zip) == "geen_bestand",
      f"GitHub: Wine uses the shared bugos_github_release (the Store's direct apps use it too): the same file and "
      f"digest; a matching .zip is still 'no installer', not 'cannot check' ({code_van(_zip)})")

# ============================================================== A. downloaden en controleren ===
CACHE = TMP / "cache-a"
NET["api"]["notepad-plus-plus/notepad-plus-plus"] = release(
    "notepad-plus-plus/notepad-plus-plus", "v8.9.9.1", [("npp.8.9.9.1.Installer.x64.exe", _inhoud, None)])
_stand: dict = {}
_stappen: list = []
NET["gevraagd"].clear()
_pad = fout_van(lambda: wa.halen(NP, stand=_stand, map_=CACHE))
_downloads = [g for g in NET["gevraagd"] if "/releases/download/" in g[0]]
klopt(isinstance(_pad, Path) and _pad == CACHE / "notepad-plus-plus-8.9.9.1-setup.exe"
      and _pad.read_bytes() == _inhoud and not list(CACHE.glob("*.part"))
      and stat.S_IMODE(_pad.stat().st_mode) & 0o111 == 0 and _stand.get("fase") == "klaar"
      and _stand.get("gedaan") == _stand.get("totaal") == len(_inhoud)
      and len(_downloads) == 1 and _downloads[0][1] == "BugOS" and _downloads[0][2] is None,
      f"downloaden: het gecontroleerde installatieprogramma staat in ~/.cache/bugos/windows, niet uitvoerbaar, "
      f"zonder .part; de voortgang tot 100 % ({_pad}, {_stand})")
NET["gevraagd"].clear()
_pad2 = fout_van(lambda: wa.halen(NP, map_=CACHE))
klopt(_pad2 == _pad and not [g for g in NET["gevraagd"] if "/releases/download/" in g[0]],
      "downloaden: hetzelfde bestand staat er al en klopt nog: niet opnieuw downloaden")
_pad.write_bytes(b"veranderd op de schijf")
_pad3 = fout_van(lambda: wa.halen(NP, map_=CACHE))
klopt(_pad3 == _pad and _pad.read_bytes() == _inhoud,
      "downloaden: een bestand in de cache dat niet meer klopt, wordt opnieuw gedownload")


def mis(bestanden_inhoud: bytes, digest, extra: dict | None = None, stop=None, grootte: int | None = None) -> tuple:
    """Een download die mis moet gaan: (code, wat er nog in de cache staat). grootte: wat GitHub zegt dat het bestand
    groot is (anders de echte grootte)."""
    cache = Path(tempfile.mkdtemp(prefix="bugos-winwin-mis-", dir=TMP))
    rel = release("notepad-plus-plus/notepad-plus-plus", "v9", [("npp.9.Installer.x64.exe", bestanden_inhoud, digest)])
    if grootte is not None:
        rel["assets"][0]["size"] = grootte
    NET["api"]["notepad-plus-plus/notepad-plus-plus"] = rel
    NET["bestanden"][rel["assets"][0]["browser_download_url"]].update(extra or {})
    uitkomst = fout_van(lambda: wa.halen(NP, map_=cache, stop=stop))
    return code_van(uitkomst), sorted(p.name for p in cache.iterdir())


_c, _rest = mis(_inhoud, f"sha256:{sha(b'iets anders')}")
klopt(_c == "klopt_niet" and _rest == [] and "klopt niet" in wa.melding("klopt_niet", "Notepad++"),
      f"vingerafdruk klopt niet: het bestand gaat weg (ook geen .part) en er start niets ({_c}, {_rest})")
_c, _rest = mis(_inhoud, f"sha256:{sha(_inhoud[:1000])}", grootte=1000)
_c2, _rest2 = mis(_inhoud, None, {"breek_na": 100_000})
klopt(_c == "klopt_niet" and _c2 == "verbinding" and _rest == [] == _rest2,
      f"downloaden: meer bytes dan GitHub zei (niet verder lezen), of een verbinding die wegvalt: weg ermee "
      f"({_c}, {_c2})")
_c3, _rest3 = mis(_inhoud, None, grootte=len(_inhoud) + 10)
klopt(_c3 == "verbinding" and _rest3 == [],
      f"downloaden: minder bytes dan GitHub zei (de verbinding hield eerder op): weg ermee ({_c3})")
_c, _rest = mis(_inhoud, None, {"naar": "http://release-assets.githubusercontent.com/nep/x"})
klopt(_c == "onveilig" and _rest == [] and "HTTPS" in wa.melding("onveilig", "Notepad++"),
      f"downloaden: doorgestuurd naar een adres zonder HTTPS: niet eens opslaan ({_c})")
_stop = threading.Event()
_stop.set()
_c, _rest = mis(_inhoud, None, stop=_stop)
_c4, _rest4 = mis(_inhoud, None, {"fout": URLError("weg")})
_c5, _rest5 = mis(_inhoud, None, {"fout": HTTPError("x", 403, "F", koppen({"X-RateLimit-Remaining": "0"}),
                                                    io.BytesIO(b""))})
klopt(_c == "gestopt" and _c4 == "geen_internet" and _c5 == "te_vaak" and _rest == _rest4 == _rest5 == [],
      f"downloaden: de Winkel gaat dicht, geen internet, of te vaak: niets in de cache ({_c}, {_c4}, {_c5})")
# Oude versies weg, de rest blijft (ook van een programma waarvan de naam met dezelfde letters begint).
_oud = CACHE / "notepad-plus-plus-8.0-setup.exe"
_oud.write_bytes(b"oud")
(CACHE / "notepad-plus-plus-8.1-setup.exe.part").write_bytes(b"half")
(CACHE / "notepad-1.0-setup.exe").write_bytes(b"ander programma")
(CACHE / "iets-anders.txt").write_text("van jou")
NET["api"]["notepad-plus-plus/notepad-plus-plus"] = release(
    "notepad-plus-plus/notepad-plus-plus", "v8.9.9.1", [("npp.8.9.9.1.Installer.x64.exe", _inhoud, None)])
wa.halen(NP, map_=CACHE)
wa.opruimen({"sleutel": "notepad"}, CACHE / "notepad-2.0-setup.exe", CACHE)
klopt(sorted(p.name for p in CACHE.iterdir()) == ["iets-anders.txt", "notepad-plus-plus-8.9.9.1-setup.exe"],
      f"cache: oude versies en halve downloads gaan weg; iets anders blijft staan "
      f"({sorted(p.name for p in CACHE.iterdir())})")
klopt(all(wa.melding(c, "Notepad++") for c in ("geen_internet", "verbinding", "te_vaak", "github", "geen_bestand",
                                                "geen_controle", "klopt_niet", "onveilig", "vol", "opslaan",
                                                "geen_wine", "iets"))
      and "vol" in wa.melding("vol", "X") and "nog niet klaar" in wa.melding("geen_wine", "X"),
      "meldingen: elke fout heeft gewone woorden (vol, geen Wine, ...)")

# ============================================================== A. herkennen en openen ===
ZIP = PROG["7-zip"]
WM = PROG["winmerge"]
klopt(wa.herken(NP, ["Microsoft Visual C++ 2022", "Notepad++ (64-bit x64)"]) == "Notepad++ (64-bit x64)"
      and wa.herken(ZIP, ["7-Zip 26.06 (x64)"]) == "7-Zip 26.06 (x64)"
      and wa.herken(WM, ["WinMerge 2.16.60.2 x64"]) == "WinMerge 2.16.60.2 x64"
      and wa.herken(WM, ["WinMergeTools 1.0"]) is None and wa.herken(NP, ["notepad++ 8"]) == "notepad++ 8"
      and wa.herken(ZIP, [None, 7]) is None,
      "herkennen: op de naam uit 'Programma's en onderdelen' van Wine (hoofdletters tellen niet)")
_wine_map = Path(os.environ["XDG_DATA_HOME"]) / "applications" / "wine" / "Programs"
_wine_map.mkdir(parents=True)
klopt(wa.starter(NP) is None and wa.starters(NP) == {} and wa.alle_starters() == {},
      "openen: zonder starter in het startmenu: geen")
(_wine_map / "Notepad++.desktop").write_text("[Desktop Entry]\nName=Notepad++\nExec=wine x\nType=Application\n")
(_wine_map / "Uninstall Notepad++.desktop").write_text("[Desktop Entry]\nName=Uninstall Notepad++\nExec=x\n")
_voor = wa.alle_starters()
klopt(wa.starter(NP) == _wine_map / "Notepad++.desktop" and list(wa.starters(NP)) == [_wine_map / "Notepad++.desktop"]
      and wa.starter(ZIP) is None and len(_voor) == 2,
      "openen: de starter die Wine voor het programma zette (niet die van het verwijderprogramma)")
klopt(not wa.nieuwe_starter(_voor) and wa.nieuwe_starter({}),
      "installeren klaar? Een nieuwe starter (welke ook: de naam van de snelkoppeling doet er dan niet toe)")
os.utime(_wine_map / "Notepad++.desktop", (time.time() + 5, time.time() + 5))
klopt(wa.nieuwe_starter(_voor),
      "installeren klaar? Een starter die opnieuw geschreven is (opnieuw installeren), telt ook als nieuw")
for _p in _wine_map.iterdir():
    _p.unlink()

# ============================================================== B. de pagina in de Winkel ===
import bugos_alle_apps as alle  # noqa: E402

winkel = laad_winkel()
import bugos_shell  # noqa: E402
import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-test", "bugos-test", ["test"])
gestart: list = []
_echte_start = winkel.start


def neem_op(*a) -> bool:
    """Opschrijven wat de Winkel start, en het echt starten (de nep-programma's): zo draait ook bugos-exe echt."""
    gestart.append(a)
    return _echte_start(*a)


winkel.start = neem_op
APPS = TMP / "apps"
APPS.mkdir()
(APPS / "org.kde.kate.desktop").write_text("[Desktop Entry]\nType=Application\nName=Kate\nExec=kate\n")
winkel.APP_MAPPEN = [APPS]   # Kate zit in BugOS zelf (een gewoon programma), de rest niet
geladen = [0]
_echt_lokaal = alle.lokale_apps


def tel_lokaal(*a, **k):
    """Telt hoe vaak de lijst met apps (en Windows-programma's) klaar is: dan weet de test wanneer hij verder kan."""
    try:
        return _echt_lokaal(*a, **k)
    finally:
        geladen[0] += 1


alle.lokale_apps = tel_lokaal
# Snel kijken, voor de test. HERLAAD_S blijft eerst lang: dan moet de Winkel het installeren echt aan de nieuwe
# starter zien (verderop, zonder snelkoppeling, wordt hij kort).
wa.KIJK_MS, wa.OPNIEUW_S, wa.WACHT_S, wa.HERLAAD_S = 100, 0.3, 60, 120


def wacht(voorwaarde, ms: int = 15000) -> bool:
    klok = QElapsedTimer()
    klok.start()
    while not voorwaarde() and klok.elapsed() < ms:
        app.processEvents()
        time.sleep(0.005)
    return bool(voorwaarde())


def even(ms: int) -> None:
    wacht(lambda: False, ms)


w = winkel.Winkel(winkel.lees_catalogus(DATA / "store.json"))
# Elke melding opschrijven: na 'gedownload en gecontroleerd' komt (met de snelle nep-installatie) al gauw
# 'is geïnstalleerd'; zo ziet de test ook een melding die maar even stond.
meldingen: list = []
_echt_meld = w.meld


def meld_op(tekst_: str, soort: str, app_id=None) -> None:
    meldingen.append((tekst_, soort))
    _echt_meld(tekst_, soort, app_id)


w.meld = meld_op
wacht(lambda: w.flathub is not None)
w.resize(1180, 760)
w.show()
wacht(lambda: geladen[0] >= 2)   # de eerste keer (zonder Windows-programma's) en die op de achtergrond
even(100)
RIJEN = {w.lijst.sleutel(i): i for i in range(w.lijst.count())}


def naar_windows() -> None:
    if w.lijst.currentRow() == RIJEN["_windows"]:
        w.onderwerp_gekozen()
    else:
        w.lijst.setCurrentRow(RIJEN["_windows"])
    even(50)


def regels(soort) -> list:
    return [r for k in w.lokaal_kaarten for r in k.findChildren(soort)]


def alt(naam: str):
    return next(r for r in regels(winkel.AlternatiefRij) if r.titel.text() == naam)


def wijn(naam: str):
    return next(r for r in regels(winkel.WineRij) if r.titel.text() == naam)


def kopjes() -> list[str]:
    return [lab.text() for k in w.lokaal_kaarten for lab in k.findChildren(QLabel) if lab.property("rol") == "kop3"]


def zichtbaar(widget) -> bool:
    return widget.isVisibleTo(w)


def melding() -> tuple[str, str]:
    return w.melding.tekst.text(), w.melding.soort


naar_windows()
_alt = regels(winkel.AlternatiefRij)
_wijn = regels(winkel.WineRij)
_knoppen = [b.text() for k in w.lokaal_kaarten for b in k.findChildren(winkel.Knop)]
klopt(w.kop.text() == "Windows-programma's"
      and kopjes() == ["Gebruikte je dit op Windows?", "Echte Windows-programma's"]
      and "Een Windows-programma installeren…" in _knoppen and "Onderdelen en instellingen" in _knoppen,
      f"pagina: de kaart met de twee knoppen, dan 'Gebruikte je dit op Windows?' en 'Echte Windows-programma's' (nog "
      f"geen 'Je Windows-programma's': er is er nog geen) ({kopjes()})")
klopt([r.titel.text() for r in _alt] == [a["naam"] for a in data["alternatieven"]]
      and [r.titel.text() for r in _wijn] == ["Notepad++", "7-Zip", "WinMerge"],
      "pagina: elke app uit windows-apps.json als regel, en de drie echte Windows-programma's")
klopt(alt("LibreOffice").uitleg.text() == "Voor Microsoft Office (Word, Excel, PowerPoint). Opent en bewaart .docx, "
      ".xlsx en .pptx. De echte Office in je browser staat bij Microsoft 365."
      and alt("Kate").uitleg.text().startswith("Voor Notepad++ / Kladblok. ")
      and wijn("WinMerge").uitleg.text() == "Twee bestanden of mappen naast elkaar vergelijken.",
      f"pagina: onder de naam waarvoor hij is ('Voor Paint.') en wat hij doet ({alt('Kate').uitleg.text()!r})")
klopt(all(b.accessibleDescription() == r.titel.text() for r in _alt + _wijn for b in r.acties),
      "pagina: elke knop zegt de schermlezer bij welke app hij hoort (U482)")
_lo, _gimp, _kate = alt("LibreOffice"), alt("GIMP"), alt("Kate")
klopt(_lo.knop.text() == "Installeren" and _lo.knop.property("soort") == "hoofd" and _lo.knop.isEnabled()
      and not zichtbaar(_lo.weg)
      and _gimp.knop.text() == "Openen" and _gimp.knop.property("soort") == "rand" and zichtbaar(_gimp.weg)
      and _kate.knop.text() == "Openen" and not zichtbaar(_kate.weg)
      and all(r.knop.text() == "Installeren" and r.knop.isEnabled() for r in _wijn),
      "pagina: nog niet erop = Installeren; een Flatpak = Verwijderen en Openen; in BugOS zelf (Kate) = alleen Openen")
gestart.clear()
_gimp.knop.click()
_kate.knop.click()
klopt(gestart == [("flatpak", "run", "org.gimp.GIMP"), ("kioclient", "exec", str(APPS / "org.kde.kate.desktop"))],
      f"Openen: een Flatpak met flatpak run, een programma van BugOS zelf zoals het startmenu ({gestart})")

# Installeren met flatpak, zoals elke app in de Winkel: meteen 'Installeren…', daarna Openen. Since the install queue
# the other rows stay available while this one installs: what you click there joins the queue (test_store_queue.py).
gestart.clear()
LOG.write_text("")
_lo.knop.click()
_bezig = (_lo.knop.text().startswith("Installeren") and not _lo.knop.isEnabled() and w.bezig_met == _lo.app["id"]
          and alt("KolourPaint").knop.isEnabled() and _gimp.weg.isEnabled())
wacht(lambda: w.bezig_met is None and w.proces.state() == w.proces.ProcessState.NotRunning)
even(100)
_lo = alt("LibreOffice")
klopt(_bezig and _lo.knop.text() == "Openen" and zichtbaar(_lo.weg)
      and "install --system -y flathub org.libreoffice.LibreOffice" in LOG.read_text()
      and melding()[1] == "goed" and "LibreOffice" in melding()[0],
      f"Install: with flatpak (the Store), 'Installeren…', the other rows stay available (queue); then Open and "
      f"Remove ({melding()})")
_echt_exec = bugos_shell.VraagDialoog.exec
bugos_shell.VraagDialoog.exec = lambda self: bugos_shell.QDialog.DialogCode.Accepted
LOG.write_text("")
alt("GIMP").weg.click()
_bezig = alt("GIMP").knop.text().startswith("Verwijderen") and not zichtbaar(alt("GIMP").weg)
wacht(lambda: w.bezig_met is None and w.proces.state() == w.proces.ProcessState.NotRunning)
even(100)
bugos_shell.VraagDialoog.exec = _echt_exec
klopt(_bezig and alt("GIMP").knop.text() == "Installeren" and not zichtbaar(alt("GIMP").weg)
      and "uninstall -y org.gimp.GIMP" in LOG.read_text(),
      "Verwijderen: na de vraag van de Winkel met flatpak; daarna weer Installeren")

# Een echt Windows-programma zonder Wine op de computer: meteen zeggen, niets downloaden.
NET["gevraagd"].clear()
gestart.clear()
wijn("7-Zip").knop.click()
even(50)
klopt(melding()[1] == "fout" and "nog niet klaar" in melding()[0] and NET["gevraagd"] == [] and gestart == []
      and getattr(w, "wine_bezig", None) is None and wijn("7-Zip").knop.text() == "Installeren",
      f"Echt Windows-programma zonder Wine: een melding, en er wordt niets gedownload ({melding()})")

zet_wine(TMP)
_zip = os.urandom(1_100_000)
NET["api"]["ip7z/7zip"] = release("ip7z/7zip", "26.06", [("7z2606-x64.exe", _zip, None),
                                                          ("7z2606-arm64.exe", b"arm", None)], traag=0.04)
NET["gevraagd"].clear()
gestart.clear()
meldingen.clear()
LOG.write_text("")
wijn("7-Zip").knop.click()
_direct = (wijn("7-Zip").knop.text().startswith("Bezig") and not wijn("7-Zip").knop.isEnabled()
           and not wijn("WinMerge").knop.isEnabled() and melding()[1] == "bezig")
_onderweg = wacht(lambda: "%" in wijn("7-Zip").knop.text() and "wordt gedownload" in melding()[0], 10000)
_tijdens = (wijn("7-Zip").knop.text(), melding()[0])
wacht(lambda: any(a[0] == "bugos-exe" for a in gestart), 20000)
even(50)
_cachemap = Path(os.environ["XDG_CACHE_HOME"]) / "bugos" / "windows"
_doel = _cachemap / "7-zip-26.06-setup.exe"
_goed = [m for m in meldingen if m[1] == "goed"]
klopt(_direct and _onderweg and gestart == [("bugos-exe", "--install", str(_doel))] and _doel.read_bytes() == _zip
      and not list(_cachemap.glob("*.part")) and _goed and "gedownload en gecontroleerd" in _goed[0][0],
      f"Echt Windows-programma: op de achtergrond downloaden met 'Bezig… %' (ook de melding), één tegelijk, en pas "
      f"na de controle bugos-exe met het installatieprogramma ({_tijdens}, {gestart}, {_goed[:1]})")
wacht(lambda: "bugos-exe" in LOG.read_text(), 10000)
klopt(f"bugos-exe {_doel} {sha(_zip)}" in LOG.read_text(),
      "Echt Windows-programma: bugos-exe kreeg precies het gecontroleerde bestand")
# Het nep-installatieprogramma zet het programma in de lijst van Wine en een starter in het startmenu. De Winkel
# ziet de starter, leest de lijst opnieuw en zegt dan Openen.
_klaar = wacht(lambda: wijn("7-Zip").knop.text() == "Openen" and "7-Zip is geïnstalleerd" in melding()[0], 20000)
_lokaal = [r.titel.text() for r in regels(winkel.LokaleRij)]
klopt(_klaar and melding() == ("7-Zip is geïnstalleerd. Je vindt het in het startmenu.", "goed")
      and "Je Windows-programma's" in kopjes() and "7-Zip 26.06 (x64)" in _lokaal,
      f"Echt Windows-programma: na het installeren Openen, een melding, en het staat bij 'Je Windows-programma's' "
      f"({wijn('7-Zip').knop.text()!r}, {melding()}, {_lokaal})")
gestart.clear()
wijn("7-Zip").knop.click()
_starter = Path(os.environ["XDG_DATA_HOME"]) / "applications/wine/Programs/7-Zip/7-Zip File Manager.desktop"
klopt(gestart == [("kioclient", "exec", str(_starter))],
      f"Echt Windows-programma: Openen start het programma zelf, met zijn starter uit het startmenu ({gestart})")

# Fouten: de vingerafdruk klopt niet of ontbreekt, te vaak gevraagd, geen internet. Steeds: een melding, niets
# gestart, niets in de cache, en de knop weer Installeren.
_np_data = os.urandom(200_000)
NET["api"]["notepad-plus-plus/notepad-plus-plus"] = release(
    "notepad-plus-plus/notepad-plus-plus", "v8.9.9.1",
    [("npp.8.9.9.1.Installer.x64.exe", _np_data, f"sha256:{sha(b'een ander bestand')}")])
NET["api"]["WinMerge/winmerge"] = release("WinMerge/winmerge", "v2.16.60.2",
                                          [("WinMerge-2.16.60.2-x64-Setup.exe", b"winmerge", "")])


def probeer(naam: str) -> tuple[str, str]:
    gestart.clear()
    NET["gevraagd"].clear()
    wijn(naam).knop.click()
    wacht(lambda: w.wine_bezig is None, 15000)
    even(50)
    return melding()


_m = probeer("Notepad++")
klopt(_m[1] == "fout" and "klopt niet" in _m[0] and gestart == [] and not list(_cachemap.glob("notepad*"))
      and wijn("Notepad++").knop.text() == "Installeren" and wijn("Notepad++").knop.isEnabled(),
      f"Fout: de vingerafdruk klopt niet: weggegooid, niets gestart ({_m})")
_m = probeer("WinMerge")
klopt(_m[1] == "fout" and "kan niet controleren" in _m[0] and gestart == []
      and not [g for g in NET["gevraagd"] if "/releases/download/" in g[0]],
      f"Fout: geen vingerafdruk bij GitHub: niet eens downloaden, niets gestart ({_m})")
NET["api"]["notepad-plus-plus/notepad-plus-plus"] = HTTPError(
    "x", 403, "F", koppen({"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": int(time.time()) + 20 * 60}),
    io.BytesIO(b""))
_m = probeer("Notepad++")
klopt(_m[1] == "fout" and "minuten nog eens" in _m[0] and gestart == [],
      f"Fout: te vaak gevraagd bij GitHub: zeggen wanneer het weer kan ({_m})")
NET["api"]["WinMerge/winmerge"] = URLError("geen netwerk")
_m = probeer("WinMerge")
klopt(_m[1] == "fout" and "geen verbinding met internet" in _m[0] and gestart == []
      and wijn("WinMerge").knop.text() == "Installeren",
      f"Fout: geen internet: zeggen, en het kan meteen opnieuw ({_m})")

# Een installatieprogramma zonder snelkoppeling (die zette je uit): Wine maakt geen starter. De Winkel leest de lijst
# van Wine dan toch zo nu en dan (HERLAAD_S) en ziet het zo ook; Openen opent dan het venster met je
# Windows-programma's (er is geen starter om te openen).
NET["api"]["WinMerge/winmerge"] = release("WinMerge/winmerge", "v2.16.60.2",
                                          [("WinMerge-2.16.60.2-x64-Setup.exe", os.urandom(150_000), None)])
os.environ["NEP_GEEN_STARTER"] = "1"
wa.HERLAAD_S = 0.5
gestart.clear()
wijn("WinMerge").knop.click()
_klaar = wacht(lambda: wijn("WinMerge").knop.text() == "Openen" and "WinMerge is geïnstalleerd" in melding()[0],
               20000)
os.environ.pop("NEP_GEEN_STARTER")
_exe = [a for a in gestart if a[0] == "bugos-exe"]
_m = melding()
gestart.clear()
wijn("WinMerge").knop.click()
klopt(_klaar and len(_exe) == 1 and gestart == [("bugos-windows",)] and wa.starter(WM) is None
      and _m == ("WinMerge is geïnstalleerd.", "goed"),
      f"Zonder snelkoppeling: de Winkel ziet het toch (de lijst van Wine zo nu en dan), zegt niet 'in het "
      f"startmenu', en Openen opent het venster met je Windows-programma's ({_m}, {gestart})")
w.close()
even(100)

# ============================================================== C. past alles? ===
for _naam, _problemen, _klaar, _aantal in schermtest():
    klopt(_klaar and _aantal >= len(data["alternatieven"]) + 3 and not _problemen,
          f"T-FIT {_naam}: de pagina Windows-programma's past op 1280x800 ({_aantal} regels): niets schuift opzij, "
          f"niets afgeknipt, geen knop te smal, ook tijdens het installeren"
          + "".join(f"\n        {x}" for x in _problemen[:20]))

print(f"\n{fouten} fout(en)")
sys.exit(1 if fouten else 0)
