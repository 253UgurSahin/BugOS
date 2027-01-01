#!/usr/bin/env python3
"""Test van BugOS Back-up (zonder venster): ruimte, back-up maken en terugzetten, met nep-mappen.
Er verandert niets aan je computer: thuis en de USB-schijf zijn tijdelijke mappen.

Gebruik:  python3 tools/test_backup.py   (rsync moet er zijn)
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))
TMP = Path(tempfile.mkdtemp(prefix="bugos-backup-test-"))
THUIS, SCHIJF = TMP / "thuis", TMP / "stick"
THUIS.mkdir()
SCHIJF.mkdir()
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), LC_ALL="nl_NL.UTF-8",
                  PATH="/usr/bin:/bin")  # geen xdg-user-dir nodig: dan de standaardnamen

lader = importlib.machinery.SourceFileLoader("bugos_backup", str(ROOT / "system_files" / "usr" / "bin" / "bugos-backup"))
spec = importlib.util.spec_from_loader("bugos_backup", lader)
bb = importlib.util.module_from_spec(spec)
lader.exec_module(bb)
bb.gebruikersmap = lambda xdg, standaard: THUIS / standaard  # vaste plek, wat de computer ook zegt

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def schrijf(pad: Path, inhoud: bytes) -> None:
    pad.parent.mkdir(parents=True, exist_ok=True)
    pad.write_bytes(inhoud)


# 1. ruimte: alleen wat nieuw of veranderd is, telt
schrijf(THUIS / "Documents" / "brief.txt", b"x" * 1000)
schrijf(THUIS / "Pictures" / "foto.jpg", b"y" * 5000)
mappen = bb.bron_mappen()
doel = bb.backup_doel(SCHIJF)
_, nodig, _ = bb.ruimte_genoeg(SCHIJF, mappen, doel)
klopt(nodig == 6000, "ruimte: eerste keer telt alles (6000 bytes)")
klopt(bb.zonder_venster(SCHIJF) == 0 and (doel / "Pictures" / "foto.jpg").read_bytes() == b"y" * 5000,
      "back-up: de foto staat op de schijf")
schrijf(THUIS / "Documents" / "nieuw.txt", b"z" * 300)
_, nodig, _ = bb.ruimte_genoeg(SCHIJF, mappen, doel)
klopt(nodig == 300, "ruimte: daarna alleen wat nieuw is (300 bytes), niet alles opnieuw")

# 2. een paar bestanden kunnen niet mee (rsync 23): de andere mappen gaan gewoon door
NEP = TMP / "nep-bin"
NEP.mkdir()
(NEP / "rsync").write_text('#!/usr/bin/bash\ncase "$*" in *Documents*) exit 23;; esac\nexec /usr/bin/rsync "$@"\n')
(NEP / "rsync").chmod(0o755)
os.environ["PATH"] = f"{NEP}:/usr/bin:/bin"
schrijf(THUIS / "Pictures" / "vakantie.jpg", b"v" * 10)
code = bb.zonder_venster(SCHIJF)
klopt(code == 2 and (doel / "Pictures" / "vakantie.jpg").exists(),
      "deels: Documents lukt niet helemaal, Pictures (erna) wordt toch gekopieerd, met een melding")

lader = importlib.machinery.SourceFileLoader("bugos_overstap",
                                             str(ROOT / "system_files" / "usr" / "bin" / "bugos-switch"))
spec = importlib.util.spec_from_loader("bugos_overstap", lader)
bo = importlib.util.module_from_spec(spec)
lader.exec_module(bo)
bo.gebruikersmap = lambda xdg, standaard: THUIS / "nieuw" / standaard
(THUIS / "nieuw").mkdir()
WIN = TMP / "windows-stick" / "BugOS-Overstap"
schrijf(WIN / "Documents" / "cv.docx", b"c")
schrijf(WIN / "Pictures" / "kat.jpg", b"k")
code = bo.zonder_venster(WIN)
klopt(code == 2 and (THUIS / "nieuw" / "Pictures" / "kat.jpg").exists(),
      "overstap deels: Documents lukt niet helemaal, Pictures wordt toch teruggezet")
schrijf(WIN / "Bladwijzers" / "Edge.json", json.dumps({"roots": {"bar": {"name": "Balk", "children": [
    {"type": "url", "name": "Nieuws", "url": "https://example.org/"}]}}}).encode())
schrijf(WIN / "achtergrond.jpg", b"jpg")
bo.afronden(WIN)
html1 = THUIS / "nieuw" / "Documents" / "Bladwijzers-van-Windows.html"
html1.write_text("mijn eigen aanpassing")
bo.afronden(WIN)
klopt(html1.read_text() == "mijn eigen aanpassing"
      and (THUIS / "nieuw" / "Documents" / "Bladwijzers-van-Windows (2).html").exists()
      and (THUIS / "nieuw" / "Pictures" / "Windows-achtergrond (2).jpg").exists(),
      "overstap: nog een keer doen overschrijft niets (bladwijzers en achtergrond krijgen '(2)')")
# B632: the two files that you find in Documents and Pictures have a name in your language.
import bugos_base  # noqa: E402
bugos_base.TAAL = "en"
bo.afronden(WIN)
bugos_base.TAAL = "nl"
_new = sorted(p.name for m in ("Documents", "Pictures") for p in (THUIS / "nieuw" / m).iterdir()
              if p.suffix in (".html", ".jpg") and p.name != "kat.jpg")
klopt(_new == ["Bladwijzers-van-Windows (2).html", "Bladwijzers-van-Windows.html", "Bookmarks from Windows.html",
               "Windows wallpaper.jpg", "Windows-achtergrond (2).jpg", "Windows-achtergrond.jpg"],
      f"B632: in English the bookmarks and the wallpaper of Windows have an English name ({_new})")

# Een stick van de nieuwe Windows-overstap (BugOS-Switch) en een van de oude (BugOS-Overstap,
# van voor de hernoeming): bugos-switch moet ze allebei vinden en de info lezen (A033).
NIEUW_STICK, OUD_STICK = TMP / "stick-nieuw", TMP / "stick-oud"
schrijf(NIEUW_STICK / "BugOS-Switch" / "bugos-switch.json", json.dumps({"computer": "NIEUW"}).encode())
schrijf(OUD_STICK / "BugOS-Overstap" / "bugos-overstap.json", json.dumps({"computer": "OUD"}).encode())
os.environ["BUGOS_SCHIJVEN"] = f"{NIEUW_STICK}:{OUD_STICK}"
gevonden = bo.zoek_overstap()
klopt(sorted(bo.info(m).get("computer", "") for m in gevonden) == ["NIEUW", "OUD"],
      "overstap: vindt de map van de nieuwe (BugOS-Switch) en de oude Windows-versie (BugOS-Overstap)")
del os.environ["BUGOS_SCHIJVEN"]
os.environ["PATH"] = "/usr/bin:/bin"

# 3. terugzetten na opnieuw installeren: de computer heet anders, de oude back-up moet je toch zien
oud = SCHIJF / "BugOS-Backup" / "bugie@oude-laptop"
schrijf(oud / "Documents" / "oud.txt", b"o")
lijst = bb.backups_op(SCHIJF)
klopt(lijst[0] == doel and oud in lijst, "terugzetten: eigen back-up eerst, die van een andere computer staat er ook")
leeg = TMP / "lege-stick"
schrijf(leeg / "BugOS-Backup" / "bugie@oude-laptop" / "Music" / "lied.mp3", b"m")
klopt(bb.backups_op(leeg) == [leeg / "BugOS-Backup" / "bugie@oude-laptop"],
      "terugzetten: alleen een back-up van een andere computer, die wordt gevonden")
klopt(bb.backups_op(TMP / "bestaat-niet") == [], "terugzetten: schijf zonder back-up, geen fout")

# 4. links gaan mee, en elke map komt terug in de echte map (ook als die in een andere taal heet)
(THUIS / "Documents" / "snelkoppeling").symlink_to("brief.txt")
klopt(bb.zonder_venster(SCHIJF) == 0 and (doel / "Documents" / "snelkoppeling").is_symlink(),
      "back-up: een snelkoppeling (symlink) gaat mee")
klopt(json.loads((doel / bb.LIJSTJE).read_text()).get("PICTURES") == "Pictures",
      "back-up: lijstje met welke map welke soort is")
nl = TMP / "nl-stick" / "BugOS-Backup" / "bugie@oud"
schrijf(nl / "Afbeeldingen" / "kat.jpg", b"k")
schrijf(nl / "Eigen map" / "x.txt", b"x")
(nl / bb.LIJSTJE).write_text(json.dumps({"PICTURES": "Afbeeldingen"}))
naar = {Path(c[-2].rstrip("/")).name: c[-1].rstrip("/") for c in bb.terug_opdrachten(nl, THUIS)}
klopt(naar == {"Afbeeldingen": str(THUIS / "Pictures"), "Eigen map": str(THUIS / "Eigen map")},
      "terugzetten: 'Afbeeldingen' gaat naar de afbeeldingenmap van deze computer, een eigen map naar thuis")
oud_stijl = TMP / "oude-stick"
schrijf(oud_stijl / "Music" / "lied.mp3", b"m")
klopt([c[-1].rstrip("/") for c in bb.terug_opdrachten(oud_stijl, THUIS)] == [str(THUIS / "Music")],
      "terugzetten: een back-up zonder lijstje werkt ook (Engelse namen)")

# U078/U079: een stick die eruit is (rsync geeft dan ook 23) en een volle schijf zijn geen "een paar bestanden".
import subprocess  # noqa: E402

_weg = TMP / "stick-eruit" / "Documents"
_naar = TMP / "ergens"
_naar.mkdir()
_r = subprocess.run(["rsync", "-a", f"{_weg}/", f"{_naar}/"], capture_output=True, text=True)
for _mod, _naam in ((bb, "Back-up"), (bo, "Overstap")):
    klopt(_r.returncode == 23 and _mod.uitslag(_r.returncode, ["rsync", "-a", f"{_weg}/", f"{_naar}/"], _r.stderr) == "weg",
          f"U078: {_naam}: bronmap weg (stick eruit) geeft geen 'een paar bestanden konden niet mee'")
    _bron = THUIS
    klopt(_mod.uitslag(11, ["rsync", f"{_bron}/", f"{_naar}/"], "rsync: write failed: No space left on device (28)")
          == "vol" and _mod.uitslag(23, ["rsync", f"{_bron}/", f"{_naar}/"]) == "deels"
          and _mod.uitslag(24, ["rsync", f"{_bron}/", f"{_naar}/"]) == "goed"
          and _mod.uitslag(12, ["rsync", f"{_bron}/", f"{_naar}/"]) == "fout",
          f"U079: {_naam}: een volle schijf heet 'vol', 23 met de bron er nog is 'deels'")

# U409: een stick die alleen gelezen kan worden: rsync geeft 23, maar er ging niets mee (geen 'een paar bestanden').
klopt(bb.uitslag(23, ["rsync", f"{THUIS}/", f"{_naar}/"],
                 'rsync: [receiver] mkstemp "/run/media/x/BugOS-backup/Documents/.a.txt.Xy" failed: Read-only file system (30)')
      == "alleen-lezen" and "ALLEEN_LEZEN if soort" in (ROOT / "system_files/usr/bin/bugos-backup").read_text(),
      "U409: een schijf die alleen gelezen kan worden is geen 'deels', en krijgt een eigen melding")
# U410: de datum bewaren lukt niet (computer vol): geen fout naar boven (het venster bleef dan op 'Niet uittrekken').
_log_oud = bb.LOG
bb.LOG = TMP / "log-is-een-map"
bb.LOG.mkdir()
try:
    bb.onthoud(TMP)
    _u410 = True
except OSError:
    _u410 = False
bb.LOG = _log_oud
klopt(_u410, "U410: lukt het bewaren van de back-updatum niet, dan gaat de back-up toch netjes verder")

# U434: een back-up van een ander account (gedeelde familiestick): de vraag noemt hem en waarschuwt.
_ik = __import__("getpass").getuser()
_v434 = bb.terug_vraag(Path(f"/stick/BugOS-Backup/papa@bugos"))
_eigen434 = bb.terug_vraag(Path(f"/stick/BugOS-Backup/{_ik}@bugos"))
# D-12: de vraag noemt de back-up met een gewone naam ('Back-up van Papa ...'), de waarschuwing de accountnaam.
klopt("Papa" in _v434 and "'papa'" in _v434 and "\n\n" not in _eigen434,
      "U434: terugzetten van andermans back-up: met naam en een waarschuwing (that you always choose: see the window, below)")

# U442: een mapnaam als '<h1>x' op de stick wordt in de vraag geen opmaak, en de zinnen zijn te vertalen.
from PySide6.QtGui import QTextDocument as _QTD442
_d442 = _QTD442()
_d442.setHtml(bb.platte_tip(bb.terug_vraag(Path("/stick/BugOS-Backup/<h1>papa@bugos"))))   # (as the question shows it)
klopt("<h1>papa" in _d442.toPlainText() and 't("De bestanden uit \'{naam}\'' in
      (ROOT / "system_files/usr/bin/bugos-backup").read_text(),
      f"U442: de naam van de back-up wordt letterlijk getoond, en de vraag is te vertalen ({_d442.toPlainText()[:60]!r})")

# U444: 'laatste back-up' telt kalenderdagen (gisteren 23:59 is 'gisteren'), en een tijd in de toekomst is 'vandaag'.
import datetime as _dt444
_log444 = bb.LOG
bb.LOG = TMP / "backup444.json"
_gister = _dt444.datetime.combine(_dt444.date.today() - _dt444.timedelta(days=1), _dt444.time(23, 59))
bb.LOG.write_text(json.dumps({"schijf": "/x", "tijd": int(_gister.timestamp())}))
_a444 = bb.laatste_backup()
bb.LOG.write_text(json.dumps({"schijf": "/x", "tijd": int(__import__("time").time()) + 7200}))
_b444 = bb.laatste_backup()
bb.LOG = _log444
klopt(("gisteren" in _a444 or "yesterday" in _a444) and ("vandaag" in _b444 or "today" in _b444),
      f"U444: 'laatste back-up' in kalenderdagen, nooit negatief ({_a444!r}, {_b444!r})")

# U097: het lijstje op de stick bepaalt niet welke opdracht er draait: alleen de vaste soorten tellen.
_gevraagd: list = []
_echt_run = bb.subprocess.run
bb.subprocess.run = lambda cmd, *a, **k: (_gevraagd.append(cmd), _echt_run(["true"], *a, **k))[1] \
    if cmd and cmd[0] == "xdg-user-dir" else _echt_run(cmd, *a, **k)
_stick = TMP / "vreemde-stick"
(_stick / "Fotos").mkdir(parents=True)
(_stick / ".config").mkdir()
(_stick / bb.LIJSTJE).write_text(json.dumps({"ONBEKEND x": "Fotos", "PICTURES": "../weg"}))
_opdr = bb.terug_opdrachten(_stick, THUIS)
(_stick / bb.LIJSTJE).write_text("[1, 2]")
_lijst_ok = isinstance(bb.terug_opdrachten(_stick, THUIS), list)
bb.subprocess.run = _echt_run
klopt(all(c[1] in {x for x, _s in bb.MAPPEN} for c in _gevraagd) and _lijst_ok
      and not any(".config" in " ".join(o) for o in _opdr),
      f"U097: terugzetten vraagt xdg-user-dir alleen naar vaste soorten, slaat verborgen mappen over ({_gevraagd})")

# U211: de back-upmap kan niet gemaakt worden (stick eruit, alleen-lezen): een fout, niet eeuwig 'controleren'.
_bestand = TMP / "geen-map"
_bestand.write_text("x")
_oud_doel = bb.backup_doel
bb.backup_doel = lambda schijf: _bestand / "BugOS-Backup" / "x"
try:
    _code = bb.zonder_venster(TMP)
except OSError:
    _code = "uitzondering"
bb.backup_doel = _oud_doel
klopt(_code == 1, f"U211: de back-upmap kan niet gemaakt worden: een nette fout ({_code})")

# U226: een tweede schijf of de Windows-schijf ín de computer is geen back-upplek (en wordt niet vooraf gekozen).
import bugos_drives as _bd  # noqa: E402

_oud_sch = _bd.schijven
_bd.schijven = lambda *a: [_bd.Schijf(apparaat="/dev/sda2", naam="DATA", soort="intern", station="/dev/sda",
                                      wortel="/run/media/x/DATA"),
                           _bd.Schijf(apparaat="/dev/sdb1", naam="Stick", soort="stick", station="/dev/sdb",
                                      wortel="/run/media/x/Stick")]
_over = bb.zonder_interne([Path("/run/media/x/DATA"), Path("/run/media/x/Stick")], bb.interne_plekken())
_bd.schijven = _oud_sch
klopt(_over == [Path("/run/media/x/Stick")], f"U226: Back-up biedt alleen schijven aan die je eruit haalt ({_over})")
# U231: een oude back-up op een schijf in de computer kun je nog wel terugzetten (maar daar geen nieuwe maken).
_binnen = TMP / "binnen"
(_binnen / "BugOS-Backup" / "x@oud").mkdir(parents=True)
(_binnen / "BugOS-Backup" / "x@oud" / "Documents").mkdir()
_over2 = bb.zonder_interne([_binnen, Path("/run/media/x/Stick")], {str(_binnen)})
bb.LAATSTE_INTERNE.clear()
bb.LAATSTE_INTERNE.add(str(_binnen))
klopt(_over2 == [_binnen, Path("/run/media/x/Stick")] and bb.alleen_terugzetten(_binnen)
      and not bb.alleen_terugzetten(Path("/run/media/x/Stick")),
      f"U231: een oude back-up op een schijf in de computer kun je terugzetten, maar je maakt er geen nieuwe op ({_over2})")
bb.LAATSTE_INTERNE.clear()

# U228: de back-upmap heet naar de vaste computernaam, niet naar wat het netwerk de computer noemt.
import re as _re228  # noqa: E402
import socket as _so  # noqa: E402

_oud_h, _oud_gh = bb.HOSTNAAM, _so.gethostname
_so.gethostname = lambda: "dhcp-10-1-2-3.school.lan"
bb.HOSTNAAM = TMP / "hostname"
bb.HOSTNAAM.write_text("thuis-pc\n")
_d1 = bb.backup_doel(TMP / "lege-schijf").name   # (a drive without a backup: B168 finds an own folder by its id)
bb.HOSTNAAM = TMP / "geen-hostname"
import bugos_hardware as _hw  # noqa: E402
_oud_model, _hw.computer_model = _hw.computer_model, lambda: ""
_d2 = bb.backup_doel(TMP / "lege-schijf").name
_hw.computer_model = _oud_model
bb.HOSTNAAM, _so.gethostname = _oud_h, _oud_gh
klopt(_re228.fullmatch(r".+@thuis-pc(-[0-9a-f]{8})?", _d1) and _re228.fullmatch(r".+@bugos(-[0-9a-f]{8})?", _d2),
      f"U228: de back-upmap wisselt niet van naam op een ander netwerk ({_d1}, {_d2})")

# U371: terugzetten: heeft de back-up een map met dezelfde naam als een (nieuwer) bestand op de computer, dan blijft dat
# bestand bewaard (met een naam erachter) in plaats van te verdwijnen.
import subprocess as _sp3  # noqa: E402

_bk, _th = TMP / "terug-bk", TMP / "terug-thuis"
(_bk / "Belasting").mkdir(parents=True)
(_bk / "Belasting" / "a.txt").write_text("oud")
_th.mkdir()
(_th / "Belasting").write_text("mijn nieuwe bestand")
_r = _sp3.run(bb.rsync_terug(_bk, _th), capture_output=True, text=True)
_bewaard = [str(p.relative_to(_th)) for p in _th.rglob("*")]
_kopie = [p for p in _th.rglob("Belasting") if p.is_file()]
klopt(_r.returncode == 0 and _kopie and _kopie[0].read_text() == "mijn nieuwe bestand",
      f"U371: terugzetten laat geen bestand van je computer verdwijnen (een map met dezelfde naam) ({_bewaard})")

import re as _re  # noqa: E402

klopt(any(_re.search(r"--backup-dir=.*\d{4}-\d{2}-\d{2} \d{2}\.\d{2}\.\d{2}$", a) for a in bb.rsync_terug(_bk, _th)),
      "U381: de map voor vervangen bestanden heeft ook de tijd: twee keer terugzetten op één dag overschrijft niets")

# D-11: op Fedora is /media een koppeling naar run/media. Dezelfde schijf stond er dan twee keer in (als
# /run/media/test/USBSTICK, 'zit in de computer: alleen terugzetten', en als /media/test/USBSTICK, 'heeft al een
# back-up', waarop je dan wél een back-up kon maken). Na te bootsen met een tijdelijke map en een koppeling.
_ik = __import__("getpass").getuser()
_wortel = TMP / "d11"
(_wortel / "run" / "media" / _ik / "USBSTICK").mkdir(parents=True)
(_wortel / "media").symlink_to("run/media")
_gevonden = bb.schijven_in((_wortel / "run" / "media" / _ik, _wortel / "media" / _ik, _wortel / "media"),
                           is_koppel=lambda p: p.name == "USBSTICK")
klopt(_gevonden == [_wortel / "run" / "media" / _ik / "USBSTICK"],
      f"D-11: een schijf staat er één keer in, ook via de koppeling /media -> run/media ({_gevonden})")
_intern = str(_wortel / "run" / "media" / _ik / "USBSTICK")
_via_media = _wortel / "media" / _ik / "USBSTICK"
bb.LAATSTE_INTERNE.clear()
bb.LAATSTE_INTERNE.add(_intern)
klopt(bb.zonder_interne([_via_media], {_intern}) == [] and bb.alleen_terugzetten(_via_media),
      "D-11: dezelfde schijf in de computer via /media is ook 'in de computer' (geen back-up erop maken)")
bb.LAATSTE_INTERNE.clear()

# D-12: een gewone naam voor de back-up in plaats van 'test@bugos', met de dag en de tijd van de laatste back-up.
import time as _tijd12  # noqa: E402

_jaar = _tijd12.localtime().tm_year
_stip = _tijd12.mktime((_jaar, 11, 16, 13, 20, 0, 0, 0, -1))
_bk12 = TMP / "stick12" / "BugOS-Backup"
_eigen12 = _bk12 / f"{_ik}@{bb.computernaam()}"
_papa12 = _bk12 / "papa@oude-laptop"
for _b in (_eigen12, _papa12):
    (_b / "Documents" / "sub").mkdir(parents=True)
    # With this computer's id in the list, our own folder is ours whatever the date is: 16 November of this year lies
    # in the future for most of the year, and a folder written after your last backup otherwise counts as another's.
    (_b / bb.LIJSTJE).write_text(json.dumps({"DOCUMENTS": "Documents", "computer": bb.computer_id()}))
    os.utime(_b / bb.LIJSTJE, (_stip, _stip))
_n_eigen, _n_papa = bb.mooie_naam(_eigen12), bb.mooie_naam(_papa12)
_vraag12 = bb.terug_vraag(_eigen12)
klopt(_n_eigen.startswith(("Back-up van ", "Backup of ")) and _n_eigen.endswith(("16 november 13:20", "16 November 13:20"))
      and "@" not in _n_eigen and " op " not in _n_eigen and " on " not in _n_eigen,
      f"D-12: de back-up heet gewoon 'Back-up van <naam>, 16 november 13:20' ({_n_eigen!r})")
klopt(("Papa op oude-laptop" in _n_papa or "Papa on oude-laptop" in _n_papa) and "@" not in _n_papa,
      f"D-12: een back-up van een ander account of een andere computer zegt van wie en welke computer ({_n_papa!r})")
klopt(_n_eigen in _vraag12 and f"'{_eigen12.name}'" not in _vraag12,
      f"D-12: de vraag voor het terugzetten noemt de gewone naam, niet '{_eigen12.name}' ({_vraag12[:70]!r})")

# D-12: één bestand of map terugzetten, op dezelfde plek in je eigen map, nooit iets overschrijven ('naam (2)').
(_eigen12 / "Documents" / "sub" / "brief.txt").write_text("uit de back-up")
(_eigen12 / "Documents" / "los.txt").write_text("los")
schrijf(THUIS / "Documents" / "sub" / "brief.txt", b"mijn nieuwe versie")
_doel_b = bb.een_terug_doel(_eigen12, _eigen12 / "Documents" / "sub" / "brief.txt", THUIS)
_doel_m = bb.een_terug_doel(_eigen12, _eigen12 / "Documents" / "sub", THUIS)
_doel_l = bb.een_terug_doel(_eigen12, _eigen12 / "Documents" / "los.txt", THUIS)
klopt(_doel_b == THUIS / "Documents" / "sub" / "brief (2).txt" and _doel_m == THUIS / "Documents" / "sub (2)"
      and _doel_l == THUIS / "Documents" / "los.txt",
      f"D-12: één ding komt op dezelfde plek terug; staat daar al iets, dan als 'naam (2)' ({_doel_b}, {_doel_m})")
_r1 = _sp3.run(bb.een_terug_opdracht(_eigen12 / "Documents" / "sub" / "brief.txt", _doel_b), capture_output=True)
_r2 = _sp3.run(bb.een_terug_opdracht(_eigen12 / "Documents" / "sub", _doel_m), capture_output=True)
klopt(_r1.returncode == 0 and _r2.returncode == 0 and _doel_b.read_text() == "uit de back-up"
      and (THUIS / "Documents" / "sub" / "brief.txt").read_text() == "mijn nieuwe versie"
      and (_doel_m / "brief.txt").read_text() == "uit de back-up",
      "D-12: het bestand en de map staan terug, en je eigen nieuwere bestand is niet overschreven")
(_eigen12 / "Documents" / "naar-buiten").symlink_to(TMP)
klopt(bb.een_terug_doel(_eigen12, _eigen12, THUIS) is None
      and bb.een_terug_doel(_eigen12, _eigen12 / bb.LIJSTJE, THUIS) is None
      and bb.een_terug_doel(_eigen12, TMP / "thuis", THUIS) is None
      and bb.een_terug_doel(_eigen12, _eigen12 / "Documents" / "naar-buiten", THUIS) is None,
      "D-12: alleen wat echt in een map van de back-up staat (niet de back-up zelf, het lijstje of iets daarbuiten)")
(_eigen12 / "Documents" / "naar-buiten").unlink()
# B180: a link in the backup comes back under its own name. It got the name of the file it points to, so it pointed to itself.
(_eigen12 / "Documents" / "invoice.txt").write_text("the invoice")
(_eigen12 / "Documents" / "latest").symlink_to("invoice.txt")
for _ding in ("latest", "invoice.txt"):
    _doel = bb.een_terug_doel(_eigen12, _eigen12 / "Documents" / _ding, THUIS)
    _sp3.run(bb.een_terug_opdracht(_eigen12 / "Documents" / _ding, _doel), capture_output=True)
_back = {n: (THUIS / "Documents" / n) for n in ("latest", "invoice.txt", "invoice (2).txt")}
klopt(_back["latest"].is_symlink() and not _back["invoice.txt"].is_symlink() and _back["latest"].read_text() == "the invoice"
      and not _back["invoice (2).txt"].exists(),
      f"B180: a link comes back as itself, and the file it points to under its own name ({ {n: p.exists() for n, p in _back.items()} })")
for _p in [*_back.values(), _eigen12 / "Documents" / "latest", _eigen12 / "Documents" / "invoice.txt"]:
    _p.unlink(missing_ok=True)
# B186: exFAT does not remember which files are programs and shows every file as one (0755), also the list that the backup
# wrote itself. Nothing that comes back from such a drive is a program; from another drive a script stays a script.
_drive = TMP / "drive186" / "BugOS-Backup" / "somebody@elsewhere"
(_drive / "Documents" / "Work").mkdir(parents=True)
for _n in ("todo186.txt", "tool186.sh", "Work/plan186.txt"):
    (_drive / "Documents" / _n).write_text("x")
bb.schrijf_lijstje(_drive)


def _programs_back(drive_modes: dict[str, int], list_mode: int) -> dict[str, bool]:
    """Which files are a program in your own folder, after restoring everything, one folder and one file."""
    for n, m in drive_modes.items():
        (_drive / "Documents" / n).chmod(m)
    (_drive / bb.LIJSTJE).chmod(list_mode)
    home = Path(tempfile.mkdtemp(dir=TMP))
    jobs = [bb.rsync_terug(_drive / "Documents", home / "all"), bb.een_terug_opdracht(_drive / "Documents" / "Work", home / "one"),
            bb.een_terug_opdracht(_drive / "Documents" / "tool186.sh", home / "tool186.sh")]
    for job in jobs:
        _sp3.run(job, capture_output=True, check=True)
    return {str(p.relative_to(home)): bool(p.stat().st_mode & 0o111) for p in sorted(home.rglob("*")) if p.is_file()}


_r = _programs_back({"todo186.txt": 0o755, "tool186.sh": 0o755, "Work/plan186.txt": 0o755}, 0o755)
klopt(len(_r) == 5 and not any(_r.values()), f"B186: back from an exFAT drive: no file is a program ({_r})")
_r = _programs_back({"todo186.txt": 0o644, "tool186.sh": 0o755, "Work/plan186.txt": 0o644}, 0o644)
klopt(len(_r) == 5 and [n for n, program in _r.items() if program] == ["all/tool186.sh", "tool186.sh"],
      f"B186: back from a drive that remembers it: a script stays a script, a text a text ({_r})")

# D-12: het kiesvenster toont de back-up als boom (zonder het lijstje van BugOS) en geeft het gekozen ding terug.
from PySide6.QtCore import QTimer as _QT12  # noqa: E402
from PySide6.QtWidgets import QApplication as _QA12  # noqa: E402

_app12 = _QA12.instance() or _QA12([])
_zag12: dict = {}


def _kies_auto(poging: int = 0) -> None:
    """Wacht tot het venstertje er is en de map geladen is (dat gebeurt op de achtergrond), en kies dan."""
    dlg = _QA12.activeModalWidget()
    if dlg is None or not hasattr(dlg, "boom"):
        if poging < 200:
            _QT12.singleShot(50, lambda: _kies_auto(poging + 1))
        return
    wortel = dlg.boom.rootIndex()
    namen = sorted(dlg.model.index(r, 0, wortel).data() for r in range(dlg.model.rowCount(wortel)))
    if namen != ["Documents"] and poging < 200:
        _QT12.singleShot(50, lambda: _kies_auto(poging + 1))
        return
    _zag12["namen"] = namen
    if not dlg.kies.isEnabled() and poging < 200:
        dlg.model.choose(_eigen12 / "Documents" / "los.txt")
        _QT12.singleShot(50, lambda: _kies_auto(poging + 1))
        return
    dlg.kies.click()


_QT12.singleShot(0, _kies_auto)
_QT12.singleShot(15000, lambda: _QA12.activeModalWidget() and _QA12.activeModalWidget().reject())
_gekozen12 = bb.kies_in_backup(None, _eigen12)
klopt(_zag12.get("namen") == ["Documents"] and _gekozen12 == _eigen12 / "Documents" / "los.txt",
      f"D-12: 'Eén bestand of map terugzetten' kiest in de back-up, zonder het lijstje van BugOS ({_zag12}, {_gekozen12})")
_bron = (ROOT / "system_files/usr/bin/bugos-backup").read_text(encoding="utf-8")
klopt('t("Eén bestand of map terugzetten"' in _bron and "self.een_terug.clicked.connect(self.zet_een_terug)" in _bron,
      "D-12: het venster heeft de knop 'Eén bestand of map terugzetten'")
_app12.processEvents()   # het venstertje echt opruimen (deleteLater) voor het einde

# B008: een nieuwe, lege stick (nog geen bestandssysteem) ging niet open en bleef onzichtbaar. Back-up moet hem
# nu herkennen om klaar te maken; een lege schijf ín de computer niet (die hoort niet bij een back-up, U226).
import bugos_drives as _bd8  # noqa: E402

_lsblk8 = [
    {"name": "sdb", "kname": "sdb", "path": "/dev/sdb", "type": "disk", "size": 16 * 10**9, "fstype": None,
     "rm": True, "hotplug": True, "tran": "usb", "children": None},
    {"name": "sdc", "kname": "sdc", "path": "/dev/sdc", "type": "disk", "size": 500 * 10**9, "fstype": None,
     "rm": False, "hotplug": False, "tran": "sata", "children": None},
]
_nieuw8 = bb.nieuwe_sticks(_bd8.schijven(_lsblk8))
klopt(len(_nieuw8) == 1 and _nieuw8[0].station == "/dev/sdb" and _nieuw8[0].nieuw,
      f"B008: een lege USB-stick wordt gezien (om klaar te maken), een lege schijf in de computer niet "
      f"({[s.station for s in _nieuw8]})")
klopt(bb.nieuwe_sticks(None) == [] and bb.interne_plekken([]) == set(),
      "B008: zonder lsblk (None) of zonder schijven: geen lege sticks en geen interne plekken")
_stap8 = _bd8.klaarmaak_stappen(_nieuw8[0], "Back-up") if _nieuw8 else []
klopt(len(_stap8) == 3 and any("exfat" in a for a in _stap8[1]) and _stap8[2] == ["udisksctl", "mount", "-b", "/dev/sdb1"],
      "B008: klaarmaken = indelen, één stuk exFAT (werkt ook op Windows en Mac) en dat stuk openen")
klopt(all(len(n) <= _bd8.MAX_NAAM["exfat"] for n in bb.BACKUP_NAAM),
      f"B008: de naam voor de klaargemaakte stick past in exFAT (hoogstens {_bd8.MAX_NAAM['exfat']} tekens)")
klopt("self.klaarmaak.clicked.connect(self.klik_bijzonder)" in _bron
      and "stappen.insert(eerste_wis, lambda: zelfde_stick(station, voor))" in _bron,
      "B008: het venster heeft de knop 'Klaarmaken' en kijkt vlak voor het wissen of het nog dezelfde stick is")

# Leegmaken (na akkoord): welke sticks biedt Back-up aan om te wissen, en welke nooit?
_schrijfbaar = TMP / "schrijfbare-stick"
_schrijfbaar.mkdir()


def _stick(naam: str, delen: list, **extra) -> dict:
    """Een regel van lsblk voor een USB-stick van 16 GB met deze stukken."""
    return {"name": naam, "kname": naam, "path": f"/dev/{naam}", "type": "disk", "size": 16 * 10**9, "fstype": None,
            "rm": True, "hotplug": True, "tran": "usb", "model": "Stick", "ptuuid": f"id-{naam}",
            "children": delen, **extra}


def _deel(naam: str, fs: str | None, plek: str | None = None, label: str = "") -> dict:
    return {"name": naam, "kname": naam, "path": f"/dev/{naam}", "type": "part", "size": 16 * 10**9 - 2**20,
            "fstype": fs, "fssize": 16 * 10**9 - 2**20, "fsavail": 10**9, "label": label,
            "mountpoints": [plek] if plek else [None]}


_ruw_w = [
    _stick("sdb", None),                                                   # leeg: klaarmaken
    _stick("sdc", [_deel("sdc1", "iso9660", "/bestaat/niet/BUGOS", "BUGOS")]),  # open, alleen-lezen
    _stick("sdd", [_deel("sdd1", None)]),                                  # onleesbaar (geen bekend bestandssysteem)
    _stick("sde", [_deel("sde1", "exfat", str(_schrijfbaar), "GOED")]),    # gewoon bruikbaar: niets aanbieden
    _stick("sdf", [_deel("sdf1", "crypto_LUKS")]),                         # op slot: eerst het wachtwoord
    _stick("sdg", [_deel("sdg1", None)]),                                  # het systeem gebruikt hem (fstab)
    _stick("sdh", [_deel("sdh1", "ext4", "/run/initramfs/live")]),         # BugOS draait ervan (live-stick)
    {**_stick("sda", [_deel("sda1", None)]), "rm": False, "hotplug": False, "tran": "sata"},   # in de computer
]
_lijst_w = _bd8.schijven(_ruw_w)
_zicht: dict = {}
_eerste = bb.bijzondere_sticks(_ruw_w, _lijst_w, {"sdg"}, _zicht)
_tweede = bb.bijzondere_sticks(_ruw_w, _lijst_w, {"sdg"}, _zicht)
klopt([(b.soort, b.station) for b in _eerste] == [("leeg", "/dev/sdb")],
      f"leegmaken: de eerste keer alleen de lege stick; 'onleesbaar' flitst niet bij een stick die net opengaat "
      f"({[(b.soort, b.station) for b in _eerste]})")
klopt(sorted((b.soort, b.station) for b in _tweede) ==
      [("alleen-lezen", "/dev/sdc"), ("leeg", "/dev/sdb"), ("onleesbaar", "/dev/sdd")],
      f"leegmaken: daarna ook de alleen-lezen- en de onleesbare stick, nooit een bruikbare, versleutelde, "
      f"gebruikte, live- of interne schijf ({sorted((b.soort, b.station) for b in _tweede)})")
bb.bijzondere_sticks([_stick("sdb", None)], _bd8.schijven([_stick("sdb", None)]), set(), _zicht)
klopt(_zicht == {}, f"leegmaken: een stick die eruit is, telt de volgende keer weer vanaf nul ({_zicht})")
_ro = next(b for b in _tweede if b.soort == "alleen-lezen")
_st_w = bb.wis_stappen(_ro.station, _ro.delen, "Back-up")
klopt(_st_w[0] == ["udisksctl", "unmount", "-b", "/dev/sdc1"] and len(_st_w) == 4
      and any("'dos'" in a for a in _st_w[1]) and _st_w[1][_st_w[1].index("--object-path") + 1].endswith("/sdc")
      and _st_w[3] == ["udisksctl", "mount", "-b", "/dev/sdc1"],
      "leegmaken: eerst dicht, dan de hele stick opnieuw indelen (exFAT) en openen")
_st_4t = bb.wis_stappen("/dev/sdc", [], "Back-up", 4_000_787_030_016)
klopt("'gpt'" in _st_4t[0] and "wis_stappen(station, delen, naam, " in _bron,
      f"B085: a backup drive of 4 TB gets GPT: the old table stops at 2.2 TB ({_st_4t[0][-2]})")
_gek = bb.gekozen_stick(_schrijfbaar, _lijst_w)
klopt(_gek is not None and _gek.station == "/dev/sde" and bb.gekozen_stick(TMP / "thuis", _lijst_w) is None,
      "leegmaken: 'Deze stick leegmaken' hoort bij de gekozen stick, niet bij een gewone map")
_echte_lsblk, _echt_in_gebruik = _bd8.lees_lsblk, bb.in_gebruik
_bd8.lees_lsblk = lambda: _ruw_w
# Een vast lijstje: de computer (of container) waarop de test draait, heeft zelf ook een sdc of sdd in gebruik.
bb.in_gebruik = lambda: {"sdg"}
_id_c = bb.station_id(_ruw_w[1])
klopt(bb.zelfde_stick("/dev/sdc", _id_c, mag_open=True) and not bb.zelfde_stick("/dev/sdc", _id_c)
      and not bb.zelfde_stick("/dev/sdc", ("/dev/sdc", 32 * 10**9, "Ander", "x"), mag_open=True)
      and not bb.zelfde_stick("/dev/sda", bb.station_id(_ruw_w[-1]), mag_open=True)
      and bb.zelfde_stick("/dev/sdd", bb.station_id(_ruw_w[2])),
      "leegmaken: vlak voor het wissen: dezelfde stick, niets meer open, geen andere stick op die plek, "
      "nooit een schijf in de computer")
_twin = dict(_ruw_w[1], serial="4C5300BB"), dict(_ruw_w[1], **{"disk-seq": 8})
klopt(not any(bb.zelfde_stick("/dev/sdc", bb.station_id(_st_t), mag_open=True) for _st_t in _twin),
      "B093: its twin (the same size and brand, another serial number) or an exact copy is not the same stick")
klopt(not bb.zelfde_stick("/dev/sdg", bb.station_id(_ruw_w[5]), mag_open=True),
      "leegmaken: nooit een stick die het systeem zelf gebruikt (fstab, swap, BugOS draait ervan)")
_bd8.lees_lsblk, bb.in_gebruik = _echte_lsblk, _echt_in_gebruik

# B168: no BugOS computer gets a name of its own when you install it, so they are all 'bugos'. Two computers of one person
# then wrote to one folder on the same drive, and the last one won. Each computer has a folder of its own now.
import bugos_base as _base168  # noqa: E402
import bugos_hardware as _hw168  # noqa: E402

_was168 = bb.gebruikersmap, bb.LOG, bb.HOSTNAAM, _hw168.computer_model
bb.HOSTNAAM = TMP / "no-hostname"
_hw168.computer_model = lambda: ""


def _computer(name: str, machine: str) -> Path:
    """From here on this is another computer: its own home, machine id and list of backups. Gives its Documents."""
    home = THUIS / "b168" / name
    (home / "Documents").mkdir(parents=True, exist_ok=True)
    (home / "machine-id").write_text(machine + "\n")
    _base168.MACHINE_ID = home / "machine-id"
    bb.LOG = home / "backup.json"
    bb.gebruikersmap = lambda xdg, standard: home / standard
    return home / "Documents"


_DESKTOP, _LAPTOP = "1f" * 16, "2e" * 16
_stick168 = TMP / "stick168"
_stick168.mkdir()
(_computer("desktop", _DESKTOP) / "budget.txt").write_text("desktop: two years of accounts")
_codes = [bb.zonder_venster(_stick168)]
_a168 = bb.backup_doel(_stick168)
(_computer("laptop", _LAPTOP) / "budget.txt").write_text("laptop: shopping list")
_codes.append(bb.zonder_venster(_stick168))
_b168 = bb.backup_doel(_stick168)
_texts = sorted(p.read_text() for p in _stick168.rglob("budget.txt"))
klopt(_codes == [0, 0] and _texts == ["desktop: two years of accounts", "laptop: shopping list"],
      f"B168: two computers on one drive: the files of both are kept ({_texts})")
klopt(_a168 != _b168 and not any(m[:6] in p.name for m in (_DESKTOP, _LAPTOP) for p in (_a168, _b168)),
      f"B168: each computer has its own folder, and the machine id itself is not in the name ({_a168.name}, {_b168.name})")
bb.HOSTNAAM = TMP / "new-hostname"
bb.HOSTNAAM.write_text("study\n")
klopt(bb.backup_doel(_stick168) == _b168, f"B168: another name for the computer goes on in the same folder "
      f"({bb.backup_doel(_stick168).name})")
bb.HOSTNAAM = TMP / "no-hostname"

# A person has to recognise them: a computer without a name of its own is called after its model.
_hw168.computer_model = lambda: 'HP "Pavilion" x360/14'
_named = bb.backup_doel(TMP / "stick168-new")
klopt("@HP-Pavilion-x360-14-" in _named.name, f"B168: a computer that has no name gets its model in the folder name ({_named.name})")
_hw168.computer_model = lambda: ""

# The folder from before (<user>@bugos), with two computers that both used it.
_old_stick = TMP / "stick168-old"
_old = _old_stick / "BugOS-Backup" / f"{_ik}@bugos"
_docs = _computer("desktop", _DESKTOP)
schrijf(_old / "Documents" / "thrown-away.txt", b"only in the backup")
shutil.copy2(_docs / "budget.txt", _old / "Documents" / "budget.txt")
schrijf(_old / bb.LIJSTJE, json.dumps({"DOCUMENTS": "Documents"}).encode())
_mine = bb.backup_doel(_old_stick)
_again = bb.ruimte_genoeg(_old_stick, bb.bron_mappen(), _mine)[1]
klopt(_mine == _old and _again == 0,
      f"B168: a computer that made backups before goes on in its old folder, and copies nothing twice ({_mine.name}, {_again} bytes)")
klopt(bb.zonder_venster(_old_stick) == 0, "B168: a backup in the old folder works")
_computer("laptop", _LAPTOP)
klopt(bb.zonder_venster(_old_stick) == 0 and (_old / "Documents" / "budget.txt").read_text() == "desktop: two years of accounts"
      and (bb.backup_doel(_old_stick) / "Documents" / "budget.txt").read_text() == "laptop: shopping list",
      f"B168: the second computer that used the old folder no longer writes in it ({bb.backup_doel(_old_stick).name})")
_list = bb.backups_op(_old_stick)
_names = [bb.mooie_naam(p) for p in _list]
klopt(_list == [bb.backup_doel(_old_stick), _old] and "bugos" not in _names[0]
      and _names[1].split(",")[0].endswith((" op bugos", " on bugos")),
      f"B168: the second computer can still restore from the old folder, and sees which is which ({_names})")
_computer("desktop", _DESKTOP)
klopt(bb.backup_doel(_old_stick) == _old and bb.backups_op(_old_stick)[0] == _old,
      "B168: the first computer stays in the old folder")
_other_names = [bb.mooie_naam(p) for p in bb.backups_op(_old_stick)]
klopt(not any(_re.search(r"[0-9a-f]{8}", n) for n in _other_names) and len(set(_other_names)) == 2,
      f"B168: the names to choose from have no code in them ({_other_names})")
_computer("new-computer", "3d" * 16)
klopt(bb.backup_doel(_old_stick) != _old, "B168: a computer that never made a backup does not take over an old folder")
# An old folder that nobody marked yet, in which another computer wrote days after the last backup of this one.
_unmarked = TMP / "stick168-unmarked"
_theirs = _unmarked / "BugOS-Backup" / f"{_ik}@bugos"
schrijf(_theirs / "Documents" / "budget.txt", b"somebody else")
schrijf(_theirs / bb.LIJSTJE, json.dumps({"DOCUMENTS": "Documents"}).encode())
_computer("desktop", _DESKTOP)
_days = json.loads(bb.LOG.read_text())["tijd"] + 3 * 86400
os.utime(_theirs / bb.LIJSTJE, (_days, _days))
klopt(bb.backup_doel(_unmarked) != _theirs, "B168: an old folder that somebody else used after us is not ours")
bb.gebruikersmap, bb.LOG, bb.HOSTNAAM, _hw168.computer_model = _was168

# B172: a folder that is not there (Pictures on a second drive that is not open) was left out, and the backup said that all
# your files are safe.
import contextlib  # noqa: E402
import io  # noqa: E402

_home172, _drive172, _stick172 = THUIS / "b172", TMP / "second-drive", TMP / "stick172"
schrijf(_home172 / "Documents" / "letter.txt", b"x")
_stick172.mkdir()
_pictures = [_drive172 / "Photos"]


def _backup172() -> tuple[int, str]:
    said = io.StringIO()
    with contextlib.redirect_stderr(said):
        code = bb.zonder_venster(_stick172)
    return code, said.getvalue().strip()


bb.gebruikersmap = lambda xdg, standard: _pictures[0] if xdg == "PICTURES" else _home172 / standard
_r = _backup172()
klopt(_r == (2, "Niet gevonden, dus niet meegenomen: Afbeeldingen."), f"B172: the drive with Pictures is not open: it says so ({_r})")
klopt("Muziek" not in _r[1], "B172: a folder in your home that you do not have (Music) is no news")
schrijf(_drive172 / "Photos" / "cat.jpg", b"cat")
_r = _backup172()
klopt(_r == (0, "") and (bb.backup_doel(_stick172) / "Photos" / "cat.jpg").exists(), f"B172: with the drive open it goes along ({_r})")
# Signing in while the drive is not open yet puts Pictures back in the home folder (xdg-user-dirs-update).
_pictures[0] = _home172 / "Pictures"
_r = _backup172()
klopt(_r == (2, "Niet gevonden, dus niet meegenomen: Afbeeldingen."),
      f"B172: a folder that was in the backup before and is gone now is named too ({_r})")
klopt(bb._soort_van(bb.backup_doel(_stick172)).get("Photos") == "PICTURES",
      "B172: and the backup still knows that 'Photos' is your Pictures, for a restore")
_pictures[0] = _home172 / "Pictures"
_pictures[0].symlink_to(TMP / "not-there")
_r = _backup172()
klopt("Afbeeldingen" in _r[1], f"B172: a link to a folder that is not there counts as gone too ({_r})")
bb.gebruikersmap = _was168[0]

# B733: with a network drive in /media that was off, Back-up never came: its window looked at every drive itself.
import time  # noqa: E402

import bugos_files_silent as _silent733  # noqa: E402
import bugos_ui as _bu733  # noqa: E402
from bugos_files_links import waiting_text as _waiting_text733  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402
from PySide6.QtWidgets import QInputDialog as _QID733  # noqa: E402
from PySide6.QtWidgets import QMessageBox as _QMB733  # noqa: E402

_media733, _home733, _config733 = TMP / "media733", THUIS / "b733", TMP / "config733"
_nas733, _stick733 = _media733 / "nas", _media733 / "stick"
for _f733 in (_stick733 / "x.txt", _home733 / "Documents" / "letter.txt", _nas733 / "home" / "Pictures" / "cat.jpg"):
    schrijf(_f733, b"x")
_was733 = (bb.gebruikersmap, bb.LOG, bb.schijven, bb._volle_naam, _bu733.uitvoeren, _bu733.maak_app, _silent733.SLEEPS, _QMB733.question)
bb.gebruikersmap = lambda xdg, standard: (_nas733 / "home" if xdg == "PICTURES" else _home733) / standard
bb.LOG, bb._volle_naam = _config733 / "backup.json", lambda user: "Sam"
bb.schijven = lambda: bb.schijven_in((_media733,), lambda p: True)
_silent733.SLEEPS = 0.8
_shown733: list = []
_bu733.maak_app = lambda *a, **k: _app12
_bu733.uitvoeren = lambda app, window: _shown733.append(window) or 0
_drive733 = SilentDrive(_nas733, TMP / "proc733")
_drive733.start()
_drive733.mount()
_off733 = "De schijf reageert niet. Zit hij er nog in? Probeer het opnieuw."
_not_along733 = "Niet gevonden, dus niet meegenomen: Afbeeldingen. De rest staat veilig op de schijf. Je mag hem er nu uithalen."


def _until733(done, seconds: float = 8.0) -> bool:
    end = time.monotonic() + seconds
    while not done() and time.monotonic() < end:
        _app12.processEvents()
        time.sleep(0.01)
    return bool(done())


def _off_now733() -> None:
    _drive733.questions.clear()
    _drive733.on.clear()


def _on_again733() -> None:
    _drive733.on.set()
    _until733(lambda: not _silent733._open)


def _cards733() -> list[str]:
    """The drives that you can choose from, '*' for the chosen one."""
    return [Path(k).name + (" *" if card.isChecked() else "") for k, card in _w733.kiezer.kaarten.items()]


def _look733() -> list[str]:
    _w733.ververs_schijven()
    return _cards733()


def _choose733(drive: Path) -> None:
    _w733.kiezer.kaarten[str(drive)].click()


_began733 = time.monotonic()
bb.venster()
_took733 = time.monotonic() - _began733
_w733 = _shown733[0]
_w733.timer.stop()   # (the test looks itself)
_w733.show()
_first733 = _cards733()
klopt((_first733, _drive733.questions) == (["stick *"], []) and _took733 < 2,
      f"B733: the window comes with a drive that does not answer, and shows the others ({_first733}, asked {_drive733.questions}, {_took733:.1f} s)")
_on_again733()
klopt(_look733() == ["nas", "stick *"], f"B733: the drive is in the list when it answers ({_cards733()})")

# The one that you chose is busy for a moment: it stays chosen. When it stays silent it goes, as a stick that you take out.
_choose733(_nas733)
_off_now733()
_busy733 = _look733()
_until733(lambda: _silent733.silent_for(_nas733) > _silent733.SLEEPS)
_gone733 = _look733()
klopt((_busy733, _gone733, _drive733.questions) == (["nas *", "stick"], ["stick"], []),
      f"B733: a drive that is only busy stays the chosen one ({_busy733}, later {_gone733}, asked {_drive733.questions})")

# Pictures on a drive that sleeps: it goes along. On one that is off: the rest does, and the window says so.
_on_again733()
_look733()
_choose733(_stick733)
_off_now733()
_QT12.singleShot(400, _drive733.on.set)
_w733.maak.click()
_until733(lambda: not _w733.druk() and _w733.views.currentIndex() == 0)
_mine733 = bb.backup_doel(_stick733)
klopt((_mine733 / "Pictures" / "cat.jpg").is_file() and _w733.melding.tekst.text().startswith("Klaar.") and not _drive733.questions,
      f"B733: Pictures on a drive that has to wake up goes along ({_w733.melding.tekst.text()!r}, asked {_drive733.questions})")
klopt(_w733.terugzetten.isEnabled(), "B733: and then you can restore from that drive")
_off_now733()
_w733.maak.click()
_until733(lambda: not _w733.druk() and _w733.views.currentIndex() == 0)
klopt(_w733.melding.tekst.text() == _not_along733 and not _drive733.questions,
      f"B733: Pictures on a drive that is off: the rest goes along, and it says so ({_w733.melding.tekst.text()!r}, asked {_drive733.questions})")
_on_again733()

# The backup itself is on the drive: every step that asks it something.
_look733()
_choose733(_nas733)
_w733.maak.click()
_until733(lambda: not _w733.druk() and _w733.views.currentIndex() == 0)
_theirs733 = bb.backup_doel(_nas733)
_asked733: list[str] = []


def _question733(_window, _title, text, *_a):
    _asked733.append(text)
    if len(_asked733) > 1:
        _off_now733()   # (off while the question is on the screen)
    return _QMB733.StandardButton.Yes


_QMB733.question = _question733
_off_now733()
_w733.zet_terug()
_one733 = (_w733.melding.tekst.text(), len(_asked733), list(_drive733.questions))
_on_again733()
_asked733.append("")
_w733.zet_terug()
_two733 = (_w733.melding.tekst.text(), len(_asked733), list(_drive733.questions))
_on_again733()
klopt(_one733 == (_off733, 0, []) and _two733 == ("Er is niets om terug te zetten. Zit de schijf er nog in?", 2, []) and not _w733.druk(),
      f"B733: Restore with a drive that is off, or that goes off while it asks ({_one733}, {_two733})")
_off_now733()
_w733.zet_een_terug()
klopt((_w733.melding.tekst.text(), _drive733.questions, _w733.druk()) == (_off733, [], False),
      f"B733: Restore one file with a drive that is off ({_w733.melding.tekst.text()!r}, asked {_drive733.questions})")
_on_again733()

# U434: a backup of somebody else is never restored without a question, also when it is the only one on the drive. (Your own is.)
_papa733 = _media733 / "papas stick"
schrijf(_papa733 / "BugOS-Backup" / "papa@old-laptop" / "Documents" / "tax.txt", b"x")
_choices733: list = []
_get_item733 = _QID733.getItem
_QID733.getItem = lambda _w, _title, _text, items, *_a: (_choices733.append(list(items)), ("", False))[1]
_which733 = (_w733.kies_backup(_papa733), _w733.kies_backup(_nas733))
_QID733.getItem = _get_item733
klopt(_which733 == (None, _theirs733) and len(_choices733) == 1 and _choices733[0][0].startswith("Back-up van Papa op old-laptop, "),
      f"U434: you choose a backup of somebody else yourself, also when it is the only one ({_which733}, {_choices733})")
shutil.rmtree(_papa733)

# The small window to choose one file: it is there at once, and says why it is empty.
_seen733: list = []


def _small733() -> None:
    small = _QA12.activeModalWidget()
    says = lambda: small.no_drive.text() if small.no_drive.isVisible() else ""   # noqa: E731
    names = lambda: [small.boom.model().index(r, 0, small.boom.rootIndex()).data()   # noqa: E731
                     for r in range(small.boom.model().rowCount(small.boom.rootIndex()))]
    _until733(says)
    _seen733.append((says(), names(), list(_drive733.questions)))
    _drive733.on.set()
    _until733(names)
    _seen733.append((says(), names(), list(_drive733.questions)))
    small.reject()


_off_now733()
_QT12.singleShot(0, _small733)
_none733 = bb.kies_in_backup(_w733, _theirs733)
klopt(_seen733 == [(_waiting_text733(), [], []), ("", ["Documents", "Pictures"], [])] and _none733 is None,
      f"B733: choosing one file waits for the drive without standing still ({_seen733})")
_drive733.error = 112   # (EHOSTDOWN: the drive says itself that it is gone)
_QT12.singleShot(0, lambda: (_seen733.append(_QA12.activeModalWidget().no_drive.text()), _QA12.activeModalWidget().reject()))
bb.kies_in_backup(_w733, _theirs733)
_drive733.error = 0
klopt(_seen733[-1] == _off733, f"B733: a drive that is gone: it says so ({_seen733[-1]!r})")

# The drive goes off while the window counts, or while rsync copies: Stop works, and so does closing the window.
_on_again733()
_look733()
_choose733(_nas733)
_count733 = bb.ruimte_genoeg
bb.ruimte_genoeg = lambda *a: (_drive733.on.clear(), _count733(*a))[1]
_w733.maak.click()
_until733(lambda: _silent733.silent_for(_nas733) or not _drive733.on.is_set())
_w733.bezig_vlak.stoppen.click()
_stopping733 = _w733.melding.tekst.text()
_until733(lambda: _w733.views.currentIndex() == 0, 4)
_after733 = (_w733.melding.tekst.text(), _w733.druk(), _w733.cannot_stop())
klopt((_stopping733, _after733) == ("Bezig met stoppen…", (_off733, False, True)),
      f"B733: Stop while it counts on a drive that went off: the window goes on without it ({_stopping733!r}, {_after733})")
bb.ruimte_genoeg = _count733
_on_again733()
_until733(lambda: not _w733.cannot_stop())
klopt(not _w733.cannot_stop() and _w733.melding.tekst.text() == _off733 and not _w733.druk(),
      f"B733: and nothing starts by itself when the drive is back ({_w733.melding.tekst.text()!r})")

_deaf733 = TMP / "deaf733"   # (an rsync that waits for the drive hears nobody)
schrijf(_deaf733 / "rsync", b"#!/bin/sh\ntrap '' TERM\necho x > \"$0.busy\"\nwhile :; do sleep 0.1; done\n")
(_deaf733 / "rsync").chmod(0o755)
_path733, os.environ["PATH"] = os.environ["PATH"], f"{_deaf733}:{os.environ['PATH']}"
_look733()
_choose733(_stick733)
_w733.maak.click()
_until733((_deaf733 / "rsync.busy").exists)
_w733.vraag_stoppen = lambda: True
_w733.close()
_open733 = _w733.isVisible()
_until733(lambda: not _w733.isVisible(), 4)
os.environ["PATH"] = _path733
klopt((_open733, _w733.isVisible()) == (True, False), f"B733: closing while rsync waits for a drive that went off ({_open733}, {_w733.isVisible()})")
_until733(lambda: not _w733.cannot_stop())
_drive733.stop()
_w733.deleteLater()
_app12.processEvents()
bb.gebruikersmap, bb.LOG, bb.schijven, bb._volle_naam, _bu733.uitvoeren, _bu733.maak_app, _silent733.SLEEPS, _QMB733.question = _was733

print(f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
