#!/usr/bin/env python3
"""Test of BugOS Bestanden veilig met je bestanden omgaat.

Alles gebeurt in een tijdelijke map; je echte bestanden worden niet aangeraakt.
Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_files.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))

TMP = Path(tempfile.mkdtemp(prefix="bugos-files-test-"))
os.environ["HOME"] = str(TMP / "thuis")
os.environ["XDG_DATA_HOME"] = str(TMP / "thuis" / ".local" / "share")
os.environ["XDG_CONFIG_HOME"] = str(TMP / "thuis" / ".config")
os.environ["BUGOS_LSBLK"] = ""  # geen echte schijven in de test
os.environ["LC_ALL"] = "nl_NL.UTF-8"  # de test kijkt naar de Nederlandse teksten
(TMP / "thuis" / ".config").mkdir(parents=True)

lader = importlib.machinery.SourceFileLoader("bestanden", str(ROOT / "system_files" / "usr" / "bin" / "bugos-files"))
spec = importlib.util.spec_from_loader("bestanden", lader)
b = importlib.util.module_from_spec(spec)
sys.modules["bestanden"] = b  # nodig voor @dataclass
lader.exec_module(b)
import bugos_drives as sch  # noqa: E402  (schijven herkennen en beheren)

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


thuis = TMP / "thuis"
docs = thuis / "Documenten"
docs.mkdir()
(docs / "brief.txt").write_text("hallo bugie")
(docs / "map").mkdir()
(docs / "map" / "binnen.txt").write_text("binnenin")

# 1. vrije namen: nooit overschrijven
klopt(b.vrije_naam(docs / "nieuw.txt") == docs / "nieuw.txt", "vrije naam: bestaat niet, blijft gelijk")
klopt(b.vrije_naam(docs / "brief.txt") == docs / "brief (2).txt", "vrije naam: bestaat al, wordt 'brief (2).txt'")
klopt(b.vrije_naam(docs / "map") == docs / "map (2)", "vrije naam: map bestaat al, wordt 'map (2)'")

# 2. naar de prullenbak en weer terug
bestand, info = b.naar_prullenbak(docs / "brief.txt")
klopt(not (docs / "brief.txt").exists(), "prullenbak: bestand is weg uit Documenten")
klopt(bestand.exists() and info.exists(), "prullenbak: bestand en info staan in de prullenbak")
klopt(b.lees_herkomst(info) == docs / "brief.txt", "prullenbak: weet waar het vandaan kwam")
inhoud = b.prullenbak_inhoud()
klopt(len(inhoud) == 1 and inhoud[0][0] == bestand, "prullenbak: inhoud toont het bestand")
terug = b.terugzetten(bestand, info)
klopt(terug == docs / "brief.txt" and terug.read_text() == "hallo bugie", "terugzetten: weer op de oude plek, inhoud heel")
klopt(not info.exists(), "terugzetten: info-bestand opgeruimd")

# 3. twee keer hetzelfde weggooien: geen botsing
(docs / "kopie.txt").write_text("een")
b1, i1 = b.naar_prullenbak(docs / "kopie.txt")
(docs / "kopie.txt").write_text("twee")
b2, i2 = b.naar_prullenbak(docs / "kopie.txt")
klopt(b1 != b2 and b1.read_text() == "een" and b2.read_text() == "twee", "prullenbak: twee keer dezelfde naam, allebei bewaard")

# 4. terugzetten als er inmiddels iets anders staat: niets overschrijven
(docs / "kopie.txt").write_text("nieuw")
t1 = b.terugzetten(b1, i1)
klopt((docs / "kopie.txt").read_text() == "nieuw" and t1.read_text() == "een", "terugzetten: bestaand bestand blijft heel")

# 5. een oud bestand in de prullenbak zonder info wordt niet overschreven
wees = thuis / ".local" / "share" / "Trash" / "files" / "wees.txt"
wees.write_text("oud")
(docs / "wees.txt").write_text("nieuw")
b3, _i3 = b.naar_prullenbak(docs / "wees.txt")
klopt(wees.read_text() == "oud" and b3.read_text() == "nieuw", "prullenbak: los bestand zonder info blijft heel")

# 6. kopiëren en verplaatsen
doel = thuis / "Bureaublad"
doel.mkdir()
k = b.kopieer_een(docs / "map", doel, verplaats=False)
klopt(k == doel / "map" and (doel / "map" / "binnen.txt").read_text() == "binnenin", "kopiëren: map met inhoud gekopieerd")
k2 = b.kopieer_een(docs / "map", doel, verplaats=False)
klopt(k2 == doel / "map (2)", "kopiëren: tweede keer wordt 'map (2)'")
v = b.kopieer_een(docs / "kopie.txt", doel, verplaats=True)
klopt(v == doel / "kopie.txt" and not (docs / "kopie.txt").exists(), "verplaatsen: bestand verplaatst")
zelfde = b.kopieer_een(doel / "kopie.txt", doel, verplaats=True)
klopt(zelfde == doel / "kopie.txt" and zelfde.exists(), "verplaatsen naar dezelfde map: er gebeurt niets")
try:
    b.kopieer_een(docs / "map", docs / "map", verplaats=False)
    klopt(False, "map in zichzelf kopiëren wordt geweigerd")
except ValueError:
    klopt(True, "map in zichzelf kopiëren wordt geweigerd")
# 6b. gaat het halverwege mis (schijf vol, stick eruit), dan blijft er geen halve kopie achter
import shutil as _sh  # noqa: E402
_echt_copy2 = _sh.copy2


def _halverwege(bron, doel_, **kw):
    _echt_copy2(bron, doel_, **kw)
    if Path(bron).name == "binnen.txt":
        raise OSError(28, "No space left on device")


_echt_copytree = _sh.copytree
_sh.copytree = lambda s, d, **kw: _echt_copytree(s, d, copy_function=_halverwege, **kw)
voor = sorted(p.name for p in doel.iterdir())
try:
    b.kopieer_een(docs / "map", doel, verplaats=False)
    klopt(False, "kopie mislukt halverwege: fout gemeld")
except (OSError, _sh.Error):
    klopt(sorted(p.name for p in doel.iterdir()) == voor, "kopie mislukt halverwege: geen halve map achtergebleven")
_sh.copytree = _echt_copytree
# 6c. verplaatsen naar een andere schijf: eerst helemaal kopiëren, dan pas het origineel weg
_echt_rename = os.rename
_keer = []


def _andere_schijf(a, c):
    if not _keer:  # alleen de eerste poging (het verplaatsen zelf) zegt: andere schijf
        _keer.append(1)
        raise OSError(18, "Invalid cross-device link")
    return _echt_rename(a, c)


os.rename = _andere_schijf
import bugos_files_acties as _ac0  # noqa: E402

_echt_hv0 = _ac0.hernoem_veilig
_ac0.hernoem_veilig = lambda a, c: (_andere_schijf(a, c), c)[1] if not _keer else _echt_hv0(a, c)   # (U384: renameat2)
(docs / "verhuis").mkdir()
(docs / "verhuis" / "a.txt").write_text("a")
v2 = b.kopieer_een(docs / "verhuis", doel, verplaats=True)
os.rename = _echt_rename
_ac0.hernoem_veilig = _echt_hv0
klopt(v2 == doel / "verhuis" and (v2 / "a.txt").read_text() == "a" and not (docs / "verhuis").exists()
      and not any(p.name.endswith(".bugos-bezig") for p in doel.iterdir()),
      "verplaatsen naar een andere schijf: alles over, origineel weg, geen tijdelijke map over")

# 7. prullenbak legen
b.prullenbak_legen()
klopt(b.prullenbak_inhoud() == [], "prullenbak legen: leeg")
klopt((docs / "kopie.txt").exists() is False and (doel / "kopie.txt").exists(), "prullenbak legen: rest blijft heel")
# 7b. kan iets niet weg, dan blijft het zichtbaar in de prullenbak (geen verborgen restjes)
(docs / "vast").mkdir()
(docs / "vast" / "x.txt").write_text("x")
(docs / "los.txt").write_text("l")
b.naar_prullenbak(docs / "vast")
b.naar_prullenbak(docs / "los.txt")
_echt_rmtree = _sh.rmtree


def _weigert(p, *a, **kw):
    if Path(p).name == "vast":
        raise PermissionError(13, "Permission denied")
    return _echt_rmtree(p, *a, **kw)


_sh.rmtree = _weigert
mislukt = b.prullenbak_legen()
_sh.rmtree = _echt_rmtree
klopt(mislukt == 1 and [x[0].name for x in b.prullenbak_inhoud()] == ["vast"],
      "prullenbak legen: wat niet weg kan, telt als mislukt en blijft zichtbaar; de rest is weg")
b.prullenbak_legen()

# U244: prullenbak legen en 'echt weggooien' halen ook de bewaarde voorbeeldjes weg (daar staat de naam in).
import bugos_files_acties as _ac  # noqa: E402
import bugos_files_tegels as _tg  # noqa: E402

_cache = Path(os.environ.get("XDG_CACHE_HOME", TMP / "thuis" / ".cache")) / "thumbnails"


def _maak_thumb(pad: Path, maat: str = "large") -> Path:
    _u, _n, _c = _tg._thumb_plek(str(pad))
    (_c / maat).mkdir(parents=True, exist_ok=True)
    (_c / maat / _n).write_bytes(b"png")
    return _c / maat / _n


(docs / "geheim (1).pdf").write_text("p")
(docs / "map met foto's").mkdir()
(docs / "map met foto's" / "a.jpg").write_text("j")
_t1 = _maak_thumb(docs / "geheim (1).pdf")
_t2 = _maak_thumb(docs / "map met foto's" / "a.jpg", "normal")
_in_bak, _info = b.naar_prullenbak(docs / "geheim (1).pdf")
_t4 = _maak_thumb(_in_bak)   # U255: een voorbeeldje gemaakt in de prullenbak (tegels)
b.naar_prullenbak(docs / "map met foto's")
b.prullenbak_legen()
(docs / "op-stick.png").write_text("s")
_t3 = _maak_thumb(docs / "op-stick.png", "x-large")
_wg = _ac.Weggooien([docs / "op-stick.png"])
_wg.run()
klopt(not _t1.exists() and not _t2.exists() and not _t3.exists() and not _t4.exists(),
      "U244: een gewist bestand (prullenbak geleegd, of echt weggegooid) laat geen voorbeeldje met zijn naam achter")

# U256: een grote map in de prullenbak: niet voor elk bestand vier keer 'bestaat niet' weghalen (dat maakte legen traag).
_groot = TMP / "groot-weg"
_groot.mkdir()
for _i in range(500):
    (_groot / f"f{_i}.txt").write_text("x")
_tel_weg = []
_echt_unlink = Path.unlink
Path.unlink = lambda self, *a, **k: (_tel_weg.append(self), _echt_unlink(self, *a, **k))[1]
_ac.vergeet_voorbeelden(TMP / "ergens" / "groot-weg", _groot)
Path.unlink = _echt_unlink
klopt(len(_tel_weg) <= 1, f"U256: vergeten van voorbeeldjes van een grote map haalt alleen weg wat er is ({len(_tel_weg)} keer)")

# U269: een prullenbak met veel losse dingen: de voorbeeldjes-mappen maar één keer lezen (niet per ding).
for _i in range(30):
    (docs / f"los{_i}.txt").write_text("x")
    b.naar_prullenbak(docs / f"los{_i}.txt")
_lees = []
_echt_listdir = os.listdir
os.listdir = lambda p=".": (_lees.append(str(p)) if "thumbnails" in str(p) else None, _echt_listdir(p))[1]
b.prullenbak_legen()
os.listdir = _echt_listdir
klopt(len(_lees) <= 4 and b.prullenbak_inhoud() == [],
      f"U269: prullenbak met 30 dingen legen leest de voorbeeldjes-mappen één keer ({len(_lees)} keer)")

# U309/U310: wat bij elk inloggen draait, laadt geen Qt: bugos_drives (bugos-open-drives) en 'Welkom' als hij al klaar is.
import subprocess as _sp2  # noqa: E402

_lib = str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python")
_r = _sp2.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {_lib!r}); import bugos_drives; print('PySide6' in sys.modules)"],
              capture_output=True, text=True)
_nep_qt = TMP / "geen-qt"
(_nep_qt / "PySide6").mkdir(parents=True)
(_nep_qt / "PySide6" / "__init__.py").write_text("raise ImportError('Qt geladen')\n")
_thuis2 = TMP / "welkom-thuis"
(_thuis2 / ".config" / "bugos").mkdir(parents=True)
(_thuis2 / ".config" / "bugos" / "welkom-klaar").write_text("")
_w = _sp2.run([sys.executable, str(ROOT / "system_files/usr/bin/bugos-welcome"), "--eerste-keer"], capture_output=True, text=True,
              env=dict(os.environ, PYTHONPATH=str(_nep_qt), HOME=str(_thuis2), XDG_CONFIG_HOME=str(_thuis2 / ".config")))
klopt(_r.stdout.strip() == "False" and _w.returncode == 0,
      f"U309/U310: bij elk inloggen geen Qt laden: bugos_drives zonder PySide6 ({_r.stdout.strip()}), Welkom stopt meteen ({_w.returncode})")

# U384: komt er tijdens het kopiëren een ander bestand met dezelfde naam (een tweede venster, een download), dan wordt
# dat niet overschreven: de kopie krijgt een vrije naam.
import bugos_files_acties as _ac2  # noqa: E402

_race_bron = TMP / "race-bron"
_race_bron.mkdir()
(_race_bron / "IMG_0001.JPG").write_bytes(b"A" * 300_000)
_race_doel = TMP / "race-doel"
_race_doel.mkdir()
_gemaakt = []


def _stop():
    if not _gemaakt:
        (_race_doel / "IMG_0001.JPG").write_bytes(b"van telefoon B")
        _gemaakt.append(1)
    return False


_klaar = _ac2.kopieer_een(_race_bron / "IMG_0001.JPG", _race_doel, verplaats=False, stop=_stop)
klopt((_race_doel / "IMG_0001.JPG").read_bytes() == b"van telefoon B" and _klaar is not None and _klaar.name != "IMG_0001.JPG"
      and _klaar.read_bytes() == b"A" * 300_000,
      f"U384: een bestand dat tijdens het kopiëren dezelfde naam kreeg, wordt niet overschreven ({_klaar and _klaar.name})")

# 7c. snelkoppelingen: telt waar de koppeling zelf staat (kapot of naar een andere schijf)
(docs / "kapot").symlink_to(TMP / "bestaat-niet")
klopt(b.zelfde_schijf(docs / "kapot", thuis), "snelkoppeling: een kapotte koppeling in Documenten mag naar de prullenbak")

# 8. namen tonen
klopt(b.toon_naam("Recept.odt", False) == "Recept", "naam: bekende extensie verborgen")
klopt(b.toon_naam("SpotifySetup.exe", False) == "SpotifySetup.exe", "naam: programma houdt zijn extensie")
klopt(b.toon_naam("foto.jpg", True) == "foto.jpg", "naam: map houdt zijn naam")
# D-15: één regel voor extensies. Gewone dingen (ook een webpagina) zonder; programma's, pakketten en archieven altijd
# met, ook een vermomd programma ('foto.jpg.exe').
klopt(b.toon_naam("notitie.txt", False) == "notitie" and b.toon_naam("pagina.html", False) == "pagina"
      and b.toon_naam("spel.deb", False) == "spel.deb" and b.toon_naam("Setup.exe", False) == "Setup.exe"
      and b.toon_naam("foto.jpg.exe", False) == "foto.jpg.exe" and b.toon_naam("app.AppImage", False) == "app.AppImage"
      and b.toon_naam("map.zip", False) == "map.zip",
      "D-15: extensies: verborgen bij documenten, webpagina's en media; altijd zichtbaar bij programma's en pakketten")
import bugos_files_plekken as _pl15  # noqa: E402

klopt(not (_pl15.VERBERG_EXT & _pl15.TOON_ALTIJD_EXT),
      "D-15: geen programma of pakket in de lijst van te verbergen extensies")
import bugos_ui as _ui15  # noqa: E402

_tegels15 = (ROOT / "system_files/usr/lib/bugos/python/bugos_files_tegels.py").read_text(encoding="utf-8")
klopt("doos" in _ui15.LIJN and '"doos": "doos"' in _tegels15 and '"doos": "map"' not in _tegels15
      and _pl15.SOORTEN["exe"][1] == "doos" and _pl15.SOORTEN["deb"][1] == "doos",
      "D-15: een .exe of .deb krijgt een doos op het papiertje, geen map")
_klipper15 = (ROOT / "system_files/etc/xdg/klipperrc").read_text(encoding="utf-8")
klopt("[General]" in _klipper15 and "KeepClipboardContents=false" in _klipper15,
      "D-15: het klembord onthoudt niets van een vorige sessie (dan geen 'Plakken' als je nog niets kopieerde)")

# 9. schijven herkennen (een nep-lijstje, zoals lsblk het geeft)
# U139: een stick die er net in zit, wordt opengezet (KDE doet dat niet vanzelf), zodat Back-up en Overstap hem zien.
# U142: de vaste stukjes van eMMC-geheugen (mmcblk0boot0) zijn geen 'SD-kaart', en ingebouwd eMMC is 'intern'.
_ub = TMP / "nep-udisks"
_ub.mkdir()
(_ub / "udisksctl").write_text(f"#!/usr/bin/bash\necho \"$*\" >>{_ub}/log\n")
(_ub / "udisksctl").chmod(0o755)
_oud_pad = os.environ["PATH"]
os.environ["PATH"] = f"{_ub}:{_oud_pad}"
_n = sch.losse_openen([sch.Schijf(apparaat="/dev/sdb1", naam="Stick", soort="stick", station="/dev/sdb", fs="vfat"),
                        sch.Schijf(apparaat="/dev/sdc1", naam="Al open", soort="stick", station="/dev/sdc", fs="vfat",
                                   wortel="/run/media/x/A"),
                        sch.Schijf(apparaat="/dev/sda2", naam="D", soort="intern", station="/dev/sda", fs="ntfs")])
_log1 = (_ub / "log").read_text()
_n2 = sch.losse_openen([sch.Schijf(apparaat="/dev/sdb1", naam="Stick", soort="stick", station="/dev/sdb", fs="vfat")])
_log2 = (_ub / "log").read_text()
sch.losse_openen([sch.Schijf(apparaat="/dev/sda2", naam="D", soort="intern", station="/dev/sda", fs="ntfs")])   # eruit gehaald
_n3 = sch.losse_openen([sch.Schijf(apparaat="/dev/sdb1", naam="Stick", soort="stick", station="/dev/sdb", fs="vfat")])
os.environ["PATH"] = _oud_pad
klopt(_n == 1 and _log1.split() == ["mount", "-b", "/dev/sdb1", "--no-user-interaction"],
      "U139: een dichte USB-stick gaat vanzelf open (zonder te vragen); open en interne schijven niet")
klopt(_n2 == 0 and _log2.count("mount") == 1,
      "U164: weer dicht ('Veilig verwijderen') of lukte openen niet: niet elke 3 seconden opnieuw openzetten")
klopt(_n3 == 1, "U183: dezelfde stick eruit en weer erin (Back-up blijft open): hij gaat weer vanzelf open")
# U200: open is de grootte anders (bestandssysteem) dan dicht (partitie): weer dichtgezet, dan niet opnieuw openen.
_ub2 = (_ub / "log").read_text().count("mount")
os.environ["PATH"] = f"{_ub}:{_oud_pad}"
sch.losse_openen([sch.Schijf(apparaat="/dev/sdb1", naam="Stick", soort="stick", station="/dev/sdb", fs="vfat",
                             wortel="/run/media/x/Stick", grootte=31_000)])   # nu open
_oud_lsblk = os.environ.get("BUGOS_LSBLK")
os.environ["BUGOS_LSBLK"] = ""                                                 # lsblk gaf even niets
sch.losse_openen()
if _oud_lsblk is None:
    del os.environ["BUGOS_LSBLK"]
else:
    os.environ["BUGOS_LSBLK"] = _oud_lsblk
sch.losse_openen([sch.Schijf(apparaat="/dev/sdb1", naam="Stick", soort="stick", station="/dev/sdb", fs="vfat",
                             grootte=32_000)])                                 # zelf weer dichtgezet
os.environ["PATH"] = _oud_pad
klopt((_ub / "log").read_text().count("mount") == _ub2,
      "U200: een stick die je zelf weer dichtzette, gaat niet opnieuw open (ook niet na een lege lsblk)")
# U214: alleen de BugOS-schijf (geen andere schijf meer in de lijst): stick eruit en weer erin gaat weer open.
_ub3 = (_ub / "log").read_text().count("mount")
os.environ["PATH"] = f"{_ub}:{_oud_pad}"
sch.losse_openen([sch.Schijf(apparaat="/dev/sdd1", naam="S2", soort="stick", station="/dev/sdd", fs="vfat")])
sch.losse_openen([])                                                           # eruit: geen losse schijf meer
sch.losse_openen([sch.Schijf(apparaat="/dev/sdd1", naam="S2", soort="stick", station="/dev/sdd", fs="vfat")])
os.environ["PATH"] = _oud_pad
klopt((_ub / "log").read_text().count("mount") == _ub3 + 2,
      "U214: op een laptop met alleen de BugOS-schijf gaat een stick die eruit en weer erin ging, weer open")
_sys = TMP / "sys-mmc"
for _d, _t in (("mmcblk0", "MMC"), ("mmcblk1", "SD")):
    (_sys / "block" / _d / "device").mkdir(parents=True)
    (_sys / "block" / _d / "device" / "type").write_text(_t + "\n")
os.environ["BUGOS_SYS"] = str(_sys)
_emmc = [{"name": "mmcblk0boot0", "path": "/dev/mmcblk0boot0", "type": "disk", "size": 4194304, "rm": False},
         {"name": "mmcblk0", "path": "/dev/mmcblk0", "type": "disk", "size": 64000000000, "rm": False, "children": [
             {"name": "mmcblk0p1", "path": "/dev/mmcblk0p1", "type": "part", "size": 64000000000, "fstype": "ntfs",
              "label": "Data", "mountpoints": [None]}]},
         {"name": "mmcblk1", "path": "/dev/mmcblk1", "type": "disk", "size": 32000000000, "rm": True, "children": [
             {"name": "mmcblk1p1", "path": "/dev/mmcblk1p1", "type": "part", "size": 32000000000, "fstype": "exfat",
              "mountpoints": [None]}]}]
_lijst = sch.schijven(_emmc)
del os.environ["BUGOS_SYS"]
klopt(not any("boot0" in x.apparaat for x in _lijst) and [x.soort for x in _lijst] == ["intern", "kaart"],
      f"U142: eMMC: geen nep-'SD-kaart (4,2 MB)', ingebouwd geheugen is intern, een echte SD-kaart is een kaart ({[(x.apparaat, x.soort) for x in _lijst]})")
LINUX = "0fc63daf-8483-4772-8e79-3d69d8477de4"
NEP = [
    {"name": "nvme0n1", "path": "/dev/nvme0n1", "type": "disk", "size": 512110190592, "rm": False, "hotplug": False,
     "tran": "nvme", "mountpoints": [None], "children": [
         {"name": "nvme0n1p1", "path": "/dev/nvme0n1p1", "type": "part", "size": 629145600, "fstype": "vfat",
          "parttype": "c12a7328-f81f-11d2-ba4b-00a0c93ec93b", "mountpoints": ["/boot/efi"]},
         {"name": "nvme0n1p2", "path": "/dev/nvme0n1p2", "type": "part", "size": 1073741824, "fstype": "ext4",
          "label": "boot", "parttype": LINUX, "mountpoints": ["/boot"]},
         {"name": "nvme0n1p3", "path": "/dev/nvme0n1p3", "type": "part", "size": 255000000000, "fstype": "btrfs",
          "label": "fedora", "parttype": LINUX, "mountpoints": ["/var/home", "/var", "/sysroot", "/etc"]},
         {"name": "nvme0n1p4", "path": "/dev/nvme0n1p4", "type": "part", "size": 16777216, "fstype": None,
          "parttype": "e3c9e316-0b5c-4db8-817d-f92df00215ae", "mountpoints": [None]},
         {"name": "nvme0n1p5", "path": "/dev/nvme0n1p5", "type": "part", "size": 254000000000, "fstype": "ntfs",
          "label": None, "parttype": "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7", "mountpoints": [None]},
         {"name": "nvme0n1p6", "path": "/dev/nvme0n1p6", "type": "part", "size": 700000000, "fstype": "ntfs",
          "parttype": "de94bba4-06d1-4d40-a16a-bfd50179d6ac", "mountpoints": [None]}]},
    {"name": "sda", "path": "/dev/sda", "type": "disk", "size": 1000204886016, "rm": False, "hotplug": False,
     "tran": "sata", "mountpoints": [None], "children": [
         {"name": "sda1", "path": "/dev/sda1", "type": "part", "size": 1000202788864, "fstype": "ntfs", "label": "Data",
          "fsavail": 612000000000, "fssize": 1000202788864, "mountpoints": ["/run/media/bugie/Data"]}]},
    {"name": "sdb", "path": "/dev/sdb", "type": "disk", "size": 15931539456, "rm": True, "hotplug": True,
     "tran": "usb", "mountpoints": [None], "children": [
         {"name": "sdb1", "path": "/dev/sdb1", "type": "part", "size": 15930490880, "fstype": "vfat", "label": "BUGIE",
          "fsavail": 11800000000, "fssize": 15926000000, "mountpoints": ["/run/media/bugie/BUGIE"]}]},
    {"name": "sdc", "path": "/dev/sdc", "type": "disk", "size": 2000398934016, "rm": False, "hotplug": True,
     "tran": "usb", "mountpoints": [None], "children": [
         {"name": "sdc1", "path": "/dev/sdc1", "type": "part", "size": 2000397795328, "fstype": "crypto_LUKS",
          "mountpoints": [None]}]},
    {"name": "sdd", "path": "/dev/sdd", "type": "disk", "size": 4026531840, "rm": True, "hotplug": True,
     "tran": "usb", "fstype": "vfat", "label": "NO NAME", "mountpoints": [None]},
    {"name": "sde", "path": "/dev/sde", "type": "disk", "size": 500107862016, "rm": False, "hotplug": True,
     "tran": "usb", "mountpoints": [None], "children": [
         {"name": "sde1", "path": "/dev/sde1", "type": "part", "size": 250000000000, "fstype": "crypto_LUKS",
          "mountpoints": [None], "children": [
              {"name": "luks-1234", "kname": "dm-0", "path": "/dev/mapper/luks-1234", "type": "crypt",
               "size": 249983000000,
               "fstype": "ext4", "label": "Back-up", "fsavail": 180000000000, "fssize": 245000000000,
               "mountpoints": ["/run/media/bugie/Back-up"]}]},
         {"name": "sde2", "path": "/dev/sde2", "type": "part", "size": 250000000000, "fstype": "exfat",
          "label": "Films", "mountpoints": [None]}]},
    {"name": "sdf", "path": "/dev/sdf", "type": "disk", "size": 1000204886016, "rm": False, "hotplug": False,
     "tran": "sata", "mountpoints": [None]},
    {"name": "sdg", "path": "/dev/sdg", "type": "disk", "size": 2000398934016, "rm": False, "hotplug": False,
     "tran": "sata", "mountpoints": [None], "children": [
         {"name": "sdg1", "path": "/dev/sdg1", "type": "part", "size": 2000397795328, "fstype": "LVM2_member",
          "mountpoints": [None]}]},
    {"name": "sr0", "path": "/dev/sr0", "type": "rom", "size": 700000000, "rm": True, "fstype": "iso9660",
     "label": "Vakantie 2019", "mountpoints": [None]},
    {"name": "zram0", "path": "/dev/zram0", "type": "disk", "size": 8589934592, "fstype": "swap",
     "mountpoints": ["[SWAP]"]},
    {"name": "loop0", "path": "/dev/loop0", "type": "loop", "size": 100000, "fstype": "squashfs",
     "mountpoints": ["/var/lib/iets"]},
]
lijst = sch.schijven(NEP)
per = {x.apparaat: x for x in lijst}
klopt(sorted(per) == ["/dev/sda1", "/dev/sdb1", "/dev/sdc1", "/dev/sdd", "/dev/sde1", "/dev/sde2", "/dev/sdf",
                      "/dev/sr0"],
      "schijven: de schijf van BugOS zelf (met alles erop), LVM, swap en loop zie je niet")
f = per["/dev/sdf"]
klopt(f.nieuw and f.soort == "intern" and f.naam == "Nieuwe schijf" and not f.los,
      "nieuwe schijf in de computer: 'Nieuwe schijf' (no size in the name: Files shows it next to it), not in use yet")
st = sch.klaarmaak_stappen(f, "Opslag")
klopt(st[0][st[0].index("--object-path") + 1].endswith("/sdf") and st[0][-3].endswith("Block.Format")
      and st[0][-2] == "'gpt'",
      "in gebruik nemen (in de computer): eerst een nieuwe indeling (GPT)")
klopt(st[1][-8].endswith("CreatePartitionAndFormat") and st[1][-7:-5] == ["1048576", "0"] and st[1][-2] == "'ext4'"
      and "take-ownership" in st[1][-1] and "'Opslag'" in st[1][-1],
      "in gebruik nemen: één stuk over de hele schijf, ext4, en van jou")
klopt(st[2] == ["udisksctl", "mount", "-b", "/dev/sdf1"], "in gebruik nemen: daarna meteen open")
nieuwe_stick = sch.Schijf(apparaat="/dev/sdh", naam="USB-stick (16 GB)", soort="stick", station="/dev/sdh", nieuw=True)
st = sch.klaarmaak_stappen(nieuwe_stick, "USB-stick")
klopt(st[0][-2] == "'dos'" and st[1][-5] == "'0x07'" and st[1][-2] == "'exfat'",
      "in gebruik nemen (stick): exFAT, zodat hij ook op Windows, Mac en tv's werkt")
klopt(sch.eerste_deel("/dev/nvme1n1") == "/dev/nvme1n1p1" and sch.eerste_deel("/dev/sdb") == "/dev/sdb1",
      "eerste stuk: sdb1, maar nvme1n1p1")
proef = [sch.Schijf("/dev/sdx1", "Data", "intern", "/dev/sdx", "/dev/sdx1", fs="ntfs"),
         sch.Schijf("/dev/sdy1", "Open", "intern", "/dev/sdy", "/dev/sdy1", wortel="/run/media/bugie/Open", fs="ext4"),
         sch.Schijf("/dev/sdz1", "Stick", "stick", "/dev/sdz", "/dev/sdz1", fs="vfat"),
         sch.Schijf("/dev/sdw1", "Slot", "intern", "/dev/sdw", "/dev/sdw1", op_slot=True, fs="crypto_LUKS"),
         sch.Schijf("/dev/sdv", "Nieuw", "intern", "/dev/sdv", nieuw=True)]
klopt(sch.auto_open_stappen(proef) == [["udisksctl", "mount", "-b", "/dev/sdx1", "--no-user-interaction"]],
      "bij het opstarten: alleen dichte schijven in de computer gaan vanzelf open (geen sticks, slot of nieuw)")
# VM test 2026-12-12: a second disk with the same UUID as the system (a copied disk) was opened at login, and
# udisks mounted it on top of / (fstab: 'UUID=... / btrfs subvol=root,ro'). Then no sandboxed service could start,
# and updating was impossible. A filesystem of BugOS itself is never a drive to open, also not when fstab names it.
import tempfile as _tf  # noqa: E402
_etc = Path(_tf.mkdtemp())
(_etc / "fstab").write_text("UUID=ED89A195-0000 / btrfs subvol=root,compress=zstd:1,ro 0 0\n"
                            "UUID=ed89a195-0000 /var btrfs subvol=var 0 0\n"
                            "LABEL=Spullen /var/mnt/spullen ext4 defaults 0 0\n"
                            "UUID=abcd-1234 /boot ext4 defaults 1 2\n", encoding="utf-8")
_oud_etc = os.environ.get("BUGOS_ETC")
os.environ["BUGOS_ETC"] = str(_etc)
_kloon = [
    {"name": "vda", "path": "/dev/vda", "type": "disk", "size": 80 * 10**9, "rm": False, "hotplug": False,
     "tran": None, "mountpoints": [None], "children": [
         {"name": "vda3", "path": "/dev/vda3", "type": "part", "size": 79 * 10**9, "fstype": "btrfs",
          "uuid": "ed89a195-0000", "mountpoints": ["/sysroot", "/var", "/var/home"]}]},
    {"name": "vdb", "path": "/dev/vdb", "type": "disk", "size": 80 * 10**9, "rm": False, "hotplug": False,
     "tran": None, "mountpoints": [None], "children": [
         {"name": "vdb2", "path": "/dev/vdb2", "type": "part", "size": 10**9, "fstype": "ext4",
          "uuid": "abcd-1234", "mountpoints": [None]},
         {"name": "vdb3", "path": "/dev/vdb3", "type": "part", "size": 79 * 10**9, "fstype": "btrfs",
          "uuid": "ed89a195-0000", "mountpoints": [None]}]},
    {"name": "vdc", "path": "/dev/vdc", "type": "disk", "size": 500 * 10**9, "rm": False, "hotplug": False,
     "tran": None, "mountpoints": [None], "children": [
         {"name": "vdc1", "path": "/dev/vdc1", "type": "part", "size": 500 * 10**9, "fstype": "ext4",
          "uuid": "1111-2222", "label": "Spullen", "mountpoints": [None]}]},
]
_kl = sch.schijven(_kloon)
_kl_per = {x.apparaat: x for x in _kl}
klopt("/dev/vdb3" not in _kl_per and "/dev/vdb2" not in _kl_per,
      f"copied system disk: a filesystem with the system's UUID, or that fstab mounts on /boot, is not a drive ({sorted(_kl_per)})")
klopt("/dev/vdc1" in _kl_per and sch.auto_open_stappen(_kl) == [["udisksctl", "mount", "-b", "/dev/vdc1", "--no-user-interaction"]],
      "copied system disk: a normal second disk (also one fstab mounts under /var/mnt) still opens at login, the copy never")
if _oud_etc is None:
    os.environ.pop("BUGOS_ETC", None)
else:
    os.environ["BUGOS_ETC"] = _oud_etc
klopt(per["/dev/sda1"].naam == "Data" and per["/dev/sda1"].soort == "intern" and per["/dev/sda1"].vrij == 612000000000,
      "schijven: tweede schijf in de computer, open, met vrije ruimte")
klopt(per["/dev/sdb1"].soort == "stick" and per["/dev/sdb1"].wortel == "/run/media/bugie/BUGIE" and per["/dev/sdb1"].los,
      "schijven: USB-stick, open, uit te werpen")
c = per["/dev/sdc1"]
klopt(c.soort == "extern" and c.op_slot and c.naam == "Externe schijf",
      "schijven: externe schijf op slot heet 'Externe schijf'")
klopt(per["/dev/sdd"].naam == "USB-stick" and per["/dev/sdd"].station == "/dev/sdd",
      "schijven: stick zonder indeling en zonder naam heet 'USB-stick' (no size in the name)")
e = per["/dev/sde1"]
klopt(e.naam == "Back-up" and e.versleuteld and not e.op_slot and e.fs_apparaat == "/dev/mapper/luks-1234",
      "schijven: geopende versleutelde schijf houdt zijn naam")
klopt(per["/dev/sr0"].soort == "cd" and per["/dev/sr0"].naam == "Vakantie 2019", "schijven: cd met naam")
stappen, laatste = sch.uitwerp_stappen(lijst, "/dev/sde")
klopt(stappen == [["udisksctl", "unmount", "-b", "/dev/mapper/luks-1234"], ["udisksctl", "lock", "-b", "/dev/sde1"]]
      and laatste == ["udisksctl", "power-off", "-b", "/dev/sde"],
      "veilig verwijderen: eerst alle delen dicht (ook op slot), dan de stroom eraf")
klopt(sch.openen_stappen(c)[:2] == ["solid-hardware6", "mount"] and c.apparaat.endswith("sdc1"),
      "openen: schijf op slot via KDE (die vraagt het wachtwoord)")
klopt(sch.openen_stappen(per["/dev/sdd"]) == ["udisksctl", "mount", "-b", "/dev/sdd"], "openen: gewone stick via udisks")
klopt(b.schijf_van(Path("/run/media/bugie/BUGIE/Foto's"), lijst) is per["/dev/sdb1"], "schijf_van: map op de stick")
klopt(sch.systeem_plek("/var/home") and not sch.systeem_plek("/var/mnt/data") and not sch.systeem_plek("/run/media/bugie/x"),
      "systeemplekken: /var/home wel, /var/mnt en /run/media niet")
klopt(e.udisks_fs.endswith("/block_devices/dm_2d0") and e.udisks_deel.endswith("/block_devices/sde1"),
      "udisks: 'dm-0' wordt 'dm_2d0' (zo heet hij daar)")
klopt(sch.gvariant_tekst("Bugie's stick") == "'Bugie\\'s stick'", "naam wijzigen: een ' in de naam gaat goed mee")
bugie = per["/dev/sdb1"]
st = sch.hernoem_stappen(bugie, "Foto's")
klopt(st[0] == ["udisksctl", "unmount", "-b", "/dev/sdb1"] and "Filesystem.SetLabel" in st[1][-3]
      and st[1][-2] == "'Foto\\'s'" and st[2] == ["udisksctl", "mount", "-b", "/dev/sdb1"],
      "naam wijzigen: dicht, naam erop, weer open")
st = sch.leegmaak_stappen(e, "Back-up")
klopt(st[0] == ["udisksctl", "unmount", "-b", "/dev/mapper/luks-1234"] and st[1] == ["udisksctl", "lock", "-b", "/dev/sde1"]
      and st[2][st[2].index("--object-path") + 1].endswith("/sde1") and "'exfat'" in st[2]
      and st[3] == ["udisksctl", "mount", "-b", "/dev/sde1"],
      "leegmaken: dicht, op slot, het hele stuk opnieuw (exFAT), weer open")
klopt(sch.repareer_stappen(per["/dev/sdd"])[0][-2].endswith("Filesystem.Repair"),
      "repareren: een dichte stick hoeft niet eerst dicht")

(TMP / "tel" / "binnen").mkdir(parents=True)
(TMP / "tel" / "a.bin").write_bytes(b"x" * 100_000)
(TMP / "tel" / "binnen" / "b.bin").write_bytes(b"x" * 50_000)
klopt(b.mapgrootte(TMP / "tel") >= 150_000, "ruimte tellen: ook wat in submappen staat telt mee")

# 10. het venster start en toont de mappen (zonder scherm)
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or b.maak_app("bugos-files", "bugos-files", ["test"])
venster = b.Bestanden(docs)
for _ in range(50):
    app.processEvents()
klopt(venster.huidig == docs, "venster: opent in Documenten")
klopt(venster.plek_naam() == docs.name, "venster: het pad bovenin eindigt bij Documenten")
venster.ververs()
for _ in range(50):
    app.processEvents()
venster.selecteer(docs / "map")
klopt(venster.gekozen() == [docs / "map"], "kiezen: één map gekozen")
# U506: Ctrl+A (alles kiezen) kiest elk bestand één keer, niet vier keer (één per kolom).
venster.lijst.selectAll()
for _ in range(20):
    app.processEvents()
_alles506 = venster.gekozen()
_echt506 = sorted(p.name for p in docs.iterdir() if not p.name.startswith("."))
klopt(len(_alles506) >= 2 and len(_alles506) == len(set(_alles506)) and set(p.name for p in _alles506) <= set(_echt506),
      f"U506: Ctrl+A kiest elk bestand één keer ({len(_alles506)} gekozen, {len(set(_alles506))} verschillend)")
# U507-U509: hernoemen houdt de verborgen extensie, foutmeldingen in gewone woorden, geen map '.' of '..'.
_d507 = Path(tempfile.mkdtemp(prefix="bugos-hernoem-"))
(_d507 / "Recept.odt").write_text("x")
venster.ga_naar(_d507)
for _ in range(50):
    app.processEvents()
venster.selecteer(_d507 / "Recept.odt")
for _ in range(20):
    app.processEvents()
_oud507 = venster.vraag_tekst
_gevraagd507 = []
venster.vraag_tekst = lambda *a, **kw: (_gevraagd507.append(kw.get("kies_tot")), "Taart")[1]
venster.hernoem()
# U515: 'Taart v1.2' houdt ook .odt; '..' als naam geeft geen verborgen bestand.
venster.ga_naar(_d507)
for _ in range(30):
    app.processEvents()
venster.selecteer(_d507 / "Taart.odt")
for _ in range(10):
    app.processEvents()
venster.vraag_tekst = lambda *a, **kw: "Taart v1.2"
venster.hernoem()
venster.selecteer(_d507 / "Taart v1.2.odt")
for _ in range(10):
    app.processEvents()
venster.vraag_tekst = lambda *a, **kw: ".."
venster.hernoem()
(_d507 / "notes.txt").write_text("x")
venster.ververs()
for _ in range(30):
    app.processEvents()
venster.selecteer(_d507 / "notes.txt")
for _ in range(10):
    app.processEvents()
venster.vraag_tekst = lambda *a, **kw: "index.html"
venster.hernoem()
_html527 = (_d507 / "index.html").exists() and not (_d507 / "index.html.txt").exists()
for _p in ("index.html", "index.html.txt", "notes.txt"):
    (_d507 / _p).unlink(missing_ok=True)
klopt(_html527, "U527: hernoemen naar 'index.html' houdt .html (geen 'index.html.txt')")
klopt(sorted(p.name for p in _d507.iterdir()) == ["Taart v1.2.odt"],
      f"U515: 'Taart v1.2' wordt 'Taart v1.2.odt', en '..' maakt niets verborgens ({sorted(p.name for p in _d507.iterdir())})")
(_d507 / "Taart v1.2.odt").rename(_d507 / "Taart.odt")
venster.vraag_tekst = lambda *a, **kw: "."
venster.nieuwe_map()
_punt509 = venster.melding.tekst.text()
venster.vraag_tekst = _oud507
klopt((_d507 / "Taart.odt").exists() and not (_d507 / "Taart").exists() and _gevraagd507 == [len("Recept")],
      f"U507: 'Recept' hernoemen naar 'Taart' wordt 'Taart.odt' ({sorted(p.name for p in _d507.iterdir())}, {_gevraagd507})")
klopt(not (_d507.parent / f"{_d507.name} (2)").exists() and ("punten" in _punt509 or "dots" in _punt509),
      f"U509: een map '.' maakt geen map naast deze ({_punt509!r})")
import errno as _errno508
klopt("teken" in venster.naam_fout(OSError(_errno508.EINVAL, "Invalid argument")) or
      "character" in venster.naam_fout(OSError(_errno508.EINVAL, "Invalid argument")),
      "U508: een naam die de stick niet kent, in gewone woorden (niet 'Invalid argument')")
# U510: een map waar je niet in mag kijken (thuismap van een ander account) is geen 'lege map'.
_nav510 = sys.modules["bugos_files_navigeren"]
_oud510 = _nav510.os.access
_nav510.os.access = lambda p, m: False if str(p) == str(_d507) else _oud510(p, m)
venster.ga_naar(docs)
venster.ga_naar(_d507)
_nav510.os.access = _oud510
klopt(venster.huidig == docs and ("mag je niet" in venster.melding.tekst.text() or "may not" in venster.melding.tekst.text()),
      f"U510: een map zonder leesrechten opent niet als 'lege map' ({venster.melding.tekst.text()!r})")
from PySide6.QtCore import Qt  # noqa: E402
# U511: de plekken links openen ook met Enter (itemActivated), en een klik opent maar één keer.
_it511 = next(venster.zijbalk.item(i) for i in range(venster.zijbalk.count())
              if (venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) or "").startswith("plek:"))
venster.zijbalk.itemActivated.emit(_it511)
klopt(venster.huidig != docs, f"U511: Enter op een plek links opent die plek ({venster.huidig})")
klopt("self.volgnummer" in (ROOT / "system_files/usr/lib/bugos/python/bugos_files_tegels.py").read_text(),
      "U512: voorbeelden: de nieuwste vraag eerst (wat je nu ziet)")
# U519: een bestand op een map in hetzelfde venster slepen (binnenkomen boven het bestand zelf, loslaten op de map).
from PySide6.QtCore import QMimeData as _QMD519, QPointF as _QPF519, QUrl as _QU519
from PySide6.QtGui import QDragEnterEvent as _QDE519, QDragMoveEvent as _QDM519, QDropEvent as _QDR519
_d519 = Path(tempfile.mkdtemp(prefix="bugos-slepen-"))
(_d519 / "brief.txt").write_text("x")
(_d519 / "Werk").mkdir()
venster.show()
venster.ga_naar(_d519)
for _ in range(80):
    app.processEvents()
def _plek519(naam):
    idx = venster.sorteer.mapFromSource(venster.model.index(str(_d519 / naam)))
    return _QPF519(venster.lijst.visualRect(idx).center())
_md519 = _QMD519()
_md519.setUrls([_QU519.fromLocalFile(str(_d519 / "brief.txt"))])
_vp519 = venster.lijst.viewport()
_A = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
_in519 = _QDE519(_plek519("brief.txt").toPoint(), _A, _md519, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
app.sendEvent(_vp519, _in519)
_mv519 = _QDM519(_plek519("Werk").toPoint(), _A, _md519, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
app.sendEvent(_vp519, _mv519)
_dr519 = _QDR519(_plek519("Werk"), _A, _md519, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
app.sendEvent(_vp519, _dr519)
for _ in range(100):
    app.processEvents()
    if (_d519 / "Werk" / "brief.txt").exists():
        break
    __import__("time").sleep(0.02)
klopt(_in519.isAccepted() and (_d519 / "Werk" / "brief.txt").exists(),
      f"U519: een bestand op een map in hetzelfde venster slepen werkt ({_in519.isAccepted()}, {sorted(p.name for p in (_d519 / 'Werk').iterdir())})")
# U521: plakken terwijl er nog iets loopt: niet stil niets doen.
class _Bezig521:
    def isRunning(self):  # noqa: N802
        return True
_oud_klus521 = venster.klus
venster.klus = _Bezig521()
from PySide6.QtWidgets import QApplication as _QA521
_QA521.clipboard().setMimeData(_md519)
(_d519 / "brief.txt").write_text("y")
_md521 = _QMD519()
_md521.setUrls([_QU519.fromLocalFile(str(_d519 / "brief.txt"))])
_QA521.clipboard().setMimeData(_md521)
venster.plak()
_t521 = venster.melding.tekst.text()
venster.klus = _oud_klus521
_QA521.clipboard().clear()
klopt("Even wachten" in _t521 or "One moment" in _t521, f"U521: plakken tijdens een klus zegt 'even wachten' ({_t521!r})")
# U522: een plaatje uit Firefox (https, geen bestand) loslaten: zeggen hoe het wel kan.
_md522 = _QMD519()
_md522.setUrls([_QU519("https://example.org/foto.jpg")])
app.sendEvent(_vp519, _QDE519(_plek519("brief.txt").toPoint(), _A, _md522, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
app.sendEvent(_vp519, _QDR519(_plek519("brief.txt"), _A, _md522, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
_t522 = venster.melding.tekst.text()
klopt("internet" in _t522, f"U522: iets van internet loslaten zegt hoe je het bewaart ({_t522[:50]!r})")
# U520/U523: Ctrl+klik (met 'enkele klik opent') opent niet; Enter met meer gekozen opent alles.
_geopend = []
_oud_open = venster.openen
venster.openen = lambda index=None: _geopend.append("index" if index is not None else "alles")
_idx = venster.sorteer.mapFromSource(venster.model.index(str(_d519 / "brief.txt")))
_oud_mod = _QA521.keyboardModifiers
venster._laatste_muis = __import__("time").monotonic()
_QA521.keyboardModifiers = staticmethod(lambda: Qt.KeyboardModifier.ControlModifier)
venster.geactiveerd(_idx)
_QA521.keyboardModifiers = _oud_mod
_na_ctrl = list(_geopend)
venster._laatste_muis = 0.0
venster.lijst.selectAll()
venster.geactiveerd(_idx)
venster.openen = _oud_open
klopt(_na_ctrl == [] and _geopend == ["alles"], f"U520/U523: Ctrl+klik opent niet; Enter met meer gekozen opent alles ({_geopend})")
venster.hide()
venster.ga_naar(docs)
venster.selecteer(docs / "map")
klopt(not venster.keuzebalk.isHidden() and venster.keuzebalk.knoppen["naam"].isVisibleTo(venster.keuzebalk),
      "kiezen: de knoppenbalk verschijnt, met Naam wijzigen")
klopt(venster.keuzebalk.knoppen["terugzetten"].isHidden(), "kiezen: geen Zet terug buiten de prullenbak")
venster.ga_naar(thuis)
klopt(venster.gekozen() == [] and venster.keuzebalk.isHidden(), "andere map: niets blijft gekozen, balk weg")


class _BezigeKlus:
    def isRunning(self):  # noqa: N802
        return True


venster.show()
venster.klus = _BezigeKlus()
venster.close()
klopt(venster.isVisible() and venster.sluit_na_klus, "sluiten tijdens kopiëren: venster wacht tot het klaar is")
venster.klus = None
venster._klus_klaar(1, "", False)
for _ in range(20):
    app.processEvents()
klopt(not venster.isVisible(), "sluiten tijdens kopiëren: na het kopiëren gaat het venster vanzelf dicht")
venster.sluit_na_klus = False
venster.show()
# ongedaan maken dat niet lukt (het ding is intussen weg uit de prullenbak): geen 'Teruggezet.'
venster.laatst_weg = [(thuis / ".local" / "share" / "Trash" / "files" / "bestaat-niet.txt",
                       thuis / ".local" / "share" / "Trash" / "info" / "bestaat-niet.txt.trashinfo")]
venster.ongedaan()
klopt("niet terug" in venster.melding.tekst.text(), "ongedaan maken dat mislukt: zegt dat het niet lukte")

# kopiëren en plakken via het venster
klopt(venster.plak_knop.isHidden(), "plakken: geen knop zolang er niets gekopieerd is")
venster.ga_naar(docs)
for _ in range(50):
    app.processEvents()
venster.selecteer(docs / "map")
venster.kopieer()
app.processEvents()
klopt(not venster.plak_knop.isHidden(), "plakken: knop verschijnt na Kopiëren")
venster.ga_naar(doel)
venster.plak()
if venster.klus:
    venster.klus.wait(10000)
for _ in range(20):
    app.processEvents()
klopt((doel / "map (3)" / "binnen.txt").read_text() == "binnenin" and (docs / "map").exists(),
      "plakken: kopie als 'map (3)', het origineel blijft staan")
venster.terug()
venster.open_prullenbak()
klopt(venster.in_prullenbak and venster.lijst.model() is venster.bak_model, "venster: prullenbak opent")
venster.terug()
klopt(not venster.in_prullenbak and venster.huidig == docs, "venster: terug uit de prullenbak")

# 11. een USB-stick in het venster (nep-lijstje dat naar een echte map wijst)
import json  # noqa: E402

stick = TMP / "stick"
(stick / "Foto's").mkdir(parents=True)
nep_bestand = TMP / "lsblk.json"
nep_bestand.write_text(json.dumps({"blockdevices": [
    {"name": "sdx", "path": "/dev/sdx", "type": "disk", "size": 16000000000, "rm": True, "hotplug": True,
     "tran": "usb", "children": [
         {"name": "sdx1", "path": "/dev/sdx1", "type": "part", "size": 16000000000, "fstype": "exfat",
          "label": "Stick van Bugie", "fsavail": 12000000000, "fssize": 16000000000, "mountpoints": [str(stick)]}]}]}))
os.environ["BUGOS_LSBLK"] = str(nep_bestand)
venster.vul_zijbalk()
klopt([x.naam for x in venster.lijst_schijven] == ["Stick van Bugie"], "venster: de stick staat in de zijbalk")
# The sidebar shows each drive with its size at the right, starting with the system drive; 'Deze computer' is no
# longer one of the drives: it is 'Opslag' at the bottom, next to the trash.
from bugos_files_onderdelen import EXTRA_ROL  # noqa: E402

_z = {venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole): venster.zijbalk.item(i)
      for i in range(venster.zijbalk.count())}
_stick_item = _z.get("schijf:/dev/sdx1")
klopt("systeem" in _z and _z["systeem"].text() == "Systeemschijf" and bool(_z["systeem"].data(EXTRA_ROL))
      and _stick_item is not None and _stick_item.data(EXTRA_ROL) == "16 GB" and "computer" not in _z,
      f"zijbalk: Systeemschijf and the stick, each with its size ({_stick_item.data(EXTRA_ROL) if _stick_item else None}); "
      "no 'Deze computer' among the drives")
klopt([venster.bak_lijst.item(i).text() for i in range(venster.bak_lijst.count())] == ["Opslag", "Prullenbak"],
      "zijbalk: Opslag and Prullenbak at the bottom")
venster.zijbalk_klik(_z["systeem"])
klopt(venster.huidig == Path("/") and [it.data(Qt.ItemDataRole.UserRole) for it in venster.zijbalk.selectedItems()]
      == ["systeem"], "zijbalk: the system drive opens the top of the computer, and lights up there")
venster.onder_klik(venster.bak_lijst.item(0))
klopt(venster.in_computer and [it.text() for it in venster.bak_lijst.selectedItems()] == ["Opslag"],
      "zijbalk: Opslag at the bottom opens the storage page and lights up")
venster.onder_klik(venster.bak_lijst.item(1))
klopt(venster.in_prullenbak and [it.text() for it in venster.bak_lijst.selectedItems()] == ["Prullenbak"],
      "zijbalk: Prullenbak at the bottom still opens the trash")
from PySide6.QtCore import QEventLoop as _QEL, QTimer as _QT  # noqa: E402
venster.open_computer()
_lus0 = _QEL()   # a real event loop: the storage page made above is really deleted (deleteLater) by now
_QT.singleShot(100, _lus0.quit)
_lus0.exec()
klopt(venster.in_computer and venster.stapel.currentWidget() is venster.computer
      and venster.plek_naam() == "Opslag", "Opslag (was Deze computer): de pagina opent")
tegels = [x for x in venster.computer.widget().findChildren(b.SchijfRij) if x.property("systeem") != "true"]
klopt(len(tegels) == 1 and tegels[0].uitwerp_knop is not None and tegels[0].meer is not None,
      "Deze computer: de stick, met 'Veilig verwijderen' en een knop voor meer")
menu = venster.schijf_menu(venster.lijst_schijven[0])
klopt([a.text() for a in menu.actions() if a.text()] == ["Openen", "Naam wijzigen…", "Controleren en repareren",
                                                          "Leegmaken (alles wissen)…", "Veilig verwijderen"],
      "beheer: openen, naam wijzigen, repareren, leegmaken, veilig verwijderen")
windows = sch.Schijf("/dev/nvme0n1p3", "Windows", "intern", "/dev/nvme0n1", "/dev/nvme0n1p3", fs="ntfs")
klopt("Leegmaken (alles wissen)…" not in [a.text() for a in venster.schijf_menu(windows).actions()],
      "beheer: een interne schijf (Windows) kun je hier niet wissen")
_gewist: list = []
_oud_vraag, _oud_beheer = venster.vraag_ja, venster.beheer
venster.vraag_ja = lambda *a, **kw: True
_stappen: list = []
venster.beheer = lambda x, *a, **kw: (_gewist.append(x.apparaat), _stappen.append(str(a[0]) if a else ""))
andere = sch.Schijf("/dev/sdq1", "Andere stick", "stick", "/dev/sdq", "/dev/sdq1", fs="vfat")
venster.leegmaak_schijf(andere)                     # zit er niet (meer) in
venster.leegmaak_schijf(windows)                    # intern: nooit
venster.leegmaak_schijf(venster.lijst_schijven[0])  # de stick die er echt in zit
venster.vraag_ja, venster.beheer = _oud_vraag, _oud_beheer
klopt(_gewist == ["/dev/sdx1"], "leegmaken: alleen de stick die er nu echt in zit (geen andere, geen interne)")
# U386: 'Veilig verwijderen' terwijl dit venster nog kopieert: wachten. U387: een schijf die een ander account opende.
class _BezigeKlus:
    def isRunning(self):  # noqa: N802
        return True


_oud_klus = venster.klus
venster.klus = _BezigeKlus()
_bezig_voor = set(venster.bezig)
venster.uitwerpen("/dev/sdx")
_uit_bezig = "/dev/sdx" in venster.bezig
venster.klus = _oud_klus
klopt(not _uit_bezig and "Even wachten" in venster.melding.tekst.text(),
      f"U386: 'Veilig verwijderen' tijdens het kopiëren wacht ({venster.melding.tekst.text()!r})")
venster.ga_naar(Path("/run/media/iemand-anders/FOTOS"))
klopt("iemand-anders" in venster.melding.tekst.text(),
      f"U387: een stick die een ander account opende: dat wordt gezegd ({venster.melding.tekst.text()!r})")
# U369: 'In gebruik nemen': terwijl je een naam kiest, zit er een andere stick op dezelfde plek (sdx, met bestanden):
# niets wissen.
_leeg = sch.Schijf("/dev/sdx", "USB-stick (16 GB)", "stick", "/dev/sdx", "/dev/sdx", grootte=16000000000, nieuw=True)
_oud_vt, _oud_beheer2 = venster.vraag_tekst, venster.beheer
venster.vraag_tekst = lambda *a, **kw: "Nieuw"
_klaar: list = []
venster.beheer = lambda x, *a, **kw: _klaar.append(x.station)
venster.neem_in_gebruik(_leeg)
venster.vraag_tekst, venster.beheer = _oud_vt, _oud_beheer2
klopt(_klaar == [], f"U369: 'In gebruik nemen' wist geen andere stick die intussen op dezelfde plek zit ({_klaar})")
# U058: exFAT kent hoogstens 11 tekens; "Stick van Bugie" (15) zou het wissen laten mislukken, dus een kortere naam.
klopt(_stappen and "Stick van Bugie" not in _stappen[0] and "USB-stick" in _stappen[0],
      "U058: leegmaken van een stick met een lange naam (15 tekens) gebruikt een naam die exFAT kent")
_sys = [x for x in venster.computer.widget().findChildren(b.SchijfRij) if x.property("systeem") == "true"]
klopt(venster.ruimte_balk is not None and venster.status.text() == "1 USB-stick of schijf aangesloten",
      "Deze computer: ruimte bovenaan, en 1 aangesloten (C-09a: zegt wat er aangesloten is)")
from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402

klopt(tegels[0].focusPolicy() == Qt.FocusPolicy.StrongFocus and tegels[0].accessibleName() == "Stick van Bugie",
      "toetsenbord: de stick-rij is met Tab te bereiken en heeft een naam voor schermlezers")
_geopend = []
tegels[0].geklikt.connect(lambda: _geopend.append(1))
tegels[0].keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
klopt(_geopend == [1] and venster.huidig == stick, "toetsenbord: Enter op de stick-rij opent hem")
venster.open_computer()
tegels = [x for x in venster.computer.widget().findChildren(b.SchijfRij) if x.property("systeem") != "true"]
tegels[0].geklikt.emit()
klopt(venster.huidig == stick and not venster.in_computer and not venster.uitwerp_knop.isHidden()
      and venster.plek_naam() == "Stick van Bugie", "stick openen: naam bovenin en 'Veilig verwijderen'")
venster.terug()
klopt(venster.in_computer, "terug: weer op Deze computer")
venster.ga_naar(stick / "Foto's")
nep_bestand.write_text(json.dumps({"blockdevices": []}))
venster.vul_zijbalk()
klopt(venster.huidig == thuis and "eruit gehaald" in venster.melding.tekst.text(),
      "stick eruit getrokken: terug naar Thuis, met een melding")
os.environ["BUGOS_LSBLK"] = ""
venster.vul_zijbalk()
venster.open_computer()
for _ in range(20):
    app.processEvents()
leeg = [x for x in venster.computer.widget().findChildren(b.SchijfRij) if x.property("leeg") == "true"]
klopt(len(leeg) == 1, "Deze computer zonder stick: 'Steek een USB-stick in' (en verder niets)")
# U077: 'Ruimte maken > Prullenbak leegmaken' op Deze computer: je blijft op Deze computer, en Terug klopt.
(thuis / "weg-ermee.txt").write_text("x")
b.naar_prullenbak(thuis / "weg-ermee.txt")
_terug_voor = list(venster.terug_lijst)
venster.vraag_ja = lambda *a, **kw: True
venster.leegmaken()
klopt(venster.in_computer and not venster.in_prullenbak and venster.terug_lijst == _terug_voor
      and not b.prullenbak_inhoud(), "U077: prullenbak leegmaken vanaf Deze computer: je blijft daar, Terug klopt")

# 12. opdrachten op de achtergrond (openen, veilig verwijderen): het venster loopt niet vast
from PySide6.QtCore import QElapsedTimer  # noqa: E402


def wacht_op(stappen, laatste=None):
    uitslag = []
    venster.draai(stappen, lambda ok, _uit: uitslag.append(ok), laatste)
    klok = QElapsedTimer()
    klok.start()
    while not uitslag and klok.elapsed() < 10000:
        app.processEvents()
    return uitslag[0] if uitslag else None


klopt(wacht_op([["true"], ["true"]], ["false"]) is True, "achtergrond: alles gelukt (de laatste stap mag mislukken)")
klopt(wacht_op([["true"], ["false"], ["true"]]) is False, "achtergrond: stopt bij een stap die mislukt")
klopt(wacht_op([["bestaat-niet-bugos"]]) is False, "achtergrond: een programma dat er niet is, geeft netjes 'mislukt'")
# U207: het venster sluiten terwijl een schijf klaargemaakt of gewist wordt: wachten, daarna vanzelf dicht.
venster.show()
venster.bezig.add("/dev/sdq1")
venster.close()
_bleef = venster.isVisible()
venster.bezig.discard("/dev/sdq1")
venster._na_schijfklus(True)
app.processEvents()
klopt(_bleef and not venster.isVisible(), "U207: sluiten tijdens een schijfklus: eerst afmaken, dan vanzelf dicht")
venster.sluit_na_klus = False
venster.show()
# U141: naam wijzigen of repareren mislukt: de schijf gaat toch weer open (de laatste stap draait altijd).
_teken = TMP / "weer-open"
_uit: list = []
venster.draai([["false"]], lambda ok, _u: _uit.append(ok), altijd=["touch", str(_teken)])
_k = QElapsedTimer()
_k.start()
while not _uit and _k.elapsed() < 10000:
    app.processEvents()
klopt(_uit == [False] and _teken.exists(), "U141: mislukt het hernoemen of repareren, dan gaat de schijf toch weer open")

# ============================================================== C: bevindingen uit de VM-test (tester C2) ===
from PySide6.QtCore import QPoint, QPointF  # noqa: E402
from PySide6.QtGui import QContextMenuEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

_c = TMP / "c-test"
(_c / "Map A").mkdir(parents=True)
(_c / "brief.txt").write_text("hallo")
(_c / "foto.jxl").write_bytes(b"\xff\x0a")   # geen echte JPEG XL: alleen de naam telt hier
venster.resize(1120, 740)
venster.show()
venster.ga_naar(_c)
for _ in range(80):
    app.processEvents()


def _teksten(m) -> list[str]:
    return [a.text() for a in m.actions() if a.text()]


def _idx(naam):
    return venster.sorteer.mapFromSource(venster.model.index(str(_c / naam)))


# C-01: het menu op een tegel en op het lege vlak, zoals in de Verkenner van Windows.
_punt = venster.lijst.visualRect(_idx("brief.txt")).center()
_m = venster.maak_menu(_punt)
klopt(_teksten(_m) == ["Openen", "Openen met", "Inpakken als zip", "Inpakken als…", "Knippen", "Kopiëren",
                       "Naam wijzigen", "Weggooien", "Eigenschappen"] and venster.gekozen() == [_c / "brief.txt"],
      f"C-01: rechts op een bestand: Openen, Openen met, Inpakken als zip, Inpakken als…, Knippen, Kopiëren, "
      f"Naam wijzigen, "
      f"Prullenbak, Eigenschappen ({_teksten(_m)})")
# Een zip: ook 'Alles uitpakken' (zoals Windows). Beide gaan naar bugos-uitpakken.
import zipfile as _zipfile  # noqa: E402
with _zipfile.ZipFile(_c / "pakket.zip", "w") as _z:
    _z.writestr("a.txt", "a")
for _ in range(40):
    app.processEvents()
_m = venster.maak_menu(venster.lijst.visualRect(_idx("pakket.zip")).center())
klopt(_teksten(_m)[:4] == ["Openen", "Openen met", "Alles uitpakken", "Inpakken als zip"],
      f"rechts op een zip: 'Alles uitpakken' ({_teksten(_m)})")
import bugos_files_bewerken as _bew_zip  # noqa: E402
_zip_gestart: list = []
_zip_oud = _bew_zip.start
_bew_zip.start = lambda *cmd: _zip_gestart.append(cmd) or True
_acties = {a.text(): a for a in _m.actions()}
_acties["Alles uitpakken"].trigger()
_acties["Inpakken als zip"].trigger()
_acties["Inpakken als…"].trigger()
_bew_zip.start = _zip_oud
klopt(_zip_gestart == [("bugos-uitpakken", "--uitpakken", str(_c / "pakket.zip")),
                       ("bugos-uitpakken", "--inpakken", str(_c / "pakket.zip")),
                       ("bugos-uitpakken", "--inpakken-als", str(_c / "pakket.zip"))],
      f"'Alles uitpakken', 'Inpakken als zip' and 'Inpakken als…' start Archives ({_zip_gestart})")
(_c / "pakket.zip").unlink()
for _ in range(40):
    app.processEvents()

# Games with Proton: on an .exe, "Start as game (Proton)" (bugos-exe --game) when umu-run is there; a remembered game
# (games.list) gets "Start as program (Wine)" (bugos-exe --wine) instead. Without umu-run: neither.
import shutil as _shutil_game  # noqa: E402
(_c / "Spel.exe").write_bytes(b"MZ")
for _ in range(40):
    app.processEvents()
_which_oud = _shutil_game.which
_shutil_game.which = lambda naam, *a, **k: "/usr/bin/umu-run" if naam == "umu-run" else _which_oud(naam, *a, **k)
_m = venster.maak_menu(venster.lijst.visualRect(_idx("Spel.exe")).center())
_acties = {a.text(): a for a in _m.actions()}
_game_gestart: list = []
_bew_zip.start = lambda *cmd: _game_gestart.append(cmd) or True
if "Starten als game (Proton)" in _acties:
    _acties["Starten als game (Proton)"].trigger()
klopt(_game_gestart == [("bugos-exe", "--game", str((_c / "Spel.exe").resolve()))]
      and "Starten als programma (Wine)" not in _acties,
      f"an .exe: 'Starten als game (Proton)' starts bugos-exe --game ({_teksten(_m)}, {_game_gestart})")
_lijst_game = Path(os.environ["XDG_DATA_HOME"]) / "bugos" / "games.list"
_lijst_game.parent.mkdir(parents=True, exist_ok=True)
_lijst_game.write_text(f"{(_c / 'Spel.exe').resolve()}\t{TMP / 'Games' / 'Spel'}\n")
_m = venster.maak_menu(venster.lijst.visualRect(_idx("Spel.exe")).center())
_acties = {a.text(): a for a in _m.actions()}
_game_gestart.clear()
if "Starten als programma (Wine)" in _acties:
    _acties["Starten als programma (Wine)"].trigger()
klopt(_game_gestart == [("bugos-exe", "--wine", str((_c / "Spel.exe").resolve()))]
      and "Starten als game (Proton)" not in _acties,
      f"a remembered game: 'Starten als programma (Wine)' starts bugos-exe --wine ({_teksten(_m)})")
_shutil_game.which = lambda naam, *a, **k: None if naam == "umu-run" else _which_oud(naam, *a, **k)
_m = venster.maak_menu(venster.lijst.visualRect(_idx("Spel.exe")).center())
klopt(not any("Proton" in x or "(Wine)" in x for x in _teksten(_m)),
      f"without umu-run: no game choice in the menu ({_teksten(_m)})")
_shutil_game.which = _which_oud
_bew_zip.start = _zip_oud
_lijst_game.unlink()
(_c / "Spel.exe").unlink()
for _ in range(40):
    app.processEvents()
QApplication.clipboard().clear()
_leeg_punt = QPoint(venster.lijst.viewport().width() - 5, venster.lijst.viewport().height() - 5)
_m = venster.maak_menu(_leeg_punt)
klopt(_teksten(_m) == ["Nieuwe map", "Nieuw tekstbestand", "Vastmaken aan Snelle toegang", "Sorteren op"]
      and venster.gekozen() == [],
      f"C-01: rechts op het lege vlak: Nieuwe map, Nieuw tekstbestand, Vastmaken, Sorteren (zonder Plakken) "
      f"({_teksten(_m)})")
venster.lijst.setCurrentIndex(_idx("Map A"))
venster.kopieer()
app.processEvents()
_m = venster.maak_menu(_leeg_punt)
klopt("Plakken" in _teksten(_m), f"C-01: met iets gekopieerd staat Plakken in het menu van het lege vlak ({_teksten(_m)})")
venster.open_prullenbak()
klopt(_teksten(venster.maak_menu(QPoint(5, 5))) == ["Zet terug", "Prullenbak leegmaken"],
      "C-01: in de prullenbak: Zet terug en Leegmaken")
venster.ga_naar(_c)
for _ in range(40):
    app.processEvents()
# C-01: het menu komt bij het LOSLATEN van de rechterknop (op Wayland ging een menu bij het indrukken meteen dicht);
# Qt's eigen muis-contextmenu (bij het indrukken) wordt ingeslikt.
_gevraagd: list = []
_oud_menu = venster.menu
venster.menu = lambda punt, toetsenbord=False, globaal=None: _gevraagd.append((punt, globaal))
_vp = venster.lijst.viewport()
_cm = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, _punt, _vp.mapToGlobal(_punt))
QApplication.sendEvent(_vp, _cm)
_na_indrukken = list(_gevraagd)
for _soort in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
    QApplication.sendEvent(_vp, QMouseEvent(_soort, QPointF(_punt), QPointF(_vp.mapToGlobal(_punt)),
                                            Qt.MouseButton.RightButton,
                                            Qt.MouseButton.RightButton if _soort == QEvent.Type.MouseButtonPress
                                            else Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
for _ in range(10):
    app.processEvents()
venster.menu = _oud_menu
klopt(_na_indrukken == [] and len(_gevraagd) == 1 and _gevraagd[0][0] == _punt,
      f"C-01: het menu opent bij het loslaten van de rechterknop, niet bij het indrukken ({_na_indrukken}, {_gevraagd})")
# C-01: ook het lege vlak van een lege map heeft een menu.
_l = TMP / "c-leeg"
_l.mkdir()
venster.ga_naar(_l)
for _ in range(40):
    app.processEvents()
_gevraagd.clear()
venster.menu = lambda punt, toetsenbord=False, globaal=None: _gevraagd.append((punt, globaal))
for _soort in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
    QApplication.sendEvent(venster.leeg, QMouseEvent(_soort, QPointF(20, 20), QPointF(20, 20),
                                                     Qt.MouseButton.RightButton, Qt.MouseButton.NoButton,
                                                     Qt.KeyboardModifier.NoModifier))
for _ in range(10):
    app.processEvents()
venster.menu = _oud_menu
klopt(venster.stapel.currentWidget() is venster.leeg and len(_gevraagd) == 1 and _gevraagd[0][0] is None,
      f"C-01: rechts in een lege map: het menu van de map ({_gevraagd})")
# C-01: Sorteren op grootte: mappen vooraan, dan het grootste bestand.
venster.ga_naar(_c)
(_c / "groot.txt").write_text("x" * 50000)
for _ in range(60):
    app.processEvents()
venster.sorteer_op("grootte")
_volgorde = [venster.sorteer.index(i, 0, venster.lijst.rootIndex()).data() for i in
             range(venster.sorteer.rowCount(venster.lijst.rootIndex()))]
venster.sorteer_op("naam")
klopt(_volgorde[:2] == ["Map A", "groot.txt"], f"C-01: Sorteren op grootte: mappen eerst, dan het grootste ({_volgorde})")
# C-01: Openen met: apps uit mimeinfo.cache die dit soort bestand kunnen openen (geen verborgen apps).
_apps = thuis / ".local" / "share" / "applications"
_apps.mkdir(parents=True, exist_ok=True)
(_apps / "mimeinfo.cache").write_text("[MIME Cache]\ntext/plain=kladblok.desktop;geheim.desktop;\n")
(_apps / "kladblok.desktop").write_text("[Desktop Entry]\nType=Application\nName=Kladblok\nExec=kladblok %f\n")
(_apps / "geheim.desktop").write_text("[Desktop Entry]\nType=Application\nName=Geheim\nNoDisplay=true\nExec=g\n")
from bugos_files_bewerken import openen_met_apps  # noqa: E402

_om = [n for n, _p in openen_met_apps(_c / "brief.txt")]
klopt("Kladblok" in _om and "Geheim" not in _om, f"C-01: Openen met: de apps voor tekst, zonder verborgen ({_om})")
# D-01: een .exe (of .msi/.deb/.rpm) dubbelklikken gaat rechtstreeks naar BugOS' eigen helper, niet via kde-open
# (KIO weigerde: "het starten van uitvoerbare bestanden is niet toegestaan"). En 'Openen met' noemt die helper, ook al
# is zijn .desktop-bestand verborgen voor het startmenu.
import bugos_files_venster as _fv  # noqa: E402

(_c / "npp.8.7.1.Installer.x64.exe").write_bytes(b"MZ")
(_c / "hello_2.10_amd64.DEB").write_bytes(b"!<arch>")
for _ in range(80):   # het model ziet nieuwe bestanden pas na een paar rondjes van de event-loop
    app.processEvents()
_gestart: list = []
_oud_start, _oud_open = _fv.start, _fv.QDesktopServices.openUrl
_fv.start = lambda *cmd: (_gestart.append(cmd), True)[1]
_fv.QDesktopServices.openUrl = staticmethod(lambda url: _gestart.append(("openUrl", url.toLocalFile())))
for _naam in ("npp.8.7.1.Installer.x64.exe", "hello_2.10_amd64.DEB", "brief.txt"):
    _idx_ = venster.sorteer.mapFromSource(venster.model.index(str(_c / _naam)))
    venster.openen(_idx_)
_fv.start, _fv.QDesktopServices.openUrl = _oud_start, _oud_open
klopt(_gestart == [("bugos-exe", str(_c / "npp.8.7.1.Installer.x64.exe")),
                   ("bugos-package", str(_c / "hello_2.10_amd64.DEB")),
                   ("openUrl", str(_c / "brief.txt"))],
      f"D-01: .exe naar bugos-exe, .deb naar bugos-package, de rest zoals altijd ({_gestart})")
(_apps / "mimeinfo.cache").write_text("[MIME Cache]\ntext/plain=kladblok.desktop;geheim.desktop;\n"
                                      "application/x-msdownload=bugos-exe.desktop;\n"
                                      "application/vnd.microsoft.portable-executable=bugos-exe.desktop;\n"
                                      "application/x-ms-dos-executable=bugos-exe.desktop;\n")
(_apps / "bugos-exe.desktop").write_text((ROOT / "system_files/usr/share/applications/bugos-exe.desktop").read_text())
_om = [n for n, _p in openen_met_apps(_c / "npp.8.7.1.Installer.x64.exe")]
klopt(any("Windows" in n for n in _om), f"D-01: Openen met bij een .exe: Windows-programma (BugOS) staat erbij ({_om})")
# Weer weg: de tests hierna tellen wat er in deze map staat.
(_c / "npp.8.7.1.Installer.x64.exe").unlink()
(_c / "hello_2.10_amd64.DEB").unlink()
for _ in range(40):
    app.processEvents()
_sd = (ROOT / "system_files/usr/bin/bugos-start-data").read_text(encoding="utf-8")
klopt('".exe": "bugos-exe"' in _sd and '".deb": "bugos-package"' in _sd,
      "D-01: ook een .exe uit 'Recent' in het startmenu gaat naar bugos-exe (niet via xdg-open)")
# C-02: een nieuw tekstbestand (leeg, .txt erbij), en nooit een bestaand bestand overschrijven.
_oud_vt = venster.vraag_tekst
_vragen: list = []
venster.vraag_tekst = lambda titel, vraag, tekst, ok="", kies_tot=None: (_vragen.append((tekst, kies_tot)),
                                                                        "Boodschappen")[1]
venster.nieuw_tekstbestand()
venster.nieuw_tekstbestand()
venster.vraag_tekst = _oud_vt
klopt((_c / "Boodschappen.txt").read_text() == "" and (_c / "Boodschappen (2).txt").exists()
      and _vragen[0] == ("Nieuw tekstbestand.txt", len("Nieuw tekstbestand")),
      f"C-02: Nieuw tekstbestand: leeg, .txt erbij, naam vooraf gekozen, en geen overschrijven ({_vragen[:1]})")
klopt(not venster.tekst_knop.isHidden(), "C-02: een knop 'Nieuw tekstbestand' naast 'Nieuwe map'")
# The new file is chosen a moment later; if you went to another folder meanwhile, nothing is chosen there.
from PySide6.QtCore import QEventLoop as _Lus, QTimer as _Klok  # noqa: E402
_terug_naar = venster.huidig
venster.ga_naar(docs)
_l = _Lus()
_Klok.singleShot(600, _l.quit)
_l.exec()
klopt(venster.gekozen() == [], f"a late choice of a new file does not land in another folder ({venster.gekozen()})")
venster.ga_naar(_terug_naar)
for _ in range(40):
    app.processEvents()
# C-03: in een gewoon venster (1120 px) houden Plakken en Prullenbak leegmaken hun woord.
venster.resize(1120, 740)
for _ in range(20):
    app.processEvents()
venster.pas_knoppen()
klopt(not venster.plak_knop.isHidden() and venster.plak_knop.text() == "Plakken",
      f"C-03: 'Plakken' met zijn woord bij 1120 px ({venster.plak_knop.text()!r})")
venster.open_prullenbak()
for _ in range(10):
    app.processEvents()
klopt(venster.leeg_knop.text() == "Prullenbak leegmaken",
      f"C-03: 'Prullenbak leegmaken' met zijn woord ({venster.leeg_knop.text()!r})")
venster.ga_naar(_c)
# C-04: een melding van de ene map staat niet meer in de volgende.
venster.melding.toon("2 dingen gekopieerd.")
venster.ga_naar(_c / "Map A")
klopt(venster.melding.isHidden(), "C-04: naar een andere map: de melding van de vorige map is weg")
venster.melding.toon("Iets")
venster.open_computer()
klopt(venster.melding.isHidden(), "C-04: ook naar Deze computer")
venster.ga_naar(_c)
# C-05: JPEG XL heet net als andere foto's zonder extensie, en krijgt (als Qt hem kan lezen) een voorbeeldje.
klopt(b.toon_naam("vakantie.jxl", False) == "vakantie" and ".jxl" in b.AFBEELDING,
      "C-05: een .jxl-foto toont zijn naam zonder extensie, net als een .jpg")
# C-06: vensternamen: altijd '<plek> - Bestanden', met de naam uit de zijbalk.
venster.ga_naar(thuis)
_t_thuis = venster.windowTitle()
venster.open_prullenbak()
_t_bak = venster.windowTitle()
venster.open_computer()
_t_pc = venster.windowTitle()
venster.ga_naar(_c)
klopt((_t_thuis, _t_bak, _t_pc, venster.windowTitle()) ==
      ("Thuis - Bestanden", "Prullenbak - Bestanden", "Opslag - Bestanden", "c-test - Bestanden"),
      f"C-06: vensternamen ({_t_thuis!r}, {_t_bak!r}, {_t_pc!r}, {venster.windowTitle()!r})")
# C-08: na een vraag staat de focus weer op de tegels (niet op 'Thuis' in het pad).
import bugos_shell  # noqa: E402

venster.activateWindow()
for _ in range(10):
    app.processEvents()
_oud_exec = bugos_shell.VraagDialoog.exec
bugos_shell.VraagDialoog.exec = lambda self: 0
venster.pad_lay.itemAt(0).widget().setFocus()
import bugos_files_bewerken as _bew8  # noqa: E402

_bew8.Bewerken.vraag_ja(venster, "Echt?", "Zeker weten?", "Ja")   # (venster.vraag_ja is hierboven vervangen)
bugos_shell.VraagDialoog.exec = _oud_exec
klopt(venster.focusWidget() is venster.lijst, f"C-08: na een vraag de focus op de tegels ({venster.focusWidget()})")
# C-07: een BugOS-vraag is een dialoog met alleen een kruisje, en een vaste maat (dan geen 'maximaliseren').
_vd = bugos_shell.VraagDialoog(venster, "Nieuwe map", "Naam van de map:", "Maken", veld=True, waarde="x")
_vl = _vd.windowFlags()
_vd.show()
app.processEvents()
klopt(bool(_vl & Qt.WindowType.WindowCloseButtonHint) and not _vl & Qt.WindowType.WindowMinimizeButtonHint
      and not _vl & Qt.WindowType.WindowMaximizeButtonHint and _vd.minimumSize() == _vd.maximumSize(),
      f"C-07: een vraag heeft alleen een kruisje en een vaste maat ({_vd.minimumSize()}, {_vd.maximumSize()})")
_vd.close()
# C-09: Deze computer.
venster.open_computer()
for _ in range(20):
    app.processEvents()
from PySide6.QtCore import QEvent as _QE  # noqa: E402

app.sendPostedEvents(None, _QE.Type.DeferredDelete.value)   # the rows of earlier visits are still waiting to go
_sys = [x for x in venster.computer.widget().findChildren(b.SchijfRij) if x.property("systeem") == "true"]
klopt(len(_sys) == 1 and _sys[0].meer is None and _sys[0].balk is not None,
      "This computer: BugOS itself is the first drive (like C: in Windows), with a usage bar")
_sys[0].geklikt.emit()
klopt(venster.huidig == Path("/") and not venster.in_computer, "This computer: clicking the system drive opens /")
venster.open_computer()
from PySide6.QtWidgets import QLabel  # noqa: E402

klopt(venster.status.text() == "" and any(lb.text() == "Geen USB-stick aangesloten"
                                          for lb in venster.computer.widget().findChildren(QLabel)),
      f"C-09a: geen 'Niets aangesloten' onder de titel; 'Geen USB-stick aangesloten' in het kopje ({venster.status.text()!r})")
venster.ruimte = {"afbeeldingen": 0, "videos": 0, "documenten": 0, "muziek": 0, "downloads": 0, "prullenbak": 0}
venster.toon_ruimte()
_leg = [k.text() for k in venster.legenda.items]
klopt(any(x.startswith("Al het andere") for x in _leg) and not any(x.startswith("BugOS en apps") for x in _leg),
      f"C-09b: de grijze rest heet 'Al het andere', niet nog een keer 'BugOS en apps' ({_leg})")
_gestart: list = []
import bugos_files_computer as _bfc  # noqa: E402

_oud_start = _bfc.start
_bfc.start = lambda *a: _gestart.append(a)
from bugos_ui import Knop  # noqa: E402

_ak = next(k for k in venster.computer.widget().findChildren(Knop) if k.text() == "Apps verwijderen die je niet gebruikt")
_ak.click()
_bfc.start = _oud_start
klopt(_gestart == [("bugos-store", "--mijn-apps")], f"C-09e: 'Apps verwijderen' opent de Winkel bij Mijn apps ({_gestart})")
# Stond de Winkel al open, dan bleef hij op Wayland achter Bestanden staan (de knop 'deed niets'): zonder startbewijs
# haalt een KWin-scriptje het open venster naar voren.
import bugos_base as _bb  # noqa: E402
_ui = (ROOT / "system_files/usr/lib/bugos/python/bugos_ui.py").read_text(encoding="utf-8")
_vs = _bb.naar_voren_script(4321)
klopt("naar_voren_script(os.getpid())" in _ui and "w.pid === 4321" in _vs and "workspace.activeWindow = w" in _vs,
      "C-09e: een open Winkel komt naar voren, ook zonder startbewijs (KWin-script)")
_oud_tel = venster.tel_grootste
venster.tel_grootste = lambda opnieuw=False: None
venster.toon_grootste()
venster.tel_grootste = _oud_tel
klopt(venster.grootste_kaart.property("uitgelicht") == "true",
      "C-09d: 'Zien wat ruimte inneemt' laat de lijst oplichten (en schuift erheen)")
# C-09c: niets op de pagina houdt het muiswiel tegen (geen schuifje, keuzelijst of eigen schuifvlak): het wiel boven
# een regel of kaart schuift zo de hele pagina. (Een nagemaakt wiel-event gaat in Qt niet naar de ouder, dus we kijken
# naar wat er op de pagina staat.)
from PySide6.QtWidgets import QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox, QComboBox, QWidget  # noqa: E402,E501

_pagina = venster.computer.widget()
_eters = [w for w in _pagina.findChildren(QWidget) if isinstance(w, (QAbstractScrollArea, QAbstractSlider,
                                                                     QAbstractSpinBox, QComboBox))]
klopt(not _eters, f"C-09c: niets op Deze computer vangt het muiswiel zelf ({_eters})")
venster.resize(1120, 740)

# Mooier (2026-12): vaste mappen met hun naam uit de zijbalk, en een lege map met een plaatje en een knop.
_foto = thuis / "Pictures"   # zonder user-dirs.dirs: de standaardnaam
_foto.mkdir(exist_ok=True)
(_foto / "Zomer").mkdir(exist_ok=True)
(thuis / "Agenda").mkdir(exist_ok=True)
klopt(b.plek_namen().get(str(_foto)) == "Afbeeldingen", "Pictures heet in beeld 'Afbeeldingen'")
klopt(str(thuis) not in b.plek_namen(), "Thuis staat er niet in (die heet al zo in het pad)")
venster.ga_naar(_foto)
for _ in range(50):
    app.processEvents()
klopt(venster.plek_naam() == "Afbeeldingen", f"het pad bovenin zegt 'Afbeeldingen' ({venster.plek_naam()})")
klopt(_foto.name == "Pictures", "de map zelf houdt zijn echte naam")
venster.ga_naar(thuis)
for _ in range(80):
    app.processEvents()
_rijen = [venster.sorteer.index(i, 0, venster.lijst.rootIndex()).data(b.PAD_ROL)
          for i in range(venster.sorteer.rowCount(venster.lijst.rootIndex()))]
_rijen = [Path(r).name for r in _rijen if r]
klopt("Pictures" in _rijen and "Agenda" in _rijen and _rijen.index("Pictures") < _rijen.index("Agenda"),
      f"sorteren op de naam in beeld: Afbeeldingen voor Agenda ({_rijen})")
venster.zoek.setText("afbeel")
for _ in range(50):
    app.processEvents()
_gevonden = [Path(venster.sorteer.index(i, 0, venster.lijst.rootIndex()).data(b.PAD_ROL) or "").name
             for i in range(venster.sorteer.rowCount(venster.lijst.rootIndex()))]
klopt(_gevonden == ["Pictures"], f"zoeken op 'afbeel' vindt Pictures ({_gevonden})")
venster.zoek.clear()
# Column view (like the Finder on a Mac): an option next to the tiles, kept for the next window.
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QListView  # noqa: E402

from bugos_files_plekken import PAD_ROL  # noqa: E402

(docs / "map" / "binnen.txt").write_text("hallo")
venster.ga_naar(docs)
for _ in range(50):
    app.processEvents()
klopt(venster.stapel.currentWidget() is venster.lijst and venster.weergave_keuze.nummer() == 0,
      "view: tiles by default")
# List view (like the details view of the Windows Explorer): the second button. Name, Date modified, Type, Size.
_kfile = TMP / "thuis" / ".config" / "bugos" / "bestanden-weergave"
(docs / "groot.bin").write_bytes(b"x" * 300_000)
(docs / "klein.txt").write_text("x")
venster.weergave_keuze.knoppen[1].click()
_eind_d = __import__("time").monotonic() + 10
while __import__("time").monotonic() < _eind_d and venster.sorteer.rowCount(venster.details.rootIndex()) < 4:
    app.processEvents()
for _ in range(30):
    app.processEvents()
klopt(venster.stapel.currentWidget() is venster.details and venster.weergave() is venster.details
      and _kfile.read_text().strip() == "details", "list view: the second button shows the list and keeps the choice")
_kop = venster.details.header()
klopt([venster.sorteer.headerData(_kop.logicalIndex(i), Qt.Orientation.Horizontal) for i in range(_kop.count())]
      == ["Naam", "Gewijzigd", "Soort", "Grootte"], "list view: the columns are Naam, Gewijzigd, Soort, Grootte")


def _details_rijen() -> list[str]:
    _w = venster.details.rootIndex()
    return [Path(venster.sorteer.index(i, 0, _w).data(PAD_ROL) or "").name for i in range(venster.sorteer.rowCount(_w))]


def _cel(naam: str, kolom: int) -> str:
    _w = venster.details.rootIndex()
    for i in range(venster.sorteer.rowCount(_w)):
        if Path(venster.sorteer.index(i, 0, _w).data(PAD_ROL) or "").name == naam:
            return venster.sorteer.index(i, kolom, _w).data() or ""
    return "?"


from bugos_files_plekken import PAD_ROL  # noqa: E402

klopt(_cel("groot.bin", 1) == "300 kB" and _cel("map", 1) == "" and _cel("map", 2) == "Bestandsmap"
      and _cel("klein.txt", 3) != "", f"list view: size in BugOS units, no size for a folder, folders are "
      f"'Bestandsmap' ({_cel('groot.bin', 1)!r}, {_cel('map', 2)!r}, {_cel('klein.txt', 3)!r})")
_kop.sectionClicked.emit(1)   # Size
for _ in range(20):
    app.processEvents()
_r = _details_rijen()
klopt(venster.sorteer.sleutel == "grootte" and _r[0] == "map" and _r.index("groot.bin") < _r.index("klein.txt")
      and _kop.sortIndicatorSection() == 1, f"list view: a click on Grootte sorts the biggest first, folders stay in "
      f"front ({_r})")
_kop.sectionClicked.emit(1)   # Size again: the other way round
for _ in range(20):
    app.processEvents()
_r = _details_rijen()
klopt(venster.sorteer.omgekeerd and _r[0] == "map" and _r.index("klein.txt") < _r.index("groot.bin"),
      f"list view: a second click turns the order around, folders still in front ({_r})")
_kop.sectionClicked.emit(0)   # back to the name, A to Z
for _ in range(20):
    app.processEvents()
klopt(venster.sorteer.sleutel == "naam" and not venster.sorteer.omgekeerd and _kop.sortIndicatorSection() == 0,
      "list view: a click on Naam sorts on the name again, A to Z")
venster.selecteer(docs / "groot.bin")
for _ in range(20):
    app.processEvents()
_gr_idx = venster.details.currentIndex()
_gr_rect = venster.details.visualRect(venster.sorteer.index(_gr_idx.row(), 3, _gr_idx.parent()))
klopt(venster.gekozen() == [docs / "groot.bin"], f"list view: choosing a file chooses it once ({venster.gekozen()})")
_m_d = venster.maak_menu(_gr_rect.center())   # right-click in the Date column of that row
klopt("Naam wijzigen" in _teksten(_m_d) and venster.gekozen() == [docs / "groot.bin"],
      f"list view: right-click anywhere on a row gives the menu of that file ({_teksten(_m_d)})")
venster.sorteer_op("datum")
klopt(_kop.sortIndicatorSection() == 3, "list view: 'Sorteren op > Gewijzigd' moves the arrow to that column")
venster.sorteer_op("naam")
venster.weergave_keuze.knoppen[2].click()
for _ in range(50):
    app.processEvents()
klopt(venster.stapel.currentWidget() is venster.kolommen and _kfile.read_text().strip() == "kolommen",
      "view: the columns button shows the columns and keeps the choice")
klopt(venster.kolommen.rootIndex().data(PAD_ROL) == str(docs), "columns: the first column is the open folder")
# A real event loop (with deferred deletes): Qt deletes the first column's own selection model there, never the
# shared one of the window.
from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
_lus = QEventLoop()
QTimer.singleShot(150, _lus.quit)
_lus.exec()
venster.ga_naar(docs)
klopt(venster.kolommen.selectionModel() is not None, "columns: the window's selection survives going to a folder")
# Wait until the folder is loaded (slow on CI), then choose: the row of 'map' must exist before it can be chosen.
import time as _tijd  # noqa: E402
_eind = _tijd.monotonic() + 10
while _tijd.monotonic() < _eind and venster.sorteer.rowCount(venster.kolommen.rootIndex()) < 3:
    app.processEvents()
for _ in range(20):
    app.processEvents()
venster.selecteer(docs / "map")
_eind = _tijd.monotonic() + 5
while _tijd.monotonic() < _eind and venster.gekozen() != [docs / "map"]:
    app.processEvents()
for _ in range(80):
    app.processEvents()
_kol = [k.rootIndex().data(PAD_ROL) for k in venster.kolommen.findChildren(QListView)]
klopt(venster.gekozen() == [docs / "map"] and str(docs / "map") in _kol,
      f"columns: choosing a folder opens it in the next column ({_kol[-3:]}, {venster.gekozen()})")
# Real clicks through the columns, with real time in between (Qt makes a column active after a short animation and
# then hands the selection over; giving columns the view's selection ourselves made a click in the third column
# choose nothing, seen in the VM).
from PySide6.QtCore import Qt as _Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

(docs / "map" / "diep").mkdir(exist_ok=True)
(docs / "map" / "diep" / "onder.txt").write_text("x")
venster.show()


def _klik_kolom(ouder: Path, naam: str) -> bool:
    for k in venster.kolommen.findChildren(QListView):
        if k.isVisible() and k.rootIndex().data(PAD_ROL) == str(ouder):
            _eind = _tijd.monotonic() + 5
            while _tijd.monotonic() < _eind:
                for r in range(venster.sorteer.rowCount(k.rootIndex())):
                    idx = venster.sorteer.index(r, 0, k.rootIndex())
                    if idx.data(PAD_ROL) == str(ouder / naam):
                        QTest.mouseClick(k.viewport(), _Qt.MouseButton.LeftButton, _Qt.KeyboardModifier.NoModifier,
                                         k.visualRect(idx).center())
                        QTest.qWait(700)
                        return True
                app.processEvents()
    return False


venster.ga_naar(docs)
QTest.qWait(300)
_stappen = [(docs, "map"), (docs / "map", "diep"), (docs / "map" / "diep", "onder.txt")]
_uitkomst = [(_klik_kolom(o, n), venster.gekozen()) for o, n in _stappen]
klopt([g for _, g in _uitkomst] == [[docs / "map"], [docs / "map" / "diep"], [docs / "map" / "diep" / "onder.txt"]]
      and all(k for k, _ in _uitkomst),
      f"columns: clicking through three columns opens each folder and chooses only the last thing ({_uitkomst})")
klopt(venster.plek_naam() == "diep" and venster.huidig == docs,
      f"columns: the path at the top follows the folder you clicked into ({venster.plek_naam()!r})")
venster.zet_weergave("tegels")
klopt(venster.plek_naam() == docs.name or venster.plek_naam() == "Documenten" or venster.plek_naam() == "Documents",
      f"tiles again: the path shows the open folder ({venster.plek_naam()!r})")
venster.zet_weergave("kolommen")
venster.hide()
import shutil as _sh  # noqa: E402
_sh.rmtree(docs / "map" / "diep")
(docs / "leeg_map").mkdir()
for _ in range(50):
    app.processEvents()
_leeg_idx = venster.sorteer.mapFromSource(venster.model.index(str(docs / "leeg_map")))
klopt(_leeg_idx.isValid() and venster.sorteer.hasChildren(_leeg_idx), "columns: an empty folder still gets its own column")
(docs / "leeg_map").rmdir()
_menu = venster.maak_menu(QPoint(5, 5), toetsenbord=True)
klopt(len(_menu.actions()) > 3, f"columns: the right-click menu works the same ({len(_menu.actions())} items)")
if os.environ.get("BUGOS_FILES_FOTO"):
    venster.resize(1100, 640)
    for _ in range(30):
        app.processEvents()
    venster.grab().save(os.environ["BUGOS_FILES_FOTO"])
_tweede = b.Bestanden(docs)
for _ in range(30):
    app.processEvents()
klopt(_tweede.stapel.currentWidget() is _tweede.kolommen, "view: a new window opens with the columns again")
_tweede.close()
venster.weergave_keuze.knoppen[0].click()
for _ in range(30):
    app.processEvents()
klopt(venster.stapel.currentWidget() is venster.lijst and _kfile.read_text().strip() == "tegels",
      "view: back to the tiles")

_leeg = thuis / "Agenda"
venster.ga_naar(_leeg)
for _ in range(80):
    app.processEvents()
klopt(venster.stapel.currentWidget() is venster.leeg and not venster.leeg_nieuw.isHidden(),
      "lege map: het lege vlak met de knop 'Nieuwe map'")
klopt(venster.leeg_beeld.pixmap() is not None and not venster.leeg_beeld.pixmap().isNull(), "lege map: een plaatje")
venster.open_prullenbak()
for _ in range(50):
    app.processEvents()
if venster.stapel.currentWidget() is venster.leeg:
    klopt(venster.leeg_nieuw.isHidden(), "lege prullenbak: geen knop 'Nieuwe map'")

# Quick access: pin a folder to the sidebar (like Windows), click it, unpin it. Stored in the GTK bookmarks file.
_snel = thuis / "Projecten" / "Mijn plan"
_snel.mkdir(parents=True, exist_ok=True)
venster.ga_naar(_snel.parent)
for _ in range(60):
    app.processEvents()


def _zijbalk_sleutels() -> list[str]:
    return [venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) or "" for i in range(venster.zijbalk.count())]


def _zijbalk_teksten() -> list[str]:
    return [venster.zijbalk.item(i).text() for i in range(venster.zijbalk.count())]


klopt(not any(k.startswith("vast:") for k in _zijbalk_sleutels()) and "Snelle toegang" not in _zijbalk_teksten(),
      "quick access: nothing pinned, no 'Snelle toegang' heading")
for _ in range(100):
    app.processEvents()
    if venster.sorteer.mapFromSource(venster.model.index(str(_snel))).isValid():
        break
_ri = venster.sorteer.mapFromSource(venster.model.index(str(_snel)))
_m = venster.maak_menu(venster.lijst.visualRect(_ri).center())
_acties = {a.text(): a for a in _m.actions()}
klopt("Vastmaken aan Snelle toegang" in _acties, f"quick access: right-click on a folder offers pinning ({list(_acties)})")
if "Vastmaken aan Snelle toegang" in _acties:
    _acties["Vastmaken aan Snelle toegang"].trigger()
for _ in range(20):
    app.processEvents()
_bw = thuis / ".config" / "gtk-3.0" / "bookmarks"
klopt(_bw.is_file() and _snel.as_uri() in _bw.read_text(),
      "quick access: the pin is stored in ~/.config/gtk-3.0/bookmarks (as file:// with %20 for spaces)")
klopt(f"vast:{_snel}" in _zijbalk_sleutels() and "Snelle toegang" in _zijbalk_teksten()
      and "Mijn plan" in _zijbalk_teksten(), f"quick access: the sidebar shows the folder under 'Snelle toegang' "
      f"({_zijbalk_teksten()})")
klopt(_zijbalk_teksten().index("Snelle toegang") < _zijbalk_teksten().index("Schijven"),
      "quick access: the section sits above 'Schijven', like in Windows")
_m = venster.maak_menu(venster.lijst.visualRect(_ri).center())
klopt("Losmaken uit Snelle toegang" in _teksten(_m) and "Vastmaken aan Snelle toegang" not in _teksten(_m),
      "quick access: a pinned folder offers 'Losmaken' instead")
# A second pin of the same folder does not make a double entry; other lines in the file are kept.
_bw.write_text(_bw.read_text() + "sftp://server/home Server\n")
venster.zet_snel(_snel)
klopt(_bw.read_text().count(_snel.as_uri()) == 1 and "sftp://server/home Server" in _bw.read_text(),
      "quick access: no double pin, and other bookmarks (sftp) stay in the file")
# Home places like Documenten are already in the sidebar: no pin offered there.
import bugos_files_plekken as _pl_snel  # noqa: E402
klopt(not venster.kan_vast(_pl_snel.thuis()) and venster.kan_vast(_snel) and not venster.kan_vast(_c / "brief.txt"),
      "quick access: no pin for Thuis (already there) or for a file")
# Click: go there, and the item lights up (also inside a subfolder of the pin).
venster.ga_naar(_pl_snel.thuis())
for _ in range(30):
    app.processEvents()
_it = next(venster.zijbalk.item(i) for i in range(venster.zijbalk.count())
           if venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) == f"vast:{_snel}")
venster.zijbalk_klik(_it)
for _ in range(30):
    app.processEvents()
klopt(venster.huidig == _snel, f"quick access: a click opens the pinned folder ({venster.huidig})")
(_snel / "binnen").mkdir(exist_ok=True)
venster.ga_naar(_snel / "binnen")
for _ in range(30):
    app.processEvents()
_kies = [venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) for i in range(venster.zijbalk.count())
         if venster.zijbalk.item(i).isSelected()]
klopt(_kies == [f"vast:{_snel}"], f"quick access: inside a pinned folder its item is selected ({_kies})")
# The sidebar menu on the pin: Open and Unpin.
klopt(_teksten(venster.vast_menu(_snel)) == ["Openen", "Losmaken uit Snelle toegang"],
      "quick access: right-click on the pin in the sidebar: Open, Unpin")
# A pinned folder that is gone (deleted elsewhere) does not show up.
_weg = thuis / "Weg"
_weg.mkdir(exist_ok=True)
venster.zet_snel(_weg)
_weg.rmdir()
venster._zijbalk_sleutels = None
venster.vul_zijbalk()
klopt(f"vast:{_weg}" not in _zijbalk_sleutels(), "quick access: a pinned folder that no longer exists is not shown")
_unpin = {a.text(): a for a in venster.vast_menu(_snel).actions()}
_unpin["Losmaken uit Snelle toegang"].trigger()
for _ in range(20):
    app.processEvents()
klopt(f"vast:{_snel}" not in _zijbalk_sleutels() and "Snelle toegang" not in _zijbalk_teksten()
      and _snel.is_dir() and _snel.as_uri() not in _bw.read_text() and "sftp://server/home Server" in _bw.read_text(),
      "quick access: unpin removes it from the sidebar and the file; the folder itself stays")

venster.close()
import shutil  # noqa: E402

shutil.rmtree(TMP, ignore_errors=True)  # alleen onze eigen tijdelijke testmap
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
