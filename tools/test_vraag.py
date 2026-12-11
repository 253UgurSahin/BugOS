#!/usr/bin/env python3
"""Test van bugos-vraag: het BugOS-venster voor een vraag of melding van een script (bugos-exe, bugos-package,
bugos-developer, bugos-updatecheck). Het vervangt KDE's kdialog; de scripts roepen het aan via vraag, fout en info in
/usr/share/bugos/lib.sh.

Wat er getest wordt:
  1. kop en uitleg: de eerste zin wordt de kop, en er gaat nooit tekst verloren
  2. elke soort (vraag, fout, info): de knoppen, de standaardknop, het rode uitroepteken bij een fout
  3. de afsluitcodes zoals kdialog: Enter, Escape, klikken, het kruisje, Tab + Enter, Enter in de tekst
  4. gewone tekst (geen opmaak), lange woorden breken af, een heel lange tekst schuift (het venster blijft op het
     scherm), licht/donker live, kopiëren, de schermlezer
  5. het echte programma als proces (python3 -I): geen scherm = 3, verkeerd gebruik = 2, Enter = 0, Escape = 1
  6. lib.sh: vraag, fout en info geven de codes door, \\n wordt een nieuwe regel, en zonder venster komt de tekst in
     de terminal zoals eerst
  7. past elk venster (met de echte teksten van de scripts) op 1280 x 800 bij 75, 100, 125 en 150 %, en met grote
     letters, in het Nederlands en het Engels (elke ronde in een eigen proces: QT_SCALE_FACTOR kan maar één keer)
  8. statisch: geen kdialog meer in de BugOS-scripts, de eerste regel met -I, uitvoerbaar, in de bouw en in CI

Er verandert niets aan je computer: alles draait zonder scherm (Qt 'offscreen') in een tijdelijke map.

Gebruik:  python3 tools/test_vraag.py
          python3 tools/test_vraag.py --pas [--groot]   (alleen de schermtest in dit proces; drukt 'PAS ...' af)
"""

from __future__ import annotations

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
HULP = ROOT / "system_files" / "usr" / "libexec" / "bugos-vraag"
LIB = ROOT / "system_files" / "usr" / "share" / "bugos" / "lib.sh"
LETTERS = ROOT / "system_files" / "usr" / "share" / "fonts" / "bugos"
SCALES = ("0.75", "1", "1.25", "1.5")
SCHERM = (1280, 800)
TAAKBALK = 48          # de BugOS-taakbalk onderin (zoals test_native_layout)
TITELBALK_ECHT = 30    # de titelbalk die KWin (Breeze, zonder randen) boven een venster zet
sys.dont_write_bytecode = True
fouten = 0


def klopt(ok: bool, wat: str) -> None:
    global fouten
    print(("OK    " if ok else "FOUT  ") + wat, flush=True)
    if not ok:
        fouten += 1


# De echte teksten van de scripts, zoals lib.sh ze aan het venster geeft (printf %b heeft van \n al een nieuwe regel
# gemaakt), met een voorbeeldnaam ingevuld. (soort, Nederlands, Engels). Plus twee uitersten: een naam van 150 tekens
# zonder spatie, en een tekst die nooit op een scherm past.
LANGE_NAAM = "Setup.X64.nl-nl_O365ProPlusRetail_" + "7d5e4c3b1a2b4c5d8e9f" * 6 + ".exe"
TEKSTEN = {
    "office": ("vraag",
               "Dit lijkt het installatieprogramma van Microsoft Office. Office werkt helaas niet goed op BugOS.\n\n"
               "Wil je Word, Excel, PowerPoint, Outlook en OneDrive in je startmenu? Het is de echte Office van "
               "Microsoft, in je browser, gratis met een Microsoft-account.\n"
               "(Kies Nee om het installatieprogramma toch te proberen.)",
               "This looks like the installer of Microsoft Office. Sadly, Office does not work well on BugOS.\n\n"
               "Do you want Word, Excel, PowerPoint, Outlook and OneDrive in your start menu? It is the real Office "
               "from Microsoft, in your browser, free with a Microsoft account.\n"
               "(Choose No to try the installer anyway.)"),
    "al_op_bugos": ("vraag",
                    "BugOS heeft al KWrite (Teksteditor). Dat doet hetzelfde als dit Windows-programma, en werkt beter "
                    "op BugOS.\n\nWil je KWrite (Teksteditor) openen?\n(Kies Nee om de Windows-versie toch te "
                    "proberen.)",
                    "BugOS already has KWrite (Text editor). It does the same as this Windows program, and works "
                    "better on BugOS.\n\nDo you want to open KWrite (Text editor)?\n(Choose No to try the Windows "
                    "version anyway.)"),
    "winkel": ("vraag",
               "Dit lijkt op een programma waarvoor een betere versie voor BugOS bestaat: Audacity.\n\nWil je "
               "Audacity uit de BugOS Winkel halen?\n(Kies Nee om de Windows-versie toch te proberen.)",
               "This looks like a program that has a better version for BugOS: Audacity.\n\nDo you want to get "
               "Audacity from the BugOS Store?\n(Choose No to try the Windows version anyway.)"),
    "bat": ("vraag",
            "\"opruimen.bat\" is een Windows-script. Het kan bestanden veranderen, net als een programma.\n\n"
            "Open het alleen als je het vertrouwt. Openen?",
            "\"opruimen.bat\" is a Windows script. It can change files, just like a program.\n\n"
            "Only open it if you trust it. Open it?"),
    "gestopt": ("fout",
                "\"MijnSpel-setup.exe\" stopte meteen.\n\nKlikte je op Annuleren? Dan is er niets aan de hand.\n"
                "Anders werkt het misschien niet op BugOS: kijk in de BugOS Winkel of er een versie voor BugOS is.",
                "\"MijnSpel-setup.exe\" stopped right away.\n\nDid you click Cancel? Then nothing is wrong.\n"
                "Otherwise it may not work on BugOS: check the BugOS Store for a BugOS version."),
    "werkt_niet": ("vraag",
                   "Helaas, \"spel.exe\" werkt niet op BugOS (nog niet).\n\nVaak mist er een onderdeel van "
                   "Microsoft, zoals Visual C++ of .NET. Wil je dat toevoegen in Windows-programma's en het daarna "
                   "opnieuw proberen?\n\nTip: kijk ook in de BugOS Winkel of er een versie voor BugOS is. Je computer "
                   "is niet kapot, er is niks veranderd.",
                   "Sorry, \"spel.exe\" does not work on BugOS (yet).\n\nOften a component from Microsoft is "
                   "missing, like Visual C++ or .NET. Do you want to add it in Windows programs and then try "
                   "again?\n\nTip: also check the BugOS Store for a BugOS version. Your computer is fine, nothing "
                   "has changed."),
    "niet_gevonden": ("fout", "Ik kan dit bestand niet vinden.", "I cannot find this file."),
    "geen_wine": ("fout", "Windows-programma's openen is nog niet klaar op deze computer.",
                  "Opening Windows programs is not set up on this computer yet."),
    "vol": ("fout",
            "Klaarzetten voor Windows-programma's lukte niet: je computer is vol. Maak eerst ruimte (bijv. de "
            "prullenbak leegmaken in Bestanden) en probeer het dan nog eens.",
            "Preparing for Windows programs did not work: your computer is full. Make room first (for example "
            "empty the trash in Files) and then try again."),
    "pakket_winkel": ("vraag",
                      "\"gimp\" staat ook in de BugOS Winkel. Dat is veiliger en wordt bijgewerkt met de rest.\n\n"
                      "Wil je het uit de Winkel halen?",
                      "\"gimp\" is also in the BugOS Store. That is safer and is updated with everything else.\n\n"
                      "Do you want to get it from the Store?"),
    "pakket": ("vraag",
               "Wil je \"hello\" installeren?\n\nBugOS zet het in een apart doosje, zodat het BugOS zelf niet kapot "
               "kan maken. Het kan wel bij je eigen bestanden, zoals elk programma: installeer het alleen als je de "
               "website vertrouwt.\n\nDaarna staat het gewoon in je startmenu.\n\nDe eerste keer haalt BugOS eerst "
               "het doosje op (ongeveer 287 MB downloaden) en zet het klaar. Dat duurt al gauw 5 tot 15 minuten. "
               "Je kunt intussen gewoon doorwerken; een melding laat zien hoe ver het is.",
               "Do you want to install \"hello\"?\n\nBugOS puts it in a separate box, so it cannot break BugOS "
               "itself. It can still use your own files, like any program: only install it if you trust the "
               "website.\n\nAfterwards it is in your start menu.\n\nThe first time, BugOS first downloads the box "
               "(about 287 MB) and sets it up. That easily takes 5 to 15 minutes. You can keep working meanwhile; "
               "a notification shows how far it is."),
    "pakket_mislukt": ("fout", "Het installeren van \"hello\" is niet gelukt. Je computer is niet veranderd.",
                       "Installing \"hello\" did not work. Your computer has not changed."),
    "ontwikkelaar": ("fout",
                     "Ontwikkelaarsmodus klaarzetten lukte niet. Visual Studio Code kon niet van Flathub worden "
                     "geïnstalleerd. Je internet werkt, maar de server kon niet worden bereikt. Sommige netwerken "
                     "(zoals een gastnetwerk) houden dat tegen: probeer het op een ander netwerk, of later "
                     "opnieuw.\n\nWat er precies gebeurde, staat in dit bestand: "
                     "/home/bugie/.local/state/bugos/ontwikkelaar.log",
                     "Setting up developer mode did not work. Visual Studio Code could not be installed from "
                     "Flathub. Your internet works, but the server could not be reached. Some networks (like a guest "
                     "network) block this: try another network, or try again later.\n\nWhat exactly happened is in "
                     "this file: /home/bugie/.local/state/bugos/ontwikkelaar.log"),
    "update": ("fout", "De update is niet gelukt. Er is niks veranderd; probeer het later opnieuw.",
               "The update did not work. Nothing has changed; try again later."),
    "info": ("info", "Microsoft 365 staat in je startmenu.\n\nWord, Excel, PowerPoint, Outlook en OneDrive. Log in "
                     "met je Microsoft-account.",
             "Microsoft 365 is in your start menu.\n\nWord, Excel, PowerPoint, Outlook and OneDrive. Sign in with "
             "your Microsoft account."),
    "lange_naam": ("fout", f"Het installeren van \"{LANGE_NAAM}\" is niet gelukt. Je computer is niet veranderd.",
                   f"Installing \"{LANGE_NAAM}\" did not work. Your computer has not changed."),
    "heel_lang": ("vraag",
                  "Helaas, \"spel.exe\" werkt niet op BugOS (nog niet).\n\n"
                  + "Vaak mist er een onderdeel van Microsoft, zoals Visual C++ of .NET.\n" * 60 + "\nToevoegen?",
                  "Sorry, \"spel.exe\" does not work on BugOS (yet).\n\n"
                  + "Often a component from Microsoft is missing, like Visual C++ or .NET.\n" * 60 + "\nAdd it?"),
}


def laad_hulp():
    """Het programma bugos-vraag als module (net als test_invoer met bugos-invoer). Eerst bugos_ui uit deze repo:
    het programma zet /usr/lib/bugos/python vooraan in sys.path, en op een BugOS-computer mag die oudere versie niet
    winnen (een module die al geladen is, laadt Python niet opnieuw)."""
    sys.path.insert(0, str(PY))
    import bugos_ui  # noqa: F401
    import bugos_shell  # noqa: F401
    lader = importlib.machinery.SourceFileLoader("bugos_vraag", str(HULP))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("bugos_vraag", lader))
    lader.exec_module(module)
    return module


def verwerk(ms: int = 60) -> None:
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    lus = QEventLoop()
    QTimer.singleShot(ms, lus.quit)
    lus.exec()
    QApplication.processEvents()


# ============================================================================ schermtest (eigen proces) ===

def pas(groot: bool) -> int:
    """Zet elk voorbeeld in een venster op dit scherm en druk af wat niet past ('PAS naam probleem')."""
    v = laad_hulp()
    import bugos_ui
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QApplication, QPushButton
    if groot:
        bugos_ui.letter_schaal = lambda _f: 1.5   # zoals KDE 'Grote letters' (12 punten in plaats van 10)
    app = bugos_ui.maak_app("bugos-vraag", "bugos-vraag", ["bugos-vraag"])
    scherm = app.primaryScreen().geometry()
    hoog = scherm.height() - TAAKBALK - TITELBALK_ECHT   # wat er onder de titelbalk en boven de taakbalk vrij is
    for naam, (soort, nl, en) in TEKSTEN.items():
        w = v.VraagVenster(soort, nl if bugos_ui.TAAL == "nl" else en)
        w.show()
        verwerk()
        problemen = []
        if w.width() > scherm.width() or w.height() > hoog:
            problemen.append(f"venster {w.width()}x{w.height()} > {scherm.width()}x{hoog}")
        b = w.bericht
        doc = b.document()
        if b.horizontalScrollBar().maximum() > 0 or doc.size().width() > b.viewport().width() + 1:
            problemen.append(f"tekst breder dan het vak ({doc.size().width():.0f} > {b.viewport().width()})")
        if not b.schuift() and doc.size().height() > b.viewport().height() + 1:
            problemen.append(f"tekst afgeknipt ({doc.size().height():.0f} > {b.viewport().height()})")
        if naam != "heel_lang" and b.schuift():
            problemen.append("een gewone tekst schuift (het venster had hoger gekund)")
        binnen = w.rect()
        for knop in w.findChildren(QPushButton):
            plek = QRect(knop.mapTo(w, QPoint(0, 0)), knop.size())
            if not binnen.contains(plek) or knop.visibleRegion().isEmpty():
                problemen.append(f"knop {knop.text()!r} niet (helemaal) te zien")
            if knop.sizeHint().width() > knop.width() + 1:
                problemen.append(f"knop {knop.text()!r} te smal {knop.width()}<{knop.sizeHint().width()}")
        if w.chip is not None and not binnen.contains(QRect(w.chip.mapTo(w, QPoint(0, 0)), w.chip.size())):
            problemen.append("uitroepteken niet te zien")
        for p in problemen:
            print(f"PAS {naam} {p}", flush=True)
        print(f"MAAT {naam} {w.width()}x{w.height()}", flush=True)
        w.close()
        w.deleteLater()
    QApplication.processEvents()
    print("KLAAR", flush=True)
    sys.stdout.flush()
    os._exit(0)


if len(sys.argv) > 1 and sys.argv[1] == "--pas":
    pas("--groot" in sys.argv)


def schermtest() -> None:
    """Elke schaal in het Nederlands en het Engels, en met grote letters bij 100 % en bij 150 % (het krapste: 853 x 533
    px vrij, met letters van anderhalf keer zo groot): elk in een eigen proces, allemaal tegelijk."""
    tmp = Path(tempfile.mkdtemp(prefix="bugos-vraag-pas-"))
    rondes = [(s, taal, False) for s in SCALES for taal in ("nl_NL.UTF-8", "en_US.UTF-8")]
    rondes += [("1", "nl_NL.UTF-8", True), ("1", "en_US.UTF-8", True), ("1.5", "nl_NL.UTF-8", True)]
    conf = tmp / "scherm.json"
    conf.write_text(json.dumps({"screens": [{"name": "s", "x": 0, "y": 0, "width": SCHERM[0], "height": SCHERM[1],
                                             "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}), encoding="utf-8")
    processen = []
    for schaal, taal, groot in rondes:
        env = dict(os.environ, QT_QPA_PLATFORM=f"offscreen:configfile={conf}", QT_SCALE_FACTOR=schaal,
                   LANG=taal, LC_ALL=taal, BUGOS_THEMA="licht", BUGOS_LETTERS=str(LETTERS),
                   PYTHONDONTWRITEBYTECODE="1", HOME=str(tmp), XDG_CONFIG_HOME=str(tmp / ".config"))
        env.pop("LANGUAGE", None)
        p = subprocess.Popen([sys.executable, __file__, "--pas"] + (["--groot"] if groot else []), env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(tmp))
        processen.append((schaal, taal, groot, p))
    for schaal, taal, groot, p in processen:
        naam = f"{float(schaal) * 100:.0f} % {taal[:2]}" + (" grote letters" if groot else "")
        try:
            uit, err = p.communicate(timeout=300)
        except subprocess.TimeoutExpired:
            p.kill()
            klopt(False, f"past: {naam}: het proces bleef hangen")
            continue
        regels = uit.splitlines()
        pas_regels = [r for r in regels if r.startswith("PAS ")]
        klaar = "KLAAR" in regels
        if not klaar:
            print("      " + err.strip()[-600:])
        maten = " ".join(r.split()[2] for r in regels if r.startswith("MAAT ") and r.split()[1] in ("pakket", "heel_lang"))
        klopt(klaar and not pas_regels,
              f"past: elk venster op 1280 x 800 bij {naam} (pakket, heel lang: {maten})"
              + ("".join("\n      " + r for r in pas_regels[:8])))
    shutil.rmtree(tmp, ignore_errors=True)


# ========================================================================================= in dit proces ===

TMP = Path(tempfile.mkdtemp(prefix="bugos-vraag-test-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.pop("LANGUAGE", None)
os.environ.update(LANG="nl_NL.UTF-8", LC_ALL="nl_NL.UTF-8", BUGOS_THEMA="licht", BUGOS_LETTERS=str(LETTERS),
                  HOME=str(TMP / "thuis"), XDG_CONFIG_HOME=str(TMP / "thuis" / ".config"),
                  WAYLAND_DISPLAY="bugos-test")   # 'er is een scherm' (Qt zelf blijft offscreen)
(TMP / "thuis" / ".config").mkdir(parents=True)

v = laad_hulp()
import bugos_ui  # noqa: E402
from bugos_widgets import IcoonChip  # noqa: E402
from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtGui import QGuiApplication, QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

app = bugos_ui.maak_app("bugos-vraag", "bugos-vraag", ["bugos-vraag"])
_echte_maak_app = v.maak_app
v.maak_app = lambda *a, **k: QApplication.instance() or _echte_maak_app(*a, **k)   # één QApplication per proces

# ------------------------------------------------------------------------------------- 1. kop en uitleg ---
ku = v.kop_en_uitleg
klopt(ku("Ik kan dit bestand niet vinden.") == ("Ik kan dit bestand niet vinden.", ""),
      "kop: één zin is alleen een kop (geen lege uitleg eronder)")
kop, uitleg = ku(TEKSTEN["office"][1])
klopt(kop == "Dit lijkt het installatieprogramma van Microsoft Office." and uitleg.startswith("Office werkt helaas"),
      f"kop: de eerste zin wordt de kop, de rest de uitleg ({kop!r})")
klopt(ku(TEKSTEN["pakket"][1])[0] == "Wil je \"hello\" installeren?", "kop: een vraag ('Wil je \"hello\" installeren?')")
klopt(ku("\"Mijn spel. Deel 2.exe\" stopte meteen.\n\nKlikte je op Annuleren?")[0] == "\"Mijn spel. Deel 2.exe\" stopte meteen.",
      "kop: een punt binnen een naam tussen aanhalingstekens is geen einde van de zin")
klopt(ku(TEKSTEN["vol"][1])[0] == "Klaarzetten voor Windows-programma's lukte niet: je computer is vol.",
      "kop: 'bijv. de prullenbak' (kleine letter erna) breekt de zin niet")
klopt(ku("Gebruik bijv. Firefox. Daarna gaat het vanzelf.")[0] == "Gebruik bijv. Firefox.",
      "kop: ook niet met een hoofdletter na een afkorting ('bijv. Firefox')")
klopt(ku("Dit .rpm-bestand is kapot. Download het nog eens.")[0] == "Dit .rpm-bestand is kapot.",
      "kop: '.rpm' midden in een zin is geen einde")
klopt(ku("Regel een\nRegel twee.") == ("Regel een", "Regel twee."), "kop: een nieuwe regel sluit de kop af")
lang = "Een heel lange eerste zin " + "die maar doorgaat " * 12 + "en pas dan stopt. Tweede zin."
klopt(ku(lang) == ("", lang), "kop: een eerste zin van meer dan 160 tekens is geen kop (alles is uitleg)")
klopt(ku("  \n\nKlaar.\n\n") == ("Klaar.", ""), "kop: lege regels en spaties eromheen tellen niet")
heel = True
for _naam, (_s, _nl, _en) in TEKSTEN.items():
    for _tekst in (_nl, _en):
        _k, _u = ku(_tekst)
        heel = heel and (" ".join((_k + " " + _u).split()) == " ".join(_tekst.split()))
klopt(heel, "kop: er gaat nooit tekst verloren (kop + uitleg = de hele tekst, bij elk voorbeeld)")


# ------------------------------------------------------------------------------- 2. de soorten vensters ---
def venster(soort: str, tekst: str):
    w = v.VraagVenster(soort, tekst)
    w.show()
    verwerk()
    return w


_b = venster("bezig", "BugOS zet Windows-programma's klaar\nDit duurt een paar minuten.")
from PySide6.QtWidgets import QProgressBar  # noqa: E402

_balken = _b.findChildren(QProgressBar)
klopt(_b.bericht.kop == "BugOS zet Windows-programma's klaar" and len(_balken) == 1 and _balken[0].maximum() == 0
      and [k.text() for k in _b.findChildren(QPushButton) if k.isVisible()] == ["Verbergen"],
      "busy: the first line as the heading, a moving bar, and only 'Hide'")
_b._klok.invalidate()
_b._klok.start()
_b.duur.setText("")
_b._toon_duur()
klopt(_b.duur.text() == "", "busy: no 'minutes so far' in the first minute")
_b.close()
w = venster("vraag", TEKSTEN["bat"][1])
knoppen = [k for k in w.findChildren(QPushButton) if k.isVisible()]
klopt([k.text() for k in knoppen] == ["Nee", "Ja"] and knoppen[1].property("soort") == "hoofd"
      and knoppen[0].property("soort") == "stil", "vraag: rechtsonder 'Nee' (stil) en dan de rode 'Ja'")
klopt(w.standaard == "Ja" and (w.ja.hasFocus() or w.focusWidget() is w.ja), "vraag: Enter kiest 'Ja' (zoals kdialog), de focus staat op 'Ja'")
klopt(w.chip is None and not w.findChildren(IcoonChip), "vraag: geen uitroepteken")
klopt(w.windowTitle() == "BugOS" and w.accessibleName() == "\"opruimen.bat\" is een Windows-script.",
      "vraag: 'BugOS' in de titelbalk; de schermlezer hoort de kop")
klopt(w.bericht.kop == "\"opruimen.bat\" is een Windows-script." and w.bericht.uitleg.endswith("Openen?"),
      "vraag: kop en uitleg komen uit de tekst van het script")
vlaggen = w.windowFlags()
klopt(bool(vlaggen & Qt.WindowType.WindowCloseButtonHint) and not vlaggen & Qt.WindowType.WindowMinimizeButtonHint
      and not vlaggen & Qt.WindowType.WindowMaximizeButtonHint and w.minimumSize() == w.maximumSize(),
      "vraag: een dialoog (alleen het kruisje, vaste maat: niet minimaliseren of maximaliseren, C-07)")
w.close()
w = venster("fout", TEKSTEN["pakket_mislukt"][1])
knoppen = [k for k in w.findChildren(QPushButton) if k.isVisible()]
klopt([k.text() for k in knoppen] == ["Sluiten"] and knoppen[0].property("soort") == "hoofd" and w.nee is None,
      "fout: één rode knop 'Sluiten' (geen Ja/Nee)")
klopt(isinstance(w.chip, IcoonChip) and w.chip.isVisible() and w.chip.lijn == "uitroep" and w.chip.accessibleName() == "Fout",
      "fout: een rood uitroepteken (teken én kleur, docs/BRAND.md), met een naam voor de schermlezer")
w.close()
w = venster("info", TEKSTEN["info"][1])
knoppen = [k for k in w.findChildren(QPushButton) if k.isVisible()]
klopt([k.text() for k in knoppen] == ["Sluiten"] and w.chip is None, "info: één knop 'Sluiten', geen uitroepteken")
w.close()


# --------------------------------------------------------------------------------- 3. de afsluitcodes ---
def draai_main(argv: list[str], doe) -> tuple[int, object]:
    """main(argv) zoals het programma hem draait, en 'doe(venster)' zodra het venster open is. (code, venster)."""
    gezien: list = []

    def zoek() -> None:
        w_ = QApplication.activeModalWidget()
        if not isinstance(w_, v.VraagVenster):
            QTimer.singleShot(20, zoek)
            return
        gezien.append(w_)
        w_.activateWindow()
        QApplication.processEvents()
        doe(w_)

    def nood() -> None:   # nooit blijven hangen: na 8 s dicht (dat telt dan als 'nee', en de controle faalt)
        for x in QApplication.topLevelWidgets():
            if isinstance(x, v.VraagVenster) and x.isVisible():
                x.reject()

    QTimer.singleShot(50, zoek)
    noodrem = QTimer()
    noodrem.setSingleShot(True)
    noodrem.timeout.connect(nood)
    noodrem.start(8000)
    code = v.main(argv)
    noodrem.stop()
    return code, (gezien[-1] if gezien else None)


def toets(sleutel, op: str = ""):
    """Druk op een toets in het venster; op = 'nee'/'bericht': eerst daar de focus (zoals met Tab of een klik)."""
    def doe(w_) -> None:
        doel = {"nee": w_.nee, "bericht": w_.bericht}.get(op) or w_.focusWidget() or w_.ja
        doel.setFocus(Qt.FocusReason.TabFocusReason if op == "nee" else Qt.FocusReason.MouseFocusReason)
        QApplication.processEvents()
        QTest.keyClick(doel, sleutel)
    return doe


def klik(wie: str):
    return lambda w_: QTest.mouseClick(getattr(w_, wie), Qt.MouseButton.LeftButton)


VRAAG = ["bugos-vraag", "vraag", TEKSTEN["winkel"][1]]
FOUT = ["bugos-vraag", "fout", TEKSTEN["update"][1]]
INFO = ["bugos-vraag", "info", TEKSTEN["info"][1]]
for argv, doe, verwacht, wat in (
        (VRAAG, toets(Qt.Key.Key_Return), 0, "vraag: Enter = Ja (0)"),
        (VRAAG, toets(Qt.Key.Key_Enter), 0, "vraag: Enter op het rekenblok = Ja (0)"),
        (VRAAG, toets(Qt.Key.Key_Escape), 1, "vraag: Escape = Nee (1)"),
        (VRAAG, klik("ja"), 0, "vraag: klik op Ja = 0"),
        (VRAAG, klik("nee"), 1, "vraag: klik op Nee = 1"),
        (VRAAG, lambda w_: w_.close(), 1, "vraag: het kruisje (venster sluiten) = Nee (1)"),
        (VRAAG, toets(Qt.Key.Key_Return, "nee"), 1, "vraag: met Tab op 'Nee' en dan Enter = Nee (Enter doet de knop waar je op staat)"),
        (VRAAG, toets(Qt.Key.Key_Return, "bericht"), 0, "vraag: in de tekst geklikt en dan Enter = Ja (de tekst slikt Enter niet in)"),
        (VRAAG, toets(Qt.Key.Key_Escape, "bericht"), 1, "vraag: in de tekst geklikt en dan Escape = Nee"),
        (FOUT, toets(Qt.Key.Key_Return), 0, "fout: Enter sluit (0)"),
        (FOUT, toets(Qt.Key.Key_Escape), 0, "fout: Escape sluit ook (0, zoals kdialog --sorry)"),
        (FOUT, lambda w_: w_.close(), 0, "fout: het kruisje sluit (0)"),
        (INFO, toets(Qt.Key.Key_Return), 0, "info: Enter sluit (0)"),
        (INFO, toets(Qt.Key.Key_Escape), 0, "info: Escape sluit ook (0, zoals kdialog --msgbox)")):
    code, gezien = draai_main(argv, doe)
    klopt(code == verwacht and gezien is not None, f"{wat} (kreeg {code})")

# Verkeerd gebruik: niets tonen, code 2. Geen scherm: niets tonen, code 3 (en lib.sh zet de tekst in de terminal).
voor = len([x for x in QApplication.topLevelWidgets() if isinstance(x, v.VraagVenster)])
_uitleg = io.StringIO()
with contextlib.redirect_stderr(_uitleg):   # de uitleg 'Gebruik: ...' hoort niet tussen de testregels
    _codes = [v.main(a) for a in (["bugos-vraag"], ["bugos-vraag", "vraag"], ["bugos-vraag", "onzin", "tekst"],
                                  ["bugos-vraag", "fout", "  \n "], ["bugos-vraag", "fout", "a", "b"])]
klopt(_codes == [2] * 5 and _uitleg.getvalue().count("Gebruik: bugos-vraag") == 5,
      f"verkeerd gebruik (geen tekst, onbekende soort, te veel): code 2, met uitleg ({_codes})")
_oud = {k: os.environ.pop(k, None) for k in ("WAYLAND_DISPLAY", "DISPLAY", "XDG_RUNTIME_DIR")}
klopt(v.main(["bugos-vraag", "vraag", "Wil je dit?"]) == 3, "geen scherm (geen WAYLAND_DISPLAY of DISPLAY): code 3")
for _k, _w in _oud.items():
    if _w is not None:
        os.environ[_k] = _w
na = len([x for x in QApplication.topLevelWidgets() if isinstance(x, v.VraagVenster)])
klopt(na == voor, "verkeerd gebruik en geen scherm: er is geen venster gemaakt")
_run = TMP / "run"
_run.mkdir()
klopt(not v.heeft_scherm({}) and v.heeft_scherm({"WAYLAND_DISPLAY": "wayland-1"}) and v.heeft_scherm({"DISPLAY": ":0"})
      and not v.heeft_scherm({"XDG_RUNTIME_DIR": str(_run)}),
      "scherm: WAYLAND_DISPLAY of DISPLAY telt, een lege XDG_RUNTIME_DIR niet")
(_run / "wayland-0").touch()
klopt(v.heeft_scherm({"XDG_RUNTIME_DIR": str(_run)}) and v.wayland_plek({"XDG_RUNTIME_DIR": str(_run)}) == "wayland-0"
      and v.wayland_plek({"XDG_RUNTIME_DIR": str(_run), "WAYLAND_DISPLAY": "wayland-1"}) == ""
      and v.wayland_plek({"XDG_RUNTIME_DIR": str(_run), "DISPLAY": ":0"}) == "",
      "scherm: wayland-0 in XDG_RUNTIME_DIR telt ook (een dienst zonder WAYLAND_DISPLAY), maar nooit boven wat er staat")
# Zo'n dienst: main zet dan zelf WAYLAND_DISPLAY=wayland-0, anders kiest Qt X11 en breekt het af.
_oud = {k: os.environ.pop(k, None) for k in ("WAYLAND_DISPLAY", "DISPLAY", "XDG_RUNTIME_DIR")}
os.environ["XDG_RUNTIME_DIR"] = str(_run)
code, _ = draai_main(["bugos-vraag", "fout", "Het lukte niet."], toets(Qt.Key.Key_Return))
_gezet = os.environ.get("WAYLAND_DISPLAY")
for _k, _w in _oud.items():
    os.environ.pop(_k, None)
    if _w is not None:
        os.environ[_k] = _w
klopt(code == 0 and _gezet == "wayland-0",
      f"scherm: alleen wayland-0 (geen WAYLAND_DISPLAY): het venster komt, en Qt krijgt WAYLAND_DISPLAY=wayland-0 ({_gezet})")

# --------------------------------------------------------------- 4. tekst, afbreken, schuiven, thema ---
w = venster("fout", "Het installeren van \"<b>vet</b> & <h1>Gratis</h1>.exe\" is niet gelukt. Je computer is niet veranderd.")
klopt("<b>vet</b> & <h1>Gratis</h1>.exe" in w.bericht.toPlainText() and "&lt;h1&gt;" in w.bericht.toHtml(),
      "U251: een naam met <opmaak> staat er letterlijk (gewone tekst, nooit opmaak)")
w.close()
w = venster("fout", TEKSTEN["lange_naam"][1])
b = w.bericht
klopt(w.width() <= bugos_ui.px(v.BREED_MAX) and b.horizontalScrollBar().maximum() == 0
      and b.document().size().width() <= b.viewport().width() + 1 and LANGE_NAAM in b.toPlainText(),
      f"lang woord (een naam van {len(LANGE_NAAM)} tekens zonder spatie): breekt af binnen het venster ({w.width()} px), "
      "de naam blijft heel")
klopt(not b.schuift() and b.document().size().height() <= b.viewport().height() + 1,
      "lang woord: alle regels staan in beeld (niets afgeknipt, geen schuifbalk)")
w.close()
w = venster("vraag", TEKSTEN["heel_lang"][1])
vrij = bugos_ui.vrije_ruimte()
klopt(w.height() + bugos_ui.TITELBALK <= vrij.height() and w.bericht.schuift() and not w.ja.visibleRegion().isEmpty()
      and not w.nee.visibleRegion().isEmpty(),
      f"heel lange tekst: het venster past op het scherm ({w.height()} px van {vrij.height()}), de tekst schuift, "
      "Ja en Nee blijven in beeld")
w.close()
for _naam in ("office", "pakket", "ontwikkelaar", "niet_gevonden"):
    w = venster(TEKSTEN[_naam][0], TEKSTEN[_naam][1])
    _b = w.bericht
    _gat = w.ja.geometry().top() - _b.geometry().bottom()
    klopt(not _b.schuift() and _b.document().size().height() <= _b.viewport().height() + 1 and 0 < _gat <= 24
          and bugos_ui.px(v.BREED_MIN) <= w.width() <= bugos_ui.px(v.BREED_MAX),
          f"{_naam}: de hele tekst in beeld, geen lege strook boven de knoppen ({_gat} px), {w.width()} px breed")
    w.close()


def kleur_van(b, blok: int) -> str:
    c = QTextCursor(b.document().findBlockByNumber(blok))
    c.movePosition(QTextCursor.MoveOperation.NextCharacter)
    return c.charFormat().foreground().color().name().upper()


w = venster("vraag", TEKSTEN["bat"][1])
licht = (kleur_van(w.bericht, 0), kleur_van(w.bericht, 1))
bugos_ui.zet_thema(True, app)
verwerk()
donker = (kleur_van(w.bericht, 0), kleur_van(w.bericht, 1))
bugos_ui.zet_thema(False, app)
verwerk()
klopt(licht == (bugos_ui.KLEUREN["licht"]["tekst"], bugos_ui.KLEUREN["licht"]["tekst2"])
      and donker == (bugos_ui.KLEUREN["donker"]["tekst"], bugos_ui.KLEUREN["donker"]["tekst2"]),
      f"licht/donker live: kop en uitleg krijgen meteen de kleuren van het andere thema ({licht} -> {donker})")
klopt(w.bericht.toPlainText().startswith("\"opruimen.bat\" is een Windows-script.") and w.bericht.kop and w.bericht.uitleg,
      "licht/donker live: de tekst blijft dezelfde")
w.bericht.kopieer()
klopt(QGuiApplication.clipboard().text() == TEKSTEN["bat"][1],
      "kopiëren zonder iets te kiezen: de hele boodschap naar het klembord, precies zoals het script hem gaf")
_c = w.bericht.textCursor()
_c.setPosition(1)
_c.setPosition(13, QTextCursor.MoveMode.KeepAnchor)
w.bericht.setTextCursor(_c)
w.bericht.kopieer()
klopt(QGuiApplication.clipboard().text() == "opruimen.bat", "kopiëren met iets gekozen: alleen dat")
klopt(w.bericht.focusPolicy() == Qt.FocusPolicy.ClickFocus and w.bericht.isReadOnly()
      and w.bericht.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu,
      "de tekst: alleen lezen, Tab slaat hem over (alleen een klik), eigen rechtsklikmenu (BugOS-taal, niet Qt's Engels)")
w.close()

# ------------------------------------------------------------------------- 5. het echte programma als proces ---
eerste = HULP.read_text(encoding="utf-8").splitlines()[0]
klopt(eerste == "#!/usr/bin/python3 -I", f"programma: de eerste regel is '#!/usr/bin/python3 -I' ({eerste})")
klopt(os.access(HULP, os.X_OK), "programma: /usr/libexec/bugos-vraag is uitvoerbaar (git add --chmod=+x)")
# Een kopie die de modules van deze repo neemt (zoals de shell-tests lib.sh uit de repo nemen), met deze Python.
_bron = HULP.read_text(encoding="utf-8")
_plek = 'sys.path.insert(0, "/usr/lib/bugos/python")'
klopt(_bron.count(_plek) == 1, "programma: neemt zijn modules alleen uit /usr/lib/bugos/python")
KOPIE = TMP / "bugos-vraag"
# Alleen de eerste regel vervangen (de Python van deze test, met -I) en de plek van de modules; de rest blijft precies.
_kop, _rest = _bron.split("\n", 1)
KOPIE.write_text(f"#!{sys.executable} -I\n" + _rest.replace(_plek, f"sys.path.insert(0, {str(PY)!r})"),
                 encoding="utf-8")
KOPIE.chmod(KOPIE.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
(TMP / "leeg").mkdir()
SCHOON = {k: w_ for k, w_ in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "QT_QPA_PLATFORM")}
# C.UTF-8 is er altijd (en_US of nl_NL hoeft niet geïnstalleerd te zijn: dan zet bash een waarschuwing op stderr, en
# die mag de controles van de terminal-uitvoer hieronder niet in de war brengen). Taal C = Engels.
SCHOON.update(XDG_RUNTIME_DIR=str(TMP / "leeg"), LANG="C.UTF-8", LC_ALL="C.UTF-8")
SCHOON.pop("PYTHONPATH", None)


def proces(*args: str, env: dict | None = None, timeout: int = 60) -> tuple[subprocess.CompletedProcess, float]:
    begin = time.monotonic()
    r = subprocess.run([str(KOPIE), *args], env=env or SCHOON, capture_output=True, text=True, timeout=timeout,
                       cwd=str(TMP))
    return r, time.monotonic() - begin


r, duur = proces("fout", "Het lukte niet.")
klopt(r.returncode == 3 and r.stdout == "" and duur < 30,
      f"proces: geen scherm -> code 3 meteen ({duur:.1f} s), geen venster dat blijft wachten ({r.stderr.strip()[-200:]})")
r, _ = proces("onzin", "x")
klopt(r.returncode == 2 and "Gebruik" in r.stderr, "proces: onbekende soort -> code 2 met uitleg")
r, _ = proces("vraag")
klopt(r.returncode == 2, "proces: geen tekst -> code 2")
# python3 -I: een eigen PySide6 via PYTHONPATH (of in ~/.local) mag het venster nooit veranderen of kapotmaken.
# Hier een nep-PySide6 die meteen met code 99 stopt: met -I wordt hij niet eens bekeken.
(TMP / "pp" / "PySide6").mkdir(parents=True)
(TMP / "pp" / "PySide6" / "__init__.py").write_text("raise SystemExit(99)\n", encoding="utf-8")
r, _ = proces("fout", "Het lukte niet.", env=dict(SCHOON, PYTHONPATH=str(TMP / "pp")))
klopt(r.returncode == 3, f"proces: python3 -I: een PySide6 uit PYTHONPATH wordt niet geladen ({r.returncode})")
# Met een (nep)scherm: het venster verschijnt en wacht op een antwoord. Een klein stuurprogramma drukt dan op een
# toets, zoals iemand dat doet; de afsluitcode is die van het echte proces.
STUUR = r'''
import runpy, sys
from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog
kopie, toets = sys.argv[1], sys.argv[2]
echt = QDialog.exec
def exec_(self):
    def doe():
        self.activateWindow()
        QApplication.processEvents()
        QTest.keyClick(self.focusWidget() or self, getattr(Qt.Key, toets))
    QTimer.singleShot(300, doe)
    QTimer.singleShot(20000, self.reject)   # nooit blijven hangen
    return echt(self)
QDialog.exec = exec_
sys.argv = [kopie] + sys.argv[3:]
runpy.run_path(kopie, run_name="__main__")
'''
MET_SCHERM = dict(SCHOON, WAYLAND_DISPLAY="bugos-test", QT_QPA_PLATFORM="offscreen")
for args, verwacht, wat in ((("Key_Return", "vraag", "Wil je dit?"), 0, "vraag + Enter = 0"),
                            (("Key_Escape", "vraag", "Wil je dit?"), 1, "vraag + Escape = 1"),
                            (("Key_Escape", "fout", "Het lukte niet."), 0, "fout + Escape = 0"),
                            (("Key_Return", "info", "Klaar."), 0, "info + Enter = 0")):
    r = subprocess.run([sys.executable, "-I", "-c", STUUR, str(KOPIE), *args], env=MET_SCHERM, capture_output=True,
                       text=True, timeout=120, cwd=str(TMP))
    klopt(r.returncode == verwacht and "Traceback" not in r.stderr,
          f"proces met een scherm: {wat} (kreeg {r.returncode}){(' ' + r.stderr.strip()[-300:]) if r.returncode != verwacht else ''}")

# ------------------------------------------------------------------------------------------------ 6. lib.sh ---
NEP = TMP / "nep-vraag"
NEP.write_text('#!/usr/bin/bash\nprintf "%s" "$1" >"$NEP_MAP/soort"\nprintf "%s" "$2" >"$NEP_MAP/tekst"\n'
               'exit "${NEP_CODE:-0}"\n', encoding="utf-8")
NEP.chmod(0o755)


def lib(opdracht: str, code: int = 0, hulp: str | None = None, tekst: str = "") -> subprocess.CompletedProcess:
    """Draai 'opdracht' in bash met lib.sh van deze repo; BUGOS_VRAAG is de nep (of 'hulp'), die 'code' teruggeeft."""
    for f in ("soort", "tekst"):
        (TMP / f).unlink(missing_ok=True)
    env = dict(SCHOON, BUGOS_VRAAG=hulp or str(NEP), NEP_MAP=str(TMP), NEP_CODE=str(code), TEKST=tekst)
    return subprocess.run(["bash", "-c", '. "$1"; ' + opdracht, "_", str(LIB)], env=env, capture_output=True,
                          text=True, timeout=120)


def gelezen(naam: str) -> str:
    try:
        return (TMP / naam).read_text(encoding="utf-8")
    except OSError:
        return ""


r = lib('vraag "Wil je dit?\\n\\nEcht?"', 0)
klopt(r.returncode == 0 and gelezen("soort") == "vraag" and gelezen("tekst") == "Wil je dit?\n\nEcht?",
      "lib.sh vraag: roept 'bugos-vraag vraag <tekst>' aan, \\n wordt een nieuwe regel (printf %b, zoals eerst)")
klopt(lib('vraag "x?"', 1).returncode == 1 and lib('vraag "x?"', 3).returncode == 3,
      "lib.sh vraag: Nee (1) en geen scherm (3) zijn geen Ja: 'if vraag' gaat niet door")
r = lib('fout "Het lukte niet."', 0)
klopt(r.returncode == 0 and gelezen("soort") == "fout" and r.stdout == "" and r.stderr == "",
      "lib.sh fout: een fout-venster; gelukt, dan niets in de terminal")
r = lib('fout "Het lukte niet."', 3)
klopt(r.returncode == 0 and r.stderr.strip() == "Het lukte niet." and r.stdout == "",
      "lib.sh fout: geen scherm (3): de tekst in de terminal (stderr), zoals eerst")
r = lib('fout "Het lukte niet."', hulp=str(TMP / "bestaat-niet"))
klopt(r.stderr.strip().endswith("Het lukte niet."), "lib.sh fout: zonder het programma (127): ook de tekst in de terminal")
r = lib('info "Klaar."', 0)
klopt(r.returncode == 0 and gelezen("soort") == "info" and r.stdout == "", "lib.sh info: een info-venster")
r = lib('info "Klaar."', 3)
klopt(r.stdout.strip() == "Klaar.", "lib.sh info: geen scherm: de tekst in de terminal (stdout), zoals eerst")
r = lib('fout "$TEKST"', 0, tekst="\"spel\\\\nieuw.exe\" stopte meteen.")
klopt(gelezen("tekst") == "\"spel\\nieuw.exe\" stopte meteen.",
      "lib.sh: een dubbele \\ (zoals bugos-exe een \\ in een naam schrijft) wordt één \\, geen nieuwe regel")
r = subprocess.run(["bash", "-c", '. "$1"; printf "%s" "$BUGOS_VRAAG"', "_", str(LIB)],
                   env={k: w_ for k, w_ in SCHOON.items() if k != "BUGOS_VRAAG"}, capture_output=True, text=True,
                   timeout=60)
klopt(r.stdout == "/usr/libexec/bugos-vraag", f"lib.sh: zonder BUGOS_VRAAG het echte venster, /usr/libexec/bugos-vraag ({r.stdout})")
# Van begin tot eind: lib.sh met het echte programma (de kopie), zonder scherm: meteen terug, tekst in de terminal.
begin = time.monotonic()
r = lib('fout "Het lukte niet."; vraag "Wil je dit?"; echo "vraag=$?"', hulp=str(KOPIE))
klopt(r.stderr.strip() == "Het lukte niet." and r.stdout.strip() == "vraag=3" and time.monotonic() - begin < 60,
      f"lib.sh + bugos-vraag zonder scherm: fout zegt het in de terminal, vraag is geen Ja ({r.stdout.strip()})")

# ------------------------------------------------------------------------------------------- 8. statisch ---
# Geen BugOS-script roept kdialog nog aan (alleen een uitleg in een #-regel mag het woord noemen).
BIN = ROOT / "system_files" / "usr" / "bin"
LIBEXEC = ROOT / "system_files" / "usr" / "libexec"
nog = []
for pad in sorted(list(BIN.glob("bugos-*")) + list(LIBEXEC.glob("bugos-*")) + [LIB] + sorted(PY.glob("*.py"))):
    for nr, regel in enumerate(pad.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        code_deel = regel.split("#", 1)[0] if not regel.lstrip().startswith(("\"", "'")) else regel
        if re.search(r"(^|[\s;&|(`$\"'])kdialog([\s\"')]|$)", code_deel) and not regel.lstrip().startswith("#"):
            if pad.suffix == ".py" or pad.read_bytes()[:20].startswith(b"#!/usr/bin/python3"):
                if not re.search(r"[\"']kdialog[\"']", regel):
                    continue   # Python: alleen 'kdialog' als tekst (een opdracht voor subprocess) telt
            nog.append(f"{pad.relative_to(ROOT)}:{nr}")
klopt(not nog, "geen BugOS-script of -onderdeel roept nog KDE's kdialog aan" + (f": {nog[:5]}" if nog else ""))
lib_tekst = LIB.read_text(encoding="utf-8")
klopt('BUGOS_VRAAG="${BUGOS_VRAAG:-/usr/libexec/bugos-vraag}"' in lib_tekst and "winetricks" in lib_tekst,
      "lib.sh: het BugOS-venster is de standaard, en er staat waarom kdialog nog in het beeld zit (winetricks)")
bouw = (ROOT / "build_files" / "build.sh").read_text(encoding="utf-8")
klopt(re.search(r"^chmod 0755 .*/usr/libexec/bugos-(\*|vraag)", bouw, re.M) is not None,
      "build.sh: /usr/libexec/bugos-vraag wordt uitvoerbaar (chmod 0755 /usr/libexec/bugos-*)")
workflow = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
# Na de test van bugos-package (die het venster als nep gebruikt). Niet 'precies de stap erna': dan zou een stap van
# een ander onderdeel ertussen deze test laten falen, terwijl er niets mis is.
_pakket = workflow.find("run: bash tools/test_package.sh")
_vraag = workflow.find("run: QT_QPA_PLATFORM=offscreen python3 tools/test_vraag.py")
klopt(0 < _pakket < _vraag, "build.yml: deze test draait in CI (zonder scherm), na de test van bugos-package")
hulp_tekst = HULP.read_text(encoding="utf-8")
klopt("QMessageBox" not in hulp_tekst and "QInputDialog" not in hulp_tekst and "subprocess" not in hulp_tekst,
      "programma: geen QMessageBox/QInputDialog van Qt (blauw vraagteken, verkeerde knoppen) en geen andere programma's")

# -------------------------------------------------------------------------------------- 7. past het? ---
schermtest()

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{fouten} fout(en)")
sys.exit(1 if fouten else 0)
