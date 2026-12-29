#!/usr/bin/env python3
"""Test van pakket 'printers': printers toevoegen, instellen, pauzeren, verwijderen, de wachtrij, scannen,
standaardprogramma's ('Een ander soort bestand...') en meldingen per app, zonder KDE.

Er verandert niets aan je computer: de opdrachten worden opgevangen (bi.draai en bi.cups_draai vervangen), of
draaien met nep-programma's in een tijdelijke map. De uitvoer in de tests komt letterlijk van een echte BugOS
(CUPS 2.4.19, zie de spec 'printers' en de review).

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_native_printers.py
"""

from __future__ import annotations

import getpass
import http.server
import importlib.machinery
import importlib.util
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import ClassVar

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
sys.path.insert(0, str(PY))
TMP = Path(tempfile.mkdtemp(prefix="bugos-printers-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="nl_NL.UTF-8", HOME=str(TMP), BUGOS_SYS=str(TMP / "sys"),
                  XDG_CONFIG_HOME=str(TMP / ".config"))
os.environ.pop("LANGUAGE", None)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.dont_write_bytecode = True

import bugos_config as bi  # noqa: E402
import fake_kconfig  # noqa: E402

fouten = 0
IK = getpass.getuser()


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def vang_cups(functie, *args, antwoord=lambda cmd: (0, ""), beheerder: bool = True):
    """Roep functie aan zonder voorbeeldstand; vang elke opdracht (bi.draai en bi.cups_draai). Geeft
    (opdrachten, timeouts, uitkomst). beheerder: wat bi.ben_beheerder() zegt."""
    oud = (bi.VOORBEELD, bi.draai, bi.cups_draai, bi.ben_beheerder, shutil.which)
    opdrachten: list = []
    tijden: list = []

    def nep(*cmd, **kw):
        opdrachten.append(cmd)
        tijden.append(kw.get("timeout"))
        if cmd[0] == "kwriteconfig6":   # saved for real, in the home folder of this test (kde_saved looks there)
            fake_kconfig.save(cmd)
        return antwoord(cmd)
    bi.VOORBEELD = False
    bi.draai = bi.cups_draai = nep
    bi.ben_beheerder = lambda: beheerder
    shutil.which = lambda naam, *a, **k: "/usr/bin/" + naam
    try:
        uit = functie(*args)
    finally:
        bi.VOORBEELD, bi.draai, bi.cups_draai, bi.ben_beheerder, shutil.which = oud
    return opdrachten, tijden, uit


# ========================================================== 1. bouwstenen (stap 1) ===

# Test 8: cups_fout op echte foutmeldingen van CUPS.
FOUTEN = [
    (1, "lpadmin: Forbidden\n", "verboden"),
    (1, "cupsdisable: Operation failed: client-error-forbidden\n", "verboden"),
    (1, "cancel: cancel-job failed: Forbidden\n", "verboden"),
    (1, "lpadmin: Unable to connect to 192.0.2.10:631: Connection timed out\n", "onbereikbaar"),
    (1, "lpadmin: Unable to connect to 127.0.0.1:9: Host is down\n", "onbereikbaar"),
    (1, "ipptool: Unable to connect to printer.local on port 631 - Name or service not known\n", "onbereikbaar"),
    (1, "lpadmin: Unable to create PPD: Printer does not support required IPP attributes or document formats.\n",
     "geen_driverless"),
    (1, "lpadmin: The printer or class does not exist.\n", "bestaat_niet"),
    (1, "lpadmin: Printer name can only contain printable characters.\n", "anders"),
    (0, "lpadmin: Printer drivers are deprecated and will stop working in a future version of CUPS.\n", "ok"),
    (124, "", "onbereikbaar"),
]
klopt(all(bi.cups_fout(c, u) == s for c, u, s in FOUTEN),
      "test 8: cups_fout leest elke echte foutmelding goed: " + ", ".join(
          f"{u.strip()[:30]!r}={bi.cups_fout(c, u)}" for c, u, s in FOUTEN if bi.cups_fout(c, u) != s))

# Test 10: wie geen beheerder is, gaat via pkexec (met het echte pad van lpadmin); Annuleren = 'geweigerd'.
opd, tijd, uit = vang_cups(bi.als_beheerder, "lpadmin", "-p", "Q", "-E", beheerder=False,
                           antwoord=lambda c: (126, "Error executing command as another user: Request dismissed"))
klopt(opd == [("pkexec", "/usr/bin/lpadmin", "-p", "Q", "-E")] and uit[0] == "geweigerd" and tijd[0] >= 180,
      f"test 10: geen beheerder: één keer pkexec /usr/bin/lpadmin, Annuleren = niets gedaan ({opd}, {uit[0]}, {tijd})")
opd, _, uit = vang_cups(bi.als_beheerder, "lpadmin", "-x", "Q", beheerder=False,
                        antwoord=lambda c: (127, "Error executing command as another user: Not authorized\n"))
klopt(uit[0] == "geweigerd", "R11: pkexec 'Not authorized' (127) is 'geen toestemming', niet 'alleen een beheerder'")
_oud_which = shutil.which
bi.VOORBEELD, _oud_cd, _oud_bb = False, bi.cups_draai, bi.ben_beheerder
_gedraaid: list = []
bi.cups_draai = lambda *c, **k: (_gedraaid.append(c), (127, ""))[1]
bi.ben_beheerder = lambda: False
shutil.which = lambda n, *a, **k: None if n == "pkexec" else "/usr/bin/" + n
_zonder = bi.als_beheerder("lpadmin", "-x", "Q")
bi.VOORBEELD, bi.cups_draai, bi.ben_beheerder, shutil.which = True, _oud_cd, _oud_bb, _oud_which
klopt(_zonder[0] == "anders" and not _gedraaid, "R11: zonder pkexec: 'lukte niet', niet 'geen toestemming'")

# Test 11: beheerder, maar CUPS zegt Forbidden (net in wheel gezet): één keer pkexec, niet meer.
opd, _, uit = vang_cups(bi.als_beheerder, "lpadmin", "-p", "Q", "-E",
                        antwoord=lambda c: (1, "lpadmin: Forbidden\n"))
klopt([c[0] for c in opd] == ["lpadmin", "pkexec"] and uit[0] == "verboden",
      f"test 11: beheerder met 'Forbidden': daarna precies één keer pkexec ({[c[0] for c in opd]})")
opd, _, uit = vang_cups(bi.als_beheerder, "lpadmin", "-p", "Q", "-E",
                        antwoord=lambda c: (0, "lpadmin: Printer drivers are deprecated and will stop working in a "
                                               "future version of CUPS.\n"))
klopt(opd == [("lpadmin", "-p", "Q", "-E")] and uit[0] == "ok",
      "test 11: beheerder (wheel): lpadmin zonder pkexec en zonder wachtwoord; een waarschuwing is geen fout")
try:
    bi.als_beheerder("sh", "-c", "x")
    klopt(False, "als_beheerder weigert alles behalve lpadmin en lpinfo")
except ValueError:
    klopt(True, "als_beheerder weigert alles behalve lpadmin en lpinfo")

# Test 16: lees_lpstat: de reden onder de printer, gepauzeerd, de plek, en 'wacht op de printer' (review R6).
lp = ("printer HP_LaserJet is idle.  enabled since Mon 03 Nov 2026\n\tDescription: HP LaserJet van Bugie\n\tLocation: kamer\n"
      "printer Canon_PIXMA disabled since Sun 02 Nov 2026 -\n\tPaused\n\tDescription: Canon PIXMA\n"
      "printer Brother now printing Brother-12.  enabled since Mon\n")
prs = bi.lees_lpstat(lp, "system default destination: HP_LaserJet\n")
klopt([(p.omschrijving, p.staat, p.standaard) for p in prs]
      == [("HP LaserJet van Bugie", "klaar", True), ("Canon PIXMA", "gestopt", False), ("Brother", "bezig", False)],
      "test 16: de oude uitkomst van lees_lpstat (test_settings) blijft hetzelfde")
klopt(prs[1].gepauzeerd and prs[1].reden == "Paused" and prs[0].locatie == "kamer" and not prs[0].reden
      and not prs[0].gepauzeerd, "test 16: '\\tPaused' = gepauzeerd; '\\tLocation: kamer' = de plek; Description is geen reden")
lp2 = ("printer review_q now printing review_q-8.  enabled since Wed 11 Nov 2026 09:12:01 CET\n"
       "\tThe printer may not exist or is unavailable at this time.\n\tForm mounted:\n\tDescription: Review\n"
       "printer oud disabled since Wed 11 Nov 2026 -\n\tUnable to connect to printer; will retry in 30 seconds...\n"
       "printer printers_br disabled since Wed Nov 11 08:18:32 2026 -\n\tRejecting Jobs\n"
       "printer leeg is idle.  enabled since Wed\n\tForm mounted:\n\tBanner required\n")
prs2 = bi.lees_lpstat(lp2, "no system default destination\n")
klopt(prs2[0].staat == "bezig" and prs2[0].onbereikbaar and not prs2[0].gepauzeerd,
      "R6: een printer die uit staat ('may not exist or is unavailable'): wacht op de printer, niet eeuwig 'aan het printen'")
klopt(prs2[1].staat == "gestopt" and not prs2[1].gepauzeerd and prs2[1].reden.startswith("Unable to connect")
      and prs2[1].onbereikbaar, "test 16: gestopt na een fout ('Unable to connect to printer') is niet gepauzeerd")
klopt(prs2[2].gepauzeerd and prs2[3].reden == "" and not prs2[3].onbereikbaar,
      "test 16: 'Rejecting Jobs' telt als gepauzeerd; 'Form mounted:' en 'Banner required' zijn geen reden")
_vreemd = bi.lees_lpstat("printer X is idle.  enabled\n\tDescription: <b>Kantoor</b>\tmet tab\n", "")
klopt(_vreemd[0].omschrijving == "<b>Kantoor</b> met tab", "test 16: een tab in een omschrijving wordt een spatie")

# Test 17: verder, pauzeren, verwijderen.
opd, _, uit = vang_cups(bi.hervat_printer, "HP_LaserJet")
klopt(opd == [("lpadmin", "-p", "HP_LaserJet", "-E")] and uit == "ok",
      f"test 17: verder printen = lpadmin -p Q -E (zet aan en neemt weer aan) ({opd})")
opd, _, uit = vang_cups(bi.hervat_printer, "HP_LaserJet", beheerder=False, antwoord=lambda c: (0, ""))
klopt(opd == [("pkexec", "/usr/bin/lpadmin", "-p", "HP_LaserJet", "-E")],
      f"test 17: verder printen zonder beheerder: via pkexec, nooit cupsenable ({opd})")
opd, _, uit = vang_cups(bi.pauzeer_printer, "HP_LaserJet")
klopt(opd == [("cupsdisable", "HP_LaserJet")] and uit == "ok", f"test 17: pauzeren = cupsdisable, niet via pkexec ({opd})")
opd, _, uit = vang_cups(bi.verwijder_printer, "HP_LaserJet")
klopt(opd == [("lpadmin", "-x", "HP_LaserJet"), ("lpoptions", "-x", "HP_LaserJet")] and uit == "ok",
      f"test 17: verwijderen = lpadmin -x, en daarna je eigen keuzes weg (lpoptions -x) ({opd})")
opd, _, uit = vang_cups(bi.verwijder_printer, "HP_LaserJet", antwoord=lambda c: (1, "lpadmin: Forbidden\n"))
klopt([c[0] for c in opd] == ["lpadmin", "pkexec"] and uit == "verboden",
      "test 17: verwijderen mislukt: lpoptions -x niet, en de pagina hoort 'verboden'")
_alle: list = []
for f in (bi.hervat_printer, bi.pauzeer_printer, bi.verwijder_printer):
    for slecht in ("-x", ".verborgen", "a b", "x;reboot", "", "a" * 200):
        o, _, u = vang_cups(f, slecht)
        _alle += o + ([("uitkomst", u)] if u != "anders" else [])
klopt(not _alle, f"test 17: een vreemde naam ('-x', 'a b', 'x;reboot' ...) wordt nooit doorgegeven ({_alle[:2]})")

# Test 20: lees_lpq (echte uitvoer), ook met een afgeknipte eigenaar (review R10).
lpq = ("printers_br is not ready\nRank    Owner   Job     File(s)                         Total Size\n"
       "1st     bugie   1       Testpagina                      1024 bytes\n"
       "2nd     bugie   2       Brief aan de bank.pdf           1024 bytes\n"
       "3rd     review_ 5       Brief: aan de bank.pdf  1024 bytes\n"
       "active  bugie   7       Foto's\tvan oma                 20480 bytes\n")
q = bi.lees_lpq(lpq)
klopt(q.get(1) == ("Testpagina", False) and q.get(2) == ("Brief aan de bank.pdf", False)
      and q.get(5) == ("Brief: aan de bank.pdf", False) and q.get(7, ("", False))[1],
      f"test 20: lpq: titels per taaknummer, 'active' = wordt nu geprint ({q})")

# Test 21: taken: alleen je eigen documenten (uit lpstat -o), de titel uit lpq; annuleren met het nummer.
lang = "review_ptmp"


def antwoord_taken(c, ik=IK):
    if c[:2] == ("lpstat", "-o"):
        return 0, (f"HP-12 {ik} 1024 Wed Nov 11 08:18:33 2026\nHP-13 unknown 2048 Wed Nov 11 08:18:34 2026\n"
                   f"Canon_PIXMA-3 {ik} 1024 Wed Nov 11 08:18:35 2026\n")
    if c[:2] == ("lpq", "-P") and c[2] == "HP":
        return 0, (f"HP is ready and printing\nRank    Owner   Job     File(s)                         Total Size\n"
                   f"active  {ik[:7]:<7} 12      Brief aan de bank.pdf           1024 bytes\n"
                   f"2nd     unknown 13      unknown                         2048 bytes\n")
    return 0, ""


opd, _, tk = vang_cups(bi.taken, antwoord=antwoord_taken)
klopt([(x.printer, x.id, x.titel, x.actief) for x in tk] == [("HP", 12, "Brief aan de bank.pdf", True),
                                                             ("Canon_PIXMA", 3, "", False)],
      f"test 21: alleen eigen documenten, de titel per nummer uit lpq, '' als CUPS hem niet weet ({tk})")
import getpass as _gp  # noqa: E402

_oud_user = _gp.getuser
_gp.getuser = lambda: lang
opd, _, tk = vang_cups(bi.taken, antwoord=lambda c: antwoord_taken(c, lang))
_gp.getuser = _oud_user
klopt([(x.id, x.titel) for x in tk] == [(12, "Brief aan de bank.pdf"), (3, "")],
      "R10: een inlognaam van meer dan 7 tekens (lpq knipt hem af): je documenten staan er toch")
opd, _, ok = vang_cups(bi.annuleer_taak, "HP", 12)
klopt(opd == [("cancel", "HP-12")] and ok, f"test 21: annuleren = cancel HP-12 ({opd})")
opd, _, ok = vang_cups(bi.annuleer_taak, "-a", 1)
opd2, _, ok2 = vang_cups(bi.annuleer_taak, "HP;reboot", 1)
klopt(not opd and not opd2 and not ok and not ok2, "test 21: een vreemd taaknummer wordt nooit doorgegeven")

# Test 22: wachtrij leegmaken: eerst 'cancel -u jij' (U158); weigert CUPS dat (geen beheerder), dan één voor één.
opd, _, ok = vang_cups(bi.wachtrij_leegmaken)
klopt(opd == [("cancel", "-u", IK)] and ok, f"test 22: leegmaken als beheerder: precies 'cancel -u {IK}' (U158)")


def antwoord_leeg(c):
    if c[:2] == ("cancel", "-u"):
        return 1, ""
    return antwoord_taken(c)


opd, _, ok = vang_cups(bi.wachtrij_leegmaken, antwoord=antwoord_leeg)
klopt(opd[0] == ("cancel", "-u", IK) and ("cancel", "HP-12") in opd and ("cancel", "Canon_PIXMA-3") in opd
      and ("cancel", "HP-13") not in opd and ok,
      f"test 22: 'cancel -u' geweigerd (geen beheerder): elk eigen document met zijn nummer, die van anderen niet ({opd})")

# Test 26: cups_draai echt, met nep-programma's: geen invoer (dus nooit wachten op een wachtwoord), stderr erbij.
nep = TMP / "bin"
nep.mkdir()
(nep / "lpadmin").write_text('#!/usr/bin/bash\nif [ -t 0 ]; then echo TTY; fi\nif read -t 1 x; then echo GOT_INPUT; fi\n'
                             'echo "lpadmin: Forbidden" >&2\nexit 1\n', encoding="utf-8")
(nep / "traag").write_text("#!/usr/bin/bash\nexec sleep 5\n", encoding="utf-8")
(nep / "zegt").write_text('#!/usr/bin/bash\necho uit\necho fout >&2\n', encoding="utf-8")
for f in nep.iterdir():
    f.chmod(0o755)
os.environ["PATH"] = f"{nep}:{os.environ.get('PATH', '')}"
bi.VOORBEELD = False
code, tekst = bi.cups_draai("lpadmin", "-p", "Q")
controle = subprocess.run([str(nep / "lpadmin")], input="x\n", capture_output=True, text=True, timeout=10).stdout
klopt(code == 1 and "Forbidden" in tekst and "GOT_INPUT" not in tekst and "TTY" not in tekst and "GOT_INPUT" in controle,
      f"test 26: cups_draai geeft stderr mee en een lege invoer; met invoer zou het nep-lpadmin die lezen ({code}, {tekst!r})")
code, _ = bi.cups_draai("traag", timeout=1)
klopt(code == 124, f"test 26: te lang = 124 ({code})")
klopt(bi.cups_draai("zegt", fout=False) == (0, "uit\n") and bi.cups_draai("bestaat-niet-xyz") == (127, ""),
      "test 26: fout=False leest alleen stdout (review R5); een programma dat er niet is = 127")
bi.VOORBEELD = True

# Voorbeeldstand: verder, pauzeren, verwijderen veranderen de voorbeeldprinters (voor de foto's), zonder iets te draaien.
bi._VB["printers"] = None
klopt(bi.pauzeer_printer("HP_LaserJet") == "ok" and bi.printers()[0].gepauzeerd
      and bi.hervat_printer("HP_LaserJet") == "ok" and bi.printers()[0].staat == "klaar",
      "voorbeeld: pauzeren en verder printen")
bi._VB["printers"] = None


# ================================================= 2. instellingen van een printer (stap 2) ===

# Test 18: de keuzes van drie echte soorten wachtrijen (hpcups, brlaser, IPP Everywhere). Uit het onderzoekslog.
HPCUPS = ("PageSize/Media Size: Card3x5 L L.FB Hagaki A6 A5 A5.FB A5.Duplex Photo4x6 Letter Letter.FB Letter.Duplex "
          "*A4 A4.FB A4.Duplex 8.5x13 Legal EnvA2 EnvDL Env10 Custom.WIDTHxHEIGHT\n"
          "Duplex/Double-Sided Printing: DuplexNoTumble DuplexTumble *None\n"
          "ColorModel/Output Mode: *RGB CMYGray KGray\n"
          "OutputMode/Print Quality: *Normal Draft Best Photo\n"
          "MediaType/Media Type: *Plain Glossy TransparencyFilm\n"
          "OptionDuplex/Duplexer Installed: *False True\n")
BRLASER = ("PageSize/Media Size: *A4 A5 A6 B5 B6 EnvC5 EnvMonarch EnvDL Executive Legal Letter\n"
           "Duplex/2-Sided Printing: *None DuplexNoTumble DuplexTumble\n")
EVERYWHERE = ("ColorModel/Output Mode: Gray *RGB\nDuplex/Duplex: *None DuplexNoTumble DuplexTumble\n"
              "cupsPrintQuality/cupsPrintQuality: Draft *Normal\n"
              "PageSize/Media Size: (null).Borderless 100x150mm.Borderless 100x150mm *A4 A4.Borderless Letter\n")
o = bi.printer_keuzes(bi.lees_lpoptions_l(HPCUPS))
klopt(o is not None and [k for k, _ in o.papieren] == ["A4", "A5", "A6", "Letter", "Legal", "Photo4x6", "EnvDL", "Env10"]
      and o.papier == "A4" and o.zijden is None and o.kleur == "kleur" and o.kleur_waarde == {"kleur": "RGB", "zw": "KGray"},
      f"test 18: hpcups: papier in vaste volgorde zonder .FB/.Duplex, geen twee kanten zonder duplex-eenheid, "
      f"kleur RGB / zwart-wit KGray ({o})")
o = bi.printer_keuzes(bi.lees_lpoptions_l(BRLASER))
klopt(o is not None and o.papier == "A4" and [k for k, _ in o.papieren] == ["A4", "A5", "A6", "Letter", "Legal", "EnvDL"]
      and o.zijden == "een" and o.zijden_waarde == {"een": "None", "twee": "DuplexNoTumble"} and o.kleur is None,
      f"test 18: brlaser: A4, twee kanten mogelijk, geen kleurkeuze; 'B5' (de Japanse maat) niet (review R19) ({o})")
o = bi.printer_keuzes(bi.lees_lpoptions_l(EVERYWHERE))
klopt(o is not None and [k for k, _ in o.papieren] == ["A4", "Letter", "100x150mm"] and o.kleur == "kleur"
      and o.kleur_waarde == {"kleur": "RGB", "zw": "Gray"} and o.zijden == "een",
      f"test 18: IPP Everywhere: '(null).Borderless' telt niet, foto 10 x 15 = 100x150mm, Gray/RGB ({o})")
o = bi.printer_keuzes(bi.lees_lpoptions_l("Duplex/2-Sided: None *DuplexTumble DuplexNoTumble\n"
                                          "PageSize/Media: *Folio A4\n"))
klopt(o.zijden == "twee" and o.zijden_waarde["twee"] == "DuplexTumble" and o.papieren[-1] == ("Folio", "Folio"),
      "test 18: korte kant (DuplexTumble) blijft zo; een papier dat BugOS niet kent maar wel gekozen is, staat erbij")
# B506: a paper that BugOS has no name for: the printer's driver knows what it is called and how big it is. CUPS gives
# the driver to every account over its socket. Here a small stand-in for CUPS, with the lines of three real drivers.
LABELS = """*PPD-Adobe: "4.3"
*ShortNickName: "DYMO\xae LabelWriter 300"
*PageSize w79h252/30252 Address: "<</PageSize[79 252]/ImagingBBox null/cupsInteger0 0>>setpagedevice"
*PageSize w79h252.1/30320 Address: "<</PageSize[79 252]/ImagingBBox null/cupsInteger0 0>>setpagedevice"
*DefaultImageableArea: w79h252
*ImageableArea w79h252/30252 Address: "4.32 4.32 76.08 235.44"
*ImageableArea w79h252.1/30320 Address: "4.32 4.32 76.08 235.44"
*DefaultPaperDimension: w79h252
*PaperDimension w79h252/30252 Address: "78.96 252.00"
*PaperDimension w79h252.1/30320 Address: "78.96 252.00"
*PaperDimension w72h154/11352 Return Address Int: "72 153.6"
*PaperDimension w162h90/30334 2-1/4 in x 1-1/4 in: "162 90"
*PaperDimension 30334_2-1_4_in_x_1-1_4_in/30334 2-1/4 in x 1-1/4 in: "162 90"
*ImageableArea B4.Fullbleed/B4 <28>JIS<29>: "-5 -5 734 1037"
*PaperDimension B4.Fullbleed/B4 <28>JIS<29>: "729 1032"
*PaperDimension Torn: "288 432"
"""


DRIVERS = {"/printers/Label.ppd": LABELS, "/printers/Laser.ppd": '*PPD-Adobe: "4.3"\n*ColorDevice: False\n',
           "/printers/Office.ppd": '*PPD-Adobe: "4.3"\n*ColorDevice: True\n'}


class FakeCups(http.server.BaseHTTPRequestHandler):
    asked: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        self.asked.append(self.path)
        driver = DRIVERS.get(self.path, "").encode("latin-1")
        self.send_response(200 if driver else 404)
        self.send_header("Content-Length", str(len(driver)))
        self.end_headers()
        if driver:
            self.wfile.write(driver)

    def log_message(self, *_words) -> None:
        pass


def papers(printer: str, choices: str) -> tuple:
    """What printer_opties makes of these papers, and what it asked CUPS for."""
    FakeCups.asked.clear()
    o = vang_cups(bi.printer_opties, printer, antwoord=lambda c: (
        0, f"PageSize/Media Size: {choices}\nColorModel/Output Mode: *RGB Gray\n"))[2]
    return o.papieren, {k: tuple(round(x, 1) for x in v) for k, v in o.sheets.items()}, list(FakeCups.asked)


def colour(printer: str, model: str) -> tuple:
    """Can it print in colour, and is there a choice for that in its driver?"""
    o = vang_cups(bi.printer_opties, printer, antwoord=lambda c: (
        0, "PageSize/Media Size: *A4 Letter\n" + (f"ColorModel/Output Mode: {model}\n" if model else "")))[2]
    return o.color, o.kleur


bi.CUPS_SOCKET = str(TMP / "cups.sock")
_cups = socketserver.UnixStreamServer(bi.CUPS_SOCKET, FakeCups)
threading.Thread(target=_cups.serve_forever, daemon=True).start()
_found = papers("Label", "*w79h252")
klopt(_found == ([("w79h252", "30252 Address")], {"w79h252": (27.9, 88.9, 1.5, 5.8, 1.0, 1.5)},
                 ["/printers/Label.ppd"]),
      f"B506: a label: the maker's name for it, its size, and the edges where the printer cannot print ({_found})")
_found = papers("Label", "A4 *B4.Fullbleed")
klopt(_found[:2] == ([("A4", "A4"), ("B4.Fullbleed", "B4 (JIS)")],
                     {"B4.Fullbleed": (257.2, 364.1, 0.0, 0.0, 0.0, 0.0)}), f"B506: paper without a border ({_found})")
_found = papers("Label", "*Torn"), papers("Label", "*Nope"), papers("Gone", "*w79h252")
klopt([x[:2] for x in _found] == [([("Torn", "Torn")], {"Torn": (101.6, 152.4, 0.0, 0.0, 0.0, 0.0)}),
                                  ([("Nope", "Nope")], {}), ([("w79h252", "w79h252")], {})],
      f"B506: a driver that says less, or a printer without one: the name as it is ({_found})")
klopt(papers("Label", "*A4 Letter 100x150mm")[1:] == ({}, []), "B506: only ordinary papers: nothing more to ask")
# B605: a printer with none of the ordinary papers. Only the one that it is set to was there, so you could not choose
# another label. The names and the double one are from the driver of a DYMO LabelWriter 400.
_found = papers("Label", "w72h154 *w79h252 w79h252.1 w162h90 30334_2-1_4_in_x_1-1_4_in w99h99 (null).Borderless "
                "Custom.WIDTHxHEIGHT")
klopt(_found[0] == [("w72h154", "11352 Return Address Int"), ("w79h252", "30252 Address"),
                    ("w79h252.1", "30320 Address"), ("w162h90", "30334 2-1/4 in x 1-1/4 in"), ("w99h99", "w99h99")]
      and {k: v[:2] for k, v in _found[1].items()} == {"w72h154": (25.4, 54.2), "w79h252": (27.9, 88.9),
                                                       "w79h252.1": (27.9, 88.9), "w162h90": (57.2, 31.8)},
      f"B605: a label printer: every label, in the order and with the names of its maker, each one once ({_found})")
_found = papers("Label", "w162h90 *30334_2-1_4_in_x_1-1_4_in")[0]
klopt(_found == [("30334_2-1_4_in_x_1-1_4_in", "30334 2-1/4 in x 1-1/4 in")],
      f"B605: of a double name the one that the printer is set to stays ({_found})")
_found = papers("Label", "w72h154 A4 *w79h252 w79h252.1")[0]
klopt(_found == [("A4", "A4"), ("w79h252", "30252 Address")],
      f"B605: with an ordinary paper the list stays short: the ordinary ones, and what it is set to ({_found})")
# B536: does it print in colour at all? CUPS takes that from the driver (ColorDevice). A real choice says more: a driver
# for a colour LaserJet has "ColorDevice: False". And drivers for colour inkjets have ColorModel with only Gray in it.
_colour = [colour(*x) for x in (("Laser", ""), ("Laser", "*Gray"), ("Laser", "*RGB Gray"),
                                ("Office", ""), ("Office", "*Gray"), ("Gone", ""))]
klopt(_colour == [(False, None), (False, None), (True, "kleur"), (True, None), (True, None), (True, None)],
      f"B536: a printer that only prints black and white is known by its driver ({_colour})")
_cups.shutdown()
_cups.server_close()
klopt(papers("Label", "*w79h252")[:2] == ([("w79h252", "w79h252")], {}), "B506: CUPS is gone: no error")

klopt(bi.lees_lpoptions_l("lpoptions: Unable to get PPD file for nope: No such file or directory\n") == {}
      and bi.printer_keuzes({}) is None, "test 18: 'Unable to get PPD file' (met code 0!) = niets te kiezen")

# Test 19: bewaren: alleen wat veranderd is; een beheerder voor iedereen, anderen alleen voor zichzelf.
(TMP / ".cups").mkdir(exist_ok=True)
(TMP / ".cups" / "lpoptions").write_text("Default Q\nDest Q Duplex=None PageSize=Letter\nDest R ColorModel=Gray\n")


def lees_hp(c):
    return (0, HPCUPS) if c[:2] == ("lpoptions", "-p") and "-l" in c else (0, "")


vang_cups(bi.printer_opties, "Q", antwoord=lambda c: (0, BRLASER) if "-l" in c else (0, ""))
opd, _, uit = vang_cups(bi.zet_printer_opties, "Q", {"PageSize": "A4", "Duplex": "DuplexNoTumble"})
klopt(opd == [("lpadmin", "-p", "Q", "-o", "Duplex=DuplexNoTumble"), ("lpoptions", "-p", "Q", "-r", "Duplex")]
      and uit == "ok",
      f"test 19: beheerder: alleen Duplex (A4 stond al), en je eigen oude keuze 'Duplex=None' weg ({opd})")
opd, _, uit = vang_cups(bi.zet_printer_opties, "Q", {"Duplex": "Nonsense"})
klopt(not opd and uit == "anders", "test 19: een waarde die de printer niet kent: niets doorgegeven (lpadmin slikt hem stil)")
opd, _, uit = vang_cups(bi.zet_printer_opties, "Q", {"Duplex": "DuplexNoTumble", "PageSize": "A5"}, "Printer in de gang",
                        beheerder=False)
klopt(opd == [("lpoptions", "-p", "Q", "-o", "Duplex=DuplexNoTumble", "-o", "PageSize=A5")] and uit == "ok",
      f"test 19: geen beheerder: lpoptions -o (alleen voor jou), geen lpadmin, geen pkexec, geen naam ({opd})")
opd, _, uit = vang_cups(bi.zet_printer_opties, "Q", {}, "Printer\tin de gang")
klopt(opd == [("lpadmin", "-p", "Q", "-D", "Printer in de gang")], f"test 19: een nieuwe naam (-D), zonder tab ({opd})")
opd, _, uit = vang_cups(bi.zet_printer_opties, "Onbekend", {"Duplex": "None"})
klopt(not opd and uit == "anders", "test 19: een printer die nog niet gelezen is: niets")
vang_cups(bi.printer_opties, "Q", antwoord=lees_hp)
opd, _, uit = vang_cups(bi.zet_printer_opties, "Q", {"ColorModel": "KGray"}, None, antwoord=lambda c: (1, "lpadmin: Forbidden"))
klopt([c[0] for c in opd] == ["lpadmin", "pkexec"] and uit == "verboden" and not any(c[0] == "lpoptions" for c in opd),
      "test 19: lukt het niet, dan blijven je eigen keuzes staan")


# ===================================================== 3. printer toevoegen (stap 3 en 4) ===

def ippfind_uit(*regels) -> str:
    """Zoals printf '%s\\0' x 9 het schrijft: elk veld eindigt op een NUL (review R5)."""
    return "".join("".join(v + "\0" for v in r) for r in regels)


UUID = "1c852a4d-b800-1f08-abcd-a1b2c3d4e5f6"
HP_IPP = ("HP OfficeJet Pro 8010 [A1B2C3]", "=ipp", "bugos.local", "631", "ipp/print", "HP OfficeJet Pro 8010 series",
          "Kamer boven", UUID, "application/pdf,image/pwg-raster,image/urf")
OUD = ("Oude printer", "=ipp", "bugos.local", "631", "ipp", "Samsung ML-1640", "", "",
       "application/vnd.hp-PCL,application/octet-stream")
HP_IPPS = ("HP OfficeJet Pro 8010 [A1B2C3]", "=ipps", "bugos.local", "443", "ipp/print", "HP OfficeJet Pro 8010 series",
           "Kamer boven", UUID, "application/pdf,image/pwg-raster,image/urf")
HP_URI_IPP = "ipp://HP%20OfficeJet%20Pro%208010%20%5BA1B2C3%5D._ipp._tcp.local/"   # letterlijk uit lpstat -l -e
HP_URI_IPPS = "ipps://HP%20OfficeJet%20Pro%208010%20%5BA1B2C3%5D._ipps._tcp.local/"

# Test 1 en 3: de drie echte regels uit het onderzoek (nep-adverteringen in de VM).
gv = bi.lees_ippfind(ippfind_uit(HP_IPP, OUD, HP_IPPS), "andere-pc")
hp_g = gv[0] if gv else None
klopt(len(gv) == 2 and hp_g.uri == HP_URI_IPPS and hp_g.reserve_uri == HP_URI_IPP and hp_g.locatie == "Kamer boven"
      and hp_g.driverless and hp_g.naam == "HP OfficeJet Pro 8010 series" and hp_g.soort == "netwerk"
      and hp_g.proef_uri == "ipps://bugos.local:443/ipp/print" and hp_g.reserve_proef == "ipp://bugos.local:631/ipp/print",
      f"test 1+3: ipp en ipps van dezelfde printer worden één (ipps eerst, ipp als reserve); '=ipp' gelezen ({gv})")
klopt(len(gv) == 2 and not gv[1].driverless and gv[1].naam == "Samsung ML-1640",
      "test 1: een printer die alleen PCL kan, heeft software van de maker nodig")
gv = bi.lees_ippfind(ippfind_uit(HP_IPP, OUD, HP_IPPS,
                                 ("Canon TS5300 series", "=ipp", "localhost", "60000", "ipp/print", "Canon TS5300 series",
                                  "", "", "image/urf"),
                                 ("Epson", "=ipp", "localhost.", "60001", "ipp/print", "", "", "", "image/pwg-raster")),
                     "bugos")
klopt([(g.naam, g.soort) for g in gv] == [("HP OfficeJet Pro 8010 series", "netwerk"),
                                          ("Canon TS5300 series", "kabel"), ("Epson", "kabel")]
      and gv[0].reserve_uri == "",
      f"test 2: wat deze computer zelf deelt (poort 631) niet; ipp-usb op localhost:60000 = met een kabel (R8) ({gv})")
# R5: een TXT-waarde met een regeleinde en tabs maakt geen nep-printer meer.
kwaad = ("Review Evil [ABCD]", "=ipp", "bugos.local", "9", "", "Evil",
         "a\nFake Printer\t=ipp\tevil.example\t631\tipp/print\tFake\t\t\timage/urf", "x", "a")
gv = bi.lees_ippfind(ippfind_uit(kwaad), "andere-pc")
klopt(len(gv) == 1 and gv[0].naam == "Evil" and "\t" not in gv[0].locatie and "\n" not in gv[0].locatie,
      f"R5: tabs en regeleindes uit het netwerk maken geen extra printer en staan niet in de plek ({gv})")
klopt(bi.lees_ippfind("lpadmin: rommel op stderr\n" + ippfind_uit(("x",) * 3), "a") == [],
      "R5: half werk of rommel geeft geen printer")
# Test 4: al toegevoegd? (lpstat -v), alleen blijvende wachtrijen tellen (lpstat -l -e, R1).
app_ = bi.lees_lpstat_v(f"device for HP_OfficeJet_Pro_8010_A1B2C3: {HP_URI_IPPS}\ndevice for USB: usb://HP/LaserJet%201020?serial=FN0000\n")
hp_g = bi.lees_ippfind(ippfind_uit(HP_IPP, HP_IPPS), "andere-pc")[0]
usb_g = bi.Gevonden("HP LaserJet 1020", "", "usb://HP/LaserJet%201020?serial=XX", "", "usb", False, False, "")
klopt(bi.al_toegevoegd(hp_g, app_) and bi.al_toegevoegd(usb_g, app_)
      and not bi.al_toegevoegd(bi.lees_ippfind(ippfind_uit(OUD), "andere-pc")[0], app_),
      "test 4: een printer die er al is, ziet BugOS (ook via de DNS-SD-naam, en usb zonder serienummer)")
klopt(bi.lees_lpstat_e("HP_OfficeJet_Pro_8010_A1B2C3 network none " + HP_URI_IPP + "cups\n"
                       "printers_test permanent ipp://localhost/printers/printers_test ipp://localhost:631/x\n"
                       "Tijdelijk temporary ipp://localhost/printers/Tijdelijk ipp://x/\n") == {"printers_test"},
      "R1: alleen 'permanent' is een bezette naam; wat CUPS zelf tijdelijk maakt niet")
# Test 5: oude printers met een kabel (de vorm uit de documentatie van CUPS; de VM heeft er geen).
usb = bi.lees_lpinfo_usb("Device: uri = usb://HP/LaserJet%201020?serial=FN0000\n        class = direct\n"
                         "        info = HP LaserJet 1020\n        make-and-model = HP LaserJet 1020\n"
                         "        device-id = MFG:Hewlett-Packard;CMD:ZJS;MDL:HP LaserJet 1020;\n        location = \n"
                         "Device: uri = hp\n        class = direct\n        info = HP\n")
klopt(len(usb) == 1 and usb[0].uri == "usb://HP/LaserJet%201020?serial=FN0000" and usb[0].soort == "usb"
      and not usb[0].driverless and usb[0].model_hint == "HP LaserJet 1020",
      f"test 5: lpinfo -l: één printer met een kabel, met merk en model; 'hp' zonder usb:// niet ({usb})")
# Test 6: de wachtrij-naam is die van CUPS zelf (R1).
klopt(bi.wachtrij_naam("HP OfficeJet Pro 8010 [A1B2C3]", set()) == "HP_OfficeJet_Pro_8010_A1B2C3"
      and bi.wachtrij_naam("Canon TS5300 series", set()) == "Canon_TS5300_series"
      and bi.wachtrij_naam("Printer_192.168.1.20", set()) == "Printer_192_168_1_20",
      "test 6 / R1: de naam is precies de tijdelijke naam van CUPS (dan staat hij maar één keer in een printvenster)")
_n = [bi.wachtrij_naam("HP OfficeJet Pro 8010 [A1B2C3]", {"hp_officejet_pro_8010_a1b2c3"}),
      bi.wachtrij_naam("-x; rm -rf /", set()), bi.wachtrij_naam("é" * 300, set()), bi.wachtrij_naam("a" * 300, set())]
klopt(_n[0] == "HP_OfficeJet_Pro_8010_A1B2C3_2" and all(bi.NAAM_RE.match(x) and not x.startswith("-") for x in _n)
      and len(_n[3]) <= 127, f"test 6: bezet = _2; rare tekens en lange namen geven een veilige naam ({_n})")
# Test 7: een getypt adres.
goed_ = {"192.168.1.20": ["ipp://192.168.1.20/ipp/print", "ipps://192.168.1.20/ipp/print"],
         "printer.local": ["ipp://printer.local/ipp/print", "ipps://printer.local/ipp/print"],
         "ipps://10.0.0.5:631/ipp/print": ["ipps://10.0.0.5:631/ipp/print"],
         "[fe80::1]": ["ipp://[fe80::1]/ipp/print", "ipps://[fe80::1]/ipp/print"], " 10.0.0.9 ": None}
klopt(all(bi.adres_kandidaten(k) == (v or bi.adres_kandidaten(k.strip())) for k, v in goed_.items())
      and len(bi.adres_kandidaten(" 10.0.0.9 ")) == 2,
      "test 7: 192.168.1.20, printer.local, [fe80::1] en een ipps://-link zijn adressen")
klopt(not any(bi.adres_kandidaten(x) for x in ("", "a b", "http://x", "x;reboot", "999.1.1.1", "-p", "1.2.3",
                                               "printer.local/../x", "ipp://x/$(reboot)")),
      "test 7: '', 'a b', 'http://x', 'x;reboot', '999.1.1.1', '-p' zijn geen adres")
klopt(bi.adres_vervolg("192.168.1.20") == ("Printer_192_168_1_20", "ipp://192.168.1.20/ipp/print",
                                           "socket://192.168.1.20:9100")
      and bi.adres_vervolg("[fe80::1]")[2] == "socket://[fe80::1]:9100"
      and bi.adres_vervolg("ipp://10.0.0.5:631/ipp/print")[2] == "socket://10.0.0.5:9100",
      "test 7: na een getypt adres: de naam, en de adressen voor software van de maker (ipp, poort 9100)")


def cups_antwoord(lpadmin=(0, ""), lpstat_d="system default destination: Oud", ipptool=(0, ""), pkexec=None,
                  blijvend=""):
    """Een nep-CUPS: lpadmin (een functie van de opdracht of een vast antwoord), lpstat -d, ipptool, pkexec."""
    def antwoord(c):
        if c[0] == "lpadmin":
            return lpadmin(c) if callable(lpadmin) else lpadmin
        if c[0] == "pkexec":
            return pkexec(c) if callable(pkexec) else pkexec or (lpadmin(c) if callable(lpadmin) else lpadmin)
        if c[0] == "ipptool":
            return ipptool(c) if callable(ipptool) else ipptool
        if c[:3] == ("lpstat", "-l", "-e"):
            return 0, blijvend
        if c[:2] == ("lpstat", "-d"):
            return 0, lpstat_d
        return 0, ""
    return antwoord


HP_ADD = ("lpadmin", "-p", "HP_OfficeJet_Pro_8010_A1B2C3", "-E", "-v", HP_URI_IPPS, "-m", "everywhere", "-D",
          "HP OfficeJet Pro 8010 series", "-L", "Kamer boven")
# Test 9: als beheerder (wheel): lpadmin -m everywhere, zonder wachtwoord.
opd, tijd, uit = vang_cups(bi.printer_toevoegen, hp_g, antwoord=cups_antwoord())
klopt(HP_ADD in opd and tijd[opd.index(HP_ADD)] == 45 and uit == ("ok", "HP_OfficeJet_Pro_8010_A1B2C3")
      and not any(c[0] in ("pkexec", "ipptool") for c in opd),
      f"test 9: beheerder: lpadmin -p <naam van CUPS> -E -v ipps://... -m everywhere -D -L, 45 s ({opd})")
# Test 10: geen beheerder: eerst zonder wachtwoord kijken welk adres antwoordt, dan precies één pkexec (R3).
opd, _, uit = vang_cups(bi.printer_toevoegen, hp_g, beheerder=False, antwoord=cups_antwoord())
_pk = [c for c in opd if c[0] == "pkexec"]
klopt(_pk == [("pkexec", "/usr/bin/lpadmin") + HP_ADD[1:]] and opd.index(_pk[0]) > [c[0] for c in opd].index("ipptool")
      and ("lpoptions", "-d", "HP_OfficeJet_Pro_8010_A1B2C3") not in opd and uit[0] == "ok",
      f"test 10 / R3: geen beheerder: eerst ipptool (zonder wachtwoord), dan één keer pkexec lpadmin ({opd})")
opd, _, uit = vang_cups(bi.printer_toevoegen, hp_g, beheerder=False, antwoord=cups_antwoord(
    ipptool=lambda c: (0, "") if c[3].startswith("ipp://") else (1, "ipptool: Unable to connect to bugos.local on port 443")))
_pk = [c for c in opd if c[0] == "pkexec"]
klopt(len(_pk) == 1 and _pk[0][6] == HP_URI_IPP and [c[3] for c in opd if c[0] == "ipptool"]
      == ["ipps://bugos.local:443/ipp/print", "ipp://bugos.local:631/ipp/print"] and uit[0] == "ok",
      f"test 10 / R3: ipps antwoordt niet, ipp wel: één pkexec met ipp:// ({_pk})")
opd, _, uit = vang_cups(bi.printer_toevoegen, hp_g, beheerder=False, antwoord=cups_antwoord(
    ipptool=(1, "ipptool: Unable to connect to bugos.local on port 443 - Host is down\n")))
klopt(not any(c[0] == "pkexec" for c in opd) and uit == ("onbereikbaar", ""),
      "R3: antwoordt geen enkel adres: geen wachtwoordvenster, maar 'kan de printer niet bereiken'")
opd, _, uit = vang_cups(bi.printer_toevoegen, hp_g, beheerder=False,
                        antwoord=cups_antwoord(pkexec=(126, "Error executing command as another user: Request dismissed")))
klopt(uit == ("geweigerd", "") and len([c for c in opd if c[0] == "pkexec"]) == 1,
      "test 10: Annuleren in het wachtwoordvenster: 'niets gedaan', geen tweede venster")
# Test 12: als beheerder: ipps lukt niet, dan ipp (geen wachtwoord, dus mag het nog eens).
opd, _, uit = vang_cups(bi.printer_toevoegen, hp_g, antwoord=cups_antwoord(
    lpadmin=lambda c: (1, "lpadmin: Unable to connect to bugos.local:443: Connection refused\n") if HP_URI_IPPS in c
    else (0, "")))
_lp = [c for c in opd if c[0] == "lpadmin"]
klopt(len(_lp) == 2 and _lp[1][5] == HP_URI_IPP and uit[0] == "ok", f"test 12: ipps lukt niet: dan ipp ({_lp})")
# Test 13: geen IPP Everywhere: 'geen_driverless', niet nog eens en niet via pkexec.
opd, _, uit = vang_cups(bi.printer_toevoegen, hp_g, antwoord=cups_antwoord(lpadmin=(
    1, "lpadmin: Unable to create PPD: Printer does not support required IPP attributes or document formats.\n")))
klopt(uit == ("geen_driverless", "") and [c[0] for c in opd].count("lpadmin") == 1 and "pkexec" not in [c[0] for c in opd],
      "test 13: 'Unable to create PPD': software van de maker kiezen, geen tweede poging, geen pkexec")
# Test 14 / R20: de eerste printer wordt de standaard: voor iedereen (beheerder), anders alleen voor jou.
opd, _, uit = vang_cups(bi.printer_toevoegen, hp_g, antwoord=cups_antwoord(lpstat_d="no system default destination\n"))
klopt(("lpadmin", "-d", "HP_OfficeJet_Pro_8010_A1B2C3") in opd and not any(c[:2] == ("lpoptions", "-d") for c in opd),
      "test 14 / R20: eerste printer van een beheerder: standaard voor iedereen (lpadmin -d)")
opd, _, uit = vang_cups(bi.printer_toevoegen, hp_g, beheerder=False,
                        antwoord=cups_antwoord(lpstat_d="no system default destination\n"))
klopt(("lpoptions", "-d", "HP_OfficeJet_Pro_8010_A1B2C3") in opd and len([c for c in opd if c[0] == "pkexec"]) == 1,
      "test 14: zonder beheerder: standaard alleen voor jou (lpoptions -d), geen tweede wachtwoordvenster")
opd, _, uit = vang_cups(bi.printer_toevoegen, hp_g, antwoord=cups_antwoord())
klopt(not any(c[1:2] == ("-d",) and c[0] in ("lpadmin", "lpoptions") for c in opd),
      "test 14: is er al een standaard, dan blijft die")
# R12: de tijd was om, maar lpadmin maakte de wachtrij toch: dat is gelukt.
_na_lpadmin: list = []


def antwoord_traag(c):
    if c[0] == "lpadmin":
        _na_lpadmin.append(c)
        return 124, ""
    if c[:3] == ("lpstat", "-l", "-e") and _na_lpadmin:
        return 0, "HP_OfficeJet_Pro_8010_A1B2C3 permanent ipp://localhost/printers/x ipps://x/\n"
    return cups_antwoord()(c)


opd, _, uit = vang_cups(bi.printer_toevoegen, hp_g, antwoord=antwoord_traag)
klopt(uit == ("ok", "HP_OfficeJet_Pro_8010_A1B2C3") and [c[0] for c in opd].count("lpadmin") == 1,
      f"R12: tijd om, maar de wachtrij is er: gelukt (geen tweede poging met een andere naam) ({uit})")
# R1: de tijdelijke wachtrij van CUPS met dezelfde naam is niet 'bezet'.
opd, _, uit = vang_cups(bi.printer_toevoegen, hp_g, antwoord=cups_antwoord(
    blijvend="HP_OfficeJet_Pro_8010_A1B2C3 network none ipp://x/ ipp://y/\n"))
klopt(uit == ("ok", "HP_OfficeJet_Pro_8010_A1B2C3"), "R1: de tijdelijke printer van CUPS maakt de naam niet bezet (geen _2)")
# Een getypt adres.
opd, _, uit = vang_cups(bi.printer_toevoegen_adres, "192.168.1.20", antwoord=cups_antwoord(
    lpadmin=(1, "lpadmin: Unable to connect to 192.168.1.20:631: Host is down\n")))
klopt(uit == ("onbereikbaar", "") and [c[0] for c in opd].count("lpadmin") == 1
      and ("-D", "192.168.1.20") == next(c for c in opd if c[0] == "lpadmin")[8:10],
      "adres: onbereikbaar: niet nog een halve minuut met ipps:// op hetzelfde adres")
opd, _, uit = vang_cups(bi.printer_toevoegen_adres, "192.168.1.20", antwoord=cups_antwoord(
    lpadmin=(1, "lpadmin: Bad device-uri\n")))
klopt(uit == ("geen_antwoord", "") and [c[5] for c in opd if c[0] == "lpadmin"]
      == ["ipp://192.168.1.20/ipp/print", "ipps://192.168.1.20/ipp/print"],
      "adres: ipp en ipps lukken niet (geen IPP): 'geen_antwoord' (dan merk en model, poort 9100)")
opd, _, uit = vang_cups(bi.printer_toevoegen_adres, "x;reboot")
klopt(not opd and uit == ("geen_adres", ""), "adres: geen adres, dan ook geen opdracht")
opd, _, uit = vang_cups(bi.printer_toevoegen_adres, "192.168.1.20", beheerder=False, antwoord=cups_antwoord(
    ipptool=lambda c: (1, "ipptool: Unable to connect to 192.168.1.20 on port 631 - Host is down")))
klopt(uit == ("onbereikbaar", "") and [c[0] for c in opd].count("ipptool") == 1 and "pkexec" not in [c[0] for c in opd],
      "adres zonder beheerder: antwoordt hij niet, dan geen wachtwoordvenster en geen tweede halve minuut")
# Ontdekken: zonder beheerder geen lpinfo (alleen een beheerder mag dat), met de kabelknop één pkexec lpinfo (R7).
opd, _, _ = vang_cups(bi.gevonden_printers, beheerder=False)
klopt(opd[0][:2] == ("ippfind", "-T") and "%s\\0" * 9 in opd[0] and not any(c[0] in ("lpinfo", "pkexec") for c in opd),
      f"ontdekken: ippfind met NUL tussen de velden (R5); zonder beheerder geen lpinfo ({opd[0][:8]})")
opd, _, _ = vang_cups(bi.gevonden_printers, True, beheerder=False)
klopt(("pkexec", "/usr/bin/lpinfo", "-l", "--include-schemes", "usb", "-v") in opd,
      "R7: 'Printer met een kabel zoeken': één keer pkexec lpinfo (alleen lezen)")
opd, _, gv = vang_cups(bi.gevonden_printers, antwoord=lambda c: (0, ippfind_uit(OUD, HP_IPP, HP_IPPS)) if c[0] == "ippfind"
                       else (0, f"device for X: {HP_URI_IPP}\n") if c[:2] == ("lpstat", "-v")
                       else (0, "X permanent ipp://localhost/printers/X ipp://y/\n") if c[:2] == ("lpstat", "-l") else (0, ""))
klopt(("lpinfo", "-l", "--include-schemes", "usb", "-v") in opd and [g.al_toegevoegd for g in gv] == [False, True]
      and gv[0].naam == "Samsung ML-1640",
      f"ontdekken als beheerder: ook usb; wat er al is, staat onderaan ({[(g.naam, g.al_toegevoegd) for g in gv]})")

# Test 15: printersoftware van de maker (lpinfo -m), echte regels uit de VM.
LPINFO_M = ("drv:///hp/hpcups.drv/hp-officejet_pro_8000_a809.ppd HP Officejet Pro 8000 a809, hpcups 3.26.6\n"
            "drv:///hp/hpijs.drv/hp-officejet_pro_8000_a809-hpijs.ppd HP Officejet Pro 8000 a809 hpijs, 3.26.6\n"
            "lsb/usr/HP/hp-officejet_pro_8000_a809.ppd.gz HP Officejet Pro 8000 a809, hpcups 3.26.6\n"
            "drv:///brlaser.drv/br2300d.ppd Brother HL-L2300D series, using brlaser v6\n"
            "everywhere IPP Everywhere\n"
            "drv:///cupsfilters.drv/pwgrast.ppd Generic IPP Everywhere Printer\n"
            "driverless:ipp://x/ipp/print HP x\n"
            "raw Raw Queue\n"
            "drv:///hp/hpijs.drv/hp-laserjet_1020-hpijs.ppd HP LaserJet 1020 hpijs, 3.26.6, requires proprietary plugin\n"
            "drv:///hp/hpcups.drv/hp-laserjet_1020.ppd HP LaserJet 1020, hpcups 3.26.6, requires proprietary plugin\n"
            "lsb/usr/HP/hp-laserjet_1020.ppd.gz HP LaserJet 1020, hpcups 3.26.6, requires proprietary plugin\n"
            "gutenprint.5.3://escp2-r220/expert Epson Stylus Photo R220 - CUPS+Gutenprint v5.3.5\n"
            "gutenprint.5.3://escp2-r220/simple Epson Stylus Photo R220 - CUPS+Gutenprint v5.3.5 Simplified\n")
ml = bi.lees_lpinfo_m(LPINFO_M)
klopt(ml == [("drv:///brlaser.drv/br2300d.ppd", "Brother HL-L2300D series"),
             ("gutenprint.5.3://escp2-r220/simple", "Epson Stylus Photo R220"),
             ("drv:///hp/hpcups.drv/hp-officejet_pro_8000_a809.ppd", "HP Officejet Pro 8000 a809")],
      f"test 15 / R2: elk model één keer (hpcups, Simplified), zonder everywhere/raw/driverless en zonder "
      f"'requires proprietary plugin' ({ml})")
import bugos_config_meldingen as bcm  # noqa: E402

bcm._MODELLEN.clear()
opd, _, uit = vang_cups(bi.printer_toevoegen_model, "usb://HP/LaserJet%201020?serial=FN0000", "HP LaserJet 1020",
                        "HP LaserJet 1020", "lsb/usr/HP/hp-laserjet_1020.ppd.gz")
klopt(not opd and uit == ("anders", ""), "test 15: een model dat niet uit lpinfo -m kwam, wordt nooit doorgegeven")
opd, tijd, ml = vang_cups(bi.modellen, "HP Officejet Pro 8000 a809 series",
                          antwoord=lambda c: (0, LPINFO_M) if c[0] == "lpinfo" else (0, ""))
klopt(opd == [("lpinfo", "--make-and-model", "HP Officejet Pro 8000", "-m")] and tijd == [40]
      and ml == [("drv:///hp/hpcups.drv/hp-officejet_pro_8000_a809.ppd", "HP Officejet Pro 8000 a809")],
      f"R2: eerst alleen wat bij merk en model past (een paar tellen, niet de hele lijst) ({opd}, {ml})")
opd, _, ml = vang_cups(bi.modellen, "Canon iP4000 (x)+ series",
                       antwoord=lambda c: (1, "") if c[0] == "lpinfo" else (0, ""))
klopt(opd and opd[0][2] == "Canon iP4000 \\(x\\)\\+" and ml == [],
      f"R2: merk en model zijn voor CUPS een reguliere expressie: tekens als ( en + letterlijk ({opd})")
opd, _, uit = vang_cups(bi.printer_toevoegen_model, "usb://HP/x", "HP Officejet", "HP Officejet Pro 8000",
                        "drv:///hp/hpcups.drv/hp-officejet_pro_8000_a809.ppd", antwoord=cups_antwoord())
klopt(("lpadmin", "-p", "HP_Officejet", "-E", "-v", "usb://HP/x", "-m",
       "drv:///hp/hpcups.drv/hp-officejet_pro_8000_a809.ppd", "-D", "HP Officejet Pro 8000") in opd and uit[0] == "ok",
      "test 15: met een gekozen model: lpadmin -m <dat model>")
opd, _, uit = vang_cups(bi.printer_toevoegen_model, "usb://HP/x", "HP Officejet", "HP Officejet",
                        "drv:///hp/hpcups.drv/hp-officejet_pro_8000_a809.ppd", beheerder=False, antwoord=cups_antwoord())
klopt([c[0] for c in opd].count("pkexec") == 1 and "ipptool" not in [c[0] for c in opd],
      "test 15: zonder beheerder: één wachtwoordvenster (een usb-printer kun je niet eerst proberen)")


# ============================================= 5. standaardprogramma's: een ander soort bestand ===

# Test 23: de soort van een bestand, zijn naam, waar hij een vorm van is, en welke programma's hem openen.
deel = TMP / "share"
(deel / "mime" / "application").mkdir(parents=True)
(deel / "mime" / "application" / "x-test.xml").write_text(
    '<?xml version="1.0" encoding="utf-8"?>\n<mime-type xmlns="http://www.freedesktop.org/standards/shared-mime-info" '
    'type="application/x-test">\n  <comment>Test document</comment>\n  <comment xml:lang="de">Testdokument</comment>\n'
    '  <comment xml:lang="nl">Testdocument</comment>\n</mime-type>\n', encoding="utf-8")
(deel / "mime" / "subclasses").write_text("application/x-test application/zip\napplication/x-test text/plain\n"
                                          "application/zip application/octet-stream\n", encoding="utf-8")
(deel / "applications").mkdir()
(deel / "applications" / "mimeinfo.cache").write_text(
    "[MIME Cache]\napplication/x-test=testlezer.desktop;\napplication/zip=org.kde.ark.desktop;\n"
    "text/plain=org.kde.kate.desktop;../kwaad.desktop;\n", encoding="utf-8")
for _naam, _inhoud in (("testlezer", "Name=Testlezer\nExec=testlezer %f"), ("org.kde.ark", "Name=Ark\nExec=ark %U"),
                       ("org.kde.kate", "Name=Kate\nExec=kate %U"), ("verborgen", "Name=Weg\nNoDisplay=true\nExec=x %f"),
                       ("zonder", "Name=Zonder bestand\nExec=zonder")):
    (deel / "applications" / f"{_naam}.desktop").write_text(f"[Desktop Entry]\nType=Application\n{_inhoud}\n",
                                                           encoding="utf-8")
_oud_xdg = os.environ.get("XDG_DATA_DIRS")
os.environ["XDG_DATA_DIRS"] = str(deel)
opd, _, s1 = vang_cups(bi.bestandssoort, "/home/bugie/boek.epub", antwoord=lambda c: (0, "application/epub+zip\n"))
_, _, s2 = vang_cups(bi.bestandssoort, "/home/bugie/x", antwoord=lambda c: (0, "xdg-mime: rare uitvoer; rm -rf\n"))
opd3, _, s3 = vang_cups(bi.bestandssoort, "-x")
klopt(opd == [("xdg-mime", "query", "filetype", "/home/bugie/boek.epub")] and s1 == "application/epub+zip"
      and s2 is None and s3 is None and not opd3,
      "test 23: bestandssoort = xdg-mime query filetype; rare uitvoer of een pad dat geen pad is: niets")
_, _, n_nl = vang_cups(bi.soort_naam, "application/x-test", "nl")
_, _, n_en = vang_cups(bi.soort_naam, "application/x-test", "en")
_, _, n_x = vang_cups(bi.soort_naam, "application/x-onbekend", "nl")
klopt((n_nl, n_en, n_x) == ("Testdocument", "Test document", "application/x-onbekend"),
      f"test 23: de naam van de soort uit shared-mime-info, in je eigen taal ({n_nl}, {n_en}, {n_x})")
klopt(bi.ouders("application/x-test") == ["application/zip", "text/plain", "application/octet-stream"],
      f"test 23: ouders uit subclasses, tot drie stappen ({bi.ouders('application/x-test')})")
_, _, aps = vang_cups(bi.apps_voor_soort, "application/x-test", "nl")
klopt(aps == [("testlezer.desktop", "Testlezer"), ("org.kde.kate.desktop", "Kate")],
      f"test 23 / R15: eerst de programma's voor precies deze soort, dan de ouders, maar geen Ark via zip ({aps})")
_, _, alle_ = vang_cups(bi.alle_apps, "nl")
klopt([a for a, _n in alle_ if a in ("testlezer.desktop", "org.kde.ark.desktop", "verborgen.desktop", "zonder.desktop")]
      == ["org.kde.ark.desktop", "testlezer.desktop"],
      f"test 23: 'Een ander programma': alleen programma's die een bestand kunnen openen, niets verborgens ({alle_})")
if _oud_xdg is None:
    os.environ.pop("XDG_DATA_DIRS", None)
else:
    os.environ["XDG_DATA_DIRS"] = _oud_xdg
# Test 24: voortaan openen met ... (xdg-mime default); wat BugOS zelf regelt niet (R14).
opd, _, ok = vang_cups(bi.zet_standaard_voor_soort, "application/epub+zip", "org.kde.okular.desktop")
klopt(opd == [("xdg-mime", "default", "org.kde.okular.desktop", "application/epub+zip")] and ok,
      "test 24: xdg-mime default org.kde.okular.desktop application/epub+zip")
_geweigerd = []
for _m, _a in (("inode/directory", "a.desktop"), ("application/x-msi", "a.desktop"), ("x-scheme-handler/http", "a.desktop"),
               ("application/vnd.flatpak.ref", "a.desktop"), ("application/epub+zip", "../x.desktop"),
               ("application/epub+zip", "-x.desktop"), ("../etc/passwd", "a.desktop"), ("application/pdf", "a.sh")):
    o, _, ok = vang_cups(bi.zet_standaard_voor_soort, _m, _a)
    if o or ok:
        _geweigerd.append((_m, _a))
klopt(not _geweigerd, f"test 24 / R14: mappen, .msi, links, Flatpak-bestanden en rare namen: nooit ({_geweigerd})")


# ======================================================= 6. meldingen per app, en niets draait in de voorbeeldstand ===

# Test 25: welke apps al eens een melding gaven (plasmanotifyrc), en hun schakelaar (kwriteconfig6). BugOS zelf niet (R21).
(TMP / ".config").mkdir(exist_ok=True)
# (Thunderbird heet sinds 2026 org.mozilla.thunderbird, zoals de Winkel hem installeert.)
(TMP / ".config" / "plasmanotifyrc").write_text(
    "[Applications][bugos-settings]\nSeen=true\n\n[Applications][firefox]\nSeen=true\n\n"
    "[Applications][org.mozilla.thunderbird]\nSeen=true\nShowPopups=false\n\n[Applications][onbekend]\nSeen=true\n\n"
    "[DoNotDisturb]\nWhenFullscreen=true\n", encoding="utf-8")
_apps_map = TMP / ".local" / "share" / "applications"
_apps_map.mkdir(parents=True, exist_ok=True)
for _id, _naam in (("firefox", "Firefox"), ("org.mozilla.thunderbird", "Thunderbird"),
                   ("bugos-settings", "Instellingen")):
    (_apps_map / f"{_id}.desktop").write_text(f"[Desktop Entry]\nType=Application\nName={_naam}\nExec=x\n", encoding="utf-8")
_, _, am = vang_cups(bi.app_meldingen, "nl", antwoord=lambda c: (0, "false\n") if "org.mozilla.thunderbird" in c
                     else (0, "true\n"))
klopt(am == [("firefox", "Firefox", True), ("org.mozilla.thunderbird", "Thunderbird", False)],
      f"test 25 / R21: twee apps met een schakelaar (Thunderbird uit); BugOS zelf en apps zonder naam niet ({am})")
opd, _, _ = vang_cups(bi.zet_app_meldingen, "firefox", False)
opd2, _, _ = vang_cups(bi.zet_app_meldingen, "firefox", True)
opd3, _, ok3 = vang_cups(bi.zet_app_meldingen, "bugos-updates", False)
klopt([c for c in opd if c[0] != "busctl"] == [("kwriteconfig6", "--file", "plasmanotifyrc", "--group", "Applications", "--group",
                                                "firefox", "--key", "ShowPopups", "false")]
      and opd2[0][-1] == "--delete" and not opd3 and not ok3,
      f"test 25: uit = ShowPopups=false (in de lijst blijven ze), aan = weer weg; BugOS zelf niet uit te zetten ({opd})")

# Test 28: in de voorbeeldstand (foto's, tests) draait BugOS niets: geen lpadmin, geen xdg-mime, geen pkexec.
_gedraaid28: list = []
_oud28 = (bi.draai, bi.cups_draai, subprocess.run, subprocess.Popen)
bi.draai = bi.cups_draai = lambda *c, **k: (_gedraaid28.append(c), (0, ""))[1]
subprocess.run = lambda *a, **k: _gedraaid28.append(a)
subprocess.Popen = lambda *a, **k: _gedraaid28.append(a)
bi.VOORBEELD = True
for _k in ("printers", "taken", "gevonden", "printer_opties", "soort_apps", "app_meldingen"):
    bi._VB.pop(_k, None)
bi._VB["printers"] = None
try:
    _g = bi.gevonden_printers()
    bi.gevonden_printers(True)
    _m = bi.modellen("Brother HL-L2300D") + (bi.modellen("") or [])
    for _f, _a in ((bi.printers, ()), (bi.wachtrij, ()), (bi.taken, ()), (bi.ben_beheerder, ()), (bi.scanprogramma, ()),
                   (bi.printer_toevoegen, (_g[0],)), (bi.printer_toevoegen_adres, ("192.168.1.20",)),
                   (bi.printer_toevoegen_model, (_g[-1].uri, "B", "Brother", _m[0][0])),
                   (bi.printer_opties, ("HP_LaserJet",)), (bi.zet_printer_opties, ("HP_LaserJet", {"ColorModel": "Gray"})),
                   (bi.hervat_printer, ("Canon_PIXMA",)), (bi.pauzeer_printer, ("HP_LaserJet",)),
                   (bi.annuleer_taak, ("HP_LaserJet", 12)), (bi.wachtrij_leegmaken, ()), (bi.testpagina, ("HP_LaserJet",)),
                   (bi.zet_standaard_printer, ("HP_LaserJet",)), (bi.verwijder_printer, ("HP_LaserJet",)),
                   (bi.bestandssoort, ("/x/boek.epub",)), (bi.soort_naam, ("application/epub+zip",)),
                   (bi.apps_voor_soort, ("application/epub+zip",)), (bi.alle_apps, ()),
                   (bi.standaard_voor_soort, ("application/epub+zip",)),
                   (bi.zet_standaard_voor_soort, ("application/epub+zip", "org.kde.okular.desktop")),
                   (bi.app_meldingen, ()), (bi.zet_app_meldingen, ("firefox", False)), (bi.scanners, ())):
        _f(*_a)
finally:
    bi.draai, bi.cups_draai, subprocess.run, subprocess.Popen = _oud28
klopt(not _gedraaid28, f"test 28: in de voorbeeldstand draait geen enkel programma ({_gedraaid28[:3]})")
for _k in ("printers", "taken", "gevonden", "printer_opties", "soort_apps", "app_meldingen"):
    bi._VB.pop(_k, None)
bi._VB["printers"] = None


# ========================================================================= 8b. scanners (2026-12) ===
# 'scanimage -L' as sane-backends 1.4 writes it (the device in `...', then vendor, model and type). sane-airscan finds
# eSCL/WSD network scanners; the same scanner can also come through the escl backend; v4l lists webcams.
SCANIMAGE_USB_NET = (
    "device `airscan:e0:Canon TS5300 series' is a eSCL Canon TS5300 series ip=192.168.1.20\n"
    "device `escl:https://192.168.1.20:443' is a Canon TS5300 series flatbed scanner\n"
    "device `pixma:04A91827_123456' is a CANON Canon PIXMA MG5200 multi-function peripheral\n"
    "device `v4l:/dev/video0' is a Noname Integrated Camera: Integrated C virtual device\n"
    "device `hpaio:/net/HP_LaserJet_MFP_M28w?ip=192.168.1.5&queue=false' is a Hewlett-Packard "
    "HP_LaserJet_MFP_M28w all-in-one\n"
    "device `test:0' is a Noname frontend-tester virtual device\n")
SCANIMAGE_NONE = ("\nNo scanners were identified. If you were expecting something different,\ncheck that the scanner is "
                  "plugged in, turned on and detected by the\nsane-find-scanner tool (if appropriate).\n")
_sc = bi.read_scanimage(SCANIMAGE_USB_NET)
klopt([(s.name, s.network) for s in _sc] == [("Canon PIXMA MG5200", False), ("Canon TS5300 series", True),
                                            ("HP LaserJet MFP M28w", True)],
      f"scanners: names without vendor doubles or SANE types; no webcam, no test device ({[s.name for s in _sc]})")
klopt(_sc[1].device == "airscan:e0:Canon TS5300 series",
      "scanners: one scanner through airscan and escl is listed once, with the airscan device")
klopt(bi.read_scanimage(SCANIMAGE_NONE) == [] and bi.read_scanimage("") == [], "scanners: none found -> empty list")
klopt(bi.scanner_name("Brother DS-640 sheetfed scanner") == "Brother DS-640"
      and bi.scanner_name("EPSON Epson DS-1630") == "Epson DS-1630",
      "scanners: 'Brother DS-640', not 'Brother DS-640 sheetfed scanner'; 'EPSON Epson' once")
# scanners() runs scanimage -L (a fake on PATH), at most 15 s, and writes what it found to the journal.
_scan_bin = TMP / "scan-bin"
_scan_bin.mkdir()
_scan_log = TMP / "scanners.log"
(_scan_bin / "scanimage").write_text("#!/usr/bin/bash\necho \"$*\" >>\"" + str(TMP / "scanimage-args") + "\"\n"
                                    "cat \"" + str(TMP / "scanimage-out") + "\"\n")
(_scan_bin / "scanimage").chmod(0o755)
(TMP / "scanimage-out").write_text(SCANIMAGE_USB_NET)
_oud_path, _oud_vb = os.environ["PATH"], bi.VOORBEELD
os.environ.update(PATH=f"{_scan_bin}:{_oud_path}", BUGOS_SCANNERS_LOG=str(_scan_log))
bi.VOORBEELD = False
try:
    _echt = bi.scanners()
    klopt([s.name for s in _echt] == [s.name for s in _sc] and (TMP / "scanimage-args").read_text() == "-L\n"
          and "airscan:e0:Canon TS5300 series (Canon TS5300 series)" in _scan_log.read_text()
          and "raw:" in _scan_log.read_text(),
          "scanners(): scanimage -L, and the devices plus its raw output go to the journal (bugos-scanners)")
    klopt(bi.SCAN_TIMEOUT == 15, "scanners(): discovery stops after 15 s")
    (_scan_bin / "scanimage").write_text("#!/usr/bin/bash\nsleep 30\n")
    bi.SCAN_TIMEOUT = 1
    klopt(bi.scanners() == [] and "timed out" in _scan_log.read_text(),
          "scanners(): no answer in time -> no scanners, and the journal says it timed out")
    bi.SCAN_TIMEOUT = 15
    os.environ["PATH"] = "/nonexistent"
    _oud_x = os.access
    os.access = lambda p, m: False if str(p).endswith("scanimage") else _oud_x(p, m)
    klopt(bi.scanners() is None, "scanners(): no SANE on this computer -> None (no Scanners card)")
    os.access = _oud_x
finally:
    os.environ["PATH"], bi.VOORBEELD = _oud_path, _oud_vb
    bi.SCAN_TIMEOUT = 15
klopt(bi.scan_command("flatpak:org.kde.skanpage", "airscan:e0:Canon TS5300 series")
      == ["flatpak", "run", "org.kde.skanpage", "--device", "airscan:e0:Canon TS5300 series"]
      and bi.scan_command("skanlite", "pixma:1") == ["skanlite", "-d", "pixma:1"]
      and bi.scan_command("simple-scan", "pixma:1") == ["simple-scan", "pixma:1"]
      and bi.scan_command("skanpage") == ["skanpage"],
      "Scan opens the scanning app with that scanner chosen (Skanpage --device, Skanlite -d, Simple Scan's argument)")


# =========================================================================== 9. het venster ===

lader = importlib.machinery.SourceFileLoader("instellingen", str(BIN / "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", lader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
lader.exec_module(mod)
import bugos_settings_meldingen as sm  # noqa: E402
import bugos_shell  # noqa: E402
import bugos_ui  # noqa: E402
from PySide6.QtCore import QThreadPool  # noqa: E402
from PySide6.QtGui import QAction  # noqa: E402
from PySide6.QtWidgets import QDialog, QMenu  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
kde_open: list = []
bugos_ui.kde_instelling = lambda m: kde_open.append(m)
for _m in (sm, mod):
    if hasattr(_m, "kde_instelling"):
        _m.kde_instelling = lambda m: kde_open.append(m)
gevraagd: list = []
_antwoord_vraag = [True]


def nep_exec(self):
    gevraagd.append(self)
    return QDialog.DialogCode.Accepted if _antwoord_vraag[0] else QDialog.DialogCode.Rejected


bugos_shell.VraagDialoog.exec = nep_exec
venster = mod.Instellingen("printers")
# B507: CUPS takes a second or more to answer. In that time the Printers card was an empty strip, and the queue said
# "Nothing is waiting" before it had looked.
_loading = venster.paginas["printers"]
_says = [[r.titel.text() for r in card.findChildren(mod.Rij)]
         for card in (_loading.lijst, _loading.wacht_kaart, _loading.scanner_kaart)]
klopt(_says == [["Printers zoeken…"], ["Even kijken…"], ["Scanners zoeken…"]] and _loading.leeg_knop.isHidden(),
      f"B507: until CUPS has answered, the page says that it is looking ({_says})")


def wacht() -> None:
    for _ in range(3):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


wacht()
pp = venster.paginas["printers"]
klopt(len(pp.lijst.findChildren(mod.Rij)) == 2 and "wacht" in pp.wacht_rij.titel.text(),
      "venster: twee printers en de wachtrij (zoals test_settings)")
_scan_titels = [(r.titel.text(), r.uitleg.text()) for r in pp.scanner_rijen]
klopt(_scan_titels == [("Canon TS5300 series", "Netwerk"), ("Epson DS-1630", "USB")]
      and all(r.rechts.text() == "Scannen" for r in pp.scanner_rijen)
      and pp.lay.indexOf(pp.scanner_kaart) < pp.lay.indexOf(pp.scan_rij.parentWidget()),
      f"Scanners card: each scanner (Network or USB) with Scan, above the Scanning card ({_scan_titels})")
klopt(pp.scan_rij.titel.text() == "Scannen" and pp.scan_rij.uitleg.text() == "Opent Skanpage",
      "Scanning: the row is called Scan and says it opens Skanpage")
_gestart_scan: list = []
_echt_start_scan = sm.start
sm.start = lambda *c: _gestart_scan.append(c)
bi.VOORBEELD = False
pp.scanprogramma = "flatpak:org.kde.skanpage"
pp.scanner_rijen[0].rechts.click()
bi.VOORBEELD = True
sm.start = _echt_start_scan
klopt(_gestart_scan == [("flatpak", "run", "org.kde.skanpage", "--device", "airscan:e0:Canon TS5300 series")],
      f"Scan on a scanner: Skanpage opens with that scanner chosen ({_gestart_scan})")
_echt_scanners = bi.scanners
bi.scanners = lambda: []
pp.ververs()
wacht()
klopt([r.titel.text() for r in pp.scanner_rijen] == ["Geen scanners gevonden"] and not pp.scanner_kaart.isHidden(),
      "Scanners card: nothing found -> 'No scanners found'")
bi.scanners = lambda: None
pp.ververs()
wacht()
klopt(pp.scanner_kaart.isHidden() and pp._card_heading(pp.scanner_kaart).isHidden(),
      "Scanners card: no SANE on this computer -> no card and no heading")
bi.scanners = _echt_scanners
_oud_sp = bi.scanprogramma
bi.scanprogramma = lambda: None
pp.ververs()
wacht()
bi.scanprogramma = _oud_sp
klopt(pp.scan_rij.uitleg.text() == "Installeer Skanpage uit de Winkel",
      "Scanning without an app: 'Install Skanpage from the Store'")
pp.ververs()
wacht()
rijen = pp.lijst.findChildren(mod.Rij)
klopt(rijen[0].uitleg.text() == "Klaar om te printen · Studeerkamer" and rijen[1].uitleg.text().startswith("Gestopt"),
      f"venster: klaar met de plek erbij; de Canon is gestopt ({[r.uitleg.text() for r in rijen]})")
klopt(len(pp.taak_rijen) == 1 and pp.taak_rijen[0].titel.text() == "Brief aan de bank.pdf"
      and pp.taak_rijen[0].rechts.text() == "Annuleren" and "wordt nu geprint" in pp.taak_rijen[0].uitleg.text()
      and pp.taak_rijen[0].rechts.accessibleName() in ("", "Annuleren")
      and pp.taak_rijen[0].rechts.accessibleDescription() == "Brief aan de bank.pdf",
      "wachtrij: je document met zijn naam en een knop 'Annuleren'; de schermlezer hoort welk document (U039, test 27)")
menu_hp = [x[1] for x in pp.menu(bi.printers()[0])]
menu_canon = [x[1] for x in pp.menu(bi.printers()[1])]
klopt("Printen pauzeren" in menu_hp and "Verder printen" not in menu_hp and "Printer verwijderen" in menu_hp,
      f"menu: een printer die klaarstaat: pauzeren en verwijderen ({menu_hp})")
klopt("Verder printen" in menu_canon and "Als standaard gebruiken" in menu_canon,
      f"menu: een gestopte printer: verder printen ({menu_canon})")
pp.beheerder = False
klopt("Printen pauzeren" not in [x[1] for x in pp.menu(bi.printers()[0])],
      "menu: zonder beheerder geen 'pauzeren' (cupsdisable kan niet via pkexec)")
pp.beheerder = True
# B528: CUPS also takes a page for a printer that stands still, and keeps it. "The test page is on its way" was not true
# then: you waited at the printer.
_paused = """printer Office disabled since Tue Dec 22 16:48:58 2026 -
\tPaused
\tForm mounted:
\tContent types: any
\tDescription: Office printer
"""


def test_page(name: str) -> tuple:
    """What the page says after 'Print a test page', and the button with it."""
    pp.testpagina(name)
    wacht()
    return pp.melding.tekst.text(), pp.melding.knop.text()


_says = {"ready": test_page("HP_LaserJet"), "stopped": test_page("Canon_PIXMA")}
bi.pauzeer_printer("HP_LaserJet")
_says["paused"] = test_page("HP_LaserJet")
klopt(_says == {"ready": ("De testpagina wordt geprint.", ""),
                "stopped": ("De printer is gestopt. De testpagina wacht.", "Verder printen"),
                "paused": ("De printer is gepauzeerd. De testpagina wacht.", "Verder printen")},
      f"B528: a test page for a printer that stands still: it says so, with 'Resume printing' ({_says})")
pp.melding.knop.click()
wacht()
klopt(bi.printers()[0].staat == "klaar" and pp.melding.tekst.text() == "De printer print weer.",
      f"B528: 'Resume printing' in that message does it ({bi.printers()[0].staat}, {pp.melding.tekst.text()!r})")
_accepts = bi.testpagina
bi.testpagina = lambda naam: False
bi.pauzeer_printer("HP_LaserJet")
_refused = test_page("HP_LaserJet")
bi.hervat_printer("HP_LaserJet")
_failed = test_page("HP_LaserJet")
bi.testpagina = _accepts
bi.printers()[0].onbereikbaar = True
_away = test_page("HP_LaserJet")
bi.printers()[0].onbereikbaar = False
klopt((_refused, _failed) == (("De printer is gepauzeerd.", "Verder printen"), ("Dat lukte niet.", ""))
      and _away[0].startswith("Wacht op de printer") and _away[1] == "",
      f"B528: not taken, or a printer that does not answer: no page on its way ({_refused}, {_failed}, {_away})")
_opd, _, _now = vang_cups(bi.printer_now, "Office", antwoord=lambda c: (0, _paused))
klopt(_opd == [("lpstat", "-l", "-p", "Office")] and _now.gepauzeerd and _now.omschrijving == "Office printer",
      f"B528: how it is doing is asked at that moment, of this printer only ({_opd}, {_now})")
_vreemd_p = bi.Printer("-x", "Vreemd", "klaar", False)
klopt([x[1] for x in pp.menu(_vreemd_p)] == ["Als standaard gebruiken", "Testpagina printen"],
      "menu: een wachtrij met een naam die BugOS niet vertrouwt: alleen standaard en testpagina")
# Verwijderen: eerst de vraag (Enter = Annuleren), dan weg.
_verw = next(x for x in pp.menu(bi.printers()[1]) if x[1] == "Printer verwijderen")
_antwoord_vraag[0] = False
_verw[2]()
wacht()
klopt(len(bi.printers()) == 2 and gevraagd and gevraagd[-1].standaard == "Annuleren"
      and "Canon PIXMA (boven)" in gevraagd[-1].uitleg.text(),
      "verwijderen: eerst de vraag met de naam erin; Enter en Annuleren laten de printer staan (vraag_ja)")
_antwoord_vraag[0] = True
_verw[2]()
wacht()
klopt([p.naam for p in bi.printers()] == ["HP_LaserJet"] and len(pp.lijst.findChildren(mod.Rij)) == 1
      and pp.melding.tekst.text() == "Printer verwijderd.", "verwijderen: weg, de lijst is bijgewerkt, 'Printer verwijderd.'")
bi._VB["printers"] = None
pp.wachtrij_rijen(7, [bi.Taak("HP_LaserJet", i, f"doc{i}", False) for i in range(7)], {"HP_LaserJet": "HP"})
klopt(len(pp.taak_rijen) == 6 and pp.taak_rijen[-1].titel.text() == "en nog 2 meer" and
      pp.wacht_rij.titel.text() == "7 documenten staan te wachten" and pp.taak_rijen[0].titel.text() == "doc0",
      "wachtrij: hooguit vijf documenten, dan 'en nog 2 meer'")
pp.leeg_knop.click()
wacht()
klopt(not pp.taak_rijen and pp.wacht_rij.titel.text() == "Niets staat te wachten" and not pp.leeg_knop.isVisible(),
      "wachtrij: 'Alles annuleren' maakt hem leeg")
bi._VB.pop("taken", None)

# B508: CUPS does not run or does not answer. lpstat then fails, and BugOS said "No printer yet" and asked you to add
# one. What this stand-in for lpstat says comes from the real one: with CUPS off, with no printers, and with one.
_cups_bin = TMP / "cups-bin"
_cups_bin.mkdir()
(_cups_bin / "lpstat").write_text("""#!/usr/bin/bash
read -r cups < "$0.is"
case "$cups$*" in
  off*) echo "lpstat: Scheduler is not running." >&2; exit 1;;
  empty*-p*) echo "lpstat: No destinations added." >&2; exit 1;;
  on*-p*) printf 'printer Office is idle.  enabled since now\\n\\tDescription: Office printer\\n';;
esac
""")
(_cups_bin / "lpstat").chmod(0o755)


def page_when(cups: str, then=pp.ververs) -> tuple:
    """What the page shows when CUPS is like this: the Printers card, is the queue there, can you add a printer."""
    (_cups_bin / "lpstat.is").write_text(f"{cups}\n")
    path, os.environ["PATH"] = os.environ["PATH"], str(_cups_bin)
    bi.VOORBEELD = False
    try:
        then()
        wacht()
    finally:
        bi.VOORBEELD, os.environ["PATH"] = True, path
    rows = [pp.lijst.lay.itemAt(i).widget() for i in range(pp.lijst.lay.count())]
    return [r.titel.text() for r in rows], not pp.wacht_kaart.isHidden(), pp.nieuw.isEnabled()


_empty, _off = page_when("empty"), page_when("off")
klopt(_empty == (["Nog geen printer"], True, True) and _off == (["Printen is nu niet beschikbaar"], False, False),
      f"B508: CUPS does not run: the page says so, and nothing about printers or the queue ({_empty}, {_off})")
_back = page_when("on", then=pp.lijst.lay.itemAt(0).widget().rechts.click)
klopt(_back == (["Office printer"], True, True), f"B508: 'Try again' looks again, and all is back ({_back})")
bi._VB["printers"] = None

# Printerinstellingen (test 27): de HP in de voorbeeldstand.
bi._VB["printers"] = None
bi._VB.pop("printer_opties", None)
pp.ververs()
wacht()
hp = bi.printers()[0]
d = sm.PrinterInstellingen(pp, hp, True)
wacht()
klopt(d.papier_knop.text() == "A4" and d.zijden.knoppen["een"].isChecked() and d.kleur.knoppen["kleur"].isChecked()
      and not d.papier_rij.isHidden() and not d.banner.isVisibleTo(d) and d.bewaar.isEnabled(),
      "instellingen: papier A4, één kant, kleur; geen melding meer na het laden")
_bewaard: list = []
_echt_zet = bi.zet_printer_opties
bi.zet_printer_opties = lambda naam, w, b=None: (_bewaard.append((naam, w, b)), "ok")[1]
d.kleur.knoppen["zw"].click()
d.bewaar.click()
wacht()
bi.zet_printer_opties = _echt_zet
klopt(_bewaard == [("HP_LaserJet", {"ColorModel": "Gray"}, None)] and d.uitkomst == "ok",
      f"instellingen: zwart-wit kiezen en bewaren geeft alleen ColorModel=Gray door ({_bewaard})")
d2 = sm.PrinterInstellingen(pp, bi.printers()[1], False)
wacht()
klopt(d2.zijden_rij.isHidden() and d2.kleur.knoppen["kleur"].isChecked() and d2.naam_veld is None and d2.weg is None
      and "Alleen voor jou" in d2.uitleg.text(),
      "instellingen zonder beheerder: geen naam, geen verwijderen, 'alleen voor jou'; geen twee kanten zonder duplex-eenheid")
bi.zet_printer_opties = lambda naam, w, b=None: "verboden"
d2.kleur.knoppen["zw"].click()
d2.bewaar.click()
wacht()
bi.zet_printer_opties = _echt_zet
klopt(d2.result() == 0 and d2.banner.isVisibleTo(d2) and "beheerder" in d2.banner.tekst.text() and d2.bewaar.isEnabled()
      and d2.uitleg.isHidden(), "instellingen: lukt het niet, dan blijft het venster open met de melding in gewone woorden")
_echt_opties = bi.printer_opties
bi.printer_opties = lambda naam: None
d3 = sm.PrinterInstellingen(pp, hp, True)
wacht()
bi.printer_opties = _echt_opties
klopt(d3.papier_rij.isHidden() and "kunnen niet worden gelezen" in d3.banner.tekst.text() and d3.weg.isEnabled(),
      "instellingen die BugOS niet kan lezen: dat zeggen, en de naam en verwijderen blijven")
_echt_exec = sm.PrinterInstellingen.exec
sm.PrinterInstellingen.exec = lambda self: (self.klaar("ok"), 1)[1]
pp.instellingen(hp)
klopt(pp.melding.tekst.text() == "Bewaard.", "instellingen: na bewaren zegt de pagina 'Bewaard.'")
sm.PrinterInstellingen.exec = _echt_exec
bi._VB.pop("printer_opties", None)

# Printer toevoegen (test 27): de knop opent geen KDE meer maar het eigen venster.
import bugos_settings_onderdelen as so  # noqa: E402

# B393: an & in a name from outside is an & on a button and in a menu too (Qt takes a single one as 'the next letter is the
# Alt key'): the paper of a printer here, the apps of Default apps in the same menu.
_menus_393: list = []


class Menu393(QMenu):
    def exec(self, *_a) -> None:
        _menus_393.append([QAction(a.text()).iconText() for a in self.actions()])
        self.actions()[1].trigger()


_opt_393 = bi.printer_opties("HP_LaserJet")
_opt_393.papier, _opt_393.papieren = "a", [("a", "Plain & thin"), ("b", "Photo & card")]
d.toon(_opt_393)
_seen_393 = [QAction(d.papier_knop.text()).iconText()]
so.QMenu = Menu393
d.kies_papier()
so.QMenu = QMenu
_seen_393.append(QAction(d.papier_knop.text()).iconText())
klopt(_seen_393 == ["Plain & thin", "Photo & card"] and _menus_393 == [["Plain & thin", "Photo & card"]],
      f"B393: the paper names of a printer keep their & on the button and in the menu ({_seen_393}, {_menus_393})")

# B605: more papers than fit in a menu (all the labels of a label printer): a list that scrolls and that you can search.
_opt_605 = bi.printer_opties("HP_LaserJet")
_opt_605.papier, _opt_605.papieren = "w2", [(f"w{n}", f"{30250 + n} Address") for n in range(12)]
d.toon(_opt_605)
_lists_605: list = []


def label_exec(self) -> int:
    _lists_605.append((self.windowTitle(), self.lijst.count(), self.lijst.currentItem().text()))
    self.zoekveld.setText("30259" if len(_lists_605) == 1 else "30251")
    self.accept() if len(_lists_605) == 1 else self.reject()
    return self.result()


_kies_echt = so.KiesDialoog.exec
so.KiesDialoog.exec = label_exec
so.QMenu = Menu393
d.kies_papier()
_chosen = [d.papier_knop.text(), d.wijzigingen()]
d.kies_papier()
_chosen += [d.papier_knop.text(), d.wijzigingen()]
so.KiesDialoog.exec, so.QMenu = _kies_echt, QMenu
klopt(_chosen == ["30259 Address", {"PageSize": "w9"}] * 2 and len(_menus_393) == 1
      and _lists_605 == [("Papierformaat", 12, "30252 Address"), ("Papierformaat", 12, "30259 Address")],
      f"B605: many papers: a list with a search field; Cancel changes nothing ({_chosen}, {_lists_605})")

klopt(pp.nieuw.text() == "Printer toevoegen" and pp.nieuw.parent().objectName() == "sectie_met_knop",
      "toevoegen: 'Printer toevoegen' staat rechts naast het kopje (sectie_met_knop, layout D10)")
bi._VB["printers"] = None
bi._VB.pop("gevonden", None)
dt = sm.PrinterToevoegen(pp, True)
wacht()
_rijen_t = dt.lijst.findChildren(mod.Rij)
_per_titel = {r.titel.text(): r for r in _rijen_t}
klopt(len(_rijen_t) == 3 and sum("software van de maker" in r.uitleg.text() for r in _rijen_t) == 1
      and _per_titel["HP OfficeJet Pro 8010 series"].uitleg.text() == "Op je netwerk · Boven"
      and _per_titel["Canon TS5300 series"].uitleg.text() == "Met een kabel aangesloten"
      and _rijen_t[-1].titel.text() == "Brother HL-L2300D series"
      and not dt.status.isVisibleTo(dt) and dt.uitleg.isVisibleTo(dt) and dt.opnieuw.isEnabled(),
      f"toevoegen: drie gevonden printers, wie software van de maker nodig heeft onderaan "
      f"({[(r.titel.text(), r.uitleg.text()) for r in _rijen_t]})")
klopt(dt.vlak.maximumHeight() >= dt.lijst.sizeHint().height() and dt.kabel is None,
      "toevoegen: drie printers staan er helemaal (geen schuifbalk); een beheerder ziet alle kabelprinters al")
dt.toon_gevonden(bi.gevonden_printers() * 2)
klopt(dt.lijst.sizeHint().height() > dt.vlak.maximumHeight() <= sm.px(4 * sm.PrinterToevoegen.RIJ)
      and dt.vlak.maximumHeight() >= 3 * 60,
      f"toevoegen: zes printers: drie en een half in beeld, de rest schuift (review R4) ({dt.vlak.maximumHeight()})")
dt.toon_gevonden(bi.gevonden_printers())
_per_titel["HP OfficeJet Pro 8010 series"].rechts.click()
wacht()
klopt(dt.result() == QDialog.DialogCode.Accepted and dt.toegevoegd == ("HP_OfficeJet_Pro_8010_A1B2C3",
                                                                      "HP OfficeJet Pro 8010 series")
      and "HP_OfficeJet_Pro_8010_A1B2C3" in [p.naam for p in bi.printers()],
      f"toevoegen: 'Toevoegen' voegt hem toe onder de naam van CUPS en sluit het venster ({dt.toegevoegd})")
# Een oude printer met een kabel: merk en model kiezen (KiesDialoog), eerst wat past.
dt = sm.PrinterToevoegen(pp, True)
wacht()
_gekozen_lijsten: list = []


def kies_exec(self, keuze=[None]):
    _gekozen_lijsten.append([self.lijst.item(i).data(sm.Qt.ItemDataRole.UserRole) for i in range(self.lijst.count())])
    self.gekozen = keuze[0] if keuze[0] is not None else self.gekozen
    return QDialog.DialogCode.Accepted if keuze[0] else QDialog.DialogCode.Rejected


so.KiesDialoog.exec = kies_exec
_usb_rij = next(r for r in dt.lijst.findChildren(mod.Rij) if "software" in r.uitleg.text())
kies_exec.__defaults__[0][0] = None
_usb_rij.rechts.click()
wacht()
klopt(_gekozen_lijsten and _gekozen_lijsten[-1] == ["drv:///brlaser.drv/br2300d.ppd", "__alle__"]
      and not dt.status.isVisibleTo(dt) and dt.uitleg.isVisibleTo(dt) and dt.result() == 0 and dt.sluit.isEnabled(),
      f"model: eerst wat bij 'Brother HL-L2300D' past, dan 'ander merk'; B509: Cancel only goes back, and does not say "
      f"that there is no software ({_gekozen_lijsten[-1:]}, {dt.status.tekst.text()[:40]!r})")
# B509: in the list of all printers you looked for yours and did not find it: then that is what it says.
_picks = ["__alle__", None]


def pick_exec(self):
    self.gekozen = _picks.pop(0)
    return QDialog.DialogCode.Accepted if self.gekozen else QDialog.DialogCode.Rejected


so.KiesDialoog.exec = pick_exec
_usb_rij.rechts.click()
wacht()
so.KiesDialoog.exec = kies_exec
klopt(not _picks and dt.status.isVisibleTo(dt) and "geen software" in dt.status.tekst.text() and dt.sluit.isEnabled(),
      f"B509: Cancel in the list of all printers: BugOS has no software for it ({dt.status.tekst.text()[:40]!r})")
kies_exec.__defaults__[0][0] = "drv:///brlaser.drv/br2300d.ppd"
_usb_rij.rechts.click()
wacht()
klopt(dt.result() == QDialog.DialogCode.Accepted and dt.toegevoegd
      and dt.toegevoegd[0] == "Brother_HL_L2300D_series",
      f"model: kiezen en toevoegen ({dt.toegevoegd})")
# Een adres typen: eerst een fout adres (de vraag zegt het), dan een goed.
dt = sm.PrinterToevoegen(pp, False)
wacht()
klopt(dt.kabel is not None and "wachtwoord van een beheerder" in dt.uitleg.text(),
      "toevoegen zonder beheerder: 'Printer met een kabel zoeken', en vooraf: het vraagt het wachtwoord van een "
      "beheerder")
_teksten = ["x;reboot", "192.168.1.20"]
_vragen: list = []


def adres_exec(self):
    _vragen.append(self.uitleg.text())
    if self.veld is not None and _teksten:
        self.veld.setText(_teksten.pop(0))
    return QDialog.DialogCode.Accepted


bugos_shell.VraagDialoog.exec = adres_exec
dt.ander.click()
wacht()
bugos_shell.VraagDialoog.exec = nep_exec
klopt(len(_vragen) == 2 and "geen printeradres" in _vragen[1] and dt.toegevoegd == ("Printer_192_168_1_20", "192.168.1.20"),
      f"adres: 'x;reboot' is geen adres (de vraag zegt het), 192.168.1.20 wel ({dt.toegevoegd})")
# Geen IPP Everywhere op dat adres: door naar merk en model met ipp://adres; antwoordt hij helemaal niet als IPP: poort 9100.
_modellen_uri: list = []
_echt_adres, _echt_model = bi.printer_toevoegen_adres, bi.printer_toevoegen_model
for _soort, _uri in (("geen_driverless", "ipp://10.0.0.7/ipp/print"), ("geen_antwoord", "socket://10.0.0.7:9100")):
    bi.printer_toevoegen_adres = lambda tekst, s=_soort: (s, "")
    bi.printer_toevoegen_model = lambda uri, basis, naam, model: (_modellen_uri.append((uri, basis)), ("ok", "Q"))[1]
    kies_exec.__defaults__[0][0] = "drv:///brlaser.drv/br2300d.ppd"
    _teksten[:] = ["10.0.0.7"]
    dt = sm.PrinterToevoegen(pp, True)
    wacht()
    bugos_shell.VraagDialoog.exec = adres_exec
    dt.ander.click()
    wacht()
    bugos_shell.VraagDialoog.exec = nep_exec
bi.printer_toevoegen_adres, bi.printer_toevoegen_model = _echt_adres, _echt_model
klopt(_modellen_uri == [("ipp://10.0.0.7/ipp/print", "Printer_10_0_0_7"), ("socket://10.0.0.7:9100", "Printer_10_0_0_7")]
      and "__alle__" not in _gekozen_lijsten[-1] and len(_gekozen_lijsten[-1]) >= 6,
      f"adres: geen IPP Everywhere -> merk en model op ipp://; geen IPP -> poort 9100; zonder merk de hele lijst "
      f"({_modellen_uri})")
# Tijdens het toevoegen kun je het venster niet sluiten (het gebeurt toch).
dt = sm.PrinterToevoegen(pp, True)
wacht()
dt.zet_bezig(True)
dt.reject()
klopt(dt.result() == 0 and not dt.sluit.isEnabled(), "toevoegen: tijdens het toevoegen gaat het venster niet dicht")
dt.zet_bezig(False)
dt.reject()
# Na het toevoegen: de pagina zegt het, met 'Testpagina printen'.
_echt_exec_t = sm.PrinterToevoegen.exec
sm.PrinterToevoegen.exec = lambda self: (setattr(self, "toegevoegd", ("Q", "Kantoorprinter")), 1)[1]
pp.toevoegen()
sm.PrinterToevoegen.exec = _echt_exec_t
wacht()
klopt(pp.melding.tekst.text() == "Kantoorprinter is toegevoegd." and pp.melding.knop.text() == "Testpagina printen",
      "toevoegen: 'Kantoorprinter is toegevoegd.' met de knop 'Testpagina printen'")
# Standaardprogramma's (test 27): elf soorten (PowerPoint since 2026-12), en 'Een ander soort bestand...' in plaats
# van KDE's bestandstypes.
pg = venster.paginas["programmas"]
venster.ga_naar("programmas")
wacht()
klopt(len(pg.rijen) == 11 and list(pg.rijen)[5:10] == ["pdf", "kantoor", "rekenen", "presentaties", "zip"]
      and pg.choices["kantoor"].currentText() == "LibreOffice Writer" and pg.choices["zip"].currentText() == "Uitpakken"
      and pg.choices["presentaties"].currentText() == "LibreOffice Impress"
      and pg.ander.text() == "Een ander soort bestand…",
      f"programma's: elf soorten (ook Word, Excel, PowerPoint en zip) en 'Een ander soort bestand...' "
      f"({[(k, r.uitleg.text()) for k, r in pg.rijen.items()]})")
_keuzes_rij: list = []


def kies_rij_exec(self):
    _gekozen_lijsten.append([self.lijst.item(i).data(sm.Qt.ItemDataRole.UserRole) for i in range(self.lijst.count())])
    if not _keuzes_rij:
        return QDialog.DialogCode.Rejected
    self.gekozen = _keuzes_rij.pop(0)
    return QDialog.DialogCode.Accepted


# The app for a kind of file: the Open with chooser in 'Set default' mode (bugos_open_with), as a person uses it.
import bugos_open_with as ow  # noqa: E402


def chooser_exec(self):
    _gekozen_lijsten.append(list(self.ids))
    while _keuzes_rij and _keuzes_rij[0] == "__meer__":   # 'More apps'
        _keuzes_rij.pop(0)
        self.more_apps()
        _gekozen_lijsten.append(list(self.ids))
    if not _keuzes_rij:
        self.reject()
        return QDialog.DialogCode.Rejected
    self.lijst.setCurrentRow(next(i for i in range(self.lijst.count())
                                  if self.lijst.item(i).data(sm.Qt.ItemDataRole.UserRole) == _keuzes_rij[0]))
    _keuzes_rij.pop(0)
    self.always.click()
    return QDialog.DialogCode.Accepted


ow.ChooserDialog.exec = chooser_exec
so.KiesDialoog.exec = kies_rij_exec
_keuzes_rij[:] = ["org.kde.kate.desktop"]
pg.kies_soort("application/epub+zip")
wacht()
klopt(_gekozen_lijsten[-1] == ["org.kde.okular.desktop", "org.kde.kate.desktop"]
      and bi.standaard_voor_soort("application/epub+zip") == "org.kde.kate.desktop"
      and pg.melding.tekst.text() == "EPUB-e-boek opent voortaan met Kate (tekst).",
      f"programma's: een EPUB: de standaard eerst, dan de andere apps ervoor ({pg.melding.tekst.text()!r})")
_keuzes_rij[:] = ["__meer__", "org.mozilla.firefox.desktop"]
pg.kies_soort("application/epub+zip")
wacht()
klopt(_gekozen_lijsten[-1] == ["org.kde.kate.desktop", "org.kde.okular.desktop", "org.mozilla.firefox.desktop",
                               "org.kde.ark.desktop"]
      and bi.standaard_voor_soort("application/epub+zip") == "org.mozilla.firefox.desktop"
      and pg.melding.tekst.text() == "EPUB-e-boek opent voortaan met Firefox.",
      f"programma's: 'Meer apps' laat alle programma's zien ({_gekozen_lijsten[-1]}, {pg.melding.tekst.text()!r})")
_keuzes_rij[:] = []
pg.kies_soort("application/epub+zip")
wacht()
klopt(bi.standaard_voor_soort("application/epub+zip") == "org.mozilla.firefox.desktop", "programma's: Annuleren verandert niets")
pg.kies_soort("application/x-msi")
klopt(pg.melding.tekst.text() == "Dit soort bestand regelt BugOS zelf.", "programma's: een .msi regelt BugOS zelf")
pg.kies_soort("application/octet-stream")
klopt(pg.melding.tekst.text() == "BugOS weet niet wat voor bestand dit is.",
      "programma's: een onbekende soort: dat zeggen, niet een lijst met alles")
# De BugOS-bestandskiezer (bugos_kiezer) nagedaan: hij geeft meteen het pad, zoals na een klik op 'Openen'.
_echt_fd = sm.kiezer.kies_bestand
sm.kiezer.kies_bestand = lambda *a, **k: str(TMP / "boek.epub")
_keuzes_rij[:] = ["org.kde.okular.desktop"]
pg.ander.click()
wacht()
sm.kiezer.kies_bestand = _echt_fd
klopt(bi.standaard_voor_soort("application/epub+zip") == "org.kde.okular.desktop"
      and "opent voortaan met Okular" in pg.melding.tekst.text(),
      "programma's: de knop: een bestand kiezen, dan het programma")
bi._VB.pop("soort_apps", None)
so.KiesDialoog.exec = kies_exec

# Meldingen (test 27): per app een schakelaar; uit = 'je vindt ze nog in de lijst'.
mp = venster.paginas["meldingen"]
venster.ga_naar("meldingen")
wacht()
_sch = mp.app_schuifjes
klopt(list(_sch) == ["firefox", "org.mozilla.thunderbird", "org.telegram.desktop"] and mp.apps.isVisibleTo(mp)
      and _sch["firefox"].isChecked() and not _sch["org.telegram.desktop"].isChecked()
      and mp.apps_kop.text() == "Meldingen van apps",
      f"meldingen: drie apps met een schakelaar onder 'Meldingen van apps' ({list(_sch)})")
_tel = _sch["org.telegram.desktop"].parent()
klopt(_tel.uitleg.text() == "Uit · alleen in het meldingencentrum",
      "meldingen: een app die uit staat: 'alleen in het meldingencentrum'")
_sch["org.telegram.desktop"].click()
wacht()
klopt(("org.telegram.desktop", "Telegram", True) in bi.app_meldingen() and _tel.uitleg.isHidden(),
      "meldingen: aanzetten bewaart het en haalt de 'uit'-regel weg")
_oud_am = bi.app_meldingen
bi.app_meldingen = lambda taal="nl": []
mp.ververs()
wacht()
bi.app_meldingen = _oud_am
klopt(mp.apps.isHidden() and mp.apps_kop.isHidden() and mp.apps_uitleg.isHidden(),
      "meldingen: nog geen enkele app gaf een melding: dan geen kop en geen lege kaart")
bi._VB.pop("app_meldingen", None)
# Scannen: geen scanprogramma -> de Winkel opent meteen de pagina van Skanpage, met 'Installeren' (B-11: eerst
# zocht hij op 'Skanpage' en zei 'Niet in de BugOS-selectie', een stap extra).
_gestart: list = []
_echt_start = sm.start
sm.start = lambda *c: _gestart.append(c)
pp.scanprogramma = None
pp.scan()
klopt(_gestart == [("bugos-store", "appstream://org.kde.skanpage")],
      f"B-11: scannen zonder scanprogramma: de Winkel opent meteen Skanpage om te installeren ({_gestart})")
# B-19: Standaardprogramma's zonder enig mailprogramma: 'Geen programma gevonden' laat de Winkel zoeken naar
# mail-apps, niet de voorpagina.
_gestart.clear()
_echt_apps_voor = sm.bi.apps_voor
sm.bi.apps_voor = lambda sleutel, taal="nl": []
_apps_page = venster.paginas["programmas"]
_apps_page.toon({"mail": ("", [])})
sm.bi.apps_voor = _echt_apps_voor
_choice = _apps_page.choices["mail"]
_lines = [_choice.itemText(i) for i in range(_choice.count()) if _choice.itemText(i)]
_apps_page.picked("mail", _choice.count() - 1)
klopt(_lines == ["Nog niets gekozen", "Een app zoeken in de Winkel"] and _gestart == [("bugos-store", "--zoek", "mail")]
      and _choice.currentText() == "Nog niets gekozen",
      f"B-19: geen mailprogramma: de Winkel zoekt meteen naar mail-apps ({_lines} {_gestart})")
# With apps: they come first, 'Get an app in the Store' last (Windows: "Look for an app in the Microsoft Store").
_gestart.clear()
_now = sm.bi.standaard_app("presentaties")
_apps_page.toon({"presentaties": (_now, sm.bi.apps_voor("presentaties", "nl"))})
_choice = _apps_page.choices["presentaties"]
_lines = [_choice.itemText(i) for i in range(_choice.count()) if _choice.itemText(i)]
_apps_page.picked("presentaties", _choice.count() - 1)
sm.start = _echt_start
klopt(_lines == ["LibreOffice Impress", "Een app zoeken in de Winkel"] and _choice.currentText() == "LibreOffice Impress"
      and _choice.isEnabled() and _gestart == [("bugos-store", "--zoek", "office")],
      f"Default apps: Presentations lists Impress (chosen), then 'Get an app in the Store' for office apps ({_lines} {_gestart})")
klopt("presentaties" in venster.paginas["programmas"].rijen
      and venster.paginas["programmas"].rijen["presentaties"].titel.text() == "Presentaties (PowerPoint)",
      "Default apps: the page has a Presentations (PowerPoint) row")
klopt(set(sm.WINKEL_ZOEK) == {s[0] for s in sm.bi.SOORTEN}, "B-19: elke soort heeft een zoekwoord voor de Winkel")
_bron = (PY / "bugos_settings_meldingen.py").read_text(encoding="utf-8")
klopt("kcm_" not in _bron and "kde_instelling" not in _bron
      and sm.MeldingenPagina.kde == sm.ProgrammasPagina.kde == sm.PrintersPagina.kde == "",
      "geen KDE meer op deze drie pagina's: geen kcm_, geen kde_instelling, geen kde-attribuut (spec 2.8)")

bi._VB["printers"] = None
bi._VB.pop("gevonden", None)
klopt(not kde_open, f"nergens KDE geopend ({kde_open})")

print(f"\n{fouten} fout(en).")
sys.exit(1 if fouten else 0)
