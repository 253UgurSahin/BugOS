#!/usr/bin/env python3
"""Test van de BugOS-bestandskiezer (bugos_kiezer) en zijn portal voor apps uit de Winkel (bugos_kiezer_portal).

Er verandert niets aan je computer: alles draait zonder scherm (Qt 'offscreen'), in een tijdelijke thuismap, en op
een eigen tijdelijke D-Bus (dit bestand start zichzelf opnieuw onder dbus-run-session). Een tweede D-Bus-verbinding
in dit proces speelt xdg-desktop-portal na: die roept org.freedesktop.impl.portal.FileChooser aan, precies zoals de
echte (dezelfde handle-paden, dezelfde opties), en kijkt het antwoord na. Een derde 'speelt' KDE's portal (de noodweg).

Wat er getest wordt:
  1. wat BugOS neerlegt: bugos.portal, de D-Bus-dienst, de regel in /etc (FileChooser=bugos;kde;), het startpunt in
     /usr/libexec; en nergens in BugOS nog de bestandsdialoog van Qt (dat was het venster van KDE);
  2. de losse hulpjes: filters, hoofdletters, MIME, '_Openen', uri's, extensies, vrije namen, onthouden;
  3. het venster zoals BugOS-apps het gebruiken (kies_bestand, kies_bestanden, bewaar_als, kies_map): filters, opslaan
     met 'Vervangen?', een plek typen, Enter en Escape, terug/omhoog, Ctrl+H, zoeken, een USB-stick, een nieuwe map,
     de compacte lijst, een lege map, licht/donker;
  4. past het venster op 1280 x 800 bij 75, 100, 125 en 150 % (en met grote letters), in het Engels en het Nederlands;
  5. de portal: OpenFile, SaveFile, SaveFiles, Close (ook tijdens 'Vervangen?'), writable=true, de antwoordcodes, twee
     vragen tegelijk, rare opties, de noodweg via KDE, en het echte startpunt (main) dat vanzelf weer stopt.

Gebruik:  python3 tools/test_kiezer.py        (in CI: /usr/bin/python3, met python3-gi, dbus en PySide6)
          python3 tools/test_kiezer.py --pas 1.5 [--groot]   (alleen de schermtest bij 150 %, drukt 'PAS ...' af)
"""

from __future__ import annotations

import configparser
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
PY = SYSTEM / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
SCHERM = (1280, 800)
TAAKBALK, TITELBALK = 48, 30    # zoals tools/test_native_layout.py: de taakbalk en de titelbalk van KWin


# ===================================================================== schermtest (in een eigen proces) ===

def pas(groot: bool) -> int:
    """Bouw het venster in een paar standen en druk af wat niet past ('PAS staat wat'). Dezelfde regels als kijk() in
    tools/test_native_layout.py, plus: een keuzelijst niet smaller dan hij mag, de rode knop in beeld, en genoeg
    tegels of regels om te kiezen (op 150 % met grote letters de compacte lijst)."""
    from PySide6.QtCore import QEventLoop, QPoint, QRect, QTimer
    from PySide6.QtWidgets import (
        QAbstractItemView, QAbstractScrollArea, QApplication, QComboBox, QLabel, QPushButton, QWidget,
    )

    import bugos_ui
    if groot:
        bugos_ui.letter_schaal = lambda _f: 1.5     # zoals KDE 'Grote letters' (12 punten in plaats van 10)
    app = bugos_ui.maak_app("bugos-kiezer", "bugos-kiezer", ["test"])
    import bugos_kiezer as bk
    from bugos_drives import Schijf
    stick = Path(os.environ["HOME"]).parent / "stick"
    bk.schijven = lambda: [Schijf(apparaat="/dev/sdb1", naam="USB-stick van Bugie met een lange naam", soort="stick",
                                  station="/dev/sdb", wortel=str(stick))]

    def wacht(ms: int = 250) -> None:
        lus = QEventLoop()
        QTimer.singleShot(ms, lus.quit)
        lus.exec()

    docs = Path(os.environ["HOME"]) / "Documents"
    t = bugos_ui.t
    lang = docs / "Schoolwerk 2026" / "Geschiedenis werkstuk" / "Bronnen en afbeeldingen"
    filters = bk.filters_uit_qt(t("Afbeeldingen (*.png *.jpg *.jpeg *.webp *.bmp);;Alle bestanden (*)",
                                  "Images (*.png *.jpg *.jpeg *.webp *.bmp);;All files (*)"))
    keuzes = [bk.Keuze("enc", "Codering", [("utf8", "Unicode (UTF-8)"), ("l1", "West-Europees (ISO-8859-15)")], "utf8"),
              bk.Keuze("ro", "Alleen lezen openen", [], "false"),
              bk.Keuze("ext", "Automatische extensie voor de bestandsnaam", [], "true")]
    staten = [
        ("open", bk.Opdracht("open", t("Een Windows-programma kiezen", "Choose a Windows program"), docs,
                             filters=filters, sleutel="layout/open")),
        ("diep", bk.Opdracht("open", t("Kies een foto", "Choose a photo"), lang, filters=filters,
                             sleutel="layout/diep")),
        ("bewaar", bk.Opdracht("bewaar", t("Opslaan als", "Save as"), docs, naam="Schermafbeelding 2026-11-30 18.40.12.png",
                               filters=filters, sleutel="layout/bewaar")),
        ("map", bk.Opdracht("map", t("Een map kiezen", "Choose a folder"), docs, sleutel="layout/map")),
        ("portal", bk.Opdracht("bewaar", "Opslaan als", docs, map_vast=True, naam="Verslag.odt", filters=filters,
                               keuzes=keuzes, app_naam="LibreOffice Writer", extensie=False, sleutel="layout/portal")),
        ("meer", bk.Opdracht("bewaar_meer", "Bijlagen bewaren", docs, map_vast=True, app_naam="Thunderbird",
                             namen=[f"Bijlage {i}.pdf" for i in range(6)], sleutel="layout/meer")),
        # B479: the line about damaged names above the list, and in the middle when there is nothing else.
        ("names", bk.Opdracht("open", t("Kies een foto", "Choose a photo"), docs / "Old photos", map_vast=True, app_naam="LibreOffice Writer",
                              filters=filters, sleutel="layout/names")),
        ("only names", bk.Opdracht("open", t("Kies een foto", "Choose a photo"), docs / "Old photos" / "1998", map_vast=True,
                                   filters=filters, sleutel="layout/only")),
    ]
    for staat, o in staten:
        v = bk.KiesVenster(None, o)
        bugos_ui.pas_in_scherm(v)     # zoals uitvoeren() het doet: nooit groter dan het scherm (U133)
        v.show()
        wacht(600)
        scherm = v.screen() or QApplication.primaryScreen()
        hoog = scherm.geometry().height() - TAAKBALK - TITELBALK
        breed = scherm.geometry().width()
        fout: list[str] = []
        if v.width() > breed or v.height() > hoog:
            fout.append(f"venster {v.width()}x{v.height()} > {breed}x{hoog}")
        for w in v.findChildren(QWidget):
            if not w.isVisible() or w.visibleRegion().isEmpty():
                continue
            if isinstance(w, QAbstractScrollArea) and not isinstance(w, QAbstractItemView):
                if w.horizontalScrollBar().maximum() > 1:
                    fout.append(f"schuift opzij ({type(w).__name__})")
            elif isinstance(w, QLabel) and w.text() and w.wordWrap() and (w.pixmap() is None or w.pixmap().isNull()):
                if w.heightForWidth(w.width()) > w.height() + 1:
                    fout.append(f"tekst afgeknipt {w.text()[:30]!r}")
            elif isinstance(w, QPushButton) and w.text() and w.sizeHint().width() > w.width() + 1:
                fout.append(f"knop te smal {w.text()[:30]!r} {w.width()}<{w.sizeHint().width()}")
            elif isinstance(w, QComboBox) and w.minimumSizeHint().width() > w.width() + 1:
                fout.append(f"keuzelijst te smal {w.currentText()[:20]!r} {w.width()}<{w.minimumSizeHint().width()}")
        if v.ja.visibleRegion().isEmpty() or not v.rect().contains(QRect(v.ja.mapTo(v, QPoint(0, 0)), v.ja.size())):
            fout.append("rode knop niet (helemaal) in beeld")
        # Het pad bovenin past in zijn vak (de kruimels samen niet breder dan de balk).
        knoppen = [v.pad_lay.itemAt(i).widget() for i in range(v.pad_lay.count())]
        som = sum(k.sizeHint().width() for k in knoppen if isinstance(k, QPushButton)) + \
            14 * max(0, len([k for k in knoppen if isinstance(k, QPushButton)]) - 1)
        if som > v.pad_vak.width():
            fout.append(f"pad te breed {som}>{v.pad_vak.width()}")
        # Genoeg om te kiezen: anderhalve rij tegels, of (de compacte lijst) twee regels.
        vlak = v.lijst.viewport().height()
        nodig = 1.5 * bk.TegelTekenaar.maat().height() if v._weergave_nu == "tegels" else 2 * bk.RijTekenaar.hoogte()
        if vlak + 1 < nodig:
            fout.append(f"te weinig ruimte voor de {v._weergave_nu} ({vlak} < {nodig:.0f})")
        for f in fout:
            print(f"PAS {staat} {f}", flush=True)
        print(f"KLAAR {staat} {v._weergave_nu} {v.width()}x{v.height()} vlak={vlak}", flush=True)
        v.reject()
        wacht(50)
    del app
    sys.stdout.flush()
    os._exit(0)


if len(sys.argv) > 2 and sys.argv[1] == "--pas":
    sys.exit(pas(groot="--groot" in sys.argv))


# ===================================================================== in dit proces (op een eigen D-Bus) ===

if os.environ.get("BUGOS_KIEZER_TEST_BUS") != "1":
    # Nooit op de echte sessiebus: een echte portal (of de echte BugOS-kiezer) zou dan meedoen.
    if not shutil.which("dbus-run-session"):
        print("FOUT  dbus-run-session ontbreekt (pakket dbus): de portal kan niet getest worden")
        sys.exit(1)
    sys.exit(subprocess.call(["dbus-run-session", "--", sys.executable, __file__, *sys.argv[1:]],
                             env=dict(os.environ, BUGOS_KIEZER_TEST_BUS="1")))

TMP = Path(tempfile.mkdtemp(prefix="bugos-kiezer-test-"))
THUIS = TMP / "thuis"
for m in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", ".config"):
    (THUIS / m).mkdir(parents=True, exist_ok=True)
DOCS = THUIS / "Documents"
DOWN = THUIS / "Downloads"
for n in ("a.txt", "b c.txt", "foto.png", "Verslag.txt", "een.txt", "FOTO2.JPG", ".verborgen.txt"):
    (DOCS / n).write_text("x")
(DOCS / "Werk").mkdir()
(DOCS / "Leeg").mkdir()
(DOWN / "setup.exe").write_text("x")
os.environ.pop("LANGUAGE", None)
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), XDG_DATA_HOME=str(THUIS / ".local/share"),
                  XDG_CACHE_HOME=str(THUIS / ".cache"), BUGOS_THEMA="licht", BUGOS_MEERDERE="1", BUGOS_LSBLK="",
                  LANG="nl_NL.UTF-8", LC_ALL="nl_NL.UTF-8", BUGOS_KIEZER_STIL_MS="600000",
                  BUGOS_LETTERS=str(SYSTEM / "usr" / "share" / "fonts" / "bugos"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import gi  # noqa: E402

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402
from PySide6.QtCore import QAbstractEventDispatcher, QElapsedTimer, QEventLoop, QItemSelectionModel, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QAction, QShortcut  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import bugos_ui  # noqa: E402
import bugos_kiezer as bk  # noqa: E402
import bugos_kiezer_portal as kp  # noqa: E402

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


# ===================================================================== 1. wat BugOS neerlegt ===

def ini(pad: Path) -> configparser.ConfigParser:
    c = configparser.ConfigParser(interpolation=None, strict=False)
    c.optionxform = str   # hoofdletters in sleutels tellen (DBusName, SystemdService)
    c.read(pad, encoding="utf-8")
    return c


_portal = ini(SYSTEM / "usr/share/xdg-desktop-portal/portals/bugos.portal")
klopt(_portal.get("portal", "DBusName", fallback="") == kp.NAAM
      and _portal.get("portal", "Interfaces", fallback="").split(";") == [kp.FC, kp.AC, ""]
      and not _portal.has_option("portal", "UseIn"),
      "bugos.portal: de D-Bus-naam van de kiezer, FileChooser and AppChooser, zonder het verouderde UseIn")
_dienst = ini(SYSTEM / f"usr/share/dbus-1/services/{kp.NAAM}.service")
_unit = _dienst.get("D-BUS Service", "SystemdService", fallback="")
klopt(_dienst.get("D-BUS Service", "Name", fallback="") == kp.NAAM
      and _dienst.get("D-BUS Service", "Exec", fallback="") == "/usr/libexec/bugos-kiezer-portal"
      and (not _unit or (SYSTEM / "usr/lib/systemd/user" / _unit).is_file()),
      "D-Bus-dienst: dezelfde naam, start /usr/libexec/bugos-kiezer-portal (een systemd-eenheid alleen als die er is)")
_regel = ini(SYSTEM / "etc/xdg-desktop-portal/kde-portals.conf")
klopt(_regel.sections() == ["preferred"]
      and dict(_regel["preferred"]) == {"default": "kde", "org.freedesktop.impl.portal.Settings": "kde;gtk;",
                                        "org.freedesktop.impl.portal.Secret": "kwallet",
                                        "org.freedesktop.impl.portal.Notification": "plasmanotify",
                                        "org.freedesktop.impl.portal.FileChooser": "bugos;kde;",
                                        "org.freedesktop.impl.portal.AppChooser": "bugos;kde;",
                                        "org.freedesktop.impl.portal.Print": "bugosprint;kde;"},
      "kde-portals.conf in /etc: KDE's eigen regels (ook Notification=plasmanotify voor de schil) plus FileChooser=bugos;kde, AppChooser=bugos;kde and Print=bugosprint;kde")
_start = SYSTEM / "usr/libexec/bugos-kiezer-portal"
_bouw = (ROOT / "build_files" / "build.sh").read_text(encoding="utf-8")
klopt(_start.is_file() and _start.read_text(encoding="utf-8").startswith("#!/usr/bin/python3")
      and "bugos_kiezer_portal" in _start.read_text(encoding="utf-8") and os.access(_start, os.X_OK)
      and "/usr/libexec/bugos-*" in _bouw,
      "startpunt /usr/libexec/bugos-kiezer-portal: Python, uitvoerbaar (ook in de image: chmod bugos-* in build.sh)")
# Geen bestandsdialoog van Qt meer in BugOS: die toonde in Plasma het venster van KDE ('niet-BugOS verkenner').
# Alle Python van BugOS: de onderdelen, en de programma's in /usr/bin en /usr/libexec die met Python starten.
_qt_dialoog = re.compile(r"QFile" + r"Dialog")   # (zo gesplitst staat het woord niet letterlijk in deze test)
_bronnen = sorted(PY.glob("*.py")) + [p for p in sorted((SYSTEM / "usr/bin").glob("*")) + sorted(
    (SYSTEM / "usr/libexec").glob("*")) if p.is_file() and p.read_bytes()[:40].startswith(b"#!/usr/bin/python3")]
_over = [str(p.relative_to(ROOT)) for p in _bronnen if _qt_dialoog.search(p.read_text(encoding="utf-8", errors="ignore"))]
klopt(len(_bronnen) > 50 and not _over, f"nergens meer de bestandsdialoog van Qt/KDE in BugOS ({_over})")
_plekken = {
    "usr/bin/bugos-android": "kiezer.kies_bestand(", "usr/bin/bugos-knip": "kiezer.bewaar_als(",
    "usr/bin/bugos-quarantaine": "bugos_kiezer.kies_bestand(",
    "usr/lib/bugos/python/bugos_settings_wine.py": "kiezer.kies_bestand(",
    "usr/lib/bugos/python/bugos_settings_account.py": "kiezer.kies_bestand(",
    "usr/lib/bugos/python/bugos_settings_meldingen.py": "kiezer.kies_bestand(",
    "usr/lib/bugos/python/bugos_settings_netwerk.py": "kiezer.kies_bestand(",
    "usr/lib/bugos/python/bugos_settings_scherm.py": "kiezer.kies_bestand(",
}
_mist = [p for p, aanroep in _plekken.items() if aanroep not in (SYSTEM / p).read_text(encoding="utf-8")]
_winkel = (SYSTEM / "usr/bin/bugos-store").read_text(encoding="utf-8")
klopt(not _mist and _winkel.count("kiezer.kies_bestand(") == 2,
      f"elke plek die een bestand liet kiezen, gebruikt nu de BugOS-kiezer (ook kies_exe en kies_apk in de Winkel) {_mist}")


# ===================================================================== 2. losse hulpjes ===

f = bk.filters_uit_qt("Afbeeldingen (*.png *.JPG);;Alle bestanden (*)")
klopt([x.naam for x in f] == ["Afbeeldingen", "Alle bestanden"] and f[0].patronen == ((0, "*.png"), (0, "*.JPG")),
      "filters: de schrijfwijze van Qt ('Naam (*.a *.b);;...') wordt Filters")
klopt(bk.filters_uit_qt("*.exe *.msi")[0].patronen == ((0, "*.exe"), (0, "*.msi")) and bk.filters_uit_qt("") == [],
      "filters: zonder haakjes zijn de woorden de patronen; leeg is geen filter")
klopt(bk.past("/x/FOTO.jpg", f[0]) and not bk.past("/x/brief.odt", f[0]) and bk.past("/x/brief.odt", f[1])
      and bk.past("/x/a.png", None),
      "filters: hoofdletters tellen niet (FOTO.jpg past bij *.JPG); zonder filter past alles")
klopt(bk.past("/x/a.png", bk.Filter("Beeld", ((1, "image/*"),))) and not bk.past("/x/a.txt", bk.Filter("B", ((1, "image/*"),)))
      and bk.past("/x/a.txt", bk.Filter("T", ((1, "text/plain"),))),
      "filters: een MIME-soort, ook met joker (image/*)")
klopt(bk.ezelsbrug("_Openen") == "&Openen" and bk.ezelsbrug("Op__slaan") == "Op_slaan" and bk.ezelsbrug("A&B") == "A&&B",
      "accept_label: '_Openen' (GTK) wordt '&Openen' voor Qt; een & blijft zichtbaar")
klopt(bk.naar_uri(Path("/tmp/b c#1.txt")) == "file:///tmp/b%20c%231.txt", "uri: file:// met %20 en %23")
klopt([bk.split_ending(n) for n in ("Foto.PNG", "backup.TAR.gz", "Verslag", ".gitignore", "a.b.tar", "b.")]
      == [("Foto", ".PNG"), ("backup", ".TAR.gz"), ("Verslag", ""), (".gitignore", ""), ("a.b", ".tar"), ("b.", "")],
      "B303: the ending of a name, .tar.gz is one")
klopt(bk.met_extensie(Path("/x/Verslag"), bk.Filter("PNG", ((0, "*.png"),))).name == "Verslag.png"
      and bk.met_extensie(Path("/x/a.PNG"), bk.Filter("PNG", ((0, "*.png"),))).name == "a.PNG"
      and bk.met_extensie(Path("/x/a"), bk.Filter("Alles", ((0, "*"),))).name == "a",
      "opslaan: de extensie van het filter erachter, alleen als die ontbreekt (niet bij '*')")
klopt([p.name for p in (bk.vrije_naam_bij(DOCS / "een.txt", set()),
                        bk.vrije_naam_bij(DOCS / "een.txt", {DOCS / "een (2).txt"}),
                        bk.vrije_naam_bij(DOCS / "nieuw.txt", {DOCS / "nieuw.txt"}))]
      == ["een (2).txt", "een (3).txt", "nieuw (2).txt"],
      "vrije namen: nooit een bestaand bestand, en ook niet twee keer dezelfde naam in één vraag")
_long = DOCS / ("n" * 251 + ".txt")
klopt([(len(p.name), p.name[-8:]) for p in (bk.vrije_naam_bij(_long, {_long}),
                                            bk.vrije_naam_bij(_long, {_long, DOCS / ("n" * 247 + " (2).txt")}))]
      == [(255, " (2).txt"), (255, " (3).txt")], "B391: free names fit (255 bytes) when the file has a long name")
klopt(bk._map_en_naam(str(DOCS / "a.txt")) == (DOCS, "a.txt") and bk._map_en_naam(str(DOCS)) == (DOCS, "")
      and bk._map_en_naam(str(DOCS / "Nieuw.png")) == (DOCS, "Nieuw.png") and bk._map_en_naam(None) == (None, ""),
      "net als Qt: een pad met een bestandsnaam is die map en die naam")
for i in range(205):
    bk.onthoud_map(f"app{i}", DOCS)
bk.onthoud_map("app0", DOWN)
_mappen = bk.lees_config()["mappen"]
klopt(len(_mappen) == 200 and list(_mappen)[-1] == "app0" and _mappen["app0"] == str(DOWN) and "app1" not in _mappen,
      "onthouden: hoogstens 200 apps, de nieuwste achteraan, de oudste eruit")
klopt(bk.laatste_map("app0") == DOWN and bk.laatste_map("bestaat-niet") is None, "onthouden: de laatste map per app")
bk.onthoud_map("weg", TMP / "bestaat-niet")
klopt(bk.laatste_map("weg") is None, "onthouden: een map die er niet meer is (een stick die eruit is) telt niet")
(THUIS / ".config" / "bugos" / "kiezer.json").write_text("{kapot")
klopt(bk.lees_config() == {} and bk.laatste_map("app0") is None, "onthouden: een kapot bestand laat niets vallen")
(THUIS / ".config" / "bugos" / "kiezer.json").unlink()
klopt(bk.begin_map(bk.Opdracht("open")) == DOWN and bk.begin_map(bk.Opdracht("bewaar")) == DOCS,
      "begin: zonder iets Downloads bij openen, Documenten bij opslaan")
bk.onthoud_map("x", DOWN)
klopt(bk.begin_map(bk.Opdracht("open", map_=DOCS, sleutel="x")) == DOWN
      and bk.begin_map(bk.Opdracht("open", map_=DOCS, map_vast=True, sleutel="x")) == DOCS,
      "begin: een BugOS-app begint waar je was; een app via de portal begint waar hij zelf zegt")


# ===================================================================== 3. het venster (BugOS-apps) ===

app = bugos_ui.maak_app("bugos-kiezer-test", "bugos-kiezer", ["test"])
app.setQuitOnLastWindowClosed(False)
bk.schijven = lambda: []        # geen echte lsblk in de test (de USB-stick krijgt hieronder een eigen nep-schijf)
echte_vraag_ja, echte_vraag_tekst = bk.vraag_ja, bk.vraag_tekst


def wacht_tot(vw, ms: int = 5000) -> bool:
    klok = QElapsedTimer()
    klok.start()
    while not vw() and klok.elapsed() < ms:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)
    return bool(vw())


def even(ms: int = 150) -> None:
    wacht_tot(lambda: False, ms)


def venster():
    vs = [w for w in QApplication.topLevelWidgets() if isinstance(w, bk.KiesVenster) and w.isVisible()]
    return vs[-1] if vs else None


def namen_in_beeld(v) -> list[str]:
    m, wortel = v.lijst.model(), v.lijst.rootIndex()
    return sorted(Path(m.index(r, 0, wortel).data(bk.PAD_ROL)).name for r in range(m.rowCount(wortel)))


def kies_tegels(v, *namen: str) -> None:
    sel = v.lijst.selectionModel()
    sel.clear()
    wortel = v.lijst.rootIndex()
    for r in range(v.sorteer.rowCount(wortel)):
        idx = v.sorteer.index(r, 0, wortel)
        if Path(idx.data(bk.PAD_ROL)).name in namen:
            sel.select(idx, QItemSelectionModel.SelectionFlag.Select)


def tijdens(doe) -> None:
    """Straks, zodra het venster openstaat (een BugOS-app wacht in exec()), doe(venster) en klik dan wat de test wil.
    Gaat er iets mis, dan Annuleren: anders bleef de test eeuwig wachten."""
    def stap() -> None:
        v = venster()
        if v is None:
            QTimer.singleShot(20, stap)
            return
        try:
            doe(v)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            if v.isVisible():
                v.reject()
    QTimer.singleShot(0, stap)


# a. Eén bestand openen met een filter; daarna begint het venster in die map (onthouden per app en titel).
gezien: dict = {}


def open_a(v) -> None:
    gezien["geladen"] = wacht_tot(lambda: "a.txt" in namen_in_beeld(v))
    gezien["namen"] = namen_in_beeld(v)
    gezien["titel"], gezien["knop"] = v.windowTitle(), v.ja.text()
    kies_tegels(v, "a.txt")
    gezien["veld"] = v.naam.text()
    v.ja.click()


tijdens(open_a)
uit = bk.kies_bestand(None, "Een tekst kiezen", str(DOCS), "Tekst (*.txt);;Alles (*)")
klopt(gezien.get("geladen") and "foto.png" not in gezien["namen"] and "Werk" in gezien["namen"]
      and ".verborgen.txt" not in gezien["namen"],
      f"kies_bestand: begint in de map van de app; het filter verbergt foto.png, mappen blijven ({gezien.get('namen')})")
klopt(gezien.get("titel") == "Een tekst kiezen" and gezien.get("knop") == "Openen" and gezien.get("veld") == "a.txt",
      "kies_bestand: de titel van de app, 'Openen', en aanklikken zet de naam in het veld (zoals Windows)")
klopt(uit == str(DOCS / "a.txt") and isinstance(uit, str), f"kies_bestand: geeft het pad als tekst ({uit!r})")
tijdens(lambda v: (gezien.__setitem__("begin", v.huidig), v.reject()))
uit = bk.kies_bestand(None, "Een tekst kiezen", str(DOWN), "Tekst (*.txt)")
klopt(gezien.get("begin") == DOCS and uit == "", f"kies_bestand: begint waar je de vorige keer was; Annuleren geeft '' ({gezien.get('begin')})")
tijdens(lambda v: (gezien.__setitem__("begin", v.huidig), QTest.keyClick(v.lijst, Qt.Key.Key_Escape)))
uit = bk.kies_bestand(None, "Iets anders kiezen", str(DOWN))
klopt(gezien.get("begin") == DOWN and uit == "",
      "kies_bestand: een andere titel onthoudt een eigen map (begint in Downloads); Escape is Annuleren")


# b. Typen: een plek (~/, relatief) en Enter gaat erheen; een bestandsnaam en Enter kiest hem. Enter op een tegel.
def typen(v) -> None:
    wacht_tot(lambda: bool(namen_in_beeld(v)))
    v.naam.setText("~/Documents")
    QTest.keyClick(v.naam, Qt.Key.Key_Return)
    gezien["na_thuis"] = (v.huidig, v.naam.text())
    v.naam.setText("Werk")
    QTest.keyClick(v.naam, Qt.Key.Key_Return)
    gezien["na_werk"] = v.huidig
    v.terug()
    gezien["terug"] = v.huidig
    v.vooruit()
    gezien["vooruit"] = v.huidig
    v.omhoog()
    gezien["omhoog"] = v.huidig
    v.naam.setText("bestaat-niet.txt")
    QTest.keyClick(v.naam, Qt.Key.Key_Return)
    gezien["melding"] = v.melding.tekst.text() if v.melding.isVisible() else ""
    gezien["nog_open"] = v.isVisible()
    v.naam.setText("b c.txt")
    QTest.keyClick(v.naam, Qt.Key.Key_Return)


tijdens(typen)
uit = bk.kies_bestand(None, "Typen", str(DOWN))
klopt(gezien.get("na_thuis") == (DOCS, "") and gezien.get("na_werk") == DOCS / "Werk",
      f"typen: '~/Documents' en 'Werk' + Enter gaan naar die map, het veld is daarna leeg ({gezien.get('na_thuis')})")
klopt(gezien.get("terug") == DOCS and gezien.get("vooruit") == DOCS / "Werk" and gezien.get("omhoog") == DOCS,
      "terug, vooruit en omhoog")
klopt("bestaat-niet.txt" in gezien.get("melding", "") and gezien.get("nog_open"),
      f"typen: een naam die er niet is: een melding, het venster blijft open ({gezien.get('melding')!r})")
klopt(uit == str(DOCS / "b c.txt"), f"typen: een bestandsnaam + Enter kiest dat bestand ({uit!r})")


def enter_op_tegel(v) -> None:
    wacht_tot(lambda: "Werk" in namen_in_beeld(v))
    idx = v.sorteer.mapFromSource(v.model.index(str(DOCS / "Werk")))
    v.lijst.setCurrentIndex(idx)
    v.lijst.setFocus()
    QTest.keyClick(v.lijst, Qt.Key.Key_Return)          # een map: erin
    gezien["in_werk"] = v.huidig
    v.terug()
    wacht_tot(lambda: "een.txt" in namen_in_beeld(v))
    idx = v.sorteer.mapFromSource(v.model.index(str(DOCS / "een.txt")))
    v.lijst.setCurrentIndex(idx)
    QTest.keyClick(v.lijst, Qt.Key.Key_Return)          # een bestand: gekozen


tijdens(enter_op_tegel)
uit = bk.kies_bestand(None, "Enter", str(DOCS))
klopt(gezien.get("in_werk") == DOCS / "Werk" and uit == str(DOCS / "een.txt"),
      f"Enter op een tegel: een map gaat open, een bestand is gekozen ({uit!r})")


# c. Meer bestanden tegelijk; Ctrl+H (verborgen bestanden); zoeken en Escape (eerst het zoeken weg).
def meer(v) -> None:
    wacht_tot(lambda: "a.txt" in namen_in_beeld(v))
    v.wissel_verborgen()
    gezien["verborgen"] = wacht_tot(lambda: ".verborgen.txt" in namen_in_beeld(v))
    v.wissel_verborgen()
    v.zoek.setText("verslag")
    gezien["zoek"] = namen_in_beeld(v)
    QTest.keyClick(v.zoek, Qt.Key.Key_Escape)
    gezien["na_escape"] = (v.zoek.text(), v.isVisible())
    kies_tegels(v, "a.txt", "een.txt")
    gezien["veld"] = v.naam.text()
    v.ja.click()


tijdens(meer)
uit = bk.kies_bestanden(None, "Meer", str(DOCS), "Tekst (*.txt)")
klopt(gezien.get("verborgen"), "Ctrl+H: verborgen bestanden (met een punt ervoor) te zien")
klopt(gezien.get("zoek") == ["Verslag.txt"] and gezien.get("na_escape") == ("", True),
      f"zoeken in de map; Escape haalt eerst het zoeken weg, het venster blijft open ({gezien.get('zoek')})")
klopt(sorted(uit) == [str(DOCS / "a.txt"), str(DOCS / "een.txt")] and gezien.get("veld") == '"a.txt" "een.txt"',
      f"kies_bestanden: twee bestanden tegelijk ({uit})")
tijdens(lambda v: v.reject())
klopt(bk.kies_bestanden(None, "Meer", str(DOCS)) == [], "kies_bestanden: Annuleren geeft een lege lijst")


# B728: a hidden folder where you had been stayed in the list of the folder above it, and Ctrl+H did not hide it any more.
def in_hidden(v) -> None:
    def names(*want: str) -> list[str] | str:
        return "ok" if wacht_tot(lambda: namen_in_beeld(v) == sorted(want), 1500) else namen_in_beeld(v)

    seen = gezien["B728"] = [names("Trip")]
    v.ga_naar(v.huidig / ".secret")
    seen.append(names("deep"))
    v.omhoog()
    seen.append(names("Trip"))
    for want in ((".secret", "Trip"), ("Trip",)):
        v.wissel_verborgen()
        seen.append(names(*want))
    v.reject()


for _n728 in (".secret/deep", "Trip"):
    (DOWN / "B728" / _n728).mkdir(parents=True)
for _only728 in (False, True):   # (a file, and a folder)
    tijdens(in_hidden)
    (bk.kies_map if _only728 else bk.kies_bestand)(None, "Hidden", str(DOWN / "B728"))
    klopt(gezien.get("B728") == ["ok"] * 5, f"B728: a hidden folder is only in the list with Ctrl+H, also after you were in it ({gezien.get('B728')})")
(DOWN / "B728" / ".note").write_text("")   # (a hidden file that the app names is there, and chosen)
tijdens(lambda v: (gezien.__setitem__("B728", (wacht_tot(lambda: v.gekozen() != [], 1500), namen_in_beeld(v))), v.reject()))
bk.kies_bestand(None, "Hidden file", str(DOWN / "B728" / ".note"))
klopt(gezien["B728"] == (True, [".note", "Trip"]), f"B728: ... and the hidden file that the app begins with is chosen ({gezien['B728']})")
shutil.rmtree(DOWN / "B728")


# B727: another program threw away the folder that is open, or gave it another name, and its files stayed on the screen.
def gone_folder(v) -> None:
    wacht_tot(lambda: namen_in_beeld(v) == ["old.txt"])
    v.huidig.rename(v.huidig.with_name("Milan"))
    gezien["B727"] = wacht_tot(lambda: v.huidig.name == "B727" and namen_in_beeld(v) == ["Milan"], 6000), v.melding.isVisible(), v.melding.tekst.text()
    v.reject()


(DOWN / "B727" / "Rome").mkdir(parents=True)
(DOWN / "B727" / "Rome" / "old.txt").write_text("x")
tijdens(gone_folder)
bk.kies_bestand(None, "Gone", str(DOWN / "B727" / "Rome"))
klopt(gezien.get("B727") == (True, True, "De map 'Rome' bestaat niet (meer)."),
      f"B727: the folder that is open goes away: you are in the one above it, and the window says why ({gezien.get('B727')})")
shutil.rmtree(DOWN / "B727")


# B720: the first arrow key chose the second file: Qt had put you on the first one, and nothing showed that.
def first_arrow(v) -> None:
    wacht_tot(lambda: namen_in_beeld(v) == ["a.txt", "b.txt"])
    QTest.keyClick(v.windowHandle(), Qt.Key.Key_Down)
    gezien["B720"] = [p.name for p in v.gekozen()]
    v.reject()


(DOWN / "B720").mkdir()
for naam in ("a.txt", "b.txt"):
    (DOWN / "B720" / naam).write_text("x")
tijdens(first_arrow)
bk.kies_bestand(None, "First", str(DOWN / "B720"))
klopt(gezien.get("B720") == ["a.txt"], f"B720: the first arrow key chooses the first file ({gezien.get('B720')})")
shutil.rmtree(DOWN / "B720")


# d. Opslaan: de naam met de stam gekozen, de extensie van het filter erachter, 'Vervangen?' (nee, dan ja).
gevraagd: list = []
bk.vraag_ja = lambda *a, **k: gevraagd.append(a[1]) or len(gevraagd) > 1


def opslaan(v) -> None:
    gezien["veld"] = (v.naam.text(), v.naam.selectedText(), v.ja.text())
    v.naam.setText("nieuw")
    v.ja.click()


tijdens(opslaan)
uit = bk.bewaar_als(None, "Opslaan als", str(DOCS / "Verslag.txt"), "Tekst (*.txt)")
klopt(gezien.get("veld") == ("Verslag.txt", "Verslag", "Opslaan"),
      f"bewaar_als: een pad met naam (zoals bij Qt) zet de naam klaar, alleen de stam gekozen ({gezien.get('veld')})")
klopt(uit == str(DOCS / "nieuw.txt") and not gevraagd, f"bewaar_als: 'nieuw' wordt nieuw.txt (het filter) ({uit!r})")
# B061: Qt counts an emoji as two; the name without '.txt' is selected whole, also in the question for a new name.
tijdens(opslaan)
bk.bewaar_als(None, "Opslaan als", str(DOCS / "\U0001F389 Party.txt"), "Tekst (*.txt)")
klopt(gezien.get("veld", ("", ""))[1] == "\U0001F389 Party",
      f"bewaar_als: the whole name is selected with an emoji in it ({gezien.get('veld')})")
_gekozen: list = []


def _naamvraag() -> None:
    d = QApplication.activeModalWidget()
    if d is None:
        return
    _gekozen.append(d.veld.selectedText())
    d.reject()


QTimer.singleShot(0, _naamvraag)
echte_vraag_tekst(None, "Naam wijzigen", "Nieuwe naam", "\U0001F389\U0001F389 Party.txt", kies_tot=8)
klopt(_gekozen == ["\U0001F389\U0001F389 Party"], f"rename: the whole name is selected with an emoji in it ({_gekozen})")


def vervangen(v) -> None:
    v.naam.setText("a.txt")
    v.ja.click()
    gezien["eerste"] = (len(gevraagd), v.isVisible(), v.naam.selectedText())
    v.ja.click()


tijdens(vervangen)
uit = bk.bewaar_als(None, "Opslaan als", str(DOCS), "Tekst (*.txt)")
klopt(gezien.get("eerste") == (1, True, "a") and len(gevraagd) == 2 and uit == str(DOCS / "a.txt"),
      f"bewaar_als: een bestaand bestand: eerst 'Vervangen?' (nee: open, de naam gekozen), dan ja ({gezien.get('eerste')})")
bk.vraag_ja = echte_vraag_ja

# B442: the ending in the name you type. An app can ask to keep it ('todo.py' with Text files stays todo.py), and choosing
# 'All files' does not take it off.
_names = ("todo.py", "notes.md", ".gitignore", "a.tar.gz", "x.7z", "Makefile", "Version 1.2", "Notes 22.12.2026",
          "Mr. Smith", "end.")
_with = [n for n in _names if bk.has_ending(n)]
klopt(_with == ["todo.py", "notes.md", ".gitignore", "a.tar.gz", "x.7z"], f"what an ending is: not just numbers ({_with})")


# B303: an ending with two dots (Settings > Troubleshoot > Save report). Typing a name keeps it, another kind of file replaces
# all of it, and a name that is there already is asked about.
def two_dots(v) -> None:
    gezien["selected"] = [v.naam.selectedText()]
    for kind in (1, 0):
        v.soort.setCurrentIndex(kind)
        gezien["selected"].append(v.naam.text())
    v.naam.setText("mine")
    v.ja.click()


(DOCS / "mine.tar.zst").write_text("last week")
_asked303: list = []
bk.vraag_ja = lambda *a, **k: _asked303.append(a[1]) or True
tijdens(two_dots)
uit = bk.bewaar_als(None, "Opslaan als", str(DOCS / "report-1.tar.zst"), "Rapport (*.tar.zst);;ZIP (*.zip)")
bk.vraag_ja = echte_vraag_ja
klopt(gezien["selected"] == ["report-1", "report-1.zip", "report-1.tar.zst"] and Path(uit).name == "mine.tar.zst"
      and _asked303 == ["Vervangen?"],
      f"B303: a name that ends in .tar.zst ({gezien['selected']}, {Path(uit).name}, asked {_asked303})")
(DOCS / "mine.tar.zst").unlink()


def types(v) -> None:
    gezien["types"] = []
    for start in ("todo.py", "Version 1.2", "Makefile"):
        v.soort.setCurrentIndex(0)
        v.naam.setText(start)
        v.soort.setCurrentIndex(1)
        gezien["types"].append(v.naam.text())
    v.naam.setText("todo.py")
    v.soort.setCurrentIndex(0)
    gezien["types"].append(v.naam.text())
    v.naam.setText(gezien["typed"])
    v.ja.click()


_saved = []
for gezien["typed"], _option in (("todo.py", True), ("todo", True), ("Version 1.2", True), ("todo.py", False)):
    tijdens(types)
    _saved.append(Path(bk.bewaar_als(None, "Opslaan als", str(DOCS), "Tekst (*.txt);;Alles (*)", keep_ending=_option)).name)
klopt(gezien["types"] == ["todo.py", "Version 1.2", "Makefile", "todo.txt"],
      f"All files leaves the name as it is, Text files gives it .txt ({gezien['types']})")
klopt(_saved == ["todo.py", "todo.txt", "Version 1.2.txt", "todo.py.txt"],
      f"bewaar_als: keep_ending: only a name without an ending gets the one of the filter ({_saved})")


def plek_bij_opslaan(v) -> None:
    v.naam.clear()
    QTest.keyClicks(v.naam, "Brief.txt")               # echt getypt (textEdited), zoals een mens
    # Ctrl+L: het veld met de map waar je bent. (Zonder scherm wordt een venster niet 'actief', en dan doen
    # sneltoetsen niets: dus de sneltoets nakijken, en de functie zelf aanroepen.)
    gezien["sneltoetsen"] = sorted(s.key().toString() for s in v.findChildren(QShortcut))
    v.typ_plek()
    gezien["ctrl_l"] = v.naam.text()
    v.naam.setText("~/Downloads")
    QTest.keyClick(v.naam, Qt.Key.Key_Return)
    gezien["na"] = (v.huidig, v.naam.text())
    v.ja.click()


tijdens(plek_bij_opslaan)
uit = bk.bewaar_als(None, "Plek typen", str(DOCS))
klopt(gezien.get("ctrl_l") == str(DOCS) + "/" and gezien.get("na") == (DOWN, "Brief.txt") and uit == str(DOWN / "Brief.txt"),
      f"opslaan: Ctrl+L en een plek typen; daarna staat je naam er weer ({gezien.get('na')})")
klopt({"Alt+Left", "Alt+Right", "Alt+Up", "Backspace", "Ctrl+F", "Ctrl+H", "Ctrl+L", "F5"} <= set(gezien.get("sneltoetsen", [])),
      f"sneltoetsen zoals in Bestanden en Windows ({gezien.get('sneltoetsen')})")

if os.geteuid() != 0:   # (als root mag je overal schrijven: dan valt hier niets te testen)
    _alleen_lezen = TMP / "alleen-lezen"
    _alleen_lezen.mkdir()
    _alleen_lezen.chmod(0o555)

    def alleen_lezen(v) -> None:
        v.naam.setText("x.txt")
        v.ja.click()
        gezien["melding"] = (v.isVisible(), v.melding.tekst.text())
        v.reject()

    tijdens(alleen_lezen)
    bk.bewaar_als(None, "Alleen lezen", str(_alleen_lezen))
    klopt(gezien.get("melding", (0, ""))[0] and "Hier mag je niets opslaan" in gezien["melding"][1],
          f"opslaan in een map waar je niet mag schrijven: een melding, het venster blijft open ({gezien.get('melding')})")
    _alleen_lezen.chmod(0o755)


# e. Een map kiezen: alleen mappen te zien, dubbelklik gaat erin, de rode knop kiest; een nieuwe map maken.
bk.vraag_tekst = lambda *a, **k: "Foto's 2026"


def map_kiezen(v) -> None:
    wacht_tot(lambda: "Werk" in namen_in_beeld(v))
    gezien["namen"] = namen_in_beeld(v)
    gezien["knop"] = v.ja.text()
    kies_tegels(v, "Werk")
    gezien["veld"] = v.naam.text()
    v.nieuw_knop.click()                                # Nieuwe map: meteen erin
    gezien["nieuw"] = v.huidig
    v.omhoog()
    wacht_tot(lambda: "Werk" in namen_in_beeld(v))
    kies_tegels(v, "Werk")
    v.ja.click()


tijdens(map_kiezen)
uit = bk.kies_map(None, "Een map kiezen", str(DOCS))
klopt(gezien.get("namen") == ["Leeg", "Werk"], f"kies_map: alleen mappen te zien ({gezien.get('namen')})")
klopt(gezien.get("knop") == "Deze map kiezen" and gezien.get("veld") == "Werk" and uit == str(DOCS / "Werk"),
      f"kies_map: aanklikken en de rode knop kiest die map ({uit!r})")
klopt(gezien.get("nieuw") == DOCS / "Foto's 2026" and (DOCS / "Foto's 2026").is_dir(),
      "Nieuwe map: gemaakt, en je staat er meteen in")
tijdens(lambda v: (even(300), v.ja.click()))
klopt(bk.kies_map(None, "Map zonder keuze", str(DOWN)) == str(DOWN),
      "kies_map: niets aangeklikt: de map waar je in staat")
bk.vraag_tekst = echte_vraag_tekst


# B101: what you click on is what the app gets, whatever its name looks like. It went by the name in the field, without the
# spaces around it, so ' letter.odt' did not exist, a folder with a quote mark was split up and '~root' was /root.
ODD = TMP / "odd"
_files101 = (" letter.odt", "report.pdf ", "~root", '"a" b.txt', "normal.txt")
_folders101 = ("Trip ", " Old", '"Best of" 2025', "~root dir", "~daemon", "Normal")
(ODD / "files").mkdir(parents=True)
for _n in _files101:
    (ODD / "files" / _n).write_text("x")
for _n in _folders101:
    (ODD / "folders" / _n).mkdir(parents=True)


def _pick101(v, name: str, how: str) -> None:
    """Click on it, or type its name; then the button, or Enter in the name field."""
    wacht_tot(lambda: name in namen_in_beeld(v))
    if how == "type":
        v.naam.setText(name)
    else:
        kies_tegels(v, name)
    if how == "enter":
        QTest.keyClick(v.naam, Qt.Key.Key_Return)
        gezien["now in"] = v.huidig
        v.reject()
    else:
        v.ja.click()
    if v.isVisible():
        gezien["message"] = v.melding.tekst.text()
        v.reject()


_got101: dict = {}
for _n in _files101:
    for _how in ("click", "type"):
        tijdens(lambda v, n=_n, how=_how: _pick101(v, n, how))
        _got101[_n, _how] = bk.kies_bestand(None, "Odd files", str(ODD / "files")) == str(ODD / "files" / _n)
# (a name that you type with ~ in front is a place, as in Windows and in a terminal)
klopt([k for k, v in _got101.items() if not v] == [("~root", "type")],
      f"B101: every file can be opened, whatever its name ({[k for k, v in _got101.items() if not v]})")
_got101 = {}
for _n in _folders101:
    for _how in ("click", "enter"):
        gezien.pop("now in", None)
        tijdens(lambda v, n=_n, how=_how: _pick101(v, n, how))
        _uit101 = bk.kies_map(None, f"Odd folders {_n} {_how}", str(ODD / "folders"))
        _got101[_n, _how] = str(ODD / "folders" / _n) in (_uit101, str(gezien.get("now in")))
klopt(all(_got101.values()), f"B101: ... and every folder can be chosen, and opened with Enter "
                             f"({[k for k, v in _got101.items() if not v]})")
tijdens(lambda v: (wacht_tot(lambda: "Normal" in namen_in_beeld(v)), kies_tegels(v, "Trip ", '"Best of" 2025'), v.ja.click(),
                   v.isVisible() and v.reject()))
_vraag101 = bk._vraag(None, bk.Opdracht("map", titel="Odd, more", map_=ODD / "folders", map_vast=True, meer=True))
klopt(_vraag101 is not None and sorted(p.name for p in _vraag101.paden) == ['"Best of" 2025', "Trip "],
      f"B101: ... two at a time too ({_vraag101})")


def _spaces101(v) -> None:
    wacht_tot(lambda: "normal.txt" in namen_in_beeld(v))
    v.naam.setText("  normal.txt ")
    v.ja.click()


tijdens(_spaces101)
klopt(bk.kies_bestand(None, "Odd files", str(ODD / "files")) == str(ODD / "files" / "normal.txt"),
      "B101: spaces that you type around a name still do not count")
# Saving: the filter makes 'Report.png' of 'Report', and that can be a folder. The question said that 'the old file will be
# gone', and the app got the folder.
(ODD / "files" / "Report.png").mkdir()
_asked101: list = []
bk.vraag_ja = lambda *a, **k: _asked101.append(a[2]) or True


def _save101(v) -> None:
    v.naam.setText("Report")
    v.ja.click()
    gezien["folder"] = (v.isVisible(), v.melding.tekst.text() if v.melding.isVisible() else "", len(_asked101))
    if v.isVisible():
        v.naam.setText("Report 2")
        v.ja.click()


tijdens(_save101)
_uit101 = bk.bewaar_als(None, "Odd save", str(ODD / "files"), "PNG (*.png)")
klopt(gezien["folder"] == (True, "'Report.png' is een map. Kies een andere naam.", 0)
      and _uit101 == str(ODD / "files" / "Report 2.png"),
      f"B101: saving under the name of a folder: choose another name ({gezien['folder']}, {_uit101})")
tijdens(lambda v: _pick101(v, " letter.odt", "click"))
_uit101 = bk.bewaar_als(None, "Odd save 2", str(ODD / "files"))
klopt(_uit101 == str(ODD / "files" / " letter.odt") and len(_asked101) == 1 and "' letter.odt'" in _asked101[0],
      f"B101: saving over a file that you click on: that file, after the question ({_uit101!r}, {_asked101})")
bk.vraag_ja = echte_vraag_ja
shutil.rmtree(ODD)


# f. Een lege map en 'niets van deze soort': een uitleg in plaats van een leeg vlak.
def leeg(v) -> None:
    wacht_tot(lambda: v.stapel.currentWidget() is v.leeg_vlak, 3000)
    gezien["leeg"] = (v.stapel.currentWidget() is v.leeg_vlak, v.leeg_kop.text())
    v.ga_naar(DOWN)
    wacht_tot(lambda: v.stapel.currentWidget() is v.leeg_vlak, 3000)
    gezien["soort"] = (v.stapel.currentWidget() is v.leeg_vlak, v.leeg_kop.text())
    v.soort.setCurrentIndex(1)                          # 'Alles': dan staat setup.exe er wel
    gezien["alles"] = wacht_tot(lambda: v.stapel.currentWidget() is v.lijst and "setup.exe" in namen_in_beeld(v))
    v.reject()


tijdens(leeg)
bk.kies_bestand(None, "Leeg", str(DOCS / "Leeg"), "Tekst (*.txt);;Alles (*)")
klopt(gezien.get("leeg") == (True, "Deze map is leeg"), f"een lege map: 'Deze map is leeg' ({gezien.get('leeg')})")
klopt(gezien.get("soort") == (True, "Hier staat niets van deze soort") and gezien.get("alles"),
      f"niets van deze soort: dat zeggen; een andere soort kiezen laat het zien ({gezien.get('soort')})")


# B479: a file whose name is not UTF-8 (an old Linux computer, an old zip) is not in the list. The window said "This folder is empty".
OLD = TMP / "Old photos"
(OLD / os.fsdecode(b"map \xe9\xe9n") / "sub").mkdir(parents=True)
for _n479 in (b"caf\xe9.txt", b"map \xe9\xe9n/\xeele.txt"):
    (OLD / os.fsdecode(_n479)).write_text(ascii(_n479))
_before479 = sorted(ascii(str(p.relative_to(OLD))) for p in OLD.rglob("*"))


def _says479(v) -> dict:
    page = v.stapel.currentWidget() is v.leeg_vlak
    return {"page": v.leeg_kop.text() if page else "", "page button": v.leeg_herstel.text() if page and v.leeg_herstel.isVisible() else "",
            "line": v.damaged_line.tekst.text() if v.damaged_line.isVisible() else "",
            "line button": v.damaged_line.knop.text() if v.damaged_line.isVisible() and v.damaged_line.knop.isVisible() else ""}


def _damaged479(v) -> None:
    wacht_tot(lambda: v.stapel.currentWidget() is v.leeg_vlak)
    gezien["alone"] = _says479(v)
    v.ga_naar(OLD / os.fsdecode(b"map \xe9\xe9n") / "sub")
    gezien["no way in"] = v.huidig
    (OLD / "ok.txt").write_text("x")
    wacht_tot(lambda: _says479(v)["line"] and namen_in_beeld(v) == ["ok.txt"])
    gezien["with others"] = _says479(v)
    v.damaged_line.knop.click()
    wacht_tot(lambda: v.melding.isVisible() and "café.txt" in namen_in_beeld(v))
    gezien["repaired"] = (v.melding.tekst.text(), v.melding.knop.text(), namen_in_beeld(v), sorted(p.name for p in (OLD / "map één").iterdir()), _says479(v))
    v.melding.knop.click()
    wacht_tot(lambda: _says479(v)["line"] and namen_in_beeld(v) == ["ok.txt"])
    gezien["undone"] = (v.melding.tekst.text(), sorted(ascii(str(p.relative_to(OLD))) for p in OLD.rglob("*") if p.name != "ok.txt"), _says479(v))
    v.reject()


def _folders479(v) -> None:
    wacht_tot(lambda: v.stapel.currentWidget() is v.leeg_vlak)
    gezien["folders"] = _says479(v)
    v.leeg_herstel.click()
    wacht_tot(lambda: v.melding.isVisible() and namen_in_beeld(v) == ["map één"])
    gezien["folder"] = (namen_in_beeld(v), sorted(p.name for p in (OLD / "map één").iterdir()))
    v.reject()


tijdens(_damaged479)
bk.kies_bestand(None, "Damaged names", str(OLD))
_two479 = "2 items hier hebben een beschadigde naam en worden niet getoond"
_line479 = {"page": "", "page button": "", "line": _two479 + ".", "line button": "Namen herstellen"}
klopt(gezien.get("alone") == {"page": _two479, "page button": "Namen herstellen", "line": "", "line button": ""} and gezien.get("no way in") == OLD
      and gezien.get("with others") == _line479,
      f"B479: a folder with damaged names is not called empty ({gezien.get('alone')}, {gezien.get('no way in')}, {gezien.get('with others')})")
klopt(gezien.get("repaired") == ("3 namen hersteld.", "Ongedaan maken", ["café.txt", "map één", "ok.txt"], ["sub", "île.txt"],
                                 {"page": "", "page button": "", "line": "", "line button": ""}),
      f"B479: Repair names in the chooser ({gezien.get('repaired')})")
klopt(gezien.get("undone") == ("Ongedaan gemaakt: 3 namen zijn weer zoals ze waren.", _before479, _line479), f"B479: ... and Undo ({gezien.get('undone')})")
(OLD / "ok.txt").unlink()
tijdens(_folders479)
bk.kies_map(None, "Damaged names", str(OLD))
klopt(gezien.get("folders") == {"page": "1 item hier heeft een beschadigde naam en wordt niet getoond", "page button": "Naam herstellen", "line": "", "line button": ""}
      and gezien.get("folder") == (["map één"], ["sub", "île.txt"]) and (OLD / os.fsdecode(b"caf\xe9.txt")).exists(),
      f"B479: choosing a folder is only about the folders ({gezien.get('folders')}, {gezien.get('folder')})")
# The window goes away while names are being repaired: that stops, and what is done stays done.
for _i479 in range(300):
    (OLD / os.fsdecode(b"foto \xe9 %d.txt" % _i479)).write_text(str(_i479))


def _goes479(v) -> None:
    wacht_tot(lambda: v.damaged.count(OLD) == 301)
    v.repair_names()
    v.reject()
    gezien["goes"] = v.klus.isRunning()


tijdens(_goes479)
bk.kies_bestand(None, "Damaged names", str(OLD))
klopt(gezien.get("goes") is False and len([p for p in OLD.iterdir() if p.name.startswith("foto")]) == 300,
      f"B479: closing the window stops a repair ({gezien.get('goes')})")
shutil.rmtree(OLD)


# g. Een USB-stick: in de zijbalk onder Schijven, erin klikken, en eruit halen terwijl je erin staat.
from bugos_drives import Schijf  # noqa: E402

STICK = TMP / "stick"
STICK.mkdir()
(STICK / "vakantie.txt").write_text("x")
_stick = Schijf(apparaat="/dev/sdz1", naam="USB-stick van Bugie", soort="stick", station="/dev/sdz", wortel=str(STICK))
bk.schijven = lambda: [_stick]


def usb(v) -> None:
    rijen = [v.zijbalk.item(i).text() for i in range(v.zijbalk.count())]
    gezien["zijbalk"] = rijen
    item = next(v.zijbalk.item(i) for i in range(v.zijbalk.count()) if v.zijbalk.item(i).text() == _stick.naam)
    v.zijbalk_klik(item)
    gezien["op_stick"] = (v.huidig, wacht_tot(lambda: "vakantie.txt" in namen_in_beeld(v)),
                          [v.pad_lay.itemAt(i).widget().text() for i in range(v.pad_lay.count())
                           if v.pad_lay.itemAt(i).widget() is not None and hasattr(v.pad_lay.itemAt(i).widget(), "text")
                           and v.pad_lay.itemAt(i).widget().text()])
    bk.schijven = lambda: []
    v.vul_zijbalk()
    gezien["eruit"] = (v.huidig, v.melding.tekst.text())
    v.reject()


tijdens(usb)
bk.kies_bestand(None, "USB", str(DOCS))
klopt("Schijven" in gezien.get("zijbalk", []) and "USB-stick van Bugie" in gezien.get("zijbalk", [])
      and "Deze computer" not in gezien.get("zijbalk", []) and "Prullenbak" not in gezien.get("zijbalk", []),
      f"zijbalk: de vaste plekken en de USB-stick, geen 'Deze computer' of prullenbak ({gezien.get('zijbalk')})")
klopt(gezien.get("op_stick", (None,))[0] == STICK and gezien["op_stick"][1] and gezien["op_stick"][2] == ["USB-stick van Bugie"],
      f"USB-stick: erin klikken toont wat erop staat, het pad heet zoals de stick ({gezien.get('op_stick')})")
# B094: the drives are read every 3 seconds. The window does not wait for that (it can take seconds), and when lsblk gives
# no answer the stick you are in is still there.
import bugos_drives as _bd94  # noqa: E402


def slow_drives(v) -> None:
    def slow() -> list:
        time.sleep(0.8)
        return [_stick]

    bk.schijven = lambda: []
    v.vul_zijbalk()
    bk.schijven = slow
    begin = time.monotonic()
    v.apparaten.timeout.emit()
    gezien["took"] = time.monotonic() - begin
    gezien["came"] = wacht_tot(lambda: [x.naam for x in v.lijst_schijven] == [_stick.naam])
    v.ga_naar(STICK)
    bk.schijven = _bd94.schijven          # the real one; the list is cut off halfway
    (TMP / "half.json").write_text('{"blockdevices": [{"name": "sdz"')
    os.environ["BUGOS_LSBLK"] = str(TMP / "half.json")
    v.vul_zijbalk()
    gezien["no_answer"] = (v.huidig, [x.naam for x in v.lijst_schijven], v.melding.tekst.text())
    os.environ["BUGOS_LSBLK"] = ""
    v.reject()


tijdens(slow_drives)
bk.kies_bestand(None, "USB", str(DOCS))
bk.schijven = lambda: []
klopt(gezien.get("took", 9) < 0.4 and gezien.get("came"),
      f"B094: slow drives do not hold up the window ({gezien.get('took', 9):.1f} s), and show up later")
klopt(gezien.get("no_answer", (None, []))[:2] == (STICK, [_stick.naam]),
      f"B094: no answer from lsblk: you stay in the stick ({gezien.get('no_answer')})")
klopt(gezien.get("eruit", (None, ""))[0] == THUIS and "eruit gehaald" in gezien["eruit"][1],
      f"USB-stick eruit terwijl je erin stond: terug naar Thuis, met een melding ({gezien.get('eruit')})")


# g2. Quick access: a folder pinned in Files (GTK bookmarks file) is in the picker's sidebar too, and a click opens it.
bk.schijven = lambda: []
SNEL = TMP / "Projecten" / "Mijn plan"
SNEL.mkdir(parents=True)
(SNEL / "plan.txt").write_text("x")
import bugos_files_plekken as _pl_snel  # noqa: E402

klopt(_pl_snel.zet_vast(SNEL), "quick access: pinning a folder works")


def snel(v) -> None:
    rijen = [v.zijbalk.item(i).text() for i in range(v.zijbalk.count())]
    gezien["snel_zijbalk"] = rijen
    item = next((v.zijbalk.item(i) for i in range(v.zijbalk.count())
                 if v.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) == f"vast:{SNEL}"), None)
    if item is not None:
        v.zijbalk_klik(item)
    gezien["snel_open"] = (v.huidig, wacht_tot(lambda: "plan.txt" in namen_in_beeld(v)),
                           [v.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) for i in range(v.zijbalk.count())
                            if v.zijbalk.item(i).isSelected()])
    v.reject()


tijdens(snel)
bk.kies_bestand(None, "Snel", str(DOCS))
_rijen = gezien.get("snel_zijbalk", [])
klopt("Snelle toegang" in _rijen and "Mijn plan" in _rijen
      and _rijen.index("Downloads") < _rijen.index("Snelle toegang") < _rijen.index("Mijn plan"),
      f"quick access: the picker's sidebar shows the pinned folder under 'Snelle toegang' ({_rijen})")
klopt(gezien.get("snel_open", (None,))[0] == SNEL and gezien["snel_open"][1]
      and gezien["snel_open"][2] == [f"vast:{SNEL}"],
      f"quick access: a click in the picker opens the pinned folder and lights it up ({gezien.get('snel_open')})")
_pl_snel.zet_vast(SNEL, False)


# h. De compacte lijst: vanzelf in een laag venster, de knop wisselt en BugOS onthoudt het; tekenen gaat goed.
def lijst(v) -> None:
    wacht_tot(lambda: "a.txt" in namen_in_beeld(v))
    v.setMinimumSize(0, 0)
    v.resize(820, 330)        # (zoals 150 % met grote letters: minder dan anderhalve rij tegels)
    even(300)
    gezien["vanzelf"] = (v._weergave_nu, v.stapel.height())
    gezien["beeld_lijst"] = not v.grab().isNull()
    v.weergave_knop.click()
    gezien["geklikt"] = (v._weergave_nu, bk.weergave())
    v.resize(980, 640)
    even(300)
    gezien["onthouden"] = v._weergave_nu
    v.weergave_knop.click()
    gezien["terug"] = (v._weergave_nu, bk.weergave())
    v.reject()


tijdens(lijst)
bk.kies_bestand(None, "Lijst", str(DOCS))
klopt(gezien.get("vanzelf", ("",))[0] == "lijst" and gezien.get("beeld_lijst"),
      f"compacte lijst: vanzelf als er geen anderhalve rij tegels past, en hij tekent ({gezien.get('vanzelf')})")
klopt(gezien.get("geklikt") == ("tegels", "tegels") and gezien.get("onthouden") == "tegels"
      and gezien.get("terug") == ("lijst", "lijst"),
      f"compacte lijst: de knop wisselt, en wat je kiest onthoudt BugOS ({gezien.get('geklikt')}, {gezien.get('terug')})")
bk.zet_weergave("")


# i. Licht en donker terwijl het venster open is; en het pad van Bestanden (passend in de balk).
def thema(v) -> None:
    diep = DOCS / "Schoolwerk 2024" / "Geschiedenis werkstuk" / "Bronnen en afbeeldingen"
    diep.mkdir(parents=True, exist_ok=True)
    v.ga_naar(diep)
    even(200)
    knoppen = [v.pad_lay.itemAt(i).widget() for i in range(v.pad_lay.count())]
    knoppen = [k for k in knoppen if k is not None and hasattr(k, "accessibleName") and type(k).__name__ == "QPushButton"]
    som = sum(k.sizeHint().width() for k in knoppen) + 14 * (len(knoppen) - 1)
    gezien["pad"] = (som <= v.pad_vak.width(), [k.accessibleName() for k in knoppen])
    oud = v.styleSheet()
    gezien["donker"] = bugos_ui.zet_thema(True)
    gezien["anders"] = v.styleSheet() != oud and not v.grab().isNull()
    bugos_ui.zet_thema(False)
    v.reject()


tijdens(thema)
bk.kies_bestand(None, "Thema", str(DOCS))
klopt(gezien.get("pad", (False,))[0] and gezien["pad"][1][-1] == "Bronnen en afbeeldingen",
      f"het pad (zoals Bestanden): past in de balk, de laatste map voluit voor de schermlezer ({gezien.get('pad')})")
klopt(gezien.get("donker") and gezien.get("anders"), "licht/donker: het venster kleurt mee terwijl het open is")


# ===================================================================== 4. past het op 1280 x 800? ===

def schermtest() -> list[str]:
    """Elke schaal in een eigen proces (QT_SCALE_FACTOR kan maar één keer per proces), tegelijk."""
    rondes = [(s, "", "en_US.UTF-8") for s in ("0.75", "1", "1.25", "1.5")]
    rondes += [("1.5", "", "nl_NL.UTF-8"), ("1", "--groot", "en_US.UTF-8"), ("1.5", "--groot", "en_US.UTF-8"),
               ("1.5", "--groot", "nl_NL.UTF-8")]
    conf = TMP / "scherm.json"
    conf.write_text(json.dumps({"screens": [{"name": "s", "x": 0, "y": 0, "width": SCHERM[0], "height": SCHERM[1],
                                             "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
    lang = THUIS / "Documents" / "Schoolwerk 2026" / "Geschiedenis werkstuk" / "Bronnen en afbeeldingen"
    lang.mkdir(parents=True, exist_ok=True)
    for i in range(14):
        (THUIS / "Documents" / f"Een bestand met een lange naam {i}.txt").write_text("x")
    old = THUIS / "Documents" / "Old photos"
    (old / "1998").mkdir(parents=True)
    for n in (b"caf\xe9.jpg", b"\xeele.jpg", b"1998/caf\xe9.jpg", b"1998/\xeele.jpg", b"one.jpg", b"two.jpg"):
        (old / os.fsdecode(n)).write_text("x")
    (TMP / "stick").mkdir(exist_ok=True)
    lopend = []
    for schaal, groot, taal in rondes:
        env = dict(os.environ, QT_QPA_PLATFORM=f"offscreen:configfile={conf}", QT_SCALE_FACTOR=schaal, LANG=taal,
                   LC_ALL=taal, PYTHONDONTWRITEBYTECODE="1")
        naam = f"{schaal}{' grote letters' if groot else ''} {taal[:2]}"
        p = subprocess.Popen([sys.executable, __file__, "--pas", schaal] + ([groot] if groot else []), env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        lopend.append((naam, p))
    regels = []
    for naam, p in lopend:
        try:
            uit_, fout_ = p.communicate(timeout=240)
        except subprocess.TimeoutExpired:
            p.kill()
            uit_, fout_ = p.communicate()
            regels.append(f"PAS {naam}: bleef hangen")
            continue
        klaar = [r for r in uit_.splitlines() if r.startswith("KLAAR ")]
        regels += [f"{r} ({naam})" for r in uit_.splitlines() if r.startswith("PAS ")]
        if len(klaar) != 8:
            regels.append(f"PAS {naam}: niet elke stand gebouwd ({len(klaar)}/8) {fout_.strip()[-300:]}")
        print(f"      {naam}: " + "; ".join(r[6:] for r in klaar), flush=True)
    return regels


_pas = schermtest()
for r in _pas:
    print("      " + r)
klopt(not _pas, "past op 1280 x 800 bij 75-150 %, ook met grote letters, Engels en Nederlands (geen PAS-regels)")


# Where the window of the portal comes: over the middle of the app that asked, and always completely on its screen (B343).
from PySide6.QtQml import QJSEngine  # noqa: E402


def placed(app: tuple, area: tuple, size=(980, 678)) -> tuple:
    """Run the script for KWin with a pretend workspace: the app at this place, on a screen with this room for windows."""
    js = QJSEngine()
    rect = "({x: %d, y: %d, width: %d, height: %d})"
    js.evaluate("var KWin = {PlacementArea: 0}, app = {pid: 7, normalWindow: true, desktopFileName: 'org.example', caption: 'App', frameGeometry: "
                + rect % app + "}, me = {pid: 9, caption: 'Open a file', frameGeometry: " + rect % (0, 0, *size) + "};"
                "var workspace = {activeWindow: app, windowList: () => [app, me], clientArea: (what, w) => w === app ? " + rect % area + " : null};")
    error = js.evaluate(kp.plaats_script(9, "Open a file", "org.example", True))
    assert not error.isError(), error.toString()
    return tuple(js.evaluate(f"me.frameGeometry.{k}").toInt() for k in ("x", "y", "width", "height"))


_room, _right = (0, 0, 1920, 1024), (1920, 0, 1280, 744)
klopt(placed((300, 100, 1200, 800), _room) == (410, 161, 980, 678), f"the file window is over the middle of the app ({placed((300, 100, 1200, 800), _room)})")
for _what, _app, _area, _want in (("in the top left corner", (0, 0, 400, 300), _room, (0, 0, 980, 678)),
                                  ("in the bottom right corner", (1520, 700, 400, 300), _room, (940, 346, 980, 678)),
                                  ("half off the screen", (-600, 900, 1200, 800), _room, (0, 346, 980, 678)),
                                  ("on the second monitor", (1920, 0, 400, 300), _right, (1920, 0, 980, 678)),
                                  ("on a small screen", (100, 100, 400, 300), (0, 0, 853, 477), (0, 0, 853, 477))):
    _got = placed(_app, _area)
    klopt(_got == _want, f"an app {_what}: the file window is completely on the screen ({_got})")


# ===================================================================== 5. de portal op een eigen D-Bus ===

kp.zorg_voor_glib(app)
klopt("Glib" in QAbstractEventDispatcher.instance().metaObject().className() or hasattr(app, "_bugos_glib_pomp"),
      "Qt draait de GLib-lus (of de pomp loopt): D-Bus komt binnen op de Qt-draad")
bk.schijven = lambda: []
dienst = kp.Dienst()
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
dienst.start(bus)
NAAM_ER: list = []
eigen_naam = Gio.bus_own_name_on_connection(bus, kp.NAAM, Gio.BusNameOwnerFlags.NONE,
                                            lambda *_a: NAAM_ER.append(True), None)


def verbinding():
    return Gio.DBusConnection.new_for_address_sync(
        os.environ["DBUS_SESSION_BUS_ADDRESS"],
        Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)


nep = verbinding()   # de nagespeelde xdg-desktop-portal
TELLER = [0]


def roep(methode: str, titel: str, opties: dict, naar: str = kp.NAAM) -> tuple[str, dict]:
    """Zoals xdg-desktop-portal: een handle-pad per vraag, en asynchroon wachten op (response, results). (Nooit
    call_sync naar een dienst in hetzelfde proces: GDBus wacht dan op zichzelf.)"""
    TELLER[0] += 1
    handle = f"/org/freedesktop/portal/desktop/request/1_99/bugos_test{TELLER[0]}"
    uit_: dict = {}

    def terug(bron, res) -> None:
        try:
            uit_["antwoord"] = bron.call_finish(res).unpack()
        except GLib.Error as e:
            uit_["fout"] = e.message

    nep.call(naar, kp.PAD, kp.FC, methode,
             GLib.Variant("(osssa{sv})", (handle, "org.example.App", "wayland:abc", titel, opties)),
             GLib.VariantType.new("(ua{sv})"), Gio.DBusCallFlags.NONE, GLib.MAXINT, None, terug)
    return handle, uit_


def roep_close(handle: str) -> dict:
    uit_: dict = {}

    def terug(bron, res) -> None:
        try:
            bron.call_finish(res)
            uit_["ok"] = True
        except GLib.Error as e:
            uit_["fout"] = e.message

    nep.call(kp.NAAM, handle, kp.REQ, "Close", None, None, Gio.DBusCallFlags.NONE, 5000, None, terug)
    return uit_


TEKST = ("Tekst", [(0, "*.txt")])
basis = {"current_folder": GLib.Variant("ay", os.fsencode(DOCS) + b"\0"),
         "filters": GLib.Variant("a(sa(us))", [TEKST, ("Afbeeldingen", [(1, "image/png")])]),
         "current_filter": GLib.Variant("(sa(us))", TEKST),
         "choices": GLib.Variant("a(ssa(ss)s)", [("enc", "Codering", [("utf8", "UTF-8"), ("l1", "Westers")], "utf8"),
                                                 ("ro", "Alleen lezen", [], "false")]),
         "accept_label": GLib.Variant("s", "_Uploaden")}

klopt(wacht_tot(lambda: bool(NAAM_ER)), f"de dienst heeft de naam {kp.NAAM}")

# 1. Openen, twee bestanden, met filter en keuzes
t0 = time.monotonic()
h, uit = roep("OpenFile", "Bestand uploaden", dict(basis, multiple=GLib.Variant("b", True)))
klopt(wacht_tot(lambda: venster() is not None), f"OpenFile: het BugOS-venster gaat open ({(time.monotonic() - t0) * 1000:.0f} ms)")
v = venster()
klopt(wacht_tot(lambda: "a.txt" in namen_in_beeld(v)) and "foto.png" not in namen_in_beeld(v) and "Werk" in namen_in_beeld(v),
      f"OpenFile: begint in current_folder, filter Tekst verbergt foto.png, mappen blijven ({namen_in_beeld(v)})")
klopt(v.ja.text() == "&Uploaden" and v.windowTitle() == "Bestand uploaden" and v.parent() is None,
      "OpenFile: titel en knoptekst van de app, een eigen venster")
kies_tegels(v, "a.txt", "b c.txt")
v.keuze_vakken[0][1].setCurrentIndex(1)
v.ja.click()
klopt(wacht_tot(lambda: "antwoord" in uit), "OpenFile: het antwoord komt pas nadat je kiest")
code, res = uit.get("antwoord", (None, {}))
klopt(code == 0 and sorted(res.get("uris", [])) == [f"file://{DOCS}/a.txt", f"file://{DOCS}/b%20c.txt"],
      f"OpenFile: 0 en beide uri's ({uit})")
klopt(res.get("current_filter") == ("Tekst", [(0, "*.txt")]) and res.get("choices") == [("enc", "l1"), ("ro", "false")]
      and res.get("writable") is True, "OpenFile: current_filter, choices en writable=true (anders alleen-lezen)")
klopt(bk.laatste_map("org.example.App") == DOCS, "de laatste map is onthouden (per app)")
_v393 = bk.KiesVenster(None, bk.Opdracht("open", "Open", DOCS, keuzes=[bk.Keuze("a", "Tables & charts", [], "false")]))
_seen_393 = QAction(_v393.keuze_vakken[0][1].text()).iconText()
klopt(_seen_393 == "Tables & charts", f"B393: an extra choice of the app keeps the & of its name ({_seen_393!r})")
_v393.deleteLater()

# 2. Annuleren, en zonder current_folder: de onthouden map
h, uit = roep("OpenFile", "Annuleren", {})
wacht_tot(lambda: venster() is not None)
klopt(venster().huidig == DOCS, "zonder current_folder: begint in de map die voor deze app onthouden is")
venster().reject()
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"] == (1, {}), f"Annuleren: response 1 ({uit})")

# 3. Opslaan over een bestaand bestand: eerst 'nee' (venster blijft open), dan 'ja'
gevraagd = []
bk.vraag_ja = lambda *a, **k: gevraagd.append(a[1]) or len(gevraagd) > 1
h, uit = roep("SaveFile", "Opslaan", dict(basis, current_name=GLib.Variant("s", "Verslag.txt")))
wacht_tot(lambda: venster() is not None)
v = venster()
klopt(v.naam.text() == "Verslag.txt" and v.naam.selectedText() == "Verslag", "SaveFile: de naam staat er, de stam gekozen")
v.ja.click()
klopt(len(gevraagd) == 1 and "antwoord" not in uit and venster() is v, "SaveFile: 'Vervangen?' en bij nee blijft het open")
v.ja.click()
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"][0] == 0
      and uit["antwoord"][1]["uris"] == [f"file://{DOCS}/Verslag.txt"] and "writable" not in uit["antwoord"][1],
      f"SaveFile: na ja de uri, zonder writable ({uit})")
bk.vraag_ja = echte_vraag_ja

# 3b. SaveFile met current_file: zijn map en zijn naam; een andere naam typen (de app regelt zelf de extensie)
h, uit = roep("SaveFile", "Opslaan als", {"current_file": GLib.Variant("ay", os.fsencode(DOWN / "setup.exe") + b"\0")})
wacht_tot(lambda: venster() is not None)
v = venster()
klopt(v.huidig == DOWN and v.naam.text() == "setup.exe", "SaveFile met current_file: zijn map en zijn naam")
v.naam.setText("kopie")
v.ja.click()
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"][1].get("uris") == [f"file://{DOWN}/kopie"],
      f"SaveFile: de naam zoals getypt (geen extensie erbij voor apps via de portal) ({uit})")

# 3c. The app's suggested name is only a name: never a path outside the folder you see, never a ~ that expands
for voorstel, verwacht in (("~/.config/autostart/x.desktop", "x.desktop"),
                           ("../../.config/autostart/y.desktop", "y.desktop"),
                           (str(THUIS / ".config/autostart/z.desktop"), "z.desktop"),
                           ("~", "~")):
    h, uit = roep("SaveFile", "Opslaan", dict(basis, current_name=GLib.Variant("s", voorstel)))
    wacht_tot(lambda: venster() is not None)
    v = venster()
    naam_nu = v.naam.text()
    v.ja.click()
    klopt(naam_nu == verwacht and wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"][0] == 0
          and uit["antwoord"][1].get("uris") == [f"file://{DOCS}/{verwacht}"],
          f"SaveFile: suggested name {voorstel!r} becomes {verwacht!r} in the folder shown ({naam_nu!r}, {uit})")
    if "antwoord" not in uit:
        v.reject()
        wacht_tot(lambda: venster() is None)
h, uit = roep("SaveFile", "Opslaan", dict(basis, current_name=GLib.Variant("s", "..")))
wacht_tot(lambda: venster() is not None)
v = venster()
klopt(v.naam.text() == "" and v.huidig == DOCS, f"SaveFile: suggested name '..' is dropped ({v.naam.text()!r})")
v.reject()
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"][0] == 1, f"SaveFile '..': cancelled ({uit})")

# 4. De app trekt de vraag in: Request.Close
h, uit = roep("OpenFile", "Sluiten", {})
wacht_tot(lambda: venster() is not None)
dicht = roep_close(h)
klopt(wacht_tot(lambda: "antwoord" in uit and "ok" in dicht) and uit["antwoord"] == (2, {})
      and wacht_tot(lambda: venster() is None), f"Close: venster dicht, response 2, Close zelf beantwoord ({uit}, {dicht})")
nog = roep_close(h)
klopt(wacht_tot(lambda: "fout" in nog or "ok" in nog) and "fout" in nog, f"Close: het Request-object is daarna weg ({nog})")

# 4b. Close terwijl 'Vervangen?' openstaat: ook die vraag gaat dicht (anders bleef hij staan)
h, uit = roep("SaveFile", "Close tijdens vraag", dict(basis, current_name=GLib.Variant("s", "a.txt")))
wacht_tot(lambda: venster() is not None)
v = venster()
QTimer.singleShot(300, lambda h=h: roep_close(h))   # komt binnen terwijl 'Vervangen?' hieronder openstaat
v.ja.click()     # blijft hier staan tot 'Vervangen?' dichtgaat (de Close hierboven komt binnen in die lus)
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"] == (2, {}) and wacht_tot(lambda: venster() is None)
      and not [w for w in QApplication.topLevelWidgets() if w.isVisible() and w.windowTitle() == "Vervangen?"],
      f"Close tijdens 'Vervangen?': de vraag en het venster gaan dicht, response 2 ({uit})")

# 5. SaveFiles: twee keer 'een.txt' in een map waar een.txt al staat: nooit overschrijven
h, uit = roep("SaveFiles", "Bewaar alles", {"current_folder": basis["current_folder"],
                                            "files": GLib.Variant("aay", [b"een.txt\0", b"een.txt\0"])})
wacht_tot(lambda: venster() is not None)
venster().ja.click()
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"][1].get("uris") == [f"file://{DOCS}/een%20(2).txt",
                                                                                  f"file://{DOCS}/een%20(3).txt"],
      f"SaveFiles: vrije namen ({uit})")

# 6. Een map kiezen (directory=true)
h, uit = roep("OpenFile", "Map", {"directory": GLib.Variant("b", True), "current_folder": basis["current_folder"]})
wacht_tot(lambda: venster() is not None)
v = venster()
klopt(wacht_tot(lambda: "Werk" in namen_in_beeld(v)) and "a.txt" not in namen_in_beeld(v), "map: alleen mappen te zien")
v.ja.click()
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"][1].get("uris") == [f"file://{DOCS}"]
      and uit["antwoord"][1].get("writable") is True, f"map: de map waar je staat, writable ({uit})")

# 7. Twee apps tegelijk: twee vensters, elk zijn eigen antwoord
h1, uit1 = roep("OpenFile", "Een", {"current_folder": basis["current_folder"]})
h2, uit2 = roep("OpenFile", "Twee", {"current_folder": basis["current_folder"]})
klopt(wacht_tot(lambda: len([w for w in QApplication.topLevelWidgets() if isinstance(w, bk.KiesVenster)
                             and w.isVisible()]) == 2), "tegelijk: twee vensters")
for w in [w for w in QApplication.topLevelWidgets() if isinstance(w, bk.KiesVenster) and w.isVisible()]:
    if w.windowTitle() == "Een":
        w.reject()
    else:
        wacht_tot(lambda w=w: "a.txt" in namen_in_beeld(w))
        kies_tegels(w, "a.txt")
        w.ja.click()
klopt(wacht_tot(lambda: "antwoord" in uit1 and "antwoord" in uit2) and uit1["antwoord"][0] == 1
      and uit2["antwoord"][0] == 0, "tegelijk: elk venster beantwoordt zijn eigen vraag")

# 8. Een rare optie (verkeerd type) laat de dienst niet vallen
h, uit = roep("OpenFile", "Raar", {"multiple": GLib.Variant("s", "ja"), "current_folder": GLib.Variant("s", "/etc")})
klopt(wacht_tot(lambda: venster() is not None), "rare opties: genegeerd, het venster gaat gewoon open")
venster().reject()
wacht_tot(lambda: "antwoord" in uit)
klopt(not dienst.vragen and dienst.stil_loopt(), "na de laatste vraag loopt de klok om stil te stoppen")

# B680: a network drive that is off does not say "no": whoever asks it something waits, sometimes for good. This service is one program with one
# thread, for all apps. With the last used folder on such a drive, or one that the app itself sends, that app got no window, and no other app either.
import gc  # noqa: E402
import threading  # noqa: E402

import bugos_files_rows as _rows680  # noqa: E402
import bugos_files_silent as _mute680  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402

_net680 = TMP / "with a drive"
_music680 = _net680 / "nas" / "music"
(_music680 / "Live").mkdir(parents=True)
(_music680 / "song.txt").write_text("la la")
(_net680 / "note.txt").write_text("note")
(THUIS / "Music").rmdir()
for _name680, _to680 in {_net680 / "Music": _music680, _net680 / "Song.txt": _music680 / "song.txt", THUIS / "Music": _music680}.items():
    os.symlink(_to680, _name680)
_pl_snel.zet_vast(_music680)
_drive680 = SilentDrive(_net680 / "nas", TMP / "proc")
_on680, _asked680, _notes680, _toon680 = _drive680.on, _drive680.questions, [], bugos_ui.Melding.toon
bugos_ui.Melding.toon = lambda self, text, *a, **k: (_notes680.append(text), _toon680(self, text, *a, **k))[1]
_slept680, _rows680.SLEEPS, _mute680.AT_WORK = (_rows680.SLEEPS, _mute680.AT_WORK), 0.6, 0.3
_waiting680 = "Wachten op de schijf…"


def _says680(name: str) -> list[str]:
    return [f"'{name}' staat op een schijf die niet reageert."]


def _windows680() -> dict:
    return {w.windowTitle(): w for w in QApplication.topLevelWidgets() if isinstance(w, bk.KiesVenster) and w.isVisible()}


def _path680(path: Path):
    return GLib.Variant("ay", os.fsencode(path) + b"\0")


def _awake680(on: bool) -> None:
    """The drive answers again, or it did not for so long that nobody waits for it any more."""
    (_on680.set if on else _on680.clear)()
    if not on:
        _mute680.ask(_music680)
    wacht_tot(lambda: not _mute680.silent_for(_music680) if on else _mute680.silent_for(_music680) > _rows680.SLEEPS, 3000)


_drive680.start()
_drive680.mount()
_came680 = {}
for _what680, _method680, _options680 in (("last folder", "OpenFile", {}), ("folder of the app", "OpenFile", {"current_folder": _path680(_music680)}),
                                          ("file of the app", "SaveFile", {"current_file": _path680(_music680 / "song.txt")})):
    bk.onthoud_map("org.example.App", _music680)
    _notes680.clear()
    _began680 = time.monotonic()
    _a680, _b680 = roep(_method680, "A", _options680)[1], roep("OpenFile", "B", {"current_folder": basis["current_folder"]})[1]
    _both680 = wacht_tot(lambda: len(_windows680()) == 2) and time.monotonic() - _began680 < 1.5
    wacht_tot(lambda: len(_notes680) > 1, 2500)
    _now680 = _windows680()
    _came680[_what680] = (_both680, _now680["A"].huidig.name, _now680["A"].naam.text(), _now680["B"].huidig == DOCS, list(_notes680))
    for _v680 in _now680.values():
        _v680.reject()
    wacht_tot(lambda: "antwoord" in _a680 and "antwoord" in _b680)
    _awake680(True)
    _on680.clear()
_late680 = [_waiting680, *_says680("music")]
klopt(_came680 == {"last folder": (True, "Downloads", "", True, _late680), "folder of the app": (True, "Downloads", "", True, _late680),
                   "file of the app": (True, "Documents", "song.txt", True, _late680)} and not _asked680,
      f"B680: a folder on a drive that does not answer keeps no app waiting ({_came680}, {_asked680})")


def _window680(kind: str, **k):
    w = bk.KiesVenster(None, bk.Opdracht(kind, "B680", sleutel="b680", **k))
    w.show()
    return w


# A drive can also be asleep. The window goes to the folder as soon as it answers, unless you did something in the meantime.
_wakes680 = {}
for _what680, _kind680, _do680 in (("nothing", "bewaar", None), ("typed", "bewaar", lambda w: w.naam.setText("mine.txt")),
                                   ("went on", "open", lambda w: w.ga_naar(DOCS)), ("slow", "open", None)):
    bk.onthoud_map("b680", _music680)
    _notes680.clear()
    if _what680 == "slow":   # (no answer in time for the first question, and one for the next)
        _drive680.lag = 0.2
        _mute680._heard.clear()
        _on680.set()
    _v680 = _window680(_kind680, naam="song.txt" if _kind680 == "bewaar" else "")
    _first680 = _v680.huidig.name if _what680 != "slow" else ""
    if _do680:
        _do680(_v680)
    _on680.set()
    wacht_tot(lambda: not _v680.waits() and not _mute680.silent_for(_music680), 3000)
    even(100)
    _here680, _line680 = (_v680.huidig.name, _v680.naam.text()), _v680.melding.isHidden()
    _v680.terug()
    _wakes680[_what680] = (_first680, *_here680, _v680.huidig.name, _line680, list(_notes680))
    _v680.reject()
    _on680.clear()
    _drive680.lag = 0.0
klopt(_wakes680 == {"nothing": ("Documents", "music", "song.txt", "Documents", True, [_waiting680]),
                    "typed": ("Documents", "Documents", "mine.txt", "Documents", True, [_waiting680]),
                    "went on": ("Downloads", "Documents", "", "Downloads", True, [_waiting680]),
                    "slow": ("", "music", "", _wakes680["slow"][3], True, _wakes680["slow"][5])}
      and set(_wakes680["slow"][5]) <= {_waiting680} and not _asked680,
      f"B680: when the drive wakes up in time, the window goes there after all ({_wakes680}, {_asked680})")
_v680 = _window680("open", naam="song.txt")   # (a program that opens it for one file: that one is chosen then)
_on680.set()
wacht_tot(lambda: [p.name for p in _v680.gekozen()] == ["song.txt"], 3000)
_file680 = ([str(p) for p in _v680.gekozen()], [bk._map_en_naam(_music680 / n) for n in ("song.txt", "Live")])
_v680.reject()
_awake680(False)
_file680 += ([bk._map_en_naam(_music680 / n) for n in ("song.txt", "Live")],)
klopt(_file680 == ([str(_music680 / "song.txt")], *[[(_music680, "song.txt"), (_music680 / "Live", "")]] * 2) and not _asked680,
      f"B680: a file on such a drive is chosen when it wakes up ({_file680}, {_asked680})")
_awake680(True)
_v680, _answers680 = _window680("open"), []
_v680.klaar.connect(_answers680.append)
_v680.ga_naar(_net680)
wacht_tot(lambda: "Song.txt" in namen_in_beeld(_v680))
kies_tegels(_v680, "Song.txt")
_on680.clear()
_v680.ja.click()
_waits680 = _v680.waits()
_v680.reject()
_on680.set()
even(300)
klopt(_waits680 and _answers680 == [None], f"B680: Cancel while the window waits stays a cancel when the drive wakes up ({_waits680}, {_answers680})")

# Everything that you choose, type or press: it says so, and the window goes on.
_said680, _questions680 = {}, []
bk.vraag_ja = lambda *a, **k: _questions680.append(a[1]) or False


def _do_it680(what: str, w, do) -> None:
    w.melding.hide()
    _notes680.clear()
    began, here = time.monotonic(), w.huidig
    do()
    even(30)
    _said680[what] = list(_notes680) if time.monotonic() - began < 0.9 and w.isVisible() and w.huidig == here else (_notes680, w.isVisible(), w.huidig)


def _type680(what: str, w, text: str, enter: bool) -> None:
    w.naam.setText(text)
    _do_it680(what, w, lambda: QTest.keyClick(w.naam, Qt.Key.Key_Return) if enter else w.ja.click())


def _index680(w, name: str):
    return next(w.sorteer.index(r, 0, w.lijst.rootIndex()) for r in range(w.sorteer.rowCount(w.lijst.rootIndex()))
                if Path(w.sorteer.index(r, 0, w.lijst.rootIndex()).data(bk.PAD_ROL)).name == name)


def _side680(w, key: str) -> None:
    item = next(w.zijbalk.item(i) for i in range(w.zijbalk.count()) if w.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) == key)
    _do_it680(f"sidebar {key.split(':')[0]}", w, lambda: w.zijbalk_klik(item))


_awake680(True)
bk.onthoud_map("b680", _net680)
_open680, _save680, _pick680 = _window680("open", meer=True), _window680("bewaar", naam="new.txt"), _window680("map")
for _v680 in (_open680, _save680, _pick680):
    wacht_tot(lambda: "Music" in namen_in_beeld(_v680))
_awake680(False)
kies_tegels(_open680, "Song.txt")
_do_it680("file", _open680, _open680.ja.click)
kies_tegels(_open680, "Song.txt", "note.txt")
_do_it680("one of two files", _open680, _open680.ja.click)
_do_it680("double click", _open680, lambda: _open680.geactiveerd(_index680(_open680, "Music")))
_type680("open: Enter", _open680, str(_music680 / "song.txt"), True)
_type680("open: button", _open680, "Music", False)
_type680("save: into it", _save680, "Music/new", False)
_type680("save: over it", _save680, "Song.txt", False)
_do_it680("save: double click", _save680, lambda: _save680.geactiveerd(_index680(_save680, "Song.txt")))
kies_tegels(_pick680, "Music")
_do_it680("folder", _pick680, _pick680.ja.click)
_type680("folder: Enter", _pick680, str(_music680 / "Live"), True)
_pick680.naam.clear()
_side680(_open680, "plek:muziek")
_side680(_open680, f"vast:{_music680}")
_awake680(True)
_pick680.ga_naar(_music680)
_open680.ga_naar(_music680)
_in680 = (_pick680.huidig, wacht_tot(lambda: "song.txt" in namen_in_beeld(_open680)))
_awake680(False)
_do_it680("inside: choose it", _pick680, _pick680.ja.click)
_do_it680("inside: new folder", _pick680, _pick680.nieuwe_map)
_on680.set()
bk.vraag_tekst = lambda *a, **k: _awake680(False) or "Mine"   # (it falls silent while you type the name)
wacht_tot(lambda: not _mute680.silent_for(_music680))
_notes680.clear()
_pick680.nieuwe_map()
_late680 = (list(_notes680), _drive680.there("music/Mine"))
bk.vraag_tekst = echte_vraag_tekst
_do_it680("inside: refresh", _pick680, _pick680.ververs)
_do_it680("inside: up", _pick680, _pick680.omhoog)
klopt(_said680 == {"file": _says680("Song.txt"), "one of two files": _says680("Song.txt"), "double click": _says680("Music"),
                   "open: Enter": _says680("song.txt"), "open: button": _says680("Music"), "save: into it": _says680("Music"),
                   "save: over it": _says680("Song.txt"), "save: double click": _says680("Song.txt"), "folder": _says680("Music"),
                   "folder: Enter": _says680("Live"), "sidebar plek": _says680("Music"), "sidebar vast": _says680("music"),
                   "inside: choose it": _says680("music"), "inside: new folder": _says680("music"), "inside: refresh": _says680("music"),
                   "inside: up": _says680("nas")} and _in680 == (_music680, True) and _late680 == (_says680("music"), False)
      and not _questions680 and not _asked680,
      f"B680: whatever is on that drive, the window says so and goes on ({_said680}, {_in680}, {_late680}, {_questions680}, {_asked680})")
# It closes, also while it makes a preview of something on that drive. And a program that ends does not wait for that either.
_program680 = subprocess.Popen([sys.executable, "-c", f"""
import sys
from pathlib import Path
sys.path[:0] = [{str(PY)!r}, {str(ROOT / "tools")!r}]
import bugos_ui
import bugos_kiezer as bk
from fake_silent_drive import SilentDrive
app = bugos_ui.maak_app("bugos-kiezer-test", "bugos-kiezer", ["test"])
drive = SilentDrive(Path({str(_music680.parent)!r}), Path({str(TMP / "proc 2")!r}))
drive.start()
drive.mount()
window = bk.KiesVenster(None, bk.Opdracht("open", "B680", Path({str(DOCS)!r}), map_vast=True))
window.show()
window.voorbeelden._vraag({str(_music680 / "a.jpg")!r})
app.processEvents()
window.reject()
sys.exit(7)
"""])
_began680 = time.monotonic()
_open680.voorbeelden._vraag(str(_music680 / "a.jpg"))
even(50)
for _v680 in (_open680, _save680, _pick680):
    _v680.reject()
    _v680.deleteLater()
del _v680, _open680, _save680, _pick680
even(50)
gc.collect()
_closed680 = time.monotonic() - _began680
bk.vraag_ja = echte_vraag_ja
wacht_tot(lambda: _program680.poll() is not None, 15000)
_ended680 = _program680.poll()
_program680.kill()
_awake680(True)
wacht_tot(lambda: not _mute680._open, 2000)
_drive680.stop()
_pl_snel.zet_vast(_music680, False)
_rows680.SLEEPS, _mute680.AT_WORK = _slept680
bugos_ui.Melding.toon = _toon680
klopt(_closed680 < 3 and _ended680 == 7 and not _asked680,
      f"B680: the window closes, and its program ends, while a preview waits for that drive ({_closed680:.1f} s, {_ended680}, {_asked680})")
# B637: and of a drawing that asks for hours of work, with more pictures of both kinds that wait for their turn. It lets go of them all.
(TMP / "B637").mkdir()
_program637 = f"""
import os, sys, time
from pathlib import Path
sys.path[:0] = [{str(PY)!r}, {str(ROOT / "tools")!r}]
import bugos_ui
import bugos_kiezer as bk
import hostile_pictures
from fake_silent_drive import SilentDrive
from PySide6.QtTest import QTest
app = bugos_ui.maak_app("bugos-kiezer-test", "bugos-kiezer", ["test"])
folder, away = Path({str(TMP / "B637")!r}), Path({str(_music680)!r})
drive = SilentDrive(away.parent, Path({str(TMP / "proc 3")!r}))
drive.start()
drive.mount()
for name in ("1.svg", "2.svg"):
    (folder / name).write_bytes(hostile_pictures.svg())

def readers():   # the programs that read a picture for this one
    found = []
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            found += [stat] if stat.read_text().rsplit(")", 1)[1].split()[1] == str(os.getpid()) else []
        except OSError:
            pass
    return len(found)

window = bk.KiesVenster(None, bk.Opdracht("open", "B637", folder, map_vast=True))
window.show()
previews = window.voorbeelden
for path in (folder / "1.svg", folder / "2.svg", *(away / name for name in ("a.jpg", "b.jpg", "c.jpg", "d.jpg"))):
    previews._vraag(str(path))
def at_work(wanted, seconds):   # (readers, drawings that are being read, pictures on that drive that wait for their turn)
    end = time.monotonic() + seconds
    while (now := (readers(), previews.drawings.activeThreadCount(), len(previews.away._todo))) != wanted and time.monotonic() < end:
        QTest.qWait(20)
    return now

before = at_work((1, 1, 2), 10)
began = time.monotonic()
window.reject()
took = time.monotonic() - began
print(before, took < 0.5, at_work((0, 0, 0), 3), flush=True)
sys.exit(7)
"""
try:
    _run637 = subprocess.run([sys.executable, "-c", _program637], capture_output=True, text=True, timeout=40)
    _said637 = _run637.returncode, _run637.stdout.strip() or _run637.stderr[-600:]
except subprocess.TimeoutExpired as _e:
    _said637 = "it never ended", _e.stdout
klopt(_said637 == (7, "(1, 1, 2) True (0, 0, 0)"),
      f"B637: the window closes at once, with a drawing that takes hours and pictures on that drive, and nothing goes on with them ({_said637})")

# B681: Qt leaves a shortcut that leads nowhere, or to itself, out of the list without a word: a folder with only such shortcuts said that it
# was empty. And one shortcut to a drive that does not answer, and that folder and every one after it said so too. It is as in Files now (B630).
import bugos_files_links as _links681  # noqa: E402
from PySide6.QtCore import QRect as _QRect681  # noqa: E402
from PySide6.QtWidgets import QFileSystemModel as _Qt681  # noqa: E402

_l681 = TMP / "Shortcuts"
_all681, _only681, _pipe681 = _l681 / "all", _l681 / "only", _l681 / "pipe"
for _sub681 in ("all/Folder", "only", "pipe", "there"):
    (_l681 / _sub681).mkdir(parents=True)
for _name681, _to681 in {"only/Old photos": "../gone/Old photos", "only/list": "../there/list", "all/Holiday.jpg": "../gone/Holiday.jpg",
                         "all/loop": "loop", "all/there": "../there", "all/to the pipe": "../pipe/pipe"}.items():
    os.symlink(_to681, _l681 / _name681)
for _name681 in ("all/note", "all/Other.jpg", "there/a.txt"):
    (_l681 / _name681).write_text("note")
os.mkfifo(_pipe681 / "pipe")
_said681, _toon681 = [], bugos_ui.Melding.toon
bugos_ui.Melding.toon = lambda self, text, *a, **k: (_said681.append(text), _toon681(self, text, *a, **k))[1]


def _page681(w) -> str:
    """What stands in the place of the list, "" for the list itself."""
    return "" if w.stapel.currentWidget() is w.lijst else w.leeg_kop.text()


def _names681(w) -> list[str]:
    """What is in the list, in its order."""
    root = w.lijst.rootIndex()
    return [Path(w.sorteer.index(r, 0, root).data(bk.PAD_ROL)).name for r in range(w.sorteer.rowCount(root))]


def _look681(kind: str, folder: Path, **k) -> tuple:
    w = _window680(kind, map_=folder, map_vast=True, **k)
    wacht_tot(lambda: w._geladen, 2000)
    even(30)
    found = (_names681(w), _page681(w))
    w.reject()
    return found


_pictures681 = bk.Filter("Images", [(bk.GLOB, "*.jpg")])
_shown681 = {"open": _look681("open", _all681), "save": _look681("bewaar", _all681, naam="x"), "folder": _look681("map", _all681),
             "several": _look681("bewaar_meer", _all681, namen=["a"]), "images": _look681("open", _all681, filters=[_pictures681]),
             "only broken": _look681("open", _only681), "only broken, folder": _look681("map", _only681), "a pipe": _look681("open", _pipe681)}
_files681, _folders681 = ["Folder", "there", "Holiday.jpg", "loop", "note", "Other.jpg"], ["Folder", "there"]
klopt(_shown681 == {"open": (_files681, ""), "save": (_files681, ""), "folder": (_folders681, ""), "several": (_folders681, ""),
                    "images": (["Folder", "there", "Holiday.jpg", "Other.jpg"], ""), "only broken": (["list", "Old photos"], ""),
                    "only broken, folder": ([], "Hier staan geen mappen meer"), "a pipe": ([], "Deze map is leeg")},
      f"B681: shortcuts that lead nowhere are in the list, and only folders where you choose one ({_shown681})")

_open681 = _window680("open", map_=_all681, map_vast=True, meer=True)
wacht_tot(lambda: "note" in namen_in_beeld(_open681), 2000)


def _picture681(w, name: str):
    """The picture of this row, without its name."""
    if name not in namen_in_beeld(w):
        return None
    r = w.lijst.visualRect(_index680(w, name))
    return w.lijst.viewport().grab(_QRect681(r.left(), r.top(), r.width(), 108) if w._weergave_nu == "tegels" else
                                   _QRect681(r.left(), r.top(), r.height() + 8, r.height())).toImage()


_marks681 = {}
for _view681 in ("lijst", "tegels"):
    _open681.zet_weergave(_view681, bewaar=False)
    even(50)
    _pairs681 = [(_picture681(_open681, a), _picture681(_open681, b)) for a, b in (("Holiday.jpg", "Other.jpg"), ("loop", "note"), ("there", "Folder"))]
    _marks681[_view681] = tuple(None not in p and (p[0] != p[1]) for p in _pairs681)
_words681 = {n: _index680(_open681, n).data(Qt.ItemDataRole.ToolTipRole) for n in ("Holiday.jpg", "there") if n in namen_in_beeld(_open681)}
klopt(_marks681 == dict.fromkeys(("lijst", "tegels"), (True, True, False))
      and _words681 == {"Holiday.jpg": f"Kapotte snelkoppeling naar {_l681}/gone/Holiday.jpg", "there": None},
      f"B681: they have the mark of Files, in the tiles and in the list ({_marks681}, {_words681})")

# Open, in every way: it says what is wrong with it, and the window stays.
_gone681 = "'Holiday.jpg' verwijst naar iets dat er niet meer is."


def _try681(w, do, *names: str) -> tuple:
    if not set(names) <= set(namen_in_beeld(w)):
        return "not in the list",
    if names:
        kies_tegels(w, *names)
    _said681.clear()
    do()
    even(20)
    return (*_said681, w.isVisible())


def _typed681(w, text: str, enter: bool = False):
    def do() -> None:
        w.lijst.selectionModel().clear()
        w.naam.setText(text)
        QTest.keyClick(w.naam, Qt.Key.Key_Return) if enter else w.ja.click()
    return do


_pick681, _save681 = _window680("map", map_=_all681, map_vast=True), _window680("bewaar", map_=_all681, map_vast=True, naam="x")
for _w681 in (_pick681, _save681):
    wacht_tot(lambda: "there" in namen_in_beeld(_w681), 2000)
_tries681 = {
    "button": _try681(_open681, _open681.ja.click, "Holiday.jpg"),
    "double click": _try681(_open681, lambda: _open681.geactiveerd(_index680(_open681, "loop")), "loop"),
    "one of two": _try681(_open681, _open681.ja.click, "Holiday.jpg", "note"),
    "both": _try681(_open681, _open681.ja.click, "Holiday.jpg", "loop"),
    "typed": _try681(_open681, _typed681(_open681, "Holiday.jpg")),
    "typed, Enter": _try681(_open681, _typed681(_open681, "Holiday.jpg", True)),
    "not there": _try681(_open681, _typed681(_open681, "nothing.jpg")),
    "a folder": _try681(_pick681, _typed681(_pick681, "loop"))}
_questions681 = []
bk.vraag_ja = lambda *a, **k: _questions681.append(a[1]) or False
_tries681 |= {f"save, {name}": _try681(_save681, _typed681(_save681, name)) for name in ("loop/x", "loop", "Holiday.jpg", "../only/list")}
bk.vraag_ja = echte_vraag_ja
_loop681 = "'loop' verwijst naar zichzelf."
klopt(_tries681 == {"button": (_gone681, True), "double click": (_loop681, True), "one of two": (_gone681, True),
                    "both": ("2 snelkoppelingen verwijzen naar iets dat er niet is.", True), "typed": (_gone681, True), "typed, Enter": (_gone681, True),
                    "not there": ("Dat bestand is er niet: nothing.jpg", True), "a folder": (_loop681, True), "save, loop/x": (_loop681, True),
                    "save, loop": (_loop681, True), "save, Holiday.jpg": (_gone681, True), "save, ../only/list": (True,)}
      and _questions681 == ["Vervangen?"], f"B681: opening one, or saving there, says what is wrong with it ({_tries681}, {_questions681})")
for _w681 in (_open681, _pick681, _save681):
    _w681.reject()

# With a drive that does not answer, by name and by shortcut. The window asks it nothing; what is on it says so, and the next folder is there too.
_silent681, _on681, _asked681 = "Schijf reageert niet", _drive680.on, _drive680.questions
(_music680 / "Photo.jpg").write_text("no real photo")
os.symlink(_music680 / "Photo.jpg", _net680 / "Photo.jpg")
_drive680.start()
_on681.set()
_open681 = _window680("open", map_=_net680, map_vast=True)
wacht_tot(lambda: "note.txt" in namen_in_beeld(_open681), 2000)


def _types681(w) -> dict[str, str]:
    root = w.lijst.rootIndex()
    rows = [w.sorteer.index(r, 0, root) for r in range(w.sorteer.rowCount(root))]
    return {Path(i.data(bk.PAD_ROL)).name: i.siblingAtColumn(2).data() for i in rows}


def _reads681(w) -> bool:
    return isinstance(w.sorteer.sourceModel(), _Qt681)


kies_tegels(_open681, "note.txt")
_before681 = (_reads681(_open681), _types681(_open681).get("Song.txt") != _silent681, _open681.naam.text())
wacht_tot(lambda: not _open681.voorbeelden.bezig, 2000)
_open681.voorbeelden.vergeet()
_on681.clear()
_drive680.mount()
_open681.vul_zijbalk([])   # (the window looks at the drives every 3 seconds)
wacht_tot(lambda: _types681(_open681).get("nas") == _silent681, 3000)
_taken681 = (_types681(_open681), _reads681(_open681), _open681.naam.text())
_open681.zet_weergave("lijst", bewaar=False)
even(50)
_mark681 = [_picture681(_open681, "Song.txt") != _picture681(_open681, "note.txt"), sorted(_open681.voorbeelden.bezig)]
_began681 = time.monotonic()
_open681.ga_naar(DOCS)
wacht_tot(lambda: "a.txt" in namen_in_beeld(_open681), 3000)
_next681 = (time.monotonic() - _began681 < 1, "a.txt" in namen_in_beeld(_open681), _page681(_open681))
_new681 = {kind: _window680(kind, map_=_net680, map_vast=True) for kind in ("open", "map")}
wacht_tot(lambda: all(_types681(w).get("nas") == _silent681 for w in _new681.values()), 3000)
_new681 = {kind: (_types681(w), _page681(w), w.reject())[:2] for kind, w in _new681.items()}
_all681_ = {"Music": _silent681, "nas": _silent681, "note.txt": "Tekstbestand", "Photo.jpg": _silent681, "Song.txt": _silent681}
_likely681 = {"Music": _silent681, "nas": _silent681}
klopt(_before681 == (True, True, "note.txt") and _taken681 == (_all681_, False, "") and _mark681 == [True, []] and _next681 == (True, True, "")
      and _new681 == {"open": (_all681_, ""), "map": (_likely681, "")} and list(_taken681[0]) == list(_all681_) and not _asked681,
      f"B681: one shortcut to a drive that does not answer empties no folder ({_before681}, {_taken681}, {_mark681}, {_next681}, {_new681}, {_asked681})")

# The drive is back: the list has everything by itself. A folder that takes its time is not called empty; after a second it says that it waits.
_open681.ga_naar(_net680)
wacht_tot(lambda: "nas" in _types681(_open681), 2000)
_on681.set()
wacht_tot(lambda: _silent681 not in _types681(_open681).values(), 3000)
_back681 = _types681(_open681)
_open681.ga_naar(_music680)
_pages681 = [(_open681.huidig == _music680, sorted(_types681(_open681)))]
_open681.ga_naar(_net680)
_scan681, _slow681 = os.scandir, threading.Event()
os.scandir = lambda path=".": ((_slow681.wait(10) if str(path) == str(_music680) else None), _scan681(path))[1]
_open681.ga_naar(_music680)
even(500)
_pages681.append(_page681(_open681))
wacht_tot(lambda: _page681(_open681) != "", 2000)
_pages681.append(_page681(_open681))
_slow681.set()
wacht_tot(lambda: "song.txt" in namen_in_beeld(_open681), 3000)
_pages681.append((_page681(_open681), sorted(_types681(_open681))))
os.scandir = _scan681
klopt(_back681 == {"Music": "Bestandsmap", "nas": "Bestandsmap", "note.txt": "Tekstbestand", "Photo.jpg": "JPG-afbeelding",
                   "Song.txt": "Tekstbestand"}
      and _pages681 == [(True, ["Live", "Photo.jpg", "song.txt"]), "", _waiting680, ("", ["Live", "Photo.jpg", "song.txt"])] and not _asked681,
      f"B681: it follows the drive, and a slow folder is not called empty ({_back681}, {_pages681}, {_asked681})")



# The file that the app sends is chosen, and you see it, whoever reads the folder, and also when the drive has to wake up first.
def _sent681(asleep: bool) -> tuple:
    if asleep:
        _on681.clear()
    w = _window680("open", map_=_music680 / "many", map_vast=True, naam="file 149.txt")
    even(50)
    _on681.set()
    wacht_tot(w.gekozen, 3000)
    even(50)
    at = w.lijst.visualRect(w.lijst.currentIndex())
    found = ([p.name for p in w.gekozen()], w.lijst.viewport().rect().contains(at.center()), _reads681(w))
    w.reject()
    return found


(_music680 / "many").mkdir()
for _i681 in range(150):
    (_music680 / "many" / f"file {_i681}.txt").write_text("x")
_file681 = [_sent681(True), _sent681(False)]
# F5 reads the folder again, also when Qt reads it: what was gone can be back. And without such a drive Qt reads the folders.
_open681.ga_naar(DOCS)
_drive680.stop()
_file681.append(_sent681(False))
_open681.ga_naar(_all681)
wacht_tot(lambda: "note" in namen_in_beeld(_open681), 2000)
_fresh681 = [_types681(_open681).get("Holiday.jpg")]
(_l681 / "gone").mkdir()
(_l681 / "gone" / "Holiday.jpg").write_text("a photo")
_open681.ververs()
wacht_tot(lambda: _types681(_open681).get("Holiday.jpg") == "JPG-afbeelding", 2000)
_fresh681 += [_types681(_open681).get("Holiday.jpg"), _reads681(_open681)]
_open681.reject()
bugos_ui.Melding.toon = _toon681
klopt(_fresh681 == ["Kapotte snelkoppeling", "JPG-afbeelding", True], f"B681: Refresh reads the folder again ({_fresh681})")
klopt(_file681 == [*[(["file 149.txt"], True, False)] * 2, (["file 149.txt"], True, True)], f"B681: the file that the app sends is chosen and in view ({_file681})")

# 8b. AppChooser: 'How do you want to open this file?' for a Store app (OpenURI), the bugos_open_with window.
import bugos_open_with as ow  # noqa: E402

APPS = THUIS / ".local/share/applications"
APPS.mkdir(parents=True, exist_ok=True)
for _id, _naam in (("org.example.Reader", "Reader"), ("org.example.Writer", "Writer"), ("org.example.Viewer", "Viewer")):
    (APPS / f"{_id}.desktop").write_text(f"[Desktop Entry]\nType=Application\nName={_naam}\nExec=true %f\n"
                                         "MimeType=application/epub+zip;\n")
_altijd: list = []
_winkel: list = []
echte_altijd, echte_winkel = ow.set_always, ow.open_store
ow.set_always = lambda mime, app: _altijd.append((mime, app)) or True
ow.open_store = lambda mime, pad="": _winkel.append((mime, pad)) or True


def roep_ac(choices: list[str], opties: dict) -> tuple[str, dict]:
    TELLER[0] += 1
    handle = f"/org/freedesktop/portal/desktop/request/1_99/bugos_test{TELLER[0]}"
    uit_: dict = {}

    def terug(bron, res) -> None:
        try:
            uit_["antwoord"] = bron.call_finish(res).unpack()
        except GLib.Error as e:
            uit_["fout"] = e.message

    nep.call(kp.NAAM, kp.PAD, kp.AC, "ChooseApplication",
             GLib.Variant("(ossasa{sv})", (handle, "org.example.App", "wayland:abc", choices, opties)),
             GLib.VariantType.new("(ua{sv})"), Gio.DBusCallFlags.NONE, GLib.MAXINT, None, terug)
    return handle, uit_


def app_venster():
    return next((w for w in QApplication.topLevelWidgets() if isinstance(w, ow.ChooserDialog) and w.isVisible()), None)


EPUB = {"content_type": GLib.Variant("s", "application/epub+zip"), "filename": GLib.Variant("s", "boek.epub"),
        "last_choice": GLib.Variant("s", "org.example.Writer")}
h, uit = roep_ac(["org.example.Reader", "org.example.Writer"], EPUB)
klopt(wacht_tot(lambda: app_venster() is not None), "AppChooser: the BugOS Open with window opens")
v = app_venster()
klopt(v.ids == ["org.example.Writer.desktop", "org.example.Reader.desktop"] and v.always.isVisible()
      and v.windowTitle() == "Hoe wil je dit bestand openen?",
      f"AppChooser: the last choice first ('Keep using this app'), then the others; Always and Just once ({v.ids})")
v.lijst.setCurrentRow(next(i for i in range(v.lijst.count())
                           if v.lijst.item(i).data(Qt.ItemDataRole.UserRole) == "org.example.Reader.desktop"))
v.once.click()
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"] == (0, {"choice": "org.example.Reader"}) and not _altijd,
      f"AppChooser: Just once: response 0 with the app id (no .desktop), no default written ({uit})")
h, uit = roep_ac(["org.example.Reader", "org.example.Writer"], EPUB)
wacht_tot(lambda: app_venster() is not None)
v = app_venster()
_upd: dict = {}
nep.call(kp.NAAM, kp.PAD, kp.AC, "UpdateChoices",
         GLib.Variant("(oas)", (h, ["org.example.Reader", "org.example.Writer", "org.example.Viewer"])),
         None, Gio.DBusCallFlags.NONE, 5000, None, lambda b, r: _upd.setdefault("ok", b.call_finish(r) is not None))
klopt(wacht_tot(lambda: "org.example.Viewer.desktop" in v.ids and "ok" in _upd),
      f"AppChooser: UpdateChoices adds a newly installed app to the open window ({v.ids})")
v.lijst.setCurrentRow(next(i for i in range(v.lijst.count())
                           if v.lijst.item(i).data(Qt.ItemDataRole.UserRole) == "org.example.Viewer.desktop"))
v.always.click()
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"] == (0, {"choice": "org.example.Viewer"})
      and _altijd == [("application/epub+zip", "org.example.Viewer.desktop")],
      f"AppChooser: Always: response 0, and the default for the type is written ({uit}, {_altijd})")
h, uit = roep_ac(["org.example.Reader"], EPUB)
wacht_tot(lambda: app_venster() is not None)
app_venster().store.click()
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"] == (1, {}) and _winkel == [("application/epub+zip", "boek.epub")],
      f"AppChooser: Look for an app in the Store: the Store searches, the app gets 1 ({uit}, {_winkel})")
h, uit = roep_ac(["org.example.Reader"], {})
wacht_tot(lambda: app_venster() is not None)
klopt(not app_venster().always.isVisible(), "AppChooser: no content type: no Always (nothing to set a default for)")
dicht = roep_close(h)
klopt(wacht_tot(lambda: "antwoord" in uit and "ok" in dicht) and uit["antwoord"] == (2, {})
      and wacht_tot(lambda: app_venster() is None), f"AppChooser: Close: window shut, response 2 ({uit})")
h, uit = roep_ac(["org.example.Reader"], EPUB)
wacht_tot(lambda: app_venster() is not None)
app_venster().reject()
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"] == (1, {}), f"AppChooser: Cancel: response 1 ({uit})")
ow.set_always, ow.open_store = echte_altijd, echte_winkel

# 9. Lukt ons venster niet (een fout na een update)? Dan die ene vraag naar KDE's portal (hier nagespeeld).
kde = verbinding()
KDE_ER: list = []
kde_vragen: list = []


def kde_roep(_c, _a, _p, _i, methode, params, inv) -> None:
    kde_vragen.append((methode, params.get_child_value(0).get_string()))
    inv.return_value(GLib.Variant("(ua{sv})", (0, {"uris": GLib.Variant("as", ["file:///van-kde.txt"])})))


kp.registreer(kde, kp.PAD, kp._info()[0], kde_roep)
kde_naam = Gio.bus_own_name_on_connection(kde, kp.KDE, Gio.BusNameOwnerFlags.NONE, lambda *_a: KDE_ER.append(True), None)
wacht_tot(lambda: bool(KDE_ER))
echt_maak, echte_tb = dienst.maak_venster, kp.traceback
dienst.maak_venster = lambda o: (_ for _ in ()).throw(RuntimeError("proef: het venster lukt niet"))
# De portal schrijft zo'n fout (terecht) uit; hier is hij de bedoeling: een korte regel in plaats van een Traceback.
kp.traceback = type("Stil", (), {"print_exc": staticmethod(lambda: print("      (de fout in het venster is hier nagedaan)"))})
h, uit = roep("OpenFile", "Via KDE", {})
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"] == (0, {"uris": ["file:///van-kde.txt"]})
      and kde_vragen == [("OpenFile", h)],
      f"noodweg: lukt ons venster niet, dan beantwoordt KDE's portal die vraag ({uit}, {kde_vragen})")
dienst.maak_venster, kp.traceback = echt_maak, echte_tb


def kde_ac(_c, _a, _p, _i, methode, params, inv) -> None:
    kde_vragen.append((methode, params.get_child_value(0).get_string()))
    inv.return_value(GLib.Variant("(ua{sv})", (0, {"choice": GLib.Variant("s", "org.kde.okular")})))


kp.registreer(kde, kp.PAD, kp._info()[2], kde_ac)
echt_app = dienst.maak_app_venster
dienst.maak_app_venster = lambda k: (_ for _ in ()).throw(RuntimeError("proef: het venster lukt niet"))
kp.traceback = type("Stil", (), {"print_exc": staticmethod(lambda: print("      (de fout in het venster is hier nagedaan)"))})
h, uit = roep_ac(["org.kde.okular"], EPUB)
klopt(wacht_tot(lambda: "antwoord" in uit) and uit["antwoord"] == (0, {"choice": "org.kde.okular"})
      and kde_vragen[-1] == ("ChooseApplication", h),
      f"noodweg: AppChooser goes to KDE's portal when our window fails ({uit})")
dienst.maak_app_venster, kp.traceback = echt_app, echte_tb

# 10. Het echte startpunt (main) als eigen proces: neemt de naam, antwoordt (PROEF), en stopt vanzelf als er een tijd
#     niets gevraagd wordt (BUGOS_KIEZER_STIL_MS). Eerst geven wij de naam terug.
Gio.bus_unown_name(eigen_naam)
even(300)
STARTPUNT = SYSTEM / "usr" / "libexec" / "bugos-kiezer-portal"


def heeft_naam() -> bool:
    # De bus zelf (een ander proces) mag wel synchroon: alleen een call_sync naar onszelf wacht op zichzelf.
    return nep.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                         GLib.Variant("(s)", (kp.NAAM,)), GLib.VariantType.new("(b)"), Gio.DBusCallFlags.NONE, 2000,
                         None).unpack()[0]


def start_main(extra: dict, **more) -> subprocess.Popen:
    env = {**os.environ, "BUGOS_PYTHON": str(PY), "BUGOS_KIEZER_STIL_MS": "1500", **extra}
    return subprocess.Popen([sys.executable, str(STARTPUNT)], env=env, **more)


def stopt(proces: subprocess.Popen) -> int | None:
    klok = time.monotonic()
    while proces.poll() is None and time.monotonic() - klok < 15:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)   # (KDE hier blijft antwoorden)
    if proces.poll() is None:
        proces.kill()
        return None
    return proces.returncode


t0 = time.monotonic()
proces = start_main({"BUGOS_KIEZER_PROEF": "annuleer"})
klopt(wacht_tot(heeft_naam, 15000), f"main(): het proces neemt de naam ({(time.monotonic() - t0) * 1000:.0f} ms na starten)")
h, uit = roep("OpenFile", "Proef", {})
klopt(wacht_tot(lambda: "antwoord" in uit, 10000) and uit["antwoord"] == (1, {}), f"main(): antwoordt (proef: annuleer) ({uit})")
code = stopt(proces)
klopt(code == 0, f"main(): stopt vanzelf na een stille tijd (code {code})")

proces = start_main({"BUGOS_KIEZER_PROEF": f"kies:{DOCS / 'a.txt'}"})
wacht_tot(heeft_naam, 15000)
h, uit = roep("OpenFile", "Proef kiezen", {"current_folder": basis["current_folder"]})
klopt(wacht_tot(lambda: "antwoord" in uit, 10000) and uit["antwoord"][0] == 0
      and uit["antwoord"][1].get("uris") == [f"file://{DOCS}/a.txt"] and uit["antwoord"][1].get("writable") is True,
      f"main(): een gekozen bestand komt als uri terug, writable ({uit})")
stopt(proces)

# B699: xdg-desktop-portal asks for this service when it starts, at every sign-in, and waits for it; so does every app that
# needs xdg-desktop-portal. So the name comes at once, and Qt and the window only with the first question.
def has_qt(p: subprocess.Popen) -> bool:
    return "libQt6Widgets" in Path(f"/proc/{p.pid}/maps").read_text()


proces = start_main({"BUGOS_KIEZER_PROEF": "annuleer"})
wacht_tot(heeft_naam, 15000)
light = not has_qt(proces)
_h, one = roep("OpenFile", "First", {})
even(60)   # the second one comes while the window is being loaded
_h, two = roep("OpenFile", "Second", {})
both = wacht_tot(lambda: "antwoord" in one and "antwoord" in two, 15000)
klopt(light and both and one["antwoord"] == two["antwoord"] == (1, {}) and has_qt(proces),
      f"B699: the service has its name before it loads a window ({light}), and the questions that come meanwhile get their answer "
      f"({one}, {two})")
code = stopt(proces)
klopt(code == 0, f"B699: ... and then it stops by itself as before (code {code})")

broken = TMP / "broken-python"
broken.mkdir()
for f in PY.iterdir():
    if f.name not in ("bugos_kiezer.py", "__pycache__"):
        (broken / f.name).symlink_to(f)
(broken / "bugos_kiezer.py").write_text("raise ImportError('for the test')\n")
proces = start_main({"BUGOS_PYTHON": str(broken)}, stderr=subprocess.DEVNULL)
wacht_tot(heeft_naam, 15000)
kde_vragen.clear()
h, uit = roep("OpenFile", "Broken", {})
even(60)
_h2, uit2 = roep("SaveFile", "Broken too", {})
klopt(wacht_tot(lambda: "antwoord" in uit and "antwoord" in uit2, 15000) and uit["antwoord"][0] == uit2["antwoord"][0] == 0
      and [m for m, _p in kde_vragen] == ["OpenFile", "SaveFile"],
      f"our window does not load (after an update): these questions go to KDE's portal ({uit}, {uit2})")
code = stopt(proces)
klopt(code == 0, f"... and it stops by itself too (code {code})")

# Zonder scherm (geen Wayland, geen X, geen offscreen): Qt zou het hele proces stoppen. Dan alleen Gio, alles naar KDE.
zonder = {k: "" for k in ("WAYLAND_DISPLAY", "DISPLAY")}
zonder["QT_QPA_PLATFORM"] = ""
proces = start_main(zonder)
wacht_tot(heeft_naam, 15000)
kde_vragen.clear()
h, uit = roep("SaveFile", "Zonder scherm", {})
klopt(wacht_tot(lambda: "antwoord" in uit, 10000) and uit["antwoord"] == (0, {"uris": ["file:///van-kde.txt"]})
      and kde_vragen == [("SaveFile", h)], f"noodstand zonder scherm: alles via KDE's portal ({uit})")
code = stopt(proces)
klopt(code == 0, f"noodstand: stopt ook vanzelf (code {code})")
Gio.bus_unown_name(kde_naam)

print(f"\n{fouten} fout(en)", flush=True)
shutil.rmtree(TMP, ignore_errors=True)
os._exit(1 if fouten else 0)
